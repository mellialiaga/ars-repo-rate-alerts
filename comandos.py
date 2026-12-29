# -*- coding: utf-8 -*-
"""
Comandos de Telegram (/tasa, /calcular, /comparar, /caucion, /dolar, /resumen, /umbral, /ayuda).

El bot corre en GitHub Actions, no en un servidor siempre prendido, así que
no puede contestar al instante. En cada corrida programada (cada 10 minutos,
lunes a viernes de 11 a 17 hs AR) lee los mensajes pendientes con getUpdates
y los contesta. Telegram guarda los mensajes pendientes 24 horas.

Sólo se contesta a los chats configurados en TG_CHAT_ID / USERS_JSON; el
resto se ignora sin responder.
"""

import logging
from datetime import datetime, timezone

import requests

from comun import now_utc, fmt_pct, to_ar
import senales

log = logging.getLogger("caucion")

HELP_TEXT = (
    "<b>PSA Caucion Bot · Comandos</b>\n"
    "/tasa – tasas actuales de cada plazo\n"
    "/calcular 1.000.000 – cuánto ganás neto con ese monto (o con el de /monto)\n"
    "/monto 1.000.000 – guardar tu monto para /calcular y /comparar\n"
    "/comision bullmarket o /comision 1,5 – tu perfil de costos (/comision lista)\n"
    "/comparar – ¿conviene caucionar? vs plazo fijo, billeteras y fondos\n"
    "/caucion 1.000.000 1D 23,1 – anotar una caución que hiciste (monto, plazo, TNA)\n"
    "/cauciones – tus cauciones contra el promedio de BYMA y tu ganancia neta\n"
    "/senales – qué conviene hoy, con semáforo: plazo, spread, tendencia y alternativas\n"
    "/dolar – oficial, MEP, CCL y blue (/dolar salto 2 cambia el aviso)\n"
    "/resumen – cómo viene el día contra ayer\n"
    "/horarios – a qué hora suele estar más alta la tasa (y si ya aprendí)\n"
    "/umbral – ver o cambiar los umbrales fijos de alerta\n"
    "/sensibilidad – cuánto se tiene que alejar la tasa de lo normal para avisar\n"
    "/ruido y /sirvio – tu opinión sobre el último aviso\n"
    "/ayuda – esta ayuda\n\n"
    "Contesto en la próxima corrida (cada 10 min, lun–vie de 11 a 17 hs)."
)


def fetch_updates(token, offset=None, get=None):
    get = get or requests.get
    params = {"timeout": 0, "allowed_updates": '["message","callback_query"]'}
    if offset is not None:
        params["offset"] = offset
    try:
        r = get(f"https://api.telegram.org/bot{token}/getUpdates", params=params, timeout=15)
        if r.status_code == 409:
            log.warning("getUpdates 409: el bot tiene un webhook activo; los comandos no se leen.")
            return []
        r.raise_for_status()
        data = r.json()
        return data.get("result", []) if data.get("ok") else []
    except Exception as e:
        log.warning("No se pudieron leer comandos de Telegram: %s", type(e).__name__)
        return []


def parse_command(text):
    """'/umbral@MiBot 1D 30' -> ('umbral', ['1D', '30'])"""
    text = (text or "").strip()
    if not text.startswith("/"):
        return None, []
    parts = text.split()
    cmd = parts[0][1:].split("@", 1)[0].lower()
    return cmd, parts[1:]


