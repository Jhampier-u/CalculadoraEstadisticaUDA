/*
  Calculadora Estadística UDA · copiar una tabla de resultados al portapapeles (E-23, RF-OUT-06).

  Este script no calcula ni da formato a nada: copia, celda a celda, el texto que la tabla ya
  muestra, que es el que presenta el servidor con los decimales del convenio (RF-OUT-05).

  Se copian dos versiones de lo mismo, y cada programa toma la que entiende:

  - text/plain con tabuladores entre columnas y saltos de línea entre filas, que es lo que pega
    una hoja de cálculo en celdas separadas;
  - text/html con la propia tabla, que es lo que pega un procesador de textos como una tabla.

  Si el navegador no admite escribir los dos formatos a la vez, se copia el texto con
  tabuladores, que sigue siendo pegable en una hoja de cálculo.
*/
(function () {
  "use strict";

  const SELECTOR = "button[data-copiar]";

  function celdas(fila) {
    const textos = [];
    fila.querySelectorAll("th, td").forEach(function (celda) {
      textos.push(celda.innerText.replace(/\s+/g, " ").trim());
    });
    return textos;
  }

  function comoTexto(tabla) {
    const filas = [];
    tabla.querySelectorAll("tr").forEach(function (fila) {
      filas.push(celdas(fila).join("\t"));
    });
    return filas.join("\n");
  }

  function comoTabla(tabla) {
    return "<table>" + tabla.innerHTML + "</table>";
  }

  function anunciar(boton, clave) {
    const region = document.getElementById(boton.dataset.aviso);
    if (region !== null) {
      region.textContent = boton.dataset[clave];
    }
  }

  function copiar(boton) {
    const tabla = document.getElementById(boton.dataset.copiar);
    if (tabla === null) {
      return;
    }
    const texto = comoTexto(tabla);
    let escritura;
    if (window.ClipboardItem !== undefined && navigator.clipboard.write !== undefined) {
      const partes = {
        "text/plain": new Blob([texto], { type: "text/plain" }),
        "text/html": new Blob([comoTabla(tabla)], { type: "text/html" }),
      };
      escritura = navigator.clipboard.write([new window.ClipboardItem(partes)]);
    } else {
      escritura = navigator.clipboard.writeText(texto);
    }
    escritura
      .then(function () {
        anunciar(boton, "copiado");
      })
      .catch(function () {
        anunciar(boton, "fallo");
      });
  }

  // HTMX entrega también nodos de texto: solo un elemento puede llevar el botón.

  document.addEventListener("click", function (evento) {
    const elemento = evento.target;
    if (!(elemento instanceof Element)) {
      return;
    }
    const boton = elemento.closest(SELECTOR);
    if (boton !== null) {
      copiar(boton);
    }
  });
})();
