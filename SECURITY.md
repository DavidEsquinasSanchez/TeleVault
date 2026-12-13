# Política de seguridad de TeleVault

TeleVault es una aplicación **local**: escucha solo en `127.0.0.1:3000`,
guarda tus credenciales y tu sesión de Telegram en tu propio equipo y usa
tu bot y tus claves MTProto para hablar con Telegram. Su seguridad depende
tanto del código como de cómo protejas ese equipo y esos secretos.

## Versiones soportadas

| Versión | Soporte |
|---|---|
| 3.9.x | ✅ Actual: recibe correcciones de seguridad |
| < 3.9 | ❌ Sin soporte: actualiza antes de reportar |

No hay soporte para versiones antiguas ni parches retroactivos garantizados.

## Cómo reportar una vulnerabilidad

**No abras una issue pública** con una vulnerabilidad, y nunca pegues en
público tokens, API hash, archivos `.session`, enlaces de invitación,
`config.json`, `.secrets_key` ni capturas que los muestren.

1. Usa el reporte privado de GitHub: pestaña **Security** del repositorio
   → **Report a vulnerability** (GitHub Security Advisories).
2. Si esa opción no está disponible, contacta en privado con el mantenedor
   por un canal que no sea público y pide un medio seguro para enviar el
   detalle.
3. Incluye: versión de TeleVault, sistema operativo y Python, pasos para
   reproducirlo con datos ficticios, impacto que crees que tiene y, si lo
   tienes, una propuesta de corrección. Redacta cualquier secreto de los
   logs antes de adjuntarlos.

Es un proyecto personal sin SLA: se hará lo posible por responder y
corregir, pero no se garantizan plazos. Por favor, da un margen razonable
para publicar la corrección antes de divulgar el fallo.

## Alcance y modelo de amenaza

Dentro de alcance: ejecución de código o acceso a archivos a través de la
interfaz/API local, fuga de secretos (token, API hash, sesión, token de
API local), suplantación del propietario del bot, XSS en la interfaz,
rutas de descarga fuera de la carpeta elegida, restauración de caché
maliciosa y compromiso del actualizador o de las dependencias.

Fuera de alcance (responsabilidad del usuario): un equipo ya comprometido,
exponer el puerto 3000 a internet o a la red local (TeleVault está pensado
solo para `127.0.0.1`; no lo publiques con port forwarding ni proxies sin
autenticación adicional), compartir tus secretos, y los límites o
sanciones que Telegram aplique a tu bot o tu cuenta.

## Secretos: qué proteger y cómo rotarlos

Estos archivos equivalen a las llaves de tu bot y tu sesión; están en
`.gitignore` y nunca deben subirse a git ni compartirse:

- `.env` — token del bot y claves MTProto si configuras por entorno.
- `backend/config.json` — credenciales cifradas en reposo; la clave local
  está en `backend/.secrets_key`. Copiar uno sin el otro no sirve, pero
  juntos dan acceso completo: protégelos como un todo.
- `backend/nigroserver_session.session` — sesión MTProto del bot.
- `backend/.api_token` — token de la API local.
- Enlaces de invitación privados (`TG_INVITE_LINK`): son secretos de
  acceso al canal/grupo.

Si sospechas que algo se ha filtrado:

1. **Token del bot:** revócalo y genera uno nuevo en @BotFather
   (`/revoke`), y configúralo de nuevo en TeleVault.
2. **API hash:** regenera tus claves en https://my.telegram.org si tu
   cuenta lo permite y actualiza la configuración.
3. **Sesión:** detén TeleVault, borra el archivo `.session` y vuelve a
   conectar; revisa en Telegram las sesiones activas de tu cuenta.
4. **Propietario del bot:** desvincúlalo desde la interfaz local
   (Configurar Bot → Sincronización en la Nube) y vuelve a emparejar tu
   chat con `/pair <código>`. Nadie puede vincularse sin un código de un
   solo uso generado en tu interfaz local.
5. **Token de API local:** rótalo desde Configurar Bot; las sesiones
   anteriores quedan invalidadas.
6. **Enlace de invitación:** revócalo o genera uno nuevo desde los ajustes
   del canal/grupo en Telegram.

## Actualizaciones y firma de releases

La instalación automática solo acepta releases firmadas con Ed25519
(`manifest.json` + `manifest.json.sig`) verificadas contra la clave pública
instalada en `backend/release_public_key.pem`; el manifiesto fija el
SHA-256 y el tamaño del zip, y la instalación es transaccional con
rollback. El procedimiento completo está en
[`docs/FIRMA_RELEASES.md`](docs/FIRMA_RELEASES.md).

> **Estado actual:** la clave pública está publicada en el repositorio
> desde la 3.9.0 (`backend/release_public_key.pem`). Las versiones
> anteriores deben actualizarse manualmente una última vez; a partir de
> la 3.9.0 solo se instalan automáticamente releases firmadas con la
> clave privada correspondiente. Desconfía de cualquier zip de TeleVault
> que no venga de GitHub Releases.

## Dependencias

Las dependencias se instalan desde `requirements.lock`, versionado con
hashes SHA-256 (`pip install --require-hashes`), y Dependabot propone
actualizaciones semanales que pasan por CI antes de mergearse. Si
encuentras una vulnerabilidad en una dependencia, repórtala también por el
canal privado indicando el paquete y la versión del lock.
