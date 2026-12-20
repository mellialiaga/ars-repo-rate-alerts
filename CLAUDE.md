# CauciónAR (ars-repo-rate-alerts) — instrucciones para Claude Code

Bot que lee las tasas de caución de BYMA, guarda el histórico, publica el tablero en GitHub Pages y avisa por Telegram. Python 3.11, sin framework. Ver @README.md para el detalle y @CONTRIBUTING.md para la demo local.

## Cómo probar (sin red ni secretos)

- `python -m unittest discover -s tests -v`: pruebas con datos simulados (lo mismo que corre `tests.yml`).
- `python scripts/simular.py /tmp/psa-sim`: simulación de punta a punta; imprime los mensajes que se habrían mandado.
- Con `DRY_RUN=1` el bot imprime los mensajes de Telegram en vez de mandarlos.

Un hook (`.claude/hooks/pruebas.py`) corre las pruebas solo cuando editás un `.py`.

## Producción: no correr sin el sí de Pablo

- `scheduled-update.yml` es el workflow real. Lo dispara **cron-job.org** (lun a vie, 11 a 17 h AR) y también corre con cada **push a `main` que cambie `*.py`**. Por eso todo cambio va por PR, nunca directo a `main`.
- No correr `caucion_alerta.py` sin `DRY_RUN=1`, no disparar workflows con `gh workflow run` (salvo `tests.yml`) y no llamar a `api.telegram.org`. El hook `.claude/hooks/guardia.py` pide confirmación en esos casos.
- Secretos: `TG_BOT_TOKEN`, `TG_CHAT_ID`, `USERS_JSON`, `PSA_STATE_KEY`. Nunca imprimirlos ni copiarlos a archivos.

## Archivos que no se editan a mano

- `data/state.enc`: estado cifrado del bot (con `PSA_STATE_KEY`). Si se rompe, la corrida siguiente se detiene sin mandar nada.
- `docs/dashboard.json` y `docs/data/`: los regenera el bot.
- `.github/workflows/scheduled-update.yml`: se puede cambiar, pero con el sí de Pablo, porque un error corta las alertas.

## PRs

- Abrir PRs en borrador, en español, con el estilo de los anteriores.
- Fusionar **solo con el sí de Pablo** y siempre con **«Create a merge commit»**, nunca squash ni rebase (así Claude figura en Contributors).
- No reescribir la historia de ramas que no son tuyas.
