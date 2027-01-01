-- CauciónAR freemium: usuarios con login de Google, planes y tasas.
--
-- Se corre una vez en el SQL Editor de Supabase (o con `supabase db push`).
-- La seguridad vive acá, en Row Level Security: la página web solo decide qué
-- mostrar; lo que cada usuario puede leer lo decide la base.
--
-- Plan free: tasas 1D y 7D de los últimos 30 días.
-- Plan pro:  todos los plazos, histórico completo y alertas propias.
-- El plan solo lo cambia el servidor (webhook de Mercado Pago con la clave
-- service_role). Un usuario nunca puede ascenderse a sí mismo.

-- ---------------------------------------------------------------------------
-- Perfiles: uno por usuario de auth.users, creado por un trigger al registrarse
-- ---------------------------------------------------------------------------
create table if not exists public.perfiles (
  id         uuid primary key references auth.users (id) on delete cascade,
  email      text,
  nombre     text,
  plan       text not null default 'free' check (plan in ('free', 'pro')),
  pro_hasta  timestamptz,
  creado     timestamptz not null default now()
);

alter table public.perfiles enable row level security;

drop policy if exists "perfil propio: leer" on public.perfiles;
create policy "perfil propio: leer" on public.perfiles
  for select to authenticated
  using (id = (select auth.uid()));

-- Sin políticas de insert/update/delete para usuarios: el perfil lo crea el
-- trigger y el plan lo cambia solo service_role. Además se quitan los
-- permisos de escritura (TRUNCATE incluido, que saltea RLS), por si alguien
-- agrega una política por error.
revoke all on public.perfiles from anon, authenticated;
grant select on public.perfiles to authenticated;

create or replace function public.crear_perfil()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.perfiles (id, email, nombre)
  values (
    new.id,
    new.email,
    coalesce(new.raw_user_meta_data ->> 'full_name', new.raw_user_meta_data ->> 'name')
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists al_registrarse on auth.users;
create trigger al_registrarse
  after insert on auth.users
  for each row execute function public.crear_perfil();

-- La función del trigger no se llama a mano (ni por /rest/v1/rpc).
revoke all on function public.crear_perfil() from public, anon, authenticated;

-- ¿El usuario que llama tiene plan pro vigente? Vive en un esquema que la API
-- no publica, así nadie la llama por /rest/v1/rpc; las políticas sí la usan.
create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

create or replace function private.es_pro()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.perfiles p
    where p.id = (select auth.uid())
      and p.plan = 'pro'
      and (p.pro_hasta is null or p.pro_hasta > now())
  );
$$;

revoke all on function private.es_pro() from public, anon;
grant execute on function private.es_pro() to authenticated;

-- ---------------------------------------------------------------------------
-- Tasas: la carga el bot (service_role); los usuarios solo leen
-- ---------------------------------------------------------------------------
create table if not exists public.tasas (
  ts     timestamptz not null,
  plazo  text        not null check (plazo in ('1D', '7D', '30D')),
  tna    numeric(8, 4) not null,
  fuente text        not null default 'BYMA',
  primary key (ts, plazo)
);

create index if not exists tasas_plazo_ts on public.tasas (plazo, ts desc);

alter table public.tasas enable row level security;
revoke all on public.tasas from anon, authenticated;
grant select on public.tasas to authenticated;

drop policy if exists "tasas: free 30 días, pro todo" on public.tasas;
create policy "tasas: free 30 días, pro todo" on public.tasas
  for select to authenticated
  using (
    (select private.es_pro())
    or (plazo in ('1D', '7D') and ts >= now() - interval '30 days')
  );

-- ---------------------------------------------------------------------------
-- Alertas propias (solo pro): "avisame si la 1D pasa de X"
-- ---------------------------------------------------------------------------
create table if not exists public.alertas (
  id          bigint generated always as identity primary key,
  usuario     uuid not null default auth.uid() references public.perfiles (id) on delete cascade,
  plazo       text not null check (plazo in ('1D', '7D', '30D')),
  tna_minima  numeric(8, 4) not null check (tna_minima > 0 and tna_minima < 1000),
  activa      boolean not null default true,
  creada      timestamptz not null default now()
);

create index if not exists alertas_usuario on public.alertas (usuario);

alter table public.alertas enable row level security;
revoke all on public.alertas from anon;
revoke truncate, references, trigger on public.alertas from authenticated;

drop policy if exists "alertas propias: leer" on public.alertas;
create policy "alertas propias: leer" on public.alertas
  for select to authenticated
  using (usuario = (select auth.uid()));

drop policy if exists "alertas propias: crear si es pro" on public.alertas;
create policy "alertas propias: crear si es pro" on public.alertas
  for insert to authenticated
  with check (usuario = (select auth.uid()) and (select private.es_pro()));

drop policy if exists "alertas propias: cambiar si es pro" on public.alertas;
create policy "alertas propias: cambiar si es pro" on public.alertas
  for update to authenticated
  using (usuario = (select auth.uid()))
  with check (usuario = (select auth.uid()) and (select private.es_pro()));

drop policy if exists "alertas propias: borrar" on public.alertas;
create policy "alertas propias: borrar" on public.alertas
  for delete to authenticated
  using (usuario = (select auth.uid()));

-- ---------------------------------------------------------------------------
-- Pagos: lo escribe solo el webhook de Mercado Pago (service_role)
-- ---------------------------------------------------------------------------
create table if not exists public.pagos (
  id               bigint generated always as identity primary key,
  usuario          uuid not null references public.perfiles (id) on delete cascade,
  mp_suscripcion   text not null unique,
  estado           text not null,
  actualizado      timestamptz not null default now()
);

alter table public.pagos enable row level security;
-- Sin políticas: ni anon ni authenticated ven ni tocan pagos.
revoke all on public.pagos from anon, authenticated;
