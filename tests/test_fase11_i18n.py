import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_translations():
    src = (ROOT / "js" / "i18n.js").read_text(encoding="utf-8")
    match = re.search(r"const translations = (\{.*?\n    \});", src, re.S)
    assert match, "no se encontró el diccionario de traducciones"
    # Por stdin: en Windows la línea de comandos tiene límite (~32k) y el
    # diccionario completo lo supera (WinError 206).
    script = f"const t={match.group(1)}; console.log(JSON.stringify(t))"
    out = subprocess.check_output(
        ["node", "-"], input=script, text=True, encoding="utf-8")
    return json.loads(out)


def flatten(d, prefix=""):
    result = {}
    for key, value in d.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            result.update(flatten(value, full))
        else:
            result[full] = value
    return result


class I18nCompletaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.translations = load_translations()
        cls.es = flatten(cls.translations["es"])
        cls.en = flatten(cls.translations["en"])

    def test_paridad_claves_es_en(self):
        self.assertEqual(set(self.es), set(self.en))

    def test_claves_referenciadas_definidas(self):
        refs = set()
        for name in ("index.html", "js/telegram.js") + tuple(f"js/{n}" for n in ("app.js", "sidebar.js", "form.js", "downloads.js", "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js")):
            text = (ROOT / name).read_text(encoding="utf-8")
            refs |= set(re.findall(r'data-i18n(?:-[a-z]+)?="([^"]+)"', text))
            refs |= set(re.findall(r"\bt\(\s*'([^']+)'", text))
            refs |= set(re.findall(r"\btn\(\s*'([^']+)'", text))
            refs |= set(re.findall(r"\btvT\(\s*'([^']+)'", text))
        undefined = sorted(
            ref for ref in refs
            if ref not in self.es
            and not any(f"{ref}_{suffix}" in self.es
                        for suffix in ("one", "other")))
        self.assertEqual(undefined, [])

    def test_guia_bilingue(self):
        guide_keys = [k for k in self.es if re.fullmatch(r"modals\.guide\.p\d+", k)]
        self.assertGreaterEqual(len(guide_keys), 30)
        for key in guide_keys:
            self.assertTrue(self.en[key].strip())

    def test_mensajes_dinamicos_bilingues(self):
        dyn = [k for k in self.es if k.startswith("dyn.")]
        self.assertGreaterEqual(len(dyn), 40)


if __name__ == "__main__":
    unittest.main()
