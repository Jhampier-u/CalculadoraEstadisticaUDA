---
name: Calculadora Estadística UDA
description: Estadística descriptiva auditable, con pasos guiados y la explicación de cada cifra.
colors:
  fondo: "#F5F7F9"
  superficie: "#FFFFFF"
  superficie-alterna: "#EDF0F6"
  tinta: "#171E2C"
  tinta-suave: "#535B69"
  acento: "#2C56A8"
  acento-hundido: "#20428D"
  sobre-acento: "#FFFFFF"
  seleccion: "#E3EEFD"
  borde: "#DCE0E6"
  borde-control: "#7A818D"
  foco: "#3967C1"
  calido: "#F2AF48"
  calido-fondo: "#FEF4DF"
  calido-tinta: "#804D18"
  sobre-calido: "#171E2C"
  aviso: "#AE2E27"
  aviso-fondo: "#FFEEEC"
typography:
  titulo-pagina:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  titulo-seccion:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.3
  titulo-tarjeta:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 650
    lineHeight: 1.35
  cuerpo:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.55
  secundario:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.45
  etiqueta:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
    lineHeight: 1.35
  cifras:
    fontFamily: "Atkinson Hyperlegible Mono, Cascadia Mono, Consolas, monospace"
    fontSize: "0.9375rem"
    fontWeight: 450
    lineHeight: 1.45
rounded:
  control: "8px"
  tarjeta: "12px"
  pildora: "999px"
spacing:
  "1": "4px"
  "2": "8px"
  "3": "12px"
  "4": "16px"
  "5": "24px"
  "6": "32px"
  "7": "48px"
components:
  boton-principal:
    backgroundColor: "{colors.acento}"
    textColor: "{colors.sobre-acento}"
    rounded: "{rounded.control}"
    padding: "0 18px"
    height: "44px"
  boton-principal-hover:
    backgroundColor: "{colors.acento-hundido}"
  boton:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.control}"
    padding: "0 16px"
    height: "44px"
  boton-hover:
    backgroundColor: "{colors.superficie-alterna}"
  boton-peligro:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.aviso}"
    rounded: "{rounded.control}"
    height: "44px"
  campo:
    backgroundColor: "{colors.superficie}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.control}"
    height: "44px"
  tarjeta:
    backgroundColor: "{colors.superficie}"
    rounded: "{rounded.tarjeta}"
    padding: "24px"
  paso-actual:
    backgroundColor: "{colors.calido}"
    textColor: "{colors.sobre-calido}"
    rounded: "{rounded.pildora}"
  paso-hecho:
    backgroundColor: "{colors.acento}"
    textColor: "{colors.sobre-acento}"
    rounded: "{rounded.pildora}"
  panel-didactico:
    backgroundColor: "{colors.calido-fondo}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.control}"
    padding: "12px 16px"
  aviso:
    backgroundColor: "{colors.aviso-fondo}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.control}"
    padding: "12px 16px"
---

# Design System: Calculadora Estadística UDA

## 1. Overview

**Creative North Star: «La pizarra ordenada».** Una profesora que escribe en la pizarra con buena
letra, en orden, y rodea con tiza cálida lo que hay que entender. La interfaz es sobria y precisa como
Linear, se lee con la calma de Notion, trata las cifras con la claridad de Stripe y deja que los
gráficos manden con su explicación al lado, como Datawrapper u Our World in Data.

El recorrido es siempre **Datos → Análisis → Resultados**, con una barra de pasos que dice qué se ha
hecho y qué falta. El cromo se retira: superficies planas con bordes finos, un único azul profundo
para actuar y un ámbar reservado a lo que enseña (las reglas de cálculo, el «¿Cómo se calculó?», el
paso en que se está).

Rechaza expresamente: la rejilla gris de una hoja de cálculo antigua con barras de botones iguales; el
panel oscuro con neón de estética de terminal; y el portal universitario con escudos, banners y menús
de diez entradas antes de poder trabajar.

**Key Characteristics:**

- Tema claro y oscuro con los mismos papeles de color, elegibles con el botón de tema o por el sistema.
- Una sola familia tipográfica muy legible (Atkinson Hyperlegible Next) y su versión monoespaciada
  para las cifras.
- Planos, sin sombras decorativas; la profundidad solo en lo que flota (menús, paneles).
- Cada estado de cada control está diseñado: reposo, encima, foco, pulsado, deshabilitado, cargando,
  error y vacío.

