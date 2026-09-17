// El enlace de acceso lleva su testigo en el fragmento de la dirección (#testigo=…) (E-28).
//
// El navegador no envía el fragmento al servidor, así que no llega a ningún registro ni viaja en
// la consulta (ASVS 4.0.3 V8.3.1). Esta página lo lee, lo borra de la dirección para que no quede
// en el historial y lo envía en el cuerpo del formulario. Sin testigo también lo envía: el
// servidor responde que el enlace no es válido y cómo pedir otro.
"use strict";

(() => {
  document.addEventListener("DOMContentLoaded", () => {
    const formulario = document.getElementById("cuenta-verificar");
    if (formulario === null) {
      return;
    }
    const testigo = new URLSearchParams(window.location.hash.slice(1)).get("testigo") ?? "";
    window.history.replaceState(null, "", window.location.pathname);
    formulario.elements.namedItem("testigo").value = testigo;
    formulario.requestSubmit();
  });
})();
