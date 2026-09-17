# Decisiones tras la revisión E-28

Calculadora Estadística UDA · 16 de septiembre de 2026 · ERS v1.3

La revisión de conformidad ([`conformidad.md`](conformidad.md)) dejó 16 cuestiones en las que la ERS
es ambigua, se contradice o admite más de una lectura. El 16 de septiembre de 2026 se decidió
corregir todo lo pendiente y resolver esas cuestiones con el criterio que se propuso. Ese criterio
se recoge aquí. Cada decisión dice qué se hace y por qué. Las que piden cambiar el texto de la ERS
están, además, en la lista de erratas del final.

Regla general: **gana la ERS**. Cuando su letra es clara, se sigue aunque cambie un comportamiento
ya probado. Cuando no lo es, se elige la lectura más cercana a sus principios, sobre todo PR-2
(transparencia) y PR-5 (los datos son del usuario).

## Las 16 decisiones

### 1. Separador decimal: se pregunta por cada columna (RF-IMP-05, CU-02 4a)

«Si la ambigüedad persiste, deberá solicitar confirmación al usuario en lugar de decidir por su
cuenta.» Una columna se decide solo con sus propios valores. Si sigue siendo ambigua, se pregunta
por ella, aunque otra columna del archivo muestre la convención. La respuesta es por columna.
Sigue siendo posible fijar el separador de todo el archivo de una vez.

### 2. Conjuntos de 100 000 × 50 (RNF-REN-02)

El sistema los acepta por la importación de archivos, desde la pantalla y desde
`POST /api/v1/datasets/import`: medido en 948 ms la vista previa y 3,8 s la confirmación. En JSON,
por `POST /api/v1/datasets`, rige el límite general de 10 MB del envío. Un conjunto en JSON ocupa
en memoria unas 45 veces lo que pesa, y 24 MB no caben en la memoria de la Tabla 25. La negativa
dice el límite y el tamaño, y además cómo cargar un conjunto grande: importándolo como archivo.

### 3. «20 usuarios concurrentes» (RNF-REN-01)

Se mide con 20 usuarios en sesión, con pausas de 5 a 15 s entre operaciones. El caso de los 20
lanzando la misma operación a la vez es la prueba de robustez: no caerse ni agotar la memoria.
Ver [`rendimiento.md`](rendimiento.md). La ERS debería decirlo (errata E-3).

### 4. Testigo de las sesiones de cuenta y de administración (RNF-SEG-05)

«Un testigo aleatorio de al menos 128 bits de entropía.» Las cookies de cuenta y de administración
llevan, además de su firma, un valor aleatorio de 256 bits generado al abrir la sesión. La revocación
por generación del E-27 sigue igual. Al arrancar se rechazan las claves débiles o de ejemplo en
`CE_CLAVE_SESION`, `CE_CLAVE_ADMIN` y `CE_CLAVE_COPIAS`: las de `.env.example`, las que no llegan
a 32 caracteres o las que repiten casi siempre el mismo carácter.

### 5. Tabla 41, fila 4, frente a la Tabla 18

La Tabla 18 admite el gráfico de líneas en escala métrica u ordinal; la fila 4 de la Tabla 41 dice
«exige escala métrica». El código sigue la Tabla 18, que es la que define la compatibilidad. Se
corrige la Tabla 41 (errata E-5).

### 6. Anexos A.3 y A.4

- **Freedman-Diaconis** usa el método de cuantil del convenio vigente, como manda A.3; hoy usa
  siempre el tipo 7. Es un cambio que altera resultados (solo con el tipo 6): la versión del motor
  pasa a la **1.0.0** y se repite la batería de validación.
- **Clases que no cubren el máximo.** Con k fijado por la regla, puede quedar fuera la última
  observación. Se mantiene lo que hace el código, añadir clases hasta cubrirla, que respeta la
  promesa de A.4 de que ninguna observación queda fuera. La explicación dirá el número de clases
  final y por qué se amplió.
- **Tolerancia de 10⁻¹² en ⌈i₀/u⌉.** Se mantiene: evita que el ruido de coma flotante añada una
  unidad a la amplitud. Se documenta en A.4 (errata E-6).
- **Tipo 6 con h fuera de [1, n].** Se mantiene el recorte a [1, n], como NumPy con `weibull`, y se
  documenta (errata E-6).

### 7. Gráfico sin valores suficientes (CU-06 E1)

