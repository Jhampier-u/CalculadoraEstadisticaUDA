# Calculadora Estadística UDA

Aplicación web de estadística descriptiva, visualización y cálculo del tamaño de muestra para
la Universidad del Azuay.

La propuesta de valor no es calcular estadística: es calcularla de forma **determinista,
gratuita y auditable**. Cada resultado va acompañado de la fórmula empleada, del convenio
aplicado y de la sustitución numérica que conduce a él.

> **Documento rector:** `ERS - Calculadora Estadistica UDA v1.8.docx`. Ante cualquier
> discrepancia entre el código y la especificación, gana la especificación.
> Las reglas de trabajo están en [`CLAUDE.md`](CLAUDE.md).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| F1 | Núcleo de cálculo | ✅ E-01 a E-10 completados, con la escala ordinal |
| F2 | Interfaz de programación y datos | ✅ E-11 a E-16 completados: el Anexo B entero pasa por la interfaz de programación con los valores esperados, el criterio de salida de la fase |
| F3 | Interfaz de usuario | ✅ E-17 a E-21 completados: pantalla de trabajo con sus siete zonas, rejilla de datos editable, selector de variables, panel de convenios, lienzo de resultados y servicio de gráficos |
| F4 | Explicabilidad y salidas | ✅ E-22 a E-24 completados: el panel «¿Cómo se calculó?», la exportación a PDF, XLSX, PNG y SVG, y el tutorial con su glosario y su administración de contenidos |
| F5 | Cuentas, despliegue y entrega | 🟡 E-25 a E-30 hechos: sesiones anónimas y cuentas con cualquier correo; el despliegue en contenedores con proxy inverso, TLS y copias cifradas programadas; la auditoría de seguridad y privacidad; la revisión de conformidad con su fase de corrección; y la documentación de soporte. El despliegue con un único comando y el rendimiento están demostrados con la imagen 1.0.0 construida sin caché. **Después del cierre** se integraron el motor **1.1.0** (asimetría y curtosis del Anexo A.7, las advertencias de RF-CAL-10, el glosario completo y los textos en archivos de recursos), el paquete de robustez, la **ERS v1.4** y después la **v1.5** (erratas E-20 y E-21, sobre lo que conserva una cuenta), el rediseño de la interfaz y las funciones B y C que faltaban: **no queda ningún requisito sin implementar**, de ninguna prioridad. Con la **ERS v1.8** (E-24) llegó la prueba de normalidad que pidió el solicitante en la reunión del 30 de septiembre de 2026, con el motor **1.2.0**. Faltan la prueba con cinco usuarios y dos comprobaciones de ASVS del despliegue: ver [`informes/cierre-e30.md`](informes/cierre-e30.md) |

## Documentación de soporte

La que pide el apartado 4.8 de la ERS, que forma parte del producto:

| Documento | Dónde |
|---|---|
| Manual de instalación y despliegue | [`docs/manual-instalacion-y-despliegue.md`](docs/manual-instalacion-y-despliegue.md) |
| Manual de administración del catálogo y del contenido del tutorial | [`docs/manual-administracion-de-contenidos.md`](docs/manual-administracion-de-contenidos.md) |
| Documentación de la interfaz de programación | La publica la propia aplicación en `/api/v1/docs` y `/api/v1/openapi.json`; cómo usarla, en [`docs/interfaz-de-programacion.md`](docs/interfaz-de-programacion.md) |
| Informe de la batería de validación numérica | [`informes/validacion-numerica.md`](informes/validacion-numerica.md) |
| Procedimiento de copia de seguridad y restauración | [`docs/copia-de-seguridad-y-restauracion.md`](docs/copia-de-seguridad-y-restauracion.md), con la [prueba de restauración](informes/prueba-restauracion.md) |

El recorrido por los criterios de aceptación del apartado 7.4, con su evidencia, está en
[`informes/cierre-e30.md`](informes/cierre-e30.md), y el estado de los requisitos B y C, uno a uno y
con sus citas al código, en [`informes/requisitos-b-y-c.md`](informes/requisitos-b-y-c.md).

Además, dos documentos de producto en la raíz describen la identidad y el diseño de la interfaz:
[`PRODUCT.md`](PRODUCT.md) y [`DESIGN.md`](DESIGN.md).

## Puesta en marcha

Requiere Python 3.12 o superior.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

