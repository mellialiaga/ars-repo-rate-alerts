"""Pruebas de los hooks de Claude Code (.claude/hooks): qué pide confirmación,
qué se bloquea y qué pruebas se corren al editar cada archivo."""
import importlib.util
import os
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _cargar(nombre):
    ruta = RAIZ / ".claude" / "hooks" / f"{nombre}.py"
    spec = importlib.util.spec_from_file_location(f"hook_{nombre}", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


guardia = _cargar("guardia")
pruebas = _cargar("pruebas")


def bash(comando):
    r = guardia.decidir({"tool_name": "Bash", "tool_input": {"command": comando}, "cwd": str(RAIZ)})
    return r and r["decision"]


def editar(ruta):
    r = guardia.decidir({"tool_name": "Edit", "tool_input": {"file_path": str(RAIZ / ruta)},
                         "cwd": str(RAIZ)})
    return r and r["decision"]


class GuardiaTest(unittest.TestCase):
    def setUp(self):
        self._antes = os.environ.pop("CLAUDE_PROJECT_DIR", None)

    def tearDown(self):
        if self._antes is not None:
            os.environ["CLAUDE_PROJECT_DIR"] = self._antes

    def test_bot_real_pide_confirmacion(self):
        self.assertEqual(bash("python caucion_alerta.py"), "ask")
        self.assertEqual(bash("python3 -u caucion_alerta.py"), "ask")
        self.assertEqual(bash("python -m caucion_alerta"), "ask")

    def test_modo_simulacion_y_lecturas_pasan(self):
        self.assertIsNone(bash("DRY_RUN=1 python caucion_alerta.py"))
        self.assertIsNone(bash("grep -n TERMS caucion_alerta.py"))
        self.assertIsNone(bash("python -m unittest discover -s tests -v"))
        self.assertIsNone(bash("python scripts/simular.py /tmp/psa-sim"))

    def test_workflows_y_telegram(self):
        self.assertEqual(bash("gh workflow run scheduled-update.yml"), "ask")
        self.assertIsNone(bash("gh workflow run tests.yml"))
        self.assertEqual(bash("curl https://api.telegram.org/bot$TG_BOT_TOKEN/getMe"), "ask")
        self.assertEqual(bash("gh api repos/o/r/actions/workflows/x/dispatches -f ref=main"), "ask")

    def test_push_a_main(self):
        self.assertEqual(bash("git push origin main"), "ask")
        self.assertEqual(bash("git push origin HEAD:main"), "ask")
        self.assertIsNone(bash("git push -u origin chore/algo"))

    def test_fusiones(self):
        self.assertEqual(bash("gh pr merge 12 --squash"), "deny")
        self.assertEqual(bash("gh pr merge 12 --rebase"), "deny")
        self.assertEqual(bash("gh pr merge 12 --merge"), "ask")

    def test_archivos_protegidos(self):
        self.assertEqual(editar("data/state.enc"), "deny")
        self.assertEqual(editar("docs/dashboard.json"), "deny")
        self.assertEqual(editar("docs/data/history.json"), "deny")
        self.assertEqual(editar(".env"), "deny")
        self.assertEqual(editar(".github/workflows/scheduled-update.yml"), "ask")
        self.assertIsNone(editar("comun.py"))
        self.assertIsNone(editar("docs/index.html"))
        self.assertIsNone(editar(".env.example"))


class PruebasTest(unittest.TestCase):
    def test_un_py_corre_unittest(self):
        comandos = [c for c, _, _ in pruebas.tareas_para("comun.py")]
        self.assertEqual(len(comandos), 1)
        self.assertIn("unittest", comandos[0])

    def test_workflow_corre_actionlint_y_readme_nada(self):
        self.assertEqual([c for c, _, _ in pruebas.tareas_para(".github/workflows/tests.yml")],
                         [["actionlint"]])
        self.assertEqual(pruebas.tareas_para("README.md"), [])


if __name__ == "__main__":
    unittest.main()
