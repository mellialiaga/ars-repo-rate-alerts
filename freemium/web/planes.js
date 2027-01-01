// Reglas de los planes, sin dependencias, para usar en la página y en las pruebas.
// Ojo: esto solo decide qué se muestra. Lo que cada usuario puede leer lo
// decide la base (Row Level Security en la migración); si alguien toca este
// archivo en su navegador, igual no recibe datos de Pro.

export const PLAZOS = ["1D", "7D", "30D"];

export const PLANES = {
  free: {
    nombre: "Gratis",
    plazos: ["1D", "7D"],
    dias: 30,
    alertas: false,
    exportar: false,
  },
  pro: {
    nombre: "Pro",
    plazos: ["1D", "7D", "30D"],
    dias: null, // histórico completo
    alertas: true,
    exportar: true,
  },
};

// Plan que corresponde hoy según el perfil guardado en la base.
export function planVigente(perfil, ahora = new Date()) {
  if (!perfil || perfil.plan !== "pro") return "free";
  if (perfil.pro_hasta == null) return "pro";
  const hasta = new Date(perfil.pro_hasta);
  if (Number.isNaN(hasta.getTime())) return "free";
  return hasta > ahora ? "pro" : "free";
}

export function puede(plan, funcion) {
  const p = PLANES[plan] || PLANES.free;
  return Boolean(p[funcion]);
}

export function plazoIncluido(plan, plazo) {
  return (PLANES[plan] || PLANES.free).plazos.includes(plazo);
}

// Última tasa de cada plazo. Las filas vienen de la tabla `tasas`.
export function ultimaPorPlazo(filas) {
  const out = {};
  for (const f of filas || []) {
    if (!PLAZOS.includes(f.plazo)) continue;
    const tna = Number(f.tna);
    if (!Number.isFinite(tna)) continue;
    const actual = out[f.plazo];
    if (!actual || new Date(f.ts) > new Date(actual.ts)) {
      out[f.plazo] = { ts: f.ts, tna };
    }
  }
  return out;
}

// Serie de un plazo, de la más vieja a la más nueva (para el gráfico).
export function serie(filas, plazo) {
  return (filas || [])
    .filter((f) => f.plazo === plazo && Number.isFinite(Number(f.tna)))
    .map((f) => ({ t: new Date(f.ts).getTime(), v: Number(f.tna) }))
    .filter((p) => Number.isFinite(p.t))
    .sort((a, b) => a.t - b.t);
}

// Revisa config.js antes de conectarse. Devuelve una lista de problemas
// (vacía si está todo bien). Frena en seco si alguien pegó la clave secreta,
// que nunca tiene que estar en una página pública.
export function configValida(cfg) {
  const errores = [];
  if (!cfg || typeof cfg !== "object") {
    return ["Falta freemium/web/config.js (copiá config.example.js y completalo)."];
  }
  const url = String(cfg.supabaseUrl || "");
  const clave = String(cfg.supabaseAnonKey || "");

  let host = "";
  try {
    const u = new URL(url);
    if (u.protocol !== "https:") errores.push("La URL de Supabase tiene que empezar con https://.");
    host = u.hostname;
  } catch {
    errores.push("La URL de Supabase no es válida.");
  }
  if (host && (!host.endsWith(".supabase.co") || host.startsWith("tu-proyecto."))) {
    errores.push("Completá la URL de tu proyecto (https://<id>.supabase.co).");
  }

  if (!clave || clave.startsWith("PEGAR")) {
    errores.push("Completá la clave pública (anon o sb_publishable_...).");
  } else if (clave.startsWith("sb_secret_") || rolDeJwt(clave) === "service_role") {
    errores.push("Esa es la clave secreta: nunca va en la página. Usá la anon o la sb_publishable_.");
  }
  return errores;
}

function rolDeJwt(token) {
  const partes = token.split(".");
  if (partes.length !== 3) return null;
  try {
    const b64 = partes[1].replace(/-/g, "+").replace(/_/g, "/");
    const json = typeof atob === "function"
      ? atob(b64)
      : Buffer.from(b64, "base64").toString("utf8");
    return JSON.parse(json).role || null;
  } catch {
    return null;
  }
}
