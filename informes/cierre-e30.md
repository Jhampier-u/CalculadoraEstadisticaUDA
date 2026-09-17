# Cierre del proyecto (E-30), puesto al día

Calculadora Estadística UDA · cierre del 16 de septiembre de 2026, con el despliegue y el rendimiento
del 17 · **puesto al día el 17 de septiembre de 2026** sobre `78f9312`, con el motor **1.1.0**, el
paquete de robustez, la **ERS v1.5**, el rediseño de la interfaz y las funciones que faltaban ya
integrados · imagen `ce-uda:1.1.0`, construida sin caché desde el código que se entrega ·
ERS v1.5, apartados 4.8 y 7.4

Este informe prepara la entrega:

- la documentación de soporte del apartado 4.8;
- los nueve criterios de aceptación del apartado 7.4, uno por uno, con su evidencia;
- los requisitos de prioridad B y C que quedan sin implementar.

**Regla del cierre: no se da por cumplido nada que no se haya demostrado ejecutando algo.** Todo lo
que este informe da por cumplido se ha vuelto a ejecutar sobre el código que se entrega, salvo lo que
se dice expresamente. Las cifras de los criterios 2, 3 y 4 son de las ejecuciones del **17 de
septiembre** sobre `78f9312`; las de los criterios 5 y 6, de la imagen **1.1.0**, construida sin caché
desde el código que se entrega y desplegada con el único comando sobre volúmenes nuevos esa misma
tarde.

## Veredicto

**El producto aún no es aceptable según el apartado 7.4**, que exige los nueve criterios a la vez:

- **se cumplen seis**: el 2, el **3 —ya sin la salvedad, porque la asimetría y la curtosis están
  implementadas—**, el 4, el 5, el 6 y el 9. El 5 y el 6 se demostraron el 17 de septiembre, primero con la
  imagen 1.0.0 y después, ya por la tarde, con la **imagen 1.1.0 construida sin caché desde el código
  que se entrega**, con permiso del responsable;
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
| 2 | Batería de validación completa, sin fallos, con su informe | **Se cumple** | **123 pruebas** en verde el 17 de septiembre sobre `78f9312`; [`validacion-numerica.md`](validacion-numerica.md), regenerado con el motor 1.1.0: «Los tres niveles pasan» | — |
| 3 | El Anexo B, por la interfaz de programación, devuelve exactamente los valores esperados | **Se cumple** | `test_anexo_b_api.py`: 7 de 7 (B.2 a B.8), dentro de las 518 de integración del 17 de septiembre. **La salvedad ha desaparecido:** el motor 1.1.0 implementa la asimetría (−1.098989) y la curtosis (2.388923) de la Tabla 36, y la interfaz de programación ya las sirve | — |
| 4 | Cobertura del núcleo ≥ 90 % de líneas y de ramas | **Se cumple** | El 17 de septiembre, sobre `78f9312`: **99,92 % de líneas y 99,41 % de ramas**, con 2823 pruebas unitarias | — (deja de ser el 100 % de líneas del cierre: véase el apartado 4) |
| 5 | Despliegue en una máquina limpia con un único comando, operativo | **Se cumple, demostrado en esta máquina sin caché** | [`despliegue-limpio.md`](despliegue-limpio.md), **repetido con la imagen 1.1.0 del código que se entrega** (apartado 8): construcción sin caché en 1 min 15 s, el único comando en 14 s sobre volúmenes nuevos, los tres servicios sanos a los 21 s, 7 comprobaciones de comunicaciones y 11 funcionales a través del proxy; las copias, la recuperación y el reinicio quedan demostrados sobre la 1.0.0 | Verlo en un navegador: aquí, el antivirus bloquea el certificado propio |
| 6 | Tabla 21 con 20 usuarios concurrentes sobre la Tabla 25 | **Se cumple** | [`rendimiento.md`](rendimiento.md), **sobre la imagen 1.1.0 del código que se entrega**: las 8 operaciones dentro de su p95 y de su máximo, 0 errores; el peor caso resiste | — · Conviene repetirlo en el servidor de la Universidad, que es donde importa |
| 7 | Cinco usuarios de las tres clases, flujo básico en menos de 3 minutos sin ayuda | **No realizado** | Material listo en [`prueba-usuarios/`](prueba-usuarios/) | Hacer la prueba con cinco personas |
| 8 | Ninguna revisión de seguridad detecta incumplimientos de ASVS nivel 1 | **No cerrado** | [`asvs-nivel-1.md`](asvs-nivel-1.md): 125 controles, 0 incumplimientos conocidos, 2 pendientes | V2.7.4 (entrega cifrada del correo) y V10.3.3 (DNS), con quien los opera |
| 9 | Documentación de soporte del apartado 4.8 completa | **Se cumple** | Los cinco documentos, en el apartado siguiente | — |