## 2. Colors: La paleta de la pizarra

Estrategia **contenida**: neutros con un leve tinte azul y un solo acento de acción. El ámbar no es un
segundo acento decorativo, sino un papel semántico: lo didáctico. Todos los colores están diseñados en
OKLCH y se escriben en hexadecimal (sRGB) porque así los comprueba la prueba de contraste.

Cada variable de color se declara una sola vez en `:root`, con `light-dark(claro, oscuro)`. El tema lo
decide `color-scheme`: el del sistema por defecto, o el que fija el botón de tema con
`data-tema="claro"` o `data-tema="oscuro"` en `<html>`.

| Papel | Claro | Oscuro | Uso |
|---|---|---|---|
| fondo | `#F5F7F9` · oklch(0.975 0.004 262) | `#0E131C` · oklch(0.185 0.02 264) | Fondo de la página |
| superficie | `#FFFFFF` | `#161C26` · oklch(0.225 0.022 264) | Zonas, tarjetas, campos |
| superficie-alterna | `#EDF0F6` · oklch(0.955 0.008 262) | `#1F2531` · oklch(0.265 0.024 264) | Cabeceras de tabla, barras de herramientas, filas alternas |
| tinta | `#171E2C` · oklch(0.235 0.03 264) | `#E8EBF1` · oklch(0.94 0.008 262) | Texto principal |
| tinta-suave | `#535B69` · oklch(0.47 0.025 262) | `#B0B8C5` · oklch(0.78 0.02 262) | Texto secundario, ayudas, metadatos |
| acento | `#2C56A8` · oklch(0.47 0.14 262) | `#85B3F7` · oklch(0.76 0.11 258) | Acción principal, enlaces, selección |
| acento-hundido | `#20428D` · oklch(0.40 0.13 263) | `#AACDFF` · oklch(0.84 0.08 258) | Acción principal al pasar o pulsar |
| sobre-acento | `#FFFFFF` | `#0D1421` | Texto sobre el acento y sobre el aviso |
| seleccion | `#E3EEFD` · oklch(0.945 0.024 258) | `#21304C` · oklch(0.31 0.055 262) | Fondo de lo elegido: variable, fila, módulo |
| borde | `#DCE0E6` · oklch(0.905 0.01 262) | `#292E38` · oklch(0.30 0.02 264) | Separadores y contorno de superficies (decorativo) |
| borde-boton | `#C3C9D3` | `#3B4351` | Contorno de botones con texto (decorativo: el texto identifica el control) |
| borde-control | `#7A818D` · oklch(0.60 0.02 262) | `#788190` · oklch(0.60 0.025 262) | Contorno de campos y botones (3:1) |
| foco | `#3967C1` · oklch(0.53 0.15 262) | `#98C0FB` · oklch(0.80 0.095 258) | Indicador de foco |
| calido | `#F2AF48` · oklch(0.80 0.14 75) | `#EBB353` · oklch(0.80 0.13 78) | Relleno del paso actual y marcas didácticas |
| calido-fondo | `#FEF4DF` · oklch(0.97 0.03 85) | `#36250D` · oklch(0.28 0.045 75) | Fondo de reglas de cálculo y explicaciones |
| calido-tinta | `#804D18` · oklch(0.47 0.095 62) | `#F4C677` · oklch(0.85 0.11 80) | Títulos y detalles de lo didáctico |
| sobre-calido | `#171E2C` | `#0D1421` | Texto sobre el relleno ámbar |
| aviso | `#AE2E27` · oklch(0.50 0.165 28) | `#F49383` · oklch(0.76 0.12 30) | Errores, celdas incompatibles, acciones que borran |
| aviso-fondo | `#FFEEEC` · oklch(0.962 0.018 25) | `#451E1A` · oklch(0.29 0.06 28) | Fondo de los avisos de error |
| papel | `#FFFFFF` | `#FFFFFF` | El fondo de los gráficos, igual en los dos temas (RF-GRA-06) |

### Primary

- **Azul pizarra** (`#2C56A8` / `#85B3F7`): la única voz de acción. Botón principal, enlaces,
  selección, módulo activo, paso hecho.

### Secondary

- **Tiza ámbar** (`#F2AF48`, con `#804D18` para texto): lo que enseña. Panel de reglas de cálculo,
  «¿Cómo se calculó?», fórmula y sustitución, paso actual de la barra.

### Neutral

