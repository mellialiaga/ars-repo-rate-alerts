// CauciónAR freemium: login con Google (Supabase Auth) y tasas según el plan.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2.121.0";
import {
  PLANES, PLAZOS, planVigente, plazoIncluido, puede, ultimaPorPlazo, serie, configValida,
} from "./planes.js";

const $ = (id) => document.getElementById(id);

async function cargarConfig() {
  try {
    return (await import("./config.js")).default;
  } catch {
    return null;
  }
}

function mostrar(id, visible) {
  $(id).hidden = !visible;
}

function aviso(texto) {
  $("aviso").textContent = texto;
  mostrar("aviso", Boolean(texto));
}

const fmtPct = (x) => `${x.toFixed(2).replace(".", ",")} %`;
const fmtHora = (ts) => new Date(ts).toLocaleString("es-AR", {
  timeZone: "America/Argentina/Cordoba", day: "2-digit", month: "2-digit",
  hour: "2-digit", minute: "2-digit",
});

function dibujarTarjetas(plan, filas) {
  const ultimas = ultimaPorPlazo(filas);
  const cont = $("tarjetas");
  cont.replaceChildren();
  for (const plazo of PLAZOS) {
    const tarjeta = document.createElement("article");
    tarjeta.className = "tarjeta";
    const titulo = document.createElement("h3");
    titulo.textContent = `Caución ${plazo}`;
    const valor = document.createElement("p");
    valor.className = "valor";
    const pie = document.createElement("p");
    pie.className = "pie";
    if (!plazoIncluido(plan, plazo)) {
      tarjeta.classList.add("bloqueada");
      valor.textContent = "Pro";
      pie.textContent = "Incluido en el plan Pro";
    } else if (ultimas[plazo]) {
      valor.textContent = fmtPct(ultimas[plazo].tna);
      pie.textContent = `TNA · ${fmtHora(ultimas[plazo].ts)}`;
    } else {
      valor.textContent = "—";
      pie.textContent = "Sin datos todavía";
    }
    tarjeta.append(titulo, valor, pie);
    cont.append(tarjeta);
  }
}

function dibujarGrafico(filas) {
  const pts = serie(filas, "1D");
  const svg = $("grafico");
  svg.replaceChildren();
  if (pts.length < 2) return;
  const W = 600, H = 160, P = 8;
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  const vs = pts.map((p) => p.v);
  const v0 = Math.min(...vs), v1 = Math.max(...vs);
  const x = (t) => P + ((t - t0) / ((t1 - t0) || 1)) * (W - 2 * P);
  const y = (v) => H - P - ((v - v0) / ((v1 - v0) || 1)) * (H - 2 * P);
  const linea = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  linea.setAttribute("points", pts.map((p) => `${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" "));
  linea.setAttribute("class", "linea");
  svg.append(linea);
  $("rango").textContent = `Mín ${fmtPct(v0)} · Máx ${fmtPct(v1)}`;
}

async function mostrarSesion(supabase, session) {
  if (!session) {
    mostrar("fuera", true);
    mostrar("dentro", false);
    return;
  }
  mostrar("fuera", false);
  mostrar("dentro", true);

  const { data: perfil, error: errPerfil } = await supabase
    .from("perfiles").select("nombre, email, plan, pro_hasta").maybeSingle();
  if (errPerfil) {
    aviso("No pude leer tu perfil. Probá de nuevo en un rato.");
    return;
  }
  const plan = planVigente(perfil);
  $("usuario").textContent = perfil?.nombre || perfil?.email || session.user.email || "";
  $("plan").textContent = PLANES[plan].nombre;
  $("plan").dataset.plan = plan;
  mostrar("pasar-a-pro", plan === "free");
  mostrar("alertas-pro", puede(plan, "alertas"));

  const { data: filas, error: errTasas } = await supabase
    .from("tasas").select("ts, plazo, tna").order("ts", { ascending: false }).limit(5000);
  if (errTasas) {
    aviso("No pude leer las tasas. Probá de nuevo en un rato.");
    return;
  }
  aviso("");
  dibujarTarjetas(plan, filas);
  dibujarGrafico(filas);
}

async function iniciar() {
  const cfg = await cargarConfig();
  const errores = configValida(cfg);
  if (errores.length) {
    aviso(`Falta configurar la página: ${errores.join(" ")}`);
    mostrar("fuera", false);
    return;
  }

  const supabase = createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, {
    auth: { flowType: "pkce", detectSessionInUrl: true, persistSession: true },
  });

  $("entrar").addEventListener("click", async () => {
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin + window.location.pathname },
    });
    if (error) aviso("No se pudo abrir el login de Google.");
  });
  $("salir").addEventListener("click", () => supabase.auth.signOut());

  // Supabase recomienda no esperar otras llamadas dentro de este callback:
  // por eso el trabajo se agenda aparte.
  supabase.auth.onAuthStateChange((_evento, session) => {
    setTimeout(() => mostrarSesion(supabase, session), 0);
  });
}

iniciar();
