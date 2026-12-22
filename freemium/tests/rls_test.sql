-- Pruebas de Row Level Security de la migración freemium.
-- Cada bloque falla con una excepción si algo no se cumple.
\set ON_ERROR_STOP on

-- Usuarios: A y B se registran con Google (Supabase inserta en auth.users).
insert into auth.users (id, email, raw_user_meta_data) values
  ('00000000-0000-0000-0000-00000000000a', 'a@example.com', '{"full_name": "Usuaria A"}'),
  ('00000000-0000-0000-0000-00000000000b', 'b@example.com', '{"name": "Usuario B"}');

do $$
begin
  if (select count(*) from public.perfiles where plan = 'free') <> 2 then
    raise exception 'el trigger debía crear 2 perfiles free';
  end if;
  if (select nombre from public.perfiles where email = 'b@example.com') <> 'Usuario B' then
    raise exception 'el nombre del perfil no se tomó de Google';
  end if;
end $$;

-- El bot carga tasas con service_role.
set role service_role;
insert into public.tasas (ts, plazo, tna) values
  (now() - interval '1 hour',  '1D',  22.5),
  (now() - interval '1 hour',  '7D',  23.0),
  (now() - interval '1 hour',  '30D', 24.4),
  (now() - interval '60 days', '1D',  30.1);
reset role;

-- ---- Usuaria A, plan free ----
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000a', false);

do $$
begin
  if (select count(*) from public.tasas) <> 2 then
    raise exception 'free debía ver solo 1D y 7D de los últimos 30 días';
  end if;
  if exists (select 1 from public.tasas where plazo = '30D') then
    raise exception 'free no debía ver 30D';
  end if;
  if (select count(*) from public.perfiles) <> 1 then
    raise exception 'cada usuario debía ver solo su perfil';
  end if;
  if private.es_pro() then
    raise exception 'A todavía no es pro';
  end if;
end $$;

do $$
begin
  update public.perfiles set plan = 'pro';
  raise exception 'FALLA: un usuario pudo cambiarse el plan';
exception when insufficient_privilege then null;
end $$;

do $$
begin
  insert into public.tasas (ts, plazo, tna) values (now(), '1D', 99);
  raise exception 'FALLA: un usuario pudo cargar tasas';
exception when insufficient_privilege then null;
end $$;

do $$
begin
  truncate public.tasas;
  raise exception 'FALLA: un usuario pudo vaciar tasas (TRUNCATE saltea RLS)';
exception when insufficient_privilege then null;
end $$;

do $$
begin
  truncate public.alertas;
  raise exception 'FALLA: un usuario pudo vaciar alertas (TRUNCATE saltea RLS)';
exception when insufficient_privilege then null;
end $$;

do $$
begin
  insert into public.alertas (plazo, tna_minima) values ('1D', 25);
  raise exception 'FALLA: un usuario free pudo crear una alerta';
exception when insufficient_privilege then null;
end $$;

do $$
begin
  perform 1 from public.pagos;
  raise exception 'FALLA: un usuario pudo leer pagos';
exception when insufficient_privilege then null;
end $$;
reset role;

-- El webhook de Mercado Pago (service_role) pasa a A a pro por 30 días.
set role service_role;
update public.perfiles set plan = 'pro', pro_hasta = now() + interval '30 days'
  where id = '00000000-0000-0000-0000-00000000000a';
insert into public.pagos (usuario, mp_suscripcion, estado)
  values ('00000000-0000-0000-0000-00000000000a', 'preapproval-prueba', 'authorized');
reset role;

-- ---- Usuaria A, plan pro ----
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000a', false);

do $$
begin
  if not private.es_pro() then
    raise exception 'A debía ser pro';
  end if;
  if (select count(*) from public.tasas) <> 4 then
    raise exception 'pro debía ver todas las tasas';
  end if;
end $$;

insert into public.alertas (plazo, tna_minima) values ('1D', 25);

do $$
begin
  if (select count(*) from public.alertas) <> 1 then
    raise exception 'A debía ver su alerta';
  end if;
end $$;
reset role;

-- ---- Usuario B, free: no ve ni toca lo de A ----
set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000b', false);

do $$
begin
  if exists (select 1 from public.alertas) then
    raise exception 'B no debía ver las alertas de A';
  end if;
  update public.alertas set tna_minima = 1;
  delete from public.alertas;
end $$;

do $$
begin
  insert into public.alertas (usuario, plazo, tna_minima)
    values ('00000000-0000-0000-0000-00000000000a', '1D', 1);
  raise exception 'FALLA: B pudo crear una alerta a nombre de A';
exception when insufficient_privilege then null;
end $$;
reset role;

do $$
begin
  if (select tna_minima from public.alertas) <> 25 then
    raise exception 'B cambió o borró la alerta de A';
  end if;
end $$;

-- ---- Pro vencido: A vuelve a ver lo de free ----
update public.perfiles set pro_hasta = now() - interval '1 day'
  where id = '00000000-0000-0000-0000-00000000000a';

set role authenticated;
select set_config('request.jwt.claim.sub', '00000000-0000-0000-0000-00000000000a', false);
do $$
begin
  if private.es_pro() or (select count(*) from public.tasas) <> 2 then
    raise exception 'con el pro vencido A debía volver a free';
  end if;
end $$;
reset role;

-- ---- Sin sesión (anon): nada ----
set role anon;
select set_config('request.jwt.claim.sub', '', false);
do $$
begin
  perform 1 from public.tasas;
  raise exception 'FALLA: anon pudo leer tasas';
exception when insufficient_privilege then null;
end $$;
do $$
begin
  perform 1 from public.alertas;
  raise exception 'FALLA: anon pudo leer alertas';
exception when insufficient_privilege then null;
end $$;
reset role;

\echo 'RLS freemium: todas las pruebas pasaron'
