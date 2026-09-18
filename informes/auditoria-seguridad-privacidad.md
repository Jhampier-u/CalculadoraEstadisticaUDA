# Auditoría de seguridad y privacidad (E-27)

Calculadora Estadística UDA · 16 de septiembre de 2026 · ERS v1.3, apartados 4.7.2 y 4.7.3

## Alcance y método

Los catorce requisitos de los apartados 4.7.2 (RNF-SEG-01 a RNF-SEG-07) y 4.7.3 (RNF-PRI-01 a
RNF-PRI-07). El encargo era auditar y corregir, sin añadir funcionalidad.

Cada requisito se ha comprobado de tres maneras, y ninguno se da por cumplido con menos de dos:

1. **Lectura del código**: todas las consultas a MongoDB, todos los modelos de entrada, todas las
   llamadas al registro, todas las cookies, las plantillas y la configuración del despliegue.
2. **Pruebas automáticas**, escritas antes de cada corrección y vistas fallar.
3. **Verificación en vivo** del despliegue del E-26 construido desde cero: peticiones a través del
   proxy real con TLS, el navegador, los registros de los contenedores, un sondeo de las
   conexiones TCP abiertas desde el contenedor de la aplicación y el registro de red del propio
   Chromium.

## Resumen

| Requisito | Prioridad | Antes del E-27 | Ahora |
|---|---|---|---|
| RNF-SEG-01 · ASVS 4.0 nivel 1 | A | Seis fallos: falsificación del acceso por enlace, caché de datos del usuario, testigo sin renovar al entrar, cookie de administración sin `Secure`, sesiones que no se cerraban en el servidor y enlaces sin freno por dirección | Corregidos |
| RNF-SEG-02 · validación en el servidor | A | Cumplía | Sin cambios |
| RNF-SEG-03 · archivos importados | A | Cumplía | Sin cambios |
| RNF-SEG-04 · inyección de operadores | A | Cumplía | Sin cambios |
| RNF-SEG-05 · testigo y cookie de sesión | A | Cookie de administración y del recorrido sin `Secure` | Corregido |
| RNF-SEG-06 · sin trazas ni versiones | A | Cumplía | Sin cambios |
| RNF-SEG-07 · análisis de vulnerabilidades | B | **No existía** | Implantado |
| RNF-PRI-01 · minimización | A | El proxy registraba la dirección IP y la URL completa | Corregido |
| RNF-PRI-02 · borrado al caducar | A | Cumplía | Sin cambios |
| RNF-PRI-03 · aviso de privacidad | A | **No existía** | Implantado |
| RNF-PRI-04 · acceso, eliminación y portabilidad | A | **Faltaba la portabilidad** | Implantada |
| RNF-PRI-05 · sin terceros | A | **La documentación llamaba a dos terceros y Chromium a Google** | Corregido |
| RNF-PRI-06 · sin uso secundario | A | Cumplía | Sin cambios |
| RNF-PRI-07 · copias cifradas, misma conservación | B | Las copias guardaban 7 días datos que viven 24 horas | Corregido |

Además, auditando el registro del proxy apareció un defecto del E-26 fuera de estos catorce: **detrás
del proxy, el límite de peticiones de RF-API-05 era uno solo para todos los usuarios**. Corregido.

## Hallazgos corregidos

### 1. La documentación de la interfaz llamaba a dos terceros y además no funcionaba

RNF-PRI-05 (A) y RF-API-01 (A).

- **Encontrado.** FastAPI sirve `/api/v1/docs` con Swagger UI desde `cdn.jsdelivr.net` y el icono
  desde `fastapi.tiangolo.com`: abrir la documentación contaba a los dos quién lo hacía. Con la
  política de contenidos del E-26, además, la página salía en blanco. Las pruebas no lo veían:
  miraban los recursos, no el `<script>` en línea con el que FastAPI arranca Swagger, que la
  política bloquea. Lo detectó el navegador: `Executing inline script violates … 'script-src 'self''`.
- **Corregido.** Swagger UI 5.32.15 (Apache-2.0) copiado al repositorio con tu autorización, con su
  licencia y la huella SHA-256 de sus dos archivos comprobada en las pruebas; página propia
  ([`app/pages/api_docs.py`](../app/pages/api_docs.py)) con plantilla y arranque en
  [`app/static/js/documentacion.js`](../app/static/js/documentacion.js), que además desactiva la
  consulta a `validator.swagger.io`.
