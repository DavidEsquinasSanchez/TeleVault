# Preguntas frecuentes y errores comunes

## La aplicación no detecta una actualización
La tag de la release debe ser exactamente `vX.Y.Z` (sin punto tras la v,
p. ej. `v3.9.2`, no `v.3.9.1`) y la release debe incluir
`TeleVault-vX.Y.Z.zip`, `manifest.json` y `manifest.json.sig`. Sin clave
pública instalada o sin firma válida, la instalación automática se
bloquea por diseño.

## Se queda en "Sincronizando..." mucho tiempo
Desde v3.9.1 las peticiones a Telegram tienen timeout con registro en
`backend/logs/nigroserver.log`; desde v3.9.2, tras varios timeouts
seguidos la sincronización se rinde y usa la caché. Si persiste, revisa
las líneas `[SCAN]` del log y tu conexión.

## El bot no responde a /status
El bot solo atiende mientras TeleVault está arrancado en tu equipo, y
solo responde al propietario vinculado. Si no hay propietario, genera un
código en Configurar Bot → Sincronización en la Nube y envía
`/pair XXXX-XXXX` al bot en 10 minutos.

## "Hay trabajos en curso" al actualizar
La actualización se rechaza con escaneos, subidas, descargas o copias
activos. Espera a que terminen; si un escaneo está colgado, reinicia la
aplicación y actualiza después.

## Perdí `.secrets_key`
Sin ese archivo no se pueden descifrar el token del bot ni el API hash
guardados: habrá que reconfigurar el bot. Respáldalo junto a la sesión.

## Error al abrir el selector de archivos en Linux
Instala el paquete Tk de tu distribución (p. ej. `python3-tk`).

## Python no encontrado al arrancar
Necesitas Python 3.10-3.13. En Windows, `iniciar.bat` lo busca y crea el
entorno; en Linux/macOS usa `./start.sh`.
