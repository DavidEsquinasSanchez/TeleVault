"""Fase 14: frontend modular (scripts clásicos en orden, sin bundler)."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ("titles.js", "app.js", "sidebar.js", "form.js", "downloads.js",
           "copies.js", "uploads.js", "channels_bot.js", "audit.js", "main.js")

SMOKE = r"""
const fs = require('fs'), vm = require('vm'), path = require('path');
const root = process.argv[process.argv.length - 1];
function el(id = '') {
  const e = { id, children: [], style: {}, dataset: {}, value: '',
    textContent: '', innerHTML: '', className: '', disabled: false,
    checked: false, selectedIndex: -1, options: [], scrollHeight: 0,
    scrollTop: 0, clientHeight: 0, offsetParent: null,
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {}, removeEventListener() {},
    appendChild(c) { e.children.push(c); return c; },
    removeChild(c) { e.children = e.children.filter(x => x !== c); return c; },
    querySelector() { return el(); }, querySelectorAll() { return []; },
    setAttribute() {}, getAttribute() { return null; }, removeAttribute() {},
    focus() {}, click() {}, blur() {},
    getBoundingClientRect() { return { width: 100, height: 20, left: 0, top: 0, right: 100, bottom: 20 }; },
    closest() { return null; }, insertBefore(c) { return c; },
    replaceChildren() {}, scrollIntoView() {} };
  return e;
}
const byId = {};
const document = { body: el('body'), documentElement: el('html'),
  readyState: 'complete',
  getElementById(id) { return byId[id] || (byId[id] = el(id)); },
  createElement() { return el(); },
  createTextNode(t) { return { textContent: t }; },
  querySelector() { return el(); }, querySelectorAll() { return []; },
  addEventListener() {}, removeEventListener() {} };
const sandbox = { console, document,
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  navigator: { language: 'es', clipboard: { writeText: async () => {} } },
  location: { href: 'http://127.0.0.1:3000/', reload() {} },
  MutationObserver: class { observe() {} disconnect() {} },
  EventSource: class { close() {} addEventListener() {} },
  fetch: async () => ({ ok: true, status: 200, json: async () => ({}),
    text: async () => '', headers: { get() { return null; } } }),
  requestIdleCallback: cb => setTimeout(cb, 0),
  alert() {}, confirm() { return true; }, prompt() { return null; },
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
  URL, Blob: class {}, FormData: class { append() {} } };
sandbox.window = sandbox; sandbox.globalThis = sandbox; sandbox.self = sandbox;
sandbox.addEventListener = () => {}; sandbox.removeEventListener = () => {};
vm.createContext(sandbox);
const files = ['i18n.js', 'titles.js', 'telegram.js', 'app.js', 'sidebar.js',
  'form.js', 'downloads.js', 'copies.js', 'uploads.js', 'channels_bot.js',
  'audit.js', 'main.js'];
for (const f of files) {
  if (f === 'app.js') {
    sandbox.TelegramAPI = new Proxy({}, { get: () => async () => ({}) });
  }
  vm.runInContext(fs.readFileSync(path.join(root, 'js', f), 'utf8'),
    sandbox, { filename: f });
}
setTimeout(() => {
  if (typeof sandbox.parseEpisodeNumber !== 'function') process.exit(2);
  if (typeof sandbox.init !== 'function') process.exit(3);
  console.log('SMOKE OK');
}, 300);
"""


class Fase14FrontendModularTests(unittest.TestCase):
    def test_index_carga_modulos_en_orden(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        scripts = re.findall(r'<script src="js/([^"]+)"></script>', html)
        esperado = ["i18n.js", "titles.js", "telegram.js"] + [
            m for m in MODULES if m != "titles.js"]
        self.assertEqual(scripts, esperado)
        for name in scripts:
            self.assertTrue((ROOT / "js" / name).is_file(), name)

    def test_node_check_cada_modulo(self):
        for name in MODULES:
            subprocess.run(
                ["node", "--check", str(ROOT / "js" / name)],
                check=True, capture_output=True, text=True)

    def test_carga_en_orden_sin_errores(self):
        # DOM simulado: detecta TDZ/referencias rotas entre módulos al
        # cargar en el orden de index.html (sin navegador real).
        out = subprocess.check_output(
            ["node", "-", str(ROOT)], input=SMOKE, text=True,
            encoding="utf-8", timeout=60)
        self.assertIn("SMOKE OK", out)


if __name__ == "__main__":
    unittest.main()
