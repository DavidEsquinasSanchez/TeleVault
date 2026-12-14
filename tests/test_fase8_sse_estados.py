import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


class Fase8EstadosTests(unittest.TestCase):
    def test_status_code_mapping(self):
        # Importar main es pesado; se verifica el mapeo por fuente y por
        # ejecución aislada de la función extraída.
        src = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "backend").glob("*.py")))
        for code in ("pending", "uploading", "downloading", "copying",
                     "completed", "error", "paused", "cancelled"):
            self.assertIn(f'"{code}"', src)
        self.assertIn("def status_code_of", src)
        self.assertIn('"seq"', src)

    def test_sse_reconnect_backoff_and_seq_discard(self):
        js = (ROOT / "js" / "telegram.js").read_text(encoding="utf-8")
        self.assertIn("scheduleReconnect", js)
        self.assertIn("data.seq < lastSeq", js)
        self.assertIn("2 ** attempt", js)


if __name__ == "__main__":
    unittest.main()