## 1. Documentación de soporte (apartado 4.8)

Las comprobaciones de esta tabla son las del cierre, del 16 de septiembre, salvo donde se diga otra cosa.

| Documento que pide la ERS | Dónde está | Comprobado |
|---|---|---|
| Manual de instalación y despliegue: requisitos previos, variables de entorno, arranque, parada y actualización | [`docs/manual-instalacion-y-despliegue.md`](../docs/manual-instalacion-y-despliegue.md) | Sus variables de entorno coinciden con las que leen `app/config.py`, `docker-compose.yml`, `scripts/entrada.sh`, `mongo/` y `nginx/`: no nombra ninguna que no exista, y solo omite las internas que fija el propio compose (directorios de volúmenes y límites calculados). Sus órdenes de arranque, parada con `down`, comprobación y registro se ejecutaron en el despliegue sin caché ([`despliegue-limpio.md`](despliegue-limpio.md)); la de actualización (`git pull`) no |
| Manual de administración del catálogo y del contenido del tutorial | [`docs/manual-administracion-de-contenidos.md`](../docs/manual-administracion-de-contenidos.md) | La prueba de restauración siguió su flujo: entrada con los dos factores y edición de una medida del catálogo (200) |
| Documentación de la interfaz de programación, generada y publicada por el propio sistema | `/api/v1/docs` y `/api/v1/openapi.json`, con la guía de uso [`docs/interfaz-de-programacion.md`](../docs/interfaz-de-programacion.md) | Hoy a las 22:15, contra la aplicación en marcha: `/api/v1/docs` 200; la especificación publicada es idéntica a `contratos/openapi-v1.json` (OpenAPI 3.1.0, 12 operaciones); el ejemplo del documento responde 200 con n = 385 |
| Informe de ejecución de la batería de validación numérica, con sus resultados | [`informes/validacion-numerica.md`](validacion-numerica.md) | **Regenerado el 17 de septiembre a las 17:15** por la propia batería, con el motor 1.1.0 y la ERS v1.5 |
| Procedimiento de copia de seguridad y restauración, con constancia de una prueba de restauración efectiva | [`docs/copia-de-seguridad-y-restauracion.md`](../docs/copia-de-seguridad-y-restauracion.md) y [`informes/prueba-restauracion.md`](prueba-restauracion.md) | Prueba ejecutada de 22:24 a 22:25, con la salida literal de cada orden; y las órdenes del procedimiento, dentro de los contenedores de la imagen 1.0.0 ([`despliegue-limpio.md`](despliegue-limpio.md)) |

## 2. Los nueve criterios, uno por uno

### Criterio 1 · Requisitos de prioridad A verificados y documentados — no se cumple aún

**Evidencia.** [`informes/conformidad.md`](conformidad.md) recorre los 113 requisitos A del apartado 4, con
el método de verificación que les asigna la ERS, la prueba o la inspección que sostiene cada veredicto
y lo que falta. Tras la fase de corrección, el despliegue sin caché y la tanda que se integró después
quedan **111 cumplidos, 2 parciales y 0 incumplidos**. Las baterías que sostienen esos veredictos
pasan el 17 de septiembre sobre el código que se entrega (apartado 3).

