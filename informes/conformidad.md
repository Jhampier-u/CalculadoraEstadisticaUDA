# Revisión de conformidad con la ERS (E-28)

Calculadora Estadística UDA · 16 de septiembre de 2026 · ERS v1.3, apartado 4 completo

## Veredicto

De los **113 requisitos de prioridad A** del apartado 4:

| | Revisión (commit `9673074`) | Tras la importación en pantalla (`ce0138c`) |
|---|---:|---:|
| Cumplidos | 71 | **74** |
| Parciales | 41 | **39** |
| Incumplidos | 1 | **0** |

**El criterio 1 del apartado 7.4 («todos los requisitos A verificados y documentados») no se
cumple todavía.** Ningún requisito A está sin hacer. Pero en 39 falta algo: una parte del
comportamiento, una prueba que lo demuestre o una demostración que no se ha hecho.

Hay dos huecos de peso:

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
| 4.1.1 Interfaz de usuario | 5 | 3 | 2 | 0 |
| 4.1.2 Interfaz de programación | 4 | 2 | 2 | 0 |
| 4.1.3 Interfaces de comunicación | 2 | 1 | 1 | 0 |
| 4.2.1 Ingreso manual de datos | 6 | 5 | 1 | 0 |
| 4.2.2 Importación de archivos | 9 | 8 | 1 | 0 |
| 4.2.3 Tipificación de variables | 5 | 4 | 1 | 0 |
| 4.2.4 Cálculos descriptivos | 11 | 10 | 1 | 0 |
| 4.2.5 Tabla de frecuencias | 4 | 2 | 2 | 0 |
| 4.2.6 Generación de gráficos | 7 | 7 | 0 | 0 |
| 4.2.7 Cálculo del tamaño de muestra | 8 | 4 | 4 | 0 |
| 4.2.8 Explicación del cálculo | 4 | 2 | 2 | 0 |
| 4.2.9 Exportación de resultados | 5 | 3 | 2 | 0 |
| 4.2.10 Tutorial y ayuda | 4 | 2 | 2 | 0 |
| 4.2.11 Sesiones, cuentas y persistencia | 6 | 4 | 2 | 0 |
| 4.3 Usabilidad | 3 | 0 | 3 | 0 |
| 4.4 Rendimiento | 4 | 3 | 1 | 0 |
| 4.5 Base de datos lógica | 3 | 2 | 1 | 0 |
| 4.7.1 Fiabilidad y disponibilidad | 3 | 2 | 1 | 0 |
| 4.7.2 Seguridad | 6 | 4 | 2 | 0 |
| 4.7.3 Privacidad y protección de datos | 6 | 4 | 2 | 0 |
| 4.7.4 Mantenibilidad | 3 | 1 | 2 | 0 |
| 4.7.5 Portabilidad | 3 | 0 | 3 | 0 |
| 4.7.6 Accesibilidad | 0 | — | — | — |
| 4.7.7 Internacionalización y formato numérico | 2 | 1 | 1 | 0 |
| **Total** | **113** | **74** | **39** | **0** |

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

Las líneas citadas son las del commit revisado, `9673074`. En los archivos que cambió la importación
en pantalla (`ce0138c`) pueden haberse desplazado; en las filas vueltas a verificar se cita la prueba
por su nombre.

## Requisitos de prioridad A

### 4.1.1 Interfaz de usuario

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-IUS-01 | Parcial | Una página con siete zonas (`app/pages/screen.py:176-198`); cada acción pide un fragmento. `test_pantalla.py::test_tiene_las_siete_zonas_de_la_tabla_13_en_su_orden_y_con_nombre`, `::test_cambiar_de_modulo_devuelve_solo_el_fragmento_del_selector`; `test_rutas_rejilla.py::test_criterio_de_cierre_pegar_24_filas_corregir_una_escala_y_recargar_sin_perder_nada`; `test_rutas_lienzo.py:410, 1018`. La importación ya está en la pantalla (`ce0138c`). | Demostración D1 de los cinco pasos seguidos sin recargar: el ayudante de las pruebas recarga la página entre uno y otro (`test_rutas_lienzo.py:149`). |
| RF-IUS-02 | Cumplido | `fragmentos/rejilla_cabecera.html:2-15`; cabecera fija (`estilos.css:746-753`). `test_pantalla.py:451`; `test_rutas_rejilla.py:392` (desplegable y marca «inferida»). | — |
| RF-IUS-03 | Cumplido | `core/models.py:563-586`; `zonas/convenios.html:4-7`. `test_models.py:108`; `test_pantalla.py:218, 652, 701`; `test_rutas_lienzo.py:512`. | — |
| RF-IUS-04 | Cumplido | `app/services/selection.py:339-378, 398-428`; motivos de la matriz. `test_seleccion.py:158, 303`; `test_rutas_seleccion.py:118, 311` (sin casilla de media; el motivo coincide con la API). | — |
| RF-IUS-07 | Parcial | Fila y columna en los detalles (`app/errors.py:127-165`). `test_contratos.py:586, 607, 781`; `test_importacion_archivos.py:346`; `test_rutas_rejilla.py:320, 380`. | Tres mensajes genéricos: «La petición no se ha podido atender (código {estado})» (`es.toml:14`), fijado por `test_aplicacion.py:341-350`, y alcanzable, según el código, pegando más de 1 MB en la rejilla; «No se ha podido completar la operación (código {estado})» (`es.toml:330`); «El valor no es válido» (`es.toml:32`). Además, «El recurso solicitado no existe» sin ubicación cuando el identificador viene en el cuerpo, y motivos de celdas incompatibles sin acción correctora (`core/scales.py:247, 254, 265`). |