«El sistema lo indica y no genera la tarjeta.» Se sigue la letra: no se añade una tarjeta sin
gráfico. La zona D dice por qué, como con cualquier otra petición que no se puede atender.

### 8. Escalas y fórmula en `catalogo_estadisticos` (Tabla 22)

La matriz de compatibilidad tiene una sola fuente, `core/compatibility.py`, y las fórmulas viven en
el núcleo. `GET /api/v1/catalog` las sirve desde ahí. La colección guarda lo editable: nombre,
definición y referencia. Guardar una copia en MongoDB crearía una segunda fuente que podría
desviarse. Se ajusta la Tabla 22 (errata E-8).

### 9. Interpretaciones de datos que se mantienen

- **RF-DAT-05, «normalizando internamente al punto».** Se guarda lo escrito («74,5») y el valor
  interno con el que se calcula es 74.5. Así se respeta lo que escribió el usuario y nunca se
  calcula con coma.
- **RF-TIP-02 con columnas mixtas.** 23 números y un «N/A» dan una variable de texto, porque la
  regla 1 exige que todos los valores sean numéricos. Con más de 15 valores distintos es
  identificador. El usuario la declara métrica y el «N/A» queda señalado como incompatible
  (RF-DAT-07).

### 10. Alcance del glosario (RF-TUT-03)

«Todos los términos estadísticos que aparecen en la interfaz.» El glosario incluye los términos del
Anexo D y todos los que muestra la pantalla: medidas, gráficos, convenios, muestreo y explicación.
Una prueba cruza las etiquetas de la interfaz con las entradas del glosario. Las entradas nuevas
llevan definición, fórmula cuando procede, ejemplo numérico y referencia (RF-TUT-04).

### 11. Identificador en las exportaciones de gráficos (RF-OUT-04)

Un gráfico no se registra como análisis: `POST /api/v1/charts` no modifica nada (RF-API-04). Su
«identificador del análisis» es una huella del contenido, calculada como la de los análisis:
conjunto y su versión, variables, tipo de gráfico, opciones y versión del motor. La misma petición da
siempre el mismo identificador, que es lo que permite rastrearla.

### 12. Administración con doble factor (RF-SES-11, ASVS 4.0 V4.3.1)

Para entrar en `/admin` hacen falta dos factores:

1. una sesión de cuenta institucional, abierta con el enlace de un solo uso enviado al correo
   (posesión del buzón), cuyo correo figure en `CE_ADMIN_CORREO` (lista separada por comas) y que
   por eso tenga el rol «administrador» de la Tabla 22;
2. la clave de administración (conocimiento).

La sesión de administración queda ligada a esa cuenta, y la auditoría registra su correo: el
«quién» de la Tabla 22 identifica a una persona. Sin registro de cuentas activo no hay acceso de
administración, y la página lo explica.

### 13. «La interfaz de usuario es un cliente más» (apartado 4.1.2)

La pantalla usa rutas propias (`/fragmentos/…`) que llaman a los mismos servicios que la interfaz de
programación. Lo que exige la frase siguiente de la ERS, que no exista una ruta de cálculo
privilegiada, se cumple: todo cálculo de la pantalla es el de un servicio de la API. Se precisa en
4.1.2 (errata E-13).

### 14. Criterio de cierre de los intervalos (RF-FRE-05)

«El criterio deberá indicarse junto a la tabla.» Toda tabla por intervalos lleva una nota explícita
en la tarjeta, el PDF y el XLSX: cada clase incluye su límite inferior y excluye el superior, salvo
la última, que incluye ambos.

### 15. No interpretables «tras la importación» (RF-IMP-09)

Se informan en la vista previa (CU-02, paso 6) y, en la pantalla, también al importar. En la
interfaz de programación, la vista previa es la respuesta que los informa. Tras confirmar, las
celdas ilegibles quedan como ausentes y se cuentan en `nOmitido`.

### 16. Lo que se conserva de una cuenta (PR-5, RNF-PRI-03, RNF-PRI-04)

«El sistema conserva el mínimo imprescindible durante el mínimo tiempo necesario.» Una cuenta
conserva **lo que se guarda**: los análisis guardados con nombre (CU-11) y una copia de los datos
con que se calculó cada uno, hasta que el usuario los borra.

