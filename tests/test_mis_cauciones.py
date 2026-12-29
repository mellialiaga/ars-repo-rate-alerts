# -*- coding: utf-8 -*-
"""Tus cauciones: /caucion y /cauciones."""

import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import calculadora  # noqa: E402
import caucion_alerta as bot  # noqa: E402
import comun  # noqa: E402
import mis_cauciones as mc  # noqa: E402

HOY = date(2026, 12, 29)
CFG = calculadora.config_costos({})


def fila(dia, hora_ar, term, tna):
    ts = datetime(dia.year, dia.month, dia.day, hora_ar, 0, tzinfo=comun.AR_TZ).astimezone(timezone.utc)
    return {"ts": ts, "timestamp": ts.isoformat(), "source": "BYMA", "term": term, "tna": tna}


class ParseTests(unittest.TestCase):
    def test_monto_plazo_tasa(self):
        r, err = mc.parse(["1.000.000", "1D", "23,1"], HOY)
        self.assertIsNone(err)
        self.assertEqual(r, {"fecha": "2026-12-29", "monto": 1_000_000, "dias": 1, "tna": 23.1})

    def test_orden_libre_con_porcentaje_y_fecha(self):
        r, err = mc.parse(["24,5%", "7d", "2M", "22/12"], HOY)
        self.assertIsNone(err)
        self.assertEqual((r["fecha"], r["monto"], r["dias"], r["tna"]), ("2026-12-22", 2_000_000, 7, 24.5))

    def test_fecha_sin_anio_en_enero_es_del_anio_anterior(self):
        r, _ = mc.parse(["1000000", "1D", "23", "30/12"], date(2027, 1, 2))
        self.assertEqual(r["fecha"], "2026-12-30")

    def test_usa_el_monto_guardado(self):
        r, err = mc.parse(["1D", "23,1"], HOY, monto_guardado=500_000)
        self.assertIsNone(err)
        self.assertEqual(r["monto"], 500_000)

    def test_errores(self):
        self.assertIn("plazo", mc.parse(["1000000", "23"], HOY)[1])
        self.assertIn("monto", mc.parse(["1D", "23"], HOY)[1])
        self.assertIn("TNA", mc.parse(["1000000", "1D"], HOY)[1])
        self.assertIn("futura", mc.parse(["1000000", "1D", "23", "30/12/2026"], HOY)[1])
        self.assertIn("% anual", mc.parse(["1000000", "1D", "250"], HOY)[1])


class LineasTests(unittest.TestCase):
    def test_un_comando_de_varias_lineas_sigue_siendo_uno(self):
        import comandos
        self.assertEqual(comandos.command_lines("/umbral\n1D 30"), ["/umbral\n1D 30"])
        self.assertEqual(comandos.command_lines("/tasa\n/resumen"), ["/tasa", "/resumen"])
        self.assertEqual(comandos.command_lines("hola"), [])

    def test_respuestas_largas_se_parten(self):
        import comandos
        partes = comandos.join_replies(["x" * 2000, "y" * 2000, "z" * 10])
        self.assertEqual(len(partes), 2)
        self.assertTrue(all(len(p) <= comandos.MAX_CHARS for p in partes))