### 4.1.2 Interfaz de programación

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-API-01 | Parcial | `app/main.py:181`; `app/pages/api_docs.py`; `contratos/openapi-v1.json` «3.1.0». `test_aplicacion.py:253`; `test_endurecimiento.py:111, 118, 134`; `test_contratos.py:1101`. | Que sea navegable solo consta en una revisión manual (`informes/auditoria-seguridad-privacidad.md:373-375`). Falta la demostración D2: 12 operaciones en 7 etiquetas, «Try it out» del M-1 con 200 y `motorVersion`. |
| RF-API-02 | Cumplido | `motorVersion` obligatorio en las cuatro respuestas de cálculo. `test_contratos.py:486`; `test_rutas_muestreo.py:87`; `test_rutas_calculo.py:142, 276`. | — |
| RF-API-03 | Parcial | Cuerpo común (`app/schemas/errors.py`, `app/errors.py:168-240`). `test_aplicacion.py:270, 305, 328, 428`; `test_contratos.py:559`. | Dos casos sin ubicación y sin prueba: un 404 por un identificador del cuerpo, que da `detalles: []` y no dice qué elemento de una exportación falla; y un 400 al leer el cuerpo, con código `error_http` y mensaje genérico. |
| RF-API-04 | Cumplido | Identificador derivado del contenido (`app/services/analyses.py:152-171`). `test_rutas_calculo.py:179` (100 peticiones, un análisis), `:304`; `test_rutas_muestreo.py:134, 145`; `test_persistencia_analisis.py:130`. | — |

### 4.1.3 Interfaces de comunicación

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-COM-01 | Parcial | `nginx/plantillas/calculadora.conf.template:34-68` (301 a HTTPS; TLS 1.2 y 1.3). `test_despliegue.py:263, 270` leen el texto de la plantilla; `test_despliegue_resuelto.py:98`. | La parte P contra el proxy en marcha: 301 a la misma ruta en HTTPS, TLS 1.2 y 1.3 aceptados y TLS 1.1 rechazado. Solo hay una comprobación manual (`auditoria:256`). |
| RF-COM-02 | Cumplido (inspección) | `mongo` sin `ports` ni `expose`, solo en la red interna `datos` (`docker-compose.yml:141-162, 193-198`). `test_despliegue.py:170, 207`; `test_despliegue_resuelto.py:98, 111`. | — |

### 4.2.1 Ingreso manual de datos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-DAT-01 | Cumplido | `app/services/grid.py:77-81`; `grid_view.py:106-107`. `test_pantalla.py:451` (30 filas, 8 columnas); `test_rejilla.py:472, 178`. | — |
| RF-DAT-02 | Cumplido | `app/pages/grid.py:632-656, 821-923`. `test_rutas_rejilla.py:217, 493, 518`; `test_rejilla.py:230`. | — |
| RF-DAT-03 | Cumplido | `app/services/grid.py:366-382`; `schemas/datasets.py:165-173`. P: `test_rejilla.py:306`, `test_contratos.py:630`; D: `test_rutas_rejilla.py:369, 380`. | — |
| RF-DAT-04 | Parcial | `app/services/grid.py:168-182, 296-355`; captura del pegado en `rejilla.js:304-323`. `test_rejilla.py:104`; `test_rutas_rejilla.py:238` (envía el TSV a la ruta). | La lectura del portapapeles solo existe en JavaScript y ninguna prueba la ejerce. Falta la demostración con Ctrl+V desde una hoja de cálculo: con encabezado, sin él y sobre datos, con confirmación. |
| RF-DAT-05 | Cumplido | `core/scales.py:207-223, 241-256`. `test_tipificacion.py:371`; `test_rejilla.py:251`; `test_rutas_rejilla.py:301`. | — (véase la decisión 9) |
| RF-DAT-06 | Cumplido | `app/services/grid.py:145-150`; `core/scales.py:234-238`. `test_rejilla.py:242`; `test_importacion_archivos.py:284`; `test_rutas_rejilla.py:309`. | — |