def apply_umbral(args, state, terms):
    """
    Aplica /umbral sobre state["threshold_overrides"].
    Devuelve (cambió, mensaje de error o None).
    """
    if not args:
        return False, None
    ov = state.setdefault("threshold_overrides", {})
    if args[0].lower() == "reset":
        state["threshold_overrides"] = {}
        return True, None

    term = args[0].upper()
    if not term.endswith("D"):
        term += "D"
    if term not in terms:
        return False, f"No conozco el plazo {args[0]}. Usá uno de: {', '.join(terms)}."
    rest = [a.lower() for a in args[1:]]
    if not rest:
        return False, "Falta el valor. Ejemplo: /umbral 1D 30"

    if rest[0] in ("off", "apagar", "no"):
        ov[term] = {"sube": None, "baja": None, "off": True}
        return True, None
    if rest[0] in ("auto", "adaptativo"):
        ov[term] = {"sube": None, "baja": None}
        return True, None

    kind = "sube"
    if rest[0] in ("baja", "abajo", "menos", "sube", "arriba", "mas", "más"):
        kind = "baja" if rest[0] in ("baja", "abajo", "menos") else "sube"
        rest = rest[1:]
    if not rest:
        return False, "Falta el valor. Ejemplo: /umbral 7D baja 25"
    try:
        value = float(rest[0].replace("%", "").replace(",", "."))
    except ValueError:
        return False, f"No entendí el valor «{rest[0]}». Ejemplo: /umbral 1D 30"
    if not 0 < value < 1000:
        return False, "El valor tiene que ser una TNA en %, por ejemplo 30."
    ov.setdefault(term, {})[kind] = value
    return True, None


def format_tasa(rates, band_1d=None, hora=None, as_of=None, current_iso=None, observed_terms=None):
    """
    as_of: {plazo: datetime (hora AR) de la observación}. Un valor que no es de
    esta corrida (current_iso) se muestra con su fecha y hora, para que un dato
    del viernes no parezca de hoy.
    """
    title = "<b>Tasas de caución (TNA)</b>"
    if hora:
        title += f" · {hora} hs"
    lines = [title]
    current = None
    if current_iso:
        try:
            current = to_ar(datetime.fromisoformat(current_iso))
        except ValueError:
            current = None
    stale_any = False
    for t, v in rates.items():
        when = (as_of or {}).get(t)
        is_current = when is not None and current is not None and when == current
        extra = f"  {senales.band_tag(band_1d)}" if t == "1D" and band_1d and v is not None and (is_current or as_of is None) else ""
        real = (observed_terms or {}).get(t)
        try:
            real_days = int(str(t).upper().rstrip("D"))
        except ValueError:
            real_days = None
        plazo = f" (plazo {real} días)" if real and is_current and real != real_days else ""
        age = ""
        if v is not None and when is not None and not is_current:
            age = f"  <i>(dato del {when.strftime('%d/%m %H:%M')})</i>"
            stale_any = True
        lines.append(f"<b>{t}{plazo}:</b> {fmt_pct(v)}{extra}{age}")
    if stale_any:
        lines.append("<i>No hay lectura nueva de BYMA en esta corrida.</i>")
    return "\n".join(lines)


def extract_feedback(updates, allowed_chat_ids):
    """
    Respuestas a los botones "Me sirvió" / "Fue ruido".
    Devuelve [{"chat_id", "message_id", "callback_id", "alert_id", "value"}].
    """
    allowed = {str(c) for c in allowed_chat_ids if c}
    out = []
    for upd in updates:
        cq = upd.get("callback_query")
        if not cq:
            continue
        msg = cq.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        if chat_id not in allowed:
            continue
        parts = str(cq.get("data", "")).split(":")
        if len(parts) != 3 or parts[0] != "fb" or parts[2] not in ("up", "down"):
            continue
        out.append({
            "chat_id": chat_id,
            "message_id": msg.get("message_id"),
            "callback_id": cq.get("id"),
            "alert_id": parts[1],
            "value": parts[2],
        })
    return out


