# Calculadora Estadística UDA

Aplicación web de estadística descriptiva, visualización y cálculo del tamaño de muestra para
la Universidad del Azuay.

La propuesta de valor no es calcular estadística: es calcularla de forma **determinista,
gratuita y auditable**. Cada resultado va acompañado de la fórmula empleada, del convenio
aplicado y de la sustitución numérica que conduce a él.

> **Documento rector:** `ERS - Calculadora Estadistica UDA v1.3.docx`. Ante cualquier
> discrepancia entre el código y la especificación, gana la especificación.
> Las reglas de trabajo están en [`CLAUDE.md`](CLAUDE.md).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| F1 | Núcleo de cálculo | ✅ E-01 a E-10 completados, con la escala ordinal |
| F2 | Interfaz de programación y datos | ✅ E-11 a E-16 completados: el Anexo B entero pasa por la interfaz de programación con los valores esperados, el criterio de salida de la fase |
| F3 | Interfaz de usuario | ✅ E-17 a E-21 completados: pantalla de trabajo con sus siete zonas, rejilla de datos editable, selector de variables, panel de convenios, lienzo de resultados y servicio de gráficos |
| F4 | Explicabilidad y salidas | ✅ E-22 a E-24 completados: el panel «¿Cómo se calculó?», la exportación a PDF, XLSX, PNG y SVG, y el tutorial con su glosario y su administración de contenidos |
| F5 | Cuentas, despliegue y entrega | 🟡 E-25 a E-27 completados: sesiones anónimas y cuentas institucionales; el despliegue en contenedores con proxy inverso, TLS y copias cifradas programadas; y la auditoría de seguridad y privacidad de los apartados 4.7.2 y 4.7.3 |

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
cp .env.example .env    # y cambia CE_CLAVE_SESION por un valor propio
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

Los doce endpoints de la Tabla 14 de la ERS están definidos con sus esquemas de entrada y de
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
  impedirían la política de seguridad de contenidos (RF-COM-03).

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
| Escala | Siempre a la vista, en un desplegable bajo el nombre. La inferida lleva la marca «inferida» y sigue a los datos; la declarada no cambia. Declararla ordinal pide ordenar sus categorías, que se proponen en el orden en que aparecen, nunca en el alfabético (RF-IUS-02, RF-TIP-03) |
| Coma decimal | «74,5» se guarda tal como se escribió, y se muestra y se calcula como 74.5 (RF-DAT-05) |
| Celda vacía | Valor ausente, nunca cero. Las filas en blanco del final no son casos (RF-DAT-06) |
| Incompatibles | Fondo, marco y signo, con el motivo al pasar o al enfocar la celda, y anunciadas como inválidas a los lectores de pantalla. Se pueden seguir editando (RF-DAT-07) |
| Ejemplos | Anexo B.1, Anexo B.8 (ordinal) y las 100 medidas de la velocidad de la luz de Michelson del NIST, con una sola acción (RF-DAT-08) |
| Recarga | Cada edición se guarda al instante en el conjunto de la sesión: una recarga no pierde nada (RF-DAT-09) |
| Destructivas | Eliminar una fila o una columna con datos, pegar sobre datos, cargar un ejemplo sobre datos y vaciar la rejilla piden confirmación, con lo que se pierde (RNF-USA-03) |
| Teclado | Una sola parada del tabulador; dentro, las flechas recorren nombres, escalas y celdas, Intro guarda y baja, y Esc deshace lo escrito (RNF-ACC-04) |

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
  cuando llega la respuesta de otra edición. No valida ni calcula nada.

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
| Identificadores | En su grupo, atenuados, con su motivo y sin casilla; una acción los devuelve al análisis |
| Cambios | La zona se vuelve a pintar cuando la rejilla guarda un cambio. Lo elegido que deja de admitirse, por un cambio de escala o de selección, se retira y se anuncia con su motivo (RF-TIP-04) |