- **Evidencia.** En el navegador, bajo la política de contenidos: 12 operaciones en 7 grupos y los
  cuatro recursos del propio servidor (`swagger-ui-5.32.15.min.css`, `swagger-ui-5.32.15.min.js`,
  `documentacion.js`, `openapi.json`), ninguno de fuera. Pruebas:
  `test_la_documentacion_no_pide_nada_a_ningun_tercero`, `test_ninguna_pagina_lleva_scripts_en_linea`
  (cinco páginas), `test_swagger_no_consulta_al_validador_de_fuera`.

### 2. El Chromium de Kaleido llamaba a Google

RNF-PRI-05 (A).

- **Encontrado.** Un sondeo de `/proc/net/tcp` dentro del contenedor, mientras se dibujaban
  gráficos, registró **12 conexiones a servidores de Google**, entre ellas al puerto 5228 de
  mensajería. El registro de red del propio Chromium dio los destinos:
  `android.clients.google.com/c2dm/register3` (12) y `/checkin` (3), `www.google.com` (11),
  `clients2.google.com/time` (4) y `accounts.google.com/ListAccounts` (3). La causa: el paquete de
  Debian exporta las claves de API que Google le asignó y activa las extensiones remotas, lo que a
  su vez impide que su lanzador añada `--disable-background-networking`. Ningún dato de usuario
  viajaba, pero el sistema incorporaba sin saberlo un servicio externo.
- **Tres intentos, medidos.** Borrar las claves y añadir banderas de fondo dejó 10 conexiones.
  Añadir un proxy muerto dejó 0 conexiones TCP, pero Chromium seguía pidiendo resolver los cuatro
  nombres, y solo fallaba porque las consultas agotaban el tiempo: una protección que depende de un
  fallo no vale.
- **Corregido.** El Dockerfile borra `/etc/chromium.d/apikeys` y `/etc/chromium.d/extensions`, y
  Kaleido arranca Chromium con [`scripts/chromium`](../scripts/chromium):
  `--host-resolver-rules=MAP * ~NOTFOUND` (ningún nombre se resuelve, ni se pregunta al DNS) y un
  proxy en un puerto donde no escucha nadie. Chromium no necesita red: Kaleido le habla por tubería y
  plotly.js se carga como archivo. Las banderas van en un lanzador propio porque el de Debian vacía
  `CHROMIUM_FLAGS` al empezar y lo expande sin comillas.
- **Evidencia.** Registro de red de Chromium: 0 intentos de resolución DNS (con solo el proxy
  muerto eran 12, con 28 tiempos agotados) y 0 conexiones TCP. Sondeo del contenedor: «ninguna conexión fuera de las redes del
  despliegue». Las imágenes salen idénticas byte a byte a las de antes. Pruebas: seis en
  `tests/unit/test_despliegue.py`, entre ellas `test_el_lanzador_no_deja_resolver_ningun_nombre_ni_conectar_con_nadie`.
- **Queda.** Chromium hace un `connect` UDP a `[2001:4860:4860::8888]:443` para saber si hay ruta
  IPv6. Un `connect` UDP no envía ningún paquete; se deja constancia.

### 3. Las copias de seguridad guardaban días lo que la base borra en 24 horas

RNF-PRI-07 (B) y regla invariable 5 del proyecto.

- **Encontrado.** Las copias del E-26 copiaban las colecciones enteras y se conservan 7 días: el
  trabajo de una sesión anónima, que la base borra a las 24 horas, sobrevivía una semana en la copia.
  Eso no es «la misma política de conservación».
- **Corregido.** [`app/repositories/backup.py`](../app/repositories/backup.py) copia solo lo que no
  caduca (`{"expiraEn": None}`, que en MongoDB también encuentra los documentos sin ese campo): las
  cuentas con sus datos, el catálogo, el tutorial y la auditoría.
- **Evidencia.** En vivo: la base tenía 18 documentos anónimos en `conjuntos_datos` y la copia
  cifrada llevaba 0, con el catálogo (24) y el tutorial (37) enteros. Pruebas:
  `test_la_copia_no_lleva_nada_de_las_sesiones_anonimas` y la del script, contra MongoDB.
- **Cambia dos pruebas aprobadas** (E-15 y E-26), que comparaban la base restaurada con la base
  entera: ahora la comparan con lo que no caduca y comprueban que lo que caduca no está.

### 4. Quien mandaba su propio enlace de acceso a otra persona se quedaba con su trabajo

RNF-SEG-01 (A), ASVS 4.0 V4.2.2.

- **Encontrado.** El enlace de un solo uso abría la sesión en cualquier navegador, y al abrirla la
  aplicación pasa a la cuenta el trabajo anónimo de ese navegador. Pidiendo un enlace para su
  cuenta y enviándoselo a otra persona («mira este análisis»), un atacante la metía en su cuenta y se
  llevaba lo que tuviera abierto.