- **Grafito** (`#171E2C`), **pizarra suave** (`#535B69`) y los fondos `#F5F7F9` / `#FFFFFF` /
  `#EDF0F6`, todos con el tinte azul del acento (croma 0.004–0.03).

### Named Rules

**La regla del acento único.** El azul solo marca acción, selección o foco. Nunca decora un título,
un icono suelto o un fondo de sección.

**La regla de la tiza.** El ámbar solo marca lo didáctico o el paso actual. Si algo ámbar no explica
cómo se calcula ni dónde se está, no debería ser ámbar.

**La regla de los pares.** Texto a 4.5:1 y controles, foco y marcas a 3:1 sobre cada fondo en que
aparecen, en los dos temas. `tests/unit/test_estilos.py` lo comprueba par a par.

**Gráficos aparte.** Las series usan su propia paleta, no los colores de la interfaz: alterna colores
medios y claros, parte del azul de Okabe e Ito y lleva contorno, de modo que dos series contiguas
guardan 3:1 entre sí y se distinguen con daltonismo (RF-GRA-08, `informes/paleta-graficos.md`). Se
dibujan siempre sobre papel claro (`--color-papel`), también en el tema oscuro: lo que se ve en
pantalla es exactamente lo que se exporta (RF-GRA-06).

## 3. Typography

**Letra:** Atkinson Hyperlegible Next (variable, 200–800), del Braille Institute, con licencia OFL,
servida por la propia aplicación desde `/static/fuentes/`. Distingue 1/l/I y 0/O, lo que importa en
una calculadora y para personas con baja visión.
**Cifras:** Atkinson Hyperlegible Mono para los valores de resultados, la sustitución numérica y las
celdas numéricas, alineados en columna.
**Respaldo:** Segoe UI Variable / system-ui y Cascadia Mono / Consolas, con métricas ajustadas para
que el cambio de letra no desplace el texto.

Escala fija en rem (razón ≈ 1.2), sin tamaños fluidos: la interfaz se ve con la misma densidad en
cualquier pantalla y el zoom del navegador la escala.

### Hierarchy

- **Título de página** (700, 1.75rem, 1.2): glosario, privacidad, cuenta, administración.
- **Título de sección** (700, 1.25rem, 1.3): cada paso (Datos, Análisis, Resultados).
- **Título de tarjeta** (650, 1.0625rem, 1.35): cada tarjeta de resultados y cada grupo.
- **Cuerpo** (400, 1rem, 1.55): texto y controles; la prosa se limita a 70ch.
- **Secundario** (400, 0.875rem, 1.45): ayudas, metadatos, notas.
- **Etiqueta** (600, 0.875rem, 1.35): rótulos de campos, cabeceras de tabla, chips.
- **Cifras** (Mono 450, 0.9375rem, 1.45): valores numéricos, alineados a la derecha.

### Named Rules

**La regla de la letra única.** Una familia y su monoespaciada. Nada de una tercera letra «para los
títulos». La jerarquía la dan peso, tamaño y espacio.

**Nada por debajo de 13 px.** El texto más pequeño (0.8125rem) es solo para metadatos; lo que hay que
leer para usar la aplicación va a 14 px o más, y el cuerpo a 16 px.

## 4. Elevation

Plana por defecto. Zonas y tarjetas se separan del fondo con su superficie y un borde de 1 px, sin
sombra. Solo lo que flota sobre el contenido lleva sombra corta (difuminado ≤ 8 px) y borde: menús
desplegables, el panel «¿Cómo se calculó?», el recorrido guiado y el aviso de pantalla. En el tema
oscuro la profundidad la da la superficie más clara, y la sombra casi no se ve.

### Shadow Vocabulary

- **flotante** (`0 1px 2px` + `0 6px 8px -2px`, tinta al 12–16 %): menús, paneles y avisos que tapan
  contenido.

### Named Rules

**La regla de lo plano.** Si no tapa nada, no lleva sombra. Nunca borde y sombra ancha a la vez.

## 5. Components

### Buttons

- **Forma:** radio de 8 px, 44 px de alto (objetivo táctil), relleno lateral de 16–18 px, letra de
  etiqueta.
- **Principal** (`.boton--principal`): relleno de acento y texto sobre-acento. Uno por zona como mucho:
  Calcular, Importar, Enviar enlace.
- **Normal** (`.boton`): superficie con borde borde-control y texto tinta; al pasar, superficie-alterna.
- **Discreto** (`.boton--discreto`): sin borde ni fondo, texto tinta-suave; al pasar, superficie-alterna
  y tinta. Herramientas de la rejilla, cerrar.
