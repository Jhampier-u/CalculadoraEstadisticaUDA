// Los avisos del panel de cuenta se pintan aunque lleguen con un código de error (E-27).
//
// HTMX no pinta por defecto una respuesta 4xx o 5xx. Las rutas de cuenta responden así a lo que el
// usuario tiene que leer: una sesión que ya no existe (403), un análisis que no está (404), unos
// datos que han cambiado antes de guardar (409), un correo que no es institucional (422), un
// enlace pedido hace un momento (429) o una base de datos que no responde (503). Sin esto, el aviso
// llegaba al navegador y no se veía. Solo se pinta el HTML que devuelven las rutas de cuenta, y solo
// con esos códigos: cualquier otro error sigue siendo un error, y lo dice avisos.js.
//
// WP-B · «Guardar datos» guarda lo que muestra la rejilla (RF-SES-05), y el servidor guarda la versión
// que tiene. Tras un fallo de red, lo escrito espera en la cola de la rejilla para reintentarse
// (RNF-FIA-05): la rejilla enseña valores que el servidor aún no tiene, y guardar entonces guardaría
// otros. Mientras alguna celda o nombre de la rejilla difiera de lo que pintó el servidor, «Guardar
// datos» no sale y lo dice, con el aviso que declara su formulario: el script no lleva textos.
"use strict";

(() => {
  const PREFIJO = "/fragmentos/cuenta/";
  const AVISOS = [403, 404, 409, 422, 429, 503];
  const GUARDAR_DATOS = "/fragmentos/cuenta/guardar-conjunto";

  document.addEventListener("htmx:beforeSwap", (evento) => {
    const detalle = evento.detail;
    const ruta = detalle?.requestConfig?.path ?? detalle?.pathInfo?.requestPath ?? "";
    const tipo = detalle.xhr.getResponseHeader("Content-Type") ?? "";
    if (ruta.startsWith(PREFIJO) && AVISOS.includes(detalle.xhr.status) && tipo.startsWith("text/html")) {
      detalle.shouldSwap = true;
      detalle.isError = false;
    }
  });

  // Lo que la rejilla enseña y el servidor no ha guardado: lo escrito que aún no ha salido o que espera
  // su reintento. Lo que el servidor pinta es el valor inicial de cada campo.
  function cambiosSinGuardar() {
    return Array.from(document.querySelectorAll("#rejilla input[data-x]")).some(
      (entrada) => entrada.value !== entrada.defaultValue,
    );
  }

  // En su turno de la cola de la zona B, detrás de lo que ya ha salido: si esa edición se ha guardado,
  // su campo ya tiene el valor que pintó el servidor.
  document.addEventListener("htmx:beforeRequest", (evento) => {
    const detalle = evento.detail;
    if (detalle?.requestConfig?.path !== GUARDAR_DATOS || !cambiosSinGuardar()) {
      return;
    }
    evento.preventDefault();
    const formulario = detalle.elt.closest("form");
    const region = document.getElementById("datos-guardar-estado");
    const texto = formulario?.dataset.mensajePendientes ?? "";
    if (region !== null && texto) {
      const aviso = document.createElement("span");
      aviso.className = "aviso-estado aviso-estado--error";
      aviso.textContent = texto;
      region.replaceChildren(aviso);
    }
  });
})();