- **Corregido.** Pedir el enlace deja en ese navegador una marca (`__Host-ce_enlace`: HMAC de la
  huella del enlace con la clave de sesión, 30 minutos). Usarlo sin la marca ni entra ni gasta el
  enlace, y explica que se abra en el navegador desde el que se pidió.
- **Evidencia.** `test_un_enlace_abierto_en_otro_navegador_no_entra_ni_se_lleva_el_trabajo_de_nadie`:
  la víctima recibe 400, no se le crea sesión, su conjunto sigue siendo de su sesión anónima, y el
  mismo enlace sigue valiendo en el navegador que lo pidió.

### 5. El proxy registraba la dirección IP y la URL completa

RNF-PRI-01 (A) y RNF-FIA-04 (A).

- **Encontrado.** El formato de registro de serie de Nginx empieza por la dirección del cliente y
  sigue con la línea de la petición, que lleva el enlace de acceso en la consulta
  (`/cuenta/verificar?testigo=…`) y los nombres que el usuario da a sus variables en la ruta. Desde
  el E-28 el testigo ya no va en la consulta, sino en el fragmento del enlace, que el navegador no
  envía (ASVS 4.0.3 V8.3.1).
- **Corregido.** Formato propio en JSON con el momento, el código, la duración y el identificador
  de correlación, que el proxy pasa a la aplicación como `X-Request-ID`; `error_log` a nivel `crit`,
  porque por debajo Nginx añade a cada error la dirección y la línea de la petición.
- **Evidencia.** En vivo: 13 líneas del proxy, 0 direcciones IP, 0 rutas; las 13 con el mismo
  identificador que la línea de la aplicación, que anota la plantilla de la ruta. Pruebas:
  `test_el_registro_del_proxy_no_escribe_datos_del_usuario` (14 variables de Nginx prohibidas).

### 6. Detrás del proxy, el límite de peticiones era uno para toda la Universidad

RF-API-05 (B). Encontrado al auditar el punto 5.

- **Encontrado.** Uvicorn solo cree la dirección de origen que le envía `127.0.0.1`, y el proxy es
  otro contenedor: todas las peticiones llegaban con la dirección del proxy. Reproducido en vivo con
  un límite de 8: una petición desde otra dirección recibía **429**.
- **Corregido.** `FORWARDED_ALLOW_IPS: "*"` en la aplicación, seguro porque su puerto no se publica,
  y el proxy escribe `X-Forwarded-For` con la dirección real en lugar de añadirla a la que traiga la
  petición: con `*`, Uvicorn toma la primera de la cabecera, que escribiría el cliente.
- **Evidencia.** En vivo: desde el anfitrión, 8 × 200 y la novena 429; con tres `X-Forwarded-For`
  falsas, 429 las tres; desde otra dirección, 200.

### 7. No había aviso de privacidad

RNF-PRI-03 (A).

- **Corregido.** `/privacidad`, enlazado desde la cabecera de la pantalla principal: qué se conserva
  (datos, cuenta, cookies técnicas, registros), cuánto tiempo (con el plazo configurado), con qué
  finalidad, los derechos y dónde ejercerlos, y el responsable. Tres frases del primer borrador
  decían más de lo que hace el código y se corrigieron antes de darlas por buenas.
- **Evidencia.** `test_la_pantalla_principal_lleva_al_aviso_de_privacidad`,
  `test_el_aviso_dice_que_se_conserva_cuanto_tiempo_y_con_que_finalidad`; en vivo a través del proxy.

### 8. No había portabilidad

RNF-PRI-04 (A).

- **Corregido.** `/cuenta/datos` descarga en JSON todo lo que el sistema guarda de quien lo pide,
  con cuenta o sin ella: el correo y la fecha de alta, cada conjunto con sus filas y cada análisis
  guardado con sus resultados. La ruta no admite decir de quién son los datos.
- **Evidencia.** `test_criterio_de_cierre_el_titular_se_lleva_todos_sus_datos`,
  `test_la_descarga_no_deja_ver_lo_de_otro`; en vivo, las filas cargadas vuelven idénticas.

### 9. No había análisis de vulnerabilidades

RNF-SEG-07 (B).

- **Corregido.** [`scripts/vulnerabilidades.py`](../scripts/vulnerabilidades.py) consulta la base
  pública OSV por todo lo instalado, transitivo incluido, y por el código de terceros que se sirve al
  navegador; un archivo `.min.js` nuevo sin su entrada detiene el análisis, y no poder consultar
  también es un fallo. Tarea `vulnerabilidades`, dentro de `todo`, y comprobación continua en
  [`.github/workflows/comprobacion.yml`](../.github/workflows/comprobacion.yml), con las acciones
  fijadas por commit y una ejecución semanal.