- **Peligro** (`.boton--peligro`): texto y borde de aviso; al pasar, aviso-fondo. Vaciar, borrar.
- **Foco:** contorno de 2 px de color foco, separado 2 px. Pulsado: desplazamiento de 1 px, sin cambiar
  el tamaño. Transiciones de 160 ms, sin rebote.

### Chips

- **Chip** (`.chip`): píldora de superficie-alterna con texto tinta-suave de 13 px: escala inferida,
  válidos y ausentes, motor de cálculo.
- **Chip didáctico**: calido-fondo con texto calido-tinta, para los convenios aplicados.

### Cards / Containers

- **Zona de paso** (`.zona`): superficie, borde de 1 px, radio de 12 px, relleno de 24 px (16 px en
  móvil). Cabecera con número de paso, título de sección y, a la derecha, su acción.
- **Tarjeta de resultado** (`.tarjeta`): superficie, borde, radio de 12 px. Cabecera con título,
  metadatos en chips y acciones discretas; debajo, la tabla de medidas o el gráfico.
- **Panel didáctico** (`.didactico`): calido-fondo, radio de 8 px, título en calido-tinta. Sin franjas
  laterales.
- **Nunca** una tarjeta dentro de otra: dentro de una tarjeta se agrupa con espacio y separadores.

### Inputs / Fields

- **Campo** (`.campo__control`): 44 px de alto, superficie, borde borde-control, radio de 8 px. Al
  pasar, el borde en tinta-suave; con foco, el contorno de foco; con error, borde de aviso y mensaje
  debajo con icono.
- **Casillas y opciones:** controles nativos con `accent-color` del acento, dentro de una fila de 44 px
  con su etiqueta clicable.
- **Selector de módulo:** control segmentado de opciones nativas; la elegida con fondo de acento.
- **Rejilla de datos:** celdas de cuerpo con cifras tabulares, cabeceras fijas en superficie-alterna,
  celda activa con contorno de foco y fila y columna activas con fondo de selección.

### Navigation

- **Cabecera** (zona A): fija, superficie con borde inferior. A la izquierda la marca (icono y nombre,
  con la institución debajo); a la derecha el tutorial, el glosario, la privacidad, el botón de tema y
  la cuenta. En móvil las acciones secundarias se agrupan.
- **Barra de pasos:** debajo de la cabecera, «1 Datos · 2 Análisis · 3 Resultados». Cada paso enlaza a
  su zona. Hecho: círculo de acento con marca y resumen («24 filas · 2 variables»). Actual: círculo
  ámbar, texto en tinta y `aria-current="step"`. Pendiente: círculo con borde.

### Pasos guiados (signature component)

El orden de las siete zonas de la Tabla 13 no cambia: Datos es el paso 1 (zona B); Análisis agrupa
módulo, variables y reglas de cálculo (zonas C, D y E); Resultados, el lienzo y su exportación
(zonas F y G). En pantallas anchas, Análisis y Resultados van lado a lado bajo Datos; en móvil, en
una columna y en ese orden.

## 6. Do's and Don'ts

### Do:

- **Do** usar el azul solo para acción, selección y foco, y el ámbar solo para lo didáctico y el paso
  actual.
- **Do** alinear las cifras a la derecha con la letra monoespaciada y el mismo número de decimales.
- **Do** dar a cada zona un estado vacío que enseñe qué hacer («Cargue datos o use un ejemplo»).
- **Do** comprobar los pares de contraste en los dos temas antes de introducir un color.
- **Do** respetar el movimiento reducido: sin animaciones, pero con los mismos retrasos del indicador de
  progreso.

### Don't:

- **Don't** parecer Excel o un sistema antiguo: nada de barras de botones iguales, biseles ni rejillas
  grises densas sin jerarquía.
- **Don't** hacer un panel oscuro «hacker»: sin neón, sin monoespaciada fuera de las cifras.
- **Don't** hacer un portal universitario recargado: sin banners, carruseles ni escudos grandes.
- **Don't** usar franjas laterales de color (`border-left` > 1 px) en avisos, tarjetas o paneles.
- **Don't** combinar borde y sombra ancha, ni radios de 24 px o más en tarjetas.
- **Don't** poner colores literales fuera de `:root`.
- **Don't** anidar tarjetas ni abrir modales cuando basta con desplegar en su sitio.