python tasks.py instalar       # núcleo de cálculo + herramientas de desarrollo
python tasks.py instalar-app   # capa web, necesaria para la suite de pruebas desde el E-11
python tasks.py probar
python tasks.py integracion    # contra MongoDB real: necesita Docker
```

## Arranque de la aplicación

Toda la configuración sale de variables de entorno, sin valores por defecto en el código: si
falta una, la aplicación no arranca y el error dice cuál. [`.env.example`](.env.example)
documenta cada una con su valor recomendado.

```bash
cp .env.example .env    # y cambia las tres claves CE_CLAVE_*: con las de ejemplo no arranca
uvicorn app.main:create_app --factory --env-file .env --host 127.0.0.1 --port 8000 --no-server-header
```

| Ruta | Qué ofrece |
|---|---|
| `GET /` | La pantalla de trabajo, con la rejilla de datos de la sesión |
| `GET /api/v1/health` | Estado del motor de cálculo y de MongoDB: 200 si todo está operativo, 503 si no |
| `GET /api/v1/openapi.json` | Especificación OpenAPI 3.1 |
| `GET /api/v1/docs` | Documentación navegable |

Al arrancar, la aplicación crea las colecciones y los índices que falten y vuelca el catálogo
del núcleo en la base. Sin MongoDB arranca igual: `/api/v1/health` responde 503 con `mongodb`
como no operativa, las rutas que necesitan la base responden 503 con `Retry-After`, y la
preparación se reintenta en la primera petición que la necesite. Los registros salen por la salida estándar en JSON, una línea por evento, con el
identificador de correlación de cada petición (cabecera `X-Request-ID`) y sin datos del usuario.

## Contrato de la interfaz

Los trece endpoints de la Tabla 14 de la ERS v1.8 están definidos con sus esquemas de entrada y de
salida, y con ejemplos calculados por el propio motor sobre el Anexo B. Los que aún no están
implementados validan la petición y responden 501 con el cuerpo de error común.

| Método y ruta | Operación | Previsto en |
|---|---|---|
| `POST /api/v1/datasets` | Crear un conjunto de datos tabulares | ✅ E-15 |
| `POST /api/v1/datasets/import` | Importar CSV, TSV o XLSX: vista previa y confirmación | ✅ E-13 la vista previa; ✅ E-15 la confirmación; ✅ E-28 las escalas declaradas y la pantalla |
| `GET /api/v1/datasets/{id}` | Consultar un conjunto y el resumen de sus variables | ✅ E-15 |
| `PATCH /api/v1/datasets/{id}/variables/{nombre}` | Cambiar la escala o los metadatos de una variable | ✅ E-15 |
| `DELETE /api/v1/datasets/{id}` | Eliminar un conjunto y sus análisis | ✅ E-15 |
| `POST /api/v1/analyses` | Calcular medidas, tablas de frecuencias y cajas, con su explicación | ✅ E-16 |
| `GET /api/v1/analyses/{id}` | Recuperar un análisis guardado | ✅ E-16 |
| `POST /api/v1/charts` | Especificación de un gráfico y sus imágenes | ✅ E-16 la especificación; ✅ E-21 las imágenes |
| `POST /api/v1/normality` | Pruebas de normalidad por variable y su gráfico Q-Q | ✅ ERS v1.8 |
| `POST /api/v1/sample-size` | Tamaño de muestra y margen de error | ✅ E-16 |
| `POST /api/v1/exports/{formato}` | PDF, XLSX, PNG o SVG | ✅ E-23 |
| `GET /api/v1/catalog` | Catálogo de medidas y gráficos | ✅ E-15 |
| `GET /api/v1/health` | Comprobación de estado | ✅ E-11 |

La especificación revisada está en [`contratos/openapi-v1.json`](contratos/openapi-v1.json).
Una prueba la compara con la que publica la aplicación, así que ningún cambio del contrato pasa
sin verse: tras un cambio deliberado, se revisa la diferencia y se regenera con
`python tasks.py contrato`.

## Tipificación y compatibilidad

Cada variable tiene una escala de medida, métrica, ordinal o nominal, y de ella depende todo
lo que se puede calcular y dibujar. La métrica y la nominal se infieren al cargar los datos; la
ordinal solo la declara el usuario, con el orden de sus categorías (RF-TIP-01 a RF-TIP-03).

| Pieza | Qué hace |
|---|---|
| [`core/compatibility.py`](core/compatibility.py) | La matriz de las Tablas 16 y 18: qué medidas y qué gráficos admite cada escala, y por qué no los demás. Es la única fuente: las funciones de cálculo, la interfaz de programación y las pruebas le preguntan a ella |
| [`core/analysis.py`](core/analysis.py) | La puerta por la que se piden las medidas. Lo que la escala no admite vuelve como un rechazo explicado, nunca como un número |
| [`core/scales.py`](core/scales.py) | Lee las celdas de una columna con su escala. Las que no encajan se señalan y no se usan (RF-DAT-07), y un cambio de escala recalcula lo aplicable y retira, con su motivo, lo que deja de serlo (RF-TIP-04) |

Pedir la media de Facultad, que es nominal, devuelve: «La media aritmética exige escala métrica,
y «Facultad» es nominal: reparte la suma de los valores entre las observaciones, y las
categorías no se pueden sumar.» Los nueve casos negativos de la Tabla 41 se comprueban en
[`tests/validation/test_casos_negativos.py`](tests/validation/test_casos_negativos.py).

## Pantalla de trabajo

Una sola pantalla con las siete zonas de la Tabla 13, y el flujo principal entero en ella, sin
navegar ni recargar (RF-IUS-01). Plantillas Jinja2 del servidor e interacciones parciales con
HTMX, sin compilación de JavaScript ni marco de frontend (RES-05).

| Zona | Estado |
|---|---|
| A. Cabecera | Fija arriba, con la identificación, el acceso al recorrido guiado, el glosario y la sesión o la cuenta (E-24, E-25) |
| B. Rejilla de datos | Editable, con la escala de cada columna en un desplegable y tres ejemplos; cada edición se guarda al instante (E-18) |
| C. Barra de módulos | Descriptivos, Frecuencias, Gráficos y Tamaño de muestra, de selección exclusiva: cambiar de módulo sustituye solo la zona D |
| D. Selector de variables | Las variables agrupadas por escala y, según el módulo, las medidas o los gráficos que admiten todas las elegidas; lo demás se consulta con su motivo (E-19). «Calcular» añade la tarjeta al lienzo (E-20), y antes de dibujar pregunta lo que pide CU-06 (E-21) |
| E. Panel de convenios | Colapsado, con el convenio vigente siempre a la vista, que escribe el núcleo, e intervalos manuales. Un convenio nuevo recalcula las tarjetas del lienzo (E-19, E-20) |
| F. Lienzo de resultados | Tarjetas acumuladas, la más reciente arriba: tablas de medidas y de frecuencias con su convenio, sus recuentos, la explicación de cada resultado y su cierre (E-20), y gráficos con su descripción, sus datos, sus rótulos y «Otros» (E-21). Se recalculan cuando cambian el convenio o los datos |
| G. Barra de exportación | Aparece con la primera tarjeta. Exporta el lienzo entero o una tarjeta a PDF y a XLSX; cada gráfico lleva además sus botones de PNG y SVG, y cada tabla, el de copiarla al portapapeles (E-23) |

- **Teclado** (RNF-USA-05): controles nativos, enlaces de salto a los datos y a los
  resultados, ningún `tabindex` positivo y un contorno de foco de 3 px que nunca queda bajo
  la cabecera fija.
- **Contraste** (RNF-ACC-02): los colores se declaran una vez, como variables, y
  [`tests/unit/test_estilos.py`](tests/unit/test_estilos.py) comprueba cada par: al menos
  4.5:1 en el texto y 3:1 en controles y foco.
- **Sin información solo por color** (RNF-ACC-03): la opción elegida lleva el punto del control,
  borde doble y letra más gruesa; el panel abierto o cerrado, la forma de la flecha.
- **De 360 a 2560 px** (RF-IUS-06): una columna hasta 1024 px, dos columnas hasta 1920 px y
  tres a partir de ahí, sin desplazamiento horizontal.
- **Textos** en `app/resources/es.toml` (RNF-I18N-01). Una prueba recorre las plantillas y falla
  si encuentra un texto incrustado, una operación aritmética o código o estilos en línea, que
  impedirían la política de seguridad de contenidos (RF-COM-03). Los del núcleo (advertencias,
  motivos, convenios, sustituciones, errores y catálogo) están en `core/es.toml`, y la semilla del
  glosario y del recorrido, en `app/resources/glosario.toml` y `app/resources/recorrido.toml`;
  [`tests/unit/test_textos_externalizados.py`](tests/unit/test_textos_externalizados.py) falla si
  vuelve a escribirse un texto en ese código. Las descripciones de la documentación de la API
  siguen en `app/schemas` y `app/api`, de donde FastAPI las publica en el contrato OpenAPI.

### Rejilla de datos

La zona B es una tabla editable de 30 filas y 8 columnas al iniciar, que crece al escribir o
pegar más allá (RF-DAT-01). La rejilla no valida nada por su cuenta: cada edición va al
servidor, que la aplica sobre el conjunto de la sesión, y la pantalla muestra lo que responde.

| Qué | Cómo |
|---|---|
| Edición | Celda a celda. Lo escrito se guarda al salir de la celda o con Intro (RF-DAT-02) |
| Filas y columnas | Insertar y eliminar sobre la celda activa; escribir o pegar fuera de la rejilla la amplía (RF-DAT-02) |
| Pegado | Un bloque copiado de una hoja de cálculo: el tabulador separa columnas y el salto de línea, filas. Pegado en el nombre de una columna, su primera línea son los nombres (RF-DAT-04) |
| Nombres | Únicos: un nombre repetido lo rechaza el servidor con su mensaje (RF-DAT-03) |
| Escala | Siempre a la vista, en un desplegable bajo el nombre. La inferida lleva la marca «inferida» y sigue a los datos; la declarada no cambia. Declararla ordinal pide ordenar sus categorías, que se proponen en el orden en que aparecen, nunca en el alfabético, y se ordenan arrastrándolas por su asa, con el ratón o con el dedo, o con sus botones ↑ y ↓ (RF-IUS-02, RF-TIP-03, RF-TIP-05) |
| Discreta o continua | En una métrica, un segundo desplegable bajo la escala: «Discreta» tabula sus frecuencias por valores y «Continua», por intervalos. Se guarda como las demás ediciones, y la zona D y las tarjetas se recalculan (RF-TIP-06) |
| Coma decimal | «74,5» se guarda tal como se escribió, y se muestra y se calcula como 74.5 (RF-DAT-05) |
| Celda vacía | Valor ausente, nunca cero. Las filas en blanco del final no son casos (RF-DAT-06) |
| Incompatibles | Fondo, marco y signo, con el motivo al pasar o al enfocar la celda, y anunciadas como inválidas a los lectores de pantalla. Se pueden seguir editando (RF-DAT-07) |
| Ejemplos | Anexo B.1, Anexo B.8 (ordinal) y las 100 medidas de la velocidad de la luz de Michelson del NIST, con una sola acción (RF-DAT-08) |
| Recarga | Cada edición se guarda al instante en el conjunto de la sesión: una recarga no pierde nada (RF-DAT-09) |
| Destructivas | Eliminar una fila o una columna con datos, pegar sobre datos, cargar un ejemplo sobre datos y vaciar la rejilla piden confirmación, con lo que se pierde (RNF-USA-03) |
| Teclado | Una sola parada del tabulador; dentro, las flechas recorren nombres, escalas, el carácter discreto o continuo de las métricas y celdas, Intro guarda y baja, y Esc deshace lo escrito (RNF-ACC-04) |
| Progreso | Lo que tarda más de un segundo, sea editar, pegar, cargar un ejemplo, cambiar de página o confirmar, muestra «Actualizando la rejilla…» encima de la rejilla; lo que tarda menos no lo enseña (RF-IUS-05) |

- **Rutas.** Las de `/fragmentos/rejilla` son de la capa de presentación, no de la Tabla 14, y no
  aparecen en la especificación OpenAPI. Guardan cada edición en el mismo conjunto, con su
  identificador, así que lo que se ve es lo que devuelve `GET /api/v1/datasets/{id}`.
- **Sin pisarse.** Cada petición lleva la versión del contenido que se muestra. Si otra pestaña
  de la misma sesión se ha adelantado, la edición no se aplica y la rejilla muestra el contenido
  actual (409).
- **Sin conexión.** Lo escrito sigue en su celda con un aviso, y se guarda al volver la conexión.
- **Por páginas** de 100 filas, para los conjuntos grandes.
- **JavaScript propio.** [`app/static/js/rejilla.js`](app/static/js/rejilla.js), sin compilar:
  mueve el foco, envía cada edición y el texto pegado, y protege lo que se está escribiendo
  cuando llega la respuesta de otra edición. [`app/static/js/orden.js`](app/static/js/orden.js)
  arrastra las categorías de una ordinal y envía lo soltado a la misma ruta que los botones. No
  validan ni calculan nada.

### Selector de variables

La zona D presenta las variables del conjunto agrupadas por escala, con sus valores válidos y
ausentes, y, según el módulo, las medidas o los gráficos que se pueden pedir para las elegidas
(RF-IUS-04, RF-CAL-02). Es el principio PR-3 aplicado: con Facultad elegida, la media no aparece
deshabilitada con un aviso, sino que no se ofrece, y consultarla da el motivo.

| Qué | Cómo |
|---|---|
| Selección | Varias variables y varias medidas o gráficos a la vez. Cambiar de módulo conserva lo elegido |
| Lo que se ofrece | Solo lo que admiten todas las variables elegidas: una tabla de medidas por variable no puede tener una casilla sin sentido |
| Lo que no | Queda en «No disponibles para esta selección». Consultar una medida o un gráfico devuelve el motivo de cada variable que no lo admite: qué escala exige y por qué esa variable no la tiene |
| Medidas | Por familias, como en la herramienta de referencia: recuento, tendencia central, dispersión, posición, otras y tablas, con el nombre del catálogo, que el administrador puede editar. El diagrama de caja está en Gráficos |
| Percentiles | Sus órdenes, separados por punto y coma y con punto o coma decimal, se validan al salir del campo, y el error se dice junto a él |
| Gráficos | Con su condición, si la tienen, y lo que CU-06 pide decidir antes de dibujar: barras y pastel de una métrica piden aceptar que se agrupe en intervalos (2a), y el de líneas, qué ordena su eje: el orden de las filas, otra variable con un orden con significado o el orden declarado de las categorías (3a). Hasta decidirlo, no se ofrece «Calcular», y la zona dice qué falta. La caja ordinal lleva su aviso |
| Identificadores | En su grupo, atenuados, con sus recuentos (RF-TIP-07), su motivo y sin casilla; una acción los devuelve al análisis |
| Cambios | La zona se vuelve a pintar cuando la rejilla guarda un cambio. Lo elegido que deja de admitirse, por un cambio de escala o de selección, se retira y se anuncia con su motivo (RF-TIP-04) |

- **Una sola fuente.** Qué se admite, y por qué no, lo responde `core/compatibility.py`; el
  selector solo lo cruza con lo elegido. El motivo que se muestra es el mismo que devuelve
  `POST /api/v1/analyses` para esa medida.
- **Sin estado en el servidor.** Cada petición de `/fragmentos/variables` lleva lo elegido, y la
  respuesta es la zona D para esa selección. La rejilla lanza el evento `datos-cambiados` solo
  cuando escribe algo.

### Panel de convenios

> **Cómo se llama en pantalla.** Desde la errata E-23 de la ERS v1.7, la interfaz y sus
> exportaciones dicen **«criterios de cálculo»**; el término formal de la especificación, del
> Anexo A y de este README sigue siendo «convenio». Igual pasa con las otras cinco etiquetas
> que pidió el solicitante: «Cargar datos», «Calcular», «Tipos de cálculo», «Descriptivo» y
> «Parámetros» (esta última, para lo que aquí se llama el selector de variables).

Colapsado por defecto, con el convenio vigente siempre a la vista, escrito por el núcleo: «muestral
(n − 1) · cuartil tipo 7 · regla 2^k · 1.5·RIC · 3 decimales» (RF-IUS-03). Un convenio nuevo y válido
actualiza el resumen, pasa a ser el vigente y lanza el evento `convenios-cambiados`, con el que las
tarjetas del lienzo se recalculan y lo señalan (RF-CAL-04, CU-04 6a).

La regla de intervalos manual abre sus tres campos, número de clases, amplitud y límite inferior,
que se validan con el mismo esquema que `intervalos` en la interfaz de programación. Mientras no
haya al menos uno válido, el convenio vigente no cambia y el panel dice qué falta y en qué campo.

El convenio vigente viaja en la zona E, en campos ocultos que solo cambian con un convenio
válido, y el lienzo calcula siempre con él: el de las tarjetas es el del resumen permanente. El
evento sale cuando esos campos ya han cambiado (`HX-Trigger-After-Settle`).

### Lienzo de resultados

La zona F acumula una tarjeta por cada «Calcular», la más reciente arriba, sin borrar las
anteriores (Tabla 13). Una tarjeta de descriptivos o de frecuencias es un análisis de
`POST /api/v1/analyses`, registrado en la sesión con su convenio y la versión del motor (CU-04);
una de gráficos, las figuras que da `POST /api/v1/charts` para lo mismo (E-21); una de normalidad,
lo que da `POST /api/v1/normality` (ERS v1.8). Lo presentan así:

| Qué | Cómo |
|---|---|
| Descriptivos | Una tabla de medidas por variable, en el orden de la Tabla 16 (RF-CAL-02) |
| Frecuencias | La tabla de frecuencias de cada variable, con su primera columna titulada «Intervalo», «Valor» (una métrica discreta) o «Categoría» (RF-FRE-01), el criterio de cierre de los intervalos junto a ella (RF-FRE-05) y su nota de redondeo cuando la hay (RF-FRE-07) |
| Valores | El texto que presenta la interfaz de programación, con los decimales del convenio: el mismo que llevarán las exportaciones (RF-OUT-05). La tarjeta no redondea nada |
| Convenio y recuentos | El convenio aplicado, la versión del motor y, por variable, los valores válidos y omitidos (RF-CAL-05, RF-CAL-09) |
| Lo que no es un número | Cada fila dice por qué: no calculable, no admitida por la escala o fallida, esta con el identificador de la petición. Una medida que falla no tumba la tarjeta (RNF-FIA-03) |
| Explicación | «Cómo se calculó» junto a cada resultado abre su panel (RF-EXP-01). Ver [el panel](#panel-cómo-se-calculó) |
| Cierre | Cada tarjeta se cierra sola; el lienzo lo anuncia y el foco pasa a su título |
| Recálculo | Con un convenio nuevo o con datos nuevos, todas las tarjetas se vuelven a calcular; las que cambian lo dicen, y el lienzo anuncia cuántas (CU-04 6a, RF-TIP-04). Una variable que ya no está en los datos se dice en su tarjeta |
| Progreso | Lo que tarda más de un segundo muestra «Calculando…» junto al botón y en el lienzo, y una exportación, «Preparando la exportación…» abajo, se esté donde se esté del lienzo; lo que tarda menos no lo enseña (RF-IUS-05) |
| Gráficos | Una figura por variable y gráfico elegido: la especificación que da `POST /api/v1/charts` para lo mismo, que plotly.js dibuja tal cual y sin su barra de herramientas (RF-GRA-06). Con su título y sus casos (RF-GRA-03), una descripción para lectores de pantalla (RF-GRA-09), sus avisos, los datos que dibuja, la tabla de frecuencias o los valores de la caja (RF-GRA-04, RF-GRA-05), y su explicación (E-21) |
| Título, ejes y «Otros» | «Título y ejes» cambia los rótulos de una figura, y un pastel de más de 8 sectores ofrece reunir los menores en «Otros». Lo escribe el servidor en la especificación, se guarda en la receta y se conserva al recalcular; el foco vuelve a la figura (RF-GRA-07, CU-06 3b). Un campo vacío vuelve al rótulo automático |
| Prueba de normalidad | Por variable: n, media y desviación típica, las pruebas que recomienda el acta para su n y, de cada prueba pedida, el estadístico, el valor p y la conclusión con α = 0.05, con su advertencia si no es la recomendada; debajo, su gráfico Q-Q con la recta de la normal ajustada. Cada prueba y el Q-Q tienen su explicación. Ver [Prueba de normalidad](#prueba-de-normalidad) |
| Lo que no se dibuja | Un gráfico sin valores que representar no añade tarjeta: el lienzo dice cuál y por qué (CU-06 E1, decisión 7 del E-28). En una tarjeta que ya está en el lienzo, el gráfico que la escala o los datos dejan de admitir dice por qué en su lugar, sin impedir los demás (RF-GRA-02, RF-TIP-04) |

- **Sin estado en el servidor.** Cada tarjeta lleva su receta, lo que se pidió, en la pantalla, y
  vuelve con cada petición del lienzo (`/fragmentos/tarjetas`). Las peticiones del lienzo van en
  una sola cola, así que un recálculo nunca pisa una tarjeta recién añadida.
- **Recargar vacía el lienzo.** Los datos siguen (RF-DAT-09) y los análisis quedan registrados,
  pero las tarjetas no se guardan: guardar un análisis con nombre es de las cuentas (E-25).
- **El JavaScript justo.** El panel de explicación es un `popover` nativo: se cierra con su
  botón, con Esc o fuera de él, y devuelve el foco a su acceso. Los gráficos los dibuja
  [`app/static/js/graficos.js`](app/static/js/graficos.js): pide plotly.js con el primer gráfico
  y le entrega la especificación del servidor; no calcula ni retoca nada.

### Tamaño de muestra

Con el módulo «Tamaño de muestra» de la zona C, la zona D es el formulario de CU-07, sin datos ni
sesión (RF-MUE-09). La pantalla no calcula nada por su cuenta: lo escrito se convierte en la
petición de `POST /api/v1/sample-size`, se valida con su esquema y lo calcula su servicio
(apartado 4.1.2).

| Qué | Cómo |
|---|---|
| Datos | Qué se calcula —el tamaño o, con una muestra ya disponible, el margen de error (CU-07 2a)—, el parámetro, el nivel de confianza (80, 85, 90, 95, 98 o 99 %, u otro entre 50 y 99.9 %: RF-MUE-02), el margen de error o el tamaño disponible, la proporción esperada, con 0.5 propuesto (RF-MUE-08), o la desviación típica, y la población N, opcional. Con punto o coma decimal |
| Errores | Cada uno junto a su campo, con el mensaje y el rango de la interfaz de programación (RF-IUS-07, CU-07 E1). Lo que falta se pide sin darlo por error, y hasta tenerlo no se ofrece «Calcular» |
| Tarjeta | Un aviso encima de los resultados dice si se ha corregido por población finita (RF-MUE-06). Después, el tamaño exigido y sin redondear (RF-MUE-05); la z, siempre con seis decimales, como la Tabla 40 (RF-MUE-04); con población, el tamaño sin corregir y el factor; el margen alcanzable, en el cálculo inverso; la advertencia del censo (RF-MUE-07) y la nota de p = 0.5 si no se indicó la proporción. Lo demás lleva los decimales del convenio, y cambiarlos la vuelve a presentar |
| Explicación | Cada resultado tiene su acceso al panel del cálculo: nombre, definición, fórmula, convenio, sustitución numérica completa, resultado y referencia (RF-EXP-01, RF-EXP-02) |
| Exportación | En PDF y XLSX, con lo mismo que la tarjeta (RF-OUT-05), y el aviso de la corrección como una fila más; detrás de las demás tarjetas. Un lienzo solo con muestreos se exporta sin datos de origen |

- **La receta guarda la petición** de la interfaz de programación: recalcular la tarjeta es
  volver a pedirla. Cambiar de módulo conserva lo elegido: lo escrito en el muestreo viaja oculto
  en la zona D de los demás módulos, y la selección de variables, en el formulario del muestreo.
- **En `POST /api/v1/exports/{formato}`** un elemento «muestra» no trae convenio: se presenta con
  los decimales por defecto de la Tabla 17 y la z con seis, nunca con los del elemento anterior.

### Prueba de normalidad

La pidió el solicitante en la reunión de avance del 30 de septiembre de 2026 (ERS v1.8, apartado
4.2.12, Anexos A.8 y B.9): si los datos de cada variable métrica se ajustan a una distribución
normal, variable por variable. Lo que decide es el valor p: si es menor que 0.05, se rechaza la
normalidad.

| Qué | Cómo |
|---|---|
| Pruebas | Anderson-Darling (A², con el valor p de D'Agostino y Stephens sobre A*²), Kolmogórov-Smirnov con la media y la desviación estimadas de la muestra (el valor p de Lilliefors) y Shapiro-Wilk (algoritmo AS R94 de Royston, portado de R en doble precisión). Las da [`core/normality.py`](core/normality.py) |
| Recomendación | El acta recomienda Anderson-Darling con más de 30 datos, Kolmogórov-Smirnov con más de 50 y Shapiro-Wilk con menos de 50. Las tres se ofrecen siempre; la zona D dice cuál se recomienda para el n de lo elegido, y una prueba que no lo es se calcula y lo advierte |
| Lo que no procede | Una variable que no es métrica no admite las pruebas (Tabla 16): no se ofrecen, y consultarlas dice por qué. Fuera de su dominio (Shapiro-Wilk, de 3 a 5000 datos; Anderson-Darling, desde 8; Kolmogórov-Smirnov, desde 5) o sin variación, la prueba es «no calculable» con su motivo |
| Gráfico Q-Q | Los datos ordenados frente a los cuantiles de la normal tipificada, con las posiciones de Blom de `qqnorm` de R, y la recta y = x̄ + s·z. El núcleo da los puntos y los extremos de la recta, el servidor construye la figura y el navegador solo la dibuja. Se exporta en PNG y SVG como los demás gráficos |
| Exportación | En el PDF, en su apartado del índice: la tabla de cada variable y su Q-Q, y las explicaciones si se piden. En el XLSX, la hoja «Normalidad», con una fila por variable y prueba. La exportación se identifica con la huella de la petición, como un gráfico |

## Pruebas de normalidad por la interfaz de programación

`POST /api/v1/normality` recibe el conjunto, las variables, las pruebas y los decimales de
presentación, y devuelve, por variable, cada prueba con su estadístico y su valor p completos y
presentados, la conclusión, si es la recomendada, sus advertencias y su explicación, y los puntos
del gráfico Q-Q con su explicación. Como un gráfico, no guarda nada (RF-API-04).

### Panel «¿Cómo se calculó?»

Es la propuesta de valor hecha pantalla (PR-2, CU-08): junto a cada resultado hay un acceso
visible que abre un panel con todo lo necesario para reproducir el número a mano (RF-EXP-01).

| Qué muestra | De dónde sale |
|---|---|
| Nombre y definición de la medida | Del catálogo de la base de datos, que el administrador edita sin tocar el código (RF-EXP-06) |
| La fórmula en notación matemática | El LaTeX del Anexo A que escribe el núcleo, convertido a MathML en el servidor; el navegador lo dibuja sin JavaScript y los lectores de pantalla lo leen como fórmula. El LaTeX queda a mano, para copiarlo en otra herramienta (RF-EXP-02) |
| El convenio aplicado | Del resultado, tal como se calculó (RF-CAL-05) |
| La sustitución numérica | Con los valores del conjunto; con más de 20 observaciones se abrevia y lo dice (RF-EXP-03) |
| La posición y los valores entre los que se interpola | En la mediana, los cuartiles y los percentiles: la posición h, los dos valores ordenados y la fracción. En escala ordinal, la frecuencia relativa acumulada que alcanza el orden p, y el aviso cuando el resultado queda justo en el límite entre dos categorías (RF-EXP-04) |
| El resultado | El mismo texto que muestra la tarjeta. En una tabla de frecuencias, sus clases, su amplitud, dónde empiezan y sus casos, con la frecuencia de cada clase; en los datos de una caja, lo que dibuja |
| Qué habría dado el convenio alternativo | Del resultado, cuando la medida depende de algún convenio (RF-EXP-05) |
| La referencia bibliográfica | Del catálogo editable (RF-EXP-02) |

Con el Anexo B, el panel del tercer cuartil dice que h = 18.25, que se interpola entre x₍18₎ = 83
y x₍19₎ = 85 con fracción 0.25, y que con el tipo 6 habría salido 84.5: de ahí sale el 83.5 con
una calculadora. Cerrar el panel devuelve el foco a su acceso, sin mover el lienzo.

Los datos de la posición no se recomponen en la vista: los calcula el núcleo y viajan en la
explicación de la interfaz de programación (`explicacion.ordenacion`), así que quien use la API
lee exactamente lo mismo que muestra el panel. En la exportación a PDF se incluyen si se piden
(RF-EXP-07).

### Exportación

La exportación **no vuelve a calcular nada**: imprime lo que la pantalla muestra. El documento se
arma con las mismas vistas del lienzo que pintan las tarjetas
([`app/services/exports.py`](app/services/exports.py)), así que ninguna cifra puede discrepar de
la pantalla (RF-OUT-05); hay una prueba que lo comprueba valor a valor, leyendo las tarjetas del
navegador y buscando cada uno en el PDF y en el libro, y otra que, con 1 y con 5 decimales, exige
cada cifra entera, junto a su nombre, entre las cadenas del PDF y las celdas del libro.

| Formato | Qué lleva |
|---|---|
| PDF | Portada con la fecha y la hora, la versión del motor, los análisis y el identificador de la exportación; el resumen de los datos de origen y los convenios aplicados; una sección por tarjeta con sus tablas y sus gráficos ya dibujados, y las explicaciones si se piden (RF-OUT-01, RF-EXP-07) |
| XLSX | Una hoja de datos, con cada celda como la muestra la rejilla y los números como números; una de estadísticos, con el valor presentado, los casos válidos y omitidos y el convenio de cada uno; una por cada tabla de frecuencias, con sus notas, sus recuentos y su convenio; y una de metadatos (RF-OUT-02, RF-CAL-05) |
| PNG y SVG | Un gráfico cada una, de la misma especificación de figura que dibuja la pantalla: el PNG a 300 ppp (RF-OUT-03) |

Tres decisiones que conviene conocer:

- **El identificador de la exportación** se deriva de su contenido, como el de un análisis
  (RF-API-04): dos exportaciones de lo mismo se nombran igual. Va en el documento, en el nombre
  del archivo y dentro de cada imagen, junto con la fecha, la versión del motor, los análisis y
  los convenios aplicados (RF-OUT-04, RF-CAL-05); en el PNG, el convenio va en un bloque `iTXt`,
  porque «n − 1» no cabe en el Latin-1 de `tEXt`. Un gráfico no registra análisis: su
  identificador del análisis es la huella de su petición, con la versión de los datos y la del
  motor, calculada sin escribir nada (decisión 11 del E-28).
- **Ningún texto se convierte en fórmula.** Lo que empieza por `=`, `+`, `-` o `@` se escribe en
  la hoja como texto literal, con la marca `quotePrefix`, que impide interpretarlo **sin alterar
  el valor** (RF-IMP-11, RF-OUT-05).
- **El PDF lo escribe reportlab en el propio proceso**, sin ofimática ni ningún proceso externo;
  una prueba lo comprueba prohibiendo lanzar procesos mientras se genera. Incrusta DejaVu Sans
  porque las explicaciones usan Σ, x̄, subíndices y los corchetes de parte entera, que las fuentes
  básicas de PDF no traen; otra prueba lee el PDF generado y exige que ningún carácter escrito se
  quede sin glifo.

La barra de la zona G no copia nada: sus botones y los de cada tarjeta y cada figura envían el
mismo formulario, al que las recetas del lienzo y el convenio vigente se asocian con el atributo
`form` de HTML desde sus propias zonas. Con los guiones, `exportacion.js` pide el documento sin
salir de la pantalla: mientras se genera se ve el indicador de progreso, que flota abajo pasado un
segundo (RF-IUS-05); el archivo se descarga con su nombre y, si no se ha podido generar, lo dice el
aviso de la pantalla. Sin guiones, se abre en otra pestaña y el fallo se explica allí. En los dos
casos el lienzo queda intacto.

### Tutorial, glosario y administración de contenidos

Las tres piezas de la Tabla 20, sin convertirlas en un documento largo:

| Pieza | Dónde |
|---|---|
| Recorrido guiado | Un panel fijo con un paso cada vez, superpuesto a la pantalla real: señala con un contorno la zona de la que habla y deja seguir trabajando. Cubre las cinco etapas de RF-TUT-01 y empieza cargando el ejemplo del Anexo B.1, con la misma acción de la rejilla y solo si no hay datos que pisar |
| Ayuda contextual | Es el panel «¿Cómo se calculó?» del E-22. No se duplica |
| Glosario | Página propia en `/glosario`, buscable sin tildes ni mayúsculas, que la cabecera abre en otra pestaña para no perder el trabajo (RF-TUT-06) |

El tutorial se abre desde cualquier punto (RF-TUT-06). En la pantalla de trabajo, el botón de la
cabecera abre el recorrido sin navegar: su respuesta solo va al panel del recorrido, así que las
tarjetas del lienzo, que viven en la página y no se guardan en el servidor, siguen donde estaban.
Por eso la cabecera abre también la privacidad y «Mi cuenta» en otra pestaña, como el glosario. Y
esas tres páginas llevan su propio acceso al tutorial, que abre la pantalla de trabajo con el
recorrido empezado (`/?recorrido=empezar`) y el ejemplo cargado solo si la rejilla está vacía.

Dónde va el recorrido lo recuerda el navegador, en una cookie con el paso actual: se interrumpe
recargando, se reanuda donde estaba y, una vez terminado o descartado, no vuelve a ofrecerse solo
(RF-TUT-02). No es un dato del usuario ni se guarda en la base.

**El glosario no transcribe sus ejemplos.** El Anexo D da el término y su definición; la fórmula
y el ejemplo numérico que pide RF-TUT-04 los escribe el motor sobre el Anexo B al sembrar el
contenido, igual que el catálogo obtiene del motor su fórmula. Un ejemplo copiado a mano es un
ejemplo que puede dejar de ser cierto sin que nadie se entere. Dieciocho de los treinta y un
términos del Anexo D nombran un cálculo y lo llevan; los demás —«Contenedor», «OpenAPI»,
«Trazabilidad»— no tienen fórmula ni ejemplo que dar, que es lo que significa el «cuando proceda»
del requisito.

Desde el E-28 el glosario tiene además los términos estadísticos que muestra la interfaz
(RF-TUT-03, decisión 10): las medidas del catálogo con su definición, los gráficos, las
frecuencias acumuladas, el intervalo, el número y el límite de clase, el bigote y el vallado, las
alternativas de la Tabla 17, la puntuación z, la corrección por población finita, la
interpolación y las familias de medidas del selector. Cada una lleva definición, ejemplo numérico
del motor, referencia de una obra del Anexo A y fórmula, salvo las familias, que no tienen una
propia. Un gráfico se ilustra con la descripción que escribe su servicio, y una familia, con los
valores de sus medidas. [`tests/unit/test_glosario_interfaz.py`](tests/unit/test_glosario_interfaz.py)
cruza las etiquetas de la interfaz con las entradas, sin tildes ni mayúsculas y con las fuentes
declaradas. Se siembran después de las del Anexo D, así que una base ya sembrada recibe las nuevas
sin que cambie nada de lo que tenía; la página las presenta todas por orden alfabético.

El contenido del recorrido y del glosario vive en `contenido_tutorial` y lo edita el
administrador en `/admin`, con la misma política que el catálogo: el volcado inserta lo que falta,
actualiza lo que nadie ha tocado y **nunca pisa una edición**. Cada cambio sube la versión de la
entrada y deja una línea en el registro de auditoría: quién, qué y cuándo (Tabla 22). Desde esas
pantallas no se ve ni un dato ni un análisis de ningún usuario, y su módulo ni siquiera conoce los
repositorios que los guardan (RF-SES-10); hay una prueba de cada cosa.

**La puerta de `/admin` tiene dos factores** (decisión 12 del E-28, RF-SES-11, ASVS 4.0.3 V4.3.1):

| Factor | Qué es |
|---|---|
| Posesión | Una sesión de cuenta, abierta con el enlace de un solo uso que llega al correo, cuyo correo figure en `CE_ADMIN_CORREO` |
| Conocimiento | La clave de administración, `CE_CLAVE_ADMIN` |

- **El rol lo da la configuración.** `CE_ADMIN_CORREO` es una lista de correos
  separados por comas (un solo correo sigue valiendo). La cuenta recibe el rol «administrador» de
  la Tabla 22 al entrar si su correo figura en la lista, y lo pierde en cuanto deja de figurar: al
  volver a entrar o al intentar abrir la administración, lo que ocurra antes.
- **La sesión de administración es de una persona.** Dura ocho horas, va firmada con el usuario y
  la generación de sesión de su cuenta, y no abre nada en la cuenta de otra. Salir de la cuenta la
  cierra también, y salir de la administración cierra también la cuenta, en todos los
  navegadores: las dos son la misma persona.
- **La auditoría registra el correo** de quien hace cada cambio. Ya no existe la cuenta compartida
  que se creaba con el correo de la configuración y a la que se atribuían los cambios de todos los
  que sabían la clave. Las entradas anteriores al E-28, sin correo, se siguen enseñando con el de
  su cuenta, si aún existe.
- **La clave no se mira hasta que la cuenta tiene el rol**, y los intentos fallidos se frenan: diez
  por cuenta en una hora (ASVS 4.0.3 V2.2.1).
- **Sin registro de cuentas no hay administración** (SUP-2): sin primer factor no se puede entrar,
  y la página de entrada lo explica, igual que explica cómo se consigue el acceso a quien llega sin
  cuenta o con una cuenta sin el rol.

### Sesiones y cuentas

El principio rector es PR-4: **el uso completo funciona sin registro** (RF-SES-01). La cuenta es
una comodidad para conservar el trabajo, nunca una barrera, y si no hay servicio de correo no
existe siquiera: el registro se desactiva por configuración y la aplicación sigue en modo
anónimo, sin que se resienta ningún requisito de prioridad A (SUP-2).

| | Sesión anónima | Cuenta |
|---|---|---|
| Quién es | Un testigo aleatorio de 256 bits; la base guarda su HMAC, nunca el testigo | Un correo verificado y la fecha de alta. Nada más (RF-SES-09). No tiene que ser de la Universidad: la aplicación se publica en línea y quien quiera usarla puede tener su cuenta (errata E-22 de la ERS v1.6). Los administradores de contenidos sí son institucionales, porque su lista es `CE_ADMIN_CORREO` |
| Cómo se entra | Sola, con la primera respuesta | Pidiendo un enlace de un solo uso, que caduca en 10 minutos. No hay contraseña |
| Qué dura | 24 horas desde la última modificación, por el índice TTL (RF-SES-02) | Lo que guarda con nombre —cada conjunto de datos, y cada análisis con una copia de los datos con que se calculó—, hasta que su dueño lo borre. Lo demás, 24 horas desde su última modificación, como sin cuenta (decisión 16 del E-28) |

Las cookies de sesión —la anónima, la de la cuenta y, desde el E-28, la de administración— llevan
el prefijo **`__Host-`**, con `Secure`, `HttpOnly`, `SameSite` (`Strict` la de administración) y
`Path=/` (RNF-SEG-05, ASVS 4.0.3 V3.4.4). El prefijo obliga al navegador a rechazarlas si no
cumplen eso y si llevan dominio: otro subdominio de la universidad no puede fijar la sesión de
nadie. Las de cuenta y de administración llevan, además de su firma, un aleatorio de 256 bits nuevo
en cada entrada (decisión 4 del E-28). Los navegadores
admiten `Secure` también en `localhost`, así que no estorba en desarrollo; las pruebas hablan
HTTPS, como el despliegue (RF-COM-01).

**Entrar no pierde el trabajo en curso**: lo que tuviera la sesión anónima pasa a la cuenta, con
su caducidad; entrar no lo vuelve permanente. Guardar un análisis le pone un nombre, lo hace
encontrable en «Mi cuenta» (RF-SES-05) y conserva, sin caducidad, una **copia de los datos con los
que se calculó**: la rejilla se sigue editando, vaciando o sustituyendo sin tocarla, y «Abrir» los
vuelve a llevar a la rejilla tal como se guardaron (CU-11, pasos 2 y 4). Dos análisis guardados
con los mismos datos comparten la copia. Si los datos han cambiado desde el cálculo y el lienzo
aún no ha recalculado la tarjeta, no se guarda, y se dice. Lo demás de la cuenta caduca como sin
ella: la rejilla y los análisis que se calculan sin guardarlos. Borrar el último análisis guardado
con unos datos borra su copia (decisión 16 del E-28, PR-5). Al recuperarlo **no se recalcula**: se presenta la instantánea que se guardó, con
los convenios de entonces (RF-SES-06). Si la versión del motor ha cambiado, se advierte y se
ofrece recalcular con la vigente, y se enseñan los dos resultados (RF-SES-07, CU-11 5b); si el
conjunto ya no está, se dice y no se ofrece el recálculo (CU-11 E1).

«Mi cuenta» no tiene lienzo: sus botones «Abrir» y «Recalcular» dejan abierto en la rejilla el
conjunto del análisis y llevan a la pantalla de trabajo (`POST /cuenta/abrir`, que responde 303 a
`/?analisis=…`), cuyo lienzo lo carga al pintarse con las mismas rutas de fragmentos que lo
recuperan y lo recalculan. «Eliminar» no borra a la primera: pide confirmación con un panel que
dice qué se pierde y, si era el único guardado de su conjunto, que el conjunto deja de
conservarse (RNF-USA-03).

**Los datos se guardan también por sí mismos** (RF-SES-05, WP-B). Con una cuenta, «Guardar datos»,
al pie de la zona B, guarda con un nombre propio lo que muestra la rejilla: la versión que la rejilla
envía con su estado, en la cola de la zona y detrás de lo que se escribió antes. Si otra pestaña ha
cambiado los datos, no se guarda y se dice; si la rejilla tiene cambios que el servidor aún no ha
guardado, porque esperan su reintento tras un fallo de red, no sale (`app/static/js/cuenta.js`). Es
la misma copia que conserva un análisis guardado, marcada con `guardadoEn`: unos mismos datos se
conservan una sola vez, los guarde la cuenta como conjunto, con sus análisis o de las dos maneras, y
guardarlos otra vez dice con qué nombre están. «Mi cuenta» los lista antes que los análisis; «Abrir»
los lleva a la rejilla en un conjunto de trabajo nuevo (`POST /fragmentos/cuenta/abrir-conjunto`, que
responde `HX-Redirect: /`), y «Eliminar» pide confirmación. **Eliminar un conjunto guardado que usa
algún análisis guardado no borra sus datos**: el conjunto deja de estar guardado y sus datos se
quedan, sin caducidad, con esos análisis, que se siguen abriendo y recalculando, hasta que se borra el
último; el panel de confirmación lo dice antes de confirmar. Y borrar el último análisis guardado con
unos datos que también están guardados como conjunto no los borra.

Guardar, abrir y eliminar llevan su indicador de progreso, que solo se ve si la operación pasa de un
segundo (RF-IUS-05): el de «Guardar datos» y los de «Mi cuenta» ocupan el lugar del texto que
describe la acción, como el de «Importar archivo», sin reservarle sitio.

**Borrarlo todo son tres acciones** desde la pantalla principal y no se pide ninguna explicación
(RF-SES-08): «Mi cuenta», «Eliminar mi cuenta y todos mis datos» y confirmar. Se borran la
cuenta, sus conjuntos con sus bloques y sus análisis con sus instantáneas; lo único que queda es
la auditoría de contenidos, que nunca habla de los datos de nadie: solo guarda, de quien administra,
el correo junto a cada cambio que hizo.

### Seguridad y privacidad

La auditoría del E-27 recorre los catorce requisitos de los apartados 4.7.2 y 4.7.3 de la ERS.
Lo que se ve desde la pantalla:

- **Aviso de privacidad** en `/privacidad`, enlazado desde la cabecera (RNF-PRI-03): qué se
  conserva, cuánto tiempo —con el plazo que aplica de verdad la instalación— y con qué finalidad.
- **Descargar mis datos** en `/cuenta/datos` (RNF-PRI-04): un JSON con todo lo que el sistema
  guarda de quien lo pide, con cuenta o sin ella: el correo y la fecha de alta, cada conjunto con
  sus filas tal como se escribieron y cada análisis, guardado con nombre o no, con sus resultados
  y su caducidad. Es todo lo que se conserva en ese momento (decisión 16 del E-28); cada conjunto
  dice además cuándo se guardó con nombre propio, si lo está (`guardadoEn`, RF-SES-05). La ruta no
  admite decir de quién: son los datos de quien pide.

Y lo que no se ve:

- Nada con datos del usuario se guarda en el navegador: toda respuesta salvo las de `/static`
  lleva `Cache-Control: no-store`, para que en una sala de cómputo «atrás» no enseñe lo de otro.
- El enlace de acceso solo abre la sesión en el navegador que lo pidió. Abierto en otro, ni entra
  ni se gasta: quien mande su propio enlace a otra persona no la mete en su cuenta ni se lleva el
  trabajo que tenga abierto. Al entrar, el testigo de sesión se renueva.
- El testigo del enlace no viaja en la dirección (ASVS 4.0.3 V8.3.1): va en el fragmento
  (`/cuenta/verificar#testigo=…`), que el navegador no envía al servidor, y la página lo lee, lo borra
  de la dirección y lo envía en el cuerpo de un `POST` (`app/static/js/enlace.js`).