**Qué falta.** Los dos parciales no esperan código, sino verificaciones que el repositorio no puede hacer
solo. RNF-POR-01 y RNF-POR-04, que también lo eran, quedaron cumplidos con el despliegue sin caché
(criterio 5).

| Requisito | Qué falta | Criterio |
|---|---|---|
| RNF-USA-01 · flujo básico en menos de 3 minutos | La prueba con cinco personas | 7 |
| RNF-SEG-01 · ASVS nivel 1 | V2.7.4 y V10.3.3, del correo y el DNS de la Universidad | 8 |

### Criterio 2 · Batería de validación numérica — se cumple

**Evidencia, vuelta a ejecutar el 17 de septiembre sobre `78f9312`:** `pytest -m validation` →
**123 passed, 4002 deselected in 16.12s**, código 0. El informe
[`informes/validacion-numerica.md`](validacion-numerica.md) lo regeneró la propia batería, ya con el
motor **1.1.0** y la ERS **v1.4**:

| Nivel | Referencia | Comprobaciones con criterio | No cumplen |
|---|---|---:|---:|
| 1 | Valores certificados del NIST StRD | 14 | 0 |
| 2 | SciPy 1.17.1 y R 4.5.3, 500 conjuntos | **30 medidas** (26 000 comparaciones por referencia) | 0 |
| 3 | Anexo B de la ERS v1.5 | **79** | 0 |

Las comprobaciones han crecido de 108 a 123 porque la asimetría y la curtosis entran ahora en los tres
niveles: en el 2 se contrastan con `scipy.stats.skew(bias=True)` y `scipy.stats.kurtosis(fisher=True,
bias=True)` y con R, y en el 3 con los valores de la Tabla 36. En el nivel 2 son las únicas medidas
cuyo valor exacto puede ser cero con datos que varían, y la batería lo trata aparte.

**A tener en cuenta.** La batería se ejecutó con el Python de la máquina de desarrollo, **3.14.5**. La
imagen del despliegue lleva Python 3.12.14 con las mismas versiones fijadas de NumPy (2.4.6) y SciPy
(1.17.1), que son las que calculan (comprobado en la imagen 1.0.0). Repetirla dentro de la imagen exigiría
instalar en ella las herramientas de prueba y R, que la imagen de producción no lleva a propósito.

### Criterio 3 · El Anexo B por la interfaz de programación — se cumple

**Evidencia, vuelta a ejecutar el 17 de septiembre.** `tests/integration/test_anexo_b_api.py`, contra
un MongoDB efímero: **7 de 7**, dentro de la batería de integración sobre `78f9312` (**518 passed in
498.89s**). Cada prueba carga los datos con `POST /api/v1/datasets`, pide lo que comprueba el anexo y
compara la respuesta con la tabla, al sexto decimal que fija el Anexo B. Las frecuencias relativas se
comparan con los cuatro decimales de sus tablas.

| Prueba | Tabla |
|---|---|
| `test_b2_medidas_descriptivas_de_puntaje_tabla_36` | 36, con el convenio por defecto y los alternativos |
| `test_b3_diagrama_de_caja_de_puntaje_tabla_37` | 37 |
| `test_b4_tabla_de_frecuencias_de_puntaje_tabla_38` | 38 |
| `test_b5_tabla_de_frecuencias_de_facultad_tabla_39` | 39 |
| `test_b6_tamano_de_muestra_tabla_40` | 40, los cinco casos |
| `test_b7_casos_negativos_tabla_41` | 41, los nueve casos |
| `test_b8_variable_ordinal_tablas_43_y_44` | 43 y 44 |

**La salvedad del cierre ha desaparecido.** El informe del 16 de septiembre anotaba que la Tabla 36 da
también la asimetría (−1.098989) y la curtosis (2.388923), medidas de **prioridad C** que no se habían
implementado y que la interfaz de programación rechazaba: si el criterio 3 se leía como «todos los
valores del Anexo B», esos dos no se devolvían.

