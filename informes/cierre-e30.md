# Cierre del proyecto (E-30)

Calculadora Estadística UDA · 16 de septiembre de 2026, con el despliegue y el rendimiento del 17 · motor
1.0.0 · código de `master` `6b8e8e6`, imagen `ce-uda:1.0.0` · ERS v1.3, apartados 4.8 y 7.4

Este informe prepara la entrega:

- la documentación de soporte del apartado 4.8;
- los nueve criterios de aceptación del apartado 7.4, uno por uno, con su evidencia;
- los requisitos de prioridad B y C que quedan sin implementar.

**Regla del cierre: no se da por cumplido nada que no se haya demostrado ejecutando algo.** Todo lo
que este informe da por cumplido se ha vuelto a ejecutar hoy sobre el código que se entrega, salvo lo
que se dice expresamente.

## Veredicto

**El producto aún no es aceptable según el apartado 7.4**, que exige los nueve criterios a la vez:

- **se cumplen seis**: el 2, el 3 (con una salvedad de prioridad C), el 4, el 5, el 6 y el 9. El 5 y
  el 6 se demostraron el 17 de septiembre con la imagen 1.0.0 construida sin caché, con permiso del
  responsable;
- **no se cumplen aún tres**, y ninguno por un defecto conocido del código:
  - el 7 es la prueba con cinco personas, que hace el responsable del proyecto;
  - el 8 espera dos comprobaciones de ASVS que dependen de quien opera el correo y el DNS de la
    Universidad;
  - el 1 depende de esos dos: sus dos requisitos parciales son esas mismas verificaciones.

**El cierre encontró y corrigió dos defectos** (apartado 4):

- una medida del catálogo guardada con la referencia en blanco dejaba la aplicación sin catálogo y,
  tras un reinicio, sin arrancar;
- «Mi cuenta» contradecía al aviso de privacidad sobre las copias de seguridad.

Los dos tienen ya prueba, y las baterías completas pasan con ellos corregidos.

| # | Criterio (apartado 7.4) | Veredicto | Evidencia principal | Qué falta |
|---|---|---|---|---|
| 1 | Todos los requisitos A verificados y documentados | **No se cumple aún** | [`conformidad.md`](conformidad.md): 111 cumplidos, 2 parciales y 0 incumplidos de 113 | RNF-USA-01 (criterio 7) y RNF-SEG-01 (criterio 8) |
| 2 | Batería de validación completa, sin fallos, con su informe | **Se cumple** | 108 pruebas en verde hoy a las 23:27, sobre el código final; [`validacion-numerica.md`](validacion-numerica.md): «Los tres niveles pasan» | — |
| 3 | El Anexo B, por la interfaz de programación, devuelve exactamente los valores esperados | **Se cumple, con una salvedad** | `test_anexo_b_api.py`: 7 de 7 (B.2 a B.8), hoy a las 22:34 y de nuevo con la batería de integración sobre el código final | La asimetría y la curtosis de la Tabla 36 son de prioridad C, no están implementadas y la API rechaza pedirlas |
| 4 | Cobertura del núcleo ≥ 90 % de líneas y de ramas | **Se cumple** | Hoy a las 23:28, sobre el código final: **100,00 % de líneas y 99,80 % de ramas**, con 2295 pruebas unitarias | — |
| 5 | Despliegue en una máquina limpia con un único comando, operativo | **Se cumple, demostrado en esta máquina sin caché** | [`despliegue-limpio.md`](despliegue-limpio.md): imagen 1.0.0 sin caché; el único comando, sanos a los 21 s; 7 comprobaciones de comunicaciones y 11 funcionales a través del proxy; copias, recuperación y reinicio | Verlo en un navegador: aquí, el antivirus bloquea el certificado propio |
| 6 | Tabla 21 con 20 usuarios concurrentes sobre la Tabla 25 | **Se cumple** | [`rendimiento.md`](rendimiento.md), sobre la imagen 1.0.0: las 8 operaciones dentro de su p95 y de su máximo, 0 errores; el peor caso resiste | — (conviene repetirlo en el servidor de la Universidad) |
| 7 | Cinco usuarios de las tres clases, flujo básico en menos de 3 minutos sin ayuda | **No realizado** | Material listo en [`prueba-usuarios/`](prueba-usuarios/) | Hacer la prueba con cinco personas |
| 8 | Ninguna revisión de seguridad detecta incumplimientos de ASVS nivel 1 | **No cerrado** | [`asvs-nivel-1.md`](asvs-nivel-1.md): 125 controles, 0 incumplimientos conocidos, 2 pendientes | V2.7.4 (entrega cifrada del correo) y V10.3.3 (DNS), con quien los opera |
| 9 | Documentación de soporte del apartado 4.8 completa | **Se cumple** | Los cinco documentos, en el apartado siguiente | — |

