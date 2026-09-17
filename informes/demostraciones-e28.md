# Demostraciones en el navegador del E-28

Calculadora Estadística UDA · 16 y 17 de septiembre de 2026 · ERS v1.3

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

## S-1 y S-2 · Enlace de acceso con el testigo en el fragmento — 17-sep-2026, commit 51554dd (rama s2-enlace-fragmento)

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

## RF-IUS-07 · Aviso de errores fuera de la rejilla — 17-sep-2026, rama avisos-de-error (sobre master con WP3)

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

## D1, D2 y comprobaciones de la matriz ASVS — 17-sep-2026, master 29cfc7b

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

## WP4 y zona D por POST — 17-sep-2026, rama s2-fragmentos-post (master 9a41909 con WP4 + d0c1828)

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