**El motor 1.1.0 las implementa** (Anexo A.7), y `test_b2_medidas_descriptivas_de_puntaje_tabla_36` las
pide y las compara con la Tabla 36 como a las demás (`tests/integration/test_anexo_b_api.py:87, 93`).
Se hizo exactamente lo que el cierre decía que costaría: entraron en el catálogo de medidas, la versión
del motor subió de 1.0.0 a **1.1.0** —menor, porque ninguna medida existente cambia de valor— y la
batería de validación se repitió entera, con las dos medidas nuevas en los niveles 2 y 3. Con esto, el
Anexo B se devuelve completo por la interfaz de programación y **el criterio 3 se cumple sin salvedad**.

### Criterio 4 · Cobertura del núcleo — se cumple

**Evidencia, vuelta a medir el 17 de septiembre sobre `78f9312`.** La orden que usa
`python tasks.py cobertura` para el núcleo: `pytest tests/unit --cov=core --cov-branch`, solo con las
pruebas unitarias.

- Resultado de pytest: **2823 passed in 35.62s** (eran 2295 en el cierre).
- Cifras del núcleo: **core · líneas 99,92 %, core · ramas 99,41 %** (mínimo 90 %). **Se cumple.**

**Deja de ser el 100,00 % de líneas del cierre**, y conviene decirlo: el código que entró con el motor
1.1.0 dejó tres puntos sin cubrir, `core/boxplot.py:127` (el recuento de atípicos con la variable sin
valores válidos), `core/texts.py:36` (la rama que convierte en tupla una lista del recurso, que hoy
`core/es.toml` no tiene) y una rama parcial de `core/models.py`. Ninguno pone en riesgo el criterio,
que pide el 90 %, pero conviene cubrirlos o dejar dicho por qué no.

El resto del sistema, que la ERS pide al 70 % (RNF-MAN-02, prioridad B), se midió también hoy:
**96,20 %** en `app`, con todas las pruebas salvo la validación (`pytest -m "not validation"`:
**4002 passed in 568.84s**).

### Criterio 5 · Despliegue en una máquina limpia con un único comando — se cumple, demostrado en esta máquina sin caché

**Evidencia, ejecutada el 16 y 17 de septiembre**, con permiso del responsable, que eligió hacerlo aquí
y sin caché. Está en [`informes/despliegue-limpio.md`](despliegue-limpio.md), con la salida literal.
Se hizo primero con la imagen 1.0.0 y **se repitió entero el 17 por la tarde con la imagen 1.1.0**,
construida sin caché desde el código que se entrega (apartado 8 de ese informe): la construcción, el
único comando sobre volúmenes nuevos, el arranque que se prepara solo, las comunicaciones y las
comprobaciones funcionales salen igual, con el motor 1.1.0 y la pantalla rediseñada.

- **La imagen `ce-uda:1.0.0`**, construida sin caché desde una exportación de `master`, sin nada de la
  copia de trabajo. Tardó 1 min 23 s y descargó 168 paquetes de Debian (208 MB) y 86 de PyPI (83 MB).
  Lleva Python 3.12.14, las versiones fijadas y Chromium 152, y no lleva `pytest`. **La `ce-uda:1.1.0`,
  del código que se entrega, se construyó igual y tardó 1 min 15 s.**
- **El único comando**, `docker compose up -d --build`, en un proyecto nuevo, sin `.env` y con
  volúmenes nuevos: termina en 15 s, y los tres servicios están sanos a los 21 s. El arranque generó
  solo las claves, la contraseña y el usuario de MongoDB y el certificado. **Con la 1.1.0: 14 s, sanos
  a los 21 s y las mismas siete líneas de arranque.**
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

**Evidencia, ejecutada el 17 de septiembre de las 16:51 a las 17:16**, sobre el despliegue sin caché de
la imagen **1.1.0**, construida desde el código que se entrega, con los límites de la Tabla 25. Está en
[`informes/rendimiento.md`](rendimiento.md), `informes/rendimiento.json` y `informes/robustez.json`. La
medida de la imagen 1.0.0, del 16 y 17 de septiembre, queda en las columnas de comparación de ese
informe.