- Un error que la pantalla no puede pintar donde se produjo —el proxy que responde 502 o 504, una red
  que se cae— se dice en un aviso fijo al pie de la página, con la causa y qué hacer
  (`app/static/js/avisos.js`, RF-IUS-07); la rejilla tiene el suyo.
- Las cookies de sesión son `Secure` en todos los entornos, también en desarrollo.
- Salir cierra la sesión en el servidor, no solo en el navegador: cada usuario tiene una
  generación de sesión firmada en su cookie, que sube al salir, y una copia de la cookie deja de
  valer en la siguiente petición, en cualquier navegador.
- Solo se puede pedir un enlace de acceso por dirección cada 60 segundos: nadie puede llenar de
  enlaces el buzón de otra persona.
- Los registros del proxy no escriben la dirección del cliente ni la ruta ni la consulta —que
  llevarían el enlace de acceso o los nombres de las variables—: anotan el código, la duración y
  el identificador de correlación, que es el mismo que anota la aplicación.
- Detrás del proxy, el límite de peticiones cuenta por la dirección real del cliente, que el proxy
  escribe y el cliente no puede falsear.
- El Chromium con el que Kaleido dibuja las imágenes no tiene red. El que empaqueta Debian llama a
  Google al arrancar —medido en el contenedor: doce conexiones—, así que la imagen le borra las
  claves de API y lo arranca con [`scripts/chromium`](scripts/chromium), que no le deja resolver
  ningún nombre ni conectar con nadie. No le hace falta: Kaleido le habla por tubería y plotly.js
  se carga como archivo.
