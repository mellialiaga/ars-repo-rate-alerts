#!/usr/bin/env python3
"""Hook PostToolUse de Claude Code: después de editar un archivo corre las
pruebas rápidas que le corresponden (las mismas que corre CI, sin red ni
secretos). Si fallan, Claude ve el final de la salida y puede corregir.

Nunca bloquea nada: la edición ya ocurrió. Si falta una dependencia o una
herramienta, avisa y sigue.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from fnmatch import fnmatch

PY = sys.executable or "python3"

# (patrones de ruta, comando, módulos de Python que necesita, programa que necesita)
TAREAS: list[tuple[tuple[str, ...], list[str], tuple[str, ...], str | None]] = [
    (("*.py", "scripts/*.py", "tests/*.py"),
     [PY, "-m", "unittest", "discover", "-s", "tests", "-q"], ("requests", "cryptography"), None),
    ((".github/workflows/*.yml",), ["actionlint"], (), "actionlint"),
]

LINEAS_DE_SALIDA = 60
LIMITE_SEGUNDOS = 240


def _relativa(ruta: str, raiz: str) -> str:
    if os.path.isabs(ruta):
        try:
            ruta = os.path.relpath(ruta, raiz)
        except ValueError:
            pass
    ruta = ruta.replace("\\", "/")
    while ruta.startswith("./"):
        ruta = ruta[2:]
    return ruta


def tareas_para(rel: str, tareas=None) -> list:
    tareas = TAREAS if tareas is None else tareas
    elegidas = []
    for patrones, comando, modulos, programa in tareas:
        if any(fnmatch(rel, p) for p in patrones) and (comando, modulos, programa) not in elegidas:
            elegidas.append((comando, modulos, programa))
    return elegidas


def _aviso(texto: str) -> None:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": texto}}, ensure_ascii=False))


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    entrada = payload.get("tool_input") or {}
    ruta = entrada.get("file_path") or entrada.get("notebook_path") or ""
    raiz = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    if not ruta:
        return 0
    rel = _relativa(ruta, raiz)
    if rel.startswith("../") or rel.startswith(".claude/"):
        return 0

    fallas, avisos = [], []
    for comando, modulos, programa in tareas_para(rel):
        faltan = [m for m in modulos if importlib.util.find_spec(m) is None]
        if faltan:
            avisos.append(f"No corrí `{' '.join(comando)}`: faltan módulos de Python ({', '.join(faltan)}).")
            continue
        if programa and shutil.which(programa) is None:
            continue  # herramienta opcional (por ejemplo actionlint) no instalada
        try:
            r = subprocess.run(comando, cwd=raiz, capture_output=True, text=True,
                               timeout=LIMITE_SEGUNDOS)
        except subprocess.TimeoutExpired:
            avisos.append(f"`{' '.join(comando)}` tardó más de {LIMITE_SEGUNDOS} s; lo corté.")
            continue
        except OSError as e:
            avisos.append(f"No pude correr `{' '.join(comando)}`: {e}")
            continue
        if r.returncode != 0:
            salida = (r.stdout + r.stderr).strip().splitlines()[-LINEAS_DE_SALIDA:]
            fallas.append(f"$ {' '.join(comando)}  (código {r.returncode})\n" + "\n".join(salida))

    if fallas:
        print(f"Las pruebas fallaron después de editar {rel}:\n\n" + "\n\n".join(fallas), file=sys.stderr)
        return 2
    if avisos:
        _aviso(" ".join(avisos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
