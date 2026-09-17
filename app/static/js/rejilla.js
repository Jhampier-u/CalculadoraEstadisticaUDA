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
  - No perder ninguna edición ante un fallo de red transitorio (RNF-FIA-05): celdas, nombres,
    escalas, métricas declaradas discretas o continuas (RF-TIP-06) y bloques pegados esperan en una
    cola hasta que el servidor los atiende.
  - Mostrar los errores que no llegan en HTML y los fallos de conexión, con los textos que el
    servidor ha puesto en la página (RNF-I18N-01).
*/
(function () {
  "use strict";

  const RUTAS = {
    celda: "/fragmentos/rejilla/celda",
    nombre: "/fragmentos/rejilla/nombre",
    escala: "/fragmentos/rejilla/escala",
    discreta: "/fragmentos/rejilla/discreta",
    pegado: "/fragmentos/rejilla/pegado",
  };
  const PREFIJO = "/fragmentos/rejilla";
  const RESPUESTAS_CON_HTML = [409, 413, 415, 422, 503];
  // El proxy sin la aplicación, el servidor ocupado o sin base de datos, y el plazo agotado: lo que
  // no se ha guardado, o no se sabe si se ha guardado, y se reintenta solo.
  const REINTENTABLES = [502, 503, 504];
  const ESPERAS_MS = [2000, 4000, 8000, 16000, 30000];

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

  // ─────────────── la cola de escrituras (RNF-FIA-05) ───────────────
  //
  // Cada edición —una celda, un nombre, una escala, una métrica discreta o continua o un bloque
  // pegado— entra en una cola, en el orden en que se hizo, y sale de ella cuando el servidor la ha
  // atendido. Si nada ha fallado, se entrega a HTMX en cuanto se hace: la zona B envía sus
  // peticiones de una en una y por orden (hx-sync), así que insertar una fila no se adelanta a lo
  // escrito antes. De la cola solo sale la primera edición; si le llega el turno a otra, vuelve a
  // esperar.
  //
  // Si la primera falla por la red o porque el servidor no responde (502, 503 o 504), no se sabe si
  // llegó a guardarse: se queda, y las demás esperan detrás. Se reintenta al volver la conexión, con
  // cada edición nueva y, si no, al cabo de unos segundos, cada vez más espaciados. Mientras tanto no
  // sale ninguna otra acción de la rejilla que escriba —insertar o eliminar filas y columnas, vaciar,
  // cargar un ejemplo, importar, confirmar un panel—, porque cambiaría de sitio lo que espera: se
  // pide repetirla cuando se haya guardado.
  //
  // Nada se escribe dos veces: el reintento lleva la versión de la rejilla con que se envió la
  // primera vez. Si entonces llegó a guardarse, el servidor tiene ya otra versión, responde 409 con
  // lo guardado y no la aplica de nuevo. Las que esperaban no habían salido: salen después, sobre la
  // versión que haya.
  //
  // La cola vive en la memoria de la página y no en el almacenamiento del navegador, donde
  // quedarían los datos del usuario (RNF-PRI-01). Mientras quede algo en ella, salir de la página
  // pide confirmación.

  const cola = [];
  const deLaCola = new WeakSet();
  let fallos = 0;
  let estadoDelFallo = 0;
  let temporizador = null;
  // Desde el primer fallo hasta que la cola se vacía: el aviso que tiene que quedar al final.
  let tanda = null;

  function escribir(ruta, valores, opciones) {
    // La misma edición que ya espera, la última sobre ese mismo sitio, no se repite.
    const anterior = cola.findLast(
      (escritura) =>
        escritura.ruta === ruta &&
        escritura.valores.fila === valores.fila &&
        escritura.valores.columna === valores.columna,
    );
    if (anterior && iguales(anterior.valores, valores)) {
      return;
    }
    deLaCola.add(valores);
    const escritura = { ruta, valores, opciones: opciones ?? {}, entregada: false };
    cola.push(escritura);
    if (fallos > 0) {
      reintentarYa();
      avisarPendientes(estadoDelFallo);
      return;
    }
    entregar(escritura);
  }

  function iguales(unos, otros) {
    // La versión que lleva una edición para su reintento no la hace otra.
    const claves = Object.keys(unos).filter((clave) => clave !== "version");
    return claves.length === Object.keys(otros).length && claves.every((clave) => unos[clave] === otros[clave]);
  }

  function entregar(escritura) {
    const origen = zona();
    if (origen === null) {
      return;
    }
    escritura.entregada = true;
    const opciones = Object.assign({ source: origen, values: escritura.valores, swap: "none" }, escritura.opciones);
    // El resultado se atiende en htmx:afterRequest. La promesa no sirve: si la zona tiene otra
    // petición en marcha, HTMX guarda esta para su turno y la resuelve antes de enviarla.
    htmx.ajax("POST", escritura.ruta, opciones).catch(() => {});
  }

  function reintentarYa() {
    clearTimeout(temporizador);
    temporizador = null;
    const primera = cola[0];
    if (fallos === 0 || primera === undefined || primera.entregada) {
      return;
    }
    if (!navigator.onLine) {
      // Sin red no se intenta: se reintenta cuando el navegador avisa de que ha vuelto.
      if (estadoDelFallo !== 0) {
        estadoDelFallo = 0;
        avisarPendientes(0);
      }
      return;
    }
    entregar(primera);
  }

  function atendida(escritura, detalle) {
    const estado = detalle.xhr?.status ?? 0;
    escritura.entregada = false;
    if (estado === 0 || REINTENTABLES.includes(estado)) {
      if (!("version" in escritura.valores)) {
        escritura.valores.version = detalle.requestConfig?.formData?.get("version") ?? "";
      }
      // El aviso cambia al empezar a fallar o si cambia la causa. Un reintento que falla igual deja
      // el que haya, como el de una operación que no se ha hecho y hay que repetir.
      if (fallos === 0 || estado !== estadoDelFallo) {
        avisarPendientes(estado);
      }
      fallos += 1;
      estadoDelFallo = estado;
      tanda ??= { aviso: null };
      clearTimeout(temporizador);
      temporizador = setTimeout(reintentarYa, ESPERAS_MS[Math.min(fallos, ESPERAS_MS.length) - 1]);
      return;
    }
    const reintento = fallos > 0;
    cola.splice(cola.indexOf(escritura), 1);
    fallos = 0;
    if (tanda !== null) {
      if (estado === 409 && reintento) {
        tanda.aviso = { texto: zona()?.dataset.mensajeReintentoDesactualizada ?? "", error: true };
        mostrar(tanda.aviso.texto);
      } else if (estado >= 400) {
        tanda.aviso = { texto: textoDelAviso(), error: true };
      }
      if (cola.length === 0) {
        cerrarTanda();
      }
    }
    // Las que esperaban salen ahora, en su orden: HTMX las envía cuando termine esta petición.
    for (const pendiente of cola) {
      if (!pendiente.entregada) {
        entregar(pendiente);
      }
    }
  }

  function cerrarTanda() {
    const origen = zona();
    if (tanda.aviso !== null) {
      mostrar(tanda.aviso.texto, tanda.aviso.error);
    } else if (origen !== null) {
      mostrar([origen.dataset.mensajePendientesGuardados, textoDelAviso()].filter(Boolean).join(" "), false);
    }
    tanda = null;
  }

  function avisarPendientes(estado, antes = "") {
    const origen = zona();
    if (origen === null) {
      return;
    }
    const causa =
      estado === 0 ? origen.dataset.mensajeSinConexion : origen.getAttribute(`data-mensaje-reintento-${estado}`);
    const pegado = cola.some((escritura) => escritura.ruta === RUTAS.pegado) ? origen.dataset.mensajePegadoPendiente : "";
    mostrar([antes, causa, pegado].filter(Boolean).join(" "));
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
      escribir(RUTAS.celda, { fila: y, columna: x, valor: entrada.value });
    } else if (entrada.classList.contains("rejilla__nombre")) {
      escribir(RUTAS.nombre, { columna: x, nombre: entrada.value });
    }
  }

  // Lo escrito que aún no ha salido: el que devuelve una rejilla vuelta a pintar mientras se
  // escribía en otra celda. Un nombre rechazado no: el servidor lo pinta tal cual para que se
  // corrija, y reenviarlo sin cambios lo volvería a rechazar, una vez tras otra. Sale cuando se cambia.
  function guardarLoEscrito() {
    const actual = rejilla();
    if (actual === null) {
      return;
    }
    for (const entrada of actual.querySelectorAll("input[data-x]")) {
      if (entrada !== document.activeElement && entrada.dataset.guardado === undefined) {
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

  function mostrar(texto, error = true) {
    const region = document.getElementById("rejilla-mensaje");
    if (region === null || !texto) {
      return;
    }
    const aviso = document.createElement("span");
    aviso.className = error ? "aviso-estado aviso-estado--error" : "aviso-estado";
    aviso.textContent = texto;
    region.replaceChildren(aviso);
  }

  function textoDelAviso() {
    return document.getElementById("rejilla-mensaje")?.textContent.trim() ?? "";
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

  // La escala de una columna y, en una métrica, si es discreta o continua (RF-TIP-06): cada
  // desplegable de la cabecera va a su ruta, por la cola, como cualquier otra edición.
  document.addEventListener("change", (evento) => {
    const desplegable = evento.target;
    if (!(desplegable instanceof HTMLSelectElement) || !navegable(desplegable) || !desplegable.value) {
      return;
    }
    const columna = posicion(desplegable).x;
    if (desplegable.name === "discreta") {
      escribir(RUTAS.discreta, { columna, discreta: desplegable.value });
    } else {
      escribir(RUTAS.escala, { columna, escala: desplegable.value });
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
    escribir(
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

  // Una petición de la zona B a punto de salir, ya en su turno. De la cola solo sale la primera
  // edición: la que llega a su turno detrás de una que ha fallado vuelve a esperar. Y mientras se
  // reintenta, otra acción de la rejilla que escriba no sale: se pide repetirla.
  document.addEventListener("htmx:beforeRequest", (evento) => {
    const detalle = evento.detail;
    const escritura = cola.find((pendiente) => pendiente.valores === detalle?.etc?.values);
    if (escritura !== undefined) {
      if (escritura !== cola[0]) {
        evento.preventDefault();
        escritura.entregada = false;
      }
      return;
    }
    if (fallos > 0 && deLaRejilla(detalle) && detalle.requestConfig?.verb === "post") {
      evento.preventDefault();
      reintentarYa();
      avisarPendientes(estadoDelFallo, zona()?.dataset.mensajeOperacionEnEspera);
    }
  });

  document.addEventListener("htmx:afterRequest", (evento) => {
    const detalle = evento.detail;
    if (resguardo !== null) {
      restituir();
    }
    const escritura = cola.find((pendiente) => pendiente.valores === detalle?.etc?.values);
    if (escritura !== undefined) {
      atendida(escritura, detalle);
    }
    if (deLaRejilla(detalle) && detalle.successful) {
      guardarLoEscrito();
    }
  });

  // Lo que no se ha guardado de la cola lo avisa la cola, que dice además que se reintentará.
  document.addEventListener("htmx:responseError", (evento) => {
    const detalle = evento.detail;
    if (!deLaRejilla(detalle)) {
      return;
    }
    if (deLaCola.has(detalle.etc?.values) && REINTENTABLES.includes(detalle.xhr.status)) {
      return;
    }
    mostrar(mensajeDeError(detalle.xhr));
  });

  // Una acción que no es de la cola, como insertar una fila, no se reintenta: se dice que se repita.
  document.addEventListener("htmx:sendError", (evento) => {
    const detalle = evento.detail;
    if (!deLaRejilla(detalle) || deLaCola.has(detalle.etc?.values)) {
      return;
    }
    mostrar(zona()?.dataset.mensajeSinConexionOperacion ?? "");
  });

  window.addEventListener("online", () => {
    reintentarYa();
    guardarLoEscrito();
  });

  window.addEventListener("beforeunload", (evento) => {
    if (cola.length > 0) {
      evento.preventDefault();
    }
  });
})();