### 4.2.2 Importación de archivos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-IMP-01 | Cumplido | `app/services/importing.py`; `POST /api/v1/datasets/import`. `test_importacion.py:51` (.xlsm, .xls y .txt, 415); `test_importacion_archivos.py:151, 961`; `test_rutas_conjuntos.py:335`. En pantalla: `test_rutas_importacion.py`. | — |
| RF-IMP-02 | **Cumplido** (antes parcial) | P: `test_importacion.py:127`; `test_importacion_archivos.py::test_el_usuario_puede_corregir_el_delimitador`. D: `test_rutas_importacion.py::test_corregir_el_delimitador_regenera_la_vista_previa`, más la demostración en el navegador (abajo). | — |
| RF-IMP-03 | Cumplido | `importing.py:264-279`. `test_importacion.py:63, 72, 91`; `test_importacion_archivos.py:151, 194`; en pantalla, `test_rutas_importacion.py::test_corregir_la_codificacion_regenera_la_vista_previa`. | — |
| RF-IMP-04 | **Cumplido** (antes parcial) | P: `test_importacion.py:287`; `test_importacion_archivos.py::test_sin_encabezado_la_primera_fila_es_de_datos`. D: `test_rutas_importacion.py::test_por_defecto_la_primera_fila_trae_los_nombres_y_se_puede_indicar_que_no`, más la demostración. | — |
| RF-IMP-05 | Parcial | Decide con la columna completa; si persiste la ambigüedad, pregunta y no deja confirmar. `test_importacion.py:208`; `test_importacion_archivos.py:231, 245, 265`; en pantalla, `test_rutas_importacion.py::test_un_separador_decimal_ambiguo_se_pregunta_y_no_se_importa_hasta_elegirlo`. Lo creado es ya lo previsualizado: `test_importacion.py::test_lo_que_se_crea_es_lo_que_muestra_la_vista_previa`, `test_rutas_conjuntos.py::test_lo_creado_al_confirmar_es_lo_que_mostro_la_vista_previa`. | Una columna ambigua se decide sin preguntar con la evidencia de **otra** columna (`importing.py:437-439`, fijado por `test_importacion.py:217`), y la respuesta vale para todo el archivo aunque las preguntas sean por columna. Véase la decisión 1. |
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
| RF-TIP-07 | Parcial | `core/scales.py:288-308`; `fragmentos/variables.html:16`. `test_tipificacion.py:185`; `test_rutas_conjuntos.py:184`; `test_rutas_seleccion.py:217`. | Las variables marcadas como identificador se pintan sin recuentos (`fragmentos/variables.html:19-23`), y ninguna prueba de pantalla usa un número de ausentes distinto de 0. |

### 4.2.4 Cálculos descriptivos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-CAL-01 | Cumplido | `core/descriptive.py`, `core/position.py`. Contra la Tabla 36 al sexto decimal: `test_descriptive.py:106-169`, `test_position.py:66-79`; contra la Tabla 44: `test_ordinal.py:107-124`; por la API: `test_anexo_b_api.py:235, 413`. | — |
| RF-CAL-02 | Cumplido | `app/services/analyses.py:125-149`. `test_servicio_analisis.py:74-87`; `test_rutas_lienzo.py:435-462`. | — |
| RF-CAL-03 | Cumplido | Matriz en `core/compatibility.py:267-321`, con comprobación antes de calcular. `test_compatibilidad.py:97-122` (Tabla 16 transcrita); `test_analisis.py:67-75`; `test_anexo_b_api.py:338` (Tabla 41). | — |
| RF-CAL-04 | Cumplido | Valores por defecto de la Tabla 17 (`core/models.py:531-548`) y panel de convenios. `test_models.py:68-75`; `test_esquemas_api.py:42-64`; `test_pantalla.py:218-265, 652-689`; `test_rutas_lienzo.py:757-803`. | — |
| RF-CAL-05 | Parcial | El convenio forma parte del resultado y sale en la tarjeta, el PDF y el XLSX. `test_lienzo.py:386-392`; `test_rutas_lienzo.py:512-528`; `test_exportacion.py:287-289`. | Las exportaciones PNG y SVG no llevan el convenio (`app/api/exports.py:363-365`; `test_exportacion.py:530-539` fija su contenido). Ninguna prueba mira la fila de convenio del XLSX, que por la API solo guarda la del primer análisis (`app/api/exports.py:215, 229`). |
| RF-CAL-06 | Cumplido (inspección y prueba) | A.2 con `math.fsum` y corrección (`core/descriptive.py:145-178`). `test_descriptive.py:153-232` (cancelación catastrófica y traslación); `test_nivel1_nist.py:38-52`; INV-8. | — |
| RF-CAL-07 | Cumplido | `core/descriptive.py:513-537`. `test_descriptive.py:276-286`; `test_lienzo.py:297-304`; `test_casos_limite.py` (filas 4 y 5). | — |
| RF-CAL-08 | Cumplido | `core/position.py:139-176, 491-535`. `test_position.py:74-87, 240-269` (NumPy); `test_ordinal.py:116-160, 346-359`; `test_nivel2_referencia.py`. | — |
| RF-CAL-09 | Cumplido | `core/models.py:749-753, 855-859`. `test_descriptive.py:420-426`; `test_frequency.py:321-326`; `test_lienzo.py:276-284`. | — (la hoja de estadísticos del XLSX no lleva n: véase «Otras discrepancias») |
| RF-CAL-11 | Cumplido (inspección y prueba) | El redondeo solo está en la presentación (`app/services/presentation.py:28-38`); la API devuelve el valor exacto. `test_descriptive.py:267-270`; `test_esquemas_api.py:85-109`; `test_rutas_lienzo.py:794-803`. | — |
| RF-CAL-12 | Cumplido | `core/explain.py:226-251`; `core/models.py:775-786`. `test_descriptive.py:436-461`; `test_analisis.py:121-151`; `test_casos_limite.py:64-82`; `test_rutas_lienzo.py:978-984`. | — |

