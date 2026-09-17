# Informe de rendimiento

**Calculadora Estadística UDA** · ERS v1.5, apartado 4.4 (Tabla 21, RNF-REN-01 a RNF-REN-06) y criterio de aceptación 6 del apartado 7.4.

**Medido sobre el código de la entrega** el 17 de septiembre de 2026, de las 16:51 a las 17:06 (UTC−05:00), con `scripts/rendimiento.py`: rama `rediseno` `6e7ddd2`, imagen `ce-uda:1.1.0` construida sin caché desde una exportación del repositorio y desplegada con un único comando sobre volúmenes nuevos ([`despliegue-limpio.md`](despliegue-limpio.md), apartado 8). Lleva el motor 1.1.0, el paquete de robustez, el rediseño de la interfaz y las funciones B y C que faltaban. Los datos completos están en [`rendimiento.json`](rendimiento.json) (modelo de sesiones, límites y sin bloqueo) y [`robustez.json`](robustez.json) (peor caso). La medida de la imagen **1.0.0**, del 16 y 17 de septiembre sobre `6b8e8e6`, queda en las columnas de comparación, y la de `ba991af` se conserva al final.

## Veredicto

**El criterio de aceptación 6 se cumple sobre el código de la entrega.** Con 20 usuarios concurrentes trabajando en sesión durante 10 minutos sobre los límites de la Tabla 25, las ocho operaciones de la Tabla 21 quedan dentro de su objetivo p95 y de su máximo admisible, sin un solo error. La imagen medida se construyó sin caché desde el código que se entrega, así que el criterio ya no descansa en la medida de la 1.0.0.

| Requisito | Resultado |
|---|---|
| RNF-REN-01 · Tabla 21 con 20 usuarios | **Cumple.** Las 8 operaciones, con 0 errores. La más justa, en proporción a su objetivo, es el cálculo del tamaño de muestra: 38 ms de p95 para un objetivo de 50, que es el más estrecho de la Tabla 21 (ver *Riesgos*). El PDF da 2038 ms para 3000. |
| RNF-REN-02 · 100 000 filas × 50 columnas | **Cumple por importación de archivo** (vista previa 1,0 s, confirmación 4,0 s, seis medidas de las 50 variables 1,7 s). Por la interfaz en JSON, ese tamaño con decimales ocupa 24 MB y se rechaza con un mensaje que dice cómo cargarlo: ver *Riesgos*. |
| RNF-REN-03 · 10 MB configurables | **Cumple.** `CE_MAX_MB_ARCHIVO`; el límite lo aplica el proxy (Tabla 24) con el mensaje de la aplicación. |
| RNF-REN-04 · rechazo explícito, sin agotar la memoria | **Cumple.** Cada exceso responde con el límite y el valor recibido; en el peor caso nada muere, nada se queda sin memoria y nada intercambia. |
| RNF-REN-05 · proceso ≤ 1 GB | **Cumple.** Pico del proceso: 544 MB en sesión y 715 MB en el peor caso. |
| RNF-REN-06 · lo largo no bloquea | **Cumple.** Con 4 análisis de 100 000 filas en curso, el cálculo del tamaño de muestra responde en 193 ms de p95 (1 ms sin carga). |

## Cómo se mide

### Qué operaciones

| Operación de la Tabla 21 | Lo que hace la prueba |
|---|---|
| Carga inicial de la pantalla de trabajo | `GET /` con el conjunto de 100 000 × 4 de la sesión en la rejilla. |
| Importación y validación de un archivo de 10 MB | `POST /api/v1/datasets/import`, vista previa de una encuesta CSV de exactamente 10 485 760 bytes (92 046 filas × 45 columnas: métricas, discretas, nominal y 40 preguntas). |
| Conjunto completo de medidas, 10 000 y 100 000 filas | `POST /api/v1/analyses` sobre la variable métrica de un conjunto de 10 000 o 100 000 filas × 4 columnas: todas las medidas que admite su escala (Tabla 16), la tabla de frecuencias, el diagrama de caja y los percentiles 5, 10, 90 y 95. |
| Especificación de un gráfico, 10 000 filas | `POST /api/v1/charts`, histograma. |
| Gráfico en PNG a 300 ppp | Lo mismo, pidiendo además la imagen PNG (3000 × 1875 píxeles). |
| Exportación a PDF, 10 resultados y 5 gráficos | `POST /api/v1/exports/pdf`: un análisis registrado de 10 medidas y cinco gráficos de 10 000 filas (histograma, caja, barras y sectores agrupados en intervalos, y líneas por número de caso), con las explicaciones. |
| Cálculo del tamaño de muestra | `POST /api/v1/sample-size`: proporción, 95 %, ±5 %, población de 8500. |

