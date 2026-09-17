# Despliegue sin caché con un único comando

Calculadora Estadística UDA · 16 de septiembre de 2026 a las 23:51 a 17 de septiembre a las 00:16 (UTC−05:00) · `master` `6b8e8e6` ·
imagen `ce-uda:1.0.0` · **repetido el 17 de septiembre, de 16:46 a 16:53, con la imagen `ce-uda:1.1.0`
del código que se entrega: apartado 8** · ERS v1.5, criterio 5 del apartado 7.4, RNF-POR-01 y RNF-POR-04

## Resultado

**El sistema se construye sin caché y se despliega con un único comando, sin ningún paso manual, y
queda operativo.**

| Comprobación | Resultado |
|---|---|
| Construcción de la imagen sin caché | 1 min 23 s. Se descargaron los 168 paquetes de Debian de Chromium y OpenSSL (208 MB, más unos 10 MB de índices) y los 86 paquetes de PyPI (83 MB) |
| El único comando, sobre volúmenes nuevos | Termina en 15 s con código 0; los tres servicios, sanos a los 21 s |
| Lo que el arranque prepara solo | Las tres claves, la contraseña de MongoDB con su usuario y un certificado propio |
| Comunicaciones (`comprobar_despliegue.py`) | 7 correctas, 0 fallidas: redirección 301, TLS 1.2 y 1.3, TLS 1.1 rechazado, cabeceras de seguridad y `/api/v1/health` con MongoDB |
| Funciona a través del proxy | 11 de 11: pantalla, muestreo M-1 (n = 385), Anexo B.1 con los valores de la Tabla 36, PNG de 3000 × 1875 dibujado por el Chromium del contenedor, PDF, XLSX y documentación de la API |
| Copias dentro de los contenedores | El servicio `copias` sano y programado; copia, verificación, restauración en base nueva, negativa a restaurar sobre datos y copia sacada del servidor, cifrada |
| Recuperación | Con `CE_MONGO_BD` apuntando a la base restaurada y una clave de sesión nueva, todo vuelve sano en 25 s y pasan de nuevo las 7 y las 11 comprobaciones |
| Reinicio | `down` y `up -d` con los volúmenes conservados: sanos a los 21 s, sin regenerar claves ni certificado, con las bases intactas, y de nuevo las 7 y las 11 comprobaciones |
| Rendimiento, criterio 6 | Medido sobre el despliegue de la imagen 1.1.0: se cumple ([`rendimiento.md`](rendimiento.md)) |
| En un navegador | **No comprobado aquí**: el antivirus de la máquina bloquea el certificado propio (apartado 7) |
| Repetido con el código de la entrega | **Sí, apartado 8**: la imagen `ce-uda:1.1.0`, construida sin caché desde `6e7ddd2`, da lo mismo en la construcción, en el único comando, en el arranque, en las comunicaciones y en las comprobaciones funcionales |

## Qué significa «máquina limpia» aquí

El responsable eligió demostrarlo en la máquina de desarrollo, sin caché. Para acercarse a una máquina
limpia:

- **Se construyó desde una exportación de `master`** (`git archive`), no desde la copia de trabajo: sin
  entorno virtual, sin `__pycache__`, sin `.env` y con los finales de línea del repositorio, como un
  clon recién hecho en el servidor.
- **La construcción no usó caché** (`docker compose build --no-cache --pull`).
- **Se desplegó en un proyecto nuevo** (`-p ce-uda-limpio`), con redes y volúmenes nuevos: nada de
  despliegues anteriores.

Diferencias con una máquina limpia de verdad, que conviene conocer:

- **La imagen base no se volvió a descargar.** Sus capas ya estaban en el almacén de construcción, de la
  imagen anterior. `--pull` consultó el registro, y el resumen publicado de
  `python:3.12.14-slim-trixie` coincidía con el local (`sha256:78387bc3…`). En una máquina limpia se
  descargarían además unos 45 MB.
- **Las imágenes de Nginx y MongoDB ya estaban**, con las mismas etiquetas fijadas
  (`nginx:1.31.6-alpine3.24`, `mongo:8.0.30`).
- **Los puertos 80 y 443 los ocupa otro proyecto de esta máquina**, así que el comando llevó
  `CE_PUERTO_HTTP=18080` y `CE_PUERTO_HTTPS=18443`. Es la configuración de puertos que el manual
  prevé, no un paso manual.

## 1. Construcción sin caché

```text
$ docker compose -p ce-uda-limpio build --no-cache --pull app
```

De 23:51:05 a 23:52:28 (1 min 23 s), código 0. Del registro de BuildKit:

