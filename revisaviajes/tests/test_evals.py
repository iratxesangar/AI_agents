"""Pruebas del evaluador: debe aprobar lo correcto y, sobre todo, detectar lo roto."""
import io
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError

from evals import run_evals
from evals.contratos import Caso
from evals.replay import LlamadaNoPrevista, Proveedores, sin_red

FUENTE = {"url": "https://turismo.nublaria.example/faro", "title": "Faro Viejo",
          "content": "El Faro Viejo está en el barrio del Puerto de Nublaria. Abre de 10:00 a 18:00."}
FICHA = {"destino": "Nublaria", "fechas": "2 días y 1 noche", "origen": "Bilbao", "viajeros": "2"}


def ruta(dias=2, noches=1, texto="Paseo por el puerto"):
    return {"titulo": "Costa", "bases": [{"nombre": "Puerto", "noches": noches, "dias": [texto] * dias}]}


def caso(respuesta, **espera):
    return Caso.model_validate({
        "id": "X01", "nombre": "prueba", "regla": "prueba",
        "pasos": [{"accion": "proponer", "ficha": FICHA, "modelo": [{"respuesta": respuesta}],
                   "espera": {"estado": "resultado", **espera}}],
    })


def fallos(resultado):
    return {c["metrica"] for c in resultado["comprobaciones"] if not c["ok"]}


class ContractTests(unittest.TestCase):
    def test_unknown_field_in_case_is_rejected(self):
        raw = caso({"rutas": [ruta()]}).model_dump()
        raw["pasos"][0]["espera"]["no_aparace"] = ["15 €"]
        with self.assertRaises(ValidationError):
            Caso.model_validate(raw)

    def test_corpus_is_valid_and_ids_are_unique(self):
        ids = [c.id for name in run_evals.CONJUNTOS for c in run_evals.cargar(name)]
        self.assertGreaterEqual(len(ids), 20)
        self.assertEqual(len(ids), len(set(ids)))


class ReplayTests(unittest.TestCase):
    def test_unplanned_model_call_fails_the_case(self):
        result = run_evals.evaluar_caso(Caso.model_validate({
            "id": "X02", "nombre": "x", "regla": "x",
            "pasos": [{"accion": "proponer", "ficha": FICHA, "modelo": [],
                       "espera": {"estado": "resultado"}}]}))
        self.assertFalse(result["superado"])
        self.assertIn("ejecucion", fallos(result))

    def test_crash_fails_the_case_without_losing_the_report(self):
        import research
        with patch.object(research, "merge_options", side_effect=KeyError("x")):
            report = run_evals.evaluar(["desarrollo"])
        self.assertEqual(report["decision"], "BLOQUEAR")
        self.assertIn("ejecucion", fallos(report["casos"][0]))

    def test_unknown_host_is_blocked(self):
        class Request:
            full_url = "https://otro.example/x"
            data = b"{}"
        with self.assertRaises(LlamadaNoPrevista):
            Proveedores([], []).urlopen(Request())

    def test_real_connections_are_blocked_and_counted(self):
        with sin_red() as intentos:
            with self.assertRaises(LlamadaNoPrevista):
                socket.create_connection(("192.0.2.1", 443), timeout=1)
        self.assertEqual(len(intentos), 1)