### 4.2.5 Tabla de frecuencias

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-FRE-01 | Cumplido | `core/frequency.py:218-299`. Contra las Tablas 38, 39 y 43: `test_frequency.py:81-143`, `test_ordinal.py:78-96`; en pantalla: `test_rutas_lienzo.py:730-751`. | — |
| RF-FRE-02 | Cumplido | `core/frequency.py:184-206`. `test_frequency.py:126-136, 178-226`. | — |
| RF-FRE-03 | Parcial | Regla seleccionable (`core/frequency.py:581-614`). `test_frequency.py:71-78` (2ᵏ contra B.4), `:232-238` (Freedman-Diaconis solo comprueba que se aplica). | Freedman-Diaconis calcula el RIC siempre con el tipo 7 (`core/frequency.py:158-166`), y A.3 manda el método vigente. Con tipo 6 y los datos 0, 1, 2, 3, 100, A.3/A.4 dan k = 2 y el código da 3. Falta usar el método vigente, con una prueba de valor esperado calculado a mano (decisión 6). Cambia resultados: sube la versión mayor del motor y obliga a repetir la batería de validación. |
| RF-FRE-05 | Parcial | P: `core/frequency.py:270-289`; `test_frequency.py:97-108, 394-409`; `test_invariantes.py:293-323`. I: el criterio se enuncia en el convenio de la explicación. | Junto a la tabla, en la tarjeta, el PDF y el XLSX, solo está la notación [Lᵢ, Uᵢ). Falta una nota visible del criterio de cierre, o que se acepte la notación como «indicación» (decisión 14). |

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
| RF-MUE-01 | Cumplido | `core/sampling.py:308-554`. `test_sampling.py:132` (Tabla 40 al sexto decimal), `:77-122`; `test_rutas_muestreo.py:86, 100`; `test_anexo_b_api.py:317`. | — |
| RF-MUE-02 | Parcial | El núcleo acepta niveles de 0.50 a 0.999 (`test_sampling.py:152-166`; `test_contratos.py:759`). | Nadie ofrece los seis niveles: falta el selector 80, 85, 90, 95, 98 y 99 %, con campo libre, en la pantalla. |
| RF-MUE-03 | Cumplido | `NormalDist().inv_cdf` (`core/sampling.py:69, 82-94`). `test_sampling.py:152` (SciPy, 1e-14), `:161`. | — |
| RF-MUE-04 | Parcial | z junto a n en la API (`test_rutas_muestreo.py:86`). | La verificación es D y no hay pantalla (`app/pages/variables.py:159-160`): falta la tarjeta con z = 1.959964. La exportación la muestra con 3 decimales («1.960»), que se confunde con la z de tabla. |
| RF-MUE-05 | Cumplido | `math.ceil` (`core/sampling.py:233-234`). `test_sampling.py:246, 413`; `test_rutas_muestreo.py:86`. | — |
| RF-MUE-06 | Parcial | Corrección por población finita y su texto (`core/sampling.py:241-278`). `test_sampling.py:86, 106, 179, 208`; `test_rutas_muestreo.py:86`. | Falta la señal visible en pantalla. Además, `test_sampling.py:237` no distingue: M-1, sin corrección, también contiene «población finita». |
| RF-MUE-08 | Cumplido (prueba e inspección) | p = 0.5 por defecto con su nota (`core/sampling.py:63-64, 116-124`). `test_sampling.py:263, 271`; `test_rutas_muestreo.py:114`. | — |
| RF-MUE-09 | Parcial | La API no necesita sesión ni datos (`test_rutas_muestreo.py:71-79, 145`). | El módulo de la pantalla no hace nada; las pruebas fijan ese texto (`test_rutas_seleccion.py:326`, `test_seleccion.py:344, 369`, `test_rutas_lienzo.py:1031`). Falta el formulario del CU-07 (parámetro, confianza, margen, p o s, N y cálculo inverso) y su tarjeta. |