- **Modelo de sesiones** (el que eligió el responsable): 20 usuarios durante 10 minutos, con 138 a 144
  medidas por operación. **Las ocho operaciones de la Tabla 21 quedan dentro de su p95 y de su máximo,
  sin un error.**

  | Operación | p95 / máximo (ms) | Objetivo | *1.0.0* |
  |---|---:|---:|---:|
  | Carga inicial de la pantalla | 657 / 2700 | 2000 / 4000 | *579 / 2897* |
  | Importación de 10 MB | 3366 / 5146 | 5000 / 15 000 | *3028 / 5341* |
  | Medidas, 10 000 filas | 194 / 476 | 300 / 1000 | *213 / 375* |
  | Medidas, 100 000 filas | 707 / 1225 | 1500 / 4000 | *540 / 1113* |
  | Especificación de un gráfico | 134 / 367 | 500 / 2000 | *140 / 280* |
  | PNG a 300 ppp | 478 / 693 | 1500 / 4000 | *542 / 1540* |
  | PDF, 10 resultados y 5 gráficos | 2038 / 3800 | 3000 / 8000 | *2273 / 3258* |
  | Tamaño de muestra | 38 / 78 | 50 / 200 | *32 / 137* |

- **Memoria:** 544 MB de pico del proceso y 714 MB del contenedor sin caché, sin intercambio.
- **Peor caso**, como prueba de robustez, medido también sobre la 1.1.0: los 20 a la vez en cada
  operación. Las ocho resisten, con 0 errores, 0 muertes por memoria y 0 reinicios. El pico sin caché
  llegó a 917 MB, de 1024.
- **Límites y sin bloqueo:** se cumplen. Con cuatro análisis de 100 000 filas en curso, el tamaño de
  muestra responde en 193 ms de p95, y solo 1 ms sin carga.

**A tener en cuenta** (riesgos del informe):

- lo más justo, en proporción a su objetivo, es el **tamaño de muestra**: 38 ms para 50, con la
  aplicación respondiendo en 0,7 ms. Lo demás es cola en el proxy, que tiene medio vCPU. Una tanda
  lanzada con la máquina ocupada —las baterías de pruebas corriendo a la vez— dio 63 ms y se salió del
  objetivo; con la máquina en reposo, 37 y 38 ms en dos tandas. **La medida exige una máquina
  tranquila**, y así se dice en el informe;
- después van el PDF (2038 ms para 3000) y las medidas de 10 000 filas (194 ms para 300);
- el margen de memoria del peor caso se estrecha un poco con el rediseño: 917 MB de 1024, frente a los
  899 de la 1.0.0;
- se midió en la máquina de desarrollo, con otros proyectos en marcha: conviene repetirlo en el
  servidor de la Universidad, que es donde importa.

### Criterio 7 · Prueba con cinco usuarios — no realizada

**Lo que hay.** [`informes/prueba-usuarios/`](prueba-usuarios/):

- el guion del facilitador, con el criterio de éxito y el perfil de las cinco personas (dos del
  personal administrativo, dos estudiantes y una persona del profesorado);
- la tarjeta de la tarea, con las 20 primeras notas del Anexo B.1;
- la hoja de registro.

Un piloto en el navegador comprobó que el flujo se completa y encontró un defecto, ya corregido.

**Qué falta.** Hacer la prueba con cinco personas reales y rellenar la hoja. No la puede hacer el
equipo de desarrollo: la ERS pide usuarios sin experiencia previa. **Hágase sobre la interfaz
rediseñada**, no sobre la del piloto: la pantalla cambió de aspecto, con la barra de pasos
Datos → Análisis → Resultados y el botón de tema, y el material de `prueba-usuarios/` conviene
revisarlo antes por si alguna instrucción nombra algo que ya no está donde estaba.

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

## 3. Lo ejecutado

### 3.1 En la puesta al día del 17 de septiembre de 2026, sobre el código de la entrega

Hora de Ecuador (UTC−05:00), con el motor 1.1.0, el paquete de robustez, la ERS v1.5, el rediseño y
las funciones que faltaban ya integrados. Las baterías se volvieron a pasar enteras por la tarde, con
RF-IUS-05 cerrado; las cifras son las de esa última tanda.

