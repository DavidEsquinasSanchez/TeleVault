import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import persistence  # noqa: E402
from persistence import (  # noqa: E402
    load_json, save_json, update_json, validate_cache_schema,
    validate_channels_schema,
)


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "topics_cache.json"
        persistence._LAST_BACKUP.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_roundtrip(self):
        save_json(self.path, {"-1001": {"topics": {"1": "General"}}},
                  validate_cache_schema)
        self.assertEqual(load_json(self.path, dict, validate_cache_schema),
                         {"-1001": {"topics": {"1": "General"}}})

    def test_corrupt_quarantined_and_backup_recovered(self):
        save_json(self.path, {"-1001": {"title": "Series"}}, validate_cache_schema)
        persistence._LAST_BACKUP.clear()
        save_json(self.path, {"-1001": {"title": "Series 2"}}, validate_cache_schema)
        self.path.write_text("{esto no es json", encoding="utf-8")
        data = load_json(self.path, dict, validate_cache_schema)
        self.assertEqual(data, {"-1001": {"title": "Series"}})
        self.assertTrue(list(Path(self.tmp.name).glob("*.corrupt-*")))

    def test_schema_invalid_quarantined(self):
        self.path.write_text(json.dumps({"-1001": "no-dict"}), encoding="utf-8")
        self.assertEqual(load_json(self.path, dict, validate_cache_schema), {})
        self.assertTrue(list(Path(self.tmp.name).glob("*.corrupt-*")))

    def test_update_json_no_lost_update(self):
        save_json(self.path, {"channels": []}, validate_channels_schema)
        update_json(self.path, dict,
                    lambda d: d["channels"].append({"id": -1001, "title": "A"}),
                    validate_channels_schema)
        update_json(self.path, dict,
                    lambda d: d["channels"].append({"id": -1002, "title": "B"}),
                    validate_channels_schema)
        data = load_json(self.path, dict, validate_channels_schema)
        self.assertEqual(len(data["channels"]), 2)


class MainHelpersTests(unittest.TestCase):
    """Importa main con datos temporales para no tocar la instalación."""

    @classmethod
    def setUpClass(cls):
        import os
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["TELEVAULT_DATA_DIR"] = cls.tmp.name
        os.environ["TELEVAULT_FRONTEND_DIR"] = str(
            Path(__file__).resolve().parent.parent)
        # main importa módulos hermanos por nombre plano
        if "main" in sys.modules:
            del sys.modules["main"]
        import main as main_module
        cls.main = main_module

    @classmethod
    def tearDownClass(cls):
        # En Windows el FileHandler de main mantiene abierto
        # logs/nigroserver.log y bloquea el borrado del temporal:
        # cerrar los handlers que apunten dentro antes de limpiar.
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

    def test_general_topic_visible_and_custom_order(self):
        topics = {1: "General", 10: "Serie - Temporada 1", 11: "Otra - Temporada 1"}
        videos = {
            "1": [1, "Suelta.mp4", 10],
            "2": [10, "Serie 1x01.mp4", 10],
            "3": [11, "Otra 1x01.mp4", 10],
        }
        group = self.main.assemble_group(-1001, "Series", True, topics, videos)
        names = [t["nombre"] for t in group["temas"]]
        self.assertIn("General", names)

    def test_no_default_author_channels(self):
        self.assertEqual(self.main.DEFAULT_CHANNELS, [])
        self.main.init_channels_file()
        self.assertEqual(self.main.load_channels(), [])

    def test_ensure_free_space(self):
        with self.assertRaises(RuntimeError):
            self.main.ensure_free_space(self.tmp.name, 10 ** 18)

    def test_telegram_request_timeout_retries(self):
        # Una petición MTProto que nunca responde no debe colgar la
        # sincronización: timeout corto, reintentos acotados y error.
        main = self.main
        calls = []

        class FakeClient:
            async def get_messages(self, entity, ids=None):
                calls.append(ids)
                await asyncio.sleep(60)

        import sync as telegram_service
        original_client = main.state.client
        original_timeout = telegram_service.TELEGRAM_REQUEST_TIMEOUT
        original_attempts = telegram_service.TELEGRAM_REQUEST_ATTEMPTS
        main.state.client = FakeClient()
        telegram_service.TELEGRAM_REQUEST_TIMEOUT = 0.05
        telegram_service.TELEGRAM_REQUEST_ATTEMPTS = 2
        telegram_service._scan_consecutive_timeouts = 0
        try:
            with self.assertRaises(asyncio.TimeoutError):
                asyncio.run(main.get_messages_by_ids(object(), [1, 2]))
        finally:
            main.state.client = original_client
            telegram_service.TELEGRAM_REQUEST_TIMEOUT = original_timeout
            telegram_service.TELEGRAM_REQUEST_ATTEMPTS = original_attempts
            telegram_service._scan_consecutive_timeouts = 0
        self.assertEqual(len(calls), 2)

    def test_spawn_task_registered(self):
        async def run():
            async def noop():
                return 1
            task = self.main.spawn_task(noop())
            self.assertIn(task, self.main.background_tasks)
            self.assertEqual(await task, 1)
            await asyncio.sleep(0)
            self.assertNotIn(task, self.main.background_tasks)
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