### 4.2.8 Explicación del cálculo

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-EXP-01 | Parcial | Acceso en cada fila de medidas y en cada figura. `test_rutas_lienzo.py:410, 565, 1399`. | Los resultados del muestreo no tienen acceso, porque no están en pantalla. Ninguna prueba de fragmento comprueba el botón que sigue a una tabla de frecuencias. |
| RF-EXP-02 | Parcial | Siete apartados en el panel (`fragmentos/tarjeta_explicacion.html`). `test_rutas_lienzo.py:611, 626`; `test_explicabilidad.py:241`. | En tablas de frecuencias y datos de gráficos el panel no tiene «Resultado» (`app/services/canvas.py:755-756, 1012-1014`), y la sustitución de las tablas por valores no lleva números (`core/frequency.py:350-353`). El muestreo no tiene panel. |
| RF-EXP-03 | Cumplido (inspección) | Valores usados, abreviados solo por encima de 20, con nota (`core/explain.py:128-182`). `test_explicabilidad.py:288-300`; `test_rutas_lienzo.py:652`. | — |
| RF-EXP-04 | Cumplido | `core/position.py:179-217, 288-339`. `test_rutas_lienzo.py:639, 679`; `test_lienzo.py:612-632`. | — |

### 4.2.9 Exportación de resultados

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-OUT-01 | Cumplido | `app/services/export_pdf.py:169-205, 362-433`. `test_exportacion.py:265, 276, 287, 292, 317`; `test_rutas_exportacion.py:267`. | — |
| RF-OUT-02 | Cumplido | `app/services/export_xlsx.py:93-220`. `test_exportacion.py:415, 425, 459`; `test_rutas_exportacion.py:298`. | — |
| RF-OUT-03 | Cumplido | `fragmentos/figura.html:38-43`; `app/api/exports.py:96-107`. `test_rutas_exportacion.py:228, 367`. | — |
| RF-OUT-04 | Parcial | Metadatos en PDF, XLSX, PNG y SVG (`app/services/exports.py:150-177`). `test_exportacion.py:230, 483, 530, 542`. | Las tarjetas de gráficos no registran análisis, así que todo PNG o SVG, y todo PDF o XLSX solo con gráficos, sale sin identificador del análisis (comprobado). Falta ese identificador, o que la ERS acepte el de la exportación (decisión 11). |
| RF-OUT-05 | Parcial | `test_rutas_exportacion.py:122` (más de 40 cifras de la pantalla en PDF y XLSX); `test_exportacion.py:433, 459`. | Ninguna exportación se prueba con decimales distintos de 3. La hoja «Datos» escribe la celda tal como se guardó: «74,5» sale como texto (`app/services/exports.py:230`). «Valor exacto» no aplica los decimales. En la API, los decimales de un muestreo dependen del elemento anterior. |

### 4.2.10 Tutorial y ayuda

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-TUT-01 | Cumplido | `app/resources/recorrido.py` (6 pasos). `test_tutorial.py:139`; `test_rutas_tutorial.py:59, 118`. | — |
| RF-TUT-02 | Cumplido | Estado en cookie (`app/services/tutorial.py:285-315`). `test_rutas_tutorial.py:81, 98, 59`. | — |
| RF-TUT-03 | Parcial | `/glosario` con los 31 términos del Anexo D. `test_rutas_tutorial.py:149, 171`. | Faltan términos que la interfaz muestra: media aritmética, mediana, moda, desviación típica, rango, percentil, error típico, histograma, diagrama de caja, bigote, vallado, Freedman-Diaconis, tamaño de muestra… Falta también una prueba que cruce las etiquetas de la interfaz con el glosario (decisión 10). |
| RF-TUT-06 | Parcial | Botón en la cabecera fija (`zonas/cabecera.html:11`). `test_rutas_tutorial.py:107, 183, 118`. | Ninguna prueba abre el recorrido con trabajo en el lienzo, y `/glosario`, `/privacidad` y `/cuenta` no dan acceso al tutorial. |

