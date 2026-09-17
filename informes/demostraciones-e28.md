# Demostraciones en el navegador del E-28

Calculadora Estadística UDA · 16 de septiembre de 2026 · ERS v1.3

Las demostraciones de la fase de corrección que cita [`conformidad.md`](conformidad.md), tal como se
anotaron al hacerlas: con la aplicación ejecutada con uvicorn sobre un MongoDB efímero en un contenedor
propio y el navegador del panel de la aplicación. Cada apartado dice sobre qué commit o rama se hizo.
Los identificadores de ramas y copias de trabajo son de la sesión de trabajo; lo integrado está en
`master`. No se escribió en el navegador ninguna credencial, y los testigos de los enlaces se omiten.

## RF-DAT-04 · Pegado desde el portapapeles — 16-sep-2026, commit 7d1ec0d (master)

uvicorn local (puerto 8019) + MongoDB efímero (27019), navegador del panel de la aplicación.

- El Ctrl+V del navegador automatizado no ejecuta la orden de pegar del sistema: se escribió el bloque
  en el portapapeles del sistema (navigator.clipboard.writeText) pero la pulsación no pega. Se disparó
  en el campo enfocado un `ClipboardEvent("paste")` con el bloque en `clipboardData`: recorre el
  manejador real de `app/static/js/rejilla.js` (captura del pegado) y la ruta `/fragmentos/rejilla/pegado`;
  no recorre la lectura del portapapeles del sistema operativo.
1. Bloque con encabezado (Puntaje, Facultad / 62, Administración / 71, Filosofía) pegado en el nombre de
   la columna 1: nombres «Puntaje» y «Facultad»; escalas métrica y nominal, ambas «inferida»; celdas
   62 · Administración y 71 · Filosofía; mensaje «Bloque pegado: 2 × 2.». El evento quedó manejado
   (preventDefault).
2. Bloque 2×2 sin encabezado en la fila 3 de Puntaje: filas 3 y 4 = 68 · Ciencia y Tecnología y
   85 · Administración; mensaje «Bloque pegado: 2 × 2.».
3. Bloque 1×2 sobre la fila 1 (con datos): panel «Confirme la acción ¿Sustituir los datos? Celdas con
   datos que cambian: 2.», la celda sigue en 62 hasta confirmar; «Sustituir» → 90 · Medicina.
4. Recargar la página: nombres, escalas y las cuatro filas intactos.

## S-1 y S-2 · Enlace de acceso con el testigo en el fragmento — 16-sep-2026, commit 51554dd (rama s2-enlace-fragmento)

uvicorn local (puerto 8029) + MongoDB efímero (27029, contenedor ce-uda-demo-s2) + buzón SMTP local
(scratchpad/buzon.py, puerto 1025), claves aleatorias nuevas; navegador del panel de la aplicación.

1. Panel «Entrar o registrarse»: la ayuda dice «Le enviamos un enlace de un solo uso, que caduca a los
   pocos minutos y solo abre la sesión en este navegador. No hace falta contraseña.» El aviso de
   caducidad dice «Para conservar un análisis, entre con su correo institucional y guárdelo con un nombre.»
2. Correo pedido con estudiante@uazuay.edu.ec: el cuerpo dice «Abra este enlace para acceder, en el mismo
   navegador desde el que lo pidió; vale una sola vez, solo en ese navegador, y caduca en 10 minutos» y el
   enlace es `http://127.0.0.1:8029/cuenta/verificar#testigo=…` (sin consulta).
3. Abrir el enlace: la red registra `GET /cuenta/verificar` sin consulta (200) y la carga de `enlace.js`; la
   página envía el formulario y termina en `/` con «Sesión de: estudiante@uazuay.edu.ec · Mi cuenta · Salir».
   La dirección queda en `http://127.0.0.1:8029/`; «Atrás» vuelve a `/`, no a la página del enlace (el envío
   durante la carga sustituye la entrada del historial), así que el fragmento no queda en el historial.
4. Volver a abrir el mismo enlace: termina en `/cuenta/verificar` (sin fragmento) con «Este enlace ya no es
   válido. Pida uno nuevo desde la pantalla principal.»: el testigo llegó por POST y ya estaba gastado.
Entorno parado: uvicorn y buzón detenidos, contenedor ce-uda-demo-s2 parado (--rm), enlace capturado borrado.

