# -*- coding: utf-8 -*-
"""Señales con semáforo (datos simulados, sin red)."""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import caucion_alerta as ca  # noqa: E402
import comandos  # noqa: E402
import senales  # noqa: E402
from comun import AR_TZ  # noqa: E402

AHORA = datetime(2026, 12, 22, 11, 10, tzinfo=AR_TZ)
COSTOS = {"comision_anual": 1.0, "derecho_mercado": 0.045, "garantias": 0.045, "iva": 21.0,
          "origen": "prueba"}


def row(ts, term, tna):
    return {"ts": ts.astimezone(timezone.utc), "timestamp": ts.astimezone(timezone.utc).isoformat(),
            "term": term, "tna": tna, "source": "BYMA"}


def ruedas(cierres_1d, spreads=None, hasta=AHORA):
    """Una lectura por rueda hábil hacia atrás (la última es la de ayer)."""
    rows, dia = [], hasta.replace(hour=16, minute=0)
    fechas = []
    while len(fechas) < len(cierres_1d):
        dia -= timedelta(days=1)
        if dia.weekday() < 5:
            fechas.append(dia)
    fechas.reverse()
    for i, (f, t1) in enumerate(zip(fechas, cierres_1d)):
        rows.append(row(f, "1D", t1))
        if spreads is not None:
            rows.append(row(f, "7D", t1 + spreads[i % len(spreads)]))
    return rows


class TestSemaforo(unittest.TestCase):
    def test_band_tag(self):
        self.assertEqual(senales.band_tag("ACEPTABLE"), "🟡 [ACEPTABLE]")
        self.assertEqual(senales.band_tag("BAJA"), "🔴 [BAJA]")
        self.assertEqual(senales.band_tag("EXCELENTE"), "🟢 [EXCELENTE]")
        self.assertEqual(senales.band_tag("SIN_HISTORICO"), "[SIN_HISTORICO]")

    def test_alerta_lleva_color_y_senales(self):
        txt = ca.format_alert(22.81, 23.24, "ACEPTABLE", {"p40": 22.76, "p60": 23.08, "p75": 23.7, "n": 47},
                              0.43, None, 24.98, senales_text="<b>Señales</b>\nlínea")
        self.assertIn("🟡 [ACEPTABLE] <b>1D:</b> 22.81% TNA", txt)
        self.assertTrue(txt.endswith("<b>Señales</b>\nlínea"))

    def test_tasa_lleva_color(self):
        txt = comandos.format_tasa({"1D": 22.81}, "BUENA")
        self.assertIn("🟢 [BUENA]", txt)


class TestPlazo(unittest.TestCase):
    def test_alargar_a_30d(self):
        s = senales.senal_plazo({"1D": 22.81, "7D": 23.24, "30D": 24.98}, COSTOS)
        self.assertEqual((s["color"], s["etiqueta"]), ("🟢", "ALARGAR A 30D"))
        self.assertIn("30 días sin poder sacarla", s["texto"])

    def test_1d_alcanza(self):
        s = senales.senal_plazo({"1D": 25.0, "7D": 25.1, "30D": 25.2}, COSTOS)
        self.assertEqual((s["color"], s["etiqueta"]), ("🟡", "1D ALCANZA"))
        self.assertIn("7D", s["texto"])
        self.assertIn("30D", s["texto"])

    def test_sin_1d_no_hay_senal(self):
        self.assertIsNone(senales.senal_plazo({"7D": 25.0}, COSTOS))


class TestSpread(unittest.TestCase):
    def test_alto_normal_bajo(self):
        rows = ruedas([24.0] * 20, spreads=[0.1, 0.2, 0.3, 0.4])
        alto = senales.senal_spread({"1D": 24.0, "7D": 24.6}, rows, AHORA)
        self.assertEqual((alto["color"], alto["etiqueta"]), ("🟢", "SPREAD ALTO"))
        normal = senales.senal_spread({"1D": 24.0, "7D": 24.25}, rows, AHORA)
        self.assertEqual(normal["etiqueta"], "SPREAD NORMAL")
        bajo = senales.senal_spread({"1D": 24.0, "7D": 24.0}, rows, AHORA)
        self.assertEqual((bajo["color"], bajo["etiqueta"]), ("🔴", "SPREAD BAJO"))

    def test_pocos_datos(self):
        rows = ruedas([24.0] * 5, spreads=[0.3])
        self.assertIsNone(senales.senal_spread({"1D": 24.0, "7D": 24.5}, rows, AHORA))


class TestTendencia(unittest.TestCase):
    def test_baja_con_racha(self):
        rows = ruedas([24.0, 23.8, 23.5, 23.2, 23.0])
        s = senales.senal_tendencia({"1D": 22.8}, rows, "2026-12-22")
        self.assertEqual((s["color"], s["etiqueta"]), ("🔴", "1D EN BAJA"))
        self.assertIn("5 ruedas seguidas", s["texto"])

    def test_suba_y_estable(self):
        rows = ruedas([22.0, 22.2, 22.4])
        self.assertEqual(senales.senal_tendencia({"1D": 23.0}, rows, "2026-12-22")["etiqueta"], "1D EN SUBA")
        self.assertEqual(senales.senal_tendencia({"1D": 22.25}, rows, "2026-12-22")["etiqueta"], "1D ESTABLE")

    def test_hoy_no_cuenta_como_rueda_anterior(self):
        rows = ruedas([24.0, 24.0]) + [row(AHORA - timedelta(minutes=30), "1D", 20.0)]
        self.assertIsNone(senales.senal_tendencia({"1D": 22.0}, rows, "2026-12-22"))


class TestAlternativas(unittest.TestCase):
    BENCH = {"plazo_fijo": {"tna_promedio": 21.0}, "fci": {"fondos": [], "fondos_todos": [
        {"fondo": "Mercado Fondo - Clase A", "tna": 19.0}]}}

    def test_le_gana(self):
        s = senales.senal_alternativas({"1D": 25.0}, self.BENCH, COSTOS)
        self.assertEqual((s["color"], s["etiqueta"]), ("🟢", "1D LE GANA A LA BILLETERA"))
        self.assertIn("Mercado Pago", s["texto"])

    def test_rinde_mas_otra(self):
        s = senales.senal_alternativas({"1D": 18.0}, self.BENCH, COSTOS)
        self.assertEqual(s["color"], "🔴")
        self.assertIn("PLAZO FIJO", s["etiqueta"])

    def test_sin_bench(self):
        self.assertIsNone(senales.senal_alternativas({"1D": 25.0}, None, COSTOS))


class TestArmado(unittest.TestCase):
    def test_bloque_con_aviso(self):
        rows = ruedas([23.6, 23.4, 23.2, 23.0, 22.9], spreads=[0.3, 0.4, 0.5])
        txt = senales.texto({"1D": 22.81, "7D": 23.24, "30D": 24.98}, rows, AHORA,
                            TestAlternativas.BENCH, COSTOS)
        self.assertTrue(txt.startswith("<b>Señales</b>"))
        self.assertIn("No son recomendación de inversión", txt)
        for linea in txt.splitlines()[1:-1]:
            self.assertTrue(linea[0] in "🟢🟡🔴", linea)

    def test_sin_tasas_vigentes_no_hay_bloque(self):
        self.assertEqual(senales.texto({}, [], AHORA), "")


if __name__ == "__main__":
    unittest.main()
