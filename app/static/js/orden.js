/*
  Calculadora Estadística UDA · ordenar por arrastre las categorías de una ordinal (RF-TIP-05).

  El orden de las categorías se fija en el panel de la rejilla y en la vista previa de la importación,
  con los botones ↑ y ↓ de cada una. Esos botones se quedan como alternativa para quien usa el
  teclado o un lector de pantalla (WCAG 2.5.7): este guion añade el arrastre con el ratón, el lápiz o
  el dedo (Pointer Events), y sin él todo sigue funcionando.

  - Cada categoría se agarra por su asa. Mientras se arrastra, pasa a su nuevo puesto en la lista, que
    se renumera, y queda marcada como el hueco donde caerá.
  - Al soltarla, el orden no lo decide el guion: envía por HTMX, a la ruta de los botones, el orden que
    había, la categoría y cuántos puestos se ha movido. El servidor responde el panel con el orden
    nuevo, el foco en esa categoría y el anuncio de su puesto en la región de estado de la rejilla.
  - Esc, o un gesto que cancela el navegador, la devuelve a su sitio sin enviar nada. Si el envío
    falla o no sale, también: lo que se ve es lo que declara el formulario.
  - El puntero se captura en la lista, que no se mueve; la categoría arrastrada tampoco sale nunca del
    documento, porque son las demás las que cambian de sitio. Se corren con una animación corta, que no
    hay con la preferencia de movimiento reducido.
  - Nada de estilos en línea (RF-COM-03): lo que se ve lo dicen las clases, y la animación la hace la
    interfaz de animaciones del navegador.

  No lleva textos ni calcula nada: la ruta y lo que se sustituye los declara la propia lista.
*/
(function () {
  "use strict";

  const UMBRAL_PX = 4;
  const DURACION_MS = 160;
  const CURVA = "cubic-bezier(0.22, 1, 0.36, 1)";
  const reducido = window.matchMedia("(prefers-reduced-motion: reduce)");

  // El arrastre en curso, desde que se pulsa el asa hasta que se suelta o se cancela.
  let arrastre = null;
  // Lo enviado al soltar, por los valores que lleva la petición, hasta que se sabe cómo ha ido.
  const enviados = new WeakMap();

  function elementos(lista) {
    return Array.from(lista.children).filter((hijo) => hijo.classList.contains("orden__elemento"));
  }

  function categorias(lista) {
    return Array.from(lista.querySelectorAll("input[name='categoria']"), (entrada) => entrada.value);
  }

  // Posiciones en la maqueta, dentro de la lista: no las cambia la animación de las demás.
  function centro(elemento) {
    return elemento.offsetTop + elemento.offsetHeight / 2;
  }

  function animar(lista, antes) {
    if (reducido.matches) {
      return;
    }
    for (const otro of elementos(lista)) {
      const desde = antes.get(otro);
      if (otro === arrastre?.elemento || desde === undefined || typeof otro.animate !== "function") {
        continue;
      }
      const salto = desde - otro.offsetTop;
      if (salto !== 0) {
        otro.animate([{ transform: `translateY(${salto}px)` }, { transform: "none" }], {
          duration: DURACION_MS,
          easing: CURVA,
        });
      }
    }
  }

  // La arrastrada pasa al puesto que marca el puntero: las demás se corren para dejarle el hueco.
  function colocar(y) {
    const { lista, elemento } = arrastre;
    const antes = new Map(elementos(lista).map((otro) => [otro, otro.offsetTop]));
    let movida = false;
    let anterior = elemento.previousElementSibling;
    while (anterior !== null && y < centro(anterior)) {
      lista.insertBefore(anterior, elemento.nextElementSibling);
      movida = true;
      anterior = elemento.previousElementSibling;
    }
    let siguiente = elemento.nextElementSibling;
    while (siguiente !== null && y > centro(siguiente)) {
      lista.insertBefore(siguiente, elemento);
      movida = true;
      siguiente = elemento.nextElementSibling;
    }
    if (movida) {
      animar(lista, antes);
    }
  }

  function terminar() {
    const actual = arrastre;
    arrastre = null;
    actual.lista.classList.remove("orden__lista--arrastrando");
    actual.elemento.classList.remove("orden__elemento--arrastrado");
    if (actual.lista.hasPointerCapture(actual.puntero)) {
      actual.lista.releasePointerCapture(actual.puntero);
    }
    return actual;
  }

  function restaurar(actual) {
    if (actual.lista.isConnected) {
      for (const elemento of actual.originales) {
        actual.lista.append(elemento);
      }
    }
  }

  function cancelar() {
    const actual = terminar();
    if (actual.activo) {
      restaurar(actual);
    }
  }

  function soltar() {
    const actual = terminar();
    const hasta = elementos(actual.lista).indexOf(actual.elemento);
    if (!actual.activo || hasta === actual.desde || !actual.lista.isConnected) {
      return;
    }
    const formulario = actual.lista.closest("form");
    const selector = actual.lista.dataset.arrastreDestino;
    const destino = selector ? document.querySelector(selector) : null;
    if (formulario === null || destino === null || typeof htmx === "undefined") {
      restaurar(actual);
      return;
    }
    // Los valores sustituyen a los del formulario: el orden que había, y lo movido.
    const valores = { categoria: actual.orden, mover: actual.desde, desplazamiento: hasta - actual.desde };
    enviados.set(valores, actual);
    const peticion = { source: formulario, target: destino, swap: "outerHTML", values: valores };
    // Cómo ha ido se atiende en htmx:beforeRequest y htmx:afterRequest: la promesa se resuelve antes
    // de enviar si la zona tiene otra petición en marcha.
    htmx.ajax("POST", actual.lista.dataset.arrastreRuta, peticion).catch(() => {});
  }

  document.addEventListener("pointerdown", (evento) => {
    if (arrastre !== null || !evento.isPrimary || evento.button !== 0) {
      return;
    }
    const asa = evento.target instanceof Element ? evento.target.closest(".orden__asa") : null;
    const elemento = asa?.closest(".orden__elemento") ?? null;
    const lista = elemento?.parentElement ?? null;
    if (lista === null || !lista.matches(".orden__lista[data-arrastre-ruta]")) {
      return;
    }
    // Ni selecciona texto ni mueve el foco: el asa solo se arrastra.
    evento.preventDefault();
    try {
      lista.setPointerCapture(evento.pointerId);
    } catch {
      return;
    }
    arrastre = {
      lista,
      elemento,
      puntero: evento.pointerId,
      inicioY: evento.clientY,
      desde: elementos(lista).indexOf(elemento),
      orden: categorias(lista),
      originales: elementos(lista),
      activo: false,
    };
  });

  document.addEventListener("pointermove", (evento) => {
    if (arrastre === null || evento.pointerId !== arrastre.puntero) {
      return;
    }
    if (!arrastre.activo) {
      // Un temblor al pulsar no es un arrastre.
      if (Math.abs(evento.clientY - arrastre.inicioY) < UMBRAL_PX) {
        return;
      }
      arrastre.activo = true;
      arrastre.lista.classList.add("orden__lista--arrastrando");
      arrastre.elemento.classList.add("orden__elemento--arrastrado");
    }
    evento.preventDefault();
    const caja = arrastre.lista.getBoundingClientRect();
    colocar(evento.clientY - caja.top - arrastre.lista.clientTop);
  });

  document.addEventListener("pointerup", (evento) => {
    if (arrastre !== null && evento.pointerId === arrastre.puntero) {
      soltar();
    }
  });

  document.addEventListener("pointercancel", (evento) => {
    if (arrastre !== null && evento.pointerId === arrastre.puntero) {
      cancelar();
    }
  });

  document.addEventListener("keydown", (evento) => {
    if (arrastre !== null && evento.key === "Escape") {
      evento.preventDefault();
      cancelar();
    }
  });

  // Lo soltado que no llega a salir, porque la rejilla retiene sus envíos mientras reintenta guardar
  // (rejilla.js), vuelve a su sitio; y lo que sale y falla, también. Un fallo se mira por su estado:
  // rejilla.js da por buena la respuesta de error que trae HTML, para pintar su mensaje.
  document.addEventListener("htmx:beforeRequest", (evento) => {
    const actual = enviados.get(evento.detail?.etc?.values);
    if (actual !== undefined && evento.defaultPrevented) {
      enviados.delete(evento.detail.etc.values);
      restaurar(actual);
    }
  });

  document.addEventListener("htmx:afterRequest", (evento) => {
    const actual = enviados.get(evento.detail?.etc?.values);
    if (actual !== undefined) {
      enviados.delete(evento.detail.etc.values);
      const estado = evento.detail.xhr?.status ?? 0;
      if (!evento.detail.successful || estado === 0 || estado >= 400) {
        restaurar(actual);
      }
    }
  });
})();