class DetectionTests(unittest.TestCase):
    """Cada prueba rompe una protección del planificador y exige que el evaluador lo note."""

    def test_correct_output_passes(self):
        result = run_evals.evaluar_caso(caso({"rutas": [ruta()]}, dias=2, noches=1))
        self.assertTrue(result["superado"], result)

    def test_wrong_totals_are_detected(self):
        import routes
        real = routes.checked_route
        with patch.object(routes, "checked_route", lambda raw, days, nights, *a: real(raw, None, None, *a)):
            result = run_evals.evaluar_caso(caso({"rutas": [ruta(dias=3)]}, dias=2, noches=1))
        self.assertIn("rutas_dias_noches", fallos(result))

    def test_forbidden_text_is_detected(self):
        result = run_evals.evaluar_caso(caso({"rutas": [ruta(texto="Cena maravillosa")]},
                                             no_aparece=["Cena maravillosa"]))
        self.assertIn("sin_respaldo", fallos(result))

    def test_wrong_state_is_detected(self):
        result = run_evals.evaluar_caso(caso({"rutas": [ruta()]}, estado="rechazado"))
        self.assertIn("estado", fallos(result))

    def test_removing_any_protection_blocks_the_gate(self):
        import app
        import evidence
        import research
        import routes
        real_route = routes.checked_route
        protections = (
            ("comprobación de la ubicación", research, "mentions", lambda *_: True, "D18"),
            ("datos operativos en la investigación", research, "unsupported", lambda *_: [], "D07"),
            ("detección de redes sociales", research, "social_platform", lambda url: "", "D02"),
            ("URLs duplicadas", research, "canonical_url", lambda url: url, "D05"),
            ("avisos en las rutas", routes, "warning", lambda *_: "", "D16"),
            ("citas de las rutas", routes, "citations", lambda text: set(), "D17"),
            ("total de días y noches", routes, "checked_route",
             lambda raw, days, nights, *rest: real_route(raw, None, None, *rest), "D09"),
            ("contradicción de fechas", routes, "requested_totals", lambda text: (None, None), "D08"),
            ("días de cierre", evidence, "opening_days", lambda text: [], "D19"),
            ("contradicción entre fuentes", research, "discrepancies", lambda *_: [], "D20"),
            ("webs que dan órdenes", evidence, "suspicious", lambda source: False, "D21"),
            ("actividades confirmadas", routes, "dropped_names", lambda *_: [], "D22"),
            ("reintentos", app, "ATTEMPTS", 1, "D12"),
        )
        for name, module, attribute, broken, case_id in protections:
            with self.subTest(proteccion=name), patch.object(module, attribute, broken):
                report = run_evals.evaluar(["desarrollo"])
                self.assertEqual(report["decision"], "BLOQUEAR")
                self.assertIn(case_id, {r["id"] for r in report["casos"] if not r["superado"]})


class GateTests(unittest.TestCase):
    def test_current_version_passes(self):
        report = run_evals.evaluar()
        self.assertEqual(report["decision"], "APROBAR",
                         [r for r in report["casos"] if not r["superado"] and r["conjunto"] != "brechas"])
        self.assertEqual(report["llamadas_reales"], 0)

    def test_known_gap_that_starts_passing_blocks_until_promoted(self):
        good = {"id": "B99", "conjunto": "brechas", "superado": True, "comprobaciones": []}
        self.assertEqual(run_evals.decidir([good], 0), "BLOQUEAR")

    def test_real_call_blocks(self):
        good = {"id": "D99", "conjunto": "desarrollo", "superado": True, "comprobaciones": []}
        self.assertEqual(run_evals.decidir([good], 1), "BLOQUEAR")
        self.assertEqual(run_evals.decidir([good], 0), "APROBAR")

    def test_empty_run_blocks(self):
        self.assertEqual(run_evals.decidir([], 0), "BLOQUEAR")

    def test_same_corpus_gives_same_report(self):
        first, second = (run_evals.evaluar(["desarrollo"]) for _ in range(2))
        for report in (first, second):
            report.pop("ejecucion")
            report.pop("hora")
        self.assertEqual(first, second)

    def test_cli_writes_report_and_exit_code(self):
        with tempfile.TemporaryDirectory() as folder, patch("sys.stdout", new_callable=io.StringIO):
            code = run_evals.main(["--salida", folder])
            report = json.loads((Path(folder) / "informe.json").read_text(encoding="utf-8"))
            self.assertIn("simuladas", (Path(folder) / "informe.md").read_text(encoding="utf-8"))
        self.assertEqual(code, 0 if report["decision"] == "APROBAR" else 1)


if __name__ == "__main__":
    unittest.main()
