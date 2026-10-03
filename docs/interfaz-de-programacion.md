# Documentación de la interfaz de programación

Calculadora Estadística UDA · motor 1.2.0 · ERS v1.8, apartados 4.1.2 y 4.8, RF-API-01

**La documentación la genera y la publica el propio sistema** (RF-API-01). No hay un documento aparte
que mantener a mano: la especificación OpenAPI 3.1 sale del código de las rutas y de sus esquemas, y
con ella se sirve una documentación navegable. Esta página dice dónde está y cómo se usa.

## 1. Dónde está

| Dirección | Qué es |
|---|---|
| `/api/v1/docs` | Documentación navegable (Swagger UI 5.32.15, servida por la propia aplicación: no carga nada de terceros ni envía la especificación a ningún validador externo). Cada operación se puede probar con «Try it out» |
| `/api/v1/openapi.json` | La especificación OpenAPI 3.1, legible por cualquier herramienta |
| [`contratos/openapi-v1.json`](../contratos/openapi-v1.json) | La misma especificación, revisada y versionada en el repositorio |

Una prueba compara la especificación que publica la aplicación con la del repositorio: ningún cambio
del contrato pasa sin verse. Tras un cambio deliberado, se revisa la diferencia y se regenera con
`python tasks.py contrato`.

## 2. Qué contiene

Las trece operaciones de la Tabla 14, en ocho etiquetas: desde la ERS v1.8, también la prueba de normalidad. Cada una trae sus esquemas de entrada y de
salida, sus respuestas de error y **ejemplos calculados por el propio motor sobre el Anexo B**, listos
para ejecutar desde la documentación navegable:

| Etiqueta | Operaciones |
|---|---|
| Conjuntos de datos | `POST /api/v1/datasets` · `POST /api/v1/datasets/import` · `GET /api/v1/datasets/{id}` · `DELETE /api/v1/datasets/{id}` · `PATCH /api/v1/datasets/{id}/variables/{nombre}` |
| Análisis | `POST /api/v1/analyses` · `GET /api/v1/analyses/{id}` |
| Gráficos | `POST /api/v1/charts` |
| Normalidad | `POST /api/v1/normality`: Anderson-Darling, Kolmogórov-Smirnov y Shapiro-Wilk por variable, con el valor p, la conclusión con α = 0.05 y los puntos del gráfico Q-Q |
| Muestreo | `POST /api/v1/sample-size` |
| Exportación | `POST /api/v1/exports/{formato}`, con `formato` = `pdf`, `xlsx`, `png` o `svg` |
| Catálogo | `GET /api/v1/catalog` |
| Estado | `GET /api/v1/health` |

## 3. Lo que conviene saber para usarla

- **Sin registro** (RF-SES-01). Las operaciones con datos abren una sesión anónima en su primera
  respuesta correcta, con la cookie `__Host-ce_sesion` (HttpOnly, Secure, SameSite=Lax). Un cliente que
  la devuelva encuentra después sus conjuntos y sus análisis, y solo los suyos (RF-SES-10). Lo que no se
  guarda caduca a las 24 horas de su última modificación. El cálculo del tamaño de muestra y el
  catálogo no necesitan sesión.
- **Nombres del dominio de la ERS**, en español: `conjuntoId`, `nValido`, `motorVersion`…
- **Determinismo** (RF-API-04). Mismos datos y mismas opciones dan siempre la misma respuesta. El
  identificador de un análisis es la huella de la petición, del estado del conjunto, de la versión del
  motor y de su propietario.
- **Explicación dentro del resultado** (RF-EXP-02). Cada medida lleva su bloque `explicacion`, con la
  definición (`definicion`), la fórmula (`formulaLatex`), el convenio aplicado (`convenio`), la
  sustitución numérica (`sustitucion`), la referencia (`referencia`), lo que cambiaría con el convenio
  alternativo (`alternativa`) y la ordenación de los datos (`ordenacion`).
- **Versión del motor** en cada resultado (`motorVersion`). `GET /api/v1/analyses/{id}` devuelve
  además `motorVersionVigente`: si difieren, recalcular puede dar otras cifras (RF-SES-07).
- **Errores con un cuerpo común**: `{codigo, mensaje, detalles}`. El mensaje dice la causa y qué hacer,
  y cada detalle localiza el problema en `ubicacion`, con `fila` y `columna` cuando proceden
  (RF-API-03).
- **Límite de peticiones** por dirección de origen: `CE_PETICIONES_POR_MINUTO`, 120 por defecto
  (RF-API-05). Pasado el límite, la respuesta es 429 con `Retry-After`.
- **Las respuestas JSON llevan `Content-Disposition: attachment; filename="api.json"`** (ASVS 4.0.3
  V14.4.2): abiertas directamente en un navegador, se descargan en lugar de pintarse. Swagger UI y
  cualquier cliente que las pida por programa las leen igual.

## 4. Un ejemplo

El caso M-1 de la Tabla 40 contra un despliegue. Con el certificado propio del manual de despliegue,
`-k` hace que `curl` acepte un certificado que no firma ninguna autoridad:

```bash
curl -k -X POST https://localhost/api/v1/sample-size -H "Content-Type: application/json" -d '{"calculo": "tamano_muestra", "parametro": "proporcion", "nivelConfianza": 0.95, "margenError": 0.05, "proporcion": 0.5}'
```

Responde 200 con `"caso": "M-1"`, `"z": 1.9599639845400536`, `"n0": 384.1458820694123`, `"n": 385`,
`"fcpAplicado": false`, la explicación del cálculo y `"motorVersion": "1.0.0"`. Si falta un campo
obligatorio, responde 422 y lo señala:

```json
{"codigo":"validacion","mensaje":"La petición no es válida: revise los campos indicados en «detalles».","detalles":[{"ubicacion":["body","calculo"],"fila":null,"columna":null,"tipo":"missing","mensaje":"Falta este campo."}]}
```

Los cinco ejemplos de muestreo (M-1 a M-5) y los del resto de operaciones están en la documentación
navegable, en el desplegable «Examples» de cada una.

## 5. Constancia

- **16 de septiembre de 2026, en el navegador** (demostración D2, master `29cfc7b`, motor 0.1.0):
  `/api/v1/docs` cargó Swagger UI con las 12 operaciones en sus 7 etiquetas; «Try it out» del M-1
  respondió 200, con `content-disposition: attachment; filename="api.json"`, y n = 385
  ([`informes/demostraciones-e28.md`](../informes/demostraciones-e28.md)).
- **16 de septiembre de 2026, 22:15, contra la aplicación** (commit `4cd32f4`, motor 1.0.0, uvicorn
  en local sobre un MongoDB efímero, sin el proxy). Se ejecutaron las órdenes de este documento, con
  estos resultados:
  - el M-1 del apartado 4 respondió 200 con n = 385;
  - la misma petición sin `calculo` respondió el 422 de arriba;
  - `/api/v1/docs` respondió 200;
  - la especificación publicada en `/api/v1/openapi.json` es idéntica a
    `contratos/openapi-v1.json`, con OpenAPI 3.1.0 y 12 operaciones;
  - `POST /api/v1/datasets` con el ejemplo del Anexo B.1 respondió 201 con la cookie de sesión;
  - de 130 peticiones seguidas al catálogo, las que pasaban de 120 en el minuto recibieron 429 con
    `retry-after`.
