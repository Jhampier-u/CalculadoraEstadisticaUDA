# Revisión de conformidad con la ERS (E-28)

Calculadora Estadística UDA · 16 de septiembre de 2026, puesta al día el mismo día tras la fase de corrección, el 17 tras el despliegue sin caché del E-30 y **el 17 de nuevo tras integrar el motor 1.1.0, el paquete de robustez, la ERS v1.4 y después la v1.5, el rediseño de la interfaz y las funciones B y C que faltaban** · ERS v1.5, apartado 4 completo; **puesta al día el 3 de octubre de 2026 con la ERS v1.8**, que añade el apartado 4.2.12 (prueba de normalidad)

## Veredicto

De los **113 requisitos de prioridad A** del apartado 4:

| | Revisión (commit `9673074`) | Tras la importación en pantalla (`ce0138c`) | Tras la fase de corrección (master `d0c1828` y su cierre) | Tras el despliegue sin caché (E-30) | Tras la tanda del 17 de septiembre (`d63a47a`) |
|---|---:|---:|---:|---:|---:|
| Cumplidos | 71 | 74 | 109 | 111 | **111** |
| Parciales | 41 | 39 | 4 | 2 | **2** |
| Incumplidos | 1 | 0 | 0 | 0 | **0** |

**ERS v1.8 (3 de octubre de 2026).** La prueba de normalidad añade seis requisitos A, RF-NOR-01 a
RF-NOR-06, y uno B, RF-NOR-07. Los seis A se cumplen
([«4.2.12 Prueba de normalidad»](#4212-prueba-de-normalidad-ers-v18)): son ya **119 requisitos A,
117 cumplidos y los mismos 2 parciales**, que no dependen del código.

**La tanda del 17 de septiembre no cambia ningún veredicto de prioridad A.** Lo que traía —la
asimetría y la curtosis, las advertencias de RF-CAL-10, el glosario completo, la robustez de la
rejilla y de la base de datos, la accesibilidad de los gráficos y de la documentación, el rediseño de
la interfaz y las funciones B y C que faltaban— cierra requisitos de prioridad B y C, que van en
[`requisitos-b-y-c.md`](requisitos-b-y-c.md). Sobre los A solo actualiza evidencia; las filas
afectadas lo dicen, y al final hay un apartado
[«Lo que cambió con la tanda del 17 de septiembre»](#lo-que-cambió-con-la-tanda-del-17-de-septiembre).

**El criterio 1 del apartado 7.4 («todos los requisitos A verificados y documentados») aún no se
cumple, por dos requisitos que no dependen del código.** Ninguno está sin hacer. En los dos falta una
verificación que el repositorio no puede hacer por sí solo:

- **RNF-USA-01**, la prueba con cinco personas (criterio 7), que hace el responsable del proyecto;
- **RNF-SEG-01**, dos comprobaciones de ASVS que dependen de quien opera el correo y el DNS de la
  Universidad (V2.7.4 y V10.3.3).

RNF-POR-01 y RNF-POR-04 quedaron cumplidos el 17 de septiembre con su demostración: la imagen 1.0.0
se construyó sin caché y el sistema se desplegó con un único comando
([`despliegue-limpio.md`](despliegue-limpio.md)).

La fase de corrección está en [«Fase de corrección»](#fase-de-corrección-16-de-septiembre-de-2026);
las decisiones que la guiaron, en [`decisiones-e28.md`](decisiones-e28.md).

En la revisión había dos huecos de peso, los dos resueltos en la fase de corrección (WP2 y WP1):

- **El módulo «Tamaño de muestra» de la pantalla no calcula.** Solo muestra un texto: el muestreo
  funciona por la interfaz de programación, pero la pantalla no tiene su formulario ni su tarjeta
  (CU-07). Afecta a RF-MUE-02, RF-MUE-04, RF-MUE-06, RF-MUE-09, RF-EXP-01, RF-EXP-02 y RF-SES-01.
- **Cinco controles de ASVS 4.0 nivel 1 fallan** (RNF-SEG-01):
  - no hay protección contra CSRF;
  - `/admin` no tiene doble factor;
  - al salir, las cookies `__Host-`/`__Secure-` se borran sin `Secure`, así que el navegador las
    conserva;
  - salir no retira de la pantalla los datos de la cuenta;
  - las respuestas JSON no llevan `Content-Disposition`.

  Afecta al criterio 8 del apartado 7.4. La auditoría del E-27 no los detectó.

El único incumplido de la revisión, RF-IMP-07 (vista previa de la importación en la pantalla), y
dos parciales del mismo bloque, RF-IMP-02 y RF-IMP-04, quedaron resueltos con la importación en
pantalla, construida después de la revisión (commits `dccd136`, `b3439ea` y `ce0138c`). La revisión
encontró además un defecto que ninguna prueba cubría: al confirmar una importación, lo creado podía
no coincidir con la vista previa. Está corregido y probado.

### Por bloque

| Bloque | A | Cumplidos | Parciales | Incumplidos |
|---|---:|---:|---:|---:|
| 4.1.1 Interfaz de usuario | 5 | 5 | 0 | 0 |
| 4.1.2 Interfaz de programación | 4 | 4 | 0 | 0 |
| 4.1.3 Interfaces de comunicación | 2 | 2 | 0 | 0 |
| 4.2.1 Ingreso manual de datos | 6 | 6 | 0 | 0 |
| 4.2.2 Importación de archivos | 9 | 9 | 0 | 0 |
| 4.2.3 Tipificación de variables | 5 | 5 | 0 | 0 |
| 4.2.4 Cálculos descriptivos | 11 | 11 | 0 | 0 |
| 4.2.5 Tabla de frecuencias | 4 | 4 | 0 | 0 |
| 4.2.6 Generación de gráficos | 7 | 7 | 0 | 0 |
| 4.2.7 Cálculo del tamaño de muestra | 8 | 8 | 0 | 0 |
| 4.2.8 Explicación del cálculo | 4 | 4 | 0 | 0 |
| 4.2.9 Exportación de resultados | 5 | 5 | 0 | 0 |
| 4.2.10 Tutorial y ayuda | 4 | 4 | 0 | 0 |
| 4.2.11 Sesiones, cuentas y persistencia | 6 | 6 | 0 | 0 |
| 4.2.12 Prueba de normalidad (ERS v1.8) | 6 | 6 | 0 | 0 |
| 4.3 Usabilidad | 3 | 2 | 1 | 0 |
| 4.4 Rendimiento | 4 | 4 | 0 | 0 |
| 4.5 Base de datos lógica | 3 | 3 | 0 | 0 |
| 4.7.1 Fiabilidad y disponibilidad | 3 | 3 | 0 | 0 |
| 4.7.2 Seguridad | 6 | 5 | 1 | 0 |
| 4.7.3 Privacidad y protección de datos | 6 | 6 | 0 | 0 |
| 4.7.4 Mantenibilidad | 3 | 3 | 0 | 0 |
| 4.7.5 Portabilidad | 3 | 3 | 0 | 0 |
| 4.7.6 Accesibilidad | 0 | — | — | — |
| 4.7.7 Internacionalización y formato numérico | 2 | 2 | 0 | 0 |
| **Total** | **119** | **117** | **2** | **0** |

## Método

**Reglas de la E-28.**

- Un requisito solo está **cumplido** con evidencia ejecutable: una prueba o una medición repetible
  que ejerce ese comportamiento. «Está implementado» sin prueba es **parcial**.
- Para los requisitos de verificación I (inspección) vale una inspección documentada, con los
  archivos y el criterio aplicados.
- Para los de verificación D (demostración) vale una prueba que recorra las mismas rutas que usa
  la pantalla, o una demostración en el navegador hecha y descrita. Una demostración con personas
  que aún no se ha hecho no cuenta.
- Ante una discrepancia entre el código y la ERS, gana la ERS: se anota y no se corrige en la
  revisión.

**Cómo se hizo.**

1. Siete revisores independientes, uno por grupo de bloques, sobre el commit `9673074`. Leyeron
   código y pruebas, sin modificar nada, y ejecutaron las pruebas unitarias que citan (1494
   ejecuciones entre los siete, todas en verde). Las baterías de integración y validación estaban en verde en ese commit.
2. **Comprobación de las citas.** Un script contrastó las 835 citas `archivo:línea` de los informes
   con el repositorio revisado. Todas existen y todas las líneas caben en su archivo; solo quedaron
   siete marcas benignas, citas al entorno virtual, al directorio de trabajo o a la ruta de la URL.
3. **Comprobación de los hallazgos de más peso** en el código, uno a uno:
   - el módulo de muestreo solo pinta un texto;
   - no hay comprobación de CSRF ni de `Origin`;
   - `delete_cookie` se llama sin `Secure`;
   - `mongod` arranca sin `--auth`;
   - los mensajes «(código N)»;
   - borrar un análisis guardado no se confirma;
   - «Abrir» y «Recalcular» de `/cuenta` apuntan a un `#tarjetas` que esa página no tiene;
   - Freedman-Diaconis calcula el RIC siempre con el tipo 7;
   - el texto del aviso de privacidad;
   - las cadenas de documentación del núcleo.

   Todos se confirman.
4. **Nueva verificación tras corregir.** El defecto de la importación se reprodujo con una prueba que
   falló antes de corregirlo (`tests/unit/test_importacion.py::test_lo_que_se_crea_es_lo_que_muestra_la_vista_previa`).

Las líneas citadas son las del commit revisado, `9673074`. En los archivos que cambiaron después, la
importación en pantalla (`ce0138c`) y la fase de corrección, pueden haberse desplazado; en las filas
vueltas a verificar se cita la prueba por su nombre, y un script comprobó que cada una existe.

## Requisitos de prioridad A

### 4.1.1 Interfaz de usuario

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-IUS-01 | **Cumplido** (antes parcial) | Lo de la revisión, más la **demostración D1** en el navegador, repetida sobre la pantalla rediseñada (17-sep-2026, rama rediseno `03297dd`; la primera fue el 16-sep sobre `29cfc7b`): cargar el Anexo B.1, declarar Facultad ordinal con su orden, elegir Facultad y «Mediana», «Calcular» y abrir «Cómo se calculó», con una sola entrada de navegación y una marca en `window` intacta de principio a fin (véase «Demostraciones de la fase de corrección»). | — |
| RF-IUS-02 | Cumplido | `fragmentos/rejilla_cabecera.html:2-15`; cabecera fija (`estilos.css:746-753`). `test_pantalla.py:451`; `test_rutas_rejilla.py:392` (desplegable y marca «inferida»). | — |
| RF-IUS-03 | Cumplido | `core/models.py:563-586`; `zonas/convenios.html:4-7`. `test_models.py:108`; `test_pantalla.py:218, 652, 701`; `test_rutas_lienzo.py:512`. | — |
| RF-IUS-04 | Cumplido | `app/services/selection.py:339-378, 398-428`; motivos de la matriz. `test_seleccion.py:158, 303`; `test_rutas_seleccion.py:118, 311` (sin casilla de media; el motivo coincide con la API). | — |
| RF-IUS-07 | **Cumplido** (antes parcial) | WP5 (`3afa3a5`, `3cceb5d`, `5577eec`, `45d5bd3`): ningún mensaje genérico. `test_aplicacion.py::test_ya_no_hay_mensajes_genericos_de_error`, `::test_un_cuerpo_que_no_se_puede_leer_se_explica_en_el_cuerpo_con_su_causa_y_su_accion`; `tests/unit/test_mensajes_de_validacion.py` recorre los esquemas de todas las rutas; `test_pantalla.py::test_la_zona_de_datos_declara_un_mensaje_con_causa_y_accion_para_cada_estado`, `::test_el_script_de_la_rejilla_usa_el_mensaje_de_la_respuesta_o_el_de_su_estado`; `test_tipificacion.py::test_el_motivo_de_una_celda_incompatible_dice_que_hacer_con_ella`. Fuera de la rejilla (`c15ddc9`): `test_pantalla.py::test_la_pagina_declara_un_aviso_con_causa_y_accion_para_los_errores_de_fuera_de_la_rejilla`, `::test_el_script_de_los_avisos_atiende_lo_que_no_atiende_la_rejilla`, y demostración en el navegador. | — |

### 4.1.2 Interfaz de programación

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-API-01 | **Cumplido** (antes parcial) | Lo de la revisión, más la **demostración D2** (16-sep-2026): `/api/v1/docs` carga Swagger UI con 12 operaciones en 7 etiquetas; «Try it out» del M-1 de `POST /api/v1/sample-size` da 200 con `content-disposition: attachment; filename="api.json"`, `motorVersion` y n = 385. | — |
| RF-API-02 | Cumplido | `motorVersion` obligatorio en las cuatro respuestas de cálculo. `test_contratos.py:486`; `test_rutas_muestreo.py:87`; `test_rutas_calculo.py:142, 276`. | — |
| RF-API-03 | **Cumplido** (antes parcial) | WP5 (`3cceb5d`, `5577eec`, `c9150b4`): los 404 localizados en `detalles` (`test_contratos.py::test_el_404_documentado_de_cada_ruta_localiza_lo_que_no_existe`, dos pruebas por archivo en `test_rutas_calculo.py`, `test_rutas_conjuntos.py` y `test_rutas_exportacion.py`, entre ellas `test_rutas_conjuntos.py::test_un_conjunto_que_no_existe_se_localiza_en_la_ruta`); el 400 de un cuerpo ilegible dice su causa en `["body"]` (`test_aplicacion.py::test_un_cuerpo_que_no_se_puede_leer_se_explica_en_el_cuerpo_con_su_causa_y_su_accion`); todo lo que cuelga de `/api` responde con el cuerpo común. | — |
| RF-API-04 | Cumplido | Identificador derivado del contenido (`app/services/analyses.py:152-171`). `test_rutas_calculo.py:179` (100 peticiones, un análisis), `:304`; `test_rutas_muestreo.py:134, 145`; `test_persistencia_analisis.py:130`. | — |

### 4.1.3 Interfaces de comunicación

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-COM-01 | **Cumplido** (antes parcial) | WP3: `scripts/comprobar_despliegue.py` contra el proxy en marcha. `tests/integration/test_proxy_en_contenedor.py::test_la_comprobacion_en_vivo_de_las_comunicaciones_da_todo_por_bueno` (Nginx real en contenedor: 301 a la misma ruta en el puerto HTTPS, TLS 1.2 y 1.3 aceptados, TLS 1.1 rechazado, cabeceras de RF-COM-03), `::test_tls_1_1_lo_rechaza_el_proxy`, `::test_http_redirige_a_la_misma_ruta_en_el_puerto_https_publicado`; `tests/unit/test_comprobar_despliegue.py` contra servidores TLS locales. En el cierre, solo cifrados fuertes en TLS 1.2 (`::test_en_tls_1_2_el_proxy_solo_acepta_cifrados_fuertes`). WP3 lo repitió sobre un despliegue completo con compose: 7 comprobaciones correctas. | — |
| RF-COM-02 | Cumplido (inspección) | `mongo` sin `ports` ni `expose`, solo en la red interna `datos` (`docker-compose.yml:141-162, 193-198`). `test_despliegue.py:170, 207`; `test_despliegue_resuelto.py:98, 111`. | — |

### 4.2.1 Ingreso manual de datos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-DAT-01 | Cumplido | `app/services/grid.py:77-81`; `grid_view.py:106-107`. `test_pantalla.py:451` (30 filas, 8 columnas); `test_rejilla.py:472, 178`. | — |
| RF-DAT-02 | Cumplido | `app/pages/grid.py:632-656, 821-923`. `test_rutas_rejilla.py:217, 493, 518`; `test_rejilla.py:230`. | — |
| RF-DAT-03 | Cumplido | `app/services/grid.py:366-382`; `schemas/datasets.py:165-173`. P: `test_rejilla.py:306`, `test_contratos.py:630`; D: `test_rutas_rejilla.py:369, 380`. | — |
| RF-DAT-04 | **Cumplido** (antes parcial) | Lo de la revisión, más la **demostración en el navegador**, repetida con la rejilla rediseñada y su cola de reintentos (17-sep-2026, `03297dd`; la primera fue el 16-sep sobre `7d1ec0d`), del pegado por el manejador real de `rejilla.js`: bloque con encabezado en los nombres, bloque 2 × 2 sin encabezado y bloque sobre datos con el panel «¿Sustituir los datos?» y su confirmación; tras recargar, todo intacto. El navegador automatizado no ejecuta Ctrl+V, así que se disparó el evento `paste` con el bloque: no recorre la lectura del portapapeles del sistema operativo. | — |
| RF-DAT-05 | Cumplido | `core/scales.py:207-223, 241-256`. `test_tipificacion.py:371`; `test_rejilla.py:251`; `test_rutas_rejilla.py:301`. | — (véase la decisión 9) |
| RF-DAT-06 | Cumplido | `app/services/grid.py:145-150`; `core/scales.py:234-238`. `test_rejilla.py:242`; `test_importacion_archivos.py:284`; `test_rutas_rejilla.py:309`. | — |

### 4.2.2 Importación de archivos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-IMP-01 | Cumplido | `app/services/importing.py`; `POST /api/v1/datasets/import`. `test_importacion.py:51` (.xlsm, .xls y .txt, 415); `test_importacion_archivos.py:151, 961`; `test_rutas_conjuntos.py:335`. En pantalla: `test_rutas_importacion.py`. | — |
| RF-IMP-02 | **Cumplido** (antes parcial) | P: `test_importacion.py:127`; `test_importacion_archivos.py::test_el_usuario_puede_corregir_el_delimitador`. D: `test_rutas_importacion.py::test_corregir_el_delimitador_regenera_la_vista_previa`, más la demostración en el navegador (abajo). | — |
| RF-IMP-03 | Cumplido | `importing.py:264-279`. `test_importacion.py:63, 72, 91`; `test_importacion_archivos.py:151, 194`; en pantalla, `test_rutas_importacion.py::test_corregir_la_codificacion_regenera_la_vista_previa`. | — |
| RF-IMP-04 | **Cumplido** (antes parcial) | P: `test_importacion.py:287`; `test_importacion_archivos.py::test_sin_encabezado_la_primera_fila_es_de_datos`. D: `test_rutas_importacion.py::test_por_defecto_la_primera_fila_trae_los_nombres_y_se_puede_indicar_que_no`, más la demostración. | — |
| RF-IMP-05 | **Cumplido** (antes parcial) | Decisión 1, WP5 (`7ab2a31`): cada columna se decide solo con sus valores y la ambigua se pregunta aparte. `test_importacion_archivos.py::test_cada_columna_ambigua_se_confirma_por_separado`; `test_rutas_importacion.py::test_cada_columna_ambigua_tiene_su_desplegable_y_no_se_importa_hasta_responderlas`; `test_vias_rapidas.py::test_la_decision_del_separador_es_la_del_veredicto_de_cada_columna`. Campo `separadoresDecimales` en la API. | — |
| RF-IMP-07 | **Cumplido** (antes incumplido) | `app/services/import_view.py`; `fragmentos/importacion.html`. D: `test_rutas_importacion.py::test_elegir_un_archivo_muestra_la_vista_previa_de_20_filas_sin_crear_nada` (20 filas, escala inferida, ausentes y no interpretables por columna), `::test_lo_importado_desde_la_pantalla_es_lo_que_crea_la_interfaz_de_programacion`, más la demostración. | — |
| RF-IMP-08 | Cumplido | `importing.py:214-222, 837-839`; `app/middleware.py:295-374`. `test_importacion.py:343`; `test_importacion_archivos.py:404, 416`; en pantalla, `test_rutas_importacion.py::test_un_archivo_mayor_que_el_limite_se_rechaza_con_el_limite_y_su_tamano`. | — |
| RF-IMP-09 | Cumplido | `importing.py:455-461, 771-773`. `test_importacion_archivos.py:315, 194, 961`. En pantalla también se dicen al importar: `test_rutas_importacion.py::test_los_valores_no_interpretables_se_informan_tambien_al_importar`. | — (véase la decisión 15) |
| RF-IMP-10 | Cumplido (prueba e inspección) | `test_importacion_archivos.py:961` (valores guardados, `WEBSERVICE` no se ejecuta), `:1054` (bomba de entidades). Inspección: `importing.py:686` (`data_only=True`, `keep_links=False`, sin VBA). | — |

### 4.2.3 Tipificación de variables

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-TIP-01 | Cumplido | `core/scales.py:152-168`. `test_tipificacion.py:67`; `test_rejilla.py:264`; `test_importacion_archivos.py:151`; `test_rutas_conjuntos.py:131`. | — |
| RF-TIP-02 | Cumplido | `core/inference.py:30, 54-72`. `test_inference.py:100`; `test_analisis.py:216`; `test_tipificacion.py:320`; `test_rutas_seleccion.py:229`. | — (véase la decisión 9) |
| RF-TIP-03 | Cumplido (prueba e inspección) | `test_inference.py:84`; `test_tipificacion.py:107`; `test_contratos.py:648`; `test_rutas_rejilla.py:414`. Inspección: `core/inference.py:65-72` solo da métrica o nominal. Al importar, la ordinal se declara con su orden: `test_rutas_importacion.py::test_declarar_ordinal_una_columna_pide_su_orden_y_lo_conserva_al_importar`. | — |
| RF-TIP-04 | Cumplido | `core/scales.py:401-478`. P: `test_tipificacion.py:256`, `test_rutas_conjuntos.py:230`; D: `test_rutas_rejilla.py:392`, `test_rutas_seleccion.py:257`, `test_rutas_lienzo.py:1165`. | — |
| RF-TIP-07 | **Cumplido** (antes parcial) | WP2 (`ad598cc`): los identificadores se pintan con sus recuentos como las demás. `test_rutas_seleccion.py::test_un_identificador_dice_sus_validos_ausentes_y_categorias_como_las_demas`, `::test_un_identificador_se_ve_atenuado_con_su_motivo_y_se_puede_incluir`. | — |

### 4.2.4 Cálculos descriptivos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-CAL-01 | Cumplido | `core/descriptive.py`, `core/position.py`. Contra la Tabla 36 al sexto decimal: `test_descriptive.py:106-169`, `test_position.py:66-79`; contra la Tabla 44: `test_ordinal.py:107-124`; por la API: `test_anexo_b_api.py:235, 413`. | — |
| RF-CAL-02 | Cumplido | `app/services/analyses.py:125-149`. `test_servicio_analisis.py:74-87`; `test_rutas_lienzo.py:435-462`. | — |
| RF-CAL-03 | Cumplido | Matriz en `core/compatibility.py:267-321`, con comprobación antes de calcular. `test_compatibilidad.py:97-122` (Tabla 16 transcrita); `test_analisis.py:67-75`; `test_anexo_b_api.py:338` (Tabla 41). | — |
| RF-CAL-04 | Cumplido | Valores por defecto de la Tabla 17 (`core/models.py:531-548`) y panel de convenios. `test_models.py:68-75`; `test_esquemas_api.py:42-64`; `test_pantalla.py:218-265, 652-689`; `test_rutas_lienzo.py:757-803`. | — |
| RF-CAL-05 | **Cumplido** (antes parcial) | WP4 (`87c35c6`): convenio en PNG (`iTXt`), SVG (`<metadata>`) y en cada análisis del XLSX. `test_exportacion.py::test_el_png_declara_dentro_su_procedencia_y_su_convenio`, `::test_el_svg_declara_dentro_su_procedencia_y_su_convenio`, `::test_la_imagen_real_de_un_grafico_dice_cuando_con_que_motor_de_que_grafico_y_con_que_convenio`, `::test_cada_analisis_lleva_su_convenio_en_el_libro`; `test_rutas_exportacion.py::test_el_libro_de_dos_analisis_con_convenios_distintos_lleva_el_de_cada_uno`. | — |
| RF-CAL-06 | Cumplido (inspección y prueba) | A.2 con `math.fsum` y corrección (`core/descriptive.py:145-178`). `test_descriptive.py:153-232` (cancelación catastrófica y traslación); `test_nivel1_nist.py:38-52`; INV-8. | — |
| RF-CAL-07 | Cumplido | `core/descriptive.py:513-537`. `test_descriptive.py:276-286`; `test_lienzo.py:297-304`; `test_casos_limite.py` (filas 4 y 5). | — |
| RF-CAL-08 | Cumplido | `core/position.py:139-176, 491-535`. `test_position.py:74-87, 240-269` (NumPy); `test_ordinal.py:116-160, 346-359`; `test_nivel2_referencia.py`. | — |
| RF-CAL-09 | Cumplido | `core/models.py:749-753, 855-859`. `test_descriptive.py:420-426`; `test_frequency.py:321-326`; `test_lienzo.py:276-284`. | — (la hoja de estadísticos del XLSX no lleva n: véase «Otras discrepancias») |
| RF-CAL-11 | Cumplido (inspección y prueba) | El redondeo solo está en la presentación (`app/services/presentation.py:28-38`); la API devuelve el valor exacto. `test_descriptive.py:267-270`; `test_esquemas_api.py:85-109`; `test_rutas_lienzo.py:794-803`. | — |
| RF-CAL-12 | Cumplido | `core/explain.py:224-249`; `core/models.py:768-769, 789-795`. `test_descriptive.py:436-461`; `test_analisis.py:121-151`; `test_casos_limite.py:64-82`; `test_rutas_lienzo.py:978-984`. | — |

### 4.2.5 Tabla de frecuencias

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-FRE-01 | Cumplido | `core/frequency.py:218-299`. Contra las Tablas 38, 39 y 43: `test_frequency.py:81-143`, `test_ordinal.py:78-96`; en pantalla: `test_rutas_lienzo.py:730-751`. | — |
| RF-FRE-02 | Cumplido | `core/frequency.py:184-206`. `test_frequency.py:126-136, 178-226`. | — |
| RF-FRE-03 | **Cumplido** (antes parcial) | Decisión 6, WP4 (`6d073e2`): Freedman-Diaconis toma el RIC con el método de cuantil vigente (`quantile_value` en `core/position.py`); con 0, 1, 2, 3, 100 y tipo 6, RIC = 51, a = 59.649962 y k = 2, con la cuenta escrita en la prueba. `test_frequency.py::test_freedman_diaconis_toma_el_ric_con_el_metodo_de_cuantil_del_convenio`, `::test_con_el_tipo_7_los_mismos_datos_dan_otra_division`, `::test_la_explicacion_de_freedman_diaconis_dice_el_metodo_y_sustituye_el_ric`. Motor 1.0.0 y batería de validación repetida (108 en verde). `test_rutas_cuenta.py::test_un_analisis_guardado_con_el_motor_0_1_0_avisa_y_su_recalculo_con_el_1_0_0_cambia` (RF-SES-07). | — |
| RF-FRE-05 | **Cumplido** (antes parcial) | Decisión 14, WP4 (`0630b18`): nota explícita junto a toda tabla por intervalos. Tarjeta: `test_lienzo.py::test_una_tabla_por_intervalos_dice_junto_a_ella_como_se_cierran`, `test_rutas_lienzo.py::test_la_tabla_por_intervalos_dice_junto_a_ella_como_se_cierran_y_que_son_sus_filas`; PDF: `test_exportacion.py::test_el_pdf_titula_la_primera_columna_y_dice_como_se_cierran_los_intervalos`; XLSX: `::test_la_hoja_de_una_tabla_por_intervalos_dice_como_se_cierran`. Vista en el navegador. | — |

### 4.2.6 Generación de gráficos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-GRA-01 | Cumplido | Tabla 18 en `core/compatibility.py:191-248`. `test_compatibilidad.py:162`; `test_graficos.py:370, 395`; `test_rutas_lienzo.py:1129` (los cinco tipos). | — |
| RF-GRA-02 | Cumplido | `app/services/selection.py:274-283`. `test_rutas_seleccion.py:311`; `test_seleccion.py:303`. | — |
| RF-GRA-03 | Cumplido (inspección y prueba) | `app/services/charts.py:683-708`. `test_graficos.py:112`; `test_rutas_lienzo.py:1129`; `test_imagenes_graficos.py:797`. | — (los títulos de eje solo se prueban en el histograma) |
| RF-GRA-04 | Cumplido | El histograma usa la tabla de frecuencias del núcleo. `test_graficos.py:98`; `test_rutas_calculo.py:276`; `test_rutas_lienzo.py:1198`. | — |
| RF-GRA-05 | Cumplido | `core/boxplot.py:96-104, 229-250, 313-382`. `test_graficos.py:170, 189, 199`; `test_boxplot.py:73`. | — |
| RF-GRA-06 | Cumplido (inspección y prueba) | Una especificación para la pantalla y la imagen. `test_rutas_lienzo.py:1129`; `test_rutas_calculo.py:313`; `test_imagenes_graficos.py:99` (mismo plotly.js). | — |
| RF-GRA-10 | Cumplido | PNG a 300 ppp y SVG (`app/services/chart_images.py:70-74, 378-408`). `test_imagenes_graficos.py:833`; `test_rutas_exportacion.py:228, 267`. | — |

### 4.2.7 Cálculo del tamaño de muestra

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-MUE-01 | Cumplido | `core/sampling.py:284-524` (M-1 a M-4). `test_sampling.py:132` (Tabla 40 al sexto decimal), `:77-122`; `test_rutas_muestreo.py:86, 100`; `test_anexo_b_api.py:317`. | — |
| RF-MUE-02 | **Cumplido** (antes parcial) | WP2 (`ad598cc`): el formulario ofrece 80, 85, 90, 95, 98 y 99 % y un valor libre. `tests/unit/test_muestreo_pantalla.py::test_los_seis_niveles_de_confianza_de_rf_mue_02`, `::test_un_nivel_de_confianza_libre_entre_50_y_99_9`; `test_formulario_muestreo.py::test_otro_nivel_de_confianza_abre_su_campo_con_el_rango_admitido`. | — |
| RF-MUE-03 | Cumplido | `NormalDist().inv_cdf` (`core/sampling.py:69, 82-94`). `test_sampling.py:152` (SciPy, 1e-14), `:161`. | — |
| RF-MUE-04 | **Cumplido** (antes parcial) | WP2: la tarjeta muestra z junto a n, con seis decimales (1.959964), en la pantalla y en las exportaciones. `test_muestreo_pantalla.py::test_la_z_lleva_siempre_seis_decimales_y_lo_demas_los_del_convenio`; `test_rutas_muestreo_pantalla.py::test_la_tarjeta_presenta_lo_que_da_la_interfaz_de_programacion`, `::test_cambiar_los_decimales_vuelve_a_presentar_la_tarjeta_y_la_z_no_cambia`. | — |
| RF-MUE-05 | Cumplido | `math.ceil` (`core/sampling.py:233-234`). `test_sampling.py:246, 413`; `test_rutas_muestreo.py:86`. | — |
| RF-MUE-06 | **Cumplido** (antes parcial) | WP2: señal visible en la tarjeta, aplicada o no (`test_rutas_muestreo_pantalla.py::test_los_cuatro_casos_de_la_tabla_40_anaden_su_tarjeta_sin_datos_ni_sesion`, `test_muestreo_pantalla.py::test_la_tarjeta_de_cada_caso_presenta_los_valores_de_la_tabla_40`). En el cierre, `test_sampling.py::test_la_correccion_aplicada_queda_dicha_en_el_convenio` distingue M-2 de M-1, que la revisión vio que no distinguía. | — |
| RF-MUE-08 | Cumplido (prueba e inspección) | p = 0.5 por defecto con su nota (`core/sampling.py:63-64, 116-124`). `test_sampling.py:263, 271`; `test_rutas_muestreo.py:114`. | — |
| RF-MUE-09 | **Cumplido** (antes parcial) | WP2: el formulario del CU-07 (parámetro, confianza, margen, p o s, N y cálculo inverso) y su tarjeta, sin datos ni sesión. `test_formulario_muestreo.py::test_el_modulo_ofrece_su_formulario_sin_datos_ni_sesion`; `test_rutas_muestreo_pantalla.py::test_los_cuatro_casos_de_la_tabla_40_anaden_su_tarjeta_sin_datos_ni_sesion`, `::test_el_calculo_inverso_da_el_margen_alcanzable_de_la_tabla_40`; `test_muestreo_pantalla.py::test_los_cinco_casos_dan_la_misma_peticion_que_la_interfaz_de_programacion`. | — |

### 4.2.8 Explicación del cálculo

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-EXP-01 | **Cumplido** (antes parcial) | Muestreo con acceso a su explicación (WP2: `test_rutas_muestreo_pantalla.py::test_cada_resultado_abre_la_explicacion_del_calculo`) y prueba de ruta del acceso que sigue a una tabla (WP4: `test_rutas_lienzo.py::test_el_acceso_que_sigue_a_una_tabla_de_frecuencias_abre_su_explicacion_con_su_resultado`). | — |
| RF-EXP-02 | **Cumplido** (antes parcial) | WP4 (`0630b18`, `6a1ad12`): «Resultado» en el panel de las tablas y de los datos de los gráficos, y sustitución con los recuentos de cada clase. `test_lienzo.py::test_el_resultado_de_una_tabla_por_valores_son_sus_frecuencias`, `::test_el_panel_de_los_datos_de_un_grafico_tiene_su_resultado`; `test_frequency.py::test_la_sustitucion_de_una_tabla_por_valores_lleva_sus_recuentos`, `::test_si_las_clases_de_la_regla_no_cubren_el_maximo_se_dice_cuantas_son_y_por_que`. Panel del muestreo (WP2): `test_muestreo_pantalla.py::test_la_explicacion_es_la_del_servicio_con_el_nombre_del_catalogo`. Visto en el navegador. | — |
| RF-EXP-03 | Cumplido (inspección) | Valores usados, abreviados solo por encima de 20, con nota (`core/explain.py:128-182`). `test_explicabilidad.py:288-300`; `test_rutas_lienzo.py:652`. | — |
| RF-EXP-04 | Cumplido | `core/position.py:179-217, 288-339`. `test_rutas_lienzo.py:639, 679`; `test_lienzo.py:612-632`. | — |

### 4.2.9 Exportación de resultados

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-OUT-01 | Cumplido | `app/services/export_pdf.py:169-205, 362-433`. `test_exportacion.py:265, 276, 287, 292, 317`; `test_rutas_exportacion.py:267`. | — |
| RF-OUT-02 | Cumplido | `app/services/export_xlsx.py:93-220`. `test_exportacion.py:415, 425, 459`; `test_rutas_exportacion.py:298`. | — |
| RF-OUT-03 | Cumplido | `fragmentos/figura.html:38-43`; `app/api/exports.py:96-107`. `test_rutas_exportacion.py:228, 367`. | — |
| RF-OUT-04 | **Cumplido** (antes parcial) | Decisión 11, WP4 (`87c35c6`): el identificador de un gráfico es la huella de su contenido y va en PNG, SVG, PDF y XLSX. `test_graficos.py::test_el_identificador_de_un_grafico_es_la_huella_de_lo_que_se_pide`; `test_exportacion.py::test_un_documento_solo_con_graficos_lleva_el_identificador_de_cada_uno`; `test_rutas_exportacion.py::test_la_misma_peticion_de_un_grafico_da_el_mismo_identificador_y_otra_no`, `::test_un_pdf_y_un_libro_solo_con_graficos_llevan_el_identificador_de_cada_uno`. | — |
| RF-OUT-05 | **Cumplido** (antes parcial) | WP4 (`412833c`): hoja «Datos» con lo que muestra la rejilla, sin «Valor exacto», y cifra a cifra con 1 y 5 decimales. `test_rutas_exportacion.py::test_con_1_y_con_5_decimales_cada_cifra_exportada_es_la_de_la_tarjeta`, `::test_la_hoja_de_datos_lleva_el_numero_que_muestra_la_rejilla_con_punto`; `test_exportacion.py::test_la_hoja_de_datos_escribe_lo_que_muestra_la_rejilla_con_los_numeros_como_numeros`. Muestreo por la API (WP2): `test_rutas_muestreo_pantalla.py::test_en_la_api_un_muestreo_se_presenta_con_sus_decimales_y_no_con_los_del_anterior`. | — |

### 4.2.10 Tutorial y ayuda

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-TUT-01 | Cumplido | `app/resources/recorrido.py` (6 pasos). `test_tutorial.py:139`; `test_rutas_tutorial.py:59, 118`. | — |
| RF-TUT-02 | Cumplido | Estado en cookie (`app/services/tutorial.py:285-315`). `test_rutas_tutorial.py:81, 98, 59`. | — |
| RF-TUT-03 | **Cumplido** (antes parcial) | Decisión 10, WP6 (`c9ff74b`) y cierre (`29cfc7b`): 71 entradas, las 31 del Anexo D y 40 de la interfaz, con el módulo de muestreo. `tests/unit/test_glosario_interfaz.py::test_cada_termino_que_nombra_la_interfaz_tiene_su_entrada` cruza las etiquetas con el glosario; `test_rutas_tutorial.py::test_el_glosario_lista_los_terminos_del_anexo_d_y_los_de_la_interfaz`, `::test_cada_entrada_lleva_lo_que_pide_la_especificacion`. Visto en el navegador. | — |
| RF-TUT-06 | **Cumplido** (antes parcial) | WP6 (`3e2ff57`, `fe1874c`): `test_rutas_tutorial.py::test_el_tutorial_se_abre_desde_las_otras_paginas_con_el_recorrido_empezado`, `::test_abrir_el_recorrido_con_tarjetas_en_el_lienzo_no_toca_el_lienzo`, `::test_el_recorrido_abierto_desde_otra_pagina_no_pisa_los_datos`. | — |

### 4.2.11 Sesiones, cuentas y persistencia

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-SES-01 | **Cumplido** (antes parcial) | El muestreo se usa desde la pantalla sin cuenta ni sesión (WP2): `test_rutas_muestreo_pantalla.py::test_los_cuatro_casos_de_la_tabla_40_anaden_su_tarjeta_sin_datos_ni_sesion`, `::test_las_tarjetas_de_muestreo_se_exportan_con_lo_que_muestran_sin_datos`. | — |
| RF-SES-02 | Cumplido | Caducidad = modificación + 24 h e índice TTL. `test_persistencia.py:121, 167, 312`; `test_rutas_conjuntos.py:131, 230`; `test_persistencia_analisis.py:194`. | — |
| RF-SES-03 | **Cumplido** (antes parcial) | WP6 (`4f3ba8c`): con el registro desactivado el aviso dice que se conserva exportando. `test_pantalla.py::test_sin_registro_el_aviso_dice_que_el_trabajo_caduca_y_que_se_conserva_exportandolo`, `::test_con_registro_el_aviso_invita_a_entrar_para_conservar_el_trabajo`. | — |
| RF-SES-08 | Cumplido | `test_rutas_cuenta.py:345` (tres acciones y nada en MongoDB), `:658`; sin cuenta, `test_rutas_rejilla.py:633`. | — |
| RF-SES-09 | Cumplido (inspección) | `app/repositories/documents.py:252-270` (`extra="forbid"`); sesión anónima con HMAC; registros sin IP ni correo. `test_documentos.py:125`. | — |
| RF-SES-10 | Cumplido | Todas las lecturas filtran por propietario. `test_rutas_conjuntos.py:167`; `test_rutas_calculo.py:212`; `test_rutas_rejilla.py:289`; `test_rutas_cuenta.py:303`; `test_rutas_admin.py:186, 200`. | — |

### 4.2.12 Prueba de normalidad (ERS v1.8)

Pedida por el solicitante en la reunión de avance del 30 de septiembre de 2026 (errata E-24). Las
pruebas citadas son las del repositorio a 3 de octubre de 2026.

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-NOR-01 | Cumplido | Tipo de cálculo propio en la zona C y tarjeta por variable: `test_rutas_lienzo.py::test_la_prueba_de_normalidad_anade_su_tarjeta_con_lo_que_da_la_interfaz`; `POST /api/v1/normality`: `test_rutas_normalidad.py::test_la_prueba_lee_los_datos_guardados_y_da_los_valores_del_anexo_b9`. | — |
| RF-NOR-02 | Cumplido | Las tres pruebas, siempre ofrecidas: `test_seleccion.py::test_con_una_metrica_se_ofrecen_las_tres_pruebas_y_cuales_recomienda_el_acta`. Sus valores, los de R a 10⁻¹² (`test_normalidad.py::test_el_estadistico_y_el_valor_p_son_los_del_anexo_b9`) y a 10⁻¹⁰ en los 500 conjuntos del nivel 2 ([`validacion-numerica.md`](validacion-numerica.md)). | — |
| RF-NOR-03 | Cumplido | `test_normalidad.py::test_la_recomendacion_por_tamano_es_la_del_acta`, `::test_una_prueba_fuera_de_su_recomendacion_se_calcula_y_lo_advierte`; en la zona D, `test_seleccion.py::test_con_variables_de_distinto_n_la_nota_dice_para_cuales_se_recomienda` y `test_rutas_seleccion.py::test_en_normalidad_una_metrica_ofrece_las_tres_pruebas_con_su_recomendacion`. | — |
| RF-NOR-04 | Cumplido | `test_normalidad.py::test_cada_prueba_da_tambien_n_la_media_y_la_desviacion_tipica`, `::test_la_conclusion_dice_lo_que_permite_decir_la_prueba`; `test_servicio_normalidad.py::test_un_valor_p_que_con_los_decimales_se_leeria_cero_va_en_notacion_cientifica`; la Tabla 45 por la interfaz, `test_anexo_b_api.py::test_b9_pruebas_de_normalidad_tabla_45`. | — |
| RF-NOR-05 | Cumplido | `test_normalidad.py::test_fuera_de_su_dominio_la_prueba_no_es_calculable_y_dice_por_que`, `::test_sin_variacion_no_hay_prueba`; solo métricas, `test_compatibilidad.py::test_las_pruebas_de_normalidad_solo_admiten_la_escala_metrica` y `test_rutas_seleccion.py::test_en_normalidad_una_nominal_no_ofrece_pruebas_y_su_consulta_explica_el_motivo`. | — |
| RF-NOR-06 | Cumplido | Escenarios de las tres pruebas en `test_explicabilidad.py`; en la tarjeta, `test_lienzo_normalidad.py::test_cada_prueba_tiene_su_explicacion_con_la_conclusion_como_resultado`; en el PDF, `test_exportacion_normalidad.py::test_las_explicaciones_de_las_pruebas_y_del_grafico_q_q_solo_van_si_se_piden`. | — |

### 4.3 Usabilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-USA-01 | Parcial | El flujo se recorre por las rutas (`test_rutas_lienzo.py::test_criterio_de_cierre_las_tarjetas_conviven_y_sus_valores_son_los_de_la_tabla_36`, `::test_el_histograma_de_puntaje_del_lienzo_usa_los_cinco_intervalos_de_la_tabla_38`) y en el navegador (D1). La prueba con usuarios está preparada en `informes/prueba-usuarios/`, con un piloto. **Sigue parcial tras la tanda del 17 de septiembre**, y por lo mismo: nada de lo integrado la sustituye. El rediseño, que reordena la pantalla en una barra de pasos Datos → Análisis → Resultados, debería ayudar a que el flujo básico se complete en menos de tres minutos, pero eso lo dicen las cinco personas, no el repositorio. | Hacer la prueba con cinco personas de las tres clases de la Tabla 8 y rellenar la hoja de registro, **sobre la interfaz rediseñada**, revisando antes el material por si nombra algo que ya no está donde estaba. Es también el criterio 7, y la hace el responsable del proyecto. |
| RNF-USA-03 | **Cumplido** (antes parcial) | WP6 (`c35157f`): borrar un análisis guardado pide confirmación y dice qué se pierde. `test_rutas_cuenta.py::test_eliminar_un_analisis_guardado_pide_confirmacion_y_sin_ella_no_lo_borra`, `::test_al_confirmar_se_elimina_el_analisis_guardado`. Cerrar una tarjeta del lienzo no se confirma porque no destruye nada: el análisis se vuelve a obtener con «Calcular» sobre los mismos datos. | — |
| RNF-USA-07 | **Cumplido** (antes parcial) | WP5: página 404 en español y mensajes con causa y acción (`test_pantalla.py::test_una_direccion_que_no_existe_abre_una_pagina_en_espanol_con_el_camino_de_vuelta`). WP3: los 502, 503 y 504 del proxy en español, en HTML para la pantalla y con el cuerpo común para `/api/` y `/fragmentos/` (`test_proxy_en_contenedor.py::test_con_la_aplicacion_parada_la_pantalla_recibe_una_pagina_en_espanol`, `::test_con_la_aplicacion_parada_la_api_y_los_fragmentos_reciben_el_error_comun`, `::test_lo_mismo_por_http2_que_es_lo_que_usan_los_navegadores`, con el Nginx real). | — |

### 4.4 Rendimiento

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-REN-01 | Cumplido (medición) | `python tasks.py rendimiento`; umbrales de la Tabla 21 fijados por `test_rendimiento.py:143-154`. `informes/rendimiento.json`, medido de nuevo el 17 de septiembre sobre la versión entregada (imagen 1.0.0 sin caché): 20 usuarios en sesión, 0 errores, las 8 operaciones dentro del p95 y del máximo, medidas en el proxy ([`rendimiento.md`](rendimiento.md)). | — (el modelo de carga es una decisión anotada: véase la decisión 3) |
| RNF-REN-02 | **Cumplido** (antes parcial) | Decisión 2: 100 000 × 50 por importación (medido); en JSON rige el límite de 10 MB, y la negativa lo dice con el tamaño y cómo cargar un conjunto grande (WP5 `2f866d9`: `test_importacion_archivos.py::test_la_negativa_general_indica_limite_tamano_y_como_cargar_un_conjunto_grande`, `::test_sin_tamano_la_negativa_general_indica_el_limite_y_como_cargar_un_conjunto_grande`; WP3 `d15c1e7` para lo enviado desde la pantalla). | — |
| RNF-REN-03 | Cumplido (inspección y prueba) | `CE_MAX_MB_ARCHIVO` en la aplicación y en el proxy. `test_despliegue.py:310-374`; `test_importacion_archivos.py:404-420, 538-547`. | — |
| RNF-REN-04 | Cumplido | Negativas con límite y valor; presupuesto de memoria. `test_importacion_archivos.py:380-420, 521-629`; `test_rutas_conjuntos.py:212-224`; `informes/robustez.json` (sin OOM, sin reinicios, sin errores). | — |

### 4.5 Base de datos lógica

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-BDD-01 | Cumplido | Índice TTL sobre `expiraEn` (`app/repositories/collections.py:60-71`). `test_persistencia.py:120-127, 166-186`. | — |
| RNF-BDD-02 | Cumplido (inspección) | Ninguna consulta fuera de `app/repositories/`; núcleo aislado. `test_core_isolation.py:103-114, 182-191`. | — |
| RNF-BDD-05 | **Cumplido** (antes parcial) | WP3: MongoDB con `--auth` y el usuario de la aplicación creado al arrancar. `tests/integration/test_mongo_con_autenticacion.py::test_sin_credenciales_no_se_puede_leer_ni_escribir`, `::test_con_las_credenciales_de_la_aplicacion_se_lee_y_se_escribe`, `::test_el_usuario_de_la_aplicacion_no_administra_la_base`, `::test_un_volumen_creado_sin_autenticacion_queda_protegido_al_arrancar`, `::test_sin_autenticacion_en_la_orden_el_arranque_no_levanta_la_base`. | — |

### 4.7.1 Fiabilidad y disponibilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-FIA-02 | **Cumplido** (antes parcial) | WP3: la comprobación de cada servicio es también su vigilante, que en producción termina el proceso tras los fallos seguidos y Docker lo reinicia. `tests/integration/test_vigilante_en_contenedor.py::test_tras_los_fallos_seguidos_termina_el_proceso_principal`, `::test_si_el_proceso_principal_no_acaba_el_siguiente_fallo_mata_a_los_demas`; `test_proxy_en_contenedor.py::test_la_comprobacion_del_proxy_falla_si_la_aplicacion_no_responde`; `tests/unit/test_vigilante.py`. En vivo (WP3): con MongoDB parado, la aplicación pasa a `unhealthy` a los 83 s y se reinicia a los 122 s. | — |
| RNF-FIA-03 | Cumplido | Cada medida por separado; la que falla vuelve señalada. `test_servicio_analisis.py:102-132`; `test_rutas_lienzo.py:465-486, 856-879`. | — |
| RNF-FIA-04 | Cumplido | JSON por líneas con `request_id`, sin datos del usuario. `test_registro.py:42-103`; `test_aplicacion.py:356-422`; `test_despliegue.py:544-573`. | — (`copias` y el arranque escriben texto plano, sin datos) |

### 4.7.2 Seguridad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-SEG-01 | Parcial | Los cinco controles que fallaban, corregidos en WP1 (`42b64a9`), y la matriz control a control en [`asvs-nivel-1.md`](asvs-nivel-1.md): 125 controles de nivel 1, con 79 que cumplen, 19 corregidos en el E-28, 25 que no aplican y ninguna salvedad. Pruebas en `test_seguridad_asvs.py`, `test_seguridad_cuentas.py` y `test_rutas_admin.py`, entre ellas `test_seguridad_asvs.py::test_una_peticion_de_un_subdominio_hermano_se_rechaza` y `test_rutas_admin.py::test_la_administracion_queda_ligada_a_la_cuenta_que_la_abrio`. | Dos comprobaciones que no se pueden hacer desde el repositorio: V2.7.4, que el correo de la Universidad entrega cifrado hasta el buzón, y V10.3.3, que el nombre del servicio no apunta a nada abandonado en el DNS de uazuay.edu.ec. Las hace quien opera el correo y el DNS al publicar el servicio. |
| RNF-SEG-02 | Cumplido | Modelos pydantic con `extra="forbid"` en todas las rutas. `test_contratos.py:406, 446, 473, 781`; `test_pantalla.py:764`. | — |
| RNF-SEG-03 | Cumplido | Directorio temporal propio borrado en la misma petición. `test_importacion_archivos.py:819, 961, 1054, 1098`. | — |
| RNF-SEG-04 | Cumplido | Filtros tipados y documentos estrictos. `test_persistencia.py:215, 225`; `test_documentos.py:109`; `test_sesiones.py:78`. | — |
| RNF-SEG-05 | **Cumplido** (antes parcial) | Decisión 4, WP1: las cookies de cuenta y de administración llevan un aleatorio de 256 bits, y las claves débiles o de ejemplo se rechazan al arrancar. `test_sesiones.py::test_la_cookie_lleva_un_aleatorio_de_256_bits`, `::test_alterar_el_aleatorio_invalida_la_cookie`; `test_configuracion.py::test_una_clave_de_ejemplo_se_rechaza_al_arrancar`, `::test_una_clave_de_menos_de_32_caracteres_se_rechaza`, `::test_una_clave_poco_variada_se_rechaza`. | — |
| RNF-SEG-06 | Cumplido | Errores sin traza, sin versiones y sin cabecera de servidor. `test_aplicacion.py:207, 270, 305, 341`; `test_despliegue.py:478`. | — |

### 4.7.3 Privacidad y protección de datos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-PRI-01 | Cumplido (inspección) | Solo correo y fecha de alta; registros sin datos. `test_documentos.py:125`; `test_despliegue.py:545`; `test_aplicacion.py:356`; `test_correo.py:187`. | — |
| RNF-PRI-02 | Cumplido | TTL en conjuntos y análisis; las copias excluyen lo que caduca. `test_persistencia.py:139, 167, 651`. | — |
| RNF-PRI-03 | **Cumplido** (antes parcial) | Decisión 16 (WP6 `c35157f` y copia de lo guardado `92bc3ea`): una cuenta conserva lo guardado con una copia de sus datos, y lo demás caduca a las 24 horas; el aviso lo dice punto por punto. `test_endurecimiento.py::test_el_aviso_dice_lo_que_se_conserva_de_una_cuenta_y_lo_que_caduca`; `test_rutas_cuenta.py::test_guardar_un_analisis_conserva_una_copia_de_sus_datos_y_lo_demas_sigue_caducando`, `::test_en_una_cuenta_caduca_lo_que_no_se_guarda`, `::test_al_entrar_el_trabajo_anonimo_pasa_a_la_cuenta_con_su_caducidad`. **Hubo una diferencia con la ERS v1.4, a favor de la aplicación, ya corregida:** el requisito enumeraba lo que conserva una cuenta —«los análisis guardados con nombre (CU-11) y una copia de los datos con que se calculó cada uno»— y no nombraba los **conjuntos de datos guardados con nombre propio**, que WP-B añadió (RF-SES-05) y que la aplicación conserva también. El aviso de la pantalla sí los nombra, y una prueba lo exige (`test_endurecimiento.py::test_el_aviso_dice_desde_donde_se_ven_y_se_borran_los_conjuntos_guardados`). El responsable lo decidió el 17 de septiembre de 2026 y la **ERS v1.5** lo recoge en la errata **E-20**: ya no queda diferencia. | — |
| RNF-PRI-04 | **Cumplido** (antes parcial) | WP6: la descarga trae todo lo que se conserva, guardado o no, también de una sesión anónima. `test_rutas_cuenta.py::test_la_descarga_trae_tambien_lo_que_no_se_ha_guardado`, `::test_una_sesion_anonima_con_datos_se_lleva_sus_conjuntos_y_sus_analisis`, `::test_criterio_de_cierre_el_titular_se_lleva_todos_sus_datos`. | — |
| RNF-PRI-05 | Cumplido (inspección) | CSP propia; nada de terceros; Chromium sin red. `test_pantalla.py:378`; `test_endurecimiento.py:103`; `test_despliegue.py:289, 668`; `test_imagenes_graficos.py:114`. **Sigue cumpliéndose tras el rediseño:** la letra Atkinson Hyperlegible se sirve desde la propia aplicación, en `app/static/fuentes/`, con su licencia OFL al lado, y no desde ningún servicio de terceros. | — |
| RNF-PRI-06 | Cumplido (inspección) | Sin agregados entre usuarios; la administración no lee datos. `test_rutas_admin.py:186, 200`. | — |

### 4.7.4 Mantenibilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-MAN-01 | **Cumplido** | WP6 (`279290b`): `core/` se mide solo con `tests/unit`, y líneas y ramas se exigen por separado al 90 %. `tests/unit/test_tareas.py::test_el_nucleo_se_mide_solo_con_las_pruebas_unitarias`, `::test_lineas_y_ramas_del_nucleo_se_exigen_por_separado`. **Medida del 17 de septiembre, sobre `d63a47a`: 99,92 % de líneas y 99,41 % de ramas**, con 2822 pruebas unitarias. Deja de ser el 100 % de líneas del cierre —el código del motor 1.1.0 trajo tres puntos sin cubrir—, pero sigue muy por encima del 90 % que exige la ERS. | — · Conviene cubrir esos tres puntos o dejar dicho por qué no ([`cierre-e30.md`](cierre-e30.md), criterio 4) |
| RNF-MAN-04 | **Cumplido** (antes parcial) | WP6 (`b81ce4b`): las funciones de cálculo del núcleo citan la referencia de su fórmula. `tests/unit/test_referencias_nucleo.py::test_cada_funcion_de_calculo_cita_la_referencia_de_su_formula`, `::test_el_criterio_recoge_las_funciones_senaladas_en_la_revision`. | — |
| RNF-MAN-05 | Cumplido (inspección) | `ENGINE_VERSION` con la regla escrita (`core/version.py`). `test_version.py:21`. **Ejercido el 17 de septiembre:** la asimetría y la curtosis llevaron el motor de **1.0.0 a 1.1.0**, incremento menor porque ninguna medida existente cambia de valor —lo que cambia es lo que se ofrece, no lo que se calcula—, y la batería de validación se repitió entera. Un análisis guardado con la 1.0.0 lo avisa y se puede recalcular (RF-SES-07). | — |

### 4.7.5 Portabilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-POR-01 | **Cumplido** (antes parcial) | Todo con valor por defecto; claves, contraseña de MongoDB y certificado generados al arrancar (WP3). `test_despliegue_resuelto.py::test_el_despliegue_base_se_resuelve_sin_ningun_archivo_env`, `::test_la_configuracion_de_la_aplicacion_esta_completa`; `test_mongo_con_autenticacion.py::test_sin_contrasena_en_el_entorno_se_genera_al_azar_en_su_volumen`. **Demostración** del 16 y 17 de septiembre, en la máquina de desarrollo y sin caché, como eligió el responsable ([`despliegue-limpio.md`](despliegue-limpio.md)): imagen 1.0.0 construida desde una exportación de `master`; `docker compose up -d --build` sobre volúmenes nuevos, sin `.env`, sanos a los 21 s; 7 comprobaciones de `comprobar_despliegue.py` (301 a HTTPS, TLS, cabeceras, `/api/v1/health`), 11 comprobaciones funcionales a través del proxy y un reinicio que conserva claves y datos. | Ver la pantalla en un navegador contra el proxy: en esta máquina, el antivirus bloquea el certificado propio. |
| RNF-POR-02 | **Cumplido** (antes parcial) | WP3: `CE_HOST`, `CE_PUERTO` y `CE_ENTORNO` deciden la dirección, el puerto, la recarga y el reinicio; el proxy toma el puerto de `CE_PUERTO`. `tests/integration/test_arranque_de_la_aplicacion.py::test_la_aplicacion_arranca_en_la_direccion_y_el_puerto_de_sus_variables`, `::test_solo_en_desarrollo_la_aplicacion_se_recarga_al_cambiar_el_codigo`; `test_proxy_en_contenedor.py` con la aplicación en el puerto 8123. | — |
| RNF-POR-04 | **Cumplido** (antes parcial) | Solo volúmenes con nombre o rutas relativas; todo dentro de la imagen. `test_despliegue.py::test_ningun_servicio_depende_de_una_ruta_del_anfitrion`, `::test_el_proxy_habla_con_la_aplicacion_por_su_nombre_de_servicio`. **Demostración** con el despliegue de RNF-POR-01: desde una carpeta temporal fuera del repositorio, con volúmenes con nombre y sin ningún servicio fuera de los contenedores ([`despliegue-limpio.md`](despliegue-limpio.md)). | — |

### 4.7.7 Internacionalización y formato numérico

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-I18N-02 | **Cumplido** (antes parcial) | WP4 (`412833c`): la hoja «Datos» escribe números con punto, y las figuras solo dibujan punto decimal. `test_rutas_exportacion.py::test_la_hoja_de_datos_lleva_el_numero_que_muestra_la_rejilla_con_punto`; `test_imagenes_graficos.py::test_las_cifras_que_dibuja_una_figura_llevan_punto_decimal_y_ninguna_coma`. | — |
| RNF-I18N-03 | Cumplido | Coma y punto en la entrada, en la rejilla, la importación, los convenios y la selección. `test_tipificacion.py:371`; `test_importacion.py:163, 199`; `test_seleccion.py:253`; `test_pantalla.py:731`; `test_rutas_conjuntos.py:184`. | — |

## Demostración en el navegador de la importación en pantalla

16 de septiembre de 2026. La aplicación se ejecutó con uvicorn sobre un MongoDB efímero. El
diálogo de archivos del sistema operativo no se puede manejar desde el navegador automatizado:
el archivo se asignó al campo y se disparó `change`, que es lo que hace el navegador al elegirlo.

1. **Primera vista previa.** Se eligió un CSV con punto y coma, coma decimal y tres columnas: 24
   filas, 3 variables y las 20 primeras filas. Se detectaron el punto y coma, UTF-8 y la coma
   decimal («62,5» se lee 62.5). La primera fila trae los nombres, y cada columna muestra su escala
   inferida y sus recuentos (Satisfacción: 2 ausentes).
2. **Declarar la ordinal.** Satisfacción se declaró ordinal. Apareció su orden por aparición (Alta,
   Media, Muy alta, Baja, Muy baja) y se colocó con ↑ de menor a mayor. Cada movimiento envió solo
   `posicion`, `columna`, `categoria`, `mover` y `desplazamiento`, sin el archivo.
3. **Importar.** Se pulsó «Importar». El envío llevó el archivo, las correcciones y el orden, y no
   los campos internos del orden. La rejilla quedó cargada, el panel cerrado, el campo de archivo
   vacío y el mensaje «Importado «notas-curso». Filas de datos: 24. Variables: 3.». Por la API:
   origen csv, 24 filas, caducidad a las 24 h, y Satisfacción ordinal declarada con su orden, 22
   válidos y 2 ausentes.
4. **Separador ambiguo sobre datos existentes.** Un CSV con «1,550» pidió elegir el separador y
   avisó de que sustituye los datos de la rejilla. Pulsar «Importar» sin elegir no creó nada y lo
   dijo. Con «Coma», «1,550» pasó a 1.55; con «Punto», a 1550. Al importar, el conjunto anterior
   devolvió 404.
5. **Archivo dañado.** Un CSV con una comilla sin cerrar dio «No se ha podido importar
   «danado.csv»» y «El archivo no se puede leer a partir de la fila 5: revise sus comillas y
   separadores.». Los datos de la rejilla quedaron intactos, y «Cerrar» cerró el panel.
6. **Teclado y anchura.** Con el tabulador, el foco llega al campo de archivo y se ve en el botón
   (contorno de 3 px). Al corregir un desplegable, el foco se queda en él. A 360 px la página no se
   desplaza en horizontal y la tabla de la vista previa se desplaza dentro de su marco.

La demostración sacó a la luz tres defectos de presentación, corregidos antes del commit: el foco se
perdía tras un «Importar» con algo pendiente, «Sí» y «No» no tenían identificador con el que
devolverles el foco, y los avisos partían su signo de su texto.

## Fase de corrección (16 de septiembre de 2026)

El 16 de septiembre se decidió corregir todo lo pendiente y resolver las 16 cuestiones abiertas con
el criterio propuesto ([`decisiones-e28.md`](decisiones-e28.md)). Se hizo en paquetes, en ramas
aparte, integrados en `master` uno a uno con las baterías completas en verde tras cada integración.
Las filas de los 39 requisitos parciales de arriba ya dicen cómo quedó cada uno, con sus pruebas.

| Paquete | Qué corrige | Commits |
|---|---|---|
| WP1 · Seguridad | CSRF por `Sec-Fetch-Site`/`Origin`, salir con `Secure` y en toda la pantalla, `Content-Disposition` en la API, aleatorio de 256 bits en las cookies de cuenta y administración, claves débiles rechazadas, administración con doble factor; matriz ASVS 4.0.3 de nivel 1 (RNF-SEG-01, RNF-SEG-05; decisiones 4 y 12) | `42b64a9`, `1fd7f85` |
| WP2 · Muestreo en pantalla | Formulario y tarjeta del CU-07, con su explicación y exportación; recuentos de los identificadores (RF-MUE-02, -04, -06, -09, RF-EXP-01, RF-SES-01, RF-TIP-07) | `ad598cc`, `c3eba2d` |
| WP3 · Despliegue | MongoDB con autenticación, vigilantes que reinician un servicio enfermo, errores del proxy en español, `CE_HOST`/`CE_PUERTO`/`CE_ENTORNO`, comprobación en vivo de TLS (RNF-BDD-05, RNF-FIA-02, RNF-USA-07, RNF-POR-02, RF-COM-01) | `04818e1`, `5ee4881`, `f91d8af`, `d15c1e7`, `abcf403` |
| WP4 · Exportación, frecuencias y explicación | Convenio e identificador en PNG y SVG, cifras exportadas iguales a la pantalla, columnas y nota de cierre de las tablas, «Resultado» en su panel, Freedman-Diaconis con el cuantil vigente (motor **1.0.0**), gráfico sin valores sin tarjeta (RF-CAL-05, RF-OUT-04, RF-OUT-05, RF-FRE-01, RF-FRE-03, RF-FRE-05, RF-EXP-02, RNF-I18N-02; decisiones 6, 7, 11 y 14) | `6d073e2`, `6a1ad12`, `0630b18`, `87c35c6`, `412833c`, `d880bbd`, `21bd384` |
| WP5 · Mensajes de error | Causa y acción en todo error, 404 localizados y en HTML, mensajes de la rejilla por estado, separador decimal por columna, negativa de un envío grande que sugiere importar (RF-IUS-07, RF-API-03, RF-IMP-05, RNF-REN-02; decisiones 1 y 2) | `3afa3a5`, `2f866d9`, `3cceb5d`, `5577eec`, `45d5bd3`, `7ab2a31`, `c9150b4`, `4fc1557` |
| WP6 · Glosario, tutorial y cuentas | Glosario con los términos de la interfaz, tutorial desde las otras páginas, aviso de caducidad sin registro, conservación de las cuentas, descarga completa, confirmación al borrar un análisis guardado, referencias del núcleo, cobertura como pide la ERS (RF-TUT-03, RF-TUT-06, RF-SES-03, RNF-USA-03, RNF-PRI-03, RNF-PRI-04, RNF-MAN-01, RNF-MAN-04; decisiones 10 y 16) | `b81ce4b`, `279290b`, `4f3ba8c`, `3e2ff57`, `c35157f`, `c9ff74b`, `4876a4a` |
| Lo guardado, con copia de sus datos | Vaciar la rejilla, cargar un ejemplo o importar otro archivo borraba los análisis guardados, y editarla cambiaba los datos con que se restauraban (CU-11, decisión 16) | `92bc3ea` |
| Salvedades S-1 y S-2 de ASVS | El testigo del enlace en el fragmento y enviado por `POST`; la zona D por `POST`; el correo y el formulario dicen que el enlace solo vale en ese navegador (V2.2.2, V8.3.1) | `51554dd`, `d0c1828` |
| Errores fuera de la rejilla | Un aviso con causa y acción para lo que no se pintaba: 502, 504 o red caída en el lienzo, las variables, el muestreo o la cuenta; avisos de la cuenta con 403, 404 y 409 (RF-IUS-07) | `c15ddc9` |
| Glosario del muestreo | «Proporción» y «Tamaño de la población», y la lista de la administración por orden alfabético (RF-TUT-03) | `29cfc7b` |
| Lector de PDF de las pruebas | Tomaba el final de cada flujo con una expresión y perdía a veces el último byte: un fallo intermitente de la batería, no de la aplicación | `3e7ba50` |
| Cierre de esta revisión | Solo cifrados fuertes en TLS 1.2 (ASVS V9.1.2), la prueba de la corrección por población finita que no distinguía (RF-MUE-06) y esta puesta al día | el commit de este informe |

**Baterías al cerrar la fase de corrección** (master `d0c1828`): 2875 pruebas sin servicios, 108 de
validación numérica («los tres niveles pasan», motor 1.0.0) y 452 de integración, todas en verde;
`ruff` y `mypy` limpios. En el cierre, las 19 pruebas del proxy en contenedor y las 157 de
`test_sampling.py`. Cobertura sobre `d0c1828`: el núcleo, solo con las pruebas unitarias, al 100,00 %
de líneas y al 99,80 % de ramas; el resto, con todas las pruebas salvo la validación, al 96,23 %.

**Baterías del 17 de septiembre**, repetidas enteras por la tarde con el código de la entrega, el
motor **1.1.0** y todo lo integrado después: **3490** pruebas sin servicios (71,82 s), **523** de
integración (9 min) y **123** de validación numérica (28,95 s), todas en verde; `ruff check`, `ruff format --check` y `mypy` sin un
solo aviso («no issues found in 207 source files»). Cobertura vuelta a medir: el núcleo, solo con las
pruebas unitarias (2823), al **99,92 % de líneas y 99,41 % de ramas**; el resto, con todas las
pruebas salvo la validación (4002), al **96,20 %**. Las dos siguen por encima de lo que exigen
RNF-MAN-01 y RNF-MAN-02, pero el núcleo deja de estar al 100 % de líneas: el detalle, en
[`cierre-e30.md`](cierre-e30.md), criterio 4.

### Demostraciones de la fase de corrección

Hechas en el navegador del panel de la aplicación, con uvicorn sobre un MongoDB efímero, y descritas
paso a paso en [`demostraciones-e28.md`](demostraciones-e28.md). No se escribió en el navegador ninguna credencial: la clave de
administración queda para las pruebas automáticas o para el responsable.

1. **Pegado desde el portapapeles** (RF-DAT-04), 16-sep, `7d1ec0d`: bloque con encabezado, sin él y
   sobre datos con confirmación, por el manejador real de `rejilla.js`.
2. **Enlace de acceso con el testigo en el fragmento** (S-1, S-2), 16-sep: el correo trae
   `…/cuenta/verificar#testigo=…`, la página lo envía por `POST` y abre la sesión, la dirección queda sin
   fragmento y repetir el enlace dice que ya no es válido.
3. **Avisos de error fuera de la rejilla** (RF-IUS-07), 16-sep: con el servidor parado, «Calcular» muestra
   el aviso de falta de conexión; un 502 del lienzo, el suyo; un 422 con cuerpo JSON, el mensaje de la
   aplicación; al volver el servidor, una operación correcta lo oculta.
4. **D2, documentación navegable** (RF-API-01, ASVS V14.4.2), 16-sep: Swagger UI con 12 operaciones en 7
   etiquetas y «Try it out» del M-1 con 200, `Content-Disposition` y n = 385.
5. **Administración con dos factores** (ASVS V4.3.1), 16-sep: sin cuenta, `/admin` explica los dos
   factores; con la cuenta de `CE_ADMIN_CORREO`, pide la clave.
6. **Salir** (ASVS V3.3.1, V8.2.3), 16-sep: con datos en la rejilla, «Salir» recarga la pantalla como
   sesión anónima y sin la rejilla de la cuenta, y `/cuenta` responde 403.
7. **D1, flujo principal sin recargar** (RF-IUS-01), 16-sep: cargar el Anexo B.1, declarar Facultad
   ordinal, elegir Facultad y «Mediana», «Calcular» y abrir «Cómo se calculó», con una sola navegación.
8. **Tablas y explicación de WP4, y zona D por `POST`**, 16-sep, motor 1.0.0: tabla por intervalos con
   «Intervalo», marca de clase y la nota de cierre; su panel con «Resultado: 5 clases de amplitud 15 desde
   30, con 24 casos»; tabla de Facultad con «Categoría», sin marca ni nota, y sustitución con los recuentos
   de cada clase; un GET a `/fragmentos/variables` responde 405.

WP3 demostró además, sobre un despliegue completo con compose (proyecto aparte, puertos 18080 y 18443):
MongoDB que rechaza a quien no se autentica, `comprobar_despliegue.py` con 7 comprobaciones correctas,
las páginas de error del proxy en español con la aplicación parada, y el reinicio de la aplicación y
de las copias a los 122 s de parar MongoDB.

### Lo que queda

- **RNF-USA-01 y criterio 7:** la prueba con cinco personas, preparada en `informes/prueba-usuarios/`,
  ahora sobre la interfaz rediseñada.
- ~~**RNF-POR-01, RNF-POR-04 y criterio 5:** la demostración en una máquina limpia.~~ Hecha el 17 de
  septiembre, sin caché y con permiso del responsable ([`despliegue-limpio.md`](despliegue-limpio.md)).
- **RNF-SEG-01 y criterio 8:** V2.7.4 (entrega cifrada del correo de la Universidad) y V10.3.3 (DNS),
  con quien los opera, al publicar el servicio.

## Lo que cambió con la tanda del 17 de septiembre

Sobre el cierre del E-30 se integraron, en este orden, el motor **1.1.0**, el paquete de robustez, la
**ERS v1.4** y después la **v1.5**, el rediseño de la interfaz y las funciones de prioridad B y C que
faltaban. El detalle
está en [`cierre-e30.md`](cierre-e30.md), apartado 3.3, y el estado requisito a requisito de lo B y C,
en [`requisitos-b-y-c.md`](requisitos-b-y-c.md).

**Ningún requisito de prioridad A cambia de veredicto.** Siguen 111 cumplidos, 2 parciales y 0
incumplidos, y los dos parciales son los mismos: RNF-USA-01 y RNF-SEG-01, que esperan verificaciones
que el repositorio no puede hacer por sí solo.

Lo que sí cambia es la evidencia de algunas filas, que se ha anotado en ellas:

| Requisito A | Qué cambia |
|---|---|
| RNF-MAN-01 | La cobertura del núcleo pasa de 100,00 % de líneas y 99,80 % de ramas a **99,92 % y 99,41 %**, con 2823 pruebas unitarias en vez de 2295. Sigue muy por encima del 90 % que exige la ERS |
| RNF-MAN-05 | El motor pasó de **1.0.0 a 1.1.0** al añadir la asimetría y la curtosis: incremento menor, porque ninguna medida existente cambia de valor |
| RNF-PRI-03 | Hubo una diferencia **a favor de la aplicación** —la ERS no nombraba los conjuntos de datos guardados con nombre propio, que la aplicación conserva y el aviso de la pantalla sí nombra— y la **ERS v1.5** la corrigió: errata E-20 |
| RNF-PRI-05 | El rediseño sirve la letra Atkinson Hyperlegible desde la propia aplicación, no desde un servicio de terceros: el requisito se sigue cumpliendo |
| RNF-USA-01 | Sigue parcial y por lo mismo. La prueba con cinco personas se hará sobre la interfaz rediseñada |

**CU-11** tenía otra diferencia a favor de la aplicación, corregida en la misma v1.5 (errata **E-21**):
una copia de datos que además está guardada como conjunto no se borra al eliminar el último análisis
que la usa. No afecta a ningún requisito A.

## Decisiones que la ERS deja abiertas

En estos puntos la ERS es ambigua, se contradice o el código tomó una interpretación que conviene
confirmar. Según las reglas del proyecto, no se corrigen sin respuesta.

**Decididas el 16 de septiembre de 2026**, con el criterio que se propuso: qué se hizo y por qué, en
[`decisiones-e28.md`](decisiones-e28.md), con las erratas propuestas para la ERS. La lista se conserva
tal como la dejó la revisión.

1. **Separador decimal con evidencia de otra columna** (RF-IMP-05, CU-02 4a). Hoy, si una columna
   es ambigua y otra del mismo archivo resuelve la convención, se aplica sin preguntar. ¿Se
   mantiene, o se pregunta por cada columna ambigua, con una respuesta por columna?
2. **100 000 × 50 en JSON** (RNF-REN-02). El límite general de 10 MB del proxy impide crear ese
   conjunto por `POST /api/v1/datasets`, aunque la aplicación lo admite. ¿Se amplía el límite para
   ese cuerpo, o el requisito se limita a la importación de archivos?
3. **«20 usuarios concurrentes»** (RNF-REN-01). Se decidió medir con sesiones y pausas, y el peor caso
   queda como robustez. Conviene recogerlo en la ERS.
4. **Sesiones de cuenta y administración** (RNF-SEG-05). ¿Se admiten cookies firmadas con una clave
   fuerte comprobada al arrancar, o se pasa a testigos aleatorios guardados en el servidor?
5. **Tabla 41, fila 4, frente a la Tabla 18.** La Tabla 41 dice «exige escala métrica» y la 18 admite
   métrica u ordinal. El código sigue la Tabla 18.
6. **Anexos A.3 y A.4.**
   - Freedman-Diaconis debe usar el método de cuantil vigente, y el código usa siempre el tipo 7.
     Corregirlo cambia resultados: subiría la versión mayor del motor.
   - A.4 afirma que ninguna observación queda fuera de las clases, pero con k fijado por la regla
     puede quedar fuera, y el código añade clases.
   - A.4 no recoge la tolerancia de 10⁻¹² en ⌈i₀/u⌉.
   - A.3 no dice qué hacer con h fuera de [1, n] en el tipo 6.
7. **CU-06 E1.** Dice «no genera la tarjeta»; la implementación la añade con el motivo en lugar del
   gráfico.
8. **Tabla 22 frente a «no duplicar la matriz».** La Tabla 22 guarda escalas y fórmula en
   `catalogo_estadisticos`; el código no las guarda para no duplicar la matriz de compatibilidad.
9. **Interpretaciones de datos.**
   - RF-DAT-05: «normalizando internamente al punto». Hoy se guarda lo escrito y se normaliza al
     leer.
   - RF-TIP-02: una columna de números con algún «N/A» se infiere nominal e identificador y queda
     fuera del análisis.
10. **Alcance del glosario** (RF-TUT-03). ¿Todos los términos estadísticos que muestra la interfaz,
    o el Anexo D?
11. **Identificador en las exportaciones de gráficos** (RF-OUT-04). ¿El del análisis, que un gráfico
    no registra hoy, o se acepta el de la exportación?
12. **Administración con clave compartida** (RF-SES-11, ASVS V4.3.1). Tras el E-25 sigue la puerta
    provisional. ¿Doble factor o cuentas institucionales con rol?
13. **«La interfaz de usuario es un cliente más de esta interfaz»** (apartado 4.1.2). La pantalla usa
    rutas propias (`/fragmentos/…`) sobre los mismos servicios, no la API por HTTP. ¿Basta con que
    no haya cálculo privilegiado, que es lo que dice la frase siguiente?
14. **Criterio de cierre de los intervalos** (RF-FRE-05). ¿Basta la notación [Lᵢ, Uᵢ) junto a la
    tabla, o se añade una nota explícita?
15. **No interpretables «tras la importación»** (RF-IMP-09). La pantalla ya los dice al importar; la
    respuesta 201 de la API no los lleva. ¿Hace falta?
16. **Trabajo anónimo que pasa a la cuenta sin caducidad** (PR-5, RNF-PRI-03). Al entrar, todo lo de
    la sesión deja de caducar, y lo no guardado de una cuenta no caduca nunca. ¿Es lo que se
    quiere?

## Otras discrepancias con la ERS

Las de la revisión, con lo que ha pasado con cada una:

- **Documentación de la fiabilidad.** `README.md`, el `Dockerfile` y `app/api/health.py` decían que
  Docker reinicia el contenedor con la comprobación fallida y que el proxy deja de enviarle
  peticiones. Con docker compose no ocurre ninguna de las dos cosas (RNF-FIA-02). ~~Pendiente.~~
  **Resuelta en WP3**, con los vigilantes que reinician un servicio enfermo.
- ~~**Botones de `/cuenta`.** «Abrir» y «Recalcular» apuntan a `#tarjetas`, que esa página no tiene:
  no hacen nada (RF-SES-05 y RF-SES-07, prioridad B).~~ **Resuelta en WP6** (`c35157f`): los dos
  llevan a la pantalla de trabajo, que es donde está el lienzo.
- **Recuentos en el XLSX.** La hoja de estadísticos no lleva n ni n omitido (Tabla 16). Escribe
  «Marca de clase» también en las tablas por valores, y la primera columna se titula «Categoría»
  en una métrica discreta (RF-FRE-01). **Resuelta en WP4.**
- **Explicación con la regla 2ᵏ.** Cuando el código añade clases, la sustitución sigue diciendo «k =
  2». **Resuelta:** la explicación dice ahora cuántas clases quedan y por qué (errata E-6 de la v1.4).
- **Coeficiente de variación.** «Variable de razón» no se puede comprobar, porque la Tabla 15 no
  distingue intervalo de razón (incoherencia de la propia ERS). **Sigue abierta**, y la definición de
  la medida lo advierte (`core/es.toml:93`).
- ~~**Paleta de los gráficos.** El contraste de 3:1 de RF-GRA-08 se cumple contra el borde, no entre
  series contiguas (prioridad B).~~ **Resuelta en WP-C**: el peor par contiguo queda en 3,22:1, con
  su análisis de daltonismo en [`paleta-graficos.md`](paleta-graficos.md).

Y dos que aparecieron después, las dos **a favor de la aplicación**, decididas por el responsable el 17
de septiembre de 2026 y **resueltas ese mismo día en la ERS v1.5**:

- ~~**RNF-PRI-03** no nombra los conjuntos de datos guardados con nombre propio entre lo que conserva
  una cuenta; la aplicación los conserva, y el aviso de la pantalla los nombra.~~ **Resuelta:** errata
  **E-20** de la v1.5.
- ~~**CU-11:** una copia de datos que además está guardada como conjunto no se borra al eliminar el
  último análisis que la usa.~~ **Resuelta:** errata **E-21** de la v1.5.

## Hecho de más

Nada de esto lo pide la ERS. Ninguno contradice un requisito, salvo lo indicado.

- **Rejilla.** Control de versión entre pestañas (409). Reintento de ediciones al volver la
  conexión. Paginación de 100 en 100. Pegar en la fila de nombres toma la primera línea como
  nombres. Pegado con celdas entrecomilladas.
- **Importación.** Nombre opcional del conjunto. Lógicos y fechas de XLSX convertidos a texto.
  Marca manual de identificador por la API.
- **Frecuencias.** Límite inferior de la primera clase fijable. Freedman-Diaconis «no aplicable» con
  caída a 2ᵏ. Ampliación automática de clases. Aviso «CV > 100 %». Aritmética racional en los
  límites de clase.
- **Gráficos y explicación.**
  - Tabla «Datos» bajo cada figura, con copiar y explicación.
  - Líneas ordenables por cualquier variable, cuando la Tabla 18 habla de una temporal.
  - Títulos ajustados que se conservan al recalcular.
  - Líneas de más de 1000 puntos sin marcadores (decisión tuya).
  - LaTeX copiable en la explicación.
- **Muestreo por la API.** `n0` y una alternativa sin corrección.
- **Exportación.** Columna «Valor exacto». Identificador de exportación derivado del contenido.
- **Sesiones y seguridad.**
  - Traspaso del trabajo anónimo a la cuenta al entrar.
  - Plazo de caducidad configurable, cuando la ERS fija 24 h.
  - Enlace de acceso atado al navegador que lo pidió: pedido en el PC, no entra desde el móvil.
  - Un enlace por dirección cada 60 s.
  - Prefijos `__Host-` y `__Secure-`.
  - Análisis de vulnerabilidades también del JavaScript servido y semanal.
- **Rendimiento y despliegue.**
  - Límite general de 10 MB para cualquier envío: es el que impide RNF-REN-02 por JSON.
  - Presupuesto de memoria con 503 «servidor ocupado» en la API.
  - Sonda del motor en la comprobación de estado.
  - TTL también en los análisis.
  - `X-Request-ID` del cliente aceptado.
  - `/estado-del-proxy` en el puerto 80.
- **Tutorial.** Sexto paso «convenios». Términos técnicos del Anexo D que la interfaz no muestra.
- **Formato numérico.** Miles con espacio, notación «× 10ⁿ» y exponentes en la entrada.

## Prioridad B y C (para el E-30)

> **Tabla superada.** Es la de la revisión, anterior a la fase de corrección, y algunas etiquetas no
> corresponden al texto de la ERS. El estado vigente, requisito a requisito y con su evidencia, está en
> [`requisitos-b-y-c.md`](requisitos-b-y-c.md), revisado para el cierre del E-30 y **puesto al día el
> 17 de septiembre de 2026**, y otra vez el 18: de 62 filas, **57 implementadas, 1 parcial, ninguna sin
> implementar y 4 sin verificar**. RNF-SEG-07 y RNF-MAN-03 se cerraron el 18 al publicarse el
> repositorio y pasar en verde la comprobación continua. Se conserva aquí solo para ver de dónde se partía.

| Requisito | Prioridad | Estado |
|---|---|---|
| RF-IUS-05 · indicador de progreso | B | Parcial: falta en la rejilla (pegar, ejemplos, escala, páginas), la cuenta y la exportación |
| RF-IUS-06 · 360 a 2560 px | B | Implementado; sin demostración automatizada en 2560 px |
| RF-API-05 · límite de peticiones | B | Implementado |
| RF-COM-03 · cabeceras de seguridad | B | Implementado; la prueba lee la plantilla, no el proxy en marcha |
| RF-DAT-07 · celdas incompatibles señaladas | B | Implementado |
| RF-DAT-08 · tres ejemplos | B | Implementado |
| RF-DAT-09 · sobrevivir a una recarga | B | Implementado |
| RF-IMP-06 · elegir la hoja de un XLSX | B | **Implementado** en la API y, desde `ce0138c`, en la pantalla |
| RF-IMP-11 · neutralizar fórmulas al exportar | B | Implementado |
| RF-TIP-05 · ordenar categorías por arrastre | B | Parcial: con ↑ y ↓, no por arrastre; el orden se conserva |
| RF-TIP-06 · métrica discreta o continua | B | Solo en la API y el núcleo; sin control en pantalla. También cambia el histograma |
| RF-CAL-10 · avisos (n < 5, media cercana a 0, atípicos) | B | Parcial: sin criterio de «media próxima a cero»; atípicos solo en la caja |
| Medidas B de la Tabla 16 (suma, RIC, percentil, CV, error típico) | B | Implementadas |
| Asimetría y curtosis | C | No implementadas |
| RF-FRE-04 · intervalos manuales | B | Implementado |
| RF-FRE-06 · orden de categorías en la tabla | B | Implementado |
| RF-FRE-07 · totales redondeados | B | Implementado |
| RF-GRA-07 · títulos y etiquetas editables | B | Implementado |
| RF-GRA-08 · paleta accesible | B | Parcial: contraste contra el borde, no entre series; sin análisis de daltonismo |
| RF-GRA-09 · tabla de datos del gráfico | B | Implementado |
| RF-MUE-07 · cálculo inverso del margen | B | Solo en el núcleo y la API |
| RF-MUE-10 · s tomada de una variable | C | No implementado |
| RF-EXP-05 · alternativa del convenio | B | Implementado |
| RF-EXP-06 · catálogo editable | B | Parcial: solo nombre, definición y referencia |
| RF-EXP-07 · explicaciones en el PDF | B | Implementado |
| RF-OUT-06 · copiar tablas | B | Implementado; sin prueba de comportamiento |
| RF-OUT-07 · exportación en menos de 5 s | B | Implementado para PDF y XLSX; PNG y SVG sin medir en esa prueba |
| RF-TUT-04 · ejemplo y referencia en el glosario | B | Parcial: 13 entradas sin ejemplo ni referencia |
| RF-TUT-05 · recorrido y glosario editables | B | Implementado |
| RF-SES-04 · cuentas con enlace | B | Implementado; desactivado por defecto. Desde la ERS v1.6 (errata E-22) admite cualquier correo, no solo el institucional |
| RF-SES-05 · guardar y abrir | B | Parcial: «Abrir» no hace nada en `/cuenta`; conjuntos sin listar |
| RF-SES-06 · análisis reproducible | B | Implementado |
| RF-SES-07 · recalcular con el motor vigente | B | Parcial: «Recalcular» no hace nada en `/cuenta` |
| RF-SES-11 · administración | B | Implementado con la clave compartida provisional |
| RNF-USA-02 · 360 px | B | Implementado |
| RNF-USA-04 · terminología de la obra de referencia | B | Parcial: sin cotejo documentado |
| RNF-USA-05 · teclado | B | Implementado; sin recorrido completo con teclado |
| RNF-USA-06 · una sola pantalla | B | Implementado; sin prueba |
| RNF-REN-05 · memoria | B | Implementado y medido (534 y 651 MB de pico del proceso) |
| RNF-REN-06 · no bloquear | B | Implementado y medido (p95 152 ms con 4 cálculos pesados) |
| RNF-BDD-03 · validación al escribir | B | Implementado |
| RNF-BDD-04 · copias | B | Implementado |
| RNF-FIA-01 · disponibilidad | B | No implementado: sin medición ni vigilancia |
| RNF-FIA-05 · reintento sin conexión | B | Implementado; sin prueba |
| RNF-SEG-07 · análisis de vulnerabilidades | B | Implementado; nunca ejecutado en una integración continua real |
| RNF-PRI-07 · copias cifradas | B | Implementado |
| RNF-MAN-02 · cobertura del resto | B | Implementado (95,84 %); no se ejecuta en integración continua |
| RNF-MAN-03 · revisión estática | B | Implementado; sin integración continua real |
| RNF-MAN-06 · añadir una medida | B | Parcial: obliga a tocar la presentación |
| RNF-POR-03 · imagen en dos etapas | B | Implementado; la imagen final incluye una herramienta de CI |
| RNF-ACC-01 a RNF-ACC-05 · accesibilidad | B | **Sin revisar en la E-28**: ningún grupo cubría el bloque 4.7.6 |
| RNF-I18N-01 · textos externalizados | B | Parcial: textos para el usuario en el núcleo y en módulos `.py` |
| RNF-I18N-04 · fechas | B | Implementado; hora en UTC, formato sin prueba |

## Plan de corrección propuesto

Ordenado por lo que desbloquea del apartado 7.4. No es parte de la revisión: es una propuesta.

**Ejecutado** en la fase de corrección (véase [«Fase de corrección»](#fase-de-corrección-16-de-septiembre-de-2026)),
salvo lo que depende de otros: la prueba con cinco usuarios y el despliegue en una máquina limpia.

1. **Criterio 8, ASVS nivel 1.**
   - Protección CSRF: comprobación de `Origin` y `Sec-Fetch-Site` en las rutas que cambian algo, o
     testigo.
   - Borrado de cookies con `Secure`, y revocación aunque MongoDB no responda.
   - Salir que limpie la pantalla.
   - `Content-Disposition` en la API.
   - Matriz control a control.
   - El doble factor de `/admin` depende de la decisión 12.
2. **Criterio 1, huecos funcionales.**
   - Módulo «Tamaño de muestra» en la pantalla (CU-07): cierra 7 requisitos A.
   - Mensajes de error sin «(código N)» (RF-IUS-07, RF-API-03).
   - Confirmación al borrar un análisis guardado (RNF-USA-03).
   - Páginas de error en español para los 5xx del proxy (RNF-USA-07).
   - Autenticación de MongoDB (RNF-BDD-05) y reinicio de un contenedor enfermo (RNF-FIA-02).
3. **Criterio 1, exportación y explicación.**
   - Convenio e identificador en PNG y SVG (RF-CAL-05, RF-OUT-04).
   - Hoja «Datos» con el valor leído (RF-OUT-05, RNF-I18N-02), con pruebas de decimales.
   - «Resultado» en el panel de tablas (RF-EXP-02).
4. **Criterio 1, textos y documentación.**
   - Glosario (decisión 10).
   - Aviso de caducidad sin registro (RF-SES-03).
   - Aviso de privacidad y descarga completa (RNF-PRI-03, RNF-PRI-04).
   - Referencias bibliográficas del núcleo (RNF-MAN-04).
   - Cobertura medida como pide la ERS (RNF-MAN-01).
   - Variables de entorno de la dirección y el puerto (RNF-POR-02).
   - Recuentos de los identificadores en pantalla (RF-TIP-07).
   - Acceso al tutorial desde las otras páginas (RF-TUT-06).
5. **Demostraciones pendientes.**
   - D1, flujo sin recargar (RF-IUS-01).
   - D2, documentación navegable (RF-API-01).
   - Pegado desde una hoja de cálculo (RF-DAT-04).
   - TLS en vivo (RF-COM-01).
   - Despliegue en una máquina limpia (RNF-POR-01, RNF-POR-04, criterio 5).
   - Prueba con cinco usuarios (RNF-USA-01, criterio 7), que te corresponde a ti.
6. **Lo que depende de las decisiones 1, 2, 4, 6, 11, 14 y 16.**
