# Paleta de los gráficos (RF-GRA-08)

Calculadora Estadística UDA · 17 de septiembre de 2026 · ERS v1.4 · paquete de trabajo WP-C

> «La paleta de colores deberá mantener una relación de contraste mínima de 3:1 entre series
> adyacentes y ser distinguible en las formas más frecuentes de daltonismo.»
> RF-GRA-08, prioridad B, verificación A (análisis) e I (inspección).

Este informe es el análisis que pide la verificación. La paleta está en
`app/services/charts.py` (`PALETTE`, `_CLOSING`, `OUTLINE`, `sector_colors`) y las comprobaciones,
en `tests/unit/test_graficos.py`, apartado «paleta (RF-GRA-08)». **Todas las cifras de las tablas
se han calculado con el código de la aplicación y con las fórmulas de las referencias; ninguna se
ha copiado de otra fuente.**

## 1. Qué fallaba

La paleta anterior era la de Okabe e Ito sin el negro, más un gris, con un borde `#1A1A1A`. El 3:1
se cumplía contra el borde (3,36:1 como mínimo), no entre colores: dos sectores contiguos iban de
1,12:1 (`#009E73` con `#CC79A7`) a 2,92:1 (`#D55E00` con `#F0E442`), con la fórmula de WCAG. Con
deuteranopía simulada, ese mismo par se quedaba en ΔE 7,6, por debajo del umbral de este análisis.
No había simulación de daltonismo documentada (fila RF-GRA-08 de
[`requisitos-b-y-c.md`](requisitos-b-y-c.md)).

## 2. Qué series son adyacentes

- **Los sectores del pastel**: cada uno con el siguiente y, porque el círculo se cierra, el último
  con el primero.
- **Las series consecutivas de barras o de líneas**, si alguna vez hay varias: van en el orden de
  la paleta, que vuelve a empezar tras la última.

Hoy solo el pastel tiene series que se tocan. El histograma, las barras y las líneas dibujan una
sola serie; la caja dibuja dos, la caja y sus atípicos, que no se tocan. Aun así, las pruebas
comprueban también las series consecutivas de la paleta.

## 3. El diseño

### 3.1 Por qué no basta con escoger tonos

La relación de contraste de WCAG solo depende de la luminancia relativa *Y* de los dos colores:
(*Y*₁ + 0,05) / (*Y*₂ + 0,05). Para llegar a 3:1, dos vecinos tienen que diferir mucho en
luminosidad, no en tono. Los colores de Okabe e Ito tienen luminancias parecidas (de 0,15 a 0,42,
salvo el amarillo), y por eso ningún orden de esa paleta llega a 3:1 entre todos sus vecinos.

Alternar un color oscuro y uno claro resuelve las series y los pasteles con un número par de
sectores, pero no los impares: un pastel de 5 sectores es un ciclo de longitud impar, y alternando
dos niveles el último y el primero caen en el mismo. Hace falta un tercer nivel que guarde 3:1 con
los otros dos.

### 3.2 Tres niveles de luminancia

| Nivel | Luminancia relativa | Dónde va | Cómo se ve sobre el papel |
|---|---|---|---|
| Medio | de 0,089 a 0,152 | posiciones pares de la paleta | solo, a 5,19:1 o más |
| Claro | de 0,622 a 0,800 | posiciones impares de la paleta | por su borde `#1A1A1A` |
| Oscuro | 0,013 | el último sector de un pastel impar | solo, a 16,70:1 |

- **Medio con claro**: el medio más luminoso (0,152) y el claro menos luminoso (0,622) dan 3,32:1;
  cualquier otro par de medio y claro, más.
- **El cierre de un pastel impar.** Con un número impar de sectores, el último sería un medio
  junto al primero, que también lo es. `sector_colors` lo sustituye por el granate de cierre,
  `#440016`, que guarda 3,22:1 con el azul del primer sector y 10,69:1 o más con cualquier claro,
  que es lo que tiene al otro lado. Solo aparece en ese caso, y como mucho una vez por pastel.
- **El primer color es el azul de Okabe e Ito** (`#0072B2`), el de las barras, las líneas y la
  caja, que no cambian. El histograma de la documentación de la interfaz de programación
  (`contratos/openapi-v1.json`) tampoco cambia: sigue siendo `#0072B2` con borde `#1A1A1A`.