## 1. Documentación de soporte (apartado 4.8)

| Documento que pide la ERS | Dónde está | Comprobado hoy |
|---|---|---|
| Manual de instalación y despliegue: requisitos previos, variables de entorno, arranque, parada y actualización | [`docs/manual-instalacion-y-despliegue.md`](../docs/manual-instalacion-y-despliegue.md) | Sus variables de entorno coinciden con las que leen `app/config.py`, `docker-compose.yml`, `scripts/entrada.sh`, `mongo/` y `nginx/`: no nombra ninguna que no exista, y solo omite las internas que fija el propio compose (directorios de volúmenes y límites calculados). Sus órdenes de arranque, parada con `down`, comprobación y registro se ejecutaron en el despliegue sin caché ([`despliegue-limpio.md`](despliegue-limpio.md)); la de actualización (`git pull`) no |
| Manual de administración del catálogo y del contenido del tutorial | [`docs/manual-administracion-de-contenidos.md`](../docs/manual-administracion-de-contenidos.md) | La prueba de restauración siguió su flujo: entrada con los dos factores y edición de una medida del catálogo (200) |
| Documentación de la interfaz de programación, generada y publicada por el propio sistema | `/api/v1/docs` y `/api/v1/openapi.json`, con la guía de uso [`docs/interfaz-de-programacion.md`](../docs/interfaz-de-programacion.md) | Hoy a las 22:15, contra la aplicación en marcha: `/api/v1/docs` 200; la especificación publicada es idéntica a `contratos/openapi-v1.json` (OpenAPI 3.1.0, 12 operaciones); el ejemplo del documento responde 200 con n = 385 |
| Informe de ejecución de la batería de validación numérica, con sus resultados | [`informes/validacion-numerica.md`](validacion-numerica.md) | Regenerado hoy a las 23:27 por la propia batería |
| Procedimiento de copia de seguridad y restauración, con constancia de una prueba de restauración efectiva | [`docs/copia-de-seguridad-y-restauracion.md`](../docs/copia-de-seguridad-y-restauracion.md) y [`informes/prueba-restauracion.md`](prueba-restauracion.md) | Prueba ejecutada de 22:24 a 22:25, con la salida literal de cada orden; y las órdenes del procedimiento, dentro de los contenedores de la imagen 1.0.0 ([`despliegue-limpio.md`](despliegue-limpio.md)) |

## 2. Los nueve criterios, uno por uno

### Criterio 1 · Requisitos de prioridad A verificados y documentados — no se cumple aún

**Evidencia.** [`informes/conformidad.md`](conformidad.md) recorre los 113 requisitos A del apartado 4, con
el método de verificación que les asigna la ERS, la prueba o la inspección que sostiene cada veredicto
y lo que falta. Tras la fase de corrección y el despliegue sin caché quedan **111 cumplidos, 2 parciales y
0 incumplidos**. Las
baterías que sostienen esos veredictos pasan hoy sobre el código que se entrega (apartado 3).

**Qué falta.** Los dos parciales no esperan código, sino verificaciones que el repositorio no puede hacer
solo. RNF-POR-01 y RNF-POR-04, que también lo eran, quedaron cumplidos con el despliegue sin caché
(criterio 5).

