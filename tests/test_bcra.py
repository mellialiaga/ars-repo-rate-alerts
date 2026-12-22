# -*- coding: utf-8 -*-
"""Datos oficiales del BCRA (datos simulados, sin red)."""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bcra  # noqa: E402
import comparacion  # noqa: E402
import dolar  # noqa: E402
import senales  # noqa: E402
import comun  # noqa: E402
from comun import AR_TZ  # noqa: E402

HOY = date(2026, 12, 22)
COSTOS = {"comision_anual": 1.0, "derecho_mercado": 0.045, "garantias": 0.045, "iva": 21.0,
          "origen": "prueba"}

# Respuestas reales de la API v4.0, recortadas.
SERIES = {
    7: [("2026-12-17", 23.9375), ("2026-12-18", 22.8125)],
    12: [("2026-12-17", 21.8), ("2026-12-18", 21.9)],
    44: [("2026-12-18", 24.5)],
    5: [("2026-12-19", 1621.4), ("2026-12-21", 1627.8935)],
}


def setUpModule():
    # Las pruebas no dependen del reloj real: "hoy" es el 22/12/2026.
    comun.fijar_reloj(datetime(2026, 12, 22, 12, tzinfo=AR_TZ))


def tearDownModule():
    comun.fijar_reloj(None)


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.data


def serie(vid):
    return {"status": 200, "metadata": {"resultset": {"count": 2, "offset": 0, "limit": 1000}},
            "results": [{"idVariable": vid, "detalle": [
                {"fecha": f, "valor": v} for f, v in reversed(SERIES[vid])]}]}


def get_ok(url, timeout=0, **kw):
    if "api.bcra.gob.ar" in url:
        vid = int(url.split("/monetarias/")[1].split("?")[0])
        return Resp(serie(vid))
    return Resp([])


def get_caido(url, timeout=0, **kw):
    if "api.bcra.gob.ar" in url:
        raise ConnectionError("SSL: certificate verify failed")
    return Resp([])


def bench_con_bcra(**extra):
    b = {"plazo_fijo": {"tna_promedio": 20.0, "tna_max": 22.0, "entidad_max": "Banco X", "n_bancos": 3},
         "inflacion": {"mensual": 1.5, "fecha": "2026-11-30"},
         "bcra": bcra.fetch(get_ok, hoy=HOY)}
    b.update(extra)
    return b


class TestParse(unittest.TestCase):
    def test_toma_el_ultimo_dato_y_el_anterior(self):
        s = bcra.parse_serie(serie(7))
        self.assertEqual(s["valor"], 22.8125)
        self.assertEqual(s["fecha"], "2026-12-18")
        self.assertEqual(s["anterior"], 23.9375)

    def test_respuestas_raras_no_rompen(self):
        for data in (None, [], {}, {"results": None}, {"results": [{"detalle": [{"fecha": "x", "valor": "y"}]}]},
                     [{"fecha": "2026-11-30", "valor": 1.5}]):
            self.assertIsNone(bcra.parse_serie(data))

    def test_fetch_pide_cada_variable_con_ventana(self):
        urls = []

        def get(url, timeout=0, **kw):
            urls.append(url)
            return get_ok(url)
        out = bcra.fetch(get, hoy=HOY)
        self.assertEqual(set(out["variables"]), {"badlar", "plazo_fijo_30d", "tamar", "mayorista"})
        self.assertTrue(all("v4.0/monetarias/" in u and "hasta=2026-12-22" in u for u in urls))
        self.assertEqual(out["variables"]["mayorista"]["valor"], 1627.8935)

    def test_si_el_bcra_no_responde_devuelve_none(self):
        self.assertIsNone(bcra.fetch(get_caido, hoy=HOY))

    def test_una_variable_caida_no_tumba_las_otras(self):
        def get(url, timeout=0, **kw):
            if "/monetarias/7?" in url:
                return Resp({}, 500)
            return get_ok(url)
        out = bcra.fetch(get, hoy=HOY)
        self.assertNotIn("badlar", out["variables"])
        self.assertIn("plazo_fijo_30d", out["variables"])

    def test_merge_conserva_el_ultimo_dato_bueno(self):
        viejo = bcra.fetch(get_ok, hoy=HOY)
        nuevo = {"fuente": "BCRA", "variables": {"tamar": {"valor": 25.0, "fecha": "2026-12-19"}}}
        m = bcra.merge(nuevo, viejo)
        self.assertEqual(m["variables"]["tamar"]["valor"], 25.0)
        self.assertEqual(m["variables"]["badlar"]["valor"], 22.8125)
        self.assertEqual(bcra.merge(None, viejo)["variables"], viejo["variables"])

    def test_dato_viejo_no_se_usa(self):
        b = bench_con_bcra()
        self.assertIsNotNone(bcra.dato(b, "badlar", hoy=HOY))
        self.assertIsNone(bcra.dato(b, "badlar", hoy=date(2027, 1, 10)))