| Paso | Duración | Qué descargó |
|---|---:|---|
| Imagen base `python:3.12.14-slim-trixie@sha256:78387bc3…` | — | Nada: resumen comprobado en el registro y capas ya presentes (ver arriba) |
| `apt-get install chromium openssl` | 56,9 s | Los índices de Debian (unos 10 MB) y 168 paquetes: «168 newly installed», «Need to get 208 MB of archives» |
| `pip install ".[app]"` | 31,6 s | 86 paquetes de PyPI, 83,2 MB |
| Escritura de la imagen | 21,6 s | — |

Solo tres pasos salen como «CACHED»: la imagen base, el analizador del `Dockerfile` y un `WORKDIR`. Ninguno
ejecuta nada.

La imagen resultante:

```text
ce-uda:1.0.0   1.72GB   (id sha256:4aade044…)
Python 3.12.14 · numpy 2.4.6 · scipy 1.17.1 · fastapi 0.141.1 · pymongo 4.18.1 · kaleido 1.4.0 · plotly 7.0.0 · reportlab 5.0.1 · openpyxl 3.1.5 · pydantic 2.13.5
Chromium 152.0.7977.82 built on Debian GNU/Linux 13 (trixie)
OpenSSL 3.5.7 9 Jun 2026
```

Sin `pytest` («No module named 'pytest'») y sin `__pycache__` en `/aplicacion`. `/aplicacion/scripts` lleva
`chromium`, `chromium-sin-red`, `copia_seguridad.py`, `entrada.sh`, `vigilante.py` y `vulnerabilidades.py`.
Este último es una herramienta de la integración continua que la imagen no necesita (RNF-POR-03, parcial:
ver [`requisitos-b-y-c.md`](requisitos-b-y-c.md)).

## 2. El único comando

```text
$ CE_PUERTO_HTTP=18080 CE_PUERTO_HTTPS=18443 docker compose -p ce-uda-limpio up -d --build
 Image ce-uda:1.0.0 Built
 Network ce-uda-limpio_borde Created
 Network ce-uda-limpio_datos Created
 Volume ce-uda-limpio_ce-datos Created
 Volume ce-uda-limpio_ce-estado Created
 Volume ce-uda-limpio_ce-tls Created
 Volume ce-uda-limpio_ce-clave-mongo Created
 Container ce-uda-limpio-mongo-1 Healthy
 Container ce-uda-limpio-app-1 Healthy
 Container ce-uda-limpio-proxy-1 Started
código 0 a los 15 s
todos sanos a los 21 s
SERVICE   STATUS                    PORTS
app       Up 12 seconds (healthy)
mongo     Up 17 seconds (healthy)   27017/tcp
proxy     Up 6 seconds (healthy)    0.0.0.0:18080->80/tcp, [::]:18080->80/tcp, 0.0.0.0:18443->443/tcp, [::]:18443->443/tcp
```

(Se omiten las líneas intermedias de compose. `--build` reutilizó la imagen recién construida sin caché.)

- **Solo el proxy publica puertos**; MongoDB se queda en su red interna.
- **Lo que el arranque preparó solo**, según el registro de los contenedores:

```text
app-1    | arranque: generado CE_CLAVE_SESION en /estado/secretos.env
app-1    | arranque: generado CE_CLAVE_ADMIN en /estado/secretos.env
app-1    | arranque: generado CE_CLAVE_COPIAS en /estado/secretos.env
app-1    | arranque: sin certificado en /tls; se genera uno propio para localhost
app-1    | arranque: para producción, monte sobre /tls el certificado de la Universidad
mongo-1  | arranque de mongo: generada al azar la contraseña de la aplicación, guardada en /clave-mongo/clave.env
mongo-1  | arranque de mongo: creado el usuario de la aplicación: calculadora
```

## 3. Operativo

### Comunicaciones

```text
$ python scripts/comprobar_despliegue.py --servidor localhost --puerto-http 18080 --puerto-https 18443
Comunicaciones de https://localhost:18443/ y de http://localhost:18080/ (sin verificar el certificado):
  correcto      HTTP redirige a la misma ruta en HTTPS: 301 a https://localhost:18443/api/v1/health?comprobacion=rf-com-01
  correcto      TLS 1.2 conecta: negociado TLSv1.2
  correcto      TLS 1.3 conecta: negociado TLSv1.3
  correcto      TLS 1.1 se rechaza: el servidor la rechaza (TLSV1_ALERT_PROTOCOL_VERSION)
  correcto      Cabeceras de seguridad en /: Content-Security-Policy, X-Content-Type-Options, Referrer-Policy, Strict-Transport-Security
  correcto      Cabeceras de seguridad en /api/v1/health: Content-Security-Policy, X-Content-Type-Options, Referrer-Policy, Strict-Transport-Security
  correcto      /api/v1/health con MongoDB operativa: 200, operativo, con MongoDB operativa

7 correctas, 0 fallidas y 0 sin concluir.
```

