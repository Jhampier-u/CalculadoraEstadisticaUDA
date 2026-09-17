// Los avisos del panel de cuenta se pintan aunque lleguen con un código de error (E-27).
//
// HTMX no pinta por defecto una respuesta 4xx o 5xx. Las rutas de cuenta responden así a lo que el
// usuario tiene que leer: una sesión que ya no existe (403), un análisis que no está (404), unos
// datos que han cambiado antes de guardar (409), un correo que no es institucional (422), un
// enlace pedido hace un momento (429) o una base de datos que no responde (503). Sin esto, el aviso
// llegaba al navegador y no se veía. Solo se pinta el HTML que devuelven las rutas de cuenta, y solo
// con esos códigos: cualquier otro error sigue siendo un error, y lo dice avisos.js.
"use strict";

(() => {
  const PREFIJO = "/fragmentos/cuenta/";
  const AVISOS = [403, 404, 409, 422, 429, 503];

  document.addEventListener("htmx:beforeSwap", (evento) => {
    const detalle = evento.detail;
    const ruta = detalle?.requestConfig?.path ?? detalle?.pathInfo?.requestPath ?? "";
    const tipo = detalle.xhr.getResponseHeader("Content-Type") ?? "";
    if (ruta.startsWith(PREFIJO) && AVISOS.includes(detalle.xhr.status) && tipo.startsWith("text/html")) {
      detalle.shouldSwap = true;
      detalle.isError = false;
    }
  });
})();