- `/api/v1/docs` arranca Swagger UI desde un archivo de `/static` y no desde un script incrustado,
  que la política de contenidos no deja ejecutar, y sin consultar al validador de swagger.io.

La revisión de conformidad del E-28 encontró controles de nivel 1 de OWASP ASVS 4.0.3 que la
auditoría del E-27 no vio. La matriz de los controles de nivel 1, uno por uno, está en
[`informes/asvs-nivel-1.md`](informes/asvs-nivel-1.md). Lo que cambió:

- **Ninguna página de otro sitio puede hacer cambiar nada** (V4.2.2, V13.2.3). Una petición que
  modifica algo —POST, PUT, PATCH, DELETE— y llega con `Sec-Fetch-Site` distinto de `same-origin`
  o `none` se rechaza con 403 `origen_no_permitido`, y con ella las de otro subdominio de
  uazuay.edu.ec, que `SameSite=Lax` dejaba pasar. Sin esa cabecera, `Origin` tiene que ser el de
  `CE_URL_BASE` o el de la propia petición (su `Host` y su esquema); sin ninguna de las dos no es un
  navegador —curl, un script— y se atiende. Vale para `/api/`, `/fragmentos/`, `/cuenta` y
  `/admin` ([`app/security.py`](app/security.py)).
- **Salir es salir** (V3.3.1, V8.2.3). La cookie se borra con los mismos atributos con que se puso,
  porque el navegador no borra una cookie `__Host-` sin `Secure`; la pantalla entera se vuelve a
  cargar como anónima, sin la rejilla ni el lienzo de la cuenta; y si la base de datos no responde,
  no se finge: 503, la sesión sigue abierta y la cookie se queda para volver a intentarlo. Borrar la
  cuenta sustituye la página «Mi cuenta» entera.
