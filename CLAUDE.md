# Calculadora Estadística UDA — contexto del proyecto

> Este archivo se coloca en la raíz del repositorio. Claude Code lo carga en cada sesión,
> así que no hay que repetir nada de lo que aquí figura en los prompts específicos.

## Qué estamos construyendo

Una aplicación web que calcula estadística descriptiva, genera gráficos y determina el tamaño
de muestra necesario para un estudio. Sus usuarios son el personal administrativo, el
estudiantado y el profesorado de la Universidad del Azuay.

**La propuesta de valor no es calcular estadística: es calcularla de forma determinista,
gratuita y auditable.** Existen alternativas —Excel, calculadoras web de pago, IA generativa— y
todas fallan en lo mismo: el usuario no puede saber con qué método se obtuvo el número que
tiene delante. Cada decisión de diseño se juzga contra ese criterio.

## Documento rector

`ERS - Calculadora Estadistica UDA v1.8.docx` es la fuente única de verdad. Ante cualquier
discrepancia entre el código y la especificación, **gana la especificación**. Si crees que la
especificación está equivocada, dilo y espera respuesta; no la corrijas por tu cuenta.

Apartados que conviene tener a mano:

| Necesitas… | Mira… |
|---|---|
| La fórmula exacta de una medida | Anexo A |
| El valor que debe devolver una prueba | Anexo B |
| Qué medidas y gráficos admite cada escala | Tablas 16 y 18 |
| Los convenios de cálculo y sus valores por defecto | Tabla 17 |
| El contrato de la interfaz de programación | Tabla 14 |
| Las colecciones de la base de datos | Tabla 22 |
| Los criterios de aceptación | Apartado 7.4 |

## Reglas invariables

Estas seis reglas no se negocian y no admiten excepción por conveniencia:

1. **Determinismo.** Mismos datos y mismas opciones ⇒ mismo resultado, siempre. Sin
   aleatoriedad, sin dependencia del orden de llegada, sin cálculo en el navegador.
2. **Transparencia del método.** Ningún resultado se devuelve sin su fórmula, su convenio y su
   sustitución numérica. La explicación forma parte de la estructura del resultado, no se añade
   después.
3. **Corrección por construcción.** Antes que permitir una operación sin sentido y advertir,
   no ofrecerla. Si una variable es nominal, la media no se ofrece.
4. **Mínima fricción.** El uso completo funciona sin registro. La cuenta es una comodidad, nunca
   una barrera.
5. **Los datos son del usuario.** Se conserva lo mínimo, el mínimo tiempo. La sesión anónima
   caduca a las 24 horas.
6. **Núcleo aislado.** `core/` es una biblioteca pura: sin red, sin base de datos, sin estado y
   sin dependencias del marco web. Hay una prueba que lo verifica; no la desactives.

## Convenios de cálculo

Son la causa de que dos herramientas correctas den cifras distintas. Están fijados:

| Convenio | Valor por defecto | Alternativa |
|---|---|---|
| Base de varianza y desviación | Muestral, `n − 1` | Poblacional, `n` |
| Método de cuantil | Hyndman-Fan tipo 7 | Tipo 6 |
| Intervalos del histograma | Regla `2^k ≥ n` | Freedman-Diaconis, manual |
| Valores atípicos | `1.5 × RIC` | `3 × RIC`, desactivado |
| Decimales en presentación | 3 | 0 a 10 |
| Separador decimal | Punto | — (se aceptan ambos en la entrada) |

El cálculo interno va siempre en doble precisión y **sin redondeos intermedios**. El redondeo
es exclusivamente de presentación.

En escala **ordinal** no hay convenio que elegir: los cuantiles usan siempre el tipo 1, que no
interpola (la primera categoría cuya frecuencia relativa acumulada alcanza `p`), y el diagrama de
caja se dibuja sin vallados ni atípicos, porque ambos exigen restar categorías. Anexos A.3 y A.5;
valores esperados en el Anexo B.8.

## Pila tecnológica

Impuesta por el solicitante, no está a discusión: **Python 3.12 · FastAPI · MongoDB · Docker**.

Decidido en la especificación: capa de presentación con **Jinja2 + HTMX**, sin proceso de
compilación de JavaScript y sin marco de frontend. Gráficos con **Plotly** para la
especificación de figura y **Kaleido** para la representación en imagen. Cálculo con **NumPy** y
**SciPy**.

Las versiones se fijan de forma exacta. Cambiar la versión de una biblioteca numérica obliga a
reejecutar la batería de validación completa.

## Estructura del repositorio