## RF-IUS-07 · Aviso de errores fuera de la rejilla — 16-sep-2026, rama avisos-de-error (sobre master con WP3)

uvicorn local (8031) + MongoDB efímero (27031, contenedor ce-uda-demo-avisos); navegador del panel.

1. Cargar el ejemplo Anexo B.1, elegir Puntaje y «Media aritmética», «Calcular»: una tarjeta; el aviso
   `#aviso-pantalla` sigue oculto.
2. Parar el servidor y volver a pulsar «Calcular»: aparece abajo, fijo (`position: fixed`), con marco y
   signo de error y `role="alert"`: «No se ha podido completar la operación porque no hay conexión con el
   servidor. Compruebe la conexión y repítala cuando vuelva.» y el botón «Cerrar el aviso». La tarjeta
   que había sigue en el lienzo.
3. «Cerrar el aviso» lo oculta. Eventos simulados (como la demostración de WP5): un 502 de
   `/fragmentos/rejilla/celda` no lo muestra (lo atiende la rejilla); un 502 de `/fragmentos/tarjetas`
   muestra «El servidor de la aplicación no responde, probablemente porque se está reiniciando. Espere
   unos segundos y repita la operación.»; un 422 con cuerpo JSON muestra el `mensaje` de la aplicación;
   un 418 muestra el de un error inesperado con su código y qué hacer.
4. Arrancar otra vez el servidor y pulsar «Calcular»: segunda tarjeta y el aviso se oculta solo.
Entorno parado: uvicorn detenido y contenedor ce-uda-demo-avisos parado (--rm).

## D1, D2 y comprobaciones de la matriz ASVS — 16-sep-2026, master 29cfc7b

uvicorn local (8033) + MongoDB efímero (27033, ce-uda-demo-asvs) + buzón SMTP local (1025); claves aleatorias nuevas.

**D2 · RF-API-01 y ASVS V14.4.2 (Swagger tras Content-Disposition).** `/api/v1/docs` carga Swagger UI con
12 operaciones (openapi.json: 12 operaciones en 7 etiquetas: Conjuntos de datos, Análisis, Gráficos, Muestreo,
Exportación, Catálogo, Estado). En `POST /api/v1/sample-size`: «Try it out», ejemplo «M-1: Proporción, población
infinita (Tabla 40)», «Execute» → 200; las cabeceras que enseña Swagger llevan
`content-disposition: attachment; filename="api.json"`, y la respuesta se ve igual. La misma petición desde la
página: 200, `motorVersion` 0.1.0 y tamaño 385.

**ASVS V4.3.1 · Administración con dos factores.** Sin cuenta, `/admin` dice que hacen falta la cuenta institucional
con el rol y la clave, y lleva a la pantalla principal para entrar (no pide la clave). Tras entrar con el enlace
del correo de `contenidos@uazuay.edu.ec` (el de `CE_ADMIN_CORREO`), `/admin` pide «Clave de administración» en un
campo de contraseña. **No se escribió la clave en el navegador** (es una credencial): abrir el panel con la clave y
ver el correo en la auditoría lo cubren `test_con_el_rol_y_la_clave_se_abre_el_panel` y
`test_la_auditoria_guarda_el_correo_de_quien_cambia`; si se quiere verlo en el navegador, lo hace el usuario.

**ASVS V3.3.1 y V8.2.3 · Salir.** Con la cuenta abierta y el Anexo B.1 en la rejilla (celda 1·1 = 62), «Salir»
recarga la pantalla en `/` como «Sesión anónima», con la rejilla vacía (sin conjunto); `fetch('/cuenta')` responde
403: la cookie de la cuenta ya no vale en este navegador.

**D1 · RF-IUS-01, flujo principal sin recargar.** Con una marca en `window` y una sola entrada de navegación:
1. cargar datos: ejemplo Anexo B.1 («Ejemplo cargado: Anexo B.1.»);
2. tipificar: escala de Facultad nominal → ordinal; panel «Orden de las categorías de «Facultad»», «Declarar ordinal
   con este orden» → «Facultad» es ahora ordinal;
3. seleccionar: Facultad y «Mediana» (la media aritmética no se ofrece para una ordinal);
4. calcular: «Calcular» → tarjeta «Descriptivos · Facultad», «Ordinal · 24 válidos · 0 omitidos», Mediana = Filosofía;
5. ver resultados: «Cómo se calculó: Mediana de «Facultad»» con medida, definición, fórmula Q(p) = x(⌈np⌉) = min{cᵢ : Hᵢ ≥ p}
   y el convenio «Escala ordinal: método de Hyndman-Fan tipo 1…».