Cada usuario tiene su propia sesión con sus propios conjuntos, que se crean antes de medir y no cuentan.

### Con qué carga

La ERS no define qué significa «20 usuarios concurrentes». El usuario eligió (16 de septiembre de 2026):

- **Modelo de sesiones, el que juzga el criterio 6.** Los 20 usuarios recorren las ocho operaciones en bucle, cada uno empezando por una distinta, con una pausa al azar de 5 a 15 s entre operación y operación (semilla fija), durante 10 minutos. Unas 140 medidas por operación.
- **Peor caso, como prueba de robustez.** Los 20 a la vez en la misma operación, sin pausas, cinco rondas: 100 medidas por operación. No se juzga contra la Tabla 21; se exige que nada muera, que no se agote la memoria y que todo rechazo lleve su mensaje.

### Dónde se mide el tiempo

El apartado 4.4 manda medir «en el servidor, desde la recepción de la petición hasta el envío de la respuesta». Se toma el `$request_time` del proxy Nginx de cada petición, emparejado por su identificador. El tiempo de la aplicación no sirve: no ve la espera hasta que el bucle de eventos lee la petición. En la medida de partida, el cálculo del tamaño de muestra tardaba 13 ms en la aplicación y 711 ms en el proxy.

### Entorno

| | |
|---|---|
| Máquina | Intel Core i7-14700 (28 hilos), 31,6 GB, Windows 11 Pro |
| Contenedores | Docker Desktop 29.5.3 y Compose 5.1.4 sobre WSL2 (núcleo 6.18.33.1), 15,4 GB para la máquina virtual |
| Límites (Tabla 25) | proxy 0,5 vCPU y 256 MB; aplicación 2 vCPU y 1 GB; MongoDB 1 vCPU y 1 GB |
| Imagen | `ce-uda:1.1.0` construida sin caché desde una exportación de `rediseno` `6e7ddd2` ([`despliegue-limpio.md`](despliegue-limpio.md), apartado 8): Python 3.12.14, Chromium 152.0.7977.82; MongoDB 8.0.30 |
| Configuración | la de `docker-compose.yml`, con `CE_PETICIONES_POR_MINUTO=1000000`: los 20 usuarios salen de la misma dirección y el límite de RF-API-05 los frenaría |
| Otros contenedores | la máquina es de desarrollo: durante la medida había otros 27 contenedores de otros proyectos en marcha, y el despliegue anterior (`ce-uda-limpio`) quedó **parado**, no borrado |

Docker da a cada contenedor, además de su límite de memoria, otro tanto de intercambio. La prueba mide también cuánto usa: **cero** en las medidas finales.

### Cómo repetirla

```bash
CE_PETICIONES_POR_MINUTO=1000000 docker compose up -d --build
python tasks.py rendimiento   # sesiones, límites y sin bloqueo → informes/rendimiento.json
python tasks.py robustez      # peor caso → informes/robustez.json
```

`tasks.py` usa los nombres de contenedor del proyecto por defecto y el puerto 443. En la máquina de medida, los puertos 80 y 443 estaban ocupados y el despliegue era el proyecto `ce-uda-limpio`, así que se llamó directamente al programa:

```bash
python scripts/rendimiento.py --base https://127.0.0.1:18443 --aplicacion ce-uda-entrega-app-1 --proxy ce-uda-entrega-proxy-1 --sesiones 10 --limites --bloqueo --salida informes/rendimiento.json
python scripts/rendimiento.py --base https://127.0.0.1:18443 --aplicacion ce-uda-entrega-app-1 --proxy ce-uda-entrega-proxy-1 --salida informes/robustez.json
```