- **Las respuestas JSON de la interfaz se descargan** (V14.4.2): llevan
  `Content-Disposition: attachment; filename="api.json"`, también las de error, salvo las que ya
  dicen su nombre, como las exportaciones.
- **Claves fuertes** (RNF-SEG-05, decisión 4). La aplicación no arranca con una clave
  `CE_CLAVE_SESION`, `CE_CLAVE_ADMIN` o `CE_CLAVE_COPIAS` de ejemplo, de menos de 32 caracteres o
  que repita casi siempre los mismos caracteres. La de copias puede quedar vacía: entonces no se
  hace ninguna copia.
- **El enlace de acceso vale 10 minutos** (V2.7.2), y quien lo pide lee en el mismo formulario qué
  se guarda de su correo, con acceso al aviso de privacidad (V8.3.3).
- **Cabeceras de toda respuesta**: `X-Frame-Options: DENY` junto al `frame-ancestors 'none'` del
  proxy (V14.4.7), y el juego de caracteres en lo que es XML, como los SVG (V14.4.1).
- **`/static` sirve solo hojas de estilos, scripts, SVG y licencias** (V12.5.1): una copia de
  trabajo olvidada, un archivo oculto o un directorio no se sirven.

### Componentes de terceros

HTMX 2.0.10 (licencia 0BSD) se sirve desde [`app/static/js/`](app/static/js), tal como lo
publica htmx.org en npm, con su licencia al lado: la aplicación no carga nada de terceros
(RNF-PRI-05). La huella SHA-256 del archivo se comprueba en cada ejecución de las pruebas. HTMX
se configura sin evaluar código, sin inyectar estilos y sin guardar copias de la pantalla en el
navegador.

plotly.js 4.0.0 (licencia MIT) es el que trae el paquete plotly 7.0.0, copiado en
[`app/static/js/`](app/static/js) con su licencia; una prueba comprueba que es, byte a byte, el
mismo archivo con el que Kaleido dibuja las imágenes, y que Kaleido no pide MathJax a ninguna red.
No se carga con la pantalla: lo pide `graficos.js` con el primer gráfico, porque pesa 4,3 MB sin
comprimir. plotly.js inserta su propia hoja de estilos al dibujar, y por eso la política de
seguridad de contenidos del proxy admite estilos en línea, y solo eso: los scripts siguen
limitados a los de `/static`. El archivo contiene direcciones de mapas y de Chart Studio que la
aplicación nunca usa —no dibuja mapas y no enseña la barra de herramientas—, y la política de
contenidos bloquearía cualquier petición a ellas.

Swagger UI 5.32.15 (licencia Apache-2.0) dibuja la documentación navegable de `/api/v1/docs`
(RF-API-01) desde [`app/static/`](app/static), con su licencia al lado y la huella SHA-256 de
sus dos archivos comprobada en las pruebas. FastAPI lo sirve de serie desde jsDelivr, con el
icono de su propio sitio: abrir la documentación le contaba a dos terceros quién lo hacía
(E-27).

DejaVu Sans 2.37 (licencia Bitstream Vera y Arev, libre y redistribuible) se incrusta en el PDF
desde [`app/resources/fuentes/`](app/resources/fuentes), con su licencia al lado. Es la única
fuente del proyecto: las básicas de PDF no tienen glifo para dieciséis caracteres que usan las
explicaciones del núcleo, que saldrían como huecos.

latex2mathml 3.81.1 (licencia MIT, sin dependencias) convierte en el servidor el LaTeX de cada
fórmula a MathML (E-22). No llega nada al navegador: lo dibuja él solo. La biblioteca no está
pensada para entradas hostiles —deja pasar etiquetas dentro de `\text{…}` y convierte `\href` y
`\style` en atributos—, así que lo que se incrusta en la página se vuelve a escribir desde un
árbol comprobado, con solo los elementos y atributos de presentación permitidos; lo que no encaja
no se presenta y queda el LaTeX como texto.

## Análisis, gráficos y muestreo

Las rutas son capas finas: leen el conjunto de la sesión, piden cada resultado al núcleo y lo
visten con los esquemas del contrato. Ninguna aritmética estadística ocurre fuera de `core/`.

- **Análisis** (`POST /api/v1/analyses`). Varias variables y varias medidas en una petición, con
  una tabla de medidas por variable (RF-CAL-02). Cada medida da un resultado: calculada, no
  calculable con su motivo, no admitida por la escala o fallida; una que falla no impide
  devolver las demás (RNF-FIA-03). El análisis queda registrado con sus convenios y la versión
  del motor, y caduca con su conjunto; sobre el conjunto de un análisis guardado, que no caduca,
  a las 24 horas de calcularse, salvo que también se guarde (decisión 16 del E-28).
- **Mismos datos, misma respuesta** (RF-API-04). El identificador del análisis es la huella de
  la petición completa, de la última modificación del conjunto, de la versión del motor y del
  propietario: repetir la petición devuelve la misma respuesta y no crea nada. Una prueba la
  repite cien veces y compara las respuestas byte a byte; otras lo hacen con los gráficos y el
  muestreo.
- **Instantánea** (Tabla 22, RF-SES-06). La respuesta, sin su fecha, se guarda en bloques con su
  huella SHA-256; `GET /api/v1/analyses/{id}` la devuelve tal como se calculó, con
  `motorVersionVigente` para advertir si el motor ha cambiado (RF-SES-07).