| Requisito | Qué falta | Criterio |
|---|---|---|
| RNF-USA-01 · flujo básico en menos de 3 minutos | La prueba con cinco personas | 7 |
| RNF-SEG-01 · ASVS nivel 1 | V2.7.4 y V10.3.3, del correo y el DNS de la Universidad | 8 |

### Criterio 2 · Batería de validación numérica — se cumple

**Evidencia, ejecutada hoy dos veces.** `pytest -m validation` sobre `4cd32f4`: **108 passed in
17.12s**, código 0, a las 22:34. Y sobre el código final, con las correcciones del cierre: **108 passed
in 13.12s**, a las 23:27. La última ejecución regeneró
[`informes/validacion-numerica.md`](validacion-numerica.md):

| Nivel | Referencia | Comprobaciones con criterio | No cumplen |
|---|---|---:|---:|
| 1 | Valores certificados del NIST StRD | 14 | 0 |
| 2 | SciPy 1.17.1 y R 4.5.3, 500 conjuntos | 28 medidas, 25 000 comparaciones por referencia | 0 |
| 3 | Anexo B de la ERS v1.3 | 77 | 0 |

**A tener en cuenta.** La batería se ejecutó con el Python de la máquina de desarrollo, **3.14.5**. La
imagen del despliegue lleva Python 3.12.14 con las mismas versiones fijadas de NumPy (2.4.6) y SciPy
(1.17.1), que son las que calculan (comprobado en la imagen 1.0.0). Repetirla dentro de la imagen exigiría
instalar en ella las herramientas de prueba y R, que la imagen de producción no lleva a propósito.

### Criterio 3 · El Anexo B por la interfaz de programación — se cumple, con una salvedad

**Evidencia, ejecutada hoy.** `tests/integration/test_anexo_b_api.py`, contra un MongoDB efímero:
**7 de 7** a las 22:34, y otra vez dentro de la batería de integración sobre el código final (462
passed a las 23:27). Cada prueba carga los datos con `POST /api/v1/datasets`, pide lo que
comprueba el anexo y compara la respuesta con la tabla, al sexto decimal que fija el Anexo B. Las
frecuencias relativas se comparan con los cuatro decimales de sus tablas.

| Prueba | Tabla |
|---|---|
| `test_b2_medidas_descriptivas_de_puntaje_tabla_36` | 36, con el convenio por defecto y los alternativos |
| `test_b3_diagrama_de_caja_de_puntaje_tabla_37` | 37 |
| `test_b4_tabla_de_frecuencias_de_puntaje_tabla_38` | 38 |
| `test_b5_tabla_de_frecuencias_de_facultad_tabla_39` | 39 |
| `test_b6_tamano_de_muestra_tabla_40` | 40, los cinco casos |
| `test_b7_casos_negativos_tabla_41` | 41, los nueve casos |
| `test_b8_variable_ordinal_tablas_43_y_44` | 43 y 44 |

**Salvedad.** La Tabla 36 da también la asimetría (−1.098989) y la curtosis (2.388923). Son medidas de
**prioridad C** que no se implementaron, y pedirlas por la API se rechaza como medida inexistente; la
prueba lo deja comprobado. Si el criterio 3 se lee como «todos los valores del Anexo B», esos dos no
se devuelven. Implementarlas cambiaría el catálogo de medidas y obligaría a subir la versión del motor
y a repetir la batería de validación.

### Criterio 4 · Cobertura del núcleo — se cumple

**Evidencia, ejecutada hoy.** La orden de `python tasks.py cobertura` para el núcleo:
`pytest tests/unit --cov=core --cov-branch`, solo con las pruebas unitarias. Se ejecutó sobre `4cd32f4`
a las 22:35 y sobre el código final a las 23:28, con el mismo resultado:

- Resultado de pytest: **2295 passed** (32.18s en la última).
- Comprobación de `tasks.py`: **core · líneas 100.00 %, core · ramas 99.80 %** (mínimo 90 %).

El resto del sistema, que la ERS pide al 70 % (RNF-MAN-02, prioridad B), se midió al 96,23 % sobre
`d0c1828`, con todas las pruebas salvo la validación. No se ha repetido hoy.

