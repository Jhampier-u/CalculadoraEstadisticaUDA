/*
  La barra de pasos de la pantalla de trabajo (rediseño, «pasos guiados»): Datos → Análisis →
  Resultados. Sin este guion la barra solo enlaza; con él, cada paso dice si está hecho, cuál es el
  actual (aria-current="step") y un resumen de una línea.

  Lo lee todo de lo que el servidor ya ha pintado, y lo vuelve a leer después de cada respuesta de
  HTMX y de cada cambio de módulo:
  - Datos: las filas con datos y las variables, en los atributos del título de la rejilla. Con el
    tamaño de muestra no hacen falta (RF-MUE-09).
  - Análisis: el módulo elegido, las variables marcadas y si «Calcular» está disponible.
  - Resultados: las tarjetas del lienzo.

  Los textos llegan en los atributos de la barra: el guion solo sustituye «{n}» por una cifra.
  No calcula estadística: cuenta lo que hay en la pantalla.
*/
(function () {
  "use strict";

  var barra = document.getElementById("pasos");
  if (!barra) {
    return;
  }
  var pendiente = false;

  function cantidad(n, uno, varios) {
    return n === 1 ? barra.getAttribute(uno) : barra.getAttribute(varios).replace("{n}", String(n));
  }

  function numero(elemento, atributo) {
    var valor = elemento ? Number(elemento.getAttribute(atributo)) : 0;
    return Number.isFinite(valor) ? valor : 0;
  }

  function nombreDelModulo(modulo) {
    var etiqueta = modulo ? document.querySelector("label[for='" + modulo.id + "']") : null;
    return etiqueta ? etiqueta.textContent.trim() : "";
  }

  function unir(partes) {
    return partes.filter(Boolean).join(" · ");
  }

  function leer() {
    var titulo = document.getElementById("rejilla-titulo");
    var filas = numero(titulo, "data-filas");
    var variables = numero(titulo, "data-variables");
    var zonaModulos = document.getElementById("zona-modulos");
    var modulo = zonaModulos ? zonaModulos.querySelector("input[name='modulo']:checked") : null;
    var muestra = Boolean(modulo) && modulo.value === "muestra";
    var seleccion = document.getElementById("seleccion");
    var marcadas = seleccion ? seleccion.querySelectorAll("input[name='variables']:checked").length : 0;
    var calculable = Boolean(document.getElementById("seleccion-calcular"));
    var tarjetas = document.querySelectorAll("#tarjetas > .tarjeta").length;
    var hayDatos = filas > 0 && variables > 0;

    return {
      datos: {
        estado: hayDatos ? "hecho" : muestra ? "opcional" : "pendiente",
        resumen: hayDatos
          ? unir([
              cantidad(filas, "data-una-fila", "data-filas"),
              cantidad(variables, "data-una-variable", "data-variables"),
            ])
          : muestra
            ? barra.getAttribute("data-datos-opcional")
            : "",
      },
      analisis: {
        estado: calculable ? "hecho" : "pendiente",
        resumen: unir([
          nombreDelModulo(modulo),
          !muestra && marcadas > 0 ? cantidad(marcadas, "data-una-variable", "data-variables") : "",
        ]),
      },
      resultados: {
        estado: tarjetas > 0 ? "hecho" : "pendiente",
        resumen: tarjetas > 0 ? cantidad(tarjetas, "data-una-tarjeta", "data-tarjetas") : "",
      },
    };
  }

  function pintar() {
    pendiente = false;
    var estados = leer();
    var orden = ["datos", "analisis", "resultados"];
    var actual = orden.filter(function (clave) {
      return estados[clave].estado === "pendiente";
    })[0] || "resultados";

    orden.forEach(function (clave) {
      var paso = barra.querySelector("[data-paso='" + clave + "']");
      if (!paso) {
        return;
      }
      var enlace = paso.querySelector("a");
      var resumen = paso.querySelector("[data-resumen]");
      var hecho = paso.querySelector("[data-hecho]");
      paso.setAttribute("data-estado", estados[clave].estado);
      if (resumen.textContent !== estados[clave].resumen) {
        resumen.textContent = estados[clave].resumen;
      }
      hecho.hidden = estados[clave].estado !== "hecho";
      if (clave === actual) {
        enlace.setAttribute("aria-current", "step");
      } else {
        enlace.removeAttribute("aria-current");
      }
    });
  }

  // Varias respuestas seguidas se pintan una vez, en el siguiente fotograma.
  function programar() {
    if (!pendiente) {
      pendiente = true;
      window.requestAnimationFrame(pintar);
    }
  }

  document.body.addEventListener("htmx:afterSettle", programar);
  document.body.addEventListener("htmx:afterRequest", programar);
  document.addEventListener("change", programar);
  programar();
})();