- **Los atípicos de la caja** pasan del bermellón a la teja (`#9E2C00`), el color medio de la misma
  familia: se ve solo sobre el papel (7,46:1) y con daltonismo se distingue del azul de la caja
  (ΔE 25,6 con protanopía, 22,7 con deuteranopía).

### 3.3 Los tonos

Con los niveles fijados, los tonos se eligieron por búsqueda en OKLCH, familia a familia, dentro de
±15° de los tonos de Okabe e Ito (azul, bermellón, verde azulado y púrpura rojizo para los medios)
y de amarillo, aguamarina, melocotón y lavanda para los claros, con el croma acotado a 0,16 para que
no resulten estridentes. El criterio fue que los colores de un mismo nivel, que nunca se tocan,
también se distingan entre sí lo más posible (apartado 6), y el orden, que dos vecinos tengan tonos
separados: la menor separación entre colores consecutivos es de 104°.

### 3.4 Borde y etiquetas

- **El borde** `#1A1A1A`, de 1 px, rodea barras y sectores: 17,40:1 con el papel y 11,14:1 o más con
  los claros. Separa del papel los colores claros y las barras contiguas de un histograma, que
  comparten el azul (3,36:1).
- **El texto dentro de cada sector** lo fija la figura, en `insidetextfont`: blanco o `#1A1A1A`, el
  que más contraste con su color. El peor caso es 5,19:1, por encima del 4,5:1 del texto
  (WCAG 2.2, criterio 1.4.3). Hasta ahora lo elegía Plotly por su cuenta.
- **El papel** es blanco en los dos temas (`--color-papel` de `app/static/css/estilos.css`): lo que
  se ve es lo que se exporta (RF-GRA-06).

## 4. Método

- **Contraste.** Luminancia relativa y relación de contraste de WCAG 2.2, sobre sRGB
  (IEC 61966-2-1).
- **Simulación del daltonismo.** Matrices de Machado, Oliveira y Fernandes (2009) de severidad 1.0,
  es decir, la dicromacia, el caso más severo de cada forma: protanopía, deuteranopía y
  tritanopía. Se aplican a los componentes lineales de sRGB y el resultado se recorta a [0, 1].
- **Distancia.** ΔE euclídea en OKLab (Ottosson, 2020), multiplicada por 100.
- **Umbrales.** Con cada forma simulada, ΔE ≥ 8 entre vecinos: cuatro veces la diferencia apenas
  perceptible de 0,02 con que CSS Color 4 compara colores en OKLab. Sin simular, ΔE ≥ 15, para que
  con visión normal dos vecinos se distingan de un vistazo. Son umbrales de diseño, no de la ERS.
- **Alcance.** Todos los pasteles de 1 a 60 sectores y todas las series consecutivas de la paleta,
  incluida la última con la primera.

## 5. La paleta

| Posición | Color | Nombre | Nivel | Luminancia relativa | OKLCH (L, C, h) | Contraste con el papel | Contraste con el borde | Texto del sector |
|---|---|---|---|---:|---|---:|---:|---|
| 0 | `#0072B2` | azul (Okabe e Ito) | medio | 0,152 | 0,532, 0,131, 244° | 5,19:1 | 3,36:1 | `#FFFFFF`, 5,19:1 |
| 1 | `#FFE375` | amarillo claro | claro | 0,775 | 0,917, 0,133, 95° | 1,27:1 | 13,67:1 | `#1A1A1A`, 13,67:1 |
| 2 | `#9F4783` | púrpura rojizo | medio | 0,135 | 0,531, 0,138, 341° | 5,67:1 | 3,07:1 | `#FFFFFF`, 5,67:1 |
| 3 | `#ABF5EB` | aguamarina clara | claro | 0,800 | 0,919, 0,074, 185° | 1,24:1 | 14,08:1 | `#1A1A1A`, 14,08:1 |
| 4 | `#9E2C00` | teja | medio | 0,091 | 0,467, 0,156, 37° | 7,46:1 | 2,33:1 | `#FFFFFF`, 7,46:1 |
| 5 | `#C1CDFF` | lavanda | claro | 0,622 | 0,856, 0,071, 274° | 1,56:1 | 11,14:1 | `#1A1A1A`, 11,14:1 |
| 6 | `#00604A` | verde azulado oscuro | medio | 0,089 | 0,435, 0,086, 170° | 7,58:1 | 2,30:1 | `#FFFFFF`, 7,58:1 |
| 7 | `#FBC3A4` | melocotón | claro | 0,622 | 0,860, 0,077, 50° | 1,56:1 | 11,14:1 | `#1A1A1A`, 11,14:1 |
| cierre | `#440016` | granate de cierre | oscuro | 0,013 | 0,247, 0,099, 10° | 16,70:1 | 1,04:1 | `#FFFFFF`, 16,70:1 |