- **Evidencia.** 69 paquetes (66 de Python y 3 del navegador), sin vulnerabilidades conocidas. El
  análisis detecta las que sí existen: jinja2 2.10 da 12 avisos y swagger-ui-dist 3.0.0, 2.

### 10. Los datos del usuario podían quedarse en la caché del navegador

RNF-SEG-01 (A), ASVS 4.0 V8.2.1.

- **Corregido.** Toda respuesta salvo las de `/static` lleva `Cache-Control: no-store`. En una sala
  de cómputo, «atrás» ya no enseña lo del usuario anterior.

### 11. Sesiones: testigo sin renovar y cookies que podían viajar en claro

RNF-SEG-01 y RNF-SEG-05 (A), ASVS 4.0 V3.2.1.

- **Corregido.** Al entrar se emite un testigo de sesión nuevo. La cookie de administración es
  `__Secure-ce_admin` y `Secure` siempre: antes solo lo era si la URL pública era https, así que en
  el entorno de desarrollo la sesión de administración viajaba en claro (comprobado devolviendo el
  código antiguo: `ce_admin=…; httponly; max-age=28800; path=/admin; samesite=strict`). La del
  recorrido guiado también es `Secure`.

### 12. Salir no cerraba la sesión en el servidor

RNF-SEG-01 (A), ASVS 4.0 V3.3.1. Figuraba como riesgo en la primera versión de este informe.

- **Encontrado.** Las sesiones de cuenta y de administración eran cookies firmadas sin estado:
  salir las borraba del navegador, pero una copia seguía valiendo hasta caducar, 30 días en una
  cuenta y 8 horas en la administración.
- **Corregido.** Cada usuario tiene una generación de sesión, firmada dentro de la cookie. Salir la
  sube, y [`RevokedSessionMiddleware`](../app/middleware.py) compara en cada petición la de la
  cookie con la de la base: si no coinciden, o el usuario ya no existe, la cookie se quita de la
  petición y la respuesta la borra. Salir cierra la sesión en todos los navegadores del usuario.
- **Evidencia.** `test_salir_invalida_la_sesion_tambien_en_una_copia_de_la_cookie`: con la copia,
  la cuenta no aparece, `/cuenta/datos` no la reconoce y la respuesta envía el borrado con los
  mismos atributos; `test_salir_de_la_administracion_invalida_una_copia_de_la_cookie`;
  `test_la_sesion_lleva_firmada_su_generacion` (retocar la generación invalida la firma).

### 13. Se podían pedir enlaces sin freno para una misma dirección

RNF-SEG-01 (A), ASVS 4.0 V2.2.1. Figuraba como riesgo en la primera versión de este informe.

- **Encontrado.** El único límite era el de peticiones por dirección de origen. Se podía llenar de
  correos el buzón de otra persona y anularle cada pocos segundos el enlace que acababa de pedir.
- **Corregido.** Un enlace por dirección cada 60 segundos. La comprobación va en la misma
  escritura que guarda el enlace, así que dos peticiones simultáneas no envían dos correos, y la
  que llega antes de tiempo no anula el enlace pendiente.
- **Evidencia.** `test_no_se_puede_pedir_otro_enlace_para_la_misma_direccion_antes_de_un_minuto`,
  `test_el_limite_de_enlaces_es_por_direccion`. En el navegador: el segundo intento muestra «Ya le
  enviamos un enlace hace un momento…» y el enlace guardado no cambia.
- **Cambia una prueba aprobada** del E-25, `test_pedir_el_enlace_dos_veces_invalida_el_anterior`,
  que ahora adelanta el reloj dos minutos entre las dos peticiones.

### 14. Los avisos del panel de cuenta no llegaban a verse

Defecto del E-25, encontrado al preparar el hallazgo 13.

- **Encontrado.** El panel de cuenta responde con 422 a un correo no institucional y con 503 si la
  base no responde, pero HTMX no pinta por defecto las respuestas de error, y solo la rejilla
  tenía código para forzarlo. En el navegador, el aviso llegaba y no se veía.
- **Corregido.** [`app/static/js/cuenta.js`](../app/static/js/cuenta.js) pinta el HTML que devuelven
  las rutas de cuenta con 422, 429 y 503. Cualquier otro error sigue siendo un error.
- **Evidencia.** En el navegador, con la aplicación, MongoDB y un buzón SMTP de pruebas: aparece
  «Use su correo de la Universidad del Azuay, terminado en uazuay.edu.ec.».

## Requisito por requisito

