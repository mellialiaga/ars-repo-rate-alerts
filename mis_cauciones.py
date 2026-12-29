# -*- coding: utf-8 -*-
"""
Tus cauciones (/caucion y /cauciones).

Cada chat puede anotar las cauciones que hizo en su bróker:

    /caucion 1.000.000 1D 23,1          (hoy)
    /caucion 1.000.000 7D 24,5 22/12    (con fecha)
    /caucion 1D 23,1                    (con el monto de /monto)

y el bot las compara con el mercado:

- la tasa promedio de BYMA de ese día para ese plazo (el histórico del bot);
- cuánto habrías ganado neto a esa tasa promedio, con tu comisión;
- en una caución de más de 4 días ya vencida, cuánto habrías ganado
  renovando a 1 día con el promedio de BYMA de cada día;
- la ganancia neta acumulada (cobrada y a cobrar) con tu comisión.

Las cauciones se guardan sólo en el estado cifrado del bot
(state["cauciones_por_chat"], data/state.enc con PSA_STATE_KEY). No van al
tablero público ni al histórico.
"""

import re
from datetime import date, datetime, timedelta

import calculadora
from calculadora import fmt_pesos, fmt_pct_ar
from comun import to_ar

MAX_POR_CHAT = 500
LISTA_MAX = 10

USO = (
    "<b>Anotá una caución que hiciste</b>\n"
    "/caucion 1.000.000 1D 23,1 – monto, plazo y TNA (fecha de hoy)\n"
    "/caucion 1.000.000 7D 24,5 22/12 – con otra fecha\n"
    "/caucion 1D 23,1 – usa tu monto de /monto\n"
    "/cauciones – tus cauciones contra el promedio de BYMA\n"
    "/caucion borrar 3 – borra la #3 (o /caucion borrar ultima)\n\n"
    "Las anoto en la próxima corrida (cada 10 min, lun a vie de 11 a 17 hs). "
    "Telegram guarda los mensajes 24 horas: si me escribís un viernes a la "
    "noche, mandámela el lunes con la fecha."
)


# ── Lectura del comando ──────────────────────────

_FECHA = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")
_PLAZO = re.compile(r"^(\d{1,3})(d|dia|dias|día|días)$")


def _parse_fecha(token, hoy):
    t = token.lower()
    if t == "hoy":
        return hoy
    if t == "ayer":
        return hoy - timedelta(days=1)
    m = _FECHA.match(t)
    if not m:
        return None
    d, mes, anio = int(m.group(1)), int(m.group(2)), m.group(3)
    if anio is None:
        y = hoy.year
    else:
        y = int(anio) + (2000 if len(anio) == 2 else 0)
    try:
        f = date(y, mes, d)
    except ValueError:
        return None
    if anio is None and f > hoy:
        # "28/12" escrito el 2/1 es del año anterior.
        try:
            f = date(y - 1, mes, d)
        except ValueError:
            return None
    return f


