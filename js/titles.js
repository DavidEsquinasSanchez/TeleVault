// Limpieza del nombre de una película antes de subirla.
//
// De "Encanto.(Jared.Bush,2021).(Spanish.English.Subs).WEBDL.1080p.x264-AC3.
// (filibusteros.com).mp4" saca "Encanto (2021)": título y, como mucho, el año
// entre paréntesis si venía en el nombre original.
//
// Es la misma lógica que backend/titles.py; tests/test_fase16_nombres.py
// comprueba con Node que las dos versiones dan el mismo resultado.
(function (global) {
    'use strict';

    const ANIO_MAX = 2027;
    const ANIO_MIN = 1900;

    const TLD = '(?:com|org|net|tv|cc|me|info|es|io|to|ws|biz|link|site|xyz|nz|se|li|am)';
    const GRUPO_DOMINIO = new RegExp('(^|[\\s(\\[])[\\w-]+\\.(?:' + TLD + ')(?=$|[\\s)\\].,])', 'gi');

    const RESOLUCION = '(?:2160p|1080p|1080i|720p|576p|480p|4k|uhd|hdr10\\+?|hdr|dv|dolby\\.?vision|sdr)';
    const FUENTE = '(?:web[-. ]?dl|webrip|web|bluray|blu[-. ]?ray|bdrip|brrip|bdremux|remux|dvdrip|' +
        'dvdscr|dvd|hdtv|hdrip|pdtv|camrip|cam|telesync|ts|tc|scr|screener|vhsrip)';
    const CODEC = '(?:x264|x265|h\\.?264|h\\.?265|hevc|avc|xvid|divx|av1|vp9|10bit|8bit|hi10p)';
    const AUDIO = '(?:ac3|eac3|aac|dts(?:[-. ]?hd)?|truehd|atmos|ddp?[0-9.]*|flac|mp3|opus)';
    const IDIOMA = '(?:spanish|english|ingles|inglés|castellano|latino|español|espanol|dual|vose|vosi|' +
        'vo|ve|v\\.o\\.|v\\.e\\.|subs?|subtitulad[oa]s?|subtitles?|multi|lat|latin|' +
        'es|esp|eng|ita|fra|ger|jap|kor|chi|rus|por|forzados?|forced)';
    const EXTRA = '(?:proper|repack|internal|extended|unrated|remastered|director\'?s\\.?cut|imax|' +
        'criterion|limited|complete|fullbluray|completa|microhd|v2|v3|dubbed|reencoded|hqrip)';

    const JUNK_TOKEN = new RegExp('^(?:' + RESOLUCION + '|' + FUENTE + '|' + CODEC + '|' +
        AUDIO + '|' + IDIOMA + '|' + EXTRA + ')$', 'i');
    const ANIO = /\b(19\d{2}|20[0-4]\d)\b/g;
    const CANALES = /\b[257][.\s][01]\b/g;
    const COMPUESTOS = new RegExp(
        '\\b(?:ddp?|ac3|eac3|aac|dts(?:[-. ]?hd)?|truehd|atmos|mp3)[\\s._-]*[257][.\\s]?[01]\\b' +
        '|\\b(?:x264|x265|h\\.?264|h\\.?265|hevc|avc|xvid)[-.]([A-Za-z0-9]{2,12})\\b', 'gi');
    const VERSION_TAG = /\(\s*(v\.?\s?[eo]\.?(?:\s?s\.?)?(?:\s?e\.?)?)\s*\)/gi;
    const VERSION_CANONICA = { ve: '(V.E.)', vo: '(V.O.)', vos: '(V.O.S.)', vose: '(V.O.S.E.)' };
    const MARCA = '\u0001';
    const EXT_VIDEO = /\.(?:mp4|mkv|avi|mov|webm|m4v|wmv|flv|ts|m2ts|mpg|mpeg|ogv)$/i;

    function esBasura(token) {
        if (/^[-–—]$/.test(token)) return false;
        const t = token.replace(/^[-–—.,()\[\]]+/, '').replace(/[-–—.,()\[\]]+$/, '');
        if (!t) return true;
        if (JUNK_TOKEN.test(t)) return true;
        const partes = t.split(/[-–—]/).filter(Boolean);
        return partes.length > 0 && partes.every(p => JUNK_TOKEN.test(p));
    }

    function limpiarGrupo(contenido) {
        const tokens = contenido.split(/[\s,]+/).filter(Boolean);
        if (!tokens.length) return { queda: '', anio: null };
        if (tokens.every(t => t.length <= 2 && t === t.toUpperCase())) {
            return { queda: '', anio: null };
        }
        let anio = null;
        const quedan = [];
        for (const token of tokens) {
            const limpio = token.replace(/[()]/g, '');
            const m = /^(19\d{2}|20[0-4]\d)$/.exec(limpio);
            if (m && Number(m[1]) >= ANIO_MIN && Number(m[1]) <= ANIO_MAX) {
                if (!anio) anio = m[1];
                continue;
            }
            if (esBasura(token)) continue;
            quedan.push(token);
        }
        if (!quedan.length || anio) return { queda: '', anio: anio };
        return { queda: '(' + quedan.join(' ') + ')', anio: anio };
    }

    // Título limpio: "Título" o "Título (Año)", con la marca de versión si la había.
    function cleanMovieName(nombre) {
        let base = String(nombre || '').trim().split(/[\\/]/).pop();
        const extMatch = EXT_VIDEO.exec(base);
        if (extMatch) base = base.slice(0, extMatch.index);

        const versiones = [];
        let texto = base.replace(VERSION_TAG, (todo, letras) => {
            const clave = String(letras).replace(/[.\s]/g, '').toLowerCase();
            const canonica = VERSION_CANONICA[clave];
            if (!canonica) return todo;
            versiones.push(canonica);
            return ' ' + MARCA + ' ';
        });

        texto = texto.replace(GRUPO_DOMINIO, '$1');
        texto = texto.replace(/\[[^\]]*\]/g, ' ');
        texto = texto.replace(/[._]+/g, ' ');
        texto = texto.replace(/\s+/g, ' ').trim();
        texto = texto.replace(CANALES, ' ');
        texto = texto.replace(COMPUESTOS, ' ');

        let anio = null;
        texto = texto.replace(/\(([^()]*)\)/g, (todo, contenido) => {
            const r = limpiarGrupo(contenido);
            if (r.anio && !anio) anio = r.anio;
            return r.queda ? ' ' + r.queda + ' ' : ' ';
        });

        if (!anio) {
            const sueltos = [];
            let m;
            const re = new RegExp(ANIO.source, 'g');
            while ((m = re.exec(texto)) !== null) {
                if (Number(m[1]) >= ANIO_MIN && Number(m[1]) <= ANIO_MAX) {
                    sueltos.push({ index: m.index, texto: m[1] });
                }
            }
            if (sueltos.length) {
                const ultimo = sueltos[sueltos.length - 1];
                const resto = (texto.slice(0, ultimo.index) + ' ' +
                    texto.slice(ultimo.index + ultimo.texto.length)).replace(/^[\s\-–—.,]+|[\s\-–—.,]+$/g, '');
                if (resto) {
                    anio = ultimo.texto;
                    texto = resto;
                }
            }
        }

        const tokens = texto.split(/\s+/).filter(Boolean);
        const limpios = [];
        let basuraPrevia = false;
        for (const token of tokens) {
            if (token.indexOf(MARCA) >= 0) { basuraPrevia = false; continue; }
            if (esBasura(token)) { basuraPrevia = true; continue; }
            const partes = token.split(/[-–—]/).filter(Boolean);
            if (partes.length > 1 && esBasura(partes[0]) && /^[A-Z0-9]{2,12}$/.test(partes[partes.length - 1])) {
                basuraPrevia = false;
                continue;
            }
            if (basuraPrevia && /^-?[A-Z0-9]{2,12}$/.test(token)) { basuraPrevia = false; continue; }
            limpios.push(token);
            basuraPrevia = false;
        }
        texto = limpios.join(' ');

        // Guiones dentro de una palabra se respetan (Ant-Man); los sueltos, " - "
        texto = texto.replace(/(\w)[-–—](\w)/g, '$1\u0000$2');
        texto = texto.replace(/\s*[-–—]\s*/g, ' - ');
        texto = texto.replace(/(?:\s*-\s*)+/g, ' - ');
        texto = texto.replace(/\u0000/g, '-');
        texto = texto.replace(/\s+/g, ' ').replace(/^[\s\-–—.,]+|[\s\-–—.,]+$/g, '');

        if (!texto && anio) { texto = anio; anio = null; }

        let titulo = anio ? texto + ' (' + anio + ')' : texto;
        if (versiones.length) titulo = titulo + ' ' + versiones.join(' ');
        return titulo.replace(/\s+/g, ' ').trim();
    }

    function movieDisplayName(nombre, extension) {
        const ext = extension || '.mkv';
        return cleanMovieName(nombre) + ext;
    }

    global.TeleVaultTitles = { cleanMovieName: cleanMovieName, movieDisplayName: movieDisplayName };
})(typeof window !== 'undefined' ? window : globalThis);