### Lo que hace un usuario, a través del proxy

Un programa de comprobación con la biblioteca estándar, contra `https://localhost:18443`, con su propia
sesión:

```text
[ok] pantalla principal: 200, 80960 bytes, 20 ms
[ok] cabeceras de seguridad: las cuatro presentes
[ok] /api/v1/health: 200 {"estado":"operativo","motorVersion":"1.0.0","dependencias":[{"nombre":"motor_calculo","estado":"operativo",…
[ok] tamaño de muestra M-1: 200, n = 385, motor 1.0.0
[ok] crear el conjunto del Anexo B.1: 201, cookie de sesión: sí
[ok] análisis de Puntaje (Tabla 36): 201, {'media': 74.125, 'mediana': 73.5, 'varianza': 175.418478, 'desv_tipica': 13.244564, 'q1': 68.0, 'q3': 83.5}, 9 ms
[ok] histograma en PNG y SVG: 200, PNG 3000×1875 (158761 bytes), SVG 8073 caracteres, 0.22 s
[ok] exportación a PDF: 200, application/pdf, 91073 bytes, 0.17 s
[ok] exportación a XLSX: 200, 8890 bytes, 0.03 s
[ok] /api/v1/docs: 200
[ok] /api/v1/openapi.json: 200, OpenAPI 3.1.0, 12 operaciones

TODO CORRECTO
```

En la primera pasada, la exportación a XLSX respondió 422: la petición de prueba pedía las explicaciones, que
solo van en el PDF (RF-EXP-07). Era un error de la prueba, no de la aplicación; con la petición corregida,
todo pasa.

## 4. Copias de seguridad dentro de los contenedores

Las órdenes de [`docs/copia-de-seguridad-y-restauracion.md`](../docs/copia-de-seguridad-y-restauracion.md),
con el servicio `copias` arrancado con `docker compose --profile copias up -d` (sano a los 7 s). En Git Bash
de Windows hace falta `MSYS_NO_PATHCONV=1`, para que las rutas `/copias/…` no se traduzcan.

```text
$ docker compose --profile copias logs --no-log-prefix copias
Copias programadas: cada día a las 03:00 UTC en /copias, cifradas y conservadas 7 días.
Siguiente copia: 2026-09-18 03:00 UTC.

$ docker compose --profile copias run --rm --no-deps copias sh -c 'printf "caracteres de CE_CLAVE_COPIAS: "; sed -n "s/^CE_CLAVE_COPIAS=//p" /estado/secretos.env | tr -d "\n" | wc -c'
caracteres de CE_CLAVE_COPIAS: 63

$ docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py respaldar --archivo /copias/antes-de-actualizar.zip.cifrada
Copia cifrada hecha en /copias/antes-de-actualizar.zip.cifrada: 6 colecciones, 101 documentos.

$ docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py verificar --archivo /copias/antes-de-actualizar.zip.cifrada
Copia cifrada íntegra: 6 colecciones, 101 documentos de la base «ce_uda».

$ docker compose --profile copias run --rm --no-deps copias ls -l /copias
total 20
-rw------- 1 calculadora calculadora 19655 Sep 17 04:54 antes-de-actualizar.zip.cifrada

$ docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py restaurar --archivo /copias/antes-de-actualizar.zip.cifrada --base ce_uda_20260917
Restaurada en «ce_uda_20260917», con la integridad comprobada: 6 colecciones, 101 documentos.

$ docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py restaurar --archivo /copias/antes-de-actualizar.zip.cifrada --base ce_uda_20260917
Error: La base «ce_uda_20260917» no está vacía: tiene 6 colecciones. Se restaura siempre en una base vacía.
[código de salida: 1]

$ docker compose --profile copias cp copias:/copias/antes-de-actualizar.zip.cifrada .
 ce-uda-limpio-copias-1 Copied ce-uda-limpio-copias-1:/copias/antes-de-actualizar.zip.cifrada to .
antes-de-actualizar.zip.cifrada 19655 bytes, ZIP legible: False
```

(Se omiten las líneas de compose al crear cada contenedor. La clave se contó, no se escribió. La primera
vez, sacar la copia falló por la ruta de destino del guion de prueba, que Git Bash no traducía; se repitió
con el destino relativo del procedimiento.)