- **Gráficos** (`POST /api/v1/charts`). La figura de Plotly se construye en el servidor con lo
  que ya ha calculado el núcleo, y el navegador solo la dibuja: el histograma usa las clases de la
  tabla de frecuencias (RF-GRA-04), la caja lleva sus cuartiles, bigotes, vallados y atípicos
  (RF-GRA-05) y el pastel escribe la frecuencia relativa de la tabla. Lo que la Tabla 18 no admite
  se rechaza con su motivo.
- **Imágenes** (E-21). Con `representaciones`, el gráfico trae además sus imágenes, dibujadas por
  Plotly con el mismo plotly.js que la pantalla, sobre la misma especificación (RF-GRA-06,
  RF-GRA-10): el PNG a 300 ppp, de 3000 × 1875 píxeles y con la resolución declarada en el
  archivo, y el SVG a 960 × 600. La misma petición da las mismas imágenes. Las dibuja Kaleido con
  un Chrome sin interfaz, que tiene que estar instalado en el servidor: sin él, o si falla, la
  respuesta es 503 `imagenes_no_disponibles` con `Retry-After`, y un navegador que falla se
  sustituye en la siguiente petición.
- **Muestreo** (`POST /api/v1/sample-size`). Los cinco casos de la Tabla 19, sin conjunto de
  datos ni sesión.

La prueba de extremo a extremo [`tests/integration/test_anexo_b_api.py`](tests/integration/test_anexo_b_api.py)
carga los conjuntos del Anexo B por la interfaz y comprueba las Tablas 36 a 44, con los nueve
casos negativos de la Tabla 41, al sexto decimal: es el criterio 3 del apartado 7.4 y el de
salida de la Fase 2. Desde el motor 1.1.0 incluye también la asimetría y la curtosis de la
Tabla 36, de prioridad C (Anexo A.7).

## Importación de archivos

En la pantalla, «Importar archivo» (zona de datos) abre el selector de archivos y enseña la vista
previa en el panel de la rejilla: las 20 primeras filas, la escala de cada columna y sus valores
ausentes y no interpretables. Desde ella se corrigen el delimitador, la codificación, el
encabezado, el separador decimal, la hoja de un libro y la escala de cada variable (con el orden
de las ordinales); cada corrección vuelve a leer el archivo, que el servidor no guarda, y conserva
lo ya respondido. El separador decimal se elige para todo el archivo o, en cada columna ambigua,
en su propio desplegable. «Importar» crea el conjunto y lo carga en la rejilla, en lugar del que
hubiera: la vista previa lo avisa antes, y no importa nada mientras quede alguna columna ambigua
sin responder. Es el mismo servicio que la interfaz de programación (CU-02).

`POST /api/v1/datasets/import` hace lo mismo sin pantalla: devuelve la vista previa y no crea nada.
Crear el conjunto exige volver a enviarlo con `confirmar`: entonces responde 201 con el conjunto
creado y su dirección en la cabecera `Location`. Las escalas corregidas viajan en `escalas`, en
JSON: `[{"nombre": "Satisfacción", "escala": "ordinal", "categorias": ["Baja", "Media", "Alta"]}]`.
El separador decimal de todo el archivo va en `separadorDecimal`, y el de cada columna, que responde
a lo que la vista previa pregunta por ella, en `separadoresDecimales`, también en JSON:
`{"Puntaje ponderado": "coma"}`. En las columnas que nombra manda sobre el de todo el archivo. Un
JSON mal escrito, una columna que el archivo no tiene o un valor que no es `punto` ni `coma` se
rechazan en su sitio dentro del campo, como en `escalas`.

| Punto | Cómo se resuelve |
|---|---|
| Codificación | UTF-8, UTF-8 con BOM o Windows-1252. Un UTF-8 con algún byte dañado sigue siendo UTF-8, y ese valor se cuenta como no interpretable |
| Delimitador | Coma, punto y coma o tabulador: gana el que da a más filas la misma anchura |
| Separador decimal | Se decide columna a columna, con todos sus valores y solo con los suyos, nunca valor a valor. Si una columna sigue siendo ambigua («1,550»), la vista previa pide confirmación por ella en lugar de decidir, aunque otra columna del archivo muestre la convención (decisión 1 tras la revisión E-28), y se responde por columna. La vista previa da el separador de cada columna (`null` si no tiene decimales o está pendiente) y el de todo el archivo cuando todas las columnas con decimales coinciden |
| Celdas vacías | Son valores ausentes, nunca ceros. Una fila en blanco entre datos es un caso con todos sus valores ausentes (el caso 5 del Anexo B.8) |
| Escalas | Reglas de RF-TIP-02: métrica si todos los valores son números; la ordinal nunca se infiere. Lo que se crea tiene la escala de la vista previa: la inferida al leer el archivo o la declarada |
| Límites | `CE_MAX_MB_ARCHIVO`, `CE_MAX_FILAS` y `CE_MAX_COLUMNAS`. Un envío que no cabe no se llega a recibir, y el rechazo indica el límite y el tamaño o las filas del archivo |
| Seguridad | El archivo se procesa en un directorio temporal propio y se borra en la misma petición. De un XLSX solo se leen los valores guardados: ninguna fórmula se evalúa y ninguna macro se carga |

Todos los detectores se pueden corregir desde el formulario. Los archivos de ejemplo de las
pruebas, uno por cada punto que suele fallar, están descritos en
[`tests/integration/archivos/FUENTE.md`](tests/integration/archivos/FUENTE.md).

## Persistencia

MongoDB, con el controlador asíncrono de PyMongo (`AsyncMongoClient`). Solo lo usa
[`app/repositories/`](app/repositories): ni el núcleo ni las rutas lo importan. Las seis
colecciones son las de la Tabla 22 de la ERS.

| Colección | Qué guarda | Índices |
|---|---|---|
| `conjuntos_datos` | Los metadatos de cada conjunto y sus filas, en bloques de hasta 8 MB | TTL sobre `expiraEn`; propietario; bloques de cada conjunto |
| `analisis` | Lo pedido en cada análisis, sus convenios, la versión del motor y la instantánea de los resultados, en bloques de hasta 8 MB | TTL sobre `expiraEn`; conjunto; bloques de cada análisis |
| `catalogo_estadisticos` | Nombre, definición y referencia de cada medida, editables por el administrador | `clave`, único |
| `contenido_tutorial` | Pasos del recorrido y entradas del glosario, versionados (E-24) | `tipo` + `clave`, único |
| `usuarios` | Correo, verificación, rol y fecha de alta. El rol es «administrador» si el correo figura en `CE_ADMIN_CORREO` al entrar (E-28) | `correo`, único |
| `auditoria` | Quién cambió qué contenido administrativo y cuándo: la cuenta y su correo (E-28) | `cuando` |

- **Caducidad.** Un conjunto de trabajo caduca a las 24 horas de su última modificación
  (`CE_HORAS_CADUCIDAD_SESION`), con cuenta o sin ella. La copia de los datos de un análisis
  guardado no caduca; `guardadoDe` dice de qué conjunto se copió, y la rejilla nunca la abre ni la
  edita (decisión 16 y CU-11 del E-28). `guardadoEn` marca, desde WP-B, la copia que su dueño ha
  guardado además por sí misma, con nombre propio (RF-SES-05). El índice TTL de `conjuntos_datos`, con
  `expireAfterSeconds: 0`, borra los metadatos y los bloques cuando pasa su `expiraEn`, y el de
  `analisis` hace lo mismo con los análisis. El monitor de MongoDB pasa cada 60 segundos; hasta
  entonces, lo caducado ya no se devuelve.
- **Bloques.** Un documento de MongoDB no puede pasar de 16 MB, y 100 000 filas por 50 columnas
  (RNF-REN-02) ocupan más. Las celdas se guardan tal como llegaron y se leen con la escala de su
  variable al consultarlas, así que un cambio de escala por la interfaz de programación no
  reescribe las filas.
- **Edición sin transacciones** (E-18). La rejilla sustituye el contenido de un conjunto sin
  cambiar su identificador. Primero escribe los bloques nuevos con otra `generacion`, después
  pasa los metadatos a ella en una sola escritura condicionada a la generación anterior, y solo
  entonces borra los bloques sustituidos. Un conjunto visible siempre tiene enteras las filas de
  su generación, y dos escrituras sobre el mismo contenido no se pisan: la segunda no escribe.
- **Validación.** Todo documento se valida con su modelo antes de escribirse (RNF-BDD-03), y
  todo filtro se construye con valores de tipo comprobado: ningún texto del usuario llega a ser
  un operador de consulta.
- **Sesión anónima.** La primera respuesta crea una cookie `ce_sesion` HttpOnly y SameSite=Lax
  (Secure con HTTPS) con un testigo aleatorio de 256 bits, que se renueva en cada respuesta
  correcta; una de error no la crea ni la renueva, porque no ha guardado nada. La
  base no guarda el testigo, sino su HMAC-SHA256 con `CE_CLAVE_SESION`. Cada conjunto solo lo ve
  la sesión que lo creó; para cualquier otra, no existe (404). Las cuentas llegan con el E-25.
- **Catálogo.** Al arrancar se vuelcan en `catalogo_estadisticos` los textos de
  [`core/catalog.py`](core/catalog.py): se añaden los que faltan y se actualizan los que el
  administrador no ha editado; los editados se conservan. Lo que admite cada escala y las
  fórmulas no se guardan: salen siempre del núcleo.

### Copia de seguridad

[`scripts/copia_seguridad.py`](scripts/copia_seguridad.py) usa las mismas variables de entorno
que la aplicación, así que las credenciales nunca van en la línea de órdenes.

```bash
python scripts/copia_seguridad.py respaldar --archivo copias/ce_uda.zip
python scripts/copia_seguridad.py verificar --archivo copias/ce_uda.zip
python scripts/copia_seguridad.py restaurar --archivo copias/ce_uda.zip --base ce_uda_restaurada
```

La copia es un ZIP con un archivo BSON por colección, byte a byte, y un manifiesto con el número
de documentos, la huella SHA-256 y los índices de cada una. **Lo que caduca no se copia**: el
trabajo de las sesiones anónimas vive 24 horas en la base y no puede sobrevivir días en una copia
(RNF-PRI-07). La copia lleva lo que la base guarda sin fecha: las cuentas con sus datos, el
catálogo, el tutorial y la auditoría. La restauración solo escribe en una
base vacía: comprueba la copia antes de escribir y, al terminar, que la base restaurada tiene los
mismos documentos y los mismos índices, con el TTL creado el último.

**Las copias se guardan cifradas** (RNF-PRI-07). `respaldar` no escribe nada sin `CE_CLAVE_COPIAS`:
antes que una copia en claro, ninguna copia. `verificar` y `restaurar` reconocen una copia cifrada
por lo que lleva dentro, no por su nombre, y la descifran en un directorio temporal que borran al
terminar. El cifrado es `openssl enc -aes-256-cbc -pbkdf2` con un sello HMAC-SHA256 que se
comprueba **antes** de descifrar, de modo que una contraseña equivocada o un archivo manipulado se
rechazan siempre; los detalles del formato están en
[`app/services/backups.py`](app/services/backups.py).

`programar` es lo que ejecuta el servicio `copias` del despliegue: una copia diaria a
`CE_COPIAS_HORA` en UTC y el borrado de las que pasen de `CE_COPIAS_DIAS`, que es la misma
política de conservación que la de los datos vivos. Solo borra archivos cuyo nombre haya escrito
él mismo: un directorio de copias puede contener otras cosas.

Restaurar una copia devuelve las cuentas tal como estaban el día en que se hizo: una cuenta que
alguien haya borrado después vuelve a aparecer, porque la aplicación no guarda quién se ha ido.
Por eso una copia se restaura solo para recuperarse de un desastre, y de las más recientes.

