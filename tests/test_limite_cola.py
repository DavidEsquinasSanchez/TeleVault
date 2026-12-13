import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))


class LimiteColaTests(unittest.TestCase):
    """Lote de 233 capítulos (Keroro) aceptado; >1000 rechazado."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["TELEVAULT_DATA_DIR"] = cls.tmp.name
        os.environ["TELEVAULT_FRONTEND_DIR"] = str(
            Path(__file__).resolve().parent.parent)
        if "main" in sys.modules:
            del sys.modules["main"]
        import main as main_module
        cls.main = main_module

    @classmethod
    def tearDownClass(cls):
        import logging
        root = Path(cls.tmp.name).resolve()
        for logger in [logging.getLogger()] + list(
                logging.Logger.manager.loggerDict.values()):
            if not isinstance(logger, logging.Logger):
                continue
            for handler in list(logger.handlers):
                base = getattr(handler, "baseFilename", None)
                if base and root in Path(base).resolve().parents:
                    logger.removeHandler(handler)
                    handler.close()
        cls.tmp.cleanup()

    def test_limites_1000(self):
        self.assertEqual(self.main.MAX_QUEUE_ITEMS, 1000)
        self.assertEqual(self.main.MAX_SELECTED_FILES, 1000)

    def test_lote_233_aceptado(self):
        items = [{"msgIds": [i]} for i in range(233)]
        self.assertEqual(self.main.validate_queue_items(items), items)

    def test_lote_1000_aceptado(self):
        items = list(range(1000))
        self.assertEqual(self.main.validate_queue_items(items), items)

    def test_lote_1001_rechazado(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            self.main.validate_queue_items(list(range(1001)))
        self.assertEqual(ctx.exception.status_code, 413)
        self.assertIn("1001", ctx.exception.detail)
        self.assertIn("1000", ctx.exception.detail)

    def test_no_lista_rechazado(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            self.main.validate_queue_items({"a": 1})
        self.assertEqual(ctx.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
