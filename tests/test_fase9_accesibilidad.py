import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Fase9AccesibilidadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))
        cls.css = (ROOT / "css" / "styles.css").read_text(encoding="utf-8")
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.i18n = (ROOT / "js" / "i18n.js").read_text(encoding="utf-8")

    def test_focus_trap_and_restore(self):
        self.assertIn("lastFocusedBeforeModal", self.app)
        self.assertIn("modalObserver", self.app)

    def test_aria_live_and_reduced_motion(self):
        self.assertIn('aria-live="polite"', self.html)
        self.assertIn("prefers-reduced-motion", self.css)

    def test_tabs_keyboard_and_sidebar_inert(self):
        self.assertIn("ArrowRight", self.app)
        self.assertIn("sidebar.inert", self.app)

    def test_pluralization_helper(self):
        self.assertIn("tn(key, count", self.i18n)


if __name__ == "__main__":
    unittest.main()
