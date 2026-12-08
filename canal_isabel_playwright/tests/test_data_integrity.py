import json
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import canal_playwright as app
from data_integrity import data_freshness, publish_validated, temporary_peer


class DataIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for key in ("CSV_FILE", "HISTORICO_FILE", "RESUMEN_FILE", "FACTURAS_CSV_FILE",
                    "FACTURAS_FILE", "STATUS_FILE"):
            patcher = patch.object(app, key, Path(self.temp.name) / key)
            patcher.start()
            self.addCleanup(patcher.stop)

    def hourly(self, day="2026-12-04", hours=24):
        return {"contrato": "test", "contador": "test",
                "dias": {day: {"horas": {f"{i:02}": Decimal("1") for i in range(hours)}}}}

    def test_candidate_cleanup_on_error(self):
        app.CSV_FILE.write_text("anterior")
        with self.assertRaises(RuntimeError):
            with temporary_peer(app.CSV_FILE) as temp:
                temp.write_text("nuevo")
                raise RuntimeError("descarga fallida")
        self.assertEqual(app.CSV_FILE.read_text(), "anterior")
        self.assertFalse(temp.exists())

    def test_invalid_json_does_not_replace_any_file(self):
        app.CSV_FILE.write_text("anterior")
        app.HISTORICO_FILE.write_text("histórico")
        with temporary_peer(app.CSV_FILE) as temp:
            temp.write_text("nuevo")
            with self.assertRaises(ValueError):
                publish_validated(temp, app.CSV_FILE,
                                  {app.HISTORICO_FILE: {"dias": {}}, app.RESUMEN_FILE: {"bad": float("nan")}})
        self.assertEqual(app.CSV_FILE.read_text(), "anterior")
        self.assertEqual(app.HISTORICO_FILE.read_text(), "histórico")

    def test_incomplete_preserves_previous_history(self):
        app.write_json_atomic(app.HISTORICO_FILE, {"dias": {"2026-12-04": 123.0}})
        parsed = self.hourly(hours=12)
        parsed["dias"]["2026-12-03"] = {"horas": {"01": Decimal("1")}}
        data = app.update_history(parsed)
        self.assertEqual(data["dias"], {"2026-12-04": 123.0})

    def test_no_complete_day_does_not_publish(self):
        app.CSV_FILE.write_text("anterior")
        app.HISTORICO_FILE.write_text('{"dias":{"2026-12-04":123}}')
        app.RESUMEN_FILE.write_text('{"estado":"ok","fecha":"2026-12-04"}')
        before = [p.read_bytes() for p in (app.CSV_FILE, app.HISTORICO_FILE, app.RESUMEN_FILE)]
        with temporary_peer(app.CSV_FILE) as temp:
            temp.write_text("incompleto")
            with self.assertRaises(SystemExit) as error:
                app.generate_summary_files(None, self.hourly(hours=12), temp)
            self.assertEqual(error.exception.code, 76)
        self.assertEqual(before, [p.read_bytes() for p in (app.CSV_FILE, app.HISTORICO_FILE, app.RESUMEN_FILE)])

    def test_older_summary_not_published(self):
        app.RESUMEN_FILE.write_text('{"estado":"ok","fecha":"2026-12-04"}')
        with self.assertRaises(SystemExit):
            app.generate_summary_files(None, self.hourly(day="2026-12-03"))
        self.assertEqual(json.loads(app.RESUMEN_FILE.read_text())["fecha"], "2026-12-04")
        self.assertFalse(app.HISTORICO_FILE.exists())

    def test_corrupt_history_preserved(self):
        app.HISTORICO_FILE.write_text("invalid")
        with self.assertRaises(RuntimeError):
            app.generate_summary_files(None, self.hourly())
        self.assertEqual(app.HISTORICO_FILE.read_text(), "invalid")
        self.assertFalse(app.RESUMEN_FILE.exists())

    def test_valid_download_published(self):
        with temporary_peer(app.CSV_FILE) as temp:
            temp.write_text("valid csv")
            summary = app.generate_summary_files(None, self.hourly(), temp)
        self.assertEqual(app.CSV_FILE.read_text(), "valid csv")
        self.assertEqual(summary["consumo_total_l"], 24)
        self.assertEqual(json.loads(app.HISTORICO_FILE.read_text())["dias"]["2026-12-04"], 24)

    def test_hourly_invalid_value(self):
        header = "Contrato,Contador,Frecuencia,Fecha/Hora,Consumo (litros)\n"
        for value in ("NaN", "Infinity", "", "abc"):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                app.parse_hourly_csv(None, header + "test,test,HORARIA,04/12/2026 01," + value)

    def test_empty_hourly(self):
        with self.assertRaises(SystemExit):
            app.parse_hourly_csv(None, "Contrato,Contador,Frecuencia,Fecha/Hora,Consumo (litros)\n")

    def test_invoice_validation(self):
        header = "FACTURA,FECHA,IMPORTE,CONSUMO\n"
        valid = "F1,01/12/2026,20,10\n"
        self.assertEqual(app.build_invoices_json(header + valid)["consumo_ultima_factura_m3"], 10)
        for broken in ("", "F2,invalid,10,5\n", "F2,02/12/2026,NaN,5\n", "F2,02/12/2026,10\n"):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                app.build_invoices_json(header + (valid if broken else "") + broken)

    def test_real_format_with_synthetic_data(self):
        # Estructura observada en la exportación real; sin datos de clientes.
        header = ("TITULAR,CONTRATO,SUMINISTRO,FACTURA,FECHA,IMPORTE,"
                  "BASE IMPONIBLE SOMETIDA AL 10% DE IVA,IMPORTE IVA,BASE EXENTA DE IVA,"
                  "CONSUMO,LECTURA,TARIFA,TIPO,PERIODO DESDE,PERIODO HASTA,TIPO CALCULO,ESTADO,DIR. FINCA\n")
        rows = ("PERSONA FICTICIA,C1,S1,F1,03/01/2026,25.30,20,2,3.30,8,99,T,C,01/11/2025,01/01/2026,LECTURA,Pagada,DOMICILIO FICTICIO\n"
                "PERSONA FICTICIA,C1,S1,F2,02/01/2026,-5.30,-5,-0.30,0,0,,T,C,,,,Pagada,DOMICILIO FICTICIO\n")
        data = app.build_invoices_json(header + rows)
        self.assertEqual(data["numero_facturas_total"], 2)
        self.assertEqual(data["importe_ultima_factura_eur"], 25.30)
        self.assertEqual(data["facturas"][1]["importe_eur"], -5.30)
        self.assertIsNone(data["facturas"][1]["periodo_desde"])
        self.assertIsNone(data["facturas"][1]["coste_efectivo_m3_eur"])

    def test_freshness_separates_old_data_and_failure(self):
        now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        app.write_json_atomic(app.RESUMEN_FILE, {"estado": "ok", "fecha": "2026-12-01",
                              "horas_recibidas": 24, "ultima_actualizacion": now.isoformat()})
        data = data_freshness(app.RESUMEN_FILE, "telelecturas", "error", now)
        self.assertTrue(data["datos_validos"])
        self.assertTrue(data["desactualizados"])
        self.assertEqual(data["resultado"], "error")
        self.assertEqual(data["antiguedad_dias"], 4)

    def test_invoice_freshness_uses_fetch_not_invoice_date(self):
        now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        app.write_json_atomic(app.FACTURAS_FILE, {"estado": "ok", "fecha_ultima_factura": "2026-10-01",
                              "facturas": [{"factura": "F1"}], "ultima_actualizacion": now.isoformat()})
        self.assertFalse(data_freshness(app.FACTURAS_FILE, "facturas", "omitido", now)["desactualizados"])

    def test_invoice_attempt_after_hourly_failure(self):
        with patch.object(app, "process_hourly", side_effect=SystemExit(40)), \
             patch.object(app, "download_and_process_invoices", return_value="actualizado") as invoices, \
             patch.object(app, "save_updated_session"), patch.object(app, "write_status") as status:
            with self.assertRaises(SystemExit) as error:
                app.finish_data_updates(Mock(), Mock())
            self.assertEqual(error.exception.code, 40)
            invoices.assert_called_once()
            self.assertEqual(status.call_args.args[0], "parcial")
            self.assertEqual(status.call_args.args[-2:], ("error", "actualizado"))

    def test_auth_failure_does_not_attempt_invoices(self):
        for code in (30, 31):
            with self.subTest(code=code), patch.object(app, "process_hourly", side_effect=SystemExit(code)), \
                 patch.object(app, "download_and_process_invoices") as invoices:
                with self.assertRaises(SystemExit) as error:
                    app.finish_data_updates(Mock(), Mock())
                self.assertEqual(error.exception.code, code)
                invoices.assert_not_called()

    def test_invalid_invoice_download_preserves_files(self):
        app.FACTURAS_CSV_FILE.write_text("anterior")
        app.FACTURAS_FILE.write_text('{"estado":"ok","fecha_ultima_factura":"2026-10-01"}')
        page = Mock()
        page.goto.return_value.status = 200
        def invalid_download(page, destination):
            destination.write_text(
                "FACTURA,FECHA,IMPORTE,CONSUMO\nF1,01/12/2026,20,10\nF2,invalid,4,3\n")
        before = (app.FACTURAS_CSV_FILE.read_bytes(), app.FACTURAS_FILE.read_bytes())
        with patch.object(app, "session_is_valid", return_value=True), \
             patch.object(app, "should_refresh_invoices", return_value=True), \
             patch.object(app, "download_invoice_csv", side_effect=invalid_download):
            with self.assertRaises(ValueError):
                app.download_and_process_invoices(page)
        self.assertEqual(before, (app.FACTURAS_CSV_FILE.read_bytes(), app.FACTURAS_FILE.read_bytes()))
        self.assertEqual(list(Path(self.temp.name).glob(".*.tmp")), [])

    def test_invoice_retry_if_json_invalid(self):
        app.FACTURAS_CSV_FILE.write_text("anterior")
        app.FACTURAS_FILE.write_text("invalid")
        self.assertTrue(app.should_refresh_invoices())

    def test_invoice_attempt_after_initial_navigation_failure(self):
        with patch.object(app, "process_hourly") as hourly, \
             patch.object(app, "download_and_process_invoices", return_value="actualizado") as invoices, \
             patch.object(app, "save_updated_session"), patch.object(app, "write_status"):
            with self.assertRaises(SystemExit) as error:
                app.finish_data_updates(Mock(), Mock(), initial_error=20)
            self.assertEqual(error.exception.code, 20)
            hourly.assert_not_called()
            invoices.assert_called_once()

    def test_navigation_http_classification(self):
        for status, expected in ((200, 0), (403, 83), (429, 83), (500, 20),
                                 (408, 20), (404, 82)):
            with self.subTest(status=status):
                self.assertEqual(app.classify_navigation(Mock(status=status)), expected)
        self.assertEqual(app.classify_navigation(None), 20)

    def test_current_invoices_keep_partial_state(self):
        with patch.object(app, "process_hourly", side_effect=SystemExit(40)), \
             patch.object(app, "download_and_process_invoices", return_value="omitido"), \
             patch.object(app, "data_freshness", side_effect=[
                 {"datos_validos": True, "desactualizados": True},
                 {"datos_validos": True, "desactualizados": False}]), \
             patch.object(app, "write_status") as status:
            with self.assertRaises(SystemExit) as error:
                app.finish_data_updates(Mock(), Mock())
            self.assertEqual(error.exception.code, 40)
            self.assertEqual(status.call_args.args[0], "parcial")

    def test_invoice_access_restricted_prevents_fast_retry(self):
        with patch.object(app, "process_hourly", side_effect=SystemExit(20)), \
             patch.object(app, "download_and_process_invoices",
                          side_effect=app.AccessRestricted("HTTP 429")), \
             patch.object(app, "write_status"):
            with self.assertRaises(SystemExit) as error:
                app.finish_data_updates(Mock(), Mock())
            self.assertEqual(error.exception.code, 83)

    def test_permissions_preserved(self):
        app.CSV_FILE.write_text("anterior")
        app.CSV_FILE.chmod(0o640)
        with temporary_peer(app.CSV_FILE) as temp:
            temp.write_text("nuevo")
            publish_validated(temp, app.CSV_FILE, {})
        self.assertEqual(app.CSV_FILE.stat().st_mode & 0o777, 0o640)


if __name__ == "__main__":
    unittest.main()
