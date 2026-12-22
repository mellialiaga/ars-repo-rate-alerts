# -*- coding: utf-8 -*-
"""
Datos oficiales del BCRA: API pública de Principales Variables
(Estadísticas Monetarias v4.0, sin clave ni registro).

  GET https://api.bcra.gob.ar/estadisticas/v4.0/monetarias/{idVariable}?desde=AAAA-MM-DD&hasta=AAAA-MM-DD
  -> {"results": [{"idVariable": 7, "detalle": [{"fecha": "2026-12-18", "valor": 22.8125}, ...]}]}

Variables que usa el bot (IDs de la categoría «Principales variables»):
  7   BADLAR en pesos de bancos privados (TNA %): plazo fijo de más de
      $1 millón a 30-35 días.
  12  Tasa de depósitos a 30 días de plazo fijo (TNA %): promedio del sistema.
  44  TAMAR en pesos de bancos privados (TNA %): plazo fijo de más de
      $1.000 millones.
  5   Tipo de cambio mayorista de referencia (Com. A 3500), $ por dólar.

Se bajan junto con el resto de las referencias (una vez por día, en
docs/data/benchmarks.json). Si el BCRA no responde, el bot sigue igual que
antes: se usa el último dato bueno o, si no hay, ArgentinaDatos.
BCRA_ENABLED=0 apaga esta fuente.
"""

import logging
import os
from datetime import date, datetime, timedelta

from comun import now_utc_iso, to_ar, now_utc

log = logging.getLogger("caucion")

BCRA_ENABLED = os.getenv("BCRA_ENABLED", "1") == "1"
BCRA_URL = os.getenv("BCRA_URL", "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias")
# Un dato más viejo que esto (días corridos) no se usa para comparar: el BCRA
# publica las tasas con uno o dos días hábiles de atraso.
BCRA_MAX_DIAS = int(os.getenv("BCRA_MAX_DIAS", "10"))
# Ventana que se pide a la API para encontrar el último dato.
BCRA_VENTANA_DIAS = 15

VARIABLES = {
    "badlar": 7,
    "plazo_fijo_30d": 12,
    "tamar": 44,
    "mayorista": 5,
}

NOMBRES = {
    "badlar": "BADLAR bancos privados",
    "plazo_fijo_30d": "Plazo fijo 30 días (promedio)",
    "tamar": "TAMAR bancos privados",
    "mayorista": "Dólar mayorista (A 3500)",
}


def parse_serie(data):
    """Respuesta de /monetarias/{id} -> {"valor", "fecha", "anterior", "fecha_anterior"}."""
    if not isinstance(data, dict):
        return None
    puntos = []
    for res in data.get("results") or []:
        if not isinstance(res, dict):
            continue
        for p in res.get("detalle") or []:
            if not isinstance(p, dict):
                continue
            try:
                v = float(p.get("valor"))
                f = date.fromisoformat(str(p.get("fecha"))[:10])
            except (TypeError, ValueError):
                continue
            if v > 0:
                puntos.append((f, v))
    if not puntos:
        return None
    puntos.sort()
    f, v = puntos[-1]
    out = {"valor": round(v, 4), "fecha": f.isoformat()}
    if len(puntos) > 1:
        f0, v0 = puntos[-2]
        out.update({"anterior": round(v0, 4), "fecha_anterior": f0.isoformat()})
    return out


def fetch(get, hoy=None):
    """Baja las variables del BCRA. Cada una por separado: si falla una, siguen las otras."""
    hoy = hoy or to_ar(now_utc()).date()
    desde = (hoy - timedelta(days=BCRA_VENTANA_DIAS)).isoformat()
    out = {"fuente": "BCRA", "fetched_at": now_utc_iso(), "variables": {}}
    for clave, vid in VARIABLES.items():
        url = f"{BCRA_URL}/{vid}?desde={desde}&hasta={hoy.isoformat()}"
        try:
            r = get(url, timeout=20)
            r.raise_for_status()
            serie = parse_serie(r.json())
        except Exception as e:  # SSL, timeout, formato: el bot sigue sin este dato
            log.warning("BCRA: no se pudo leer %s (id %s): %s", clave, vid, e)
            continue
        if serie:
            serie["id"] = vid
            out["variables"][clave] = serie
    return out if out["variables"] else None


def merge(nuevo, viejo):
    """Conserva el último dato bueno de cada variable que esta vez no se pudo leer."""
    if not nuevo and not viejo:
        return None
    base = dict(nuevo or viejo)
    variables = dict(((viejo or {}).get("variables") or {}))
    variables.update(((nuevo or {}).get("variables") or {}))
    base["variables"] = variables
    return base


def dato(bench, clave, hoy=None, max_dias=None):
    """{"valor", "fecha", ...} de una variable, solo si es reciente; si no, None."""
    max_dias = BCRA_MAX_DIAS if max_dias is None else max_dias
    v = (((bench or {}).get("bcra") or {}).get("variables") or {}).get(clave)
    if not v or v.get("valor") is None:
        return None
    hoy = hoy or to_ar(now_utc()).date()
    try:
        edad = (hoy - date.fromisoformat(v["fecha"])).days
    except (KeyError, TypeError, ValueError):
        return None
    return v if edad <= max_dias else None


def fecha_corta(iso):
    """'2026-12-18' -> '18/12'."""
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m")
    except (TypeError, ValueError):
        return "?"


def _pct(x):
    return f"{x:.2f}".replace(".", ",") + " %"


def _pesos(x):
    return "$" + f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def linea_referencias(bench, hoy=None):
    """'BCRA (dato 18/12): BADLAR 22,81 % · TAMAR 24,50 % · plazo fijo 30d 21,90 %'."""
    partes, fechas = [], []
    for clave, rotulo in (("badlar", "BADLAR"), ("tamar", "TAMAR"), ("plazo_fijo_30d", "plazo fijo 30d")):
        d = dato(bench, clave, hoy)
        if d:
            partes.append(f"{rotulo} {_pct(d['valor'])}")
            fechas.append(d["fecha"])
    if not partes:
        return ""
    return f"BCRA (dato {fecha_corta(max(fechas))}): " + " · ".join(partes)


def linea_mayorista(bench, hoy=None):
    d = dato(bench, "mayorista", hoy)
    if not d:
        return ""
    return f"<b>Mayorista oficial BCRA:</b> {_pesos(d['valor'])}  <i>(Com. A 3500, dato {fecha_corta(d['fecha'])})</i>"


def para_tablero(bench, hoy=None):
    """Bloque público para docs/data/dashboard.json (o None si no hay datos)."""
    if not BCRA_ENABLED:
        return None
    items = {}
    for clave in VARIABLES:
        d = dato(bench, clave, hoy)
        if d:
            items[clave] = {"nombre": NOMBRES[clave], "valor": d["valor"], "fecha": d["fecha"],
                            "anterior": d.get("anterior"), "fecha_anterior": d.get("fecha_anterior")}
    if not items:
        return None
    return {"fuente": "BCRA · Principales variables", "variables": items}
