// Los avisos del panel de cuenta se pintan aunque lleguen con un código de error (E-27).
//
// HTMX no pinta por defecto una respuesta 4xx o 5xx. El panel de la zona A responde así a lo
// que el usuario tiene que leer: un correo que no es institucional (422), un enlace pedido hace
// un momento (429) o una base de datos que no responde (503). Sin esto, el aviso llegaba al
// navegador y no se veía. Solo se pinta el HTML que devuelven las rutas de cuenta, y solo con
// esos tres códigos: cualquier otro error sigue siendo un error.
"use strict";

(() => {
  const PREFIJO = "/fragmentos/cuenta/";
  const AVISOS = [422, 429, 503];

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