Los 101 documentos son el catálogo (24) y el tutorial (77): en este despliegue recién hecho no había
cuentas, y lo de las sesiones anónimas caduca y no se copia. La restauración con cuentas y análisis
guardados la demuestra [`prueba-restauracion.md`](prueba-restauracion.md).

## 5. Recuperación con la base restaurada

El paso 5 del procedimiento, con el `.env` al lado del `docker-compose.yml`:

```text
$ cat .env   (la clave, oculta)
CE_PUERTO_HTTP=18080
CE_PUERTO_HTTPS=18443
CE_MONGO_BD=ce_uda_20260917
CE_CLAVE_SESION=<clave nueva>
$ docker compose --profile copias up -d
[código de salida: 0]
todos sanos a los 25 s
$ docker compose exec app printenv CE_MONGO_BD
ce_uda_20260917
```

Después, el paso 6: `comprobar_despliegue.py` volvió a dar 7 correctas y la comprobación funcional
«TODO CORRECTO», ahora sobre la base restaurada. En MongoDB quedaron las dos bases, `ce_uda` y
`ce_uda_20260917`: la anterior se conserva, como manda el procedimiento.

Terminada la demostración, el despliegue volvió a la base `ce_uda` y a la clave generada, para la medida de
rendimiento ([`rendimiento.md`](rendimiento.md)).

## 6. Reinicio con los volúmenes conservados

Después de la medida de rendimiento, con el `.env` solo con los puertos:

```text
$ docker compose --profile copias down
 Container ce-uda-limpio-copias-1 Removed
 Container ce-uda-limpio-proxy-1 Removed
 Container ce-uda-limpio-app-1 Removed
 Container ce-uda-limpio-mongo-1 Removed
 Network ce-uda-limpio_datos Removed
 Network ce-uda-limpio_borde Removed
$ docker volume ls (del proyecto)
ce-uda-limpio_ce-clave-mongo
ce-uda-limpio_ce-copias
ce-uda-limpio_ce-datos
ce-uda-limpio_ce-estado
ce-uda-limpio_ce-tls
$ docker compose --profile copias up -d
los cuatro servicios sanos a los 21 s
$ docker compose logs app mongo | grep arranque
mongo-1 | arranque de mongo: al día el usuario de la aplicación: calculadora
$ bases en MongoDB
ce_uda
ce_uda_20260917
$ python scripts/comprobar_despliegue.py --servidor localhost --puerto-http 18080 --puerto-https 18443
7 correctas, 0 fallidas y 0 sin concluir.
$ python humo.py https://localhost:18443
TODO CORRECTO
```

La aplicación no vuelve a generar ninguna clave ni el certificado: su registro no tiene ninguna línea
«generado». MongoDB reutiliza su contraseña y solo pone al día el usuario. Las dos bases siguen ahí.

## 7. En un navegador: no comprobado en esta máquina

Se intentó abrir `https://localhost:18443/` en dos navegadores: el del panel de la aplicación y un
Chromium de Playwright, con un contexto que aceptaba el certificado propio. Los dos quedan bloqueados
**antes de llegar al despliegue**: el antivirus de la máquina, Kaspersky Premium, intercepta el HTTPS de
los navegadores y responde con su propia página y un estado 499:

> Kaspersky Premium · Se evitó la visita a un sitio web no confiable

Saltarse o cambiar esa protección es una decisión de quien administra el equipo, así que no se hizo.
Lo que sí se comprobó a través del proxy, sin navegador:

- la pantalla (`GET /` 200, con las cuatro cabeceras de seguridad);
- todas las operaciones de la API, con las imágenes de Chromium dentro del contenedor.

Queda por ver en un navegador que la pantalla funciona con la política de contenidos del proxy. Hay
tres maneras:

- abrir `https://localhost:18443/` en un navegador que el antivirus no intercepte;
- añadir una excepción para esa dirección;
- montar el certificado de la Universidad.

El flujo principal en el navegador se demostró, sin proxy, en la demostración D1
([`demostraciones-e28.md`](demostraciones-e28.md)).

## 8. Repetido con el código de la entrega: imagen `ce-uda:1.1.0`

17 de septiembre de 2026, de 16:46 a 16:53 (UTC−05:00) · rama `rediseno` `6e7ddd2` · imagen
`ce-uda:1.1.0` · ERS v1.5

Los siete apartados anteriores se hicieron con la imagen **1.0.0**, antes del motor 1.1.0, del paquete
de robustez y del rediseño de la interfaz. El cierre dejaba dicho que convenía repetirlo con el código
que se entrega: esto es esa repetición, hecha igual —exportación del repositorio, construcción sin
caché y el único comando sobre volúmenes nuevos—, y **sale igual**.

