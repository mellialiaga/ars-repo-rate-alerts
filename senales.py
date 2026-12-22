# -*- coding: utf-8 -*-
"""
Señales: recomendaciones cortas, del estilo de la etiqueta [ACEPTABLE], que
acompañan el aviso de banda, el resumen antes del cierre y /senales.

Cada señal tiene un color de semáforo, una etiqueta y una línea con el porqué:
  🟢 conviene actuar (la tasa o el plazo pagan más de lo habitual)
  🟡 nada urgente (todo dentro de lo normal)
  🔴 cuidado (la tasa viene bajando o hay algo que rinde más)

Señales:
1) Plazo: si alargar a 7D o 30D paga más que renovar 1D todos los días,
   comparando la ganancia neta de costos en el mismo período.
2) Spread 7D-1D: si el premio por ir a 7D está alto o bajo contra los
   últimos SENAL_VENTANA_DIAS días.
3) Tendencia 1D: la tasa de hoy contra el promedio de los cierres de las
   últimas SENAL_TEND_RUEDAS ruedas.
4) Alternativas: caución 1D renovada contra la mejor billetera y el plazo fijo
   promedio, en 30 días. Los fondos money market quedan para /comparar: su TNA
   sale de un solo día de variación y salta mucho para una señal.
5) BADLAR (dato oficial del BCRA): caución 1D renovada contra un plazo fijo
   de más de $1 millón a tasa BADLAR, en 30 días.

Sólo se usan tasas vigentes del plazo exacto (vigencia.decision_rates). Son
señales orientativas con datos pasados: no son recomendación de inversión.
"""

import os
from datetime import timedelta

from comun import label_days, to_ar

SENALES_ENABLED = os.getenv("SENALES_ENABLED", "1") == "1"
# Pts de TNA neta que tiene que ganar un plazo largo para decir "alargá".
SENAL_PLAZO_MARGEN = float(os.getenv("SENAL_PLAZO_MARGEN", "0.5"))
SENAL_VENTANA_DIAS = int(os.getenv("SENAL_VENTANA_DIAS", "60"))
SENAL_SPREAD_MIN_N = int(os.getenv("SENAL_SPREAD_MIN_N", "15"))
SENAL_TEND_RUEDAS = int(os.getenv("SENAL_TEND_RUEDAS", "5"))
SENAL_TEND_MIN_RUEDAS = int(os.getenv("SENAL_TEND_MIN_RUEDAS", "3"))
SENAL_TEND_PTS = float(os.getenv("SENAL_TEND_PTS", "0.3"))
# Diferencia en 30 días (pts del rinde mensual) por debajo de la cual es empate.
SENAL_ALT_EMPATE = float(os.getenv("SENAL_ALT_EMPATE", "0.03"))
SENAL_BADLAR_EMPATE = float(os.getenv("SENAL_BADLAR_EMPATE", "0.03"))

VERDE, AMARILLO, ROJO = "🟢", "🟡", "🔴"

# Semáforo de las bandas de la tasa 1D.
BAND_COLOR = {"BAJA": ROJO, "ACEPTABLE": AMARILLO, "BUENA": VERDE, "EXCELENTE": VERDE}

AVISO = "Señales orientativas con datos pasados y costos estimados. No son recomendación de inversión."


def band_tag(band):
    """'ACEPTABLE' -> '🟡 [ACEPTABLE]'. Una banda sin color queda como antes."""
    color = BAND_COLOR.get(band)
    return f"{color} [{band}]" if color else f"[{band}]"


def _n(x, signed=False):
    """22.81 -> '22,81'; con signo: '+0,43'."""
    s = f"{x:+.2f}" if signed else f"{x:.2f}"
    return s.replace(".", ",")


def _senal(color, etiqueta, texto):
    return {"color": color, "etiqueta": etiqueta, "texto": texto}


# ── 1) Plazo ─────────────────────────────────────