def handle_updates(updates, allowed_chat_ids, handlers, now=None):
    """
    updates: resultado de getUpdates.
    handlers: dict comando -> función(args) que devuelve el texto de respuesta.
    Devuelve (respuestas [(chat_id, texto)], próximo offset o None).
    """
    now = now or now_utc()
    allowed = {str(c) for c in allowed_chat_ids if c}
    replies = []
    next_offset = None

    for upd in updates:
        uid = upd.get("update_id")
        if isinstance(uid, int):
            next_offset = max(next_offset or 0, uid + 1)
        msg = upd.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        if not chat_id or chat_id not in allowed:
            if chat_id:
                log.info("Comando ignorado de un chat no autorizado")
            continue
        lineas = command_lines(msg.get("text"))
        if not lineas:
            continue
        sent_at = msg.get("date")
        enviado = (datetime.fromtimestamp(sent_at, timezone.utc)
                   if isinstance(sent_at, (int, float)) else None)
        lote = len(lineas) > 1
        textos = [run_command(linea, handlers, chat_id, enviado, lote) for linea in lineas]

        # Si el mensaje tiene más de 15 minutos, se aclara a qué hora llegó.
        prefijo = ""
        if enviado is not None:
            age_min = (now - enviado).total_seconds() / 60
            if age_min > 15:
                hora = to_ar(enviado).strftime("%d/%m %H:%M")
                prefijo = f"<i>Sobre tu mensaje del {hora}:</i>\n"
        for chunk in join_replies(textos, "\n" if lote else "\n\n"):
            replies.append((chat_id, prefijo + chunk))

    return replies, next_offset


MAX_LINEAS = 20
MAX_CHARS = 3500  # Telegram corta en 4096


def command_lines(text):
    """
    Un mensaje con dos o más líneas que empiezan con / se toma como varios
    comandos (por ejemplo, seis /caucion pegadas juntas). Si no, el mensaje
    entero es un solo comando, como siempre.
    """
    text = (text or "").strip()
    if not text.startswith("/"):
        return []
    lineas = [l.strip() for l in text.splitlines() if l.strip().startswith("/")]
    if len(lineas) >= 2:
        return lineas[:MAX_LINEAS]
    return [text]


def run_command(text, handlers, chat_id, enviado=None, lote=False):
    cmd, args = parse_command(text)
    if cmd == "start":
        cmd = "ayuda"
    handler = handlers.get(cmd)
    if handler is None:
        return f"No conozco /{cmd}.\n\n{HELP_TEXT}"
    if getattr(handler, "con_fecha", False):
        # Comandos que necesitan cuándo se mandó el mensaje (/caucion).
        # En lote (varias líneas) la respuesta es corta.
        return handler(args, chat_id=chat_id, enviado=enviado, lote=lote)
    if getattr(handler, "con_chat", False):
        # Comandos con datos por persona (/monto, /calcular, /comparar).
        return handler(args, chat_id=chat_id)
    return handler(args)


def join_replies(textos, sep="\n\n"):
    """Junta las respuestas de varios comandos en la menor cantidad de mensajes."""
    out, actual = [], ""
    for t in textos:
        if actual and len(actual) + len(t) + len(sep) > MAX_CHARS:
            out.append(actual)
            actual = ""
        actual = f"{actual}{sep}{t}" if actual else t
    if actual:
        out.append(actual)
    return out


def con_chat(fn):
    """Marca un handler que necesita saber qué chat escribió."""
    fn.con_chat = True
    return fn


def con_fecha(fn):
    """Marca un handler que necesita el chat y la hora en que se mandó el mensaje."""
    fn.con_chat = True
    fn.con_fecha = True
    return fn


def split_calcular(args, terms):
    """
    '/calcular 1.000.000 7D' -> (monto o None, [plazos], error o None).
    Un argumento que termina en D (o d) es un plazo; el resto, el monto.
    """
    import calculadora
    monto, plazos, texto_monto = None, [], []
    for a in args:
        if a.upper().endswith("D") and a[:-1].isdigit():
            t = a.upper()
            if t not in terms:
                return None, [], f"Sigo los plazos {', '.join(terms)}. Probá con uno de esos."
            plazos.append(t)
        else:
            texto_monto.append(a)
    if texto_monto:
        monto = calculadora.parse_monto("".join(texto_monto))
        if monto is None:
            return None, [], f"No entendí el monto «{' '.join(texto_monto)}». Ejemplo: /calcular 1.000.000"
    return monto, plazos, None
