// Copiá este archivo como config.js y completalo con los datos de tu proyecto
// de Supabase (Project Settings → API).
//
// La clave pública (anon o sb_publishable_...) está hecha para ir en la página:
// lo que protege los datos es Row Level Security. La clave secreta
// (service_role o sb_secret_...) NUNCA va acá; la página se niega a arrancar
// si la detecta.
export default {
  supabaseUrl: "https://tu-proyecto.supabase.co",
  supabaseAnonKey: "PEGAR-LA-CLAVE-PUBLICA",
};