| Qué | Resultado |
|---|---|
| `pytest -m "not validation and not integration"` | **3486 passed**, 641 deselected, 75.54 s |
| `pytest -m integration`, contra MongoDB, Nginx y los vigilantes en contenedores efímeros | **518 passed**, 3609 deselected, 8 min 20 s |
| `pytest -m validation` | **123 passed**, 4004 deselected, 16.77 s |
| `ruff check .` | «All checks passed!» |
| `ruff format --check .` | «238 files already formatted» |
| `mypy` | «Success: no issues found in 207 source files» |
| `pytest tests/unit --cov=core --cov-branch` | **2823 passed** in 35.62 s; núcleo 99,92 % de líneas y 99,41 % de ramas |
| `pytest -m "not validation" --cov=app --cov=core --cov-branch` | **4002 passed** in 568.84 s; `app` al 96,20 % |

**Pasan las 4127 pruebas del repositorio**: 3486 sin servicios, 518 de integración y 123 de
validación. Eran 3446 en el cierre.

**El despliegue y las medidas se repitieron esa misma tarde** con la imagen **1.1.0**, construida sin
caché desde una exportación del código que se entrega y desplegada con el único comando sobre volúmenes
nuevos: la construcción tardó 1 min 15 s, el comando 14 s, los tres servicios quedaron sanos a los 21 s,
las 7 comprobaciones de comunicaciones y las 11 funcionales salieron correctas, las 8 operaciones de la
Tabla 21 quedaron dentro de su objetivo y el peor caso resistió. Los criterios 5 y 6 ya no descansan en
la imagen 1.0.0 ([`despliegue-limpio.md`](despliegue-limpio.md), apartado 8, y
[`rendimiento.md`](rendimiento.md)).

### 3.2 En el cierre del 16 de septiembre de 2026

Hora de Ecuador (UTC−05:00). Primero sobre el código de `4cd32f4`, tal como llegó al cierre. Después,
sobre el código final de entonces, con las dos correcciones del apartado 4.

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

En el cierre pasaban las 3446 pruebas del repositorio: 2876 sin servicios, 462 de integración y 108 de
validación. Hoy son **4127** (apartado 3.1).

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

## 3.3 Lo que se integró entre el cierre y esta puesta al día

Sobre `91b5114`, el commit del cierre del E-30, y en este orden. Cada bloque llegó con sus pruebas, y
las baterías completas pasan con todo integrado (apartado 3.1).

| Bloque | Qué trae | Qué requisitos cierra |
|---|---|---|
| Motor **1.1.0** | Asimetría y curtosis del Anexo A.7, con su validación de niveles 2 y 3; las advertencias que faltaban de RF-CAL-10; el registro de una medida nueva solo en el núcleo; el glosario completo; los textos del núcleo, del glosario y del recorrido a archivos de recursos | asimetría y curtosis (C), RF-CAL-10, RNF-MAN-06, RF-TUT-04; RNF-I18N-01 en parte |
| Robustez (WP-R) | La cola de escrituras de la rejilla, los guiones de producción en la imagen, la validación de toda actualización parcial, el contraste de la documentación de la API y la tabla de datos de las líneas | RNF-FIA-05, RNF-POR-03, RNF-BDD-03, RNF-ACC-02, RNF-ACC-05 |
| **ERS v1.4** y **v1.5** | La v1.4 trae las erratas E-1 a E-19 sobre la v1.3, entre ellas la E-8 (catálogo y fórmula), la E-18 (criterio de RF-CAL-10) y la E-19 (registro de una medida); la v1.5, publicada el mismo día, añade la E-20 (RNF-PRI-03: una cuenta conserva también los conjuntos guardados) y la E-21 (CU-11: esa copia no se borra si los datos están guardados como conjunto) | RF-EXP-06, sin tocar código |
| Rediseño de la interfaz | Identidad propia, tema claro y oscuro con su botón y su cookie técnica, letra Atkinson Hyperlegible servida por la propia aplicación, barra de pasos Datos → Análisis → Resultados y cabecera común | — (no cambia ningún veredicto; sí las citas de los informes) |
| Funciones que faltaban (WP-A, WP-B, WP-C) | Declarar una métrica discreta o continua desde la rejilla, ordenar las categorías arrastrando, los indicadores de progreso, los conjuntos de datos guardados con nombre propio, tomar con un clic la desviación típica y la paleta accesible | RF-TIP-06, RF-TIP-05, RF-SES-05, RF-MUE-10, RF-GRA-08; RF-IUS-05, que quedó entero al añadirse después el indicador de la zona D |