### RNF-SEG-01 · OWASP ASVS 4.0, nivel 1 (A)

Recorridos los capítulos aplicables del nivel 1. Autenticación sin contraseñas (V2.1 no aplica):
enlace de un solo uso de 256 bits, guardado como huella y consumido en una sola escritura. Gestión de
sesiones (V3): testigo de 256 bits, cookies `HttpOnly`, `Secure`, `SameSite` y prefijo `__Host-` o
`__Secure-`, renovación al entrar, cierre de sesión que invalida la cookie en el servidor. Control de acceso (V4): todas las consultas de
conjuntos y análisis filtran por propietario, y el enlace queda ligado al navegador. Validación y
codificación (V5): modelos tipados, escape automático de Jinja2, MathML reconstruido con lista de
permitidos, celdas con aspecto de fórmula neutralizadas en XLSX. Errores y registro (V7), protección
de datos (V8: `no-store`), comunicaciones (V9: TLS 1.2 y 1.3, rechazo de TLS 1.1 con alerta 70),
archivos (V12) y configuración (V14: cabeceras, dependencias). Anti-automatización (V2.2.1): un enlace por dirección cada minuto. Corregidos los hallazgos 4,
10, 11, 12 y 13.

### RNF-SEG-02 · Validación en el servidor (A)

Toda ruta recibe su entrada a través de un modelo pydantic tipado (`Form()`, `Query()`, cuerpo JSON);
ninguna lee `request.form()`, `request.json()` ni `request.query_params` a mano. Los documentos se
validan otra vez antes de escribirse (`extra="forbid"`, `StrictStr`). Evidencia:
`test_un_error_de_validacion_devuelve_codigo_mensaje_y_detalles`,
`test_el_formulario_de_importacion_no_acepta_campos_no_declarados`.

### RNF-SEG-03 · Archivos importados (A)

Directorio temporal propio de la petición, borrado al terminar con o sin error; de un XLSX solo se
leen valores guardados, sin evaluar fórmulas, seguir vínculos ni cargar macros; `.xlsm` rechazado;
bombas de entidades XML y de descompresión rechazadas antes de abrir. Evidencia en
`tests/integration/test_importacion_archivos.py`: `test_ningun_archivo_temporal_sobrevive_a_la_peticion`,
`test_de_un_xlsx_solo_se_leen_los_valores_guardados_sin_ejecutar_formulas`,
`test_una_bomba_de_entidades_xml_se_rechaza_sin_expandirse`,
`test_un_libro_que_se_descomprime_en_exceso_se_rechaza_antes_de_abrirlo`.

### RNF-SEG-04 · Inyección de operadores (A)

Revisadas las 64 llamadas a MongoDB de `app/repositories/`: todas con claves literales y valores
tipados; ninguna escritura fuera de los repositorios. Un propietario `{"$ne": ""}` no encuentra nada
y un nombre de columna `$where` se guarda como dato. Evidencia:
`tests/integration/test_persistencia.py`, líneas 218 y 227.

### RNF-SEG-05 · Testigo y cookie de sesión (A)

`secrets.token_urlsafe(32)`, 256 bits frente a los 128 exigidos; todas las cookies `HttpOnly`,
`Secure` y `SameSite`. Corregido el hallazgo 11. Evidencia:
`test_la_cookie_de_sesion_cumple_lo_que_pide_la_norma`, `test_la_marca_del_enlace_cumple_lo_que_pide_la_norma`,
`test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo`,
`test_toda_cookie_de_la_aplicacion_es_segura_y_no_la_lee_ningun_script`,
`test_entrar_renueva_el_testigo_de_la_sesion`.

### RNF-SEG-06 · Sin trazas, rutas ni versiones (A)

Manejadores únicos con `{codigo, mensaje, detalles}` y el mensaje de los recursos; la excepción se
registra por tipo y lugar, nunca por su mensaje. Uvicorn con `--no-server-header`, Nginx con
`server_tokens off` (su página de 413, vista en vivo, dice «nginx», sin versión). Evidencia:
`test_una_excepcion_no_controlada_no_filtra_la_traza`,
`test_otro_error_http_se_explica_con_su_causa_y_su_accion`; en vivo, cabecera
`Server: nginx`.

> **Cita corregida el 17 de septiembre de 2026.** Decía
> `test_otro_error_http_usa_la_misma_estructura_sin_el_detalle_de_la_biblioteca`, que ya no existe:
> WP5 la renombró al añadirle la causa y la acción de RF-IUS-07.

### RNF-SEG-07 · Análisis de vulnerabilidades en cada integración (B)

Hallazgo 9.

