/*
  Calculadora Estadística UDA · rejilla de datos de la zona B (E-18).

  Este script no valida ni calcula nada: envía al servidor lo que se escribe o se pega, y HTMX
  pinta lo que el servidor responde. Se ocupa de lo que el HTML solo no puede hacer:

  - Teclado (RNF-ACC-04): la rejilla es una sola parada del tabulador; dentro, las flechas
    mueven por nombres, escalas y celdas. Intro guarda y baja, y Esc deshace lo escrito.
  - Guardar cada edición al salir de la celda, del nombre o del desplegable. Las peticiones
    salen de la zona B, que nunca se sustituye: HTMX descarta una petición en cola cuyo
    elemento de origen ya no está en la página, y las celdas se vuelven a pintar.
  - Pegado (RF-DAT-04): un bloque con tabuladores o saltos de línea va entero al servidor.
  - No perder lo que se está escribiendo cuando llega la respuesta de una edición anterior.
  - Mostrar los errores que no llegan en HTML y los fallos de conexión, con los textos que el
    servidor ha puesto en la página (RNF-I18N-01).
*/
(function () {
  "use strict";

  const RUTAS = {
    celda: "/fragmentos/rejilla/celda",
    nombre: "/fragmentos/rejilla/nombre",
    escala: "/fragmentos/rejilla/escala",
    pegado: "/fragmentos/rejilla/pegado",
  };
  const PREFIJO = "/fragmentos/rejilla";
  const RESPUESTAS_CON_HTML = [409, 413, 415, 422, 503];

  let activo = null;
  let resguardo = null;
  let seleccionarAlSoltar = null;

  const zona = () => document.getElementById("zona-datos");
  const rejilla = () => document.getElementById("rejilla");

  function navegable(elemento) {
    return (
      elemento instanceof HTMLElement &&
      elemento.hasAttribute("data-x") &&
      elemento.closest("#rejilla") !== null
    );
  }

  function esTexto(elemento) {
    return elemento instanceof HTMLInputElement;
  }

  function posicion(elemento) {
    return { x: Number(elemento.dataset.x), y: Number(elemento.dataset.y) };
  }

  // ─────────────── enviar ───────────────

  function enviar(ruta, valores, opciones) {
    const origen = zona();
    if (origen === null) {
      return;
    }
    const opcionesCompletas = Object.assign({ source: origen, values: valores, swap: "none" }, opciones);
    // Un fallo de red rechaza la promesa; ya lo atiende htmx:sendError, que avisa y reintenta.
    htmx.ajax("POST", ruta, opcionesCompletas).catch(() => {});
  }

  // Lo guardado: lo que pintó el servidor, salvo en un nombre rechazado, que se deja escrito
  // para corregirlo mientras la columna conserva el suyo.
  function guardado(entrada) {
    return entrada.dataset.guardado ?? entrada.defaultValue;
  }

  function pendiente(entrada) {
    return entrada.value !== guardado(entrada) && entrada.value !== entrada.dataset.enviado;
  }

  function guardar(entrada) {
    if (!esTexto(entrada) || !navegable(entrada) || !pendiente(entrada)) {
      return;
    }
    const { x, y } = posicion(entrada);
    entrada.dataset.enviado = entrada.value;
    if (entrada.classList.contains("celda")) {
      enviar(RUTAS.celda, { fila: y, columna: x, valor: entrada.value });
    } else if (entrada.classList.contains("rejilla__nombre")) {
      enviar(RUTAS.nombre, { columna: x, nombre: entrada.value });
    }
  }

  function reintentar() {
    const actual = rejilla();
    if (actual === null) {
      return;
    }
    for (const entrada of actual.querySelectorAll("input[data-x]")) {
      if (entrada !== document.activeElement) {
        guardar(entrada);
      }
    }
  }

  // ─────────────── moverse ───────────────

  function vecino(elemento, dx, dy) {
    const { x, y } = posicion(elemento);
    const actual = rejilla();
    if (actual === null) {
      return null;
    }
    // En el orden del documento: la columna, de arriba abajo; la fila, de izquierda a derecha.
    const linea =
      dy !== 0
        ? actual.querySelectorAll(`[data-x="${x}"]`)
        : actual.querySelectorAll(`[data-y="${y}"]`);
    const lista = Array.from(linea);
    const indice = lista.indexOf(elemento) + (dy !== 0 ? dy : dx);
    return indice >= 0 && indice < lista.length ? lista[indice] : null;
  }

  function mover(elemento, dx, dy) {
    const destino = vecino(elemento, dx, dy);
    if (destino === null) {
      return false;
    }
    destino.focus();
    if (esTexto(destino)) {
      destino.select();
    }
    return true;
  }

  function enBorde(entrada, izquierda) {
    const inicio = entrada.selectionStart;
    const fin = entrada.selectionEnd;
    if (inicio === null || fin === null || (inicio === 0 && fin === entrada.value.length)) {
      return true;
    }
    const borde = izquierda ? 0 : entrada.value.length;
    return inicio === borde && fin === borde;
  }

  function etiqueta(elemento) {
    const referencias = elemento.getAttribute("aria-labelledby");
    if (referencias) {
      return referencias
        .split(" ")
        .map((id) => document.getElementById(id)?.textContent.trim() ?? "")
        .join(" · ");
    }
    return elemento.getAttribute("aria-label") ?? "";
  }

  function activar(elemento) {
    const actual = rejilla();
    if (actual === null) {
      return;
    }
    for (const otro of actual.querySelectorAll('[data-x][tabindex="0"]')) {
      if (otro !== elemento) {
        otro.tabIndex = -1;
      }
    }
    elemento.tabIndex = 0;
    activo = elemento.id;

    const { x, y } = posicion(elemento);
    const campos = document.getElementById("rejilla-activa");
    if (campos !== null) {
      campos.querySelector('[name="columna"]').value = String(x);
      if (y >= 1) {
        campos.querySelector('[name="fila"]').value = String(y);
      }
    }
    const texto = document.getElementById("rejilla-activa-texto");
    if (texto !== null && y >= 1) {
      texto.textContent = (texto.dataset.plantilla ?? "").replace("{celda}", etiqueta(elemento));
    }
  }

  function normalizar() {
    const actual = rejilla();
    if (actual === null) {
      return;
    }
    let elegido = activo ? document.getElementById(activo) : null;
    if (elegido === null || !navegable(elegido)) {
      elegido = actual.querySelector("input.celda[data-x]");
    }
    for (const elemento of actual.querySelectorAll("[data-x]")) {
      elemento.tabIndex = elemento === elegido ? 0 : -1;
    }
  }

  // ─────────────── mensajes ───────────────

  function mostrar(texto) {
    const region = document.getElementById("rejilla-mensaje");
    if (region === null || !texto) {
      return;
    }
    const aviso = document.createElement("span");
    aviso.className = "aviso-estado aviso-estado--error";
    aviso.textContent = texto;
    region.replaceChildren(aviso);
  }

  function deLaRejilla(detalle) {
    const ruta = detalle?.requestConfig?.path ?? detalle?.pathInfo?.requestPath ?? "";
    return ruta.startsWith(PREFIJO);
  }

  // El mensaje de una respuesta de error (RF-IUS-07): el de la aplicación, que dice la causa y
  // dónde está el problema; si la respuesta no lo trae, como la del proxy, el que la pantalla
  // declara para su estado; y para un estado que no declara, el de uno inesperado, que también
  // dice qué hacer. Nunca el código solo.
  function mensajeDeError(xhr) {
    try {
      const cuerpo = JSON.parse(xhr.responseText);
      if (typeof cuerpo?.mensaje === "string" && cuerpo.mensaje) {
        return cuerpo.mensaje;
      }
    } catch {
      // No es el cuerpo de error de la aplicación.
    }
    const origen = zona();
    const declarado = origen?.getAttribute(`data-mensaje-${xhr.status}`);
    if (declarado) {
      return declarado;
    }
    return (origen?.dataset.mensajeError ?? "").replace("{estado}", String(xhr.status));
  }

  // ─────────────── eventos ───────────────

  document.addEventListener("focusin", (evento) => {
    if (navegable(evento.target)) {
      activar(evento.target);
    }
  });

  // Como en una hoja de cálculo, al entrar en una celda con el ratón lo que se escriba sustituye
  // su contenido; una segunda pulsación ya coloca el cursor donde se pulsa.
  document.addEventListener("pointerdown", (evento) => {
    const entrada = evento.target;
    seleccionarAlSoltar =
      esTexto(entrada) && navegable(entrada) && entrada !== document.activeElement ? entrada : null;
  });

  document.addEventListener("pointerup", (evento) => {
    if (seleccionarAlSoltar !== null && evento.target === seleccionarAlSoltar) {
      evento.preventDefault();
      seleccionarAlSoltar.select();
    }
    seleccionarAlSoltar = null;
  });

  document.addEventListener("focusout", (evento) => {
    if (resguardo === null) {
      guardar(evento.target);
    }
  });

  // Elegido un ejemplo, su menú se cierra: la respuesta es la rejilla o la confirmación.
  document.addEventListener("click", (evento) => {
    const opcion = evento.target instanceof Element ? evento.target.closest(".menu__opcion") : null;
    const menu = opcion?.closest("details");
    if (menu) {
      menu.open = false;
    }
  });

  document.addEventListener("change", (evento) => {
    const desplegable = evento.target;
    if (desplegable instanceof HTMLSelectElement && navegable(desplegable) && desplegable.value) {
      enviar(RUTAS.escala, { columna: posicion(desplegable).x, escala: desplegable.value });
    }
  });

  document.addEventListener("keydown", (evento) => {
    const elemento = evento.target;
    if (!navegable(elemento) || evento.altKey || evento.ctrlKey || evento.metaKey) {
      return;
    }
    switch (evento.key) {
      case "ArrowUp":
      case "ArrowDown":
        evento.preventDefault();
        mover(elemento, 0, evento.key === "ArrowUp" ? -1 : 1);
        break;
      case "ArrowLeft":
      case "ArrowRight": {
        const izquierda = evento.key === "ArrowLeft";
        if (esTexto(elemento) && !enBorde(elemento, izquierda)) {
          return;
        }
        evento.preventDefault();
        mover(elemento, izquierda ? -1 : 1, 0);
        break;
      }
      case "Enter":
        if (!esTexto(elemento)) {
          if (typeof elemento.showPicker === "function") {
            evento.preventDefault();
            try {
              elemento.showPicker();
            } catch {
              // Sin gesto del usuario, algunos navegadores no abren la lista: queda Alt+Abajo.
            }
          }
          return;
        }
        evento.preventDefault();
        if (!mover(elemento, 0, evento.shiftKey ? -1 : 1)) {
          guardar(elemento);
        }
        break;
      case "Escape":
        if (esTexto(elemento) && elemento.value !== guardado(elemento)) {
          evento.preventDefault();
          elemento.value = guardado(elemento);
          elemento.select();
        }
        break;
      default:
    }
  });

  document.addEventListener("paste", (evento) => {
    const entrada = evento.target;
    if (!esTexto(entrada) || !navegable(entrada)) {
      return;
    }
    const texto = evento.clipboardData?.getData("text/plain") ?? "";
    if (!/[\t\r\n]/.test(texto)) {
      return;
    }
    evento.preventDefault();
    // Lo que se estaba escribiendo en la celda lo sustituye el bloque.
    entrada.value = entrada.defaultValue;
    const { x, y } = posicion(entrada);
    const nombres = entrada.classList.contains("rejilla__nombre");
    enviar(
      RUTAS.pegado,
      { fila: nombres ? 1 : y, columna: x, destino: nombres ? "nombres" : "datos", texto },
      { target: "#rejilla", swap: "outerHTML" },
    );
  });

  document.addEventListener("htmx:beforeSwap", (evento) => {
    const detalle = evento.detail;
    if (!deLaRejilla(detalle)) {
      return;
    }
    const tipo = detalle.xhr.getResponseHeader("Content-Type") ?? "";
    if (RESPUESTAS_CON_HTML.includes(detalle.xhr.status) && tipo.startsWith("text/html")) {
      detalle.shouldSwap = true;
      detalle.isError = false;
    }
    // Una celda que gana una fila o una columna vuelve con la rejilla entera, sin que se muevan
    // las posiciones: lo escrito y aún sin guardar pasa a las celdas nuevas. Tras otras acciones
    // las posiciones pueden cambiar, y no se traslada nada.
    const actual = rejilla();
    if (
      actual !== null &&
      detalle.xhr.status === 200 &&
      detalle.requestConfig?.path === RUTAS.celda &&
      detalle.xhr.getResponseHeader("HX-Retarget") === "#rejilla"
    ) {
      resguardo = Array.from(actual.querySelectorAll("input[data-x]"))
        .filter(pendiente)
        .map((entrada) => ({ id: entrada.id, valor: entrada.value }));
    }
  });

  document.addEventListener("htmx:oobBeforeSwap", (evento) => {
    // Lo escrito y aún sin enviar no se pisa: se guardará al salir de la celda. Lo que ya se
    // envió sí se sustituye por lo que ha interpretado el servidor.
    const detalle = evento.detail;
    const objetivo = detalle.target;
    const entrada = objetivo.matches?.("input[data-x]")
      ? objetivo
      : objetivo.querySelector?.("input[data-x]");
    if (esTexto(entrada) && navegable(entrada) && pendiente(entrada)) {
      detalle.shouldSwap = false;
      const nueva = detalle.fragment.querySelector?.(`#${CSS.escape(entrada.id)}`);
      if (nueva) {
        entrada.defaultValue = nueva.getAttribute("value") ?? "";
      }
    }
  });

  function restituir() {
    for (const { id, valor } of resguardo ?? []) {
      const nueva = document.getElementById(id);
      if (esTexto(nueva)) {
        nueva.value = valor;
      }
    }
    resguardo = null;
  }

  document.addEventListener("htmx:afterSwap", restituir);

  document.addEventListener("htmx:afterSettle", (evento) => {
    normalizar();
    // Si el control que tenía el foco se ha ido con la rejilla (un botón de página, la
    // confirmación de un panel), el foco vuelve a la celda activa y no se pierde en la página.
    const perdido = document.activeElement === null || document.activeElement === document.body;
    const destino = rejilla()?.querySelector('[data-x][tabindex="0"]');
    if (perdido && destino && zona()?.contains(evento.detail.elt)) {
      destino.focus();
    }
  });

  document.addEventListener("htmx:afterRequest", (evento) => {
    if (resguardo !== null) {
      restituir();
    }
    if (deLaRejilla(evento.detail) && evento.detail.successful) {
      reintentar();
    }
  });

  document.addEventListener("htmx:responseError", (evento) => {
    const detalle = evento.detail;
    if (!deLaRejilla(detalle)) {
      return;
    }
    mostrar(mensajeDeError(detalle.xhr));
  });

  document.addEventListener("htmx:sendError", (evento) => {
    if (!deLaRejilla(evento.detail)) {
      return;
    }
    mostrar(zona()?.dataset.mensajeSinConexion ?? "");
    for (const entrada of document.querySelectorAll("#rejilla [data-enviado]")) {
      delete entrada.dataset.enviado;
    }
  });

  window.addEventListener("online", reintentar);
})();