def senal_plazo(rates, cfg=None, margen=None):
    """¿Alargar a 7D/30D paga más que renovar 1D en el mismo período?"""
    import calculadora
    margen = SENAL_PLAZO_MARGEN if margen is None else margen
    tna_1d = (rates or {}).get("1D")
    if tna_1d is None:
        return None
    extras = []
    for term, tna in sorted((rates or {}).items(), key=lambda kv: label_days(kv[0])):
        dias = label_days(term)
        if dias <= 1 or tna is None:
            continue
        largo = calculadora.ganancia(1_000_000, tna, dias, cfg)["neto"]
        renovando = calculadora.neto_renovando(1_000_000, tna_1d, 1, dias, cfg)
        extra = (largo - renovando) / 1_000_000 * 365 / dias * 100
        extras.append((term, dias, extra))
    if not extras:
        return None
    buenos = [e for e in extras if e[2] >= margen]
    if buenos:
        term, dias, extra = max(buenos, key=lambda e: e[2])
        otros = [f"{t} también suma {_n(x, True)}" for t, _d, x in buenos if t != term]
        texto = (f"{term} rinde {_n(extra, True)} pts de TNA neta más que renovar 1D {dias} días. "
                 f"A cambio, la plata queda {dias} días sin poder sacarla.")
        if otros:
            texto += " " + "; ".join(otros) + "."
        return _senal(VERDE, f"ALARGAR A {term}", texto)
    detalle = " y ".join(f"{t} {_n(x, True)}" for t, _d, x in extras)
    return _senal(AMARILLO, "1D ALCANZA",
                  f"Alargar no compensa: {detalle} pts de TNA neta contra renovar 1D "
                  f"(pido al menos {_n(margen, True)}). 1D te deja la plata libre cada día.")


# ── 2) Spread 7D-1D ──────────────────────────────

def _spreads(rows, desde):
    """7D-1D de cada lectura en la que se leyeron ambos plazos juntos."""
    lotes = {}
    for r in rows or []:
        if r["term"] in ("1D", "7D") and r["ts"] >= desde:
            lotes.setdefault((r["timestamp"], r.get("source", "BYMA")), {})[r["term"]] = r["tna"]
    return [b["7D"] - b["1D"] for b in lotes.values() if "1D" in b and "7D" in b]