### Criterio 5 · Despliegue en una máquina limpia con un único comando — se cumple, demostrado en esta máquina sin caché

**Evidencia, ejecutada el 16 y 17 de septiembre**, con permiso del responsable, que eligió hacerlo aquí
y sin caché. Está en [`informes/despliegue-limpio.md`](despliegue-limpio.md), con la salida literal:

- **La imagen `ce-uda:1.0.0`**, construida sin caché desde una exportación de `master`, sin nada de la
  copia de trabajo. Tardó 1 min 23 s y descargó 168 paquetes de Debian (208 MB) y 86 de PyPI (83 MB).
  Lleva Python 3.12.14, las versiones fijadas y Chromium 152, y no lleva `pytest`.
- **El único comando**, `docker compose up -d --build`, en un proyecto nuevo, sin `.env` y con
  volúmenes nuevos: termina en 15 s, y los tres servicios están sanos a los 21 s. El arranque generó
  solo las claves, la contraseña y el usuario de MongoDB y el certificado.
- **Operativo:**
  - `comprobar_despliegue.py`, 7 correctas y 0 fallidas;
  - 11 comprobaciones funcionales a través del proxy: pantalla, muestreo, Anexo B.1 con los valores de
    la Tabla 36, PNG a 300 ppp dibujado por Chromium dentro del contenedor, PDF, XLSX y documentación
    de la API.
- **Copias y recuperación en los contenedores:** las órdenes del procedimiento de copias, y la vuelta
  al servicio con la base restaurada y una clave de sesión nueva.
- **Reinicio** con `down` y `up -d`: los volúmenes, las claves y los datos se conservan, y todo vuelve
  a pasar.

**Diferencias con una máquina limpia de verdad**, dichas en el informe:

- la imagen base de Python no se volvió a descargar: sus capas ya estaban, con el mismo resumen que
  publica el registro;
- las imágenes de Nginx y MongoDB ya estaban;
- los puertos fueron el 18080 y el 18443, porque el 80 y el 443 los ocupa otro proyecto.

**Lo que no se pudo comprobar aquí:** la pantalla en un navegador contra el proxy. Kaspersky Premium
intercepta el HTTPS de los navegadores de esta máquina y bloquea el certificado propio antes de llegar
al despliegue; saltarse esa protección no es decisión del equipo de desarrollo.

### Criterio 6 · Rendimiento con 20 usuarios — se cumple

**Evidencia, ejecutada del 16 de septiembre a las 23:57 al 17 a las 00:14**, sobre el despliegue sin
caché de la imagen 1.0.0 con los límites de la Tabla 25. Está en [`informes/rendimiento.md`](rendimiento.md)
y en `informes/rendimiento.json`.

- **Modelo de sesiones** (el que eligió el responsable): 20 usuarios durante 10 minutos, con 138 a 144
  medidas por operación. **Las ocho operaciones de la Tabla 21 quedan dentro de su p95 y de su máximo,
  sin un error.**

  | Operación | p95 / máximo (ms) | Objetivo |
  |---|---:|---:|
  | Carga inicial de la pantalla | 579 / 2897 | 2000 / 4000 |
  | Importación de 10 MB | 3028 / 5341 | 5000 / 15 000 |
  | Medidas, 10 000 filas | 213 / 375 | 300 / 1000 |
  | Medidas, 100 000 filas | 540 / 1113 | 1500 / 4000 |
  | Especificación de un gráfico | 140 / 280 | 500 / 2000 |
  | PNG a 300 ppp | 542 / 1540 | 1500 / 4000 |
  | PDF, 10 resultados y 5 gráficos | 2273 / 3258 | 3000 / 8000 |
  | Tamaño de muestra | 32 / 137 | 50 / 200 |

- **Memoria:** 529 MB de pico del proceso y 744 MB del contenedor sin caché, sin intercambio.
- **Peor caso**, como prueba de robustez: los 20 a la vez en cada operación. Resiste, con 0 errores, 0
  muertes por memoria y 0 reinicios. El pico sin caché llegó a 899 MB, de 1024.