class TestComparacion(unittest.TestCase):
    def test_plazo_fijo_promedio_sale_del_bcra(self):
        b = comparacion.apply_overrides(bench_con_bcra())
        self.assertEqual(b["plazo_fijo"]["tna_promedio"], 21.9)
        self.assertEqual(b["plazo_fijo"]["fuente"], "BCRA")
        self.assertEqual(b["plazo_fijo"]["tna_promedio_pizarras"], 20.0)
        self.assertEqual(b["plazo_fijo"]["entidad_max"], "Banco X")

    def test_sin_bcra_queda_argentinadatos(self):
        b = comparacion.apply_overrides(bench_con_bcra(bcra=None))
        self.assertEqual(b["plazo_fijo"]["tna_promedio"], 20.0)
        self.assertEqual(b["plazo_fijo"]["fuente"], "ArgentinaDatos")

    def test_override_manual_gana(self):
        os.environ["PLAZO_FIJO_TNA"] = "19"
        try:
            b = comparacion.apply_overrides(bench_con_bcra())
        finally:
            del os.environ["PLAZO_FIJO_TNA"]
        self.assertEqual(b["plazo_fijo"]["tna_promedio"], 19.0)

    def test_get_benchmarks_con_bcra_caido_conserva_el_cache(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "benchmarks.json")
            comparacion.get_benchmarks(ruta, get=get_ok)
            later = datetime(2030, 1, 1, tzinfo=AR_TZ)
            b = comparacion.get_benchmarks(ruta, get=get_caido, now=later)
            self.assertEqual(b["bcra"]["variables"]["badlar"]["valor"], 22.8125)

    def test_comparar_suma_badlar_y_la_fuente(self):
        b = comparacion.apply_overrides(bench_con_bcra())
        import unittest.mock as m
        with m.patch.object(bcra, "now_utc", return_value=datetime(2026, 12, 22, 12, tzinfo=AR_TZ)):
            txt = comparacion.format_conviene({"1D": 22.81}, b, COSTOS)
            chico = comparacion.format_conviene({"1D": 22.81}, b, COSTOS, monto=500_000)
            cmp = comparacion.compare({"1D": 22.81}, b)
        self.assertIn("Plazo fijo +$1 millón (BADLAR)", txt)
        self.assertIn("Datos oficiales del BCRA (dato 18/12)", txt)
        self.assertNotIn("BADLAR)", chico)
        self.assertEqual(cmp["plazo_fijo_fuente"], "BCRA")
        self.assertEqual(cmp["badlar_tna"], 22.8125)
        corto = comparacion.format_comparison(cmp, short=True)
        self.assertIn("(BCRA, dato 18/12)", corto)


class TestSenalBadlar(unittest.TestCase):
    def test_colores(self):
        b = bench_con_bcra()
        rojo = senales.senal_badlar({"1D": 20.0}, b, COSTOS, hoy=HOY)
        self.assertEqual((rojo["color"], rojo["etiqueta"]), (senales.ROJO, "BADLAR PAGA MÁS"))
        self.assertIn("BCRA, dato 18/12", rojo["texto"])
        verde = senales.senal_badlar({"1D": 26.0}, b, COSTOS, hoy=HOY)
        self.assertEqual(verde["color"], senales.VERDE)
        self.assertIsNone(senales.senal_badlar({"1D": 22.0}, {"bcra": None}, COSTOS, hoy=HOY))
        self.assertIsNone(senales.senal_badlar({"1D": 22.0}, b, COSTOS, hoy=date(2027, 2, 1)))

    def test_entra_en_calcular(self):
        ahora = datetime(2026, 12, 22, 11, 10, tzinfo=AR_TZ)
        out = senales.calcular({"1D": 20.0}, [], ahora, bench_con_bcra(), COSTOS)
        self.assertIn("BADLAR PAGA MÁS", [s["etiqueta"] for s in out])


class TestDolarYTablero(unittest.TestCase):
    def test_dolar_muestra_mayorista_oficial(self):
        import unittest.mock as m
        quotes = {"oficial": {"compra": 1600, "venta": 1650, "fecha": None}}
        with m.patch.object(bcra, "now_utc", return_value=datetime(2026, 12, 22, 12, tzinfo=AR_TZ)):
            txt = dolar.format_dolar(quotes, {}, 2.0, bench=bench_con_bcra())
            sin_api = dolar.format_dolar({}, {}, 2.0, bench=bench_con_bcra())
        self.assertIn("Mayorista oficial BCRA:</b> $1.627,89", txt)
        self.assertIn("dato 21/12", txt)
        self.assertIn("Mayorista oficial BCRA", sin_api)
        self.assertNotIn("BCRA", dolar.format_dolar(quotes, {}, 2.0))

    def test_tablero(self):
        t = bcra.para_tablero(bench_con_bcra(), hoy=HOY)
        self.assertEqual(t["variables"]["plazo_fijo_30d"]["valor"], 21.9)
        self.assertIsNone(bcra.para_tablero({"bcra": None}, hoy=HOY))


if __name__ == "__main__":
    unittest.main()