### RNF-PRI-01 · Minimización (A)

De una cuenta se guardan el correo, si está verificado, el rol y la fecha de alta; nada más. En los
registros: la aplicación anota la plantilla de la ruta, nunca la ruta real ni la dirección; el
registro de acceso de Uvicorn está desactivado; el límite de peticiones guarda direcciones solo en
memoria y un minuto. Revisadas todas las llamadas al registro: ninguna lleva correo, nombre de
conjunto ni valor de celda. Corregido el hallazgo 5.

### RNF-PRI-02 · Borrado automático al caducar (A)

Índice TTL `caducidad` sobre `expiraEn` en conjuntos y análisis; los bloques de filas llevan su
propia caducidad. Evidencia: `test_el_indice_ttl_borra_el_conjunto_anonimo_caducado_y_respeta_el_guardado`,
`test_la_rejilla_de_una_cuenta_sin_analisis_guardados_caduca_como_sin_cuenta`.

> **Cita corregida el 17 de septiembre de 2026.** Decía
> `test_lo_de_una_sesion_caduca_y_lo_de_una_cuenta_no`, que ya no existe, y que además describía la
> conducta anterior a la **decisión 16**: de una cuenta solo es permanente lo que se guarda, y lo
> demás caduca a las 24 horas igual que en una sesión anónima (RNF-PRI-03).

### RNF-PRI-03 · Aviso de privacidad (A)

Hallazgo 7.

### RNF-PRI-04 · Acceso, eliminación y portabilidad (A)

Acceso: la pantalla y «Mi cuenta». Eliminación: «Vaciar la rejilla» borra el conjunto con sus
análisis, y el borrado de la cuenta lo borra todo
(`test_criterio_de_cierre_borrar_la_cuenta_no_deja_rastro_en_tres_acciones`). Portabilidad:
hallazgo 8.

### RNF-PRI-05 · Sin terceros (A)

Corregidos los hallazgos 1 y 2. El frontend no tiene gestor de paquetes: el código de terceros son
tres archivos copiados al repositorio (htmx, plotly.js, Swagger UI), cada uno con su huella
comprobada. plotly.js contiene direcciones de mapas y de Chart Studio que la aplicación no usa; la
política de contenidos (`default-src 'self'`, `connect-src 'self'`) bloquearía cualquier petición a
ellas. Ninguno de los 66 paquetes de Python instalados es de telemetría ni de analítica.

### RNF-PRI-06 · Sin uso secundario (A)

Seis colecciones, las de la Tabla 22, y ninguna de uso; ninguna escritura en la base fuera de los
repositorios; ningún código que agregue datos de distintos usuarios. Lo que se carga solo lo leen el
cálculo pedido y su propietario.

### RNF-PRI-07 · Copias cifradas y con la misma conservación (B)

Cifrado del E-26 (AES-256 con sello HMAC-SHA256, 29 pruebas). Corregido el hallazgo 3.

## Riesgos que quedan

- **Restaurar una copia devuelve las cuentas borradas después de hacerla.** La aplicación no guarda
  quién se ha ido; documentado en el README.
- **Quien pida un enlace para la dirección de otra persona puede anularle el suyo una vez por
  minuto**, si coinciden. El freno del hallazgo 13 lo limita; evitarlo del todo exigiría guardar
  varios enlaces pendientes por dirección.
- ~~**La comprobación continua no se ha ejecutado en GitHub:** el repositorio no tiene remoto. Sus
  pasos son las tareas que sí se han ejecutado aquí.~~ **Resuelto el 18 de septiembre de 2026:** el
  repositorio se publicó y el flujo «comprobación» pasó en verde sobre `2624d53`, con sus cinco pasos
  (RNF-SEG-07 y RNF-MAN-03).
- **`style-src 'unsafe-inline'`** sigue siendo necesario para plotly.js (decisión del E-26).

## Verificación ejecutada

```
python tasks.py todo
  revisar           171 archivos con formato, ruff sin avisos, mypy sin errores en 164 archivos
  probar            1932 passed
  integracion        252 passed
  vulnerabilidades  69 paquetes contra OSV, sin vulnerabilidades conocidas
python tasks.py cobertura
  2171 passed · core 100,00 % · app 95,78 %
```

Despliegue construido desde cero con la imagen definitiva, a través del proxy con TLS: documentación
sin terceros, `no-store` donde corresponde, aviso y descarga de datos, las cuatro cabeceras de
RF-COM-03, imágenes PNG y SVG, y ninguna conexión fuera de las redes del despliegue.

## Revisión E-28