- **Límites y sin bloqueo:** se cumplen.

**A tener en cuenta** (riesgos del informe):

- lo más justo es el PDF (2273 ms para 3000) y las medidas de 10 000 filas (213 ms para 300);
- el peor caso salió entre un 10 y un 45 % más lento que en `ba991af`, sin investigar;
- se midió en la máquina de desarrollo, con otros proyectos en marcha: conviene repetirlo en el
  servidor de la Universidad.

### Criterio 7 · Prueba con cinco usuarios — no realizada

**Lo que hay.** [`informes/prueba-usuarios/`](prueba-usuarios/):

- el guion del facilitador, con el criterio de éxito y el perfil de las cinco personas (dos del
  personal administrativo, dos estudiantes y una persona del profesorado);
- la tarjeta de la tarea, con las 20 primeras notas del Anexo B.1;
- la hoja de registro.

Un piloto en el navegador comprobó que el flujo se completa y encontró un defecto, ya corregido.

**Qué falta.** Hacer la prueba con cinco personas reales y rellenar la hoja. No la puede hacer el
equipo de desarrollo: la ERS pide usuarios sin experiencia previa.

### Criterio 8 · ASVS nivel 1 — no cerrado

**Evidencia.** [`informes/asvs-nivel-1.md`](asvs-nivel-1.md) recorre los 125 controles de nivel 1 de OWASP
ASVS 4.0.3:

| Cumple | Corregido en el E-28 | No aplica | Salvedad | Pendiente |
|---:|---:|---:|---:|---:|
| 79 | 19 | 25 | 0 | 2 |

**No queda ningún incumplimiento conocido.** Las pruebas de seguridad que sostienen la matriz forman
parte de las baterías que pasan hoy (apartado 3).

**Qué falta.** Dos controles no se pueden comprobar desde el repositorio:

- **V2.7.4:** que el servidor de correo de la Universidad entregue cifrado hasta el buzón;
- **V10.3.3:** la protección de los registros DNS del servicio.

Los confirma quien opera el correo y el DNS, al publicar el servicio.

### Criterio 9 · Documentación de soporte — se cumple

Los cinco documentos del apartado 4.8 están entregados y comprobados (apartado 1). La documentación de
la interfaz de programación la genera y la publica la propia aplicación, y lo publicado coincide con el
contrato versionado. La prueba de restauración se ejecutó entera hoy, y su registro está en el informe.

## 3. Lo ejecutado para este cierre

Todo el 16 de septiembre de 2026, hora de Ecuador (UTC−05:00). Primero sobre el código de `4cd32f4`,
tal como llegó al cierre. Después, sobre el código final, con las dos correcciones del apartado 4.

**Sobre `4cd32f4`**

| Hora | Qué | Resultado |
|---|---|---|
| 22:15 | La aplicación con uvicorn sobre un MongoDB efímero: las órdenes de `docs/interfaz-de-programacion.md` | M-1 200 con n = 385; 422 sin `calculo`; `/api/v1/docs` 200; especificación publicada idéntica al contrato; 201 con la cookie de sesión; 429 con `retry-after` pasadas 120 peticiones por minuto |
| 22:24 | Prueba de restauración (`informes/prueba-restauracion.md`) | Restauración efectiva; las cinco salvaguardas rechazan lo que deben |
| 22:34 | `pytest -m validation` | 108 passed |
| 22:34 | `pytest tests/unit --cov=core --cov-branch` | 2295 passed; núcleo 100,00 % de líneas y 99,80 % de ramas |
| 22:34 | `pytest tests/integration/test_anexo_b_api.py tests/integration/test_copia_seguridad.py` | 9 passed |
| 22:35 | `pytest -m "not validation and not integration"` | 2875 passed |
| 22:35 | `pytest -m integration`, contra MongoDB, Nginx y los vigilantes en contenedores efímeros | 453 passed en 7 min 44 s |
| 23:13 a 23:16 | Las pruebas nuevas de los dos defectos, antes de corregirlos, y la aplicación sobre una base con la referencia de «moda» en blanco | Fallan las 10 pruebas: 500 y catálogo ilegible, entradas del tutorial inválidas escritas y texto contradictorio. La aplicación no arranca: `ValidationError` en el volcado del catálogo |