```
calculadora-estadistica-uda/
├─ CLAUDE.md
├─ pyproject.toml
├─ .env.example
├─ docker-compose.yml
├─ Dockerfile
├─ nginx/
├─ core/                    ← biblioteca pura, sin dependencias web ni de BD
│  ├─ models.py             ← Dataset, Variable, CalcOptions, Result, Explanation
│  ├─ descriptive.py        ← media, mediana, moda, varianza, desviación…
│  ├─ position.py           ← cuantiles, cuartiles, RIC, percentiles
│  ├─ frequency.py          ← tabla de frecuencias e intervalos
│  ├─ boxplot.py            ← vallados, bigotes, atípicos
│  ├─ sampling.py           ← tamaño de muestra y cálculo inverso
│  ├─ compatibility.py      ← matriz escala × medida y escala × gráfico
│  ├─ catalog.py            ← definiciones, fórmulas y referencias
│  ├─ explain.py            ← construcción de resultados explicados, común a todo el núcleo
│  └─ version.py            ← ENGINE_VERSION
├─ app/
│  ├─ main.py
│  ├─ api/                  ← rutas, capas finas sobre core
│  ├─ schemas/              ← modelos de petición y respuesta
│  ├─ repositories/         ← único punto de acceso a MongoDB
│  ├─ services/             ← importación, gráficos, exportación
│  ├─ templates/            ← Jinja2
│  └─ static/
└─ tests/
   ├─ unit/
   ├─ integration/
   ├─ property/
   └─ validation/           ← NIST StRD y Anexo B
```

## Convenciones de código

- **Identificadores en inglés**, en `snake_case` para funciones y variables y `PascalCase` para
  clases. Los nombres de dominio de la especificación están en español; la correspondencia es:

  | Especificación | Código |
  |---|---|
  | ConjuntoDeDatos | `Dataset` |
  | Variable | `Variable` |
  | Análisis | `Analysis` |
  | OpcionesDeCálculo | `CalcOptions` |
  | Resultado | `Result` |
  | TablaDeFrecuencias | `FrequencyTable` |
  | Gráfico | `Chart` |
  | CálculoDeMuestra | `SampleSizeCalculation` |
  | PruebaDeNormalidad | `NormalityTest` |

- **Textos de cara al usuario en español**, externalizados en archivos de recursos. Nunca
  incrustados en plantillas ni en el código.
- Anotaciones de tipo en toda función pública. La cadena de documentación de cada función de
  cálculo incluye la referencia bibliográfica de la fórmula que implementa.
- Versionado semántico del motor. **Cualquier cambio que altere un resultado incrementa la
  versión mayor.**

## Cómo se verifica

```bash
make probar       # pruebas unitarias y de integración
make validar      # batería numérica: NIST StRD + Anexo B + propiedades
make cobertura    # exige ≥ 90 % en core/, ≥ 70 % en el resto
make revisar      # formato y análisis estático
```

Antes de dar por terminada cualquier tarea: ejecuta las pruebas y **muéstrame la salida real**.
No afirmes que algo funciona sin haberlo ejecutado.

## Prohibiciones explícitas

Cada una de estas responde a un fallo concreto que ya se ha previsto:

- ❌ Calcular la varianza como `Σx² − (Σx)²/n`. Usa la doble pasada corregida del Anexo A.2:
  sumas con `math.fsum` y corrección del error de redondeo de la media. Tampoco Welford: su
  resultado depende del orden de los datos.
- ❌ Redondear en cálculos intermedios.
- ❌ Devolver el primer valor cuando no hay moda. Si todas las frecuencias valen 1, no hay moda.
- ❌ Tratar una celda vacía como cero.
- ❌ Calcular estadística en el navegador.
- ❌ Importar `fastapi`, `motor`, `pymongo` o `jinja2` desde `core/`.
- ❌ Duplicar la matriz de compatibilidad. Vive en `core/compatibility.py` y solo ahí.
- ❌ Relajar la tolerancia de una prueba para que pase.
- ❌ Cambiar un valor esperado del Anexo B sin decirlo y justificarlo.
- ❌ Registrar datos del usuario en los logs.
- ❌ Añadir servicios externos de analítica o telemetría.
- ❌ Ampliar el alcance por iniciativa propia. Lo excluido está en el apartado 1.2.3 de la
  especificación y está excluido a propósito.

## Cómo trabajamos

- Una tarea por sesión. Los prompts de `PROMPTS.md` están pensados para eso.
- En el núcleo de cálculo, **primero la prueba**: escribe la prueba con el valor esperado del
  Anexo B, compruébala fallando, y solo entonces implementa.
- Al terminar una tarea, dime qué has hecho, qué has ejecutado y qué ha salido. Si algo no
  funciona, dilo; un informe honesto de lo pendiente vale más que un cierre en falso.