**Efecto sobre los criterios:** el **3** pierde su salvedad y pasa a cumplirse limpio; el **4** sigue
cumpliéndose con cifras nuevas; los demás no cambian de veredicto.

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

## 5. Requisitos de prioridad B y C

Se revisaron uno a uno contra el código para este cierre —los 54 requisitos B, el requisito C y las 7
medidas B y C de la Tabla 16— y se han **vuelto a revisar el 17 de septiembre** sobre `ae78dd9`, con
todo lo integrado después, y otra vez tras cerrar RF-IUS-05 en `b05c500`. El detalle, con la evidencia y las citas de cada fila, está en
[`requisitos-b-y-c.md`](requisitos-b-y-c.md); sustituye a la tabla de la revisión del E-28, que era
anterior a la fase de corrección.

| Estado | Requisitos (54 B y 1 C) | Medidas de la Tabla 16 (5 B y 2 C) | Total | En el cierre |
|---|---:|---:|---:|---:|
| Implementado | 48 | 7 | **55** | 38 |
| Parcial | 3 | 0 | **3** | 17 |
| No implementado | 0 | 0 | **0** | 3 |
| Sin verificar | 4 | 0 | **4** | 4 |

**No queda nada sin implementar**, ni de prioridad B ni de prioridad C. Lo que el cierre daba por no
implementado —la asimetría, la curtosis y RF-MUE-10— está hecho, y con ello desaparece la salvedad del
criterio 3. De los 54 requisitos B quedan 3 implementados solo en parte —ninguno por el código de la
aplicación— y 4 que no se pueden verificar desde el repositorio.

### Sin implementar

**Ninguno.** Estos tres lo estaban en el cierre:

| Requisito | Qué pedía la ERS | Cómo quedó |
|---|---|---|
| RF-MUE-10 (C) | Tomar con un solo clic la desviación típica de una variable métrica ya cargada | Hecho en WP-C: bajo el campo de la desviación típica hay un botón por cada variable que la admite, con el convenio vigente y con la procedencia a la vista |
| Asimetría (Tabla 16, C) | Coeficiente de asimetría g₁ (Anexo A.7) | Hecha en el motor 1.1.0, con su validación de niveles 2 y 3. Devuelve la −1.098989 de la Tabla 36 |
| Curtosis (Tabla 16, C) | Coeficiente de curtosis g₂ (Anexo A.7) | Igual. Devuelve la 2.388923 de la Tabla 36 |

### Implementados en parte (prioridad B): 3

Ninguno de los tres depende ya del código de la aplicación.

| Requisito | Qué falta |
|---|---|
| RNF-SEG-07 · vulnerabilidades en cada integración | El análisis y el flujo de integración continua existen, pero el repositorio sigue sin remoto, así que nunca se han ejecutado en una integración. No depende del código |
| RNF-MAN-03 · análisis estático en la integración continua | `ruff`, `ruff format` y `mypy` pasan hoy sin un solo aviso, pero tampoco en una integración continua en marcha. No depende del código |
| RNF-I18N-01 · textos externalizados | El núcleo lee sus textos de `core/es.toml`, y el glosario y el recorrido de sus `.toml`. Quedan las descripciones y los ejemplos de la documentación de OpenAPI, que FastAPI publica desde el código, y las páginas de error de Nginx, que sirve el proxy cuando la aplicación no responde |

