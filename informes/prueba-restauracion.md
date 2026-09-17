# Prueba de restauración

Calculadora Estadística UDA · 16 de septiembre de 2026, 22:24 a 22:25 (UTC−05:00) · commit `4cd32f4` ·
motor 1.0.0 · ERS v1.3, apartado 4.8 y RNF-BDD-04

La ERS pide, entre la documentación de soporte, el «procedimiento de copia de seguridad y
restauración, con constancia de una prueba de restauración efectiva». El procedimiento está en
[`docs/copia-de-seguridad-y-restauracion.md`](../docs/copia-de-seguridad-y-restauracion.md). Esta es la
constancia.

## Resultado

**La restauración es efectiva.** Se copió una base en uso y se restauró en una base vacía. La base
restaurada tiene lo que no caduca, idéntico documento a documento y con los mismos índices, y nada de lo
que caduca. Sobre ella, la aplicación arranca y una docente vuelve a entrar y abre su análisis guardado,
con los valores del Anexo B.1 y sus 24 datos. Las cinco salvaguardas también se comprobaron: la copia
cifrada, restaurar sobre datos, un archivo manipulado, otra contraseña y ninguna copia sin contraseña.

| Comprobación | Resultado |
|---|---|
| La copia se hace cifrada | 6 colecciones, 108 documentos; el archivo no es un ZIP legible ni contiene en claro el correo de la docente |
| La copia se verifica sin tocar ninguna base | «Copia cifrada íntegra» |
| Se restaura en una base vacía con la integridad comprobada | 6 colecciones, 108 documentos |
| Lo que no caduca, igual en la restaurada | 6 de 6 colecciones iguales documento a documento, con los mismos índices |
| Lo que caduca no está en la copia | 4 documentos de conjuntos y 2 análisis sin guardar en el origen; ninguno en la restaurada |
| Índices de caducidad restaurados | `expiraEn` con `expireAfterSeconds` 0 en `conjuntos_datos` y `analisis` |
| La aplicación sobre la base restaurada | `/api/v1/health` 200; la edición del catálogo hecha antes de la copia sigue ahí |
| Lo guardado se recupera | La docente entra con un enlace nuevo, «Mi cuenta» lista «Puntajes del curso» y «Abrir» muestra 74.125 y 175.418, con los 24 datos del Anexo B.1 en la rejilla |
| Restaurar sobre una base con datos | Se niega (código 1) |
| Un bit cambiado en la copia | Se rechaza (código 1) |
| Otra contraseña | Se rechaza (código 1) |
| Sin contraseña | No se escribe ninguna copia (código 1) |

## Cómo se hizo

- **Entorno.** Windows 11 con Python 3.14.5, OpenSSL 3.5.7 y Docker 29.5.3. MongoDB 8.0.30 en un
  contenedor efímero propio (`ce-uda-e30-restauracion`, borrado al terminar). Las variables son las de
  un despliegue de producción, con `CE_ENTORNO=produccion`. Las tres claves se generaron al azar para la
  prueba y no se escribieron en ningún archivo.
- **La base en uso la llenó la propia aplicación, por sus rutas**, en proceso: la pantalla, «Mi cuenta» y
  la administración. Se usaron los ayudantes de las pruebas de integración, con el envío de correo
  sustituido por un buzón:
  1. una docente (`docente@uazuay.edu.ec`) entra con el enlace de su correo, carga el Anexo B.1, calcula
     media y varianza de Puntaje y guarda el análisis como «Puntajes del curso»;
  2. la administradora (`contenidos@uazuay.edu.ec`, la de `CE_ADMIN_CORREO`) entra con los dos factores
     y renombra la medida «moda»;
  3. una persona sin cuenta carga el mismo ejemplo y calcula la media.
- **Copia, comprobación y restauración con la herramienta del procedimiento,**
  `scripts/copia_seguridad.py`, como la usaría quien opera el servicio, fuera de los contenedores.
- **La comparación** lee las dos bases con PyMongo. Por colección, compara los documentos sin caducidad
  del origen con todos los de la restaurada, ordenados por `_id`, y compara los índices. Después abre la
  aplicación sobre la base restaurada.