**Sobre el código final**

| Hora | Qué | Resultado |
|---|---|---|
| 23:17 | Los cuatro módulos de pruebas afectados por las correcciones | 156 passed |
| 23:18 | `pytest -m "not validation and not integration"` | 2876 passed |
| 23:19 | `pytest -m integration` | 462 passed en 7 min 48 s |
| 23:27 | `ruff check .`, `ruff format --check .` y `mypy` | Sin avisos; «no issues found in 196 source files» |
| 23:27 | `pytest -m validation` | 108 passed |
| 23:28 | `pytest tests/unit --cov=core --cov-branch` | 2295 passed; núcleo 100,00 % de líneas y 99,80 % de ramas |

**Pasan las 3446 pruebas del repositorio**: 2876 sin servicios, 462 de integración y 108 de
validación.

**Sobre la imagen `ce-uda:1.0.0`, construida sin caché** ([`despliegue-limpio.md`](despliegue-limpio.md))

| Hora | Qué | Resultado |
|---|---|---|
| 23:51 | `docker compose build --no-cache --pull app`, desde una exportación de `master` `6b8e8e6` | Imagen en 1 min 23 s |
| 23:53 | `docker compose up -d --build`, proyecto y volúmenes nuevos | Código 0 a los 15 s; tres servicios sanos a los 21 s |
| 23:53 | `comprobar_despliegue.py` | 7 correctas, 0 fallidas |
| 23:54 | Comprobación funcional a través del proxy | 11 de 11 |
| 23:54 | Copias dentro de los contenedores | Copia, comprobación, restauración y negativa sobre datos; la copia sacada no es un ZIP legible |
| 23:55 | Recuperación con `CE_MONGO_BD` y clave de sesión nueva | Sanos a los 25 s; 7 y 11 correctas |
| 23:57 a 00:08 | `scripts/rendimiento.py --sesiones 10 --limites --bloqueo` | Las 8 operaciones cumplen; límites y sin bloqueo, correctos |
| 00:08 a 00:14 | `scripts/rendimiento.py`, peor caso | Resiste: 0 errores, 0 muertes, 0 intercambio |
| 00:14 | `down` y `up -d` con los volúmenes | Sanos a los 21 s, sin regenerar claves; 7 y 11 correctas |
| 00:16 | La pantalla en dos navegadores | Bloqueada por el antivirus de la máquina antes de llegar al despliegue |

## 4. Lo que se corrigió en el cierre

La revisión de los requisitos B y C encontró dos defectos. Se corrigieron con pruebas que fallaban
antes y pasan después:

- **Una medida del catálogo guardada con la referencia en blanco dejaba la aplicación sin servicio**
  (RNF-BDD-03; afecta a RF-SES-11, RF-EXP-06 y, a través del catálogo, al cálculo y la exportación).
  - **El fallo.** La ruta de administración solo exigía el nombre y la definición, y el repositorio
    escribía con `$set` sin validar. El documento que quedaba no lo admite su modelo.
  - **Comprobado contra MongoDB antes de corregir:**
    - la respuesta era un 500;
    - desde ese momento fallaba toda lectura del catálogo (`ValidationError`), de la que dependen el
      panel de administración, el cálculo en pantalla, la API y las exportaciones;
    - la aplicación no volvía a arrancar sobre esa base, porque el volcado del catálogo con que
      arranca también lo lee.
  - **Corregido.** La ruta exige los tres textos, y los repositorios del catálogo y del tutorial
    validan el documento entero antes de escribirlo.
  - **Pruebas nuevas:**
    - `test_rutas_admin.py::test_no_se_guarda_una_medida_con_un_texto_vacio_y_todo_sigue_en_pie`;
    - `test_persistencia.py::test_una_medida_con_un_texto_en_blanco_no_se_escribe`;
    - `test_persistencia.py::test_una_entrada_del_tutorial_con_un_texto_en_blanco_no_se_escribe`.

    Son nueve casos: antes de la corrección fallaban los nueve, y ahora pasan.
