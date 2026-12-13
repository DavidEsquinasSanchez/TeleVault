# Changelog

## [3.7.1] - 2026-12-13

Fase 0/1 del plan de corrección P0/P1: contención y cierre de lo explotable.

### Seguridad
- **Propietario del bot por emparejamiento:** ya nadie se convierte en
  propietario por escribir al bot. El chat se vincula con un código de un
  solo uso (10 minutos, guardado hasheado) generado en la interfaz local y
  enviado como `/pair <código>`. El propietario es inmutable; desvincularlo
  solo se puede desde la interfaz local. `/backup`, `/restore` y `/status`
  se rechazan para cualquier otro chat y el intento queda en el log. Si ya
  tenías un chat vinculado, se respeta.
- **Token API fuera del DOM:** la autenticación local pasa a cookie
  `HttpOnly` con `SameSite=Strict`; el token ya no se inyecta en el HTML,
  no se expone en JavaScript y no viaja en la URL de los streams SSE.
- **XSS:** títulos de canales/temas, rutas de auditoría, errores, búsqueda
  y opciones de destino se insertan como texto (DOM/`textContent`, con
  nodos `<mark>` para el resaltado), nunca como HTML.
- **Descargas:** los nombres se sanean como nombre de archivo (sin rutas,
  `..`, caracteres ni nombres reservados de Windows), la extensión debe
  estar en una lista permitida y el destino final se verifica dentro de la
  carpeta elegida.
- **Actualizador:** la instalación automática queda desactivada hasta
  disponer de releases firmadas (Fase 2). La comprobación de nuevas
  versiones sigue activa; actualiza manualmente desde GitHub Releases.
- Eliminado el enlace privado de invitación que estaba en el código de
  `backend/resolver.py` (ahora se pasa por la variable `TG_INVITE_LINK`).

### Añadido
- Botones en Configurar Bot → Sincronización en la Nube para generar el
  código de emparejamiento y desvincular el propietario.
- Tests de regresión en `tests/` (saneado de nombres, emparejamiento y
  comprobación estática de los puntos XSS corregidos).
