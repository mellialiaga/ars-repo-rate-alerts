#!/usr/bin/env python3
"""Convierte el histórico del bot (docs/data/history.csv) en un INSERT para
la tabla `tasas` de Supabase, para cargar los datos iniciales a mano desde el
SQL Editor. No se conecta a nada ni usa claves.

Uso: python freemium/scripts/csv_a_sql.py docs/data/history.csv > semilla.sql
"""
from __future__ import annotations

import csv
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation

PLAZOS = {"1D", "7D", "30D"}


def filas_validas(lector):
    vistas = set()
    for fila in lector:
        plazo = (fila.get("term") or "").strip()
        if plazo not in PLAZOS:
            continue
        try:
            ts = datetime.fromisoformat((fila.get("timestamp") or "").strip())
            tna = Decimal((fila.get("tna") or "").strip())
        except (ValueError, InvalidOperation):
            continue
        if ts.tzinfo is None or not tna.is_finite() or not (0 < tna < 1000):
            continue
        fuente = (fila.get("source") or "BYMA").strip() or "BYMA"
        if not fuente.isalnum():
            continue
        clave = (ts.isoformat(), plazo)
        if clave in vistas:
            continue
        vistas.add(clave)
        yield ts.isoformat(), plazo, tna, fuente


def a_sql(lector) -> str:
    valores = [
        f"  ('{ts}', '{plazo}', {tna}, '{fuente}')"
        for ts, plazo, tna, fuente in filas_validas(lector)
    ]
    if not valores:
        return "-- Sin filas válidas.\n"
    return (
        "insert into public.tasas (ts, plazo, tna, fuente) values\n"
        + ",\n".join(valores)
        + "\non conflict (ts, plazo) do nothing;\n"
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], newline="", encoding="utf-8") as f:
        sys.stdout.write(a_sql(csv.DictReader(f)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