> Guarde `CE_CLAVE_COPIAS` **fuera del servidor**. Sin ella una copia no sirve para nada, que es
> justamente lo que se pretende de una copia que salga de la Universidad.

## Despliegue

Tres servicios, los de la Tabla 25 de la ERS, y un cuarto opcional para las copias:

| Servicio | Qué hace | Puertos | Recursos |
|---|---|---|---|
| `proxy` | Nginx: TLS, cabeceras de seguridad, límite de subida y páginas de error en español | 443 publicado, 80 redirige (`CE_PUERTO_HTTPS`, `CE_PUERTO_HTTP`) | 0,5 vCPU, 256 MB |
| `app` | La aplicación FastAPI | `CE_PUERTO` (8000), solo en la red interna | 2 vCPU, 1 GB |
| `mongo` | La base de datos, con autenticación | 27017, solo en la red interna | 1 vCPU, 1 GB, volumen persistente |
| `copias` | Copias cifradas diarias (perfil `copias`) | ninguno | 0,5 vCPU, 512 MB |

Ningún servicio salvo el proxy publica un puerto (RF-COM-02). `mongo` y `copias` viven en una red
declarada `internal`, que no sale a ninguna parte.

### Arranque

En una máquina limpia con Docker, y nada más (RNF-POR-01):

```bash
docker compose up -d --build
```