- **Lo ejecutado** son dos archivos del directorio de trabajo de la sesión: un guion de órdenes que
  anota cada orden con su salida y su código, y el programa que llena y compara las bases. La salida
  sigue, literal, salvo las rutas, abreviadas, y la contraseña equivocada del paso 8, sustituida por
  `<otra clave aleatoria>`.

## Registro de la ejecución

- Inicio: 2026-09-16 22:24:54 -0500
- Commit: 4cd32f4 (rama e30-cierre)
- Python 3.14.5, OpenSSL 3.5.7 9 Jun 2026, Docker version 29.5.3, build d1c06ef
- MongoDB: contenedor efímero `ce-uda-e30-restauracion` con la imagen mongo:8.0.30, en 127.0.0.1:27039

### 1. Base en uso: la aplicación la llena por sus rutas

```text
$ python prueba.py poblar mongodb://127.0.0.1:27039 ce_uda
Docente: entra con su enlace, calcula media y varianza de Puntaje (Anexo B.1) y guarda «Puntajes del curso».
  La tarjeta muestra 74.125: sí · 175.418: sí
Administración: clave 200; «moda» pasa a llamarse «Moda (editada antes de la copia)»: 200.
Sesión anónima: carga el Anexo B.1 y calcula la media, sin cuenta.

| Colección | Documentos | Sin caducidad | Que caducan |
|---|---:|---:|---:|
| `catalogo_estadisticos` | 24 | 24 | 0 |
| `contenido_tutorial` | 77 | 77 | 0 |
| `conjuntos_datos` | 6 | 2 | 4 |
| `analisis` | 4 | 2 | 2 |
| `usuarios` | 2 | 2 | 0 |
| `auditoria` | 1 | 1 | 0 |
[código de salida: 0]
```

### 2. Copia cifrada con la orden real

```text
$ python scripts/copia_seguridad.py respaldar --archivo salida/ce_uda-20260916.zip
Copia cifrada hecha en …\restauracion\salida\ce_uda-20260916.zip: 6 colecciones, 108 documentos.
[código de salida: 0]
```

### 3. El archivo no es un ZIP legible sin la contraseña

```text
$ python -c "…zipfile.is_zipfile(p)…; b'docente@uazuay.edu.ec' in p.read_bytes()…" salida/ce_uda-20260916.zip
tamaño: 22119 bytes · ¿ZIP legible?: False
¿contiene el correo de la docente en claro?: False
[código de salida: 0]
```

### 4. Verificación sin tocar ninguna base

```text
$ python scripts/copia_seguridad.py verificar --archivo salida/ce_uda-20260916.zip
Copia cifrada íntegra: 6 colecciones, 108 documentos de la base «ce_uda».
[código de salida: 0]
```

### 5. Restauración en una base vacía

```text
$ python scripts/copia_seguridad.py restaurar --archivo salida/ce_uda-20260916.zip --base ce_uda_restaurada
Restaurada en «ce_uda_restaurada», con la integridad comprobada: 6 colecciones, 108 documentos.
[código de salida: 0]
```

### 6. Restaurar otra vez en la misma base: se niega

```text
$ python scripts/copia_seguridad.py restaurar --archivo salida/ce_uda-20260916.zip --base ce_uda_restaurada
Error: La base «ce_uda_restaurada» no está vacía: tiene 6 colecciones. Se restaura siempre en una base vacía.
[código de salida: 1]
```

### 7. Una copia con un bit cambiado (byte 11059) se rechaza

```text
$ python scripts/copia_seguridad.py verificar --archivo salida/manipulada.zip
Error: manipulada.zip se ha manipulado o la contraseña no es la suya
[código de salida: 1]
```

### 8. Con otra contraseña, también

```text
$ env CE_CLAVE_COPIAS=<otra clave aleatoria> python scripts/copia_seguridad.py verificar --archivo salida/ce_uda-20260916.zip
Error: ce_uda-20260916.zip se ha manipulado o la contraseña no es la suya
[código de salida: 1]
```

### 9. Sin contraseña no se escribe ninguna copia

```text
$ env CE_CLAVE_COPIAS= python scripts/copia_seguridad.py respaldar --archivo salida/sin-clave.zip
Error: sin CE_CLAVE_COPIAS no se escribe ninguna copia: RNF-PRI-07 exige que se almacenen cifradas
[código de salida: 1]
```

### 10. Origen y restaurada, colección a colección; la aplicación sobre la restaurada