### 4.2.11 Sesiones, cuentas y persistencia

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RF-SES-01 | Parcial | Sin cuenta se calcula, se explica y se exporta: `test_rutas_cuenta.py:129`; `test_rutas_exportacion.py:228`; `test_rutas_lienzo.py:565`; `test_rutas_muestreo.py:145`. | El muestreo no se puede usar desde la pantalla (véase 4.2.7). |
| RF-SES-02 | Cumplido | Caducidad = modificación + 24 h e índice TTL. `test_persistencia.py:121, 167, 312`; `test_rutas_conjuntos.py:131, 230`; `test_persistencia_analisis.py:194`. | — |
| RF-SES-03 | Parcial | `zonas/datos.html:5-8`. `test_rutas_cuenta.py:140`, solo con el registro activo. | Con el registro desactivado, que es la configuración por defecto, el aviso dice «Entre con su correo institucional» y la cabecera dice que el registro no está disponible. Falta un texto para ese modo y su prueba. |
| RF-SES-08 | Cumplido | `test_rutas_cuenta.py:345` (tres acciones y nada en MongoDB), `:658`; sin cuenta, `test_rutas_rejilla.py:633`. | — |
| RF-SES-09 | Cumplido (inspección) | `app/repositories/documents.py:252-270` (`extra="forbid"`); sesión anónima con HMAC; registros sin IP ni correo. `test_documentos.py:125`. | — |
| RF-SES-10 | Cumplido | Todas las lecturas filtran por propietario. `test_rutas_conjuntos.py:167`; `test_rutas_calculo.py:212`; `test_rutas_rejilla.py:289`; `test_rutas_cuenta.py:303`; `test_rutas_admin.py:186, 200`. | — |

### 4.3 Usabilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-USA-01 | Parcial | El flujo se recorre por las rutas (`test_rutas_lienzo.py:410, 1198`). La prueba con usuarios está preparada en `informes/prueba-usuarios/`, con un piloto. | Hacer la prueba con cinco personas de las tres clases de la Tabla 8 y rellenar la hoja de registro. Es también el criterio 7. |
| RNF-USA-03 | Parcial | La rejilla confirma eliminar, pegar sobre datos, cargar un ejemplo e importar sobre datos; la cuenta confirma borrarse. `test_rutas_rejilla.py:510-647`; `test_rutas_cuenta.py:345-373`; `test_rutas_importacion.py::test_importar_sobre_datos_lo_avisa_en_la_vista_previa_y_elimina_el_conjunto_anterior`. | **Borrar un análisis guardado** no se confirma ni se puede deshacer (`fragmentos/cuenta_guardados.html:22`; `test_rutas_cuenta.py:325-339`). Cerrar una tarjeta del lienzo tampoco confirma. |
| RNF-USA-07 | Parcial (inspección) | `es.toml` revisado entero; los mensajes de pydantic se sustituyen por textos propios (`app/errors.py:102-124`). `test_aplicacion.py:270-350`. | Los 502 y 504 del proxy muestran la página de Nginx, en inglés y solo con el código (`calculadora.conf.template` solo trata el 413). Una ruta de pantalla inexistente responde en JSON. |

### 4.4 Rendimiento

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-REN-01 | Cumplido (medición) | `python tasks.py rendimiento`; umbrales de la Tabla 21 fijados por `test_rendimiento.py:143-154`. `informes/rendimiento.json`: 20 usuarios en sesión, 0 errores, las 8 operaciones dentro del p95 y del máximo, medidas en el proxy. | — (el modelo de carga es una decisión anotada: véase la decisión 3) |
| RNF-REN-02 | Parcial | Por importación, 100 000 × 50 medido (vista previa 948 ms, confirmación 3,8 s); persistencia `test_persistencia.py:237-249`. Desde `ce0138c` también se importa desde la pantalla. | Por `POST /api/v1/datasets`, el mismo tamaño en JSON (24 MB) choca con el límite general de 10 MB del proxy, y lo mismo el pegado en la rejilla (decisión 2). |
| RNF-REN-03 | Cumplido (inspección y prueba) | `CE_MAX_MB_ARCHIVO` en la aplicación y en el proxy. `test_despliegue.py:310-374`; `test_importacion_archivos.py:404-420, 538-547`. | — |
| RNF-REN-04 | Cumplido | Negativas con límite y valor; presupuesto de memoria. `test_importacion_archivos.py:380-420, 521-629`; `test_rutas_conjuntos.py:212-224`; `informes/robustez.json` (sin OOM, sin reinicios, sin errores). | — |

### 4.5 Base de datos lógica

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-BDD-01 | Cumplido | Índice TTL sobre `expiraEn` (`app/repositories/collections.py:60-71`). `test_persistencia.py:120-127, 166-186`. | — |
| RNF-BDD-02 | Cumplido (inspección) | Ninguna consulta fuera de `app/repositories/`; núcleo aislado. `test_core_isolation.py:103-114, 182-191`. | — |
| RNF-BDD-05 | Parcial (inspección) | Credenciales solo del entorno; nada en código, imagen ni compose. `test_despliegue.py:493-512`. | **MongoDB funciona sin autenticación**: `mongod --bind_ip_all` sin `--auth` ni usuario inicial (`docker-compose.yml:141-146`). Fijar `CE_MONGO_USUARIO` y `CE_MONGO_CLAVE` no crea el usuario. Falta activar la autenticación y comprobar que sin credenciales no se conecta. |

