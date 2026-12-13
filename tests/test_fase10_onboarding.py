import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Fase10OnboardingTests(unittest.TestCase):
    def test_start_sh_exists_and_health_check(self):
        sh = (ROOT / "start.sh").read_text(encoding="utf-8")
        self.assertIn("/api/health", sh)
        self.assertIn("--require-hashes", sh)
        self.assertIn("xdg-open", sh)

    def test_faq_and_readme_zip_install(self):
        faq = (ROOT / "docs" / "FAQ.md").read_text(encoding="utf-8")
        self.assertIn("/status", faq)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Sin Git", readme)
        self.assertIn("docs/FAQ.md", readme)


if __name__ == "__main__":
    unittest.main()
