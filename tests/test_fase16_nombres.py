"""Limpieza de nombres de película (fase 16).

Comprueba tres cosas:

1. Que ``backend/titles.py`` da el nombre esperado en los casos que David ve
   a diario (release sucio -> ``Título (Año).mkv``).
2. Que la marca de versión ``(V.E.)`` (y sus hermanas ``(V.O.)``,
   ``(V.O.S.)``, ``(V.O.S.E.)``) sobrevive a la limpieza, que es lo que pidió.
3. Que ``js/titles.js`` y ``backend/titles.py`` dan exactamente el mismo
   resultado, para que la cola de subidas y el backend no se separen.
"""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.titles import movie_display_name, movie_title  # noqa: E402

# Nombres de release tal y como llegan, con su resultado esperado.
CASOS = {
    "Encanto.(Jared.Bush,2021).(Spanish.English.Subs).WEBDL.1080p.x264-AC3."
    "(filibusteros.com).mp4": "Encanto (2021).mkv",
    "Dune.Parte.Dos.(2024).(Spanish.English.Subs).WEBDL.1080p.x264-AC3."
    "(filibusteros.com).mkv": "Dune Parte Dos (2024).mkv",
    "Blade.Runner.2049.(2017).1080p.BluRay.x264-GROUP.mkv":
        "Blade Runner 2049 (2017).mkv",
    "Spider-Man.Across.the.Spider-Verse.(2023).2160p.WEB-DL.DDP5.1.Atmos-FLUX.mkv":
        "Spider-Man Across the Spider-Verse (2023).mkv",
    "El.Señor.de.los.Anillos.Las.Dos.Torres.(2002).(Spanish.English.Subs)."
    "(filibusteros.com).mkv":
        "El Señor de los Anillos Las Dos Torres (2002).mkv",
    "1917.(2019).1080p.BluRay.x264-GROUP.mkv": "1917 (2019).mkv",
    "1917.1080p.BluRay.mkv": "1917.mkv",
    "2012.(2009).1080p.mkv": "2012 (2009).mkv",
    "2012.1080p.mkv": "2012.mkv",
    "Sin.Anio.Ni.Nada.1080p.WEBDL.x264-GRUPO.mkv": "Sin Anio Ni Nada.mkv",
    "Interstellar.(2014).[1080p][BluRay][x264][AC3 5.1][Spanish].mkv":
        "Interstellar (2014).mkv",
    "El.Curioso.Caso.de.Benjamin.Button.(2008).HDTV.720p.mkv":
        "El Curioso Caso de Benjamin Button (2008).mkv",
}

# La marca de versión extendida que David quiere conservar.
VERSIONES = {
    "Dune.(2021).(V.E.).1080p.BluRay.x264.mkv": "Dune (2021) (V.E.).mkv",
    "Pelicula.(2019).(v.e.).mkv": "Pelicula (2019) (V.E.).mkv",
    "Pelicula.(2019).(v.o.s.e.).mkv": "Pelicula (2019) (V.O.S.E.).mkv",
    "Amelie.(2001).(V.O.).mkv": "Amelie (2001) (V.O.).mkv",
    "Amelie.(2001).(v.o.s.).mkv": "Amelie (2001) (V.O.S.).mkv",
    "Sin.Anio.(V.E.).mkv": "Sin Anio (V.E.).mkv",
}

# Nombres ya limpios de su carpeta: no se tocan (salvo la extensión a .mkv).
YA_LIMPIOS = [
    "Abajo el Periscopio.avi",
    "Agárralo como puedas (1988).mkv",
    "Agárralo como puedas 2 y medio (1991).mkv",
    "Aladdin 2 - El retorno de Jafar.avi",
    "Ant-Man.avi",
    "Ant-Man 2.avi",
    "Blade of the 47 Ronin (2022).avi",
    "Boku no Hero The Movie - You're Next.mp4",
    "Como Entrenar a tu Dragon - 1.avi",
    "Criminales a la vista (2023).avi",
    "Cronicas de Navidad 2 (2020).avi",
    "El Señor de los Anillos Las Dos Torres (2002).mkv",
    "Encanto (2021).mkv",
    "Dune (2021) (V.E.).mkv",
]

PARIDAD_JS = """
const fs = require('fs');
const vm = require('vm');
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx, {filename: 'titles.js'});
const t = ctx.TeleVaultTitles;
const entradas = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const salida = entradas.map(n => ({
  titulo: t.cleanMovieName(n),
  nombre: t.movieDisplayName(n),
}));
process.stdout.write(JSON.stringify(salida));
"""


class Fase16NombresTests(unittest.TestCase):
    def test_casos_reales(self):
        for entrada, esperado in CASOS.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(movie_display_name(entrada), esperado)

    def test_conserva_marca_de_version(self):
        for entrada, esperado in VERSIONES.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(movie_display_name(entrada), esperado)
        # (V.E.) nunca se pierde, dé donde dé el nombre
        for entrada in CASOS:
            self.assertNotIn("(V.E.)", movie_display_name(entrada))

    def test_nombres_ya_limpios_no_cambian(self):
        for nombre in YA_LIMPIOS:
            with self.subTest(nombre=nombre):
                base = nombre.rsplit(".", 1)[0]
                self.assertEqual(movie_title(nombre), base)

    def test_idempotente(self):
        for entrada in list(CASOS) + list(VERSIONES) + YA_LIMPIOS:
            with self.subTest(entrada=entrada):
                una = movie_display_name(entrada)
                self.assertEqual(movie_display_name(una), una)

    def test_extension_por_defecto(self):
        self.assertEqual(movie_display_name("Coco.(2017).mp4"), "Coco (2017).mkv")
        self.assertEqual(movie_display_name("Coco.(2017)", ".mkv"), "Coco (2017).mkv")

    def test_vacio(self):
        self.assertEqual(movie_title(""), "")
        self.assertEqual(movie_title(None), "")

    def test_paridad_python_js(self):
        if not shutil.which("node"):
            self.skipTest("node no está disponible")
        entradas = list(CASOS) + list(VERSIONES) + YA_LIMPIOS
        script = Path(self._tmp("paridad.js"))
        datos = Path(self._tmp("entradas.json"))
        script.write_text(PARIDAD_JS, encoding="utf-8")
        datos.write_text(json.dumps(entradas), encoding="utf-8")
        salida = subprocess.run(
            ["node", str(script), str(ROOT / "js" / "titles.js"), str(datos)],
            check=True, capture_output=True, text=True, encoding="utf-8")
        js = json.loads(salida.stdout)
        for entrada, resultado in zip(entradas, js):
            with self.subTest(entrada=entrada):
                self.assertEqual(resultado["titulo"], movie_title(entrada))
                self.assertEqual(resultado["nombre"], movie_display_name(entrada))

    def _tmp(self, nombre):
        import tempfile
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        return str(Path(carpeta) / nombre)


if __name__ == "__main__":
    unittest.main()