- **«Mi cuenta» contradecía al aviso de privacidad** (RNF-PRI-07, y el aviso de RNF-PRI-03, que es A).
  - Al borrar la cuenta decía «No se conserva ninguna copia», y el aviso dice, con razón, que lo
    guardado sigue en las copias de seguridad cifradas hasta que vencen.
  - Ahora dicen lo mismo, y lo exige
    `test_endurecimiento.py::test_borrar_la_cuenta_no_promete_lo_que_las_copias_de_seguridad_no_cumplen`,
    que fallaba antes.

Además:

- **Fechas.** Los informes del E-28 fechaban el 17 de septiembre las demostraciones y la puesta al día
  de la conformidad. Todo se hizo el 16 en hora local, como dicen los commits: la fecha salía de la hora
  UTC. Corregido en [`conformidad.md`](conformidad.md), [`demostraciones-e28.md`](demostraciones-e28.md)
  y [`asvs-nivel-1.md`](asvs-nivel-1.md).
- **Ejemplo de la interfaz de programación.** Al ejecutar el ejemplo del M-1 antes de publicarlo, faltaba
  el campo obligatorio `calculo`, y la respuesta era 422. El documento lleva ahora el cuerpo que responde
  200, y el 422 como ejemplo de error.
- **Restaurar deshace el cierre de sesiones.** La revocación de sesiones se guarda en la base, como
  generación de cada cuenta. Una copia anterior la devuelve atrás: una sesión cerrada después de la
  copia volvería a valer hasta que caducara. Por eso el procedimiento de restauración manda cambiar
  `CE_CLAVE_SESION` al restaurar, lo que cierra todas las sesiones. Es un paso del procedimiento, no un
  cambio de código.

## 5. Requisitos de prioridad B y C sin implementar

Se han revisado uno a uno contra el código para este cierre: los 54 requisitos B, el requisito C y
las 7 medidas B y C de la Tabla 16. El detalle, con la evidencia de cada fila, está en
[`requisitos-b-y-c.md`](requisitos-b-y-c.md); sustituye a la tabla de la revisión del E-28, que era
anterior a la fase de corrección.

| Estado | Requisitos (54 B y 1 C) | Medidas de la Tabla 16 (5 B y 2 C) | Total |
|---|---:|---:|---:|
| Implementado | 33 | 5 | 38 |
| Parcial | 17 | 0 | 17 |
| No implementado | 1 | 2 | 3 |
| Sin verificar | 4 | 0 | 4 |

**Todo lo que queda sin implementar es de prioridad C.** De prioridad B no queda ningún requisito sin
implementar, pero 17 lo están solo en parte y 4 no se pueden verificar desde el repositorio.

### Sin implementar (prioridad C)

| Requisito | Qué pide la ERS | Situación |
|---|---|---|
| RF-MUE-10 | Tomar con un solo clic la desviación típica de una variable métrica ya cargada | El cálculo del tamaño de muestra solo tiene el campo para escribirla |
| Asimetría (Tabla 16) | Coeficiente de asimetría g₁ (Anexo A.7) | Ni en el núcleo ni en la matriz de compatibilidad; la API rechaza pedirla. El Anexo B da −1.098989 |
| Curtosis (Tabla 16) | Coeficiente de curtosis g₂ (Anexo A.7) | Igual. El Anexo B da 2.388923 |

### Implementados en parte (prioridad B)

