/*
  Calculadora Estadística UDA · gráficos del lienzo de resultados (E-21).

  Este script no calcula ni construye figuras. La especificación de cada gráfico la construye el
  servidor (RF-GRA-06), la misma de la que salen sus imágenes PNG y SVG, y llega en el atributo
  data-figura de su lienzo: aquí se entrega a Plotly tal cual, sin la barra de Plotly, cuyo botón
  de descarga dibujaría imágenes por otra ruta.

  - plotly.js pesa 4,3 MB: se pide con el primer gráfico que aparece, no con la pantalla. Su ruta
    la escribe el servidor en cada lienzo.
  - Un gráfico que no se puede dibujar muestra el aviso que el servidor dejó junto a él; su
    descripción y sus datos siguen en la tarjeta.
  - Al retirar una tarjeta, se liberan sus gráficos.
*/
(function () {
  "use strict";

  const SELECTOR = ".grafico__lienzo[data-figura]";
  let carga = null;

  function cargarPlotly(ruta) {
    if (window.Plotly !== undefined) {
      return Promise.resolve(window.Plotly);
    }
    if (carga === null) {
      carga = new Promise(function (resolver, rechazar) {
        const script = document.createElement("script");
        script.src = ruta;
        script.onload = function () {
          resolver(window.Plotly);
        };
        script.onerror = function () {
          // Otro gráfico podrá volver a intentarlo.
          carga = null;
          script.remove();
          rechazar(new Error(ruta));
        };
        document.head.appendChild(script);
      });
    }
    return carga;
  }

  function avisar(lienzo) {
    lienzo.hidden = true;
    const aviso = document.getElementById(lienzo.dataset.fallo);
    if (aviso !== null) {
      aviso.hidden = false;
    }
  }

  function dibujar(lienzo) {
    if (lienzo.dataset.dibujado !== undefined) {
      return;
    }
    lienzo.dataset.dibujado = "";
    let figura;
    try {
      figura = JSON.parse(lienzo.dataset.figura);
    } catch (error) {
      avisar(lienzo);
      return;
    }
    cargarPlotly(lienzo.dataset.plotly)
      .then(function (Plotly) {
        if (!lienzo.isConnected) {
          return undefined;
        }
        return Plotly.newPlot(lienzo, figura.data, figura.layout, {
          displayModeBar: false,
          responsive: true,
        });
      })
      .catch(function () {
        avisar(lienzo);
      });
  }

  // HTMX también carga y limpia nodos de texto: solo un elemento puede ser un lienzo.

  function dibujarEn(contenido) {
    if (!(contenido instanceof Element)) {
      return;
    }
    if (contenido.matches(SELECTOR)) {
      dibujar(contenido);
    }
    contenido.querySelectorAll(SELECTOR).forEach(dibujar);
  }

  htmx.onLoad(dibujarEn);

  document.addEventListener("htmx:beforeCleanupElement", function (evento) {
    const elemento = evento.target;
    if (window.Plotly !== undefined && elemento instanceof Element && elemento.matches(SELECTOR)) {
      window.Plotly.purge(elemento);
    }
  });
})();