Un claro no alcanza 3:1 con el papel, pero su borde sí, con el papel y con él (WCAG 2.2, criterio
1.4.11). Un medio o el granate no lo necesitan: se ven solos.

## 6. Pares contiguos

Son los 15 pares distintos que se tocan en algún pastel de 2 a 60 sectores o entre dos series
consecutivas. El ΔE es en OKLab × 100.

| Par contiguo | Dónde se tocan | Contraste WCAG | ΔE sin simular | ΔE protanopía | ΔE deuteranopía | ΔE tritanopía |
|---|---|---:|---:|---:|---:|---:|
| `#0072B2` · `#FFE375` | series consecutivas; pasteles de 2, 3, 4, 5 … sectores | 4,07:1 | 46,2 | 41,4 | 48,2 | 38,1 |
| `#0072B2` · `#ABF5EB` | pasteles de 4, 12, 20, 28 … sectores | 4,20:1 | 40,3 | 39,7 | 41,4 | 36,5 |
| `#0072B2` · `#C1CDFF` | pasteles de 6, 14, 22, 30 … sectores | 3,32:1 | 33,3 | 30,2 | 33,7 | 30,6 |
| `#0072B2` · `#FBC3A4` | series consecutivas; pasteles de 8, 10, 11, 12 … sectores | 3,32:1 | 38,7 | 31,0 | 39,6 | 34,7 |
| `#0072B2` · `#440016` | pasteles de 3, 5, 7, 9 … sectores | 3,22:1 | 35,1 | 38,4 | 30,5 | 35,2 |
| `#FFE375` · `#9F4783` | series consecutivas; pasteles de 4, 5, 6, 7 … sectores | 4,45:1 | 44,8 | 46,3 | 42,7 | 38,2 |
| `#FFE375` · `#440016` | pasteles de 3, 11, 19, 27 … sectores | 13,12:1 | 68,9 | 71,9 | 68,1 | 64,6 |
| `#9F4783` · `#ABF5EB` | series consecutivas; pasteles de 4, 5, 6, 7 … sectores | 4,59:1 | 44,0 | 46,8 | 38,4 | 44,4 |
| `#ABF5EB` · `#9E2C00` | series consecutivas; pasteles de 6, 7, 8, 9 … sectores | 6,04:1 | 50,4 | 56,3 | 45,0 | 52,5 |
| `#ABF5EB` · `#440016` | pasteles de 5, 13, 21, 29 … sectores | 13,51:1 | 69,4 | 75,1 | 66,3 | 68,5 |
| `#9E2C00` · `#C1CDFF` | series consecutivas; pasteles de 6, 7, 8, 9 … sectores | 4,78:1 | 43,9 | 49,7 | 40,7 | 44,2 |
| `#C1CDFF` · `#00604A` | series consecutivas; pasteles de 8, 9, 10, 11 … sectores | 4,85:1 | 43,9 | 41,2 | 42,4 | 41,3 |
| `#C1CDFF` · `#440016` | pasteles de 7, 15, 23, 31 … sectores | 10,69:1 | 62,2 | 67,1 | 60,4 | 60,9 |
| `#00604A` · `#FBC3A4` | series consecutivas; pasteles de 8, 9, 10, 11 … sectores | 4,85:1 | 44,7 | 37,0 | 43,6 | 43,8 |
| `#FBC3A4` · `#440016` | pasteles de 9, 17, 25, 33 … sectores | 10,69:1 | 61,6 | 63,8 | 61,3 | 59,1 |