def senal_spread(rates, rows, now, ventana_dias=None, min_n=None):
    ventana_dias = ventana_dias or SENAL_VENTANA_DIAS
    min_n = SENAL_SPREAD_MIN_N if min_n is None else min_n
    t1, t7 = (rates or {}).get("1D"), (rates or {}).get("7D")
    if t1 is None or t7 is None:
        return None
    hist = _spreads(rows, now - timedelta(days=ventana_dias))
    if len(hist) < min_n:
        return None
    spread = t7 - t1
    debajo = sum(1 for s in hist if s < spread) / len(hist) * 100
    mediana = sorted(hist)[len(hist) // 2]
    base = f"Spread {_n(spread, True)}"
    ref = f"(mediana {ventana_dias} días {_n(mediana, True)})"
    if debajo >= 75:
        return _senal(VERDE, "SPREAD ALTO",
                      f"{base}: más alto que el {debajo:.0f} % de los últimos {ventana_dias} días {ref}. "
                      "Hoy 7D paga más premio que lo habitual.")
    if debajo <= 25:
        return _senal(ROJO, "SPREAD BAJO",
                      f"{base}: más bajo que el {100 - debajo:.0f} % de los últimos {ventana_dias} días {ref}. "
                      "Hoy 7D casi no paga extra por inmovilizar la plata.")
    return _senal(AMARILLO, "SPREAD NORMAL",
                  f"{base}: dentro de lo habitual {ref}. Ir a 7D paga el premio de siempre.")


# ── 3) Tendencia 1D ──────────────────────────────

def _cierres(rows, term, antes_de):
    """Cierre (última lectura) de cada rueda anterior a `antes_de` (fecha AR iso)."""
    por_dia = {}
    for r in rows or []:
        if r["term"] != term:
            continue
        d = to_ar(r["ts"]).date().isoformat()
        if d < antes_de:
            por_dia[d] = r["tna"]   # rows vienen ordenadas: queda la última
    return [por_dia[d] for d in sorted(por_dia)]


def senal_tendencia(rates, rows, today_iso, term="1D", ruedas=None, min_ruedas=None, pts=None):
    ruedas = ruedas or SENAL_TEND_RUEDAS
    min_ruedas = SENAL_TEND_MIN_RUEDAS if min_ruedas is None else min_ruedas
    pts = SENAL_TEND_PTS if pts is None else pts
    hoy = (rates or {}).get(term)
    if hoy is None:
        return None
    cierres = _cierres(rows, term, today_iso)[-ruedas:]
    if len(cierres) < min_ruedas:
        return None
    prom = sum(cierres) / len(cierres)
    delta = hoy - prom
    serie = cierres + [hoy]
    racha = 0
    for a, b in zip(reversed(serie[:-1]), reversed(serie[1:])):
        if (b < a) == (delta < 0) and b != a:
            racha += 1
        else:
            break
    seguidas = f", {racha} ruedas seguidas" if racha >= 2 and abs(delta) >= pts else ""
    detalle = (f"{_n(hoy)} hoy contra {_n(prom)} de promedio en las últimas "
               f"{len(cierres)} ruedas ({_n(delta, True)} pts{seguidas})")
    if delta <= -pts:
        return _senal(ROJO, f"{term} EN BAJA",
                      f"{detalle}. Si sigue así, cada renovación paga menos: fijar a plazo asegura la tasa de hoy.")
    if delta >= pts:
        return _senal(VERDE, f"{term} EN SUBA",
                      f"{detalle}. Renovar a {term} aprovecha la suba día a día.")
    return _senal(AMARILLO, f"{term} ESTABLE",
                  f"{detalle}. Sin presión para cambiar de plazo.")


# ── 4) Contra billeteras y plazo fijo ────────────

def senal_alternativas(rates, bench, cfg=None, empate=None):
    import comparacion
    empate = SENAL_ALT_EMPATE if empate is None else empate
    if (rates or {}).get("1D") is None or not bench:
        return None
    ops = comparacion.opciones_30d({"1D": rates["1D"]}, bench, cfg)
    cau = next((o for o in ops if o["tipo"] == "caucion"), None)
    rivales = []
    billetera = next((o for o in ops if o["tipo"] == "billetera"), None)
    if billetera:
        rivales.append(billetera)
    pf = next((o for o in ops if o["nombre"] == "Plazo fijo (promedio)"), None)
    if pf:
        rivales.append(pf)
    if not cau or not rivales:
        return None
    mejor = max(rivales, key=lambda o: o["rend_30d"])
    dif = cau["rend_30d"] - mejor["rend_30d"]
    contra = " y ".join(f"{o['nombre']} {_n(o['rend_30d'])} %" for o in rivales)
    detalle = f"1D renovada rinde {_n(cau['rend_30d'])} % neto en 30 días; {contra}"
    if dif > empate:
        return _senal(VERDE, "1D LE GANA A LA BILLETERA",
                      f"{detalle}. Caucionar paga {_n(dif, True)} pts más en el mes.")
    if dif < -empate:
        return _senal(ROJO, f"RINDE MÁS: {mejor['nombre'].upper()}",
                      f"{detalle}. Hoy {mejor['nombre']} paga {_n(-dif, True)} pts más en el mes.")
    return _senal(AMARILLO, "EMPATE CON BILLETERA/PF",
                  f"{detalle}. Diferencia de {_n(dif, True)} pts: casi lo mismo, elegí por comodidad.")


# ── 5) Contra BADLAR (BCRA) ──────────────────────

def senal_badlar(rates, bench, cfg=None, empate=None, hoy=None):
    """Caución 1D renovada (neta) contra un plazo fijo de +$1 millón a tasa BADLAR."""
    import bcra
    import calculadora
    empate = SENAL_BADLAR_EMPATE if empate is None else empate
    tna_1d = (rates or {}).get("1D")
    if tna_1d is None or not bcra.BCRA_ENABLED:
        return None
    b = bcra.dato(bench, "badlar", hoy)
    if not b:
        return None
    cau = calculadora.neto_renovando(1_000_000, tna_1d, 1, 30, cfg) / 1_000_000 * 100
    pf = b["valor"] * 30 / 365
    dif = cau - pf
    detalle = (f"1D renovada rinde {_n(cau)} % neto en 30 días; un plazo fijo de más de $1 millón "
               f"a BADLAR {_n(b['valor'])} % TNA da {_n(pf)} % (BCRA, dato {bcra.fecha_corta(b['fecha'])})")
    if dif > empate:
        return _senal(VERDE, "1D LE GANA A BADLAR",
                      f"{detalle}. Caucionar paga {_n(dif, True)} pts más en el mes y la plata queda libre cada día.")
    if dif < -empate:
        return _senal(ROJO, "BADLAR PAGA MÁS",
                      f"{detalle}. Con más de $1 millón, el plazo fijo paga {_n(-dif, True)} pts más en el mes, "
                      "a cambio de dejar la plata 30 días.")
    return _senal(AMARILLO, "1D IGUAL A BADLAR",
                  f"{detalle}. Diferencia de {_n(dif, True)} pts: la caución empata y te deja la plata libre.")


# ── Armado ───────────────────────────────────────

def calcular(rates, rows, now, bench=None, cfg=None):
    """Lista de señales disponibles con las tasas vigentes `rates`."""
    if not rates:
        return []
    today_iso = to_ar(now).date().isoformat()
    out = [
        senal_plazo(rates, cfg),
        senal_spread(rates, rows, now),
        senal_tendencia(rates, rows, today_iso),
        senal_alternativas(rates, bench, cfg),
        senal_badlar(rates, bench, cfg, hoy=to_ar(now).date()),
    ]
    return [s for s in out if s]


def format_senales(senales, titulo=True):
    if not senales:
        return ""
    lines = ["<b>Señales</b>"] if titulo else []
    for s in senales:
        lines.append(f"{s['color']} <b>[{s['etiqueta']}]</b> {s['texto']}")
    lines.append(f"<i>{AVISO}</i>")
    return "\n".join(lines)


# ── Tablero público ──────────────────────────────

NIVEL = {VERDE: "verde", AMARILLO: "amarillo", ROJO: "rojo"}


def para_tablero(obs, rows, bench=None, vigentes=None, reading=None, cfg=None):
    """Señales para el tablero público (docs/data/dashboard.json).

    Usa los costos de referencia (config_costos() sin estado), nunca los de
    un chat: el tablero es público y solo muestra datos de mercado.

    vigentes: tasas de vigencia.decision_rates de esta corrida (lectura de hoy,
    en horario). Si no hay, se calculan con la última lectura conocida (los
    plazos leídos a esa misma hora) y se marcan como no vigentes, para que el
    tablero muestre las de la última rueda en vez de quedar vacío.
    """
    if not SENALES_ENABLED:
        return None
    import calculadora
    from datetime import datetime
    cfg = cfg or calculadora.config_costos()
    if vigentes and reading:
        rates, as_of = dict(vigentes), reading
    else:
        stamps = [o["timestamp"] for o in (obs or {}).values() if o and o.get("timestamp")]
        if not stamps:
            return {"vigente": False, "as_of": None, "items": [], "aviso": AVISO}
        as_of = max(stamps)
        rates = {t: o["tna"] for t, o in obs.items() if o and o.get("timestamp") == as_of}
    try:
        cuando = datetime.fromisoformat(as_of)
    except (TypeError, ValueError):
        return {"vigente": False, "as_of": None, "items": [], "aviso": AVISO}
    previas = [r for r in rows or [] if r["ts"] <= cuando]
    items = [dict(s, nivel=NIVEL.get(s["color"], "amarillo"))
             for s in calcular(rates, previas, cuando, bench, cfg)]
    return {
        "vigente": bool(vigentes and reading),
        "as_of": as_of,
        "items": items,
        "comision_anual": cfg.get("comision_anual"),
        "aviso": AVISO,
    }


def texto(rates, rows, now, bench=None, cfg=None):
    """Bloque listo para Telegram, o '' si no hay señales (o están apagadas)."""
    if not SENALES_ENABLED:
        return ""
    return format_senales(calcular(rates, rows, now, bench, cfg))