**Con la máquina en reposo.** Las cifras del proxy incluyen la espera en cola, así que lo que corra a
la vez en la máquina se mide también: una tanda lanzada mientras se ejecutaban las baterías de
pruebas, y contra unos contenedores recién arrancados, dio 63 ms de p95 en el tamaño de muestra —por
encima de su objetivo de 50— con la aplicación respondiendo en 0,7 ms. Repetida con la máquina
tranquila, la misma imagen dio 37 ms. Se cuenta en *Riesgos*.

## Resultados de la entrega

### Modelo de sesiones: criterio 6

Tiempos en milisegundos, medidos en el proxy. La última columna es la medida de la imagen **1.0.0**, para comparar.

| Operación | Volumen | Medidas | p50 | **p95** | Máximo | Objetivo p95 / máximo | Veredicto | *1.0.0: p95 / máximo* |
|---|---|---:|---:|---:|---:|---:|---|---|
| Carga inicial de la pantalla | – | 140 | 194 | **657** | 2700 | 2000 / 4000 | cumple | *579 / 2897* |
| Importación y validación | 10 MB | 141 | 1484 | **3366** | 5146 | 5000 / 15 000 | cumple | *3028 / 5341* |
| Conjunto completo de medidas | 10 000 filas | 143 | 21 | **194** | 476 | 300 / 1000 | cumple | *213 / 375* |
| Conjunto completo de medidas | 100 000 filas | 144 | 214 | **707** | 1225 | 1500 / 4000 | cumple | *540 / 1113* |
| Especificación de un gráfico | 10 000 filas | 144 | 12 | **134** | 367 | 500 / 2000 | cumple | *140 / 280* |
| Gráfico en PNG a 300 ppp | – | 142 | 172 | **478** | 693 | 1500 / 4000 | cumple | *542 / 1540* |
| Exportación a PDF | 10 resultados y 5 gráficos | 143 | 1046 | **2038** | 3800 | 3000 / 8000 | cumple | *2273 / 3258* |
| Cálculo del tamaño de muestra | – | 138 | 1 | **38** | 78 | 50 / 200 | cumple | *32 / 137* |

Sin errores, sin muertes por memoria y sin reinicios. Memoria del contenedor de la aplicación: 544 MB de pico del proceso, 714 MB sin caché, 795 MB con caché, 0 MB de intercambio.

**El rediseño no se nota en la Tabla 21.** La pantalla pesa 87 329 bytes en lugar de 80 960 y sirve
además tres letras propias, que el navegador pide una vez y guarda; la medida es del documento, no de
sus recursos. Lo que se mueve entre las dos imágenes son décimas en ambas direcciones —el PDF baja de
2273 a 2038 ms, la importación sube de 3028 a 3366— y ninguna queda más cerca de su objetivo que antes.

### Peor caso: robustez

Los 20 usuarios a la vez en cada operación, 100 medidas por operación. No se juzga contra la Tabla 21.

| Operación | p95 / máximo (ms) | Errores | Pico del proceso / sin caché / intercambio (MB) | Robustez | *1.0.0: p95 / máximo* |
|---|---:|---|---:|---|---|
| Medidas, 10 000 filas | 535 / 970 | – | 444 / 605 / 0 | resiste | *603 / 767* |
| Medidas, 100 000 filas | 7376 / 10 086 | – | 689 / 848 / 0 | resiste | *6067 / 7823* |
| Especificación de un gráfico | 351 / 354 | – | 532 / 691 / 0 | resiste | *314 / 315* |
| PNG a 300 ppp | 3038 / 3126 | – | 503 / 729 / 0 | resiste | *2759 / 2990* |
| Importación de 10 MB | 25 507 / 26 927 | – | 670 / 828 / 0 | resiste | *24 794 / 25 729* |
| PDF | 15 904 / 16 777 | – | 566 / 790 / 0 | resiste | *15 986 / 16 583* |
| Tamaño de muestra | 23 / 32 | – | 514 / 718 / 0 | resiste | *20 / 31* |
| Carga inicial de la pantalla | 5297 / 6209 | – | 715 / 917 / 0 | resiste | *6431 / 6825* |

Ninguna muerte por memoria, ningún reinicio y ningún error. El pico sin caché llegó a 917 MB, de 1024.

### Límites: RNF-REN-02, RNF-REN-03 y RNF-REN-04

Un solo usuario; tiempos del cliente.

