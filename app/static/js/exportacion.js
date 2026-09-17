/*
  Calculadora Estadística UDA · la exportación sin salir de la pantalla, con su indicador de
  progreso (RF-IUS-05, E-23).

  La barra de la zona G, los botones de cada tarjeta y los de cada gráfico envían el mismo formulario.
  Sin este guion se abre en otra pestaña, donde el navegador descarga el archivo o explica por qué no
  se ha generado, y el lienzo sigue intacto detrás. Pero mientras el servidor lo genera —un PDF con
  gráficos pasa del segundo—, esa pestaña está en blanco: la aplicación no enseña ningún indicador.

  Con este guion la exportación no sale de la pantalla:
  - Pide el documento con fetch, con los campos del formulario y el nombre, el valor y la acción del
    botón pulsado: lo mismo que enviaría el formulario.
  - Mientras tanto, el indicador de la zona G lleva la clase con la que las reglas de .progreso lo
    muestran pasado un segundo. Flota abajo, a la vista desde cualquier tarjeta.
  - Al llegar, el navegador descarga el archivo con el nombre que da el servidor, y la región de estado
    del lienzo lo anuncia.
  - Si no se ha podido generar, lo dice el aviso de la pantalla, con el mensaje de la aplicación y
    nunca con el código solo; el lienzo tampoco se toca.

  Los textos los declara la página. Nada se guarda en el navegador: el archivo pasa por la memoria de
  la página hasta que se descarga.
*/
(function () {
  "use strict";

  const FORMULARIO = "zona-exportacion";
  const INDICADOR = "exportacion-progreso";
  // La clase con la que HTMX marca lo que tiene una petición en curso: la de las reglas de .progreso.
  const EN_CURSO = "htmx-request";
  // Algunos navegadores leen el archivo después del clic que lo descarga: se libera pasado un rato.
  const LIBERAR_MS = 60000;

  let enCurso = 0;

  function marcar(cambio) {
    enCurso += cambio;
    document.getElementById(INDICADOR)?.classList.toggle(EN_CURSO, enCurso > 0);
  }

  function aviso() {
    return document.getElementById("aviso-pantalla");
  }

  // Como en avisos.js: se muestra antes de escribir el texto, para que la alerta lo anuncie.
  function avisar(texto) {
    const region = aviso();
    const destino = region?.querySelector("[data-texto-aviso]");
    if (!destino || !texto) {
      return;
    }
    region.hidden = false;
    destino.textContent = texto;
  }

  function nombreDelArchivo(respuesta) {
    const disposicion = respuesta.headers.get("Content-Disposition") ?? "";
    return /filename="([^"]+)"/.exec(disposicion)?.[1] ?? "";
  }

  function descargar(archivo, nombre) {
    const direccion = URL.createObjectURL(archivo);
    const enlace = document.createElement("a");
    enlace.href = direccion;
    enlace.download = nombre;
    enlace.hidden = true;
    document.body.append(enlace);
    enlace.click();
    enlace.remove();
    setTimeout(() => URL.revokeObjectURL(direccion), LIBERAR_MS);
  }

  function anunciar(nombre) {
    const plantilla = document.getElementById(FORMULARIO)?.dataset.mensajeDescargada;
    const region = document.getElementById("lienzo-estado");
    if (region !== null && plantilla) {
      region.textContent = plantilla.replace("{archivo}", nombre);
    }
  }

  // El mensaje de un fallo (RF-IUS-07): el de la aplicación, si la respuesta es su cuerpo de error; el
  // que señala su página de exportación fallida; y si no hay ninguno, como la del proxy, el que la
  // pantalla declara para su estado o, para uno que no declara, el de un estado inesperado. Del cuerpo
  // de error, primero su detalle, como hace la rejilla en el servidor: dice dónde está el problema y
  // qué hacer, y el mensaje general es el de la interfaz de programación.
  async function mensajeDeError(respuesta) {
    const cuerpo = await respuesta.text().catch(() => "");
    try {
      const datos = JSON.parse(cuerpo);
      const detalle = datos?.detalles?.[0]?.mensaje;
      if (typeof detalle === "string" && detalle) {
        return detalle;
      }
      if (typeof datos?.mensaje === "string" && datos.mensaje) {
        return datos.mensaje;
      }
    } catch {
      // No es el cuerpo de error de la aplicación.
    }
    const pagina = new DOMParser().parseFromString(cuerpo, "text/html");
    const explicado = pagina.querySelector("[data-mensaje-exportacion]")?.textContent.trim();
    if (explicado) {
      return explicado;
    }
    const declarado = aviso()?.getAttribute(`data-mensaje-${respuesta.status}`);
    if (declarado) {
      return declarado;
    }
    return (aviso()?.dataset.mensajeError ?? "").replace("{estado}", String(respuesta.status));
  }

  async function exportar(accion, datos) {
    marcar(1);
    try {
      const respuesta = await fetch(accion, { method: "POST", body: datos, credentials: "same-origin" });
      if (!respuesta.ok) {
        avisar(await mensajeDeError(respuesta));
        return;
      }
      const nombre = nombreDelArchivo(respuesta);
      descargar(await respuesta.blob(), nombre);
      anunciar(nombre);
      // Una exportación que sale bien deja sin objeto el aviso de un fallo anterior.
      const region = aviso();
      if (region !== null) {
        region.hidden = true;
      }
    } catch {
      avisar(aviso()?.dataset.mensajeSinConexion ?? "");
    } finally {
      marcar(-1);
    }
  }

  document.addEventListener("submit", (evento) => {
    const formulario = evento.target;
    if (!(formulario instanceof HTMLFormElement) || formulario.id !== FORMULARIO) {
      return;
    }
    if (typeof window.fetch !== "function" || typeof URL.createObjectURL !== "function") {
      // Sin ellos, el formulario se envía a otra pestaña, como sin guiones.
      return;
    }
    evento.preventDefault();
    const boton = evento.submitter;
    const datos = new FormData(formulario);
    let accion = formulario.action;
    if (boton instanceof HTMLButtonElement) {
      if (boton.name) {
        datos.append(boton.name, boton.value);
      }
      if (boton.hasAttribute("formaction")) {
        accion = boton.formAction;
      }
    }
    exportar(accion, datos);
  });
})();
