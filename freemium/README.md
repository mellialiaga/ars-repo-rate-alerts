# CauciónAR freemium (prototipo)

Prototipo para que cualquiera entre con su cuenta de Google, vea las tasas de caución según su plan y, más adelante, pague el plan Pro. **No está publicado y no crea nada en Supabase, Google ni Vercel**: todo eso queda para cuando Pablo diga que sí.

## Recomendación

**Supabase (login con Google + Postgres) y una página estática.** Un solo servicio resuelve el login, la base de usuarios y quién ve qué, y es gratis hasta 50.000 usuarios activos por mes.

| Opción | Login Google | Base de datos | Cobro (webhook) | Por qué sí / por qué no |
| --- | --- | --- | --- | --- |
| **Supabase** (elegida) | Incluido | Postgres con Row Level Security | Edge Function | Todo en un lugar; la seguridad vive en la base, no en la página. |
| Firebase | Incluido | Firestore (documentos) | Cloud Function | Sirve, pero las series de tasas y los permisos por plan son más cómodos en SQL. |
| Clerk + otra base | Incluido | Aparte | Aparte | Más piezas y más cuentas para algo chico. |
| Auth.js en Vercel | Incluido | Aparte | Función de Vercel | Hay que sumar base y escribir más código de sesión. |

## Arquitectura

```
Bot actual (GitHub Actions) ──► tabla tasas (Supabase)       ◄── página estática
                                                                 (login Google)
Mercado Pago ──webhook──► Edge Function ──► perfiles.plan = 'pro'
```

- **Login:** Supabase Auth con Google (PKCE). Al registrarse, un trigger crea el perfil en plan `free`.
- **Quién ve qué:** Row Level Security en Postgres. Free lee 1D y 7D de los últimos 30 días; Pro lee todo. Ningún usuario puede cambiarse el plan: solo el servidor.
- **Datos:** el bot sigue igual. Más adelante sumaría un paso que copie cada lectura a la tabla `tasas` con la clave secreta de Supabase guardada como secreto de GitHub (no está en este PR).
- **Cobro (solo diseño):** suscripción mensual de Mercado Pago. El webhook (Edge Function) verifica la firma, consulta el pago a la API de Mercado Pago y recién ahí pone `plan = 'pro'` y `pro_hasta`. Si el pago se cae, `pro_hasta` vence solo y el usuario vuelve a Gratis.

## Qué es gratis y qué es Pro (propuesta)

| | Gratis | Pro |
| --- | --- | --- |
| Caución 1D y 7D | ✓ | ✓ |
| Caución 30D | | ✓ |
| Histórico | 30 días | Completo |
| Señales con semáforo | Solo la banda | Todas (/senales) |
| Alertas propias por Telegram o mail | | ✓ |
| Descarga CSV | | ✓ |

Precio sugerido para probar: el equivalente a USD 3 a 5 por mes, cobrado en pesos.

## Costos estimados por mes

| Etapa | Qué | Costo |
| --- | --- | --- |
| Prueba (hoy) | Supabase Free, Google OAuth, página en Cloudflare Pages o GitHub Pages | USD 0 |
| Vendiendo | Supabase Pro (backups, sin pausas) | USD 25 |
| Vendiendo | Hosting: Cloudflare Pages (gratis, permite uso comercial) o Vercel Pro (USD 20; el plan Hobby de Vercel no permite uso comercial) | USD 0 a 20 |
| Vendiendo | Mercado Pago | Comisión por cobro (aprox. 4 % a 7 % + IVA según el plazo de acreditación; confirmar en la cuenta) |
| Vendiendo | Licencia de datos de BYMA | A cotizar con BYMA (ver abajo) |
| Opcional | Dominio propio | Poco por año |

## Datos de BYMA: ¿se pueden vender?

Con la fuente actual, **no**. El bot lee el backend público de Open BYMADATA (gratis, 20 minutos de demora). Las preguntas frecuentes de BYMADATA dicen que el contenido "es para la utilización exclusiva del usuario, y no se encuentra destinado para fines comerciales", que un usuario no está habilitado para redistribuir información, y que para distribuir datos de mercado hay que escribir a marketdata@byma.com.ar indicando qué datos y para qué.

Caminos:

1. **Pedir una licencia de distribución a BYMA** (marketdata@byma.com.ar). Es el camino limpio para cobrar por los datos.
2. **Cobrar por el servicio, no por los datos:** alertas, señales y calculadoras. Igual salen de datos de BYMA, así que conviene la consulta a BYMA o a un abogado antes de cobrar.
3. **Otra fuente con licencia:** la API de un bróker o de un proveedor de datos que permita redistribuir. Hay que leer sus términos antes.

Mientras tanto, el plan Gratis puede seguir como hoy, sin cobrar.

## Pasos que te tocan (cuando digas que sí)

1. Crear el proyecto en Supabase.
2. Crear el cliente OAuth en Google Cloud (tipo "Aplicación web"), con la URI de redirección `https://<id>.supabase.co/auth/v1/callback`, y armar la pantalla de consentimiento (nombre, mail de soporte, link a privacidad).
3. Pegar el Client ID y el secreto en Supabase → Authentication → Sign In / Providers → Google, y cargar la URL de la página en Authentication → URL Configuration. Mientras la app de Google esté en modo de prueba, sumar las cuentas que van a probar en Google Auth Platform → Audience → Test users. Conviene apagar el proveedor Email en Supabase si solo se va a entrar con Google.
4. Correr `supabase/migrations/20261222000000_freemium.sql` en el SQL Editor.
5. Opcional: cargar el histórico con `python freemium/scripts/csv_a_sql.py docs/data/history.csv` y pegar el resultado en el SQL Editor.
6. Copiar `web/config.example.js` como `web/config.js` con la URL y la clave **pública** del proyecto.
7. Elegir dónde publicar la página.
8. Antes de cobrar: consulta a BYMA, cuenta y credenciales de Mercado Pago, términos y política de privacidad, y registrar la base de usuarios ante la Agencia de Acceso a la Información Pública (Ley 25.326).

## Probarlo

- Local, sin cuentas: `node --test freemium/tests/*.test.mjs` y `python -m unittest discover -s freemium/tests`.
- Permisos de la base: `bash freemium/tests/rls.sh` con un Postgres local (simula Supabase y prueba que free no ve Pro, que nadie se cambia el plan y que cada uno ve solo lo suyo).
- Con tu proyecto de Supabase: completá `web/config.js` y serví la carpeta, por ejemplo `python -m http.server 8000 --directory freemium/web`, y entrá a `http://localhost:8000` (agregá esa URL en Supabase → URL Configuration).
