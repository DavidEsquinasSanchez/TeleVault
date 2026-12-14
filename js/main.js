// js/main.js — arranque
// Extraído mecánicamente de app.js (Fase 14). Scripts clásicos cargados
// en orden desde index.html: comparten ámbito global, sin bundler.

btnClearLog.addEventListener('click', () => { logConsole.innerHTML = ''; });

init();