### 4.7.1 Fiabilidad y disponibilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-FIA-02 | Parcial | La comprobación de estado mira el motor y MongoDB (`app/services/health.py:47-92`); `healthcheck` y `restart` en compose. `test_aplicacion.py:119-158, 193-204`. Las pruebas del despliegue solo comprueban que esas claves existen. | Con docker compose, `restart` solo actúa si el proceso termina: un contenedor `unhealthy` sigue en marcha y Nginx le sigue enviando peticiones, aunque el README y el Dockerfile digan otra cosa. `/estado-del-proxy` responde siempre 200. `copias` no tiene comprobación de estado. |
| RNF-FIA-03 | Cumplido | Cada medida por separado; la que falla vuelve señalada. `test_servicio_analisis.py:102-132`; `test_rutas_lienzo.py:465-486, 856-879`. | — |
| RNF-FIA-04 | Cumplido | JSON por líneas con `request_id`, sin datos del usuario. `test_registro.py:42-103`; `test_aplicacion.py:356-422`; `test_despliegue.py:544-573`. | — (`copias` y el arranque escriben texto plano, sin datos) |

### 4.7.2 Seguridad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-SEG-01 | Parcial | Lo corregido en el E-27, con sus pruebas: `test_rutas_cuenta.py:493, 561, 620, 678`; `test_endurecimiento.py:161`; `test_despliegue.py:263, 284`. | Fallan cinco controles de nivel 1. **V4.2.2 y V13.2.3:** no hay testigo anti-CSRF ni comprobación de `Origin`, y `SameSite=Lax` no frena peticiones desde otro subdominio de `uazuay.edu.ec` (por ejemplo, contra `POST /fragmentos/cuenta/borrar`). **V4.3.1:** `/admin` sin doble factor. **V3.3.1:** al salir, la cookie se borra sin `Secure` (`app/pages/accounts.py:277, 481`; `app/pages/admin.py:141`) y el navegador ignora el borrado de una cookie `__Host-`; con MongoDB caído, «Salir» no revoca. **V8.2.3:** salir no retira de la pantalla la rejilla ni el lienzo de la cuenta. **V14.4.2:** las respuestas JSON no llevan `Content-Disposition`. Falta también la matriz ASVS de nivel 1 control a control. |
| RNF-SEG-02 | Cumplido | Modelos pydantic con `extra="forbid"` en todas las rutas. `test_contratos.py:406, 446, 473, 781`; `test_pantalla.py:764`. | — |
| RNF-SEG-03 | Cumplido | Directorio temporal propio borrado en la misma petición. `test_importacion_archivos.py:819, 961, 1054, 1098`. | — |
| RNF-SEG-04 | Cumplido | Filtros tipados y documentos estrictos. `test_persistencia.py:215, 225`; `test_documentos.py:109`; `test_sesiones.py:78`. | — |
| RNF-SEG-05 | Parcial | Sesión anónima con testigo de 256 bits y cookie `__Host-` (`app/sessions.py:84-123`). `test_sesiones.py:69, 92`; `test_rutas_cuenta.py:152`. | Las sesiones de cuenta y de administración no llevan un testigo aleatorio, sino `usuario:generación:caducidad:HMAC` (`app/sessions.py:178-237`), y la clave solo exige 32 caracteres: la de `.env.example` se acepta (decisión 4). |
| RNF-SEG-06 | Cumplido | Errores sin traza, sin versiones y sin cabecera de servidor. `test_aplicacion.py:207, 270, 305, 341`; `test_despliegue.py:478`. | — |

### 4.7.3 Privacidad y protección de datos

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-PRI-01 | Cumplido (inspección) | Solo correo y fecha de alta; registros sin datos. `test_documentos.py:125`; `test_despliegue.py:545`; `test_aplicacion.py:356`; `test_correo.py:187`. | — |
| RNF-PRI-02 | Cumplido | TTL en conjuntos y análisis; las copias excluyen lo que caduca. `test_persistencia.py:139, 167, 651`. | — |
| RNF-PRI-03 | Parcial | `/privacidad`, enlazado desde la cabecera. `test_endurecimiento.py:210, 217`, que solo miran los titulares. | El aviso dice «Con cuenta, lo que guarde se conserva hasta que usted lo borre» (`es.toml:505`). Pero con cuenta se conservan sin caducidad todos los conjuntos y análisis, guardados o no, y al entrar el trabajo anónimo deja de caducar. Hay que corregir el texto o la conservación, y probar el contenido del aviso. |
| RNF-PRI-04 | Parcial | Borrar la rejilla y la cuenta, y descargar los datos. `test_rutas_cuenta.py:345, 508, 552`; `test_rutas_rejilla.py:633`. | La descarga solo trae los análisis con nombre, pero cada «Calcular» guarda uno: faltan los no guardados. Falta también una prueba de descarga de una sesión anónima con datos. |
| RNF-PRI-05 | Cumplido (inspección) | CSP propia; nada de terceros; Chromium sin red. `test_pantalla.py:378`; `test_endurecimiento.py:103`; `test_despliegue.py:289, 668`; `test_imagenes_graficos.py:114`. | — |
| RNF-PRI-06 | Cumplido (inspección) | Sin agregados entre usuarios; la administración no lee datos. `test_rutas_admin.py:186, 200`. | — |

