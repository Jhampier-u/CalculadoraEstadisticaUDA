# OWASP ASVS 4.0.3, nivel 1: matriz control a control

Calculadora Estadística UDA · 16 de septiembre de 2026 · ERS v1.3, RNF-SEG-01 y criterio 8 del
apartado 7.4

RNF-SEG-01 pide cumplir el nivel 1 de OWASP ASVS 4.0, y el criterio 8 de aceptación, que ninguna
revisión de seguridad detecte incumplimientos de ese nivel. La revisión de conformidad del E-28
([`conformidad.md`](conformidad.md)) encontró cinco controles que fallaban y pidió esta matriz: cada
control de nivel 1, uno por fila, con lo que exige, si aplica, en qué estado está y con qué se
demuestra.

## Cómo leerla

- **Versión.** ASVS 4.0.3 (octubre de 2021), la última de la serie 4.0 que cita la ERS. Están todos
  los requisitos marcados para el nivel 1, de V1 a V14. Los que la propia norma da por eliminados
  en la 4.0.3 (4.1.4, 13.1.2, 13.2.4 y 14.3.1, duplicados de otros) no tienen fila.
- **Requisito.** Resumido con palabras propias; el texto exacto es el de la norma.
- **Estado.**
  - **Cumple**: con la evidencia citada, una prueba automática o una inspección del código o de la
    configuración.
  - **Corregido E-28**: no se cumplía, se ha corregido en el paquete de seguridad del E-28 y la prueba
    citada lo demuestra (se escribió antes de corregirlo y se vio fallar).
  - **No aplica**: la aplicación no tiene lo que el control protege; se dice por qué.
  - **Salvedad**: se cumple lo que el control persigue, pero con una desviación de su letra que
    alguien tiene que aceptar o decidir. Se explica en [Salvedades](#salvedades).
  - **Pendiente**: no se puede demostrar desde el repositorio; se dice qué falta.
- **Evidencia.** Las pruebas se citan por su nombre y su archivo, sin número de línea. «Sin servicios»
  quiere decir que la prueba no necesita MongoDB; las demás se ejecutan con `-m integration`.

## Resumen

| Capítulo | Controles de nivel 1 | Cumple | Corregido E-28 | No aplica | Salvedad | Pendiente |
|---|---:|---:|---:|---:|---:|---:|
| V1 Arquitectura | 0 | — | — | — | — | — |
| V2 Autenticación | 27 | 6 | 3 | 17 | 0 | 1 |
| V3 Gestión de sesiones | 12 | 9 | 3 | 0 | 0 | 0 |
| V4 Control de acceso | 8 | 5 | 3 | 0 | 0 | 0 |
| V5 Validación, saneamiento y codificación | 27 | 23 | 0 | 4 | 0 | 0 |
| V6 Criptografía almacenada | 1 | 1 | 0 | 0 | 0 | 0 |
| V7 Errores y registro | 1 | 1 | 0 | 0 | 0 | 0 |
| V8 Protección de datos | 7 | 4 | 3 | 0 | 0 | 0 |
| V9 Comunicaciones | 3 | 2 | 1 | 0 | 0 | 0 |
| V10 Código malicioso | 3 | 1 | 0 | 1 | 0 | 1 |
| V11 Lógica de negocio | 5 | 5 | 0 | 0 | 0 | 0 |
| V12 Archivos y recursos | 10 | 7 | 2 | 1 | 0 | 0 |
| V13 API y servicios web | 6 | 4 | 1 | 1 | 0 | 0 |
| V14 Configuración | 15 | 11 | 3 | 1 | 0 | 0 |
| **Total** | **125** | **79** | **19** | **25** | **0** | **2** |

**No queda ningún incumplimiento conocido sin corregir.** El 16 de septiembre de 2026 se
decidieron las salvedades (ver [Salvedades](#salvedades)): S-1 se acepta con sus medidas, y S-2 se
corrige: ni el testigo del enlace ni los nombres de las variables viajan ya en la consulta. No queda
ninguna salvedad abierta. De las cuatro comprobaciones pendientes del despliegue, dos ya están hechas
(4.1.3, MongoDB con autenticación, y 9.1.2, cifrados fuertes, con el proxy real en contenedor); las
otras dos dependen de quien opera el correo y el DNS de la Universidad. Hasta que se hagan, el
criterio 8 no se puede dar por cerrado.

## V1 Arquitectura, diseño y modelado de amenazas

En ASVS 4.0.3 ningún requisito de V1 es de nivel 1: todos empiezan en el nivel 2. No hay filas.

## V2 Autenticación

La aplicación no tiene contraseñas de usuario. Se entra en una cuenta con un enlace de un solo uso
enviado al correo institucional (RF-SES-04), y en la administración, además, con la clave de
administración (decisión 12). Por eso la mayor parte de V2.1 y V2.5 no aplica.

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 2.1.1 | Contraseñas de usuario de al menos 12 caracteres | No: no hay contraseñas de usuario | No aplica | Acceso por enlace (`app/pages/accounts.py`). La clave de administración no la elige nadie: es configuración, de al menos 32 caracteres y comprobada al arrancar (`app/config.py`, `test_una_clave_de_menos_de_32_caracteres_se_rechaza`) |
| 2.1.2 | Admitir contraseñas de 64 caracteres o más | No: no hay contraseñas | No aplica | Ídem. El campo de la clave de administración admite 200 caracteres (`app/pages/admin.py`) |
| 2.1.3 | No truncar la contraseña | No | No aplica | Ídem. La clave se compara entera, por su huella SHA-256 (`_key_matches`) |
| 2.1.4 | Admitir cualquier carácter Unicode imprimible | No | No aplica | Ídem. Una clave con «ñ» ya no da 500 (`test_una_clave_que_no_es_ascii_no_rompe_la_puerta`) |
| 2.1.5 | Poder cambiar la contraseña | No | No aplica | No hay contraseñas que cambiar |
| 2.1.6 | Cambiarla pide la actual y la nueva | No | No aplica | Ídem |
| 2.1.7 | Rechazar contraseñas filtradas | No | No aplica | Ídem. Las claves de ejemplo publicadas en `.env.example` se rechazan al arrancar (`test_una_clave_de_ejemplo_se_rechaza_al_arrancar`) |
| 2.1.8 | Medidor de fortaleza | No | No aplica | Ídem |
| 2.1.9 | Sin reglas de composición | No | No aplica | Ídem |
| 2.1.10 | Sin rotación periódica obligatoria | No | No aplica | Ídem |
| 2.1.11 | Permitir pegar y los gestores de contraseñas | No | No aplica | Ídem. El campo de la clave es `type="password"` con `autocomplete="current-password"` y no bloquea el pegado (`app/templates/admin_entrar.html`) |
| 2.1.12 | Poder ver la contraseña enmascarada | No | No aplica | Ídem |
| 2.2.1 | Controles contra la automatización: no más de 100 intentos fallidos por hora sobre una cuenta | Sí | Corregido E-28 | Límite por dirección de origen (`test_el_limite_de_peticiones_se_aplica_por_direccion_de_origen`, sin servicios); un enlace por dirección de correo cada 60 s (`test_no_se_puede_pedir_otro_enlace_para_la_misma_direccion_antes_de_un_minuto`). **Faltaba** el límite por cuenta de la clave de administración: 10 fallos por hora (`KeyAttempts` en `app/pages/admin.py`; `test_la_clave_no_se_puede_probar_sin_freno`) |
| 2.2.2 | Autenticadores débiles, como el correo, solo como verificación secundaria, o con medidas que limiten el riesgo | Sí | Cumple | El correo es el único factor de una cuenta, por diseño de RF-SES-04, y el control lo admite con medidas que limiten el riesgo: enlace de 256 bits, un solo uso, 10 minutos, válido solo en el navegador que lo pidió, un envío por minuto por dirección y el testigo fuera de la dirección (8.3.1). El formulario y el correo dicen que solo vale en ese navegador (`test_el_correo_y_el_formulario_dicen_que_el_enlace_solo_vale_en_este_navegador`). Decisión en [S-1](#s-1-el-correo-como-autenticador-v222-v271) |
| 2.2.3 | Avisar al usuario de cambios en sus datos de autenticación | No: no hay credenciales que cambiar ni restablecer, y el correo de una cuenta no se puede modificar | No aplica | `app/repositories/users.py`: ninguna función cambia el correo |
| 2.3.1 | Códigos de activación generados al azar, de al menos 6 caracteres, que caduquen pronto y no se conviertan en contraseña | Sí: el enlace de acceso | Cumple | `secrets.token_urlsafe(32)`, solo se guarda su huella (`app/services/accounts.py`); un solo uso (`test_el_enlace_de_un_solo_uso_abre_la_sesion`); caduca a los 10 minutos (`test_el_enlace_de_acceso_caduca_a_los_diez_minutos`) |
| 2.5.1 | El secreto inicial o de recuperación no se envía en claro | Sí: el enlace | Cumple | El enlace no es una contraseña: vale una vez, 10 minutos y solo en el navegador que lo pidió (`test_un_enlace_abierto_en_otro_navegador_no_entra_ni_se_lleva_el_trabajo_de_nadie`). El correo sale cifrado con `smtp+starttls://` o `smtps://` (`test_el_mensaje_se_entrega_cifrando_la_conexion_y_autenticandose`); `smtp://` sin cifrar queda para un servidor local, y elegirlo es del despliegue |
| 2.5.2 | Sin pistas ni preguntas de seguridad | Sí | Cumple | No existen: el único dato de una cuenta es el correo y su alta (`test_documentos.py`, modelo `UserDocument` con `extra="forbid"`) |
| 2.5.3 | La recuperación no revela la contraseña actual | No: no hay contraseña | No aplica | — |
| 2.5.4 | Sin cuentas compartidas ni predeterminadas | Sí | Corregido E-28 | Hasta el E-28 existía la cuenta de administración compartida, creada con `CE_ADMIN_CORREO` y usada por todos los que sabían la clave (`admin_user`, eliminada). Ahora cada administrador entra con su cuenta y la auditoría guarda su correo (`test_la_auditoria_guarda_el_correo_de_quien_cambia`, `test_la_administracion_queda_ligada_a_la_cuenta_que_la_abrio`) |
| 2.5.5 | Avisar cuando cambia un factor de autenticación | No: no hay factores que cambiar | No aplica | La clave de administración es configuración del despliegue |
| 2.5.6 | Recuperación con un mecanismo seguro | No: no hay nada que recuperar; cada acceso es un enlace nuevo | No aplica | — |
| 2.7.1 | No ofrecer por defecto autenticadores fuera de banda en claro, como SMS o teléfono; ofrecer antes otros más fuertes | Sí, por analogía: el enlace llega por correo | Cumple | No se ofrecen SMS ni llamadas. El correo, que ASVS 4.0.3 no cuenta como autenticador fuera de banda, es un autenticador débil que se acepta con las medidas de 2.2.2. Decisión en [S-1](#s-1-el-correo-como-autenticador-v222-v271) |
| 2.7.2 | El código fuera de banda caduca a los 10 minutos | Sí, por analogía | Corregido E-28 | Valía 30 minutos. `VERIFICATION_MINUTES = 10` (`app/services/accounts.py`); `test_el_enlace_de_acceso_caduca_a_los_diez_minutos`, `test_el_enlace_de_acceso_vale_antes_de_los_diez_minutos` |
| 2.7.3 | El código vale una vez y solo para la petición original | Sí, por analogía | Cumple | `test_el_enlace_de_un_solo_uso_abre_la_sesion`; `test_un_enlace_abierto_en_otro_navegador_no_entra_ni_se_lleva_el_trabajo_de_nadie`; `test_pedir_el_enlace_dos_veces_invalida_el_anterior` |
| 2.7.4 | El canal fuera de banda es seguro e independiente | Sí, por analogía | Pendiente | El canal es el correo institucional, cifrado hasta el servidor de la Universidad si se configura `smtp+starttls://` o `smtps://` (`app/services/mail.py`). Que ese servidor entregue cifrado al buzón no se puede comprobar desde el repositorio: hay que confirmarlo con quien opera el correo |
| 2.8.1 | Los códigos de un solo uso basados en tiempo tienen una vida definida | No: no hay códigos TOTP | No aplica | El único secreto de un solo uso es el enlace, con vida de 10 minutos (2.7.2) |

## V3 Gestión de sesiones

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 3.1.1 | Los testigos de sesión nunca van en la URL | Sí | Cumple | Solo en cookies (`app/sessions.py`). El testigo del enlace de acceso no es de sesión: se gasta al entrar. Ver también 8.3.1 |
| 3.2.1 | Testigo de sesión nuevo al autenticarse | Sí | Cumple | `test_entrar_renueva_el_testigo_de_la_sesion`; la cookie de cuenta es distinta en cada entrada (`test_dos_entradas_dan_cookies_distintas`, sin servicios) |
| 3.2.2 | Al menos 64 bits de entropía | Sí | Corregido E-28 | La sesión anónima ya tenía 256 bits (`test_un_testigo_nuevo_tiene_256_bits_y_no_se_repite`). Las de cuenta y de administración no llevaban ningún aleatorio: ahora 256 bits (decisión 4; `test_la_cookie_lleva_un_aleatorio_de_256_bits`, `test_alterar_el_aleatorio_invalida_la_cookie`) |
| 3.2.3 | Testigos guardados en el navegador de forma segura | Sí | Cumple | Cookies `HttpOnly`, `Secure`, `SameSite` y `__Host-` (`test_toda_cookie_de_la_aplicacion_es_segura_y_no_la_lee_ningun_script`, `test_la_cookie_de_sesion_cumple_lo_que_pide_la_norma`) |
| 3.3.1 | Salir y caducar invalidan el testigo | Sí | Corregido E-28 | Revocación por generación del E-27 (`test_salir_invalida_la_sesion_tambien_en_una_copia_de_la_cookie`). **Fallaba**: el borrado de la cookie sin `Secure`, que el navegador ignora en una `__Host-`, y salir con MongoDB caído, que decía haber salido. `test_salir_borra_la_cookie_con_los_mismos_atributos_con_que_se_puso`, `test_salir_borra_las_dos_cookies_con_los_atributos_con_que_se_pusieron`, `test_salir_de_la_cuenta_sin_base_de_datos_no_finge_que_se_ha_salido` (sin servicios), `test_salir_sin_poder_cerrar_la_sesion_en_el_servidor_no_finge_que_se_ha_salido` (cuenta y administración), `test_al_salir_de_la_cuenta_cae_tambien_la_administracion` |
| 3.3.2 | Volver a autenticarse periódicamente: en el nivel 1, cada 30 días | Sí | Cumple | La sesión de cuenta dura 30 días firmados en la cookie (`ACCOUNT_DAYS`), la de administración 8 horas (`test_la_sesion_de_administrador_va_firmada_y_caduca`) |
| 3.4.1 | Cookies de sesión con `Secure` | Sí | Cumple | `test_toda_cookie_de_la_aplicacion_es_segura_y_no_la_lee_ningun_script`; `test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo` |
| 3.4.2 | Cookies de sesión con `HttpOnly` | Sí | Cumple | Ídem |
| 3.4.3 | Cookies de sesión con `SameSite` | Sí | Cumple | `Lax` la anónima y la de cuenta, `Strict` la de administración (`test_la_cookie_es_httponly_samesite_y_segura_siempre`) |
| 3.4.4 | Cookies de sesión con el prefijo `__Host-` | Sí | Corregido E-28 | La de administración llevaba `__Secure-` con `Path=/admin`. Ahora `__Host-ce_admin` con `Path=/` (`test_la_cookie_lleva_el_prefijo_que_impide_fijarla_desde_otro_subdominio`, `test_la_cookie_de_administracion_es_segura_tambien_en_desarrollo`) |
| 3.4.5 | Ruta de la cookie lo más precisa posible si el dominio se comparte con otras aplicaciones | Sí | Cumple | Las cookies `__Host-` no llevan dominio: el navegador solo las envía al servidor que las puso, no a otras aplicaciones de uazuay.edu.ec |
| 3.7.1 | Sesión válida o nueva verificación antes de operaciones delicadas | Sí | Cumple | Borrar la cuenta exige sesión y confirmación (`test_criterio_de_cierre_borrar_la_cuenta_no_deja_rastro_en_tres_acciones`); editar contenidos, los dos factores (`test_sin_sesion_no_se_guarda_nada`, `test_con_la_cuenta_pero_sin_la_clave_no_se_guarda_nada`) |

## V4 Control de acceso

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 4.1.1 | El control de acceso se aplica en el servidor | Sí | Cumple | Todas las comprobaciones están en las rutas y en los repositorios; el navegador no decide nada (`test_un_conjunto_se_guarda_y_solo_lo_recupera_su_propietario`) |
| 4.1.2 | El usuario no puede manipular los atributos en que se basa el control | Sí | Cumple | El propietario sale de la cookie firmada o de la huella HMAC del testigo; el rol, de la base y de la configuración (`test_la_descarga_no_deja_ver_lo_de_otro`, `test_una_cookie_manipulada_no_abre_el_panel`, `test_el_rol_se_asigna_al_entrar_y_se_retira_si_el_correo_deja_de_figurar`) |
| 4.1.3 | Mínimo privilegio | Sí | Corregido E-28 | En la aplicación: el administrador no ve datos ni análisis (`test_el_administrador_no_ve_los_datos_ni_los_analisis_de_nadie`, `test_las_paginas_de_administracion_no_saben_leer_datos_ni_analisis`) y el contenedor no es root (`Dockerfile`). **En la base de datos faltaba**: MongoDB funcionaba sin autenticación (RNF-BDD-05). Ahora arranca con `--auth` y la aplicación entra con un usuario que lee y escribe, pero no administra (`test_mongo_con_autenticacion.py`: `test_sin_credenciales_no_se_puede_leer_ni_escribir`, `test_el_usuario_de_la_aplicacion_no_administra_la_base`, `test_sin_autenticacion_en_la_orden_el_arranque_no_levanta_la_base`) |
| 4.1.5 | El control de acceso falla de forma segura | Sí | Cumple | Si MongoDB no responde, las sesiones firmadas no se usan (`RevokedSessionMiddleware`), la administración no se abre (`_gate`, 503) y salir no se da por hecho (`test_salir_de_la_administracion_sin_base_de_datos_no_finge_que_se_ha_salido`, sin servicios) |
| 4.2.1 | Protección frente a referencias directas a objetos ajenos | Sí | Cumple | Toda lectura filtra por propietario: para otro, no existe (`test_lo_de_una_cuenta_no_lo_ve_otra`, `test_un_conjunto_se_guarda_y_solo_lo_recupera_su_propietario`) |
| 4.2.2 | Protección fuerte frente a la falsificación de peticiones (CSRF) | Sí | Corregido E-28 | No la había. `CrossOriginMiddleware` (`app/security.py`): `Sec-Fetch-Site` o `Origin`. `test_una_peticion_de_otro_sitio_se_rechaza`, `test_una_peticion_de_un_subdominio_hermano_se_rechaza`, `test_sin_sec_fetch_site_se_decide_por_el_origin`, `test_la_propia_aplicacion_y_los_clientes_que_no_son_navegadores_se_atienden`, `test_una_lectura_nunca_se_rechaza_por_su_origen` (sin servicios); `test_otra_web_de_la_universidad_no_puede_borrar_la_cuenta` |
| 4.3.1 | Doble factor en las interfaces de administración | Sí | Corregido E-28 | Bastaba la clave. Ahora cuenta institucional con el rol y clave (decisión 12): `test_sin_cuenta_no_se_entra_ni_con_la_clave`, `test_con_una_cuenta_sin_el_rol_tampoco`, `test_con_el_rol_y_una_clave_equivocada_no_se_entra`, `test_con_el_rol_y_la_clave_se_abre_el_panel`, `test_sin_registro_de_cuentas_no_hay_administracion` |
| 4.3.2 | Sin listado de directorios ni metadatos de archivos (`.git`, `.DS_Store`) | Sí | Cumple | `/static` nunca listó directorios; desde el E-28 tampoco sirve archivos ocultos (12.5.1). `test_static_no_sirve_ocultos_ni_directorios`, `test_static_solo_sirve_las_extensiones_de_la_pantalla` (sin servicios) |

## V5 Validación, saneamiento y codificación

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 5.1.1 | Defensa frente a la contaminación de parámetros HTTP | Sí | Cumple | Toda entrada llega por un modelo pydantic tipado, que toma un solo valor por campo; un campo no declarado se rechaza (`test_ningun_modelo_de_entrada_acepta_campos_no_declarados`) |
| 5.1.2 | Protección frente a la asignación masiva | Sí | Cumple | `extra="forbid"` en las peticiones y en los documentos (`test_los_esquemas_de_entrada_prohiben_campos_no_declarados_a_cualquier_profundidad`, `test_el_formulario_de_importacion_no_acepta_campos_no_declarados`) |
| 5.1.3 | Validación positiva de toda entrada | Sí | Cumple | Tipos, patrones, rangos y longitudes en `app/schemas/` (`test_un_error_de_validacion_devuelve_codigo_mensaje_y_detalles`) |
| 5.1.4 | Datos estructurados con tipo fuerte y esquema | Sí | Cumple | Modelos pydantic en la interfaz y en la base (RNF-BDD-03); contrato OpenAPI comprobado (`test_contratos.py`) |
| 5.1.5 | Redirecciones solo a destinos permitidos | Sí | Cumple | Solo hay dos, fijas y a `/`: tras entrar con el enlace (303) y al salir (`HX-Redirect`). Ninguna sale de un parámetro |
| 5.2.1 | HTML de editores enriquecidos saneado | No: no hay editores de HTML | No aplica | Todo texto se escapa al pintarse (Jinja2 con escape automático, `app/pages/templating.py`) |
| 5.2.2 | Datos no estructurados saneados: caracteres y longitud | Sí | Cumple | Longitudes máximas en todos los formularios; celdas tipadas (`test_documentos.py`, `test_los_textos_con_operadores_se_guardan_tal_cual`) |
| 5.2.3 | Entrada saneada antes de llegar al correo (inyección SMTP) | Sí | Cumple | El destinatario tiene que ajustarse al patrón institucional y el mensaje se construye con `EmailMessage` y `Address` (`app/services/mail.py`; `test_un_correo_que_no_es_institucional_se_rechaza`) |
| 5.2.4 | Sin `eval` ni ejecución dinámica de código | Sí | Cumple | HTMX sin `allowEval` (`test_htmx_se_configura_sin_evaluar_codigo_ni_guardar_la_pantalla`); scripts propios sin evaluación (`test_los_scripts_propios_no_evaluan_codigo_ni_incrustan_textos`); ni `eval` ni `exec` en Python (inspección) |
| 5.2.5 | Protección frente a la inyección de plantillas | Sí | Cumple | Las plantillas son archivos del repositorio; ningún texto del usuario se compila como plantilla (inspección de `app/pages/`) |
| 5.2.6 | Protección frente a SSRF | Sí | Cumple | La aplicación no pide ninguna dirección que dé el usuario; Chromium no tiene red (`test_el_lanzador_no_deja_resolver_ningun_nombre_ni_conectar_con_nadie`) |
| 5.2.7 | SVG del usuario saneado o aislado | No: no se admiten SVG del usuario | No aplica | Solo se importan CSV, TSV y XLSX. Los SVG exportados los dibuja Kaleido con los textos escapados y se descargan como adjunto |
| 5.2.8 | Contenido con lenguaje de plantillas o de expresiones (Markdown, CSS, XSL) saneado | Sí: el LaTeX de las fórmulas, que edita el administrador | Cumple | El MathML se reconstruye con una lista de elementos y atributos permitidos (`test_lo_que_no_es_mathml_permitido_no_se_presenta`, `test_un_texto_con_signos_de_html_se_escapa`) |
| 5.3.1 | Codificación de salida propia del intérprete y del contexto | Sí | Cumple | HTML escapado por Jinja2, JSON por pydantic, celdas de XLSX con aspecto de fórmula como texto (`test_un_texto_que_empieza_por_un_signo_no_se_escribe_como_formula`) |
| 5.3.2 | La codificación conserva el juego de caracteres del usuario | Sí | Cumple | UTF-8 de extremo a extremo; acentos y «ñ» en nombres y celdas (`test_pantalla.py`, `test_importacion_archivos.py`) |
| 5.3.3 | Protección frente a XSS reflejado, almacenado y del DOM | Sí | Cumple | Escape automático; `script-src 'self'` sin excepciones (`test_la_politica_de_contenido_no_deja_ejecutar_un_script_inyectado`); ningún script en línea (`test_ninguna_pagina_lleva_scripts_en_linea`, `test_ninguna_plantilla_lleva_codigo_ni_estilos_en_linea`) |
| 5.3.4 | Consultas parametrizadas | Sí: MongoDB | Cumple | Filtros con claves literales y valores tipados (RNF-SEG-04; `test_un_propietario_que_no_es_una_huella_no_llega_a_consultarse`, `test_los_textos_con_operadores_se_guardan_tal_cual`) |
| 5.3.5 | Sin parametrización, codificación específica | No: todas las consultas usan el controlador con documentos tipados | No aplica | — |
| 5.3.6 | Protección frente a la inyección en JSON y su evaluación | Sí | Cumple | El JSON lo escriben los serializadores; el navegador lo lee con `JSON.parse` (`app/static/js/graficos.js`, `rejilla.js`) |
| 5.3.7 | Protección frente a la inyección LDAP | No: no hay LDAP | No aplica | — |
| 5.3.8 | Protección frente a la inyección de órdenes del sistema | Sí: `openssl` en las copias | Cumple | Argumentos en lista, sin intérprete de órdenes, y la contraseña por variable de entorno (`test_la_contrasena_no_viaja_en_la_linea_de_ordenes`) |
| 5.3.9 | Protección frente a la inclusión de archivos locales o remotos | Sí | Cumple | Ninguna ruta de archivo sale de la entrada: la importación escribe en un temporal con nombre propio (`test_ningun_archivo_temporal_sobrevive_a_la_peticion`); `/static` no sale de su directorio |
| 5.3.10 | Protección frente a la inyección XPath o XML | Sí: lectura de XLSX | Cumple | No se construye XML con datos del usuario; los libros se leen sin entidades externas (`test_una_bomba_de_entidades_xml_se_rechaza_sin_expandirse`) |
| 5.5.1 | Objetos serializados con integridad o cifrado | Sí | Cumple | Cookies firmadas con HMAC (`test_la_sesion_lleva_firmada_su_generacion`), copias con sello HMAC (`test_un_archivo_manipulado_se_rechaza_siempre`), instantáneas con huella SHA-256 (`test_persistencia_analisis.py`) |
| 5.5.2 | Analizadores XML restrictivos, sin entidades externas | Sí | Cumple | `test_una_bomba_de_entidades_xml_se_rechaza_sin_expandirse`, `test_un_libro_que_se_descomprime_en_exceso_se_rechaza_antes_de_abrirlo` |
| 5.5.3 | Sin deserializar datos no confiables | Sí | Cumple | Solo JSON validado por modelos; ni `pickle` ni YAML (inspección) |
| 5.5.4 | En el navegador, `JSON.parse` y no `eval` | Sí | Cumple | 5.2.4 y 5.3.6 |

## V6 Criptografía almacenada

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 6.2.1 | Los módulos criptográficos fallan de forma segura, sin oráculos de relleno | Sí: copias cifradas | Cumple | El sello HMAC se comprueba antes de descifrar, así que un archivo manipulado o una contraseña equivocada se rechazan sin llegar a descifrar (`app/services/backups.py`; `test_un_archivo_manipulado_se_rechaza_siempre`, `test_una_contrasena_equivocada_no_descifra_ni_deja_restos`) |

## V7 Errores y registro

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 7.4.1 | Mensaje genérico ante un error inesperado, con un identificador para soporte | Sí | Cumple | `test_una_excepcion_no_controlada_no_filtra_la_traza`, `test_el_error_interno_se_registra_con_el_identificador_y_sin_el_mensaje` (sin servicios) |

## V8 Protección de datos

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 8.2.1 | Cabeceras que impiden guardar datos delicados en la caché del navegador | Sí | Cumple | `Cache-Control: no-store` salvo `/static` (`test_nada_de_la_aplicacion_se_guarda_en_el_navegador`, sin servicios) |
| 8.2.2 | Nada delicado en el almacenamiento del navegador | Sí | Cumple | Ni `localStorage`, ni `sessionStorage`, ni IndexedDB (inspección de `app/static/js/`); HTMX sin historial (`test_htmx_se_configura_sin_evaluar_codigo_ni_guardar_la_pantalla`); las cookies solo llevan testigos |
| 8.2.3 | Los datos autenticados se retiran del navegador al terminar la sesión | Sí | Corregido E-28 | Salir solo repintaba el panel: la rejilla y el lienzo de la cuenta seguían a la vista. Ahora `HX-Redirect: /` (`test_salir_vuelve_a_cargar_la_pantalla_entera_como_anonima`); borrar la cuenta sustituye la página entera (`test_borrar_la_cuenta_retira_de_la_pantalla_todo_lo_de_la_cuenta`) |
| 8.3.1 | Datos delicados en el cuerpo o en cabeceras, nunca en la consulta | Sí | Corregido E-28 | Dos excepciones, corregidas. **El testigo del enlace de acceso**, que iba en la consulta, va en el fragmento y se envía en el cuerpo de un `POST` (`test_el_testigo_del_enlace_no_viaja_en_la_direccion`, `test_el_script_del_enlace_lee_el_fragmento_lo_borra_de_la_direccion_y_lo_envia`). **Los nombres de las variables** que la zona D enviaba por GET a `/fragmentos/variables` y `/fragmentos/variables/motivo` viajan por `POST` (`test_la_seleccion_de_la_zona_d_viaja_en_el_cuerpo_y_no_en_la_direccion`, sin servicios). Ver [S-2](#s-2-lo-que-viaja-en-la-dirección-v831) |
| 8.3.2 | El usuario puede borrar o exportar sus datos | Sí | Cumple | `test_criterio_de_cierre_borrar_la_cuenta_no_deja_rastro_en_tres_acciones`, `test_criterio_de_cierre_el_titular_se_lleva_todos_sus_datos`, `test_sin_nada_guardado_la_descarga_sigue_siendo_valida` |
| 8.3.3 | Lenguaje claro sobre los datos personales y consentimiento antes de usarlos | Sí: el correo de una cuenta | Corregido E-28 | Había aviso de privacidad, pero nada en el formulario donde se da el correo. Ahora dice qué se guarda y enlaza el aviso, y pedir el enlace es el consentimiento (`test_quien_pide_el_enlace_lee_antes_que_se_guarda_de_su_correo`); el aviso dice que la auditoría guarda el correo de quien administra |
| 8.3.4 | Datos delicados identificados y con una política | Sí | Cumple | Aviso de privacidad (`test_el_aviso_dice_que_se_conserva_cuanto_tiempo_y_con_que_finalidad`); auditoría del E-27 ([`auditoria-seguridad-privacidad.md`](auditoria-seguridad-privacidad.md)) |

## V9 Comunicaciones

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 9.1.1 | TLS en toda conexión del cliente, sin volver a HTTP | Sí | Cumple | El 80 solo redirige al 443 y HSTS con subdominios (`test_el_proxy_redirige_http_a_https`, `test_el_proxy_envia_las_cabeceras_de_seguridad`). La comprobación en vivo es de RF-COM-01 |
| 9.1.2 | Revisar con herramientas actuales que solo hay cifrados fuertes, los más fuertes preferidos | Sí | Corregido E-28 | El proxy no fijaba `ssl_ciphers`, y en TLS 1.2 aceptaba suites CBC, sin secreto hacia adelante y CAMELLIA. Ahora solo las de la configuración intermedia de Mozilla sin DHE: ECDHE con AES-GCM o ChaCha20-Poly1305. `test_proxy_en_contenedor.py::test_en_tls_1_2_el_proxy_solo_acepta_cifrados_fuertes` ofrece al Nginx real, uno a uno, cada cifrado de TLS 1.2 del cliente, como testssl.sh, y comprueba cuáles acepta; TLS 1.3 solo tiene suites de cifrado autenticado |
| 9.1.3 | Solo TLS 1.2 y 1.3 | Sí | Cumple | `test_el_proxy_exige_tls_1_2_o_superior`; TLS 1.1 rechazado en vivo en el E-27 |

## V10 Código malicioso

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 10.3.1 | Actualizaciones automáticas por canal seguro y firmadas | No: no hay actualización automática | No aplica | Se actualiza reconstruyendo la imagen (README, «Actualización») |
| 10.3.2 | Integridad del código; nada cargado de fuentes no confiables | Sí | Cumple | Todo el código de terceros se sirve desde el repositorio con su huella comprobada (`test_swagger_es_el_que_se_descargo_byte_a_byte`, `test_estilos_y_htmx_se_sirven_desde_la_propia_aplicacion`, `test_la_documentacion_no_pide_nada_a_ningun_tercero`) |
| 10.3.3 | Protección frente a la toma de subdominios | Sí | Pendiente | Depende de los registros DNS de uazuay.edu.ec, que no están en el repositorio. Hay que confirmarlo con quien gestiona el DNS al publicar el servicio |

## V11 Lógica de negocio

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 11.1.1 | Los pasos de un flujo se atienden en orden y sin saltarse ninguno | Sí | Cumple | Entrar exige pedir el enlace desde el mismo navegador; administrar, la cuenta antes que la clave (`test_sin_cuenta_no_se_entra_ni_con_la_clave`); confirmar una importación vuelve a leer y validar el archivo |
| 11.1.2 | Los pasos se atienden a un ritmo humano | Sí | Cumple | Un enlace por minuto por dirección, diez claves fallidas por hora por cuenta y el límite por dirección de origen (2.2.1) |
| 11.1.3 | Límites por usuario de las operaciones | Sí | Cumple | Ídem, y los límites de tamaño, filas y columnas (RNF-REN-03) |
| 11.1.4 | Freno a las llamadas excesivas: exfiltración, subidas, denegación de servicio | Sí | Cumple | Límite de peticiones (RF-API-05), límite de la subida sin leerla (`test_una_subida_sin_tamano_declarado_se_corta_al_pasar_el_limite`) y presupuesto de memoria (RNF-REN-04) |
| 11.1.5 | Límites de negocio a partir de un análisis de amenazas | Sí | Cumple | Auditoría del E-27 y esta matriz |

## V12 Archivos y recursos

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 12.1.1 | No se aceptan archivos que llenen el disco o denieguen el servicio | Sí | Cumple | `CE_MAX_MB_ARCHIVO` en la aplicación y en el proxy (`test_una_subida_sin_tamano_declarado_se_corta_al_pasar_el_limite`, `test_despliegue.py`) |
| 12.3.1 | El nombre del archivo subido no se usa directamente en el sistema de archivos | Sí | Cumple | El temporal se llama `importacion` más la extensión; del nombre solo se toman la extensión, para el formato, y el nombre del conjunto, como dato (`app/services/importing.py`) |
| 12.3.2 | El nombre no permite leer, crear ni borrar archivos locales | Sí | Cumple | Ídem |
| 12.3.3 | El nombre no permite archivos remotos ni SSRF | Sí | Cumple | Ídem: no se pide nada a ninguna dirección |
| 12.3.4 | Descarga reflejada: nombre fijo en `Content-Disposition` | Sí | Corregido E-28 | Las respuestas JSON de la interfaz no llevaban ninguno; ahora `api.json` (V14.4.2). Las exportaciones se llaman con su fecha y su huella, nunca con texto del usuario (`test_el_archivo_se_descarga_con_su_nombre`) |
| 12.3.5 | Los metadatos del archivo no llegan a órdenes del sistema | Sí | Cumple | Ninguna orden del sistema recibe nada de un archivo subido (inspección) |
| 12.4.2 | Los archivos de fuentes no confiables pasan por un antivirus | No: los archivos no se guardan ni se sirven | No aplica | Se leen sus valores en un temporal que se borra en la misma petición, sin evaluar fórmulas ni cargar macros (RNF-SEG-03; `test_de_un_xlsx_solo_se_leen_los_valores_guardados_sin_ejecutar_formulas`) |
| 12.5.1 | Solo se sirven archivos de extensiones concretas | Sí | Corregido E-28 | Se servía cualquier archivo de `app/static`, también `.gitkeep`: una copia de trabajo olvidada habría llegado a la imagen y al navegador. `ExtensionStaticFiles` (`app/security.py`; `test_static_solo_sirve_las_extensiones_de_la_pantalla`, `test_static_no_sirve_ocultos_ni_directorios`, sin servicios) |
| 12.5.2 | Lo subido nunca se ejecuta como HTML o JavaScript | Sí | Cumple | Lo subido no se sirve nunca (12.4.2) |
| 12.6.1 | El servidor solo contacta con destinos permitidos | Sí | Cumple | MongoDB y el servidor de correo, de la configuración; Chromium sin red (5.2.6); `mongo` en una red interna (`test_despliegue.py`) |

## V13 API y servicios web

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 13.1.1 | Mismas codificaciones y analizadores en todos los componentes | Sí | Cumple | Una sola aplicación ASGI detrás de un proxy que no reescribe rutas (`nginx/plantillas/calculadora.conf.template`) |
| 13.1.3 | Las URL de la API no llevan claves ni testigos | Sí | Cumple | Identificadores de recursos, nunca credenciales: la sesión va en la cookie (`SESSION_SCHEME` en `app/api/dependencies.py`) |
| 13.2.1 | Los métodos habilitados son los que corresponden al usuario | Sí | Cumple | `DELETE` y `PATCH` de un conjunto solo para su propietario (`test_rutas_conjuntos.py`); método no permitido, 405 (`test_una_ruta_inexistente_y_un_metodo_no_permitido_usan_la_misma_estructura`) |
| 13.2.2 | Validación con esquema JSON antes de aceptar la entrada | Sí | Cumple | 5.1.4 |
| 13.2.3 | Servicios con cookies protegidos frente a CSRF: doble envío, testigo o comprobación de `Origin` | Sí | Corregido E-28 | 4.2.2 |
| 13.3.1 | Validación XSD en SOAP | No: no hay SOAP | No aplica | — |

## V14 Configuración

| Control | Requisito | ¿Aplica? | Estado | Evidencia |
|---|---|---|---|---|
| 14.2.1 | Componentes al día, con un analizador de dependencias | Sí | Cumple | `scripts/vulnerabilidades.py` contra OSV, dentro de `tasks.py todo` y de la comprobación continua (RNF-SEG-07; `test_vulnerabilidades.py`). No se ha ejecutado en el E-28: necesita red |
| 14.2.2 | Sin funciones, documentación ni ejemplos innecesarios | Sí | Cumple | Ni `/docs` ni `/redoc` de serie (`test_la_especificacion_openapi_31_y_la_documentacion_se_publican_bajo_api_v1`); la imagen no lleva las pruebas ni las herramientas de desarrollo (`Dockerfile`). La documentación y los ejemplos que quedan los pide la ERS (RF-API-01, RF-DAT-08) |
| 14.2.3 | SRI si se cargan recursos de una CDN | No: no se carga nada de fuera | No aplica | Lo demuestran `test_la_documentacion_no_pide_nada_a_ningun_tercero` y `test_la_politica_de_contenido_no_admite_nada_de_fuera` |
| 14.3.2 | Modos de depuración desactivados en producción | Sí | Cumple | FastAPI sin `debug`, Uvicorn sin `--reload` salvo en desarrollo (`test_en_desarrollo_se_recarga_y_no_se_levanta_el_proxy`) |
| 14.3.3 | Las cabeceras no revelan versiones de los componentes | Sí | Cumple | `--no-server-header` y `server_tokens off` (`test_el_proxy_no_dice_su_version`) |
| 14.4.1 | `Content-Type` en toda respuesta, con juego de caracteres en `text/*` y XML | Sí | Corregido E-28 | El icono y los SVG exportados salían como `image/svg+xml` sin juego de caracteres (`test_lo_que_es_xml_declara_su_juego_de_caracteres`, sin servicios) |
| 14.4.2 | `Content-Disposition: attachment; filename="api.json"` en las respuestas de la API | Sí | Corregido E-28 | `ResponseHeadersMiddleware` (`app/security.py`) y el error interno (`app/errors.py`): `test_toda_respuesta_json_de_la_api_se_descarga_como_archivo`, `test_tambien_la_negativa_del_limite_de_peticiones`, `test_tambien_la_negativa_de_una_subida_demasiado_grande`, `test_tambien_la_de_una_base_de_datos_que_no_responde`, `test_la_que_ya_dice_su_nombre_lo_conserva`, `test_lo_que_no_es_json_de_la_api_no_se_descarga` (sin servicios); `test_una_exportacion_de_la_interfaz_conserva_su_nombre_de_archivo`. **En el navegador**: comprobar que Swagger UI sigue cargando `openapi.json` |
| 14.4.3 | Política de seguridad de contenidos | Sí | Cumple | `test_la_politica_de_contenido_no_admite_nada_de_fuera`, `test_la_politica_de_contenido_no_deja_ejecutar_un_script_inyectado` |
| 14.4.4 | `X-Content-Type-Options: nosniff` | Sí | Cumple | `test_el_proxy_envia_las_cabeceras_de_seguridad` |
| 14.4.5 | HSTS con subdominios | Sí | Cumple | Ídem; `includeSubDomains` en la plantilla |
| 14.4.6 | `Referrer-Policy` adecuada | Sí | Cumple | Ídem; `same-origin` |
| 14.4.7 | No se deja enmarcar: `frame-ancestors` y `X-Frame-Options` | Sí | Corregido E-28 | El proxy enviaba `frame-ancestors 'none'`, pero no `X-Frame-Options`, que el control también nombra. La envía la aplicación (`test_ninguna_respuesta_se_deja_enmarcar`, sin servicios) |
| 14.5.1 | Solo los métodos HTTP en uso; lo demás se rechaza y se registra | Sí | Cumple | 405 con el cuerpo común y su línea de registro con el código (`test_una_ruta_inexistente_y_un_metodo_no_permitido_usan_la_misma_estructura`, `test_cada_peticion_lleva_identificador_de_correlacion_y_se_registra_sin_datos`) |
| 14.5.2 | `Origin` no se usa para autenticar ni para conceder acceso | Sí | Cumple | La comprobación de origen del E-28 solo rechaza: nunca concede nada que no se concediera sin ella (`CrossOriginMiddleware`, 4.2.2) |
| 14.5.3 | CORS con lista estricta y sin el origen «null» | Sí | Cumple | No se envía ninguna cabecera CORS: ningún otro origen puede leer una respuesta (`test_la_interfaz_no_abre_la_puerta_a_otros_origenes`, sin servicios) |

## Salvedades

### S-1. El correo como autenticador (V2.2.2, V2.7.1)

La cuenta se abre con un enlace enviado al correo institucional: es lo que pide RF-SES-04 y lo que
construyó el E-25, sin contraseñas. ASVS 4.0.3 considera el correo un autenticador débil (V2.2.2) y
dice, en la introducción de V2.7, que no es un autenticador fuera de banda admisible.

Lo que limita el riesgo, y por lo que V2.2.2 admite la desviación («o que haya medidas que limiten
el riesgo»): el enlace tiene 256 bits, vale una sola vez y 10 minutos, solo abre la sesión en el
navegador que lo pidió, no se puede pedir más de una vez por minuto para la misma dirección, y
quien lee la base de datos no puede fabricarlo. Lo que protege una cuenta son los análisis de su
dueño, y el uso completo no la necesita (PR-4). La administración, que es lo delicado, pide además
la clave (V4.3.1).

**Decisión (16 de septiembre de 2026).** Se acepta el riesgo con esas medidas, que es lo que V2.2.2
admite, y se propone anotarlo en la ERS (errata E-17 de [`decisiones-e28.md`](decisiones-e28.md)).
Cambiar la autenticación de las cuentas, por ejemplo con WebAuthn, sería ampliar el alcance. Se
añaden dos medidas: el testigo deja de viajar en la dirección (S-2), y el formulario y el correo
dicen que el enlace solo abre la sesión en el navegador desde el que se pidió.

### S-2. Lo que viaja en la dirección (V8.3.1)

- **El testigo del enlace de acceso.** Iba en la consulta (`/cuenta/verificar?testigo=…`), y la
  petición GET lo usaba. **Corregido:** el enlace lo lleva en el fragmento (`#testigo=…`), que el
  navegador no envía al servidor ni deja en ningún registro; la página lo lee con
  `app/static/js/enlace.js`, lo borra de la dirección y lo envía en el cuerpo de un `POST`. Un
  testigo en la consulta ya no abre nada ni se gasta.
- **Los nombres de las variables.** Iban en la consulta de dos fragmentos de la zona D
  (`GET /fragmentos/variables` y `GET /fragmentos/variables/motivo`, que llevan lo elegido).
  **Corregido:** los dos son `POST`, y lo elegido viaja en el cuerpo; por GET responden 405. El
  panel de explicación (`/fragmentos/tarjetas/explicacion`), que la primera versión de esta matriz
  citaba, solo lleva el identificador del análisis y dos posiciones numéricas, no nombres. Queda el
  nombre en la ruta de `PATCH /api/v1/datasets/{id}/variables/{nombre}`, que fija la Tabla 14: va
  en la ruta, no en la consulta, que es lo que el control nombra, cifrado y sin registrarse en ningún
  sitio (la aplicación anota la plantilla de la ruta y el proxy no anota la dirección).

**Decisión (16 de septiembre de 2026), aplicada.** Los dos fragmentos pasan a `POST`. La ruta de
la Tabla 14 se queda como está: el nombre va en la ruta, no en la consulta, que es lo que el
control nombra, y la fija la ERS.

## Pendientes del despliegue

| Control | Qué falta |
|---|---|
| 2.7.4 | Confirmar con quien opera el correo de la Universidad que la entrega es cifrada hasta el buzón |
| 10.3.3 | Revisar con quien gestiona el DNS de uazuay.edu.ec que el nombre del servicio no apunta a nada abandonado |

## Verificación en el navegador

Tres comprobaciones que las pruebas automáticas no pueden hacer y que hay que hacer antes de dar la
matriz por buena:

1. **Swagger UI tras `Content-Disposition`** (V14.4.2): `/api/v1/docs` carga las 12 operaciones y
   «Try it out» del caso M-1 devuelve 200. Swagger pide `openapi.json` con `fetch`, que no descarga
   aunque la respuesta diga `attachment`.
2. **Salir** (V3.3.1, V8.2.3): con una cuenta y datos en la rejilla, «Salir» recarga la pantalla
   como anónima, sin la rejilla de la cuenta, y la cookie `__Host-ce_cuenta` desaparece de las
   herramientas del navegador.
3. **Administración con dos factores** (V4.3.1): sin cuenta, `/admin` explica cómo se entra; con la
   cuenta de un correo de `CE_ADMIN_CORREO`, pide la clave y abre el panel; la auditoría enseña ese
   correo.

**Hechas el 16 de septiembre de 2026**, con uvicorn sobre un MongoDB efímero:

1. Swagger UI carga las 12 operaciones, en 7 etiquetas, y «Try it out» del M-1 devuelve 200 con
   `content-disposition: attachment; filename="api.json"`; Swagger enseña la respuesta igual.
2. Con la cuenta y el Anexo B.1 en la rejilla, «Salir» recarga la pantalla en `/` como sesión anónima,
   con la rejilla vacía, y una petición a `/cuenta` desde la página responde 403: la cookie de la
   cuenta ya no vale en ese navegador.
3. Sin cuenta, `/admin` explica los dos factores y no pide la clave; con la cuenta de
   `CE_ADMIN_CORREO`, abierta con su enlace, pide la clave en un campo de contraseña. La clave no se
   escribió en el navegador, porque es una credencial: abrir el panel con ella y ver el correo en la
   auditoría lo comprueban `test_con_el_rol_y_la_clave_se_abre_el_panel` y
   `test_la_auditoria_guarda_el_correo_de_quien_cambia`, y en el navegador lo puede repetir el
   responsable.