| Caso | Entrega (1.1.0) | *1.0.0* |
|---|---|---|
| 100 000 × 50 por importación: vista previa | 200 en 1012 ms | *200 en 1011 ms* |
| 100 000 × 50 por importación: confirmar | 201 en 4014 ms | *201 en 3961 ms* |
| 100 000 × 50: seis medidas de las 50 variables | 201 en 1727 ms | *201 en 1827 ms* |
| 100 000 × 50 decimales en JSON (24 MB) | 413: «El envío ocupa 24.02 MB y no puede superar 10 MB. Para cargar un conjunto de datos grande, impórtelo como archivo CSV, TSV o XLSX, que ocupa menos que en JSON.» | *igual* |
| 100 001 filas | 422: «El archivo tiene 100 001 filas de datos y el máximo admitido es 100 000.» | *igual* |
| 51 columnas | 422: «El archivo tiene 51 columnas y el máximo admitido es 50.» | *igual* |
| Archivo de 10 MB y 100 KB | 413: «El envío ocupa 10.10 MB y el archivo no puede superar 10 MB.» | *igual* |

### Sin bloqueo: RNF-REN-06

Una sonda pide el tamaño de muestra cada 100 ms, primero sola y después con cuatro usuarios calculando sin parar el conjunto completo de medidas de 100 000 filas. Tiempos en el proxy.

| | p50 | p95 | Máximo | *1.0.0: p95* |
|---|---:|---:|---:|---:|
| Sonda sola | 1 ms | 1 ms | 2 ms | *1 ms* |
| Sonda con los cuatro cálculos en curso | 82 ms | 193 ms | 201 ms | *190 ms* |
| Cada cálculo de 100 000 filas, cuatro a la vez | 952 ms | 1126 ms | 1294 ms | *1041 ms* |

### Comparación con la imagen 1.0.0

Entre las dos medidas cambió el motor (1.0.0 → 1.1.0, con la asimetría y la curtosis), el paquete de
robustez, el rediseño de la interfaz y las funciones de prioridad B y C que faltaban.

- **Modelo de sesiones.** Las ocho siguen cumpliendo, y los cambios son de décimas en las dos
  direcciones: el PDF baja de 2273 a 2038 ms de p95 y la pantalla sube de 579 a 657, con objetivos de
  3000 y 2000. Ninguna se acerca más a su objetivo que antes, salvo la muestra, que sigue siendo la
  más justa en proporción (38 ms para 50).
- **Peor caso.** También resisten las ocho, con 0 errores. Las medidas de 100 000 filas suben de 6067 a
  7376 ms de p95 y la pantalla baja de 6431 a 5297; el resto se mueve menos de un 10 %. Como no se
  juzga contra la Tabla 21, lo que importa es que nada muere, nada intercambia y nada falla sin
  explicarse, y así sigue siendo.
- **Memoria.** El pico sin caché del peor caso pasa de 899 a 917 MB, de 1024: quedan 107 MB de margen
  en lugar de 125. Es lo único que estrecha el rediseño, y va en *Riesgos*.

La comparación con `ba991af`, anterior a la fase de corrección del E-28, está en el apartado
siguiente.

## Medidas anteriores

De la **imagen 1.0.0** (`master` `6b8e8e6`, del 16 de septiembre a las 23:57 al 17 a las 00:14) quedan
arriba, en las columnas de comparación, el p95 y el máximo de cada operación, que es lo que se juzga; el
resto de sus cifras está en el histórico del repositorio y en [`cierre-e30.md`](cierre-e30.md).

Lo que sigue es la medida de `ba991af`, del 16 de septiembre, al cerrar los bloques de rendimiento y
antes de la fase de corrección del E-28. *Antes* es aquí la medida de partida, sobre el código anterior
a esos bloques.

### Modelo de sesiones: criterio 6

Tiempos en milisegundos, medidos en el proxy. *Antes* es la medida de partida, de 5 minutos, sobre el código anterior a este trabajo.

