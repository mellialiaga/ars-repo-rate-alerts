"""Reglas conservadoras para comparar cauciones sin confundir datos con ofertas."""
from datetime import datetime, timedelta
from math import isfinite
from html import escape

from comun import label_days, to_ar

MAX_AGE = timedelta(minutes=25)
NO_CURRENT = ("Sin tasa vigente de BYMA para los plazos exactos consultados. "
              "No se emite una comparación. Confirmá las puntas en tu bróker.")


def decision_rates(observations, observed_terms, reading, now):
    """Exige lectura de esta consulta, misma rueda y vencimiento exacto."""
    if not reading or now.tzinfo is None:
        return {}
    local = to_ar(now)
    if local.weekday() >= 5 or not 11 <= local.hour < 17:
        return {}
    out = {}
    for term, obs in observations.items():
        if not obs or obs.get("timestamp") != reading:
            continue
        try:
            ts = datetime.fromisoformat(reading)
            days = label_days(term)
            tna = obs["tna"]
            if (ts.tzinfo is not None and to_ar(ts).date() == local.date()
                    and timedelta() <= now - ts < MAX_AGE
                    and days > 0 and (observed_terms or {}).get(term, days) == days
                    and isfinite(tna)):
                out[term] = tna
        except (ValueError, KeyError, TypeError):
            continue
    return out


def format_status(terms, rates, observations, now):
    """Muestra por separado la TNA vigente y la hora de la última lectura BYMA."""
    lines = ["<b>Vigencia BYMA por plazo</b>"]
    for term in terms:
        stamp = (observations.get(term) or {}).get("timestamp")
        time = None
        if stamp:
            try:
                ts = datetime.fromisoformat(stamp)
                if ts.tzinfo is not None and ts <= now:
                    time = to_ar(ts).strftime("%d/%m %H:%M")
            except (TypeError, ValueError):
                pass
        if term in rates:
            tna = f"{rates[term]:.2f}".replace(".", ",")
            status = f"{tna}% TNA · lectura {time} (AR)" if time else f"{tna}% TNA"
        else:
            status = "Sin tasa vigente"
            if time:
                status += f" · última lectura {time} (AR)"
        lines.append(f"<b>{escape(term)}</b>: {status}")
    return "\n".join(lines)
