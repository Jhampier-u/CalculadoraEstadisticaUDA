// Arranque de Swagger UI en /api/v1/docs, la documentación navegable de RF-API-01 (E-27).
//
// Vive en un archivo y no en la página porque la política de contenidos del proxy solo admite
// scripts de /static: el <script> incrustado con el que lo arranca FastAPI no se ejecutaría y
// la documentación saldría en blanco.
//
// validatorUrl a null: por defecto, Swagger UI envía la dirección de la especificación a
// validator.swagger.io para pintar una insignia. Nada sale de este servidor (RNF-PRI-05).
"use strict";

window.addEventListener("DOMContentLoaded", () => {
  const contenedor = document.getElementById("swagger-ui");
  if (!(contenedor instanceof HTMLElement) || typeof window.SwaggerUIBundle !== "function") {
    return;
  }
  window.ui = window.SwaggerUIBundle({
    url: contenedor.dataset.especificacion,
    dom_id: "#swagger-ui",
    layout: "BaseLayout",
    deepLinking: true,
    showExtensions: true,
    showCommonExtensions: true,
    validatorUrl: null,
    presets: [window.SwaggerUIBundle.presets.apis, window.SwaggerUIBundle.SwaggerUIStandalonePreset],
  });
});