- **La copia** (precisión de la fase de corrección). CU-11 pide almacenar el conjunto y
  restaurarlo «tal como se guardaron». El conjunto de la rejilla se sigue editando, vaciando y
  sustituyendo: vaciarlo, cargar un ejemplo o importar otro archivo borraba con él los análisis
  guardados, y editarlo cambiaba los datos con los que se recalculaban. Por eso guardar conserva
  una copia de los datos del análisis, que la rejilla no toca; «Abrir» la lleva a la rejilla como
  un conjunto de trabajo nuevo; dos análisis guardados con los mismos datos comparten copia; y al
  borrar el último, la copia se borra. Si los datos han cambiado desde el cálculo y la tarjeta aún
  no se ha recalculado, no se guarda: esos datos ya no existen.
- Lo demás caduca como en una sesión anónima, a las 24 horas de su última modificación: el
  conjunto de la rejilla, también después de guardar, y los análisis calculados y no guardados.
- Al entrar, el trabajo anónimo pasa a la cuenta con su caducidad; no se vuelve permanente.
- El aviso de privacidad dice exactamente eso.
- La descarga de datos (portabilidad) incluye todo lo que se conserva en ese momento, guardado o no.

## Las salvedades de la matriz ASVS

La matriz de ASVS 4.0.3 de nivel 1 ([`asvs-nivel-1.md`](asvs-nivel-1.md)) dejó dos salvedades por
decidir. Se decidieron el mismo día, con el mismo criterio.

### S-1. El correo como único autenticador de una cuenta (V2.2.2)

Se acepta, con las medidas que limitan su riesgo, como admite V2.2.2: enlace de 256 bits, de un
solo uso, que caduca a los 10 minutos, solo vale en el navegador que lo pidió y no se puede pedir
más de una vez por minuto para la misma dirección. Se añade que el formulario y el correo lo
digan. La administración, que es lo delicado, pide además la clave (decisión 12). Cambiar la
autenticación de las cuentas sería ampliar el alcance (errata E-17).

### S-2. Lo que viaja en la dirección (V8.3.1)

- El testigo del enlace de acceso va en el fragmento (`#testigo=…`), que el navegador no envía, y
  la página lo manda en el cuerpo de un `POST`.
- Los dos fragmentos de la zona D que llevan nombres de variables en la consulta
  (`/fragmentos/variables` y `/fragmentos/variables/motivo`) pasan a `POST`.
- `PATCH /api/v1/datasets/{id}/variables/{nombre}` se queda: el nombre va en la ruta, no en la
  consulta, y la ruta la fija la Tabla 14.

## Erratas y precisiones propuestas para la ERS

| Nº | Apartado | Propuesta |
|---|---|---|
| E-1 | RF-IMP-05 | Precisar que la confirmación es por columna. |
| E-2 | RNF-REN-02 | Precisar que los conjuntos de ese tamaño se aceptan por importación de archivos, y que el envío en JSON tiene un límite de 10 MB. |
| E-3 | RNF-REN-01 | Definir el modelo de carga: 20 usuarios en sesión con pausas de 5 a 15 s; el peor caso es una prueba de robustez. |
| E-5 | Tabla 41, fila 4 | «Exige escala métrica u ordinal», como la Tabla 18. |
| E-6 | Anexos A.3 y A.4 | Añadir la tolerancia de 10⁻¹² en ⌈i₀/u⌉; la ampliación de clases hasta cubrir el máximo, que debe constar en la explicación; y el recorte de h a [1, n] en el tipo 6. |
| E-8 | Tabla 22 | `catalogo_estadisticos` guarda el contenido editable (nombre, definición, referencia). Las escalas admitidas y la fórmula se sirven desde el núcleo. |
| E-9 | RF-DAT-05, RF-TIP-02 | Precisar que se guarda lo escrito y se calcula con el valor normalizado, y cómo se tratan las columnas mixtas. |
| E-11 | RF-OUT-04 | El identificador de un gráfico es la huella de su contenido. |
| E-12 | RF-SES-11 | La administración exige cuenta institucional con rol y clave de administración. |
| E-13 | 4.1.2 | «La interfaz de usuario usa los mismos servicios que la interfaz de programación; no existe una ruta de cálculo privilegiada.» |
| E-16 | RNF-PRI-03, CU-11 | Lo que se conserva de una cuenta sin guardar caduca a las 24 horas; guardar un análisis conserva una copia de los datos con que se calculó. |
| E-17 | RF-SES-04, RNF-SEG-01 | Anotar que el correo institucional es el único autenticador de una cuenta, aceptado por ASVS 4.0.3 V2.2.2 con las medidas que limitan su riesgo: un solo uso, 10 minutos, solo en el navegador que lo pidió y el testigo fuera de la dirección. |