No hay que crear ningún archivo antes. Cada variable trae su valor por defecto en el
`docker-compose.yml`, y las tres claves —sesión, administración y copias— las genera el arranque
de la imagen al azar y las guarda en el volumen `ce-estado`, nunca en la imagen ni en el
repositorio. La contraseña de la aplicación en MongoDB la genera, del mismo modo, el arranque de la
base, en su volumen `ce-clave-mongo` (ver [Base de datos con autenticación](#base-de-datos-con-autenticación)).
El primer arranque genera también un certificado propio para que el proxy hable TLS
desde el principio; la pantalla queda en `https://localhost/` y el navegador avisará de que el
certificado no lo firma nadie conocido, que es exactamente lo que debe hacer.

Para el despliegue de la Universidad se escribe un `.env` al lado del `docker-compose.yml`, que
docker compose lee por su cuenta, **solo con lo que cambia**: al menos el nombre del servidor, la
dirección pública y las tres claves propias, y si se quiere, la contraseña de MongoDB. Y se monta el
certificado de la Universidad sobre el volumen del proxy:

```bash
# .env
CE_SERVIDOR_NOMBRE=estadistica.uazuay.edu.ec
CE_URL_BASE=https://estadistica.uazuay.edu.ec
CE_CLAVE_SESION=…
CE_CLAVE_ADMIN=…
CE_CLAVE_COPIAS=…
```

```bash
docker compose --profile copias up -d --build
```

No copie `.env.example` tal cual: es la configuración de la máquina de desarrollo, con
`CE_ENTORNO=desarrollo` —que en los contenedores activa la recarga automática y apaga el reinicio
ante fallos— y un MongoDB en `localhost`.

### Parada

```bash
docker compose stop            # para los contenedores; los datos y las copias siguen ahí
docker compose down            # los para y los borra; los volúmenes se conservan igualmente
docker compose down --volumes  # borra también los datos, las copias, las claves y el certificado
```

`down --volumes` es irreversible: hágalo solo cuando quiera empezar de cero.

### Actualización

```bash
git pull
docker compose up -d --build
```

Compose reconstruye la imagen y sustituye los contenedores cuya definición haya cambiado; los
volúmenes no se tocan, así que la base de datos, las copias y el certificado sobreviven. El proxy
no arranca hasta que la aplicación nueva responde a su comprobación de estado, de modo que una
imagen que no arranque no deja el servicio caído a medias.

Para volver atrás basta con volver al commit anterior y repetir la orden: la imagen se identifica
por la versión del proyecto, y el contenido de los volúmenes no depende de ella.

### Entornos

Los tres entornos de la Tabla 26 son **la misma imagen, con la misma orden**, y distinta
configuración, aportada solo por variables de entorno (apartado 6.4):

```bash
# Desarrollo: recarga automática, registro detallado, sin TLS, en http://127.0.0.1:8000/
docker compose -f docker-compose.yml -f docker-compose.desarrollo.yml up -d

# Pruebas: base de datos en memoria, sin salida a la red externa
docker compose -f docker-compose.yml -f docker-compose.pruebas.yml up -d

# Producción: los valores por defecto del docker-compose.yml
docker compose --profile copias up -d
```

La orden de la imagen es `aplicacion`, y su arranque ([`scripts/entrada.sh`](scripts/entrada.sh)) la
convierte en la de uvicorn con la dirección y el puerto de `CE_HOST` y `CE_PUERTO`. Lo que
distingue a los entornos lo decide `CE_ENTORNO`:

| `CE_ENTORNO` | Recarga al cambiar el código | Reinicio ante un fallo persistente |
|---|---|---|
| `desarrollo` | Sí | No: el contenedor se marca enfermo, y ya está |
| `pruebas` | No | No |
| `produccion` | No | Sí |

Las superposiciones cambian variables, los servicios que se levantan y los montajes: en desarrollo
se monta el código del repositorio sobre el de la imagen, así que un cambio en `app/` o en `core/`
recarga la aplicación sin reconstruir nada; en pruebas, la base vive en memoria.

### Base de datos con autenticación

MongoDB exige usuario y contraseña (RNF-BDD-05). Ni el usuario ni la contraseña están en el código,
en la imagen ni en `docker-compose.yml`:

- **El usuario** es `CE_MONGO_USUARIO`, `calculadora` si no se da otro. No es un secreto.
- **La contraseña** es `CE_MONGO_CLAVE` si llega del entorno. Si no, el arranque de la base
  ([`mongo/arranque.sh`](mongo/arranque.sh)) genera una al azar la primera vez y la guarda en el
  volumen `ce-clave-mongo`. La aplicación y las copias la leen de ahí, en solo lectura; MongoDB no
  monta el volumen de los secretos de la aplicación.
- **El usuario se prepara en cada arranque** de `mongo`: antes de arrancar la base de verdad, un
  `mongod` provisional sin autenticación, que solo escucha dentro del contenedor y en otro puerto,
  crea el usuario si no existe o le pone la contraseña vigente. Así, cambiar la contraseña es
  escribirla en el `.env` y volver a levantar el despliegue.
- **El papel** del usuario es `readWriteAnyDatabase`: lee y escribe las bases de la aplicación
  —también la base nueva en la que se restaura una copia— y no puede crear usuarios, ver los de
  otros ni apagar el servidor.
- Sin `--auth` en la orden, o sin usuario, `mongo` no arranca: dice por qué en su registro.

La comprobación de estado de la aplicación y la de las copias entran con esas credenciales, y la de
MongoDB también: responder a `ping` no basta, porque MongoDB lo contesta sin credenciales.

#### Un volumen de datos creado antes sin autenticación

Los despliegues anteriores a la E-28 tienen su volumen `ce-datos` sin ningún usuario. **No hay que
hacer nada**: al levantar esta versión, el arranque de `mongo` crea el usuario de la aplicación
sobre los datos que ya hay, y desde ese momento la base exige credenciales. Lo comprueba
`tests/integration/test_mongo_con_autenticacion.py` con un volumen escrito por un MongoDB sin
autenticación. Como antes de cualquier actualización, conviene tener una copia reciente
([Copia de seguridad](#copia-de-seguridad)).

```bash
git pull
docker compose --profile copias up -d --build
docker compose logs mongo | grep "usuario de la aplicación"     # «creado el usuario de la aplicación: calculadora»
```

Si `mongo` no llega a `healthy`, `docker compose logs mongo` dice por qué: su arranque escribe cada
paso con el prefijo `arranque de mongo:`.

### Comprobación de estado y reinicio automático

Cada servicio se comprueba a sí mismo y a sus dependencias (RNF-FIA-02):

| Servicio | Qué comprueba | Cómo |
|---|---|---|
| `app` | La aplicación, el motor de cálculo y MongoDB, con sus credenciales | `/api/v1/health` responde 200 ([`scripts/vigilante.py`](scripts/vigilante.py)) |
| `copias` | Que su programador sigue vivo y que MongoDB le responde | El latido que deja el programador cada 30 s mientras espera la hora de la copia |
| `mongo` | Que responde y que admite a la aplicación en su base | [`mongo/salud.sh`](mongo/salud.sh) |
| `proxy` | Que Nginx responde y que la aplicación le responde a él | `/estado-del-proxy`, que pasa a `/api/v1/health`: basta con que la aplicación responda, aunque sea para decir que le falla MongoDB, porque eso lo vigila ella |

**Con docker compose, `restart` solo actúa si el proceso termina**: un contenedor `unhealthy` sigue
en marcha indefinidamente, y el proxy le sigue enviando peticiones. Por eso la comprobación de cada
servicio es también su vigilante: Docker lo marca `unhealthy` tras `retries` fallos seguidos (3, o
5 en `mongo`), y si la comprobación siguiente también falla, el vigilante termina su proceso
principal y `restart: unless-stopped` lo vuelve a arrancar. Si el proceso no acaba —uvicorn espera
sin plazo a las peticiones en curso—, en la comprobación siguiente mata a todos los procesos del
contenedor. Los fallos del periodo de arranque no cuentan, y la cuenta empieza de cero en cada
reinicio. Todos los servicios arrancan con `init: true`, que es quien recibe la señal.

Con los plazos de `docker-compose.yml`, un servicio que deja de funcionar se ve enfermo al minuto y
medio y se reinicia a los dos minutos. Si lo que falla es MongoDB, la aplicación se reinicia cada
pocos minutos hasta que la base vuelve, y en cuanto vuelve, todo pasa a `healthy`. El reinicio queda
en el registro del contenedor (`vigilante_termina_el_proceso` en la aplicación, `vigilante:` en
MongoDB y en el proxy).

El vigilante solo termina procesos con `CE_ENTORNO=produccion` (Tabla 26). En los otros entornos,
la comprobación es la misma y el contenedor se marca enfermo, pero nadie lo reinicia.

### Errores del proxy

Cuando la aplicación no responde, el que contesta es Nginx, y antes lo hacía con su página en
inglés y el código como único contenido (RNF-USA-07). Ahora contesta con las de
[`nginx/errores`](nginx/errores), en español, con la causa y lo que se puede hacer:

- a `/api/` y a `/fragmentos/`, el cuerpo de error común de la interfaz, `{codigo, mensaje, detalles}`,
  que la rejilla enseña en pantalla;
- a lo demás, una página HTML sin nada que cargar: con la aplicación parada no hay `/static`.

| Código | Cuándo | `codigo` |
|---|---|---|
| 502 | La aplicación no responde: parada o reiniciándose | `aplicacion_no_disponible` |
| 504 | La aplicación tarda más de 120 s en responder. Si ni siquiera se pudo conectar con ella, la explicación es la del 502 | `respuesta_demasiado_lenta` |
| 503 | Nginx no puede atender la petición. La configuración actual no lo produce: la página está por si cambia | `servicio_no_disponible` |
| 404 | Alguien pide desde fuera una ruta interna del proxy | `no_encontrado` |

Los errores que escribe la aplicación pasan tal cual: el proxy solo sustituye los suyos.

### Qué mirar cuando algo va mal

```bash
docker compose ps                                          # estado y salud de cada contenedor
docker compose logs -f app                                 # registro estructurado, una línea JSON por evento
docker inspect --format '{{json .State.Health}}' $(docker compose ps -q app)   # las últimas comprobaciones, con su motivo
docker inspect --format '{{.RestartCount}}' $(docker compose ps -q app)        # cuántas veces se ha reiniciado
python tasks.py comunicaciones                             # HTTPS, TLS, cabeceras y estado, desde fuera
```

### Comprobación en vivo de las comunicaciones

[`scripts/comprobar_despliegue.py`](scripts/comprobar_despliegue.py) comprueba un despliegue en
marcha desde fuera, como llega un navegador (RF-COM-01, verificación por prueba):

1. el HTTP responde 301 hacia la misma ruta, con su consulta, en el puerto HTTPS publicado;
2. TLS 1.2 y TLS 1.3 conectan;
3. TLS 1.1 se rechaza; si el OpenSSL de la máquina que comprueba no puede ni ofrecerlo, lo dice y no
   lo da por rechazado;
4. llegan las cuatro cabeceras de RF-COM-03, en `/` y en `/api/v1/health`;
5. `/api/v1/health` responde 200 con MongoDB operativa.

```bash
python tasks.py comunicaciones                                        # localhost, 80 y 443
CE_PUERTO_HTTP=18080 CE_PUERTO_HTTPS=18443 python tasks.py comunicaciones
python scripts/comprobar_despliegue.py --servidor estadistica.uazuay.edu.ec --ca autoridad.pem
```

Toma el servidor y los puertos de `CE_SERVIDOR_NOMBRE`, `CE_PUERTO_HTTP` y `CE_PUERTO_HTTPS`, como
compose, o de sus argumentos. El certificado propio del primer arranque no lo firma nadie conocido,
así que por defecto no se verifica; con `--ca`, sí. Sale con 1 si algo falla.

## Tareas

`tasks.py` funciona igual en Windows y en POSIX; el `Makefile` solo delega en él.

| Tarea | Qué hace |
|---|---|
| `instalar` | Instala el proyecto en modo editable con las herramientas de desarrollo |
| `instalar-app` | Añade las dependencias de la capa web |
| `formatear` | Aplica el formateador y las correcciones automáticas |
| `revisar` | Formato, análisis estático y tipos, sin modificar nada |
| `probar` | Pruebas unitarias y de integración que no necesitan servicios: sin la batería de validación ni MongoDB |
| `integracion` | Pruebas contra MongoDB real, en un contenedor efímero `mongo:8.0.30` que se crea y se elimina en cada ejecución. Necesita Docker |
| `validar` | Batería de validación numérica: NIST StRD, SciPy y R, Anexo B, propiedades y casos límite |
| `cobertura` | Dos medidas, como las pide la ERS: el núcleo solo con las pruebas unitarias de `tests/unit`, que tiene que llegar al 90 % de líneas y al 90 % de ramas, cada una por su lado (RNF-MAN-01); y el resto con todas las pruebas salvo la validación, las de MongoDB incluidas, al 70 % (RNF-MAN-02). La segunda necesita Docker |
| `contrato` | Regenera `contratos/openapi-v1.json`, la especificación OpenAPI revisada |
| `vulnerabilidades` | Busca vulnerabilidades conocidas en la base pública OSV para todo lo instalado, transitivo incluido, y para el código de terceros que se sirve al navegador (RNF-SEG-07). Necesita red: si no puede consultar, falla |
| `todo` | `revisar` + `probar` + `integracion` + `vulnerabilidades`: lo que debe pasar antes de cerrar una tarea, y lo que ejecuta la comprobación continua en cada envío |
| `rendimiento` | Mide un despliegue en marcha contra la Tabla 21: 20 usuarios en sesión durante 10 minutos, los límites de RNF-REN-02 a RNF-REN-04 y el no bloqueo de RNF-REN-06. Deja los datos en `informes/rendimiento.json` |
| `robustez` | El peor caso sobre un despliegue en marcha: los 20 usuarios a la vez en cada operación. Deja los datos en `informes/robustez.json` |
| `comunicaciones` | Comprueba en vivo un despliegue en marcha: el 301 de HTTP a HTTPS, TLS 1.2 y 1.3 aceptados y TLS 1.1 rechazado, las cabeceras de RF-COM-03 y `/api/v1/health` con MongoDB operativa. Ver [Comprobación en vivo](#comprobación-en-vivo-de-las-comunicaciones) |

## Validación numérica

`python tasks.py validar` ejecuta la batería de los apartados 7.3.1 y 7.3.2 de la ERS y deja
el resultado en [`informes/validacion-numerica.md`](informes/validacion-numerica.md). Tiene tres
niveles: los valores certificados del NIST StRD, la comparación con SciPy y con R sobre 500
conjuntos generados con semilla fija, y los valores esperados del Anexo B.

La misma tarea ejecuta los diez invariantes de la Tabla 30 (`tests/property`), con Hypothesis y
semilla fija, los diez casos límite de la Tabla 31 (`tests/validation/test_casos_limite.py`) y los
nueve casos negativos de la Tabla 41 (`tests/validation/test_casos_negativos.py`). Esos grupos no
van al informe: su resultado es el de pytest.

Necesita **R 4 o posterior**, porque el apartado 7.3.2 exige dos referencias independientes, y,
desde la ERS v1.8, su paquete **nortest**, que da las pruebas de Anderson-Darling y de Lilliefors
con las que se contrastan las del motor: `install.packages("nortest")`. La batería busca `Rscript`
en la variable de entorno `RSCRIPT`, en el `PATH` y, en Windows, en la instalación por defecto. Sin
R o sin nortest, el nivel 2 falla en lugar de omitirse.

## Rendimiento

[`informes/rendimiento.md`](informes/rendimiento.md) recoge la medida del criterio de aceptación 6:
cómo se mide, en qué entorno, los resultados, lo que se cambió para cumplir y los riesgos que quedan.
Medida sobre la imagen 1.0.0 construida sin caché, **anterior al motor 1.1.0 y al rediseño**: con 20 usuarios en sesión
sobre los límites de la Tabla 25, las ocho operaciones de la Tabla 21 cumplen su objetivo. En el peor
caso, con los 20 a la vez en la misma operación, nada se cae ni se queda sin memoria.
[`informes/despliegue-limpio.md`](informes/despliegue-limpio.md) recoge la construcción sin caché y el
despliegue con un único comando (criterio 5).

Para repetirla, con el despliegue en marcha y el límite de peticiones por dirección levantado (todas
las peticiones de la prueba salen de la misma máquina):

```bash
CE_PETICIONES_POR_MINUTO=1000000 docker compose up -d --build
python tasks.py rendimiento
python tasks.py robustez
```

## Prueba con usuarios

El criterio de aceptación 7 exige que cinco personas de las tres clases de usuario completen el flujo
básico —cargar 20 valores, obtener media, mediana y desviación típica y generar un histograma— en
menos de tres minutos y sin ayuda (RNF-USA-01). La prueba la hacen personas reales, con el
[guion del facilitador](informes/prueba-usuarios/guion.md), la [tarjeta de la tarea](informes/prueba-usuarios/tarjeta.md)
y la [hoja de registro](informes/prueba-usuarios/hoja-de-registro.md). Hágase sobre la interfaz
rediseñada, y revísese antes el material por si alguna instrucción nombra algo que ya no está donde
estaba.

## Conformidad con la especificación

[`informes/conformidad.md`](informes/conformidad.md) recoge la revisión E-28: los 113 requisitos de
prioridad A del apartado 4, uno por uno, con su veredicto, la prueba o la inspección que lo sostiene
y lo que falta. También lista las decisiones que la ERS deja abiertas y lo implementado de más.

Tras la fase de corrección del E-28 y el despliegue sin caché del E-30 quedan **111 cumplidos, 2
parciales y ningún incumplido**. Los dos parciales esperan verificaciones que el repositorio no puede
hacer por sí solo: la prueba con cinco usuarios y dos comprobaciones de ASVS con quien opera el correo y
el DNS de la Universidad.

Los requisitos B y C van aparte, en
[`informes/requisitos-b-y-c.md`](informes/requisitos-b-y-c.md), puesto al día el 18 de septiembre de
2026: **57 implementados, 1 parcial, ninguno sin implementar y 4 sin verificar**, de 62. El único
parcial es RNF-I18N-01 (quedan la documentación de OpenAPI y las páginas de error de Nginx), y no
depende del código de la aplicación: RF-IUS-05 se cerró con el indicador de la zona D, y RNF-SEG-07 y
RNF-MAN-03 al publicarse el repositorio y pasar en verde la comprobación continua.

Lo acompañan:

- [`informes/decisiones-e28.md`](informes/decisiones-e28.md): las 16 decisiones sobre lo que la ERS
  deja abierto, las salvedades de ASVS y las erratas propuestas, hoy incorporadas a la ERS v1.4;
- [`informes/asvs-nivel-1.md`](informes/asvs-nivel-1.md): la matriz de OWASP ASVS 4.0.3 de nivel 1,
  control a control;
- [`informes/demostraciones-e28.md`](informes/demostraciones-e28.md): las demostraciones en el
  navegador de la fase de corrección y de RNF-FIA-05;
- [`informes/paleta-graficos.md`](informes/paleta-graficos.md): el análisis de la paleta de gráficos,
  con el contraste entre colores contiguos y la simulación de daltonismo (RF-GRA-08).

## Estructura

```
core/     biblioteca pura de cálculo: sin red, sin base de datos, sin marco web
app/      capa de aplicación: API, presentación, servicios y repositorios
tests/    unit · integration · property · validation
scripts/  copia de seguridad, arranque y vigilantes de los contenedores, medidas y comprobaciones
nginx/    plantilla del proxy inverso: TLS, cabeceras, límite de subida y páginas de error
mongo/    arranque con autenticación y comprobación de estado de la base de datos
```

El despliegue son cuatro archivos en la raíz: `Dockerfile`, `.dockerignore`,
`docker-compose.yml` y las dos superposiciones `docker-compose.desarrollo.yml` y
`docker-compose.pruebas.yml`.

El aislamiento de `core/` no es una convención: hay pruebas que lo verifican en cada ejecución,
por análisis estático del árbol sintáctico y por inspección de `sys.modules` en un intérprete
limpio. Si alguien importa FastAPI o PyMongo desde el núcleo, la suite se pone en rojo.

## Convenios de cálculo

Son la causa de que dos herramientas correctas den cifras distintas, así que están fijados y
son visibles para el usuario. Valores por defecto, según la Tabla 17 de la ERS:

| Convenio | Por defecto | Alternativa |
|---|---|---|
| Base de varianza y desviación | Muestral, `n − 1` | Poblacional, `n` |
| Método de cuantil | Hyndman-Fan tipo 7 | Tipo 6 |
| Intervalos del histograma | Regla `2^k ≥ n` | Freedman-Diaconis, manual |
| Valores atípicos | `1.5 × RIC` | `3 × RIC`, desactivado |
| Decimales en presentación | 3 | 0 a 10 |

El cálculo interno va en doble precisión y sin redondeos intermedios; el redondeo es
exclusivamente de presentación.

La regla de Freedman-Diaconis calcula su rango intercuartílico con el método de cuantil del
convenio, como manda el Anexo A.3. Hasta la versión 0.1.0 del motor lo hacía siempre con el tipo 7:
el cambio altera resultados con el tipo 6, así que el motor pasó a la **1.0.0** (RNF-MAN-05), y un
análisis guardado con la 0.1.0 avisa y ofrece recalcularse (RF-SES-07). Cuando las clases de la regla
no llegan al máximo, se añaden hasta cubrirlo, y la explicación dice cuántas quedan y por qué.

La 1.1.0 añadió la asimetría y la curtosis del Anexo A.7 y las advertencias que faltaban de
RF-CAL-10. La versión vigente del motor es la **1.2.0**: añade las pruebas de normalidad y el gráfico
Q-Q del Anexo A.8 (ERS v1.8). Las dos son incrementos menores porque no alteran el valor de ninguna
medida que ya existía; lo que cambia es lo que se ofrece, no lo que se calcula.

## Licencia

Uso interno de la Universidad del Azuay. Prácticas Preprofesionales II.
