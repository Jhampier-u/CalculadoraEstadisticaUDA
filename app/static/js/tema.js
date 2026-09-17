/*
  El botón de tema (rediseño). Sin elegir nada decide el sistema, y la página llega del servidor
  sin «data-tema»; con un tema elegido, llega ya con él, porque el servidor lee su cookie.

  Este guion hace dos cosas que el servidor no puede:
  - ajustar el botón al tema que de verdad se ve cuando decide el sistema, que el servidor no
    conoce, también si el sistema cambia con la página abierta;
  - cambiar el tema al pulsar, sin esperar a la respuesta: HTMX envía el formulario, que solo
    guarda la elección (204), y el tema ya se ve.

  Sin textos: el nombre del botón («Tema oscuro») no cambia, y lo que cambia es si está pulsado.
*/
(function () {
  "use strict";

  var raiz = document.documentElement;
  var sistemaOscuro = window.matchMedia("(prefers-color-scheme: dark)");

  function temaVisible() {
    var elegido = raiz.getAttribute("data-tema");
    if (elegido === "claro" || elegido === "oscuro") {
      return elegido;
    }
    return sistemaOscuro.matches ? "oscuro" : "claro";
  }

  function ajustarBotones() {
    var oscuro = temaVisible() === "oscuro";
    document.querySelectorAll("[data-tema-alternar]").forEach(function (boton) {
      boton.setAttribute("aria-pressed", oscuro ? "true" : "false");
      boton.value = oscuro ? "claro" : "oscuro";
    });
  }

  // Al pulsar: el tema se ve ya. El valor del botón es el tema elegido, y HTMX lo envía tal cual;
  // el botón se ajusta cuando el formulario ya ha salido, para no enviar el tema contrario.
  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-tema-alternar]");
    if (!boton) {
      return;
    }
    raiz.setAttribute("data-tema", boton.value === "oscuro" ? "oscuro" : "claro");
    window.setTimeout(ajustarBotones, 0);
  });

  sistemaOscuro.addEventListener("change", ajustarBotones);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ajustarBotones);
  } else {
    ajustarBotones();
  }
})();