- **Una sola fuente.** Qué se admite, y por qué no, lo responde `core/compatibility.py`; el
  selector solo lo cruza con lo elegido. El motivo que se muestra es el mismo que devuelve
  `POST /api/v1/analyses` para esa medida.
- **Sin estado en el servidor.** Cada petición de `/fragmentos/variables` lleva lo elegido, y la
  respuesta es la zona D para esa selección. La rejilla lanza el evento `datos-cambiados` solo
  cuando escribe algo.

### Panel de convenios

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
una de gráficos, las figuras que da `POST /api/v1/charts` para lo mismo (E-21). Lo presentan así:

| Qué | Cómo |
|---|---|
| Descriptivos | Una tabla de medidas por variable, en el orden de la Tabla 16 (RF-CAL-02) |
| Frecuencias | La tabla de frecuencias de cada variable, con su nota de redondeo cuando la hay (RF-FRE-07) |
| Valores | El texto que presenta la interfaz de programación, con los decimales del convenio: el mismo que llevarán las exportaciones (RF-OUT-05). La tarjeta no redondea nada |
| Convenio y recuentos | El convenio aplicado, la versión del motor y, por variable, los valores válidos y omitidos (RF-CAL-05, RF-CAL-09) |
| Lo que no es un número | Cada fila dice por qué: no calculable, no admitida por la escala o fallida, esta con el identificador de la petición. Una medida que falla no tumba la tarjeta (RNF-FIA-03) |
| Explicación | «Cómo se calculó» junto a cada resultado abre su panel (RF-EXP-01). Ver [el panel](#panel-cómo-se-calculó) |
| Cierre | Cada tarjeta se cierra sola; el lienzo lo anuncia y el foco pasa a su título |
| Recálculo | Con un convenio nuevo o con datos nuevos, todas las tarjetas se vuelven a calcular; las que cambian lo dicen, y el lienzo anuncia cuántas (CU-04 6a, RF-TIP-04). Una variable que ya no está en los datos se dice en su tarjeta |
| Progreso | Lo que tarda más de un segundo muestra «Calculando…» junto al botón y en el lienzo; lo que tarda menos no lo enseña (RF-IUS-05) |
| Gráficos | Una figura por variable y gráfico elegido: la especificación que da `POST /api/v1/charts` para lo mismo, que plotly.js dibuja tal cual y sin su barra de herramientas (RF-GRA-06). Con su título y sus casos (RF-GRA-03), una descripción para lectores de pantalla (RF-GRA-09), sus avisos, los datos que dibuja, la tabla de frecuencias o los valores de la caja (RF-GRA-04, RF-GRA-05), y su explicación (E-21) |
| Título, ejes y «Otros» | «Título y ejes» cambia los rótulos de una figura, y un pastel de más de 8 sectores ofrece reunir los menores en «Otros». Lo escribe el servidor en la especificación, se guarda en la receta y se conserva al recalcular; el foco vuelve a la figura (RF-GRA-07, CU-06 3b). Un campo vacío vuelve al rótulo automático |
| Lo que no se dibuja | Un gráfico que la escala ya no admite, o sin valores que representar, dice por qué en su lugar, sin impedir los demás (RF-GRA-02, CU-06 E1) |

- **Sin estado en el servidor.** Cada tarjeta lleva su receta, lo que se pidió, en la pantalla, y
  vuelve con cada petición del lienzo (`/fragmentos/tarjetas`). Las peticiones del lienzo van en
  una sola cola, así que un recálculo nunca pisa una tarjeta recién añadida.
- **Recargar vacía el lienzo.** Los datos siguen (RF-DAT-09) y los análisis quedan registrados,
  pero las tarjetas no se guardan: guardar un análisis con nombre es de las cuentas (E-25).
- **El JavaScript justo.** El panel de explicación es un `popover` nativo: se cierra con su
  botón, con Esc o fuera de él, y devuelve el foco a su acceso. Los gráficos los dibuja
  [`app/static/js/graficos.js`](app/static/js/graficos.js): pide plotly.js con el primer gráfico
  y le entrega la especificación del servidor; no calcula ni retoca nada.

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
| El resultado | El mismo texto que muestra la tarjeta |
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
navegador y buscando cada uno en el PDF y en el libro.

| Formato | Qué lleva |
|---|---|
| PDF | Portada con la fecha y la hora, la versión del motor, los análisis y el identificador de la exportación; el resumen de los datos de origen y los convenios aplicados; una sección por tarjeta con sus tablas y sus gráficos ya dibujados, y las explicaciones si se piden (RF-OUT-01, RF-EXP-07) |
| XLSX | Una hoja de datos, una de estadísticos con el valor presentado y el exacto, una por cada tabla de frecuencias y una de metadatos (RF-OUT-02) |
| PNG y SVG | Un gráfico cada una, de la misma especificación de figura que dibuja la pantalla: el PNG a 300 ppp (RF-OUT-03) |

Tres decisiones que conviene conocer:

- **El identificador de la exportación** se deriva de su contenido, como el de un análisis
  (RF-API-04): dos exportaciones de lo mismo se nombran igual. Va en el documento, en el nombre
  del archivo y dentro de cada imagen, junto con la fecha y la versión del motor (RF-OUT-04).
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
`form` de HTML desde sus propias zonas. Se abre en otra pestaña, así que un fallo se explica allí
y el lienzo queda intacto.

### Tutorial, glosario y administración de contenidos

Las tres piezas de la Tabla 20, sin convertirlas en un documento largo:

| Pieza | Dónde |
|---|---|
| Recorrido guiado | Un panel fijo con un paso cada vez, superpuesto a la pantalla real: señala con un contorno la zona de la que habla y deja seguir trabajando. Cubre las cinco etapas de RF-TUT-01 y empieza cargando el ejemplo del Anexo B.1, con la misma acción de la rejilla y solo si no hay datos que pisar |
| Ayuda contextual | Es el panel «¿Cómo se calculó?» del E-22. No se duplica |
| Glosario | Página propia en `/glosario`, buscable sin tildes ni mayúsculas, que la cabecera abre en otra pestaña para no perder el trabajo (RF-TUT-06) |

Dónde va el recorrido lo recuerda el navegador, en una cookie con el paso actual: se interrumpe
recargando, se reanuda donde estaba y, una vez terminado o descartado, no vuelve a ofrecerse solo
(RF-TUT-02). No es un dato del usuario ni se guarda en la base.

**El glosario no transcribe sus ejemplos.** El Anexo D da el término y su definición; la fórmula
y el ejemplo numérico que pide RF-TUT-04 los escribe el motor sobre el Anexo B.1 al sembrar el
contenido, igual que el catálogo obtiene del motor su fórmula. Un ejemplo copiado a mano es un
ejemplo que puede dejar de ser cierto sin que nadie se entere. Dieciocho de los treinta y un
términos nombran un cálculo y lo llevan; los demás —«Contenedor», «OpenAPI», «Trazabilidad»— no
tienen fórmula ni ejemplo que dar, que es lo que significa el «cuando proceda» del requisito.

El contenido del recorrido y del glosario vive en `contenido_tutorial` y lo edita el
administrador en `/admin`, con la misma política que el catálogo: el volcado inserta lo que falta,
actualiza lo que nadie ha tocado y **nunca pisa una edición**. Cada cambio sube la versión de la
entrada y deja una línea en el registro de auditoría: quién, qué y cuándo (Tabla 22). Desde esas
pantallas no se ve ni un dato ni un análisis de ningún usuario, y su módulo ni siquiera conoce los
repositorios que los guardan (RF-SES-10); hay una prueba de cada cosa.

> La puerta de `/admin` es **provisional**: una clave del entorno (`CE_CLAVE_ADMIN`) y una sesión
> firmada de ocho horas, mientras el E-25 no traiga las cuentas institucionales y su rol de
> administrador (RF-SES-04, RF-SES-11). Lo demás ya es definitivo: la cuenta a la que se atribuyen
> los cambios existe en `usuarios` desde el primer acceso, con el correo de `CE_ADMIN_CORREO`.

### Sesiones y cuentas

El principio rector es PR-4: **el uso completo funciona sin registro** (RF-SES-01). La cuenta es
una comodidad para conservar el trabajo, nunca una barrera, y si no hay servicio de correo no
existe siquiera: el registro se desactiva por configuración y la aplicación sigue en modo
anónimo, sin que se resienta ningún requisito de prioridad A (SUP-2).

| | Sesión anónima | Cuenta institucional |
|---|---|---|
| Quién es | Un testigo aleatorio de 256 bits; la base guarda su HMAC, nunca el testigo | Un correo `@uazuay.edu.ec` verificado y la fecha de alta. Nada más (RF-SES-09) |
| Cómo se entra | Sola, con la primera respuesta | Pidiendo un enlace de un solo uso, que caduca en 30 minutos. No hay contraseña |
| Qué dura | 24 horas desde la última modificación, por el índice TTL (RF-SES-02) | Hasta que su dueño lo borre |

Las dos cookies llevan el prefijo **`__Host-`**, con `Secure`, `HttpOnly`, `SameSite=Lax` y
`Path=/` (RNF-SEG-05). El prefijo obliga al navegador a rechazarlas si no cumplen eso y si llevan
dominio: otro subdominio de la universidad no puede fijar la sesión de nadie. Los navegadores
admiten `Secure` también en `localhost`, así que no estorba en desarrollo; las pruebas hablan
HTTPS, como el despliegue (RF-COM-01).

**Entrar no pierde el trabajo en curso**: lo que tuviera la sesión anónima pasa a la cuenta y
deja de caducar. Guardar un análisis le pone un nombre y lo hace encontrable en «Mi cuenta»
(RF-SES-05). Al recuperarlo **no se recalcula**: se presenta la instantánea que se guardó, con
los convenios de entonces (RF-SES-06). Si la versión del motor ha cambiado, se advierte y se
ofrece recalcular con la vigente, y se enseñan los dos resultados (RF-SES-07, CU-11 5b); si el
conjunto ya no está, se dice y no se ofrece el recálculo (CU-11 E1).

**Borrarlo todo son tres acciones** desde la pantalla principal y no se pide ninguna explicación
(RF-SES-08): «Mi cuenta», «Eliminar mi cuenta y todos mis datos» y confirmar. Se borran la
cuenta, sus conjuntos con sus bloques y sus análisis con sus instantáneas; lo único que queda es
la auditoría de contenidos, que nunca habla de los usuarios.

### Seguridad y privacidad

La auditoría del E-27 recorre los catorce requisitos de los apartados 4.7.2 y 4.7.3 de la ERS.
Lo que se ve desde la pantalla:

- **Aviso de privacidad** en `/privacidad`, enlazado desde la cabecera (RNF-PRI-03): qué se
  conserva, cuánto tiempo —con el plazo que aplica de verdad la instalación— y con qué finalidad.
- **Descargar mis datos** en `/cuenta/datos` (RNF-PRI-04): un JSON con todo lo que el sistema
  guarda de quien lo pide, con cuenta o sin ella: el correo y la fecha de alta, cada conjunto con
  sus filas tal como se escribieron y cada análisis guardado con sus resultados. La ruta no admite
  decir de quién: son los datos de quien pide.

Y lo que no se ve:

- Nada con datos del usuario se guarda en el navegador: toda respuesta salvo las de `/static`
  lleva `Cache-Control: no-store`, para que en una sala de cómputo «atrás» no enseñe lo de otro.
- El enlace de acceso solo abre la sesión en el navegador que lo pidió. Abierto en otro, ni entra
  ni se gasta: quien mande su propio enlace a otra persona no la mete en su cuenta ni se lleva el
  trabajo que tenga abierto. Al entrar, el testigo de sesión se renueva.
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
  del motor, y caduca con su conjunto.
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
salida de la Fase 2. La asimetría y la curtosis de la Tabla 36 son de prioridad C y el motor
no las implementa: pedirlas se rechaza como medida inexistente.

## Importación de archivos

En la pantalla, «Importar archivo» (zona de datos) abre el selector de archivos y enseña la vista
previa en el panel de la rejilla: las 20 primeras filas, la escala de cada columna y sus valores
ausentes y no interpretables. Desde ella se corrigen el delimitador, la codificación, el
encabezado, el separador decimal, la hoja de un libro y la escala de cada variable (con el orden
de las ordinales); cada corrección vuelve a leer el archivo, que el servidor no guarda. «Importar»
crea el conjunto y lo carga en la rejilla, en lugar del que hubiera: la vista previa lo avisa
antes. Es el mismo servicio que la interfaz de programación (CU-02).

`POST /api/v1/datasets/import` hace lo mismo sin pantalla: devuelve la vista previa y no crea nada.
Crear el conjunto exige volver a enviarlo con `confirmar`: entonces responde 201 con el conjunto
creado y su dirección en la cabecera `Location`. Las escalas corregidas viajan en `escalas`, en
JSON: `[{"nombre": "Satisfacción", "escala": "ordinal", "categorias": ["Baja", "Media", "Alta"]}]`.

| Punto | Cómo se resuelve |
|---|---|
| Codificación | UTF-8, UTF-8 con BOM o Windows-1252. Un UTF-8 con algún byte dañado sigue siendo UTF-8, y ese valor se cuenta como no interpretable |
| Delimitador | Coma, punto y coma o tabulador: gana el que da a más filas la misma anchura |
| Separador decimal | Se decide con la columna completa, nunca valor a valor. Si sigue siendo ambiguo («1,550»), la vista previa pide confirmación en lugar de decidir |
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
| `usuarios` | Correo institucional, verificación, rol y fecha de alta. Por ahora solo el administrador de contenidos (E-24); las cuentas de usuario llegan con el E-25 | `correo`, único |
| `auditoria` | Quién cambió qué contenido administrativo y cuándo | `cuando` |

- **Caducidad.** Un conjunto anónimo caduca a las 24 horas de su última modificación
  (`CE_HORAS_CADUCIDAD_SESION`). El índice TTL de `conjuntos_datos`, con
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
| `cobertura` | Pruebas con medición de cobertura, incluidas las de MongoDB: también necesita Docker |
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

Necesita **R 4 o posterior**, porque el apartado 7.3.2 exige dos referencias independientes. La
batería busca `Rscript` en la variable de entorno `RSCRIPT`, en el `PATH` y, en Windows, en la
instalación por defecto. Sin R, el nivel 2 falla en lugar de omitirse.

## Rendimiento

[`informes/rendimiento.md`](informes/rendimiento.md) recoge la medida del criterio de aceptación 6:
cómo se mide, en qué entorno, los resultados antes y después, lo que se cambió para cumplir y los
riesgos que quedan. Con 20 usuarios en sesión sobre los límites de la Tabla 25, las ocho operaciones
de la Tabla 21 cumplen su objetivo; en el peor caso, con los 20 a la vez en la misma operación, nada
se cae ni se queda sin memoria.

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
y la [hoja de registro](informes/prueba-usuarios/hoja-de-registro.md).

## Conformidad con la especificación

[`informes/conformidad.md`](informes/conformidad.md) recoge la revisión E-28: los 113 requisitos de
prioridad A del apartado 4, uno por uno, con su veredicto, la prueba o la inspección que lo sostiene
y lo que falta. También lista las decisiones que la ERS deja abiertas, lo implementado de más y el
estado de los requisitos B y C.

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

## Licencia

Uso interno de la Universidad del Azuay. Prácticas Preprofesionales II.