| Operación | Volumen | Medidas | p50 | **p95** | Máximo | Objetivo p95 / máximo | Veredicto | *Antes: p95 / máximo* |
|---|---|---:|---:|---:|---:|---:|---|---|
| Carga inicial de la pantalla | – | 140 | 174 | **526** | 1757 | 2000 / 4000 | cumple | *7519 / 9657* |
| Importación y validación | 10 MB | 141 | 1260 | **2274** | 4155 | 5000 / 15 000 | cumple | *46 131 / 48 242* |
| Conjunto completo de medidas | 10 000 filas | 143 | 18 | **189** | 668 | 300 / 1000 | cumple | *12 320 / 16 916* |
| Conjunto completo de medidas | 100 000 filas | 145 | 170 | **419** | 722 | 1500 / 4000 | cumple | *9929 / 13 533* |
| Especificación de un gráfico | 10 000 filas | 144 | 13 | **144** | 284 | 500 / 2000 | cumple | *5168 / 6597* |
| Gráfico en PNG a 300 ppp | – | 145 | 164 | **455** | 791 | 1500 / 4000 | cumple | *18 440 / 19 385, 7 errores* |
| Exportación a PDF | 10 resultados y 5 gráficos | 144 | 824 | **2511** | 3066 | 3000 / 8000 | cumple | *53 504 / 54 268, 11 errores* |
| Cálculo del tamaño de muestra | – | 140 | 2 | **37** | 118 | 50 / 200 | cumple | *711 / 1563* |

Sin errores. Memoria del contenedor de la aplicación: 534 MB de pico del proceso, 756 MB sin caché, 839 MB con caché, 0 MB de intercambio. En la medida de partida el núcleo mató dos veces un proceso de Chromium por falta de memoria.

La medida anterior, con el mismo código y 10 minutos, dio lo mismo: las ocho cumplen, con el PDF en 2891 ms de p95 y 3236 ms de máximo.

### Peor caso: robustez

Los 20 usuarios a la vez en cada operación, 100 medidas por operación.

| Operación | p95 / máximo (ms) | Errores | Pico sin caché / intercambio (MB) | Robustez | *Antes* |
|---|---:|---|---:|---|---|
| Medidas, 10 000 filas | 421 / 465 | – | 152 / 0 | resiste | *p95 1924* |
| Medidas, 100 000 filas | 5020 / 7220 | – | 505 / 0 | resiste | *p95 13 338* |
| Especificación de un gráfico | 250 / 261 | – | 279 / 0 | resiste | *p95 314* |
| PNG a 300 ppp | 2460 / 2515 | – | 542 / 0 | resiste | *p95 2367* |
| Importación de 10 MB | 21 511 / 22 876 | – | 781 / 0 | resiste | *las 100 fallaron: la aplicación murió dos veces por memoria* |
| PDF | 14 113 / 14 191 | – | 697 / 0 | resiste | *p95 36 645, 49 errores, 3 muertes de Chromium por memoria* |
| Tamaño de muestra | 9 / 9 | – | 638 / 0 | resiste | *p95 8* |
| Carga inicial de la pantalla | 5016 / 5751 | – | 875 / 0 | resiste | *p95 10 149* |

Ninguna muerte por memoria, ningún reinicio y ningún error: ni siquiera las negativas explícitas de «servidor ocupado» que el presupuesto de memoria prevé, que tras el bloque 1 aún aparecían en la importación. Con veinte importaciones de 10 MB a la vez, la memoria las deja pasar de dos en dos: por eso tardan 21,5 s, que no es un objetivo de este modo de carga.

### Límites: RNF-REN-02, RNF-REN-03 y RNF-REN-04

Un solo usuario.

| Caso | Ahora | *Antes* |
|---|---|---|
| 100 000 × 50 por importación: vista previa | 200 en 948 ms | *200 en 7011 ms* |
| 100 000 × 50 por importación: confirmar | 201 en 3766 ms | *201 en 13 917 ms* |
| 100 000 × 50: seis medidas de las 50 variables | 201 en 1654 ms | *201 en 7799 ms* |
| 100 000 × 50 decimales en JSON (24 MB) | 413: «El envío ocupa 24.02 MB y no puede superar 10 MB.» | *413 con la página de error de Nginx, sin mensaje* |
| 100 001 filas | 422: «El archivo tiene 100 001 filas de datos y el máximo admitido es 100 000.» | *igual* |
| 51 columnas | 422: «El archivo tiene 51 columnas y el máximo admitido es 50.» | *igual* |
| Archivo de 10 MB y 100 KB | 413: «El envío ocupa 10.10 MB y el archivo no puede superar 10 MB.» | *igual* |

