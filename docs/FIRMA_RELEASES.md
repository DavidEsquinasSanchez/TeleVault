# Firma de releases de TeleVault

Desde la v3.7.2 (Fase 2), la instalación automática de actualizaciones solo
acepta releases **firmadas con Ed25519**. Este documento explica cómo generar
la clave, dónde guardarla y cómo firmar cada release.

## Cómo funciona

Cada release de GitHub publica tres assets:

| Asset | Contenido |
|---|---|
| `TeleVault-vX.Y.Z.zip` | El código de la versión (con `VERSION`, `backend/`, `index.html`, `js/`, `css/`, `requirements.txt`, ... en la raíz del zip o dentro de una única carpeta raíz). |
| `manifest.json` | `version`, `tag`, `file`, `sha256` y `size` del zip. |
| `manifest.json.sig` | Firma Ed25519 sobre los bytes exactos de `manifest.json`. |

Al actualizar, TeleVault:

1. Construye las URL internamente desde el repositorio fijado
   (`DavidEsquinasSanchez/TeleVault`); el cliente nunca aporta URL ni tag.
2. Verifica la firma del manifiesto con la clave pública instalada en
   `backend/release_public_key.pem`. **Si ese archivo no existe, la
   instalación automática queda bloqueada** (la comprobación de versión sigue
   funcionando).
3. Verifica que el SHA-256 y el tamaño del zip coinciden con el manifiesto
   firmado, que la versión es semver y estrictamente superior a la instalada
   (sin downgrades ni prereleases sobre versiones estables).
4. Extrae a staging validando rutas (Zip Slip), symlinks y límites de
   tamaño/entradas/ratio, comprueba la estructura mínima y que `VERSION`
   coincide con el manifiesto.
5. Intercambia los archivos guardando backup de cada uno; si algo falla
   (incluido `pip install`), revierte todo. Nunca sobrescribe datos del
   usuario (`.env`, `config.json`, `channels.json`, sesiones, `.venv`, `.git`,
   `data/`, `logs/`, ...) ni borra archivos obsoletos.
6. Si hay trabajos en curso (subidas, descargas, copias, auditoría, escaneo),
   la instalación se rechaza con HTTP 409. Tras instalar, el reinicio es
   ordenado (cierre limpio de uvicorn y relanzamiento por `iniciar.bat`); si
   TeleVault no se arrancó con `iniciar.bat`, hay que cerrarlo y abrirlo a mano.

## Dónde guardar la clave privada

- **En tu equipo local**, idealmente en una carpeta de red aislada de internet
  o en un disco que no se sincronice con la nube.
- **Nunca** en el repositorio, en GitHub (ni como secreto si puedes evitarlo),
  en Telegram (ni en Mensajes guardados: es nube sincronizada), ni en ningún
  chat o correo.
- La clave se genera **cifrada con una frase de paso** (PKCS8). Anota esa frase
  en tu **gestor de contraseñas** nada más generarla: sin la frase, la clave no
  sirve; sin la clave, no podrás firmar más releases.
- Haz una **copia de respaldo offline** de la clave privada cifrada (por
  ejemplo, un USB cifrado guardado en casa). La frase de paso no debe ir en el
  mismo sitio que la copia.

La clave **pública** no es secreta: va en el repositorio como
`backend/release_public_key.pem` y viaja dentro de cada zip de release.

## Generar el par de claves (una sola vez)

Requiere `cryptography` (`pip install "cryptography>=42,<46"`).

```powershell
python tools/sign_release.py generate-key `
    --private-key "D:\claves-aisladas\televault_release_private.pem" `
    --public-key backend/release_public_key.pem
```

La herramienta pide la frase de paso dos veces (sin mostrarla), guarda la
privada cifrada en la ruta indicada y escribe la pública. Después:

1. Anota la frase de paso en tu gestor de contraseñas.
2. Copia la privada cifrada a tu respaldo offline.
3. Sube **solo** `backend/release_public_key.pem` al repositorio en un commit
   (esto activa la instalación automática para las siguientes versiones).

> Importante: la primera release que los usuarios podrán instalar
> automáticamente es la primera que incluya la clave pública **y** esté
> firmada con su privada. Hasta que la pública esté en el código instalado,
> la actualización seguirá siendo manual.

## Firmar cada release

1. Prepara el zip de la versión con el código en la raíz (o en una única
   carpeta raíz), nombrado exactamente `TeleVault-vX.Y.Z.zip`, y con el
   archivo `VERSION` conteniendo `X.Y.Z`.
2. Firma:

   ```powershell
   python tools/sign_release.py sign `
       --zip TeleVault-vX.Y.Z.zip --version X.Y.Z `
       --private-key "D:\claves-aisladas\televault_release_private.pem"
   ```

   Te pedirá la frase de paso y generará `manifest.json` y
   `manifest.json.sig` junto al zip.
3. Crea la release en GitHub con tag `vX.Y.Z` y sube los tres assets:
   `TeleVault-vX.Y.Z.zip`, `manifest.json` y `manifest.json.sig`.
4. No modifiques el zip después de firmar: cualquier cambio invalida el
   SHA-256 del manifiesto y TeleVault rechazará la instalación.

## Rotación de clave

Si la clave privada se pierde o sospechas que se ha filtrado:

1. Genera un par nuevo con `generate-key --force` en una ruta nueva.
2. Publica una release firmada con la clave **antigua** que incluya la clave
   pública **nueva** en `backend/release_public_key.pem`. Así las
   instalaciones existentes aceptan el cambio de clave.
3. A partir de ahí, firma con la clave nueva.
4. Si la antigua se filtró, asume que cualquiera pudo firmar releases falsas
   para quien aún tenga la pública antigua: avisa a los usuarios y pídeles que
   actualicen manualmente a la versión con la clave nueva.
5. Si perdiste la privada sin respaldo, no hay forma de firmar para las
   instalaciones actuales: la siguiente versión tendrá que instalarse
   manualmente e incluir la nueva clave pública.