class GuardadoTests(unittest.TestCase):
    def test_agregar_numera_por_chat_y_borrar(self):
        state = {}
        a, _ = mc.agregar(state, 101, {"fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23})
        b, _ = mc.agregar(state, 101, {"fecha": "2026-12-29", "monto": 2e6, "dias": 1, "tna": 24})
        c, _ = mc.agregar(state, 202, {"fecha": "2026-12-29", "monto": 3e6, "dias": 1, "tna": 25})
        self.assertEqual((a["id"], b["id"], c["id"]), (1, 2, 1))
        self.assertIn("#1", mc.borrar(state, 101, ["1"]))
        self.assertEqual([x["id"] for x in mc.lista(state, 101)], [2])
        self.assertIn("#2", mc.borrar(state, 101, ["ultima"]))
        self.assertEqual(mc.lista(state, 202)[0]["monto"], 3e6)

    def test_borrar_todas_pide_confirmacion(self):
        state = {}
        mc.agregar(state, 101, {"fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23})
        self.assertIn("todas si", mc.borrar(state, 101, ["todas"]))
        self.assertEqual(len(mc.lista(state, 101)), 1)
        self.assertIn("borré tus 1", mc.borrar(state, 101, ["todas", "si"]))
        self.assertEqual(mc.lista(state, 101), [])


class MercadoTests(unittest.TestCase):
    def test_contra_el_promedio_del_dia(self):
        rows = [fila(HOY, 11, "1D", 24.0), fila(HOY, 13, "1D", 26.0), fila(HOY, 13, "7D", 30.0)]
        c = {"id": 1, "fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.0}
        a = mc.analizar(c, rows, CFG, HOY)
        self.assertAlmostEqual(a["byma"], 25.0)
        self.assertEqual(a["lecturas"], 2)
        self.assertAlmostEqual(a["dif_pts"], -2.0)
        esperado = (calculadora.ganancia(1e6, 23, 1, CFG)["neto"]
                    - calculadora.ganancia(1e6, 25, 1, CFG)["neto"])
        self.assertAlmostEqual(a["dif_pesos"], esperado)
        self.assertLess(a["dif_pesos"], 0)

    def test_tres_dias_de_viernes_se_compara_con_1d(self):
        self.assertEqual(mc.plazo_byma(3), "1D")
        self.assertEqual(mc.plazo_byma(7), "7D")
        self.assertEqual(mc.plazo_byma(30), "30D")
        self.assertIsNone(mc.plazo_byma(14))

    def test_renovar_a_1_dia_con_fin_de_semana(self):
        # Lunes 21 a lunes 28: 7 días. Datos 1D lun a vie; el viernes renueva por 3 días.
        inicio = date(2026, 12, 21)
        rows = [fila(inicio + timedelta(days=i), 12, "1D", 20.0) for i in range(5)]
        diarios = mc.promedios_diarios(rows, "1D")
        r = mc.renovar_1d(1e6, inicio.isoformat(), 7, diarios, CFG)
        capital = 1e6
        for n in (1, 1, 1, 1, 3):
            capital += calculadora.ganancia(capital, 20.0, n, CFG)["neto"]
        self.assertAlmostEqual(r, capital - 1e6)

    def test_renovar_sin_dato_el_primer_dia_no_se_calcula(self):
        rows = [fila(date(2026, 12, 22), 12, "1D", 20.0)]
        self.assertIsNone(mc.renovar_1d(1e6, "2026-12-21", 7, mc.promedios_diarios(rows, "1D"), CFG))

    def test_lista_con_totales(self):
        inicio = date(2026, 12, 21)
        rows = [fila(inicio + timedelta(days=i), 12, "1D", 20.0) for i in range(5)]
        rows.append(fila(inicio, 12, "7D", 22.0))
        mias = [{"id": 1, "fecha": "2026-12-21", "monto": 1e6, "dias": 7, "tna": 21.0},
                {"id": 2, "fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.0}]
        texto = mc.format_lista(mias, rows, CFG, HOY)
        self.assertIn("Tus cauciones</b> (2)", texto)
        self.assertIn("Neto cobrado", texto)
        self.assertIn("renovando a 1 día", texto)
        self.assertIn("sin datos de BYMA 1D del 29/12", texto)


class ComandoTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 29, 16, 0, tzinfo=timezone.utc)  # 13:00 AR
        comun.fijar_reloj(self.now)

    def tearDown(self):
        comun.fijar_reloj(None)

    def correr(self, state, mensajes, rows):
        updates = [{"update_id": i, "message": {"chat": {"id": chat}, "text": text,
                                                "date": int(sent.timestamp())}}
                   for i, (chat, text, sent) in enumerate(mensajes, start=1)]
        stamp = self.now.isoformat()
        with patch.object(bot.comandos, "fetch_updates", return_value=updates), \
             patch.object(bot, "send_telegram", return_value=True) as send:
            bot.process_commands(state, [{"chat_id": "101"}, {"chat_id": "202"}],
                                 {"1D": {"timestamp": stamp, "tna": 25}}, None, rows, None, stamp)
        return [c.args[2] for c in send.call_args_list]

    def test_caucion_se_guarda_por_chat_con_la_fecha_del_mensaje(self):
        ayer = self.now - timedelta(hours=20)  # 28/12 17:00 AR
        rows = [fila(date(2026, 12, 28), 12, "1D", 24.0), fila(HOY, 12, "1D", 25.0)]
        state = {"comisiones_por_chat": {"101": {"anual": 1.5}}}
        textos = self.correr(state, [(101, "/caucion 1.000.000 1D 23,1", ayer),
                                     (202, "/caución 500k 1D 25,5", self.now),
                                     (101, "/cauciones", self.now),
                                     (101, "/caucion 1 costo 100", self.now)], rows)
        mias = state["cauciones_por_chat"]["101"]
        self.assertEqual(mias[0]["fecha"], "2026-12-28")
        self.assertEqual(state["cauciones_por_chat"]["202"][0]["monto"], 500_000)
        self.assertIn("Anoté tu caución #1", textos[0])
        self.assertIn("BYMA 1D del 28/12", textos[0])
        self.assertIn("1,50% anual", textos[0])
        self.assertIn("/caucion 1 costo 120", textos[0])
        self.assertIn("puntos arriba", textos[1])
        self.assertIn("Tus cauciones</b> (1)", textos[2])
        self.assertEqual(mias[0]["costo_real"], 100)
        self.assertIn("cobró tu bróker", textos[3])

    def test_varias_cauciones_en_un_mensaje(self):
        lote = "\n".join([
            "/caucion 1.000.000 7D 22 10/04 neto 1.004.000",
            "/caucion 1.004.000 3D 20 17/04 neto 1.005.500",
            "",
            "/caucion 1.005.500 1D 20 20/04 neto 1.006.000",
        ])
        state = {}
        textos = self.correr(state, [(101, lote, self.now)], [])
        mias = state["cauciones_por_chat"]["101"]
        self.assertEqual([c["id"] for c in mias], [1, 2, 3])
        self.assertEqual([c["fecha"] for c in mias], ["2026-04-10", "2026-04-17", "2026-04-20"])
        self.assertAlmostEqual(mias[0]["neto_real"], 4_000)
        self.assertAlmostEqual(mias[1]["neto_real"], 1_500)
        self.assertEqual(len(textos), 1)
        self.assertEqual(textos[0].count("Anoté la"), 3)
        self.assertIn("(boleta)", textos[0])

    def test_una_linea_con_error_no_frena_las_demas(self):
        state = {}
        textos = self.correr(state, [(101, "/caucion 1.000.000 23\n/caucion 1.000.000 1D 23", self.now)], [])
        self.assertEqual(len(mc.lista(state, 101)), 1)
        self.assertIn("Falta el plazo", textos[0])

    def test_caucion_sin_argumentos_explica_y_avisa_la_demora(self):
        textos = self.correr({}, [(101, "/caucion", self.now)], [])
        self.assertIn("próxima corrida", textos[0])

    def test_chat_no_autorizado_no_guarda(self):
        state = {}
        self.correr(state, [(999, "/caucion 1.000.000 1D 23", self.now)], [])
        self.assertNotIn("cauciones_por_chat", state)


class CostoRealTests(unittest.TestCase):
    def test_costo_en_el_alta(self):
        r, err = mc.parse(["1.000.000", "1D", "23,1", "costo", "120"], HOY)
        self.assertIsNone(err)
        self.assertEqual(r["costo_real"], 120)
        neto, costo, real = mc.neto_y_costo(r, CFG)
        self.assertTrue(real)
        self.assertAlmostEqual(neto, mc.bruto(r) - 120)

    def test_neto_total_acreditado_se_le_resta_el_monto(self):
        r, err = mc.parse(["1.000.000", "1D", "23,1", "neto", "1.000.590"], HOY)
        self.assertIsNone(err)
        self.assertEqual(r["neto_real"], 590)

    def test_valores_imposibles(self):
        self.assertIn("bruto", mc.parse(["1.000.000", "1D", "23,1", "neto", "900"], HOY)[1])
        self.assertIn("bruto", mc.parse(["1.000.000", "1D", "23,1", "costo", "700"], HOY)[1])

    def test_sin_costo_real_se_estima_con_comision(self):
        r, _ = mc.parse(["1.000.000", "1D", "23,1"], HOY)
        neto, _, real = mc.neto_y_costo(r, CFG)
        self.assertFalse(real)
        self.assertAlmostEqual(neto, calculadora.ganancia(1e6, 23.1, 1, CFG)["neto"])

    def test_cargar_despues_y_volver_al_estimado(self):
        state = {}
        mc.agregar(state, 101, {"fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.1})
        self.assertTrue(mc.es_actualizacion(["1", "costo", "100"]))
        self.assertFalse(mc.es_actualizacion(["1000000", "1D", "23"]))
        self.assertIn("cobró tu bróker", mc.actualizar(state, 101, ["1", "costo", "100"], CFG))
        c = mc.lista(state, 101)[0]
        self.assertEqual(c["costo_real"], 100)
        mc.actualizar(state, 101, ["#1", "neto", "580"], CFG)
        self.assertNotIn("costo_real", c)
        self.assertEqual(c["neto_real"], 580)
        mc.actualizar(state, 101, ["1", "estimado"], CFG)
        self.assertNotIn("neto_real", c)
        self.assertIn("No tenés una caución #9", mc.actualizar(state, 101, ["9", "costo", "1"], CFG))

    def test_lista_marca_las_estimadas(self):
        mias = [{"id": 1, "fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.0, "costo_real": 100},
                {"id": 2, "fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.0}]
        texto = mc.format_lista(mias, [], CFG, HOY)
        self.assertIn("neto est.", texto)
        self.assertIn("(1 de 2)", texto)


class ResumenTests(unittest.TestCase):
    def test_bloque_del_resumen_solo_con_cauciones_de_hoy_o_que_vencen_hoy(self):
        rows = [fila(HOY, 12, "1D", 25.0)]
        mias = [{"id": 1, "fecha": "2026-12-29", "monto": 1e6, "dias": 1, "tna": 23.0},
                {"id": 2, "fecha": "2026-12-22", "monto": 1e6, "dias": 7, "tna": 24.0},
                {"id": 3, "fecha": "2026-12-01", "monto": 1e6, "dias": 7, "tna": 24.0}]
        texto = mc.para_resumen(mias, rows, CFG, HOY)
        self.assertIn("#1", texto)
        self.assertIn("#2", texto)
        self.assertIn("vence hoy", texto)
        self.assertNotIn("#3", texto)
        self.assertIsNone(mc.para_resumen(mias[2:], rows, CFG, HOY))


if __name__ == "__main__":
    unittest.main()