**Las catorce filas restantes se cerraron** después del cierre: RF-TIP-05, RF-TIP-06, RF-CAL-10,
RF-GRA-08, RF-EXP-06, RF-TUT-04, RF-SES-05, RNF-BDD-03, RNF-FIA-05, RNF-MAN-06, RNF-POR-03,
RNF-ACC-02, RNF-ACC-05 y RF-IUS-05, la última: le faltaba el indicador de la zona D, que se vuelve a
pintar entera —leyendo el conjunto— cada vez que cambian los datos, el módulo o la selección. Ahora lo
declara la propia zona, con el texto «Actualizando lo que se puede calcular…» en su cabecera, fuera de
lo que sustituyen las respuestas, y lo heredan todas sus peticiones. Sin indicador quedan solo
operaciones que no llegan al segundo, a las que el requisito no obliga. RF-EXP-06 no necesitó código: la ERS v1.4 incorpora la errata E-8, que deja
en el catálogo solo lo editable y pone la fórmula en el núcleo, que es lo que estaba implementado.

### Sin verificar (prioridad B): 4

| Requisito | Qué haría falta |
|---|---|
| RNF-USA-04 · terminología de la obra de referencia | Cotejar los términos con la edición de Lind que se usa en clase. La incoherencia interna que señalaba el cierre —«error estándar» en el glosario frente a «Error típico de la media» en la medida— está resuelta desde el motor 1.1.0 |
| RNF-USA-05 · todo con teclado | Un recorrido completo y documentado solo con teclado; la inspección no encuentra operaciones solo de ratón, y el arrastre de RF-TIP-05 conserva los botones ↑ y ↓ como alternativa |
| RNF-FIA-01 · 99 % de disponibilidad | Una sonda externa en horario laboral, durante al menos un mes, en el despliegue real |
| RNF-ACC-01 · WCAG 2.2 AA | Una auditoría criterio a criterio, con herramienta y con lector de pantalla, ahora en los dos temas. Ya no arrastra requisitos incumplidos: RF-GRA-08, RNF-ACC-02 y RNF-ACC-05 están hechos |

### Dos diferencias con la ERS v1.4, ya corregidas en la v1.5

Decididas por el responsable el 17 de septiembre de 2026, **a favor de la aplicación**, y publicadas
ese mismo día en la **ERS v1.5** como erratas E-20 y E-21. Ya no hay diferencia entre lo que la
aplicación hace y lo que la especificación dice:

- **RNF-PRI-03** (errata **E-20**) enumeraba lo que conserva una cuenta y no nombraba los conjuntos de
  datos guardados, que la aplicación conserva también. El aviso de privacidad de la pantalla sí los
  nombra.
- **CU-11** (errata **E-21**): una copia de datos que además está guardada como conjunto no se borra
  al eliminar el último análisis que la usa.

## 6. Lo que queda y quién lo hace

| Qué | Para qué | Quién |
|---|---|---|
| Ver la pantalla en un navegador contra el despliegue con proxy (`https://localhost:18443/`, que sigue en marcha): aquí el antivirus bloquea el certificado propio | Completar la demostración del criterio 5 | El responsable, que decide cómo tratar el aviso del antivirus |
| Repetir el despliegue y las medidas de rendimiento **en el servidor de la Universidad** | Confirmar los criterios 5 y 6 en el entorno real. Con el código que se entrega ya están confirmados aquí, con la imagen 1.1.0 | Quien opera el servicio |
| La prueba con cinco personas, sobre la interfaz rediseñada | Criterio 7 y RNF-USA-01 | El responsable del proyecto |
| V2.7.4 y V10.3.3 de ASVS | Criterio 8 y RNF-SEG-01 | Quienes operan el correo y el DNS de la Universidad |
| Crear el repositorio remoto y poner en marcha la integración continua | Publicar el código y cerrar RNF-SEG-07 y RNF-MAN-03 | El responsable, con sus credenciales |
| Cubrir los tres puntos del núcleo que quedaron sin prueba, o dejar dicho por qué no | Volver al 100 % de líneas del criterio 4 | El equipo de desarrollo |
| Levantar el acta de la demostración de RF-SES-05 en el navegador | Completar su verificación D | El equipo de desarrollo |