| Comprobación | Imagen 1.0.0 | Imagen 1.1.0 |
|---|---|---|
| Construcción sin caché | 1 min 23 s | **1 min 15 s** |
| El único comando, con volúmenes nuevos | código 0 a los 15 s; los tres sanos a los 21 s | **código 0 a los 14 s; los tres sanos a los 21 s** |
| Lo que el arranque prepara solo | Las tres claves, la contraseña y el usuario de MongoDB y el certificado propio | **Las mismas siete líneas, una por una** |
| Comunicaciones (`comprobar_despliegue.py`) | 7 correctas, 0 fallidas | **7 correctas, 0 fallidas** |
| Funcionales a través del proxy (`humo.py`) | 11 de 11 | **11 de 11** |
| Rendimiento, criterio 6 | Las 8 operaciones dentro de su p95 y de su máximo | **Las 8, también** ([`rendimiento.md`](rendimiento.md)) |

Cómo se hizo, y en qué se diferencia de lo de arriba:

- **La exportación es del código de la entrega**, `6e7ddd2`, con `git archive HEAD`: sin entorno
  virtual, sin `__pycache__` y sin `.env`, como un clon recién hecho.
- **La construcción**, `docker compose build --no-cache --pull app`, de 16:46:58 a 16:48:13. La imagen
  sigue pesando 1,72 GB.
- **El despliegue se hizo en un proyecto nuevo**, `ce-uda-entrega`, con **volúmenes nuevos**, en vez de
  borrar los del proyecto anterior: así se demuestra otra vez el primer arranque sin destruir la
  demostración de ayer, que queda parada y entera en `ce-uda-limpio`.

```text
$ CE_PUERTO_HTTP=18080 CE_PUERTO_HTTPS=18443 CE_PETICIONES_POR_MINUTO=1000000 \
    docker compose -p ce-uda-entrega up -d --build
 Volume ce-uda-entrega_ce-clave-mongo Created
 Volume ce-uda-entrega_ce-datos Created
 Container ce-uda-entrega-mongo-1 Healthy
 Container ce-uda-entrega-app-1 Healthy
 Container ce-uda-entrega-proxy-1 Started
código 0 a los 14 s
SERVICE   STATUS                   PORTS
app       Up 13 seconds (healthy)
mongo     Up 19 seconds (healthy)  27017/tcp
proxy     Up 8 seconds (healthy)   0.0.0.0:18080->80/tcp, 0.0.0.0:18443->443/tcp
```

`CE_PETICIONES_POR_MINUTO` va en el comando porque después se mide el rendimiento y los 20 usuarios
salen de la misma dirección: sin eso, el límite de RF-API-05 los frenaría. No es un paso del
despliegue: al terminar las medidas se repitió el comando sin esa variable, el servicio volvió a
levantarse sano con el límite en su valor por defecto —120 peticiones por minuto, comprobado dentro del
contenedor— y las 7 comprobaciones de comunicaciones salieron otra vez correctas. **El despliegue queda
en marcha así**, en `https://localhost:18443/`, para que se pueda ver en un navegador (apartado 7).

- **Lo que el arranque preparó solo**, en el registro de los contenedores, es lo mismo del apartado 2:
  las tres claves en `/estado/secretos.env`, el certificado propio para `localhost`, el aviso de montar
  el de la Universidad en producción, y la contraseña y el usuario `calculadora` de MongoDB.
- **Comunicaciones:** las 7 correctas, 0 fallidas y 0 sin concluir —redirección 301, TLS 1.2 y 1.3,
  TLS 1.1 rechazado, las cuatro cabeceras de seguridad en `/` y en `/api/v1/health`, y `/api/v1/health`
  con MongoDB operativa.
- **Funcionales a través del proxy:** las 11 correctas. Lo que cambia respecto a la 1.0.0 es lo que se
  esperaba del rediseño y del motor nuevo:
  - la pantalla pesa **87 329 bytes** en lugar de 80 960;
  - `/api/v1/health` y el cálculo de muestra responden con el **motor 1.1.0** (M-1 sigue dando
    n = 385);
  - el análisis del Anexo B.1 devuelve **exactamente los mismos valores** de la Tabla 36: media
    74.125, mediana 73.5, varianza 175.418478, desviación típica 13.244564, Q1 68.0 y Q3 83.5;
  - el PNG del histograma sigue saliendo a 3000 × 1875 (158 761 bytes, idéntico), el PDF pesa 91 920
    bytes y el XLSX 8889, y la documentación de la API publica las mismas 12 operaciones.
