import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Fase7DragDropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = "\n".join((ROOT / "js" / n).read_text(encoding="utf-8") for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js"))
        cls.main = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "backend").glob("*.py")))
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")

    def test_drop_overlay_and_handler(self):
        self.assertIn('id="dropOverlay"', self.html)
        self.assertIn("dropFiles(valid)", self.app)
        self.assertIn("addFilesToQueue(files)", self.app)

    def test_sidebar_search(self):
        self.assertIn('id="inputSidebarSearch"', self.html)
        self.assertIn("sidebarSearchQuery", self.app)
        self.assertIn("createElement('mark')", self.app)

    def test_drop_endpoint_limits(self):
        self.assertIn('@app.post("/api/drop_files")', self.main)
        self.assertIn("MAX_DROP_FILES", self.main)
        self.assertIn("DROP_VIDEO_EXTENSIONS", self.main)
        self.assertIn("drop_dir.resolve() not in dest.parents", self.main)


if __name__ == "__main__":
    unittest.main()