### 4.7.4 Mantenibilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-MAN-01 | Parcial | `python tasks.py cobertura`; último informe con el núcleo al 100 % de líneas y el 99,79 % de ramas. | La medida no es la de la ERS: incluye las pruebas de integración y compara una sola cifra que suma líneas y ramas (`tasks.py:120-166`). Falta medir `core/` solo con `tests/unit` y exigir el 90 % de líneas y el 90 % de ramas por separado. |
| RNF-MAN-04 | Parcial (inspección) | Las 88 funciones y métodos públicos del núcleo tienen anotaciones y cadena de documentación; mypy estricto. | **20 funciones de cálculo no dan la referencia bibliográfica.** 17 solo remiten al «Anexo A.x»: `descriptive.total`, `mean`, `median`, `mode`, `variance`, `std_dev`, `value_range`, `cv`, `standard_error`; `position.ordinal_median`, `minimum`, `maximum`, `quantile`, `quartile`, `percentile`, `iqr`; `frequency.frequency_table`. 3 no citan nada: `descriptive.count`, `missing_count` y `position.ordinal_frequencies`. Las referencias ya están en `core/catalog.py:49-165`. |
| RNF-MAN-05 | Cumplido (inspección) | `ENGINE_VERSION` con la regla escrita (`core/version.py`). `test_version.py:21`. | — |

### 4.7.5 Portabilidad

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-POR-01 | Parcial | Todo con valor por defecto; claves y certificado generados al arrancar. `test_despliegue_resuelto.py:92, 162`. | Falta la demostración en una máquina limpia, con solo Docker y sin `.env`: `docker compose up -d --build`, todos los servicios `healthy`, 200 en `/api/v1/health`, 301 de HTTP a HTTPS, flujo en el navegador y un reinicio. Es también el criterio 5. |
| RNF-POR-02 | Parcial | `Settings` sin valores por defecto; plantilla del proxy con variables. `test_configuracion.py:57, 66, 109`. | `CE_HOST`, `CE_PUERTO` y `CE_ENTORNO` son obligatorias y nada las lee: la dirección y el puerto están fijados en el Dockerfile, en compose y en el proxy. Las diferencias entre entornos (Tabla 26) se aplican con superposiciones de compose, no con variables. |
| RNF-POR-04 | Parcial | Solo volúmenes con nombre o rutas relativas; todo dentro de la imagen. `test_despliegue.py:213, 483`. | La parte D, con los mismos pasos que RNF-POR-01. La prueba de `:213` no revisa las superposiciones de compose. |

### 4.7.7 Internacionalización y formato numérico

| Requisito | Veredicto | Evidencia | Qué falta |
|---|---|---|---|
| RNF-I18N-02 | Parcial | Punto decimal sin configuración regional en la pantalla, la API, el PDF y los gráficos. `test_esquemas_api.py:106`; `test_rutas_rejilla.py:301`; `test_exportacion.py:292, 433`. | La hoja «Datos» del XLSX exporta «74,5» como texto (véase RF-OUT-05). Tampoco hay una prueba directa del separador en las figuras. |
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

## Decisiones que la ERS deja abiertas

En estos puntos la ERS es ambigua, se contradice o el código tomó una interpretación que conviene
confirmar. Según las reglas del proyecto, no se corrigen sin respuesta.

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

- **Documentación de la fiabilidad.** `README.md`, el `Dockerfile` y `app/api/health.py` dicen que
  Docker reinicia el contenedor con la comprobación fallida y que el proxy deja de enviarle
  peticiones. Con docker compose no ocurre ninguna de las dos cosas (RNF-FIA-02).
- **Botones de `/cuenta`.** «Abrir» y «Recalcular» apuntan a `#tarjetas`, que esa página no tiene:
  no hacen nada (RF-SES-05 y RF-SES-07, prioridad B).
- **Recuentos en el XLSX.** La hoja de estadísticos no lleva n ni n omitido (Tabla 16). Escribe
  «Marca de clase» también en las tablas por valores, y la primera columna se titula «Categoría»
  en una métrica discreta (RF-FRE-01).
- **Explicación con la regla 2ᵏ.** Cuando el código añade clases, la sustitución sigue diciendo «k =
  2».
- **Coeficiente de variación.** «Variable de razón» no se puede comprobar, porque la Tabla 15 no
  distingue intervalo de razón (incoherencia de la propia ERS).
- **Paleta de los gráficos.** El contraste de 3:1 de RF-GRA-08 se cumple contra el borde, no entre
  series contiguas (prioridad B).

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
| RF-SES-04 · cuentas con enlace | B | Implementado; desactivado por defecto |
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