def _parse_tasa(token):
    t = token.replace("%", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if 0 < v < 1000 else None


def parse(args, hoy, monto_guardado=None):
    """
    Devuelve ({"fecha", "monto", "dias", "tna"}, None) o (None, error).
    `hoy` es la fecha (AR) en que se mandó el mensaje.
    """
    fecha, dias, tasa, numeros = None, None, None, []
    for a in args:
        low = a.lower()
        if fecha is None and (low in ("hoy", "ayer") or _FECHA.match(low)):
            fecha = _parse_fecha(low, hoy)
            if fecha is None:
                return None, f"No entendí la fecha «{a}». Usá día/mes, por ejemplo 22/12."
            continue
        m = _PLAZO.match(low)
        if m and dias is None:
            dias = int(m.group(1))
            continue
        if "%" in a and tasa is None:
            tasa = _parse_tasa(a)
            if tasa is None:
                return None, f"No entendí la tasa «{a}». Ejemplo: 23,1"
            continue
        numeros.append(a)

    if dias is None:
        return None, "Falta el plazo, con una D al final. Ejemplo: /caucion 1.000.000 1D 23,1"
    if not 1 <= dias <= 365:
        return None, "El plazo tiene que ser de 1 a 365 días."

    monto = None
    if tasa is None:
        if not numeros:
            return None, "Falta la TNA. Ejemplo: /caucion 1.000.000 1D 23,1"
        tasa = _parse_tasa(numeros.pop())
        if tasa is None:
            return None, "No entendí la TNA. Ejemplo: /caucion 1.000.000 1D 23,1"
    if numeros:
        monto = calculadora.parse_monto("".join(numeros))
        if monto is None:
            return None, f"No entendí el monto «{' '.join(numeros)}». Ejemplo: /caucion 1.000.000 1D 23,1"
    else:
        monto = monto_guardado
    if not monto:
        return None, "Falta el monto. Ejemplo: /caucion 1.000.000 1D 23,1 (o guardalo con /monto)."
    if not 0 < tasa < 200:
        return None, "La TNA tiene que ser un % anual, por ejemplo 23,1."

    fecha = fecha or hoy
    if fecha > hoy:
        return None, "La fecha no puede ser futura."
    if (hoy - fecha).days > 366:
        return None, "Sólo anoto cauciones del último año."
    return {"fecha": fecha.isoformat(), "monto": round(monto, 2), "dias": dias, "tna": round(tasa, 4)}, None


# ── Guardado ─────────────────────────────────────

def lista(state, chat_id):
    return (state.get("cauciones_por_chat") or {}).get(str(chat_id)) or []


def agregar(state, chat_id, registro, cargada_iso=None):
    """Agrega la caución al chat y devuelve (registro con id, error)."""
    todas = state.setdefault("cauciones_por_chat", {})
    mias = todas.setdefault(str(chat_id), [])
    if len(mias) >= MAX_POR_CHAT:
        return None, f"Ya tenés {MAX_POR_CHAT} cauciones anotadas. Borrá alguna con /caucion borrar N."
    nuevo = dict(registro)
    nuevo["id"] = max((c.get("id", 0) for c in mias), default=0) + 1
    if cargada_iso:
        nuevo["cargada"] = cargada_iso
    mias.append(nuevo)
    return nuevo, None


def borrar(state, chat_id, que):
    """
    que: número, 'ultima' o 'todas'. Devuelve el texto de respuesta.
    'todas' pide confirmación con 'todas si'.
    """
    mias = lista(state, chat_id)
    if not mias:
        return "No tenés cauciones anotadas."
    q = [x.lower() for x in que]
    if not q:
        return "¿Cuál? Ejemplo: /caucion borrar 3 o /caucion borrar ultima."
    if q[0] in ("ultima", "última"):
        c = max(mias, key=lambda x: x.get("id", 0))
    elif q[0] in ("todas", "todo"):
        if len(q) < 2 or q[1] not in ("si", "sí"):
            return (f"Eso borra tus {len(mias)} cauciones y no se puede deshacer. "
                    "Si querés, mandá /cauciones borrar todas si")
        state["cauciones_por_chat"].pop(str(chat_id), None)
        return f"Listo, borré tus {len(mias)} cauciones."
    else:
        try:
            n = int(q[0].lstrip("#"))
        except ValueError:
            return f"No entendí «{que[0]}». Ejemplo: /caucion borrar 3"
        c = next((x for x in mias if x.get("id") == n), None)
        if c is None:
            return f"No tenés una caución #{n}. Mirá la lista con /cauciones."
    mias.remove(c)
    return f"Listo, borré la #{c['id']} ({_corta(c)})."


# ── Mercado ──────────────────────────────────────

def plazo_byma(dias):
    """Plazo del histórico que representa a una caución de `dias` días."""
    if 1 <= dias <= 4:
        return "1D"  # el bot toma el plazo más corto (3 o 4 días en viernes y feriados)
    if 6 <= dias <= 8:
        return "7D"
    if 27 <= dias <= 33:
        return "30D"
    return None


def promedios_diarios(rows, term):
    """{fecha_iso (AR): (promedio, lecturas)} del plazo pedido."""
    acum = {}
    for r in rows:
        if r["term"] != term:
            continue
        d = to_ar(r["ts"]).date().isoformat()
        s = acum.setdefault(d, [0.0, 0])
        s[0] += r["tna"]
        s[1] += 1
    return {d: (s[0] / s[1], s[1]) for d, s in acum.items()}


def renovar_1d(monto, fecha, dias, diarios_1d, cfg):
    """
    Neto que daba renovar a 1 día, capital e intereses, desde `fecha` hasta el
    vencimiento, con el promedio 1D de BYMA de cada día. None si faltan datos
    (el primer día sin dato o un hueco de más de 5 días, como un fin de semana largo).
    """
    inicio = date.fromisoformat(fecha)
    fin = inicio + timedelta(days=dias)
    dias_con_dato = sorted(d for d in diarios_1d if inicio.isoformat() <= d < fin.isoformat())
    if not dias_con_dato or dias_con_dato[0] != inicio.isoformat():
        return None
    capital = monto
    for i, d in enumerate(dias_con_dato):
        sig = date.fromisoformat(dias_con_dato[i + 1]) if i + 1 < len(dias_con_dato) else fin
        n = (sig - date.fromisoformat(d)).days
        if n > 5:
            return None
        capital += calculadora.ganancia(capital, diarios_1d[d][0], n, cfg)["neto"]
    return capital - monto


def analizar(c, rows, cfg, hoy, diarios=None):
    """Números de una caución contra el mercado."""
    diarios = diarios if diarios is not None else {}
    term = plazo_byma(c["dias"])
    fin = date.fromisoformat(c["fecha"]) + timedelta(days=c["dias"])
    out = {
        "neto": calculadora.ganancia(c["monto"], c["tna"], c["dias"], cfg)["neto"],
        "vence": fin,
        "vencida": fin <= hoy,
        "term": term,
        "byma": None,
        "lecturas": 0,
        "dif_pts": None,
        "dif_pesos": None,
        "renovar": None,
        "renovar_sin_datos": False,
    }
    if term:
        if term not in diarios:
            diarios[term] = promedios_diarios(rows, term)
        prom = diarios[term].get(c["fecha"])
        if prom:
            out["byma"], out["lecturas"] = prom
            out["dif_pts"] = c["tna"] - prom[0]
            out["dif_pesos"] = out["neto"] - calculadora.ganancia(c["monto"], prom[0], c["dias"], cfg)["neto"]
    if c["dias"] > 4 and out["vencida"]:
        if "1D" not in diarios:
            diarios["1D"] = promedios_diarios(rows, "1D")
        r = renovar_1d(c["monto"], c["fecha"], c["dias"], diarios["1D"], cfg)
        out["renovar"] = r
        out["renovar_sin_datos"] = r is None
    return out


# ── Textos ───────────────────────────────────────

def _dm(iso_o_fecha):
    f = date.fromisoformat(iso_o_fecha) if isinstance(iso_o_fecha, str) else iso_o_fecha
    return f.strftime("%d/%m")


def _pts(x):
    return f"{x:+.2f}".replace(".", ",") + " pts"


def _corta(c):
    return f"{_dm(c['fecha'])}, {fmt_pesos(c['monto'])} a {c['dias']}D al {fmt_pct_ar(c['tna'])}"


def _linea_mercado(c, a, hoy):
    if not a["term"]:
        return "     no sigo ese plazo en BYMA (sigo 1, 7 y 30 días)"
    if a["byma"] is None:
        return f"     sin datos de BYMA {a['term']} del {_dm(c['fecha'])}"
    parcial = " (hasta ahora)" if c["fecha"] == hoy.isoformat() else ""
    signo = "más" if a["dif_pesos"] >= 0 else "menos"
    return (f"     BYMA {a['term']} promedio del día{parcial}: {fmt_pct_ar(a['byma'])} "
            f"({_pts(a['dif_pts'])}, {fmt_pesos(abs(a['dif_pesos']))} {signo})")


def _linea_renovar(a):
    if a["renovar_sin_datos"]:
        return "     renovando a 1 día: no lo calculo, me faltan días de BYMA 1D en ese período"
    if a["renovar"] is None:
        return None
    dif = a["neto"] - a["renovar"]
    quien = "a favor de la tuya" if dif >= 0 else "a favor de renovar"
    return f"     renovando a 1 día: {fmt_pesos(a['renovar'])} ({fmt_pesos(abs(dif))} {quien})"


def format_alta(c, rows, cfg, hoy):
    a = analizar(c, rows, cfg, hoy)
    estado = "vencida" if a["vencida"] else "vence"
    lines = [
        f"Anoté tu caución #{c['id']}: {_corta(c)}.",
        f"Ganás <b>{fmt_pesos(a['neto'])}</b> neto ({estado} el {_dm(a['vence'])}), "
        f"con comisión {fmt_pct_ar(cfg['comision_anual'])} anual.",
    ]
    if a["byma"] is not None:
        parcial = " hasta ahora" if c["fecha"] == hoy.isoformat() else ""
        lado = "arriba" if a["dif_pts"] >= 0 else "abajo"
        signo = "más" if a["dif_pesos"] >= 0 else "menos"
        pts = f"{abs(a['dif_pts']):.2f}".replace(".", ",")
        lines += ["", f"BYMA {a['term']} del {_dm(c['fecha'])}{parcial}: promedio {fmt_pct_ar(a['byma'])} "
                      f"({a['lecturas']} lecturas). Tu tasa está {pts} puntos {lado}: "
                      f"{fmt_pesos(abs(a['dif_pesos']))} {signo} que al promedio."]
    elif a["term"]:
        lines += ["", f"No tengo lecturas de BYMA {a['term']} del {_dm(c['fecha'])} para comparar."]
    else:
        lines += ["", "No sigo ese plazo en BYMA (sigo 1, 7 y 30 días), así que no la comparo."]
    ren = _linea_renovar(a)
    if ren:
        lines.append("R" + ren.strip()[1:])
    lines += ["", f"Ver todas: /cauciones · Borrarla: /caucion borrar {c['id']}"]
    return "\n".join(lines)


def format_lista(mias, rows, cfg, hoy):
    if not mias:
        return "Todavía no anotaste cauciones.\n\n" + USO
    diarios = {}
    orden = sorted(mias, key=lambda x: (x["fecha"], x.get("id", 0)), reverse=True)
    cobrado = a_cobrar = dif_total = 0.0
    comparadas = 0
    detalle = []
    for i, c in enumerate(orden):
        a = analizar(c, rows, cfg, hoy, diarios)
        if a["vencida"]:
            cobrado += a["neto"]
        else:
            a_cobrar += a["neto"]
        if a["dif_pesos"] is not None:
            dif_total += a["dif_pesos"]
            comparadas += 1
        if i < LISTA_MAX:
            estado = "vencida" if a["vencida"] else f"vence {_dm(a['vence'])}"
            detalle.append(f"<b>#{c['id']}</b> {_corta(c)} → {fmt_pesos(a['neto'])} neto ({estado})")
            detalle.append(_linea_mercado(c, a, hoy))
            ren = _linea_renovar(a)
            if ren:
                detalle.append(ren)

    lines = [f"<b>Tus cauciones</b> ({len(mias)})",
             f"Neto cobrado: <b>{fmt_pesos(cobrado)}</b> · a cobrar: {fmt_pesos(a_cobrar)}"]
    if comparadas:
        lado = "arriba" if dif_total >= 0 else "abajo"
        lines.append(f"Contra el promedio de BYMA de cada día: {fmt_pesos(abs(dif_total))} {lado} "
                     f"({comparadas} comparadas)")
    lines += [""] + detalle
    if len(mias) > LISTA_MAX:
        lines.append(f"… y {len(mias) - LISTA_MAX} más viejas (cuentan en los totales).")
    lines += ["", calculadora.describir_costos(cfg),
              "El promedio de BYMA es el del mercado; la tasa del bróker para colocar suele quedar un poco abajo.",
              "Borrar: /caucion borrar N"]
    return "\n".join(lines)


def para_resumen(mias, rows, cfg, hoy):
    """
    Bloque para el resumen diario: las cauciones de hoy contra el promedio del
    día y las que vencen hoy. None si no hay nada que contar.
    """
    hoy_iso = hoy.isoformat()
    diarios = {}
    lines = []
    for c in sorted(mias, key=lambda x: x.get("id", 0)):
        fin = date.fromisoformat(c["fecha"]) + timedelta(days=c["dias"])
        if c["fecha"] != hoy_iso and fin != hoy:
            continue
        a = analizar(c, rows, cfg, hoy, diarios)
        estado = "vence hoy" if fin == hoy else f"vence {_dm(fin)}"
        lines.append(f"<b>#{c['id']}</b> {_corta(c)} → {fmt_pesos(a['neto'])} neto ({estado})")
        if c["fecha"] == hoy_iso:
            lines.append(_linea_mercado(c, a, hoy).replace(" (hasta ahora)", ""))
        ren = _linea_renovar(a)
        if ren:
            lines.append(ren)
    if not lines:
        return None
    return "<b>Tus cauciones</b>\n" + "\n".join(lines) + "\nTodas: /cauciones"


def fecha_mensaje(enviado):
    """Fecha AR de un datetime con zona (o hoy si no hay)."""
    if isinstance(enviado, datetime):
        return to_ar(enviado).date()
    return None