La revisión de conformidad del E-28 ([`conformidad.md`](conformidad.md)) volvió sobre RNF-SEG-01 y
encontró que esta auditoría había dado por cumplido el nivel 1 de ASVS sin recorrerlo control a
control: el apartado «RNF-SEG-01» de arriba repasa capítulos, no requisitos, y se le escaparon
cinco controles que fallaban. Al hacer la matriz completa
([`asvs-nivel-1.md`](asvs-nivel-1.md), 125 controles de nivel 1 de ASVS 4.0.3) aparecieron siete
más (V2.2.1, V2.7.2, V3.4.4, V8.3.3, V12.5.1, V14.4.1 y V14.4.7), además de los dos que ya habían
señalado las decisiones 4 y 12 del E-28 (V3.2.2 y V2.5.4). Todos están corregidos, con una prueba
escrita antes de la corrección y vista fallar.

### Lo que el E-27 no detectó

| Control | Qué fallaba | Por qué no se vio | Corrección | Pruebas |
|---|---|---|---|---|
| V4.2.2, V13.2.3 | **No había protección contra CSRF.** `SameSite=Lax` no frena una página de otro subdominio de uazuay.edu.ec, que es el mismo sitio: podía borrar la cuenta de quien la visitara | El hallazgo 4 trató la falsificación del acceso por enlace, y se dio por hecho que `SameSite` cubría lo demás | `CrossOriginMiddleware` (`app/security.py`): en toda petición que modifica algo, `Sec-Fetch-Site` tiene que ser `same-origin` o `none`; sin ella, `Origin` tiene que ser el de `CE_URL_BASE` o el de la propia petición; sin ninguna de las dos no es un navegador y se atiende. 403 `origen_no_permitido` | `test_seguridad_asvs.py`: `test_una_peticion_de_otro_sitio_se_rechaza`, `test_una_peticion_de_un_subdominio_hermano_se_rechaza`, `test_sin_sec_fetch_site_se_decide_por_el_origin`, `test_una_lectura_nunca_se_rechaza_por_su_origen`; `test_seguridad_cuentas.py`: `test_otra_web_de_la_universidad_no_puede_borrar_la_cuenta` |
| V4.3.1 | **La administración no tenía doble factor**: bastaba la clave compartida | Se consideró una puerta provisional pendiente de las cuentas | Decisión 12: cuenta institucional con el rol de administrador, que da `CE_ADMIN_CORREO`, y clave de administración. La sesión de administración va ligada a la cuenta | `test_rutas_admin.py`: `test_sin_cuenta_no_se_entra_ni_con_la_clave`, `test_con_una_cuenta_sin_el_rol_tampoco`, `test_con_el_rol_y_una_clave_equivocada_no_se_entra`, `test_sin_registro_de_cuentas_no_hay_administracion`, `test_la_administracion_queda_ligada_a_la_cuenta_que_la_abrio` |
| V3.3.1 | **Salir no borraba la cookie** en el navegador: las rutas de salir la borraban sin `Secure`, y el navegador no borra así una cookie `__Host-`. Y con MongoDB caído, salir decía que se había salido sin revocar nada | El hallazgo 12 comprobó el borrado que hace el middleware, que sí llevaba los atributos, y el almacén de cookies del cliente de pruebas no aplica los prefijos | Borrado con los mismos atributos con que se puso (`deletion_options` en `app/sessions.py`); si la revocación falla o la sesión no se pudo comprobar, 503 sin borrar la cookie | `test_salir_borra_la_cookie_con_los_mismos_atributos_con_que_se_puso`, `test_salir_borra_las_dos_cookies_con_los_atributos_con_que_se_pusieron`, sobre la cabecera tal como llega; `test_salir_de_la_cuenta_sin_base_de_datos_no_finge_que_se_ha_salido`, `test_salir_de_la_administracion_sin_base_de_datos_no_finge_que_se_ha_salido` (sin servicios); `test_salir_sin_poder_cerrar_la_sesion_en_el_servidor_no_finge_que_se_ha_salido` (cuenta y administración) |
| V8.2.3 | **Salir no retiraba de la pantalla lo de la cuenta**: solo se repintaba el panel, y la rejilla y el lienzo seguían a la vista | Se revisó la caché (V8.2.1), no el DOM | `HX-Redirect: /` al salir; borrar la cuenta sustituye la página entera | `test_salir_vuelve_a_cargar_la_pantalla_entera_como_anonima`, `test_borrar_la_cuenta_retira_de_la_pantalla_todo_lo_de_la_cuenta` |
| V14.4.2 | **Las respuestas JSON de la interfaz no llevaban `Content-Disposition`** | V14 se revisó por las cabeceras del proxy | `ResponseHeadersMiddleware`: `attachment; filename="api.json"` en toda respuesta JSON de `/api/`, también las de error y el error interno, salvo las que ya dicen su nombre | `test_toda_respuesta_json_de_la_api_se_descarga_como_archivo` y cinco más en `test_seguridad_asvs.py`; `test_una_exportacion_de_la_interfaz_conserva_su_nombre_de_archivo` |

