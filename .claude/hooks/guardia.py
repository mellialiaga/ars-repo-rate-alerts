#!/usr/bin/env python3
"""Hook PreToolUse de Claude Code: pide confirmación antes de envíos reales y
protege archivos que no se editan a mano.

Lee el JSON del hook por stdin y, si corresponde, imprime una decisión
("ask" o "deny"). Sin salida, la herramienta sigue como siempre.
La configuración propia de este repo está en REGLAS, más abajo.
"""
from __future__ import annotations

import json
import os
import re
import sys
from fnmatch import fnmatch

# --- Reglas comunes a todos los repos -------------------------------------

COMUNES_BASH = [
    # Pablo fusiona solo con "Create a merge commit" y con su sí.
    (r"\bgh\s+pr\s+merge\b.*--(squash|rebase)\b|\bgh\s+pr\s+merge\b.*\s-[sr]\b", "deny",
     "En este repo los PR se fusionan con «Create a merge commit», nunca squash ni rebase."),
    (r"\bgh\s+pr\s+merge\b", "ask",
     "Fusionar un PR necesita el sí de Pablo (y siempre con merge commit)."),
    (r"\bgh\s+api\b.*/pulls/\d+/merge\b", "ask",
     "Fusionar un PR necesita el sí de Pablo (y siempre con merge commit)."),
]

COMUNES_ARCHIVOS = [
    # (patrón, decisión, motivo). Rutas relativas a la raíz del repo.
    (".env", "deny", "Los .env guardan secretos: no se editan desde Claude."),
    ("**/.env", "deny", "Los .env guardan secretos: no se editan desde Claude."),
]

# --- Reglas de este repo ---------------------------------------------------

REGLAS = {
    # (patrón del comando, "ask"|"deny", motivo, excepción opcional)
    "bash": [
        (r"\bpython[0-9.]*\s+(?:-\S+\s+)*(?:caucion_alerta\.py|-m\s+caucion_alerta)\b", "ask",
         "Esto corre el bot real: puede mandar mensajes de Telegram y reescribir data/state.enc. "
         "Para probar usá DRY_RUN=1 (o scripts/simular.py); si no, necesita el sí de Pablo.",
         r"\bDRY_RUN=1\b"),
        (r"\bgh\s+workflow\s+run\b", "ask",
         "Disparar un workflow puede correr el bot con los secretos reales (los horarios los lanza "
         "cron-job.org). Necesita el sí de Pablo.",
         r"\btests\.yml\b"),
        (r"\bgh\s+api\b.*/dispatches\b", "ask",
         "Disparar un workflow puede correr el bot con los secretos reales. Necesita el sí de Pablo."),
        (r"api\.telegram\.org", "ask",
         "Llamar a la API de Telegram manda o lee mensajes reales. Necesita el sí de Pablo."),
        (r"\bgit\s+push\b.*(?:\s|:)main\b", "ask",
         "Un push a main con cambios en *.py corre el bot real (scheduled-update.yml). "
         "Los cambios van por PR, y main se toca solo con el sí de Pablo."),
    ],
    # (patrón de ruta, "ask"|"deny"|"deny-si-existe", motivo)
    "archivos": [
        ("data/state.enc", "deny",
         "data/state.enc es el estado cifrado del bot: lo escribe solo el bot. Editarlo lo rompe "
         "y la corrida siguiente se detiene sin mandar nada."),
        ("docs/dashboard.json", "deny", "docs/dashboard.json lo regenera el bot en cada corrida."),
        ("docs/data/**", "deny", "docs/data/ lo regenera el bot en cada corrida."),
        (".github/workflows/scheduled-update.yml", "ask",
         "scheduled-update.yml es el workflow de producción que dispara cron-job.org; "
         "un cambio acá puede cortar las alertas. Confirmá con Pablo antes de editarlo."),
    ],
}

HERRAMIENTAS_DE_ARCHIVO = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def _raiz(payload: dict) -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()


def _relativa(ruta: str, raiz: str) -> str:
    if not ruta:
        return ""
    if os.path.isabs(ruta):
        try:
            ruta = os.path.relpath(ruta, raiz)
        except ValueError:  # otra unidad en Windows
            return ruta.replace("\\", "/")
    ruta = ruta.replace("\\", "/")
    while ruta.startswith("./"):
        ruta = ruta[2:]
    return ruta


def _coincide(rel: str, patron: str) -> bool:
    if fnmatch(rel, patron):
        return True
    # "**/x" también vale en la raíz, y "dir/**" vale para todo lo de adentro.
    if patron.startswith("**/") and fnmatch(rel, patron[3:]):
        return True
    if patron.endswith("/**") and rel.startswith(patron[:-3] + "/"):
        return True
    return False


def decidir(payload: dict, reglas: dict | None = None) -> dict | None:
    """Devuelve {"decision": "ask"|"deny", "motivo": str} o None."""
    reglas = REGLAS if reglas is None else reglas
    herramienta = payload.get("tool_name", "")
    entrada = payload.get("tool_input") or {}

    if herramienta == "Bash":
        comando = entrada.get("command", "") or ""
        resultado = None
        for regla in COMUNES_BASH + list(reglas.get("bash", [])):
            patron, decision, motivo = regla[:3]
            excepcion = regla[3] if len(regla) > 3 else None
            if re.search(patron, comando, flags=re.IGNORECASE):
                # Una regla puede liberarse con su excepción (por ejemplo, modo
                # simulación); las reglas comunes no tienen excepción.
                if excepcion and re.search(excepcion, comando):
                    continue
                if resultado is None or (decision == "deny" and resultado["decision"] != "deny"):
                    resultado = {"decision": decision, "motivo": motivo}
        return resultado

    if herramienta in HERRAMIENTAS_DE_ARCHIVO:
        ruta = entrada.get("file_path") or entrada.get("notebook_path") or ""
        rel = _relativa(ruta, _raiz(payload))
        resultado = None
        for patron, decision, motivo in COMUNES_ARCHIVOS + list(reglas.get("archivos", [])):
            if rel.endswith(".env.example"):
                continue
            if _coincide(rel, patron):
                if decision == "deny-si-existe":
                    if os.path.exists(os.path.join(_raiz(payload), rel)):
                        decision = "deny"
                    else:
                        continue
                if resultado is None or (decision == "deny" and resultado["decision"] != "deny"):
                    resultado = {"decision": decision, "motivo": motivo}
        return resultado
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0  # sin datos legibles no bloqueamos nada
    resultado = decidir(payload)
    if resultado:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": resultado["decision"],
                "permissionDecisionReason": resultado["motivo"],
            }
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