### Sin bloqueo: RNF-REN-06

Una sonda pide el tamaño de muestra cada 100 ms, primero sola y después con cuatro usuarios calculando sin parar el conjunto completo de medidas de 100 000 filas. Tiempos en el proxy.

| | p50 | p95 | Máximo |
|---|---:|---:|---:|
| Sonda sola | 1 ms | 3 ms | 3 ms |
| Sonda con los cuatro cálculos en curso | 98 ms | 152 ms | 214 ms |
| Cada cálculo de 100 000 filas, cuatro a la vez | 794 ms | 954 ms | 1024 ms |

Los cálculos largos corren en hilos y sueltan el GIL cada milisegundo: la sonda espera unas décimas de segundo, pero nunca a que termine un cálculo.

## Qué se cambió

### Bloque 1 · Robustez (commits `4028bbb` y `fc852f8`)

- **Límite de subida en el proxy con el mensaje de la aplicación.** El proxy rechazaba con su página de error; ahora pide el mensaje a la aplicación, con el tamaño recibido.
- **Presupuesto de memoria** (`app/capacity.py`): el límite del contenedor menos lo que ocupan la aplicación y Chromium. Las operaciones que ocupan mucha memoria la reservan antes de empezar; en la interfaz de programación, si no hay en 60 s, responden 503 «servidor ocupado» con `Retry-After`; la pantalla espera.
- **Dibujante de imágenes por turnos fuera de Kaleido**: un dibujo que fallaba ya no cancela los que esperan. `init: true` recoge los procesos de Chromium y `MALLOC_ARENA_MAX=2` limita la memoria que Python retiene.

### Bloque 2 · Velocidad (commit `037c303`)

Cada cambio se midió antes y después, dentro y fuera del contenedor:

- **Importación por columnas.** Leer, decidir el separador decimal y tipificar se hace columna a columna con operaciones de C, equivalentes a las de antes: se comprueban contra el código anterior con 3000 ejemplos al azar (`tests/unit/test_vias_rapidas.py`). Con 100 000 × 50 y un solo usuario, la vista previa pasó de 7,0 a 0,95 s y la confirmación de 13,9 a 3,8 s (tabla de límites).
- **Núcleo sin recálculos.** Un análisis de 20 medidas sacaba 22 veces los valores numéricos de la variable, los ordenaba 14 veces, calculaba 4 veces la suma de cuadrados y escribía los 100 000 términos de su sustitución para enseñar cuatro. Ahora cada cosa se calcula una vez (`Variable.derived`). Mismos resultados: la batería de validación completa pasa. 100 000 filas: de 498 a 135 ms fuera del contenedor.
- **Pantalla**: la rejilla y la zona D comparten una sola tipificación del conjunto (100 000 × 50: de 4,6 a 0,9 s).
- **Fuera del bucle de eventos**: la tipificación de análisis, gráficos, tarjetas y confirmación de importación va a hilos, y los hilos sueltan el GIL cada milisegundo (`GIL_SWITCH_SECONDS`).
- **Chromium.** Se encontraron tres problemas:
  - un navegador se quedó colgado al abrirse y dejó sin imágenes a todos durante tres minutos: abrirlo y cerrarlo tienen ahora plazo, y el que no responde se mata;
  - el proceso que dibuja retenía unos 21 MB por imagen, y había que renovarlo cada 10 dibujos: 82 reaperturas de 1,5 s en 10 minutos. Ahora llama a `gc()` tras cada dibujo, gracias a `--js-flags=--expose-gc`, y la memoria no crece. La recogida de las herramientas de desarrollo también la frenaba, pero tiraba el código compilado y cada dibujo pasaba de 200 a 740 ms;
  - los turnos van por prioridad: primero las imágenes sueltas, luego la siguiente imagen de un documento ya empezado, por orden de comienzo, y al final la primera de un documento nuevo.
- **PDF.** Las imágenes se incrustan sin máscara de transparencia, que era opaca, y sin ASCII85. Cada una se prepara en un hilo en cuanto se dibuja, mientras el navegador dibuja la siguiente, y se escribe directamente. Escribir el PDF, fuera del contenedor, pasó de 672 a 45 ms; y el documento sale idéntico, byte a byte, tanto si las imágenes llegan preparadas como si se preparan al escribirlo.
- **Memoria recalibrada** con el código nuevo, operación por operación, en el contenedor.