```text
$ python prueba.py comprobar mongodb://127.0.0.1:27039 ce_uda ce_uda_restaurada
| Colección | En el origen | Sin caducidad en el origen | En la restaurada | Iguales documento a documento | Mismos índices |
|---|---:|---:|---:|---|---|
| `catalogo_estadisticos` | 24 | 24 | 24 | sí | sí |
| `contenido_tutorial` | 77 | 77 | 77 | sí | sí |
| `conjuntos_datos` | 6 | 2 | 2 | sí | sí |
| `analisis` | 4 | 2 | 2 | sí | sí |
| `usuarios` | 2 | 2 | 2 | sí | sí |
| `auditoria` | 1 | 1 | 1 | sí | sí |

Índice TTL de `conjuntos_datos` en la restaurada: [('expiraEn', 1)] expireAfterSeconds=0
Índice TTL de `analisis` en la restaurada: [('expiraEn', 1)] expireAfterSeconds=0
Documentos de conjuntos de sesiones anónimas en la base origen: 2
Documentos de conjuntos de sesiones anónimas en la base restaurada: 0

La aplicación arranca sobre «ce_uda_restaurada»: /api/v1/health 200; el catálogo tiene 20 medidas y «moda» se llama «Moda (editada antes de la copia)».
La docente entra con un enlace nuevo; «Mi cuenta» lista: ['Puntajes del curso']
«Abrir»: el lienzo carga con /fragmentos/cuenta/abrir y la tarjeta muestra 74.125: sí · 175.418: sí
La rejilla pinta, en sus dos primeras filas: [['62', 'Administración'], ['71', 'Filosofía']]
El conjunto de trabajo abierto tiene 24 filas; la primera es [62, 'Administración']; es una copia de trabajo (guardadoDe = None).
[código de salida: 0]
```

- Fin: 2026-09-16 22:25:09 -0500; contenedor `ce-uda-e30-restauracion` parado y borrado (--rm).
- ¿Quedó una copia sin contraseña?: no

## Cómo leerlo

- **108 documentos** son los que no caducan: 24 del catálogo, 77 del tutorial, los 2 documentos del
  conjunto guardado (sus metadatos y su bloque de filas), los 2 análisis sin caducidad, las 2 cuentas y
  el cambio de la auditoría.
- **`analisis` tiene 2 documentos sin caducidad por un único análisis guardado:** sus metadatos y el
  bloque de su instantánea. Los 2 que caducan son los del análisis anónimo.
- **Lo que caduca y no se copia:** los conjuntos de trabajo de la docente y de la sesión anónima, y el
  análisis anónimo. El último apartado lo confirma: 2 documentos de sesiones anónimas en el origen y
  ninguno en la restaurada.
- **«Abrir» no devuelve la copia guardada, sino un conjunto de trabajo nuevo con sus datos**
  (`guardadoDe = None`), que la rejilla edita sin tocar lo guardado (decisión 16 del E-28).
- **20 medidas en la API y 24 documentos en `catalogo_estadisticos`** no se contradicen. La colección
  guarda las 24 entradas editoriales del catálogo del núcleo, entre ellas la tabla de frecuencias y el
  diagrama de caja. `GET /api/v1/catalog` publica 20 de ellas como medidas.

## Lo que esta prueba no cubre

- **Las órdenes dentro de los contenedores.** Se ejecutaron después, el mismo día, sobre la imagen
  1.0.0 construida sin caché: copia, comprobación, restauración, negativa sobre datos, copia sacada del
  servidor y recuperación con la base restaurada ([`despliegue-limpio.md`](despliegue-limpio.md)). En
  esa base recién desplegada no había cuentas, así que la recuperación de lo guardado es la de esta
  prueba.
- **La copia diaria del servicio `copias`**, que se programa para las 03:00 UTC. Se vio el servicio
  sano y programado, pero no llegar esa hora. La programación y el latido los cubren
  `tests/unit/test_programador_de_copias.py` y `tests/unit/test_copias.py`.
- **Una restauración en otra máquina.** Se restauró en otra base del mismo servidor de MongoDB, que es
  lo que manda el procedimiento. En otra máquina cambian las claves, y la prueba ya trata ese caso: la
  docente vuelve a entrar con un enlace nuevo.