Al final la marca sigue, la dirección sigue en `/` y hay una sola navegación: no se recargó en ningún paso.

**Glosario y privacidad.** `/glosario`: 71 entradas (31 del Anexo D + 40 de la interfaz), por orden alfabético, con
«Proporción» y «Tamaño de la población», y el enlace al recorrido. `/privacidad`: los cinco puntos de «Cuánto
tiempo» con los textos de la copia al guardar.
Entorno parado: uvicorn y buzón detenidos, contenedor ce-uda-demo-asvs parado (--rm).

## WP4 y zona D por POST — 16-sep-2026, rama s2-fragmentos-post (master 9a41909 con WP4 + d0c1828)

uvicorn local (8035) + MongoDB efímero (27035, ce-uda-demo-wp4); `/api/v1/health`: «operativo», `motorVersion` 1.0.0.

1. **Zona D por POST (S-2).** Tras cargar el Anexo B.1 y elegir «Frecuencias», marcar Puntaje repinta la zona D
   (el formulario `#seleccion` declara `hx-post="/fragmentos/variables"`) y ofrece «Calcular»; un GET a
   `/fragmentos/variables` desde la página responde 405.
2. **Tabla por intervalos (RF-FRE-01, RF-FRE-05, decisión 14).** Puntaje → «Calcular»: tarjeta con «Motor de cálculo
   1.0.0», «24 válidos · 0 omitidos», cabeceras «Intervalo · Marca de clase · fᵢ · hᵢ · Fᵢ · Hᵢ», filas [30, 45),
   [45, 60)…, y la nota «Cada clase incluye su límite inferior y excluye el superior, salvo la última, que incluye
   ambos.»
3. **Panel de la tabla (RF-EXP-02).** «Cómo se calculó: Tabla de frecuencias de «Puntaje»»: «Resultado: 5 clases de
   amplitud 15 desde 30, con 24 casos: [30, 45): 1; [45, 60): 1; [60, 75): 11; [75, 90): 8; [90, 105]: 3.», convenio
   con el criterio de cierre y el alternativo («Con la regla de Freedman-Diaconis daría 6 clases…»).