### Decisiones del usuario (commit `ba991af`)

Con 7 de las 8 operaciones cumpliendo y el PDF en 4,8 s de p95:

1. **Gráficos del PDF a 300 ppp del ancho al que se imprimen**: 2055 × 1284 píxeles, en lugar de los 3000 × 1875 del PNG suelto. Impresos se ven igual. El PDF bajó a 3,21 s.
2. **Gráficos de líneas con más de 1000 puntos sin marcadores**: a esa densidad se solapan, y dibujarlos era casi la mitad del tiempo de cada PDF. Cambia también en pantalla, porque es la misma especificación (RF-GRA-06). El PDF bajó a 2,89 s y, en la medida final, a 2,51 s.
3. **Sin proceso de cálculo aparte** (el «bloque 3» del plan). El trabajo pesado que no retiene el GIL ya ocupa el segundo núcleo. Otro proceso costaría unos 80 MB, que entonces no había, y no mejoraría el PDF, que depende de Chromium.

Descartado tras medirlo: una segunda pestaña de Chromium, que da un 14 % más de capacidad a cambio de unos 130 MB.

## Riesgos y pendientes

1. **El cálculo del tamaño de muestra es el de margen más estrecho, y no por la aplicación.**
   - Da 38 ms de p95 para un objetivo de 50 —el objetivo más ajustado de la Tabla 21— mientras la aplicación responde en 0,7 ms: lo demás es espera en la cola del proxy, que tiene medio vCPU y va detrás de las operaciones largas. Una tanda lanzada con la máquina ocupada, con las baterías de pruebas corriendo y los contenedores recién arrancados, dio **63 ms de p95 y 247 ms de máximo**, por encima de su objetivo; repetida en reposo, y con la imagen de la entrega, 37 y 38 ms. Es lo primero que se saldría de la Tabla 21 si el servicio comparte máquina con otra carga.
   - **El PDF** da 2038 ms para un objetivo de 3000 y depende de un único Chromium: con más usuarios, o con PDF de más gráficos, es lo siguiente.
   - Las medidas de 10 000 filas dan 194 ms para un objetivo de 300.
2. **Margen de memoria.**
   - El pico sin caché fue de 714 MB en sesión y de 917 MB en el peor caso, de 1024: 107 MB de margen, frente a los 125 de la imagen 1.0.0.
   - Además, el contenedor puede intercambiar hasta 1 GB, porque es lo que Docker da por defecto. Si se prefiere un límite estricto, habría que añadir `memswap_limit: 1g` al servicio. Es una decisión de despliegue, y no se ha cambiado.
3. **RNF-REN-02 por la interfaz en JSON.** 100 000 × 50 decimales ocupan 24 MB y superan el límite general de envío del proxy, 10 MB, que protege la memoria: leer un conjunto en JSON ocupa unas 45 veces lo que pesa. Se rechaza con un mensaje que explica cómo cargarlo, y por importación de archivo el mismo tamaño sí se admite. Admitirlo también en JSON exigiría reducir antes la memoria de esa ruta.
4. **Medido en una máquina de desarrollo**, con Docker Desktop sobre WSL2 y otros proyectos en marcha; los vCPU de la Tabla 25 son hilos de un i7-14700. Conviene repetir `tasks.py rendimiento` y `tasks.py robustez` en el servidor de la Universidad antes de la entrega, **con la máquina en reposo**: el punto 1 muestra cuánto se mueve el resultado si no lo está.
5. **RF-API-05 desactivado durante la medida**, porque todas las peticiones salen de la misma dirección. El límite por dirección no forma parte de lo medido.
6. **Piezas internas de dos bibliotecas.** La escritura de imágenes del PDF usa atributos internos de reportlab 5.0.1, y el dibujante usa la función con la que choreographer mata un navegador. Las versiones están fijadas y hay pruebas que lo cubren, pero al actualizar cualquiera de las dos hay que revisarlo.
7. **`gc()` depende del lanzador de la imagen** (`scripts/chromium`; lo comprueba `tests/unit/test_despliegue.py`). Fuera de la imagen, por ejemplo al desarrollar en Windows, la basura no se recoge y Chromium crece hasta que se renueva, cada 500 dibujos.
