import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Fase6RendimientoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))

    def test_log_limit_and_autoscroll_pause(self):
        self.assertIn("LOG_MAX_LINES = 500", self.app)
        self.assertIn("stickToBottom", self.app)

    def test_debounce_helper_and_audit_search(self):
        self.assertIn("TeleVaultPerf", self.app)
        self.assertIn("debounce(() => {\n        auditSearchQuery", self.app)

    def test_lazy_sidebar_videos(self):
        self.assertIn("buildVideoList", self.app)
        self.assertIn("LAZY_VIDEO_LIMIT = 200", self.app)
        self.assertIn("if (open) buildVideoList();", self.app)

    def test_download_table_render_throttle(self):
        self.assertIn("_lastRender", self.app)


if __name__ == "__main__":
    unittest.main()