### Lo que salió al recorrer la matriz

| Control | Qué fallaba | Corrección | Pruebas |
|---|---|---|---|
| V3.2.2, RNF-SEG-05 | Las sesiones de cuenta y de administración no llevaban ningún testigo aleatorio: `usuario:generación:caducidad:firma` | Decisión 4: aleatorio de 256 bits en cada sesión, cubierto por la firma y validado al leerla; la revocación por generación sigue igual. Al arrancar se rechazan las claves de ejemplo, cortas o poco variadas | `test_sesiones.py`: `test_dos_entradas_dan_cookies_distintas`, `test_la_cookie_lleva_un_aleatorio_de_256_bits`, `test_alterar_el_aleatorio_invalida_la_cookie`; `test_configuracion.py`: `test_una_clave_de_ejemplo_se_rechaza_al_arrancar` y siguientes |
| V3.4.4 | La cookie de administración llevaba `__Secure-` con `Path=/admin`, y el control pide `__Host-` | `__Host-ce_admin`, `Path=/`, `SameSite=Strict` | `test_la_cookie_lleva_el_prefijo_que_impide_fijarla_desde_otro_subdominio`, `test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo` |
| V2.5.4 | Existía una cuenta compartida: la de administración, creada con `CE_ADMIN_CORREO` y usada por todos los que sabían la clave | Desaparece (decisión 12); la auditoría guarda el correo de la persona | `test_la_auditoria_guarda_el_correo_de_quien_cambia` |
| V2.2.1 | La clave de administración solo tenía el límite por dirección, 120 peticiones por minuto; y una clave con caracteres fuera de ASCII daba 500 | Diez intentos fallidos por cuenta en una hora; la clave se compara por su huella | `test_la_clave_no_se_puede_probar_sin_freno`, `test_una_clave_que_no_es_ascii_no_rompe_la_puerta` |
| V2.7.2 | El enlace de acceso valía 30 minutos; un código fuera de banda, 10 | `VERIFICATION_MINUTES = 10` | `test_el_enlace_de_acceso_caduca_a_los_diez_minutos` |
| V8.3.3 | El formulario donde se da el correo no decía qué se guarda | Texto claro y enlace al aviso; el aviso dice además que la auditoría guarda el correo de quien administra | `test_quien_pide_el_enlace_lee_antes_que_se_guarda_de_su_correo` |
| V12.5.1 | `/static` servía cualquier archivo del directorio, también los ocultos | Solo hojas de estilos, scripts, SVG y licencias | `test_static_solo_sirve_las_extensiones_de_la_pantalla`, `test_static_no_sirve_ocultos_ni_directorios` |
| V14.4.1, V14.4.7 | Los SVG salían sin juego de caracteres, y faltaba `X-Frame-Options` junto a `frame-ancestors` | Los añade `ResponseHeadersMiddleware` | `test_lo_que_es_xml_declara_su_juego_de_caracteres`, `test_ninguna_respuesta_se_deja_enmarcar` |

### Lo que queda abierto

Nada de lo que se sabe que falla queda sin corregir, pero el nivel 1 no se puede dar por cerrado
todavía (criterio 8 del apartado 7.4):

- **Tres salvedades que hay que decidir**, explicadas en la matriz: el correo como único factor de
  una cuenta (V2.2.2, V2.7.1), que ASVS no admite como autenticador fuera de banda aunque RF-SES-04
  lo pide; y lo que viaja en la dirección (V8.3.1): el testigo del enlace de acceso y los nombres de
  variables en dos fragmentos de lectura y en la ruta de la Tabla 14.
- **Cuatro comprobaciones del despliegue**: cifrado de la entrega del correo institucional (V2.7.4),
  autenticación de MongoDB (V4.1.3, RNF-BDD-05, en otro paquete del E-28), cifrados de TLS 1.2 con
  una herramienta como testssl.sh (V9.1.2) y el DNS del nombre del servicio (V10.3.3).
- **Una demostración en el navegador**: Swagger UI con `Content-Disposition` en `openapi.json`,
  salir con datos en la rejilla y la entrada en la administración con los dos factores.
- **La lista de controles** se ha construido con ASVS 4.0.3 sin poder descargar su archivo oficial
  en este entorno: conviene cotejarla con la columna L1 del CSV de OWASP.