**Mínimos:** contraste 3,22:1; ΔE 33,3 sin simular, 30,2 con protanopía, 30,5 con deuteranopía y
30,6 con tritanopía. Todos los pares superan los umbrales con margen: el 3:1 de la ERS y los ΔE 8 y
15 del apartado 4.

## 7. Colores del mismo nivel

Dos colores del mismo nivel nunca se tocan, así que el requisito no les pide nada. Se han elegido,
aun así, para distinguirse también entre sí. La menor diferencia entre dos de ellos es:

| Nivel | ΔE sin simular | ΔE protanopía | ΔE deuteranopía | ΔE tritanopía |
|---|---:|---:|---:|---:|
| Medios | 15,2 | 9,0 | 9,6 | 9,4 |
| Claros | 11,2 | 10,9 | 8,9 | 6,5 |

El caso más cercano es el amarillo claro con el melocotón en tritanopía, la forma menos frecuente.
Ningún dato depende solo del color (RNF-ACC-03): cada sector lleva escrita su categoría y su
frecuencia relativa, la leyenda nombra cada color y la tarjeta tiene la tabla de datos.

## 8. Lo que queda fuera

- **Varias series de líneas.** No existen hoy. Si llegan, un color claro sin borde no se vería sobre
  el papel: esas series tendrían que usar solo los colores medios, o dibujarse con borde.
- **La tricromacia anómala**, más frecuente que la dicromacia, no se ha simulado aparte: se ha
  simulado la dicromacia de cada forma, que es su caso más severo.
- **La inspección** (verificación I) se hizo sobre imágenes dibujadas con Kaleido de pasteles de 5,
  7, 8 y 10 sectores, del pastel agrupado en «Otros», del histograma y de la caja.

## 9. Pruebas

En `tests/unit/test_graficos.py`:

- `test_el_contraste_y_la_simulacion_dan_los_valores_conocidos`: la fórmula y la simulación miden
  bien (21:1, 4,48:1, el 1,12:1 de la paleta anterior, blanco y negro invariantes).
- `test_dos_sectores_contiguos_guardan_3_a_1_y_no_comparten_color`: de 1 a 60 sectores.
- `test_dos_sectores_contiguos_se_distinguen_con_protanopia_deuteranopia_y_tritanopia`.
- `test_las_series_consecutivas_de_la_paleta_guardan_3_a_1_y_se_distinguen`.
- `test_cada_color_con_su_borde_se_distingue_del_papel`.
- `test_las_marcas_sin_borde_se_distinguen_solas_del_papel`: líneas, caja y atípicos.
- `test_el_texto_de_cada_sector_se_lee_sobre_su_color`.

No hay imágenes de referencia que regenerar: las pruebas de imágenes comprueban los intervalos, las
dimensiones y el determinismo, no los colores.

## 10. Referencias

- W3C (2023). *Web Content Accessibility Guidelines (WCAG) 2.2*. Definiciones de «contrast ratio» y
  «relative luminance»; criterios 1.4.3 y 1.4.11. <https://www.w3.org/TR/WCAG22/>
- Machado, G. M., Oliveira, M. M. y Fernandes, L. A. F. (2009). A Physiologically-based Model for
  Simulation of Color Vision Deficiency. *IEEE Transactions on Visualization and Computer
  Graphics*, 15(6), 1291-1298. <https://doi.org/10.1109/TVCG.2009.113>. Matrices publicadas por
  los autores: <https://www.inf.ufrgs.br/~oliveira/pubs_files/CVD_Simulation/CVD_Simulation.html>
- Ottosson, B. (2020). *A perceptual color space for image processing*.
  <https://bottosson.github.io/posts/oklab/>
- W3C. *CSS Color Module Level 4*, apartado 13, asignación de gama: ΔEOK y la diferencia apenas
  perceptible de 0,02. <https://www.w3.org/TR/css-color-4/>
- Okabe, M. e Ito, K. (2008). *Color Universal Design (CUD): How to make figures and presentations
  that are friendly to colorblind people*. <https://jfly.uni-koeln.de/color/>
- IEC 61966-2-1:1999. *Multimedia systems and equipment. Colour measurement and management.
  Part 2-1: Default RGB colour space, sRGB*.