| Requisito | Qué falta |
|---|---|
| RF-IUS-05 · indicador de progreso | Falta en la rejilla (pegar, ejemplos, vaciar, páginas y orden de categorías), en la cuenta (guardar, eliminar y borrar) y en las exportaciones |
| RF-TIP-05 · categorías por arrastre | El orden se fija con los botones ↑ y ↓, no por arrastre |
| RF-TIP-06 · métrica discreta o continua | Solo se declara por la API; la pantalla no tiene el control |
| RF-CAL-10 · advertencias | No hay criterio de «media próxima a cero», y el aviso de atípicos solo sale en el diagrama de caja |
| RF-GRA-08 · paleta accesible | El 3:1 se cumple contra el borde, no entre colores contiguos (de 1,12:1 a 2,92:1); no hay análisis de daltonismo |
| RF-EXP-06 · explicaciones editables | Solo se editan el nombre, la definición y la referencia; la fórmula, el convenio y la sustitución siguen en el núcleo (decisión 8 del E-28, errata E-8 pendiente) |
| RF-TUT-04 · glosario completo | 13 de las 71 entradas, del Anexo D y sin cálculo, no tienen ejemplo ni referencia |
| RF-SES-05 · guardar conjuntos y análisis | Los conjuntos de datos solo se guardan como copia de un análisis guardado; no se guardan, listan ni eliminan por sí mismos |
| RNF-BDD-03 · validar antes de escribir | Algunas actualizaciones de valores internos no validan el documento entero. El defecto de la administración se corrigió en este cierre (apartado 4) |
| RNF-FIA-05 · la rejilla ante un fallo de red | Un bloque pegado durante el fallo se pierde, aunque el aviso diga que lo escrito sigue en su celda; el cambio de escala no se reintenta; tras un 502 o un 504 no se reintenta nada |
| RNF-SEG-07 · vulnerabilidades en cada integración | El análisis y el flujo de integración continua existen, pero sin repositorio remoto nunca se han ejecutado en una integración |
| RNF-MAN-03 · análisis estático en la integración continua | `ruff` y `mypy` pasan hoy, pero tampoco en una integración continua en marcha |
| RNF-MAN-06 · añadir una medida | Además del catálogo y el núcleo, obliga a tocar la presentación (`MEASURE_GROUPS`) y el glosario |
| RNF-POR-03 · imagen sin herramientas de desarrollo | La imagen final lleva `scripts/vulnerabilidades.py`, y `__pycache__` solo se excluye en la raíz del contexto |
| RNF-ACC-02 · contraste | La documentación de la API (la hoja de Swagger UI) tiene textos por debajo de 4,5:1 |
| RNF-ACC-05 · alternativa y tabla de cada gráfico | Las líneas ordenadas por filas o por otra variable no tienen tabla de datos |
| RNF-I18N-01 · textos externalizados | Quedan textos en el núcleo, en el glosario y el recorrido (módulos `.py`), en la documentación de la API y en las páginas de error de Nginx |

### Sin verificar (prioridad B)

| Requisito | Qué haría falta |
|---|---|
| RNF-USA-04 · terminología de la obra de referencia | Cotejar los términos con la edición de Lind que se usa en clase. Ya hay una incoherencia: el glosario dice «error estándar» y la medida se llama «Error típico de la media» |
| RNF-USA-05 · todo con teclado | Un recorrido completo y documentado solo con teclado; la inspección no encuentra operaciones solo de ratón |
| RNF-FIA-01 · 99 % de disponibilidad | Una sonda externa en horario laboral, durante al menos un mes, en el despliegue real |
| RNF-ACC-01 · WCAG 2.2 AA | Una auditoría criterio a criterio, con herramienta y con lector de pantalla |

## 6. Lo que queda y quién lo hace

| Qué | Para qué | Quién |
|---|---|---|
| Ver la pantalla en un navegador contra el despliegue con proxy (`https://localhost:18443/`, que sigue en marcha): aquí el antivirus bloquea el certificado propio | Completar la demostración del criterio 5 | El responsable, que decide cómo tratar el aviso del antivirus |
| Repetir el despliegue y las medidas de rendimiento en el servidor de la Universidad | Confirmar los criterios 5 y 6 en el entorno real | Quien opera el servicio |
| La prueba con cinco personas | Criterio 7 y RNF-USA-01 | El responsable del proyecto |
| V2.7.4 y V10.3.3 de ASVS | Criterio 8 y RNF-SEG-01 | Quienes operan el correo y el DNS de la Universidad |
| Crear el repositorio remoto | Publicar el código | El responsable, con sus credenciales |
