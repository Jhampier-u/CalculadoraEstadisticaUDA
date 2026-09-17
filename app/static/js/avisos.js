// Los errores de fuera de la rejilla también se dicen, con su causa y qué hacer (RF-IUS-07, E-28).
//
// HTMX no pinta una respuesta de error. La rejilla tiene su propio aviso (rejilla.js) y el panel de
// la cuenta pinta los avisos que le manda la aplicación (cuenta.js). Lo demás —el lienzo, las
// variables, los convenios, el muestreo, la lista de «Mi cuenta»— no decía nada si el proxy
// respondía 502 o 504, si fallaba la red o si una respuesta de error no se pintaba. Este aviso lo
// dice: el mensaje de la aplicación si la respuesta lo trae; si no, el que la página declara para su
// estado; y para un estado que no declara, el de uno inesperado, que también dice qué hacer. Nunca
// el código solo. Los textos los declara la página; el script no lleva ninguno.
"use strict";

(() => {
  const REJILLA = "/fragmentos/rejilla/";

  function region() {
    return document.getElementById("aviso-pantalla");
  }

  function deLaRejilla(detalle) {
    const ruta = detalle?.requestConfig?.path ?? detalle?.pathInfo?.requestPath ?? "";
    return ruta.startsWith(REJILLA);
  }

  function mensajeDeError(xhr, aviso) {
    try {
      const cuerpo = JSON.parse(xhr.responseText);
      if (typeof cuerpo?.mensaje === "string" && cuerpo.mensaje) {
        return cuerpo.mensaje;
      }
    } catch {
      // No es el cuerpo de error de la aplicación.
    }
    const declarado = aviso.getAttribute(`data-mensaje-${xhr.status}`);
    if (declarado) {
      return declarado;
    }
    return (aviso.dataset.mensajeError ?? "").replace("{estado}", String(xhr.status));
  }

  // Se muestra antes de escribir el texto: así la región, que es una alerta, lo anuncia.
  function mostrar(aviso, texto) {
    const destino = aviso.querySelector("[data-texto-aviso]");
    if (destino === null || !texto) {
      return;
    }
    aviso.hidden = false;
    destino.textContent = texto;
  }

  function ocultar() {
    const aviso = region();
    if (aviso !== null) {
      aviso.hidden = true;
    }
  }

  document.addEventListener("htmx:responseError", (evento) => {
    const aviso = region();
    if (aviso !== null && !deLaRejilla(evento.detail)) {
      mostrar(aviso, mensajeDeError(evento.detail.xhr, aviso));
    }
  });

  document.addEventListener("htmx:sendError", (evento) => {
    const aviso = region();
    if (aviso !== null && !deLaRejilla(evento.detail)) {
      mostrar(aviso, aviso.dataset.mensajeSinConexion ?? "");
    }
  });

  // Una operación que sale bien deja el aviso sin objeto.
  document.addEventListener("htmx:afterRequest", (evento) => {
    if (evento.detail.successful && !deLaRejilla(evento.detail)) {
      ocultar();
    }
  });

  document.addEventListener("click", (evento) => {
    if (evento.target instanceof Element && evento.target.closest("[data-cerrar-aviso]")) {
      ocultar();
    }
  });
})();