4. **Tabla por categorías.** Facultad → «Calcular»: «Frecuencias · Facultad», cabeceras «Categoría · fᵢ · hᵢ · Fᵢ ·
   Hᵢ» (sin marca de clase ni nota de cierre), «24 válidos · 0 omitidos». Su panel: sustitución con los recuentos
   de cada clase («Administración (f = 8, h = 8/24 = 0.333333, F = 8, H = 8/24 = 0.333333); Filosofía (f = 6…») y
   «Resultado: 5 clases con 24 casos: Administración: 8; Filosofía: 6; Ciencia y Tecnología: 5; Medicina: 3; Diseño: 2.»
No se descargaron exportaciones en el navegador: las cifras de PDF y XLSX con 1 y 5 decimales, los metadatos de
PNG y SVG (convenio e identificador), Freedman-Diaconis con tipo 6 y el histograma sin valores los cubren las pruebas
citadas en scratchpad/e28/informe-wp4.md.
Entorno parado: uvicorn detenido y contenedor ce-uda-demo-wp4 parado (--rm).

## RNF-FIA-05 · La rejilla no pierde lo editado ante un fallo de red — 17-sep-2026, rama worktree-agent-a62277e4ca6352fc5 (WP-R, sobre faf97d6)

uvicorn local por HTTP (8052) + MongoDB efímero (27052, contenedor ce-uda-wpr-mongo), claves aleatorias nuevas;
Chromium de Playwright. La aplicación sola no envía la política de seguridad de contenidos: se añadió a la página
la de la plantilla de Nginx con una ruta de Playwright, y la consola no registró ninguna infracción ni excepción,
solo los errores de red y de estado esperados. Sin red es `context.setOffline(true)`: `navigator.onLine` pasa a
falso y las peticiones fallan con net::ERR_INTERNET_DISCONNECTED. Los bloques se pegaron como en RF-DAT-04, con un
`ClipboardEvent("paste")` en el campo enfocado, sin tocar el portapapeles del sistema. La red se anotó con los
eventos de petición y respuesta de Playwright, con los cuatro últimos caracteres de la versión que lleva cada
envío; que salir de la página pida confirmación se comprobó disparando `beforeunload` y mirando si queda
cancelado, sin abrir el diálogo. Sesión anónima nueva, script final cargado sin caché, y página recargada al
final de cada caso.

1. **Pegar un bloque sin red.** Sin red, en el nombre de la columna 1, un bloque con el encabezado edad · altura
   y 4 filas. El envío falla al momento y no se repite mientras no haya red. Aviso: «No hay conexión con el
   servidor, así que los últimos cambios de la rejilla no se han guardado todavía. No se pierden: se guardarán
   solos, en su orden, en cuanto vuelva la conexión. Hasta entonces, no cierre ni recargue la página. El bloque
   pegado aparecerá en la rejilla cuando se guarde.» La rejilla sigue vacía y salir pide confirmación. A los 6 s
   vuelve la red y el pegado sale en el acto → 200; aviso «Se han guardado los cambios que estaban pendientes.
   Bloque pegado: 4 × 2.», y salir ya no pide confirmación. Recargada: edad 23, 31, 27, 45 y altura 1.7, 1.82,
   1.65, 1.77, las dos métricas.
2. **Cambiar una escala sin red.** Sin red: escala de «edad» métrica → nominal (falla al momento); celda fila 5 ·
   edad = 38 (espera en la cola, no sale); y «Insertar fila» con la fila 2 activa, que no sale y antepone al
   aviso «Esta operación no se ha hecho, porque hay cambios de la rejilla que todavía no se han guardado y podría
   cambiarlos de sitio. Repítala cuando se hayan guardado.», que sigue ahí 5 s después. Vuelve la red: la escala,
   con la versión de su primer envío (…d09e), → 200, y después la celda, con la versión que deja la escala
   (…d0a0), → 200; aviso «Se han guardado los cambios que estaban pendientes.». Recargada: edad nominal, 38 en la
   fila 5 y ninguna fila insertada.
3. **502 simulado.** `page.route` sobre `/fragmentos/rejilla/celda` con `route.fulfill({status: 502})` y el cuerpo
   JSON que devuelve el proxy sin la aplicación. Celda fila 5 · altura = 1.80 → 502; aviso «El servidor de la
   aplicación no responde, probablemente porque se está reiniciando, así que los últimos cambios de la rejilla no
   se han guardado todavía. No se pierden: se reintentará guardarlos solos en unos segundos. Hasta entonces, no
   cierre ni recargue la página.» Reintentos: a los 2 s; al escribir fila 6 · edad = 29 (2,8 s; el 29 espera); y
   al pulsar «Insertar fila» (3,5 s; la fila no se inserta y su aviso se queda). Todos → 502, con la misma
   versión (…d0a2), y ninguno llegó a la aplicación. Se quita la ruta a los 6,3 s; el siguiente reintento sale
   a los 19,6 s (esperas de 2, 4, 8 y 16 s) → 200, y detrás el 29 → 200; aviso de cambios guardados. Recargada:
   fila 5 = 38 · 1.8, fila 6 = 29 y ninguna fila insertada.
4. **Respuesta perdida: sin escribir dos veces.** Una ruta deja llegar el primer `/fragmentos/rejilla/pegado` a
   la aplicación (`route.fetch`: 200, se guarda) y devuelve al navegador un 504. Bloque con el encabezado peso y
   6 filas en el nombre de la columna 3; aviso «El servidor ha tardado demasiado en responder y no se sabe si el
   último cambio llegó a guardarse. Se reintentará solo en unos segundos, sin guardarlo dos veces, y después los
   que esperan. […]». El reintento sale a los 2 s con la misma versión (…d0a6) y la aplicación responde 409 con
   lo guardado, sin aplicarlo otra vez: la columna peso aparece una sola vez (70, 82, 65, 77, 68, 74) y el aviso
   dice «Al reintentar, lo guardado ya no coincidía con esta pantalla: el
   cambio se había guardado antes del fallo o los datos se han modificado desde otra pestaña. La rejilla muestra
   ahora lo guardado: compruebe el último cambio y repítalo si falta.». Recargada: igual.
5. **El orden, con un servidor lento.** Una ruta retrasa 1,5 s cada `/fragmentos/rejilla/celda`. Fila 3 · altura
   = 1.66 y Tab; en la fila 4 · altura se escribe 1.78 y, sin salir de la celda, «Insertar fila» con la fila 4
   activa. Las peticiones salen en el orden en que se hicieron, cada una con la versión que deja la anterior:
   1.66 → 200 (1,58 s), 1.78 → 200 (3,11 s) e insertar → 200 (3,15 s). Pantalla y recarga: fila 3 = 27 · 1.66 ·
   65; fila 4 vacía («Fila insertada encima de la fila 4.»); fila 5 = 45 · 1.78 · 77: el 1.78 se guardó antes de
   insertar y bajó con su fila.
6. **Una acción que no va en la cola, sin red.** Sin nada pendiente y sin red, «Insertar fila»: falla al momento,
   aviso «No se ha podido completar la operación porque no hay conexión con el servidor. Compruebe la conexión y
   repítala cuando vuelva.», salir no pide confirmación y al volver la red no se reintenta. Recargada: sin fila
   nueva.

Dos correcciones salieron de esta tarea antes de dar por buena la demostración. La primera versión de la cola
retenía cada edición hasta que se guardaba la anterior; revisada contra HTMX 2.0.10, que libera el turno de la
zona B después de `htmx:afterRequest`, una acción pulsada con dos ediciones en camino se adelantaba a la segunda
y esta se aplicaba sobre las posiciones ya movidas. Se vio por análisis y con la prueba
`test_ninguna_accion_de_la_rejilla_se_adelanta_a_lo_escrito_antes`, que fallaba con ella; no se reprodujo en el
navegador con esa versión, y el caso 5 comprueba la actual. Y en la demostración, el aviso de «Insertar fila» no
hecha lo borraba a los pocos milisegundos el reintento que la propia pulsación provoca: el aviso de la cola ya
solo cambia al empezar a fallar o si cambia la causa (`test_un_reintento_que_falla_igual_no_borra_el_aviso_de_la_operacion`).
Los casos 2 y 3 son con esa corrección.

**Un defecto anterior: el nombre repetido en bucle.** Al repasar después el pegado con confirmación («Sustituir»:
fila 1 = 90 · 1.9, correcto), renombrar la columna 3 «peso» a «edad», que ya existe, e Intro disparó
`/fragmentos/rejilla/nombre` → 422 sin parar: unas 790 peticiones en 18 s, hasta que se cortó la red. Con el script
de antes de WP-R (commit 45d5bd3, servido con una ruta de Playwright) pasa lo mismo: 69 peticiones en un segundo.
El nombre rechazado vuelve pintado tal cual para corregirlo, su 422 con HTML cuenta como respuesta atendida, y
tras cada una se reenvía lo escrito sin guardar, en la que entraba ese nombre. Corregido: ese reenvío se salta los
nombres rechazados (`test_un_nombre_rechazado_no_se_reenvia_solo`). Con la corrección, el mismo renombrado hace
una petición en 3 s (422, «Ya hay otra columna con este nombre. Cada columna necesita un nombre distinto.», el
campo sigue con «edad» y marcado como no válido); entrar y salir del campo sin cambiarlo, una más (422); y
corregirlo a «peso_kg», una (200). Recargada: edad, altura, peso_kg.
Entorno parado: navegador cerrado, uvicorn detenido, contenedor ce-uda-wpr-mongo parado (--rm) y archivo de
entorno con las claves borrado.

## D1 y RF-DAT-04, repetidas sobre la pantalla rediseñada — 17-sep-2026, rama rediseno (commit 03297dd)

uvicorn local (8039) + MongoDB efímero (27039, contenedor `ce-uda-rediseno-mongo`), navegador del panel de la
aplicación, tema claro y oscuro. Se repiten porque las de los días anteriores se hicieron sobre la interfaz
anterior: la pantalla se rehízo entera (barra de pasos, cabecera, hoja de estilos), la rejilla tiene la cola de
reintentos de RNF-FIA-05 y el orden de una ordinal se puede declarar arrastrando (RF-TIP-05).

**D1 · RF-IUS-01, flujo principal sin recargar.** Con una marca en `window` y contando las entradas de navegación:

1. **cargar datos:** «Vaciar la rejilla» → confirmación «Vaciar» → rejilla en 0 filas y 0 variables; «Cargar un
   ejemplo» → «Anexo B.1» → 24 filas y 2 variables (el título de la rejilla las lleva en sus atributos, que es de
   donde las lee la barra de pasos);
2. **tipificar:** escala de «Facultad» de nominal a ordinal → panel «Orden de las categorías de «Facultad»» con
   las cinco categorías, cada una con su asa de arrastre y sus botones ↑ y ↓; «Declarar ordinal con este orden» →
   mensaje ««Facultad» es ahora ordinal.» y la escala queda en ordinal;
3. **seleccionar:** «Facultad» y «Mediana». Para una ordinal se ofrecen n, n omitido, mediana, moda, mínimo,
   máximo, Q1, Q2, Q3, percentil y tabla de frecuencias: **la media aritmética no se ofrece**;
4. **calcular:** «Calcular» → tarjeta «Descriptivos · Facultad», «Ordinal · 24 válidos · 0 omitidos», Mediana =
   Filosofía, con el convenio vigente en su marca ámbar y el motor 1.1.0;
5. **ver resultados:** «Cómo se calculó: Mediana de «Facultad»» con la medida, la definición, la fórmula
   Q(p) = x(⌈np⌉) = min{cᵢ : Hᵢ ≥ p} en notación matemática, el convenio «Escala ordinal: método de Hyndman-Fan
   tipo 1, sin interpolación… Orden declarado: Administración < Filosofía < Ciencia y Tecnología < Medicina <
   Diseño» y la sustitución «n = 24, p = 0.5 ⇒ posición ⌈24 × 0.5⌉ = 12».

Al final la marca sigue en `window`, la dirección sigue siendo `/` y `performance.getEntriesByType("navigation")`
tiene **una sola entrada**: no se recargó en ningún paso. La barra de pasos acompañó el recorrido: «Datos» quedó
hecho con «24 filas · 2 variables», «Análisis» con «Descriptivos · 1 variable» y «Resultados» con «1 resultado».

**RF-TIP-05 · arrastre.** En ese mismo panel, arrastrando el asa de «Ciencia y Tecnología» hasta el final, la
categoría cambia de puesto y la región de estado lo anuncia: «"Ciencia y Tecnología" ocupa ahora el puesto 5 de 5».
Los botones ↑ y ↓ siguen ahí como alternativa (WCAG 2.5.7).

**RF-TIP-06 · discreta o continua.** Con «Puntaje» marcada como discreta en la cabecera de su columna, la
pantalla lo anuncia (««Puntaje» es ahora una métrica discreta: su tabla de frecuencias va por valores») y la
tarjeta de Frecuencias pasa a listar valores (32, 59, 62, 64, 67, 68 …) en lugar de intervalos.

**RF-DAT-04 · pegado desde el portapapeles.** Con la misma limitación que la vez anterior: el Ctrl+V del
navegador automatizado no ejecuta la orden de pegar del sistema, así que se dispara en el campo enfocado un
`ClipboardEvent("paste")` con el bloque en `clipboardData`; recorre el manejador real de `app/static/js/rejilla.js`
—ahora con su cola de escrituras— y la ruta `/fragmentos/rejilla/pegado`, pero no la lectura del portapapeles del
sistema operativo.

1. Bloque con encabezado (Puntaje, Facultad / 62, Administración / 71, Filosofía) pegado en el nombre de la
   columna 1: nombres «Puntaje» y «Facultad», escalas métrica y nominal, ambas «inferida», celdas 62 ·
   Administración y 71 · Filosofía, y mensaje «Bloque pegado: 2 × 2.». El evento quedó manejado.
2. Bloque 2 × 2 sin encabezado en la fila 3 de Puntaje: filas 3 y 4 = 68 · Ciencia y Tecnología y 85 ·
   Administración; mensaje «Bloque pegado: 2 × 2.».
3. Bloque 1 × 2 sobre la fila 1, que tiene datos: panel «Confirme la acción ¿Sustituir los datos? Celdas con datos
   que cambian: 2.»; la celda sigue en 62 hasta confirmar; «Sustituir» → 90 · Medicina.
4. Recargar la página: nombres, escalas y las cuatro filas intactos (90 · Medicina, 71 · Filosofía, 68, 85).

**Tema claro y oscuro.** Todo lo anterior se recorrió en los dos temas, cambiándolos con el botón de la cabecera:
el tema elegido se conserva al recargar, porque el servidor lo sirve desde su cookie técnica.
