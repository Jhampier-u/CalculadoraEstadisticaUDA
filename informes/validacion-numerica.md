# Informe de validación numérica

**Calculadora Estadística UDA** · motor de cálculo 1.2.0 · ERS v1.8, apartados 7.3.1 y 7.3.2 y Anexo B.

Generado el 3 de octubre de 2026 a las 12:06 (UTC−05:00) con `python tasks.py validar`. Este archivo se sobrescribe en cada ejecución de la batería: refleja siempre la última.

| Entorno | Versión |
|---|---|
| Python | 3.14.5 |
| NumPy | 2.4.6 |
| SciPy | 1.17.1 |
| R | R version 4.5.3 (2026-03-11 ucrt) · nortest 1.0.4 |
| Sistema | Windows-11-10.0.26300-SP0 |

## Veredicto

**Los tres niveles pasan.** Ninguna comprobación con criterio de aceptación falla.

| Nivel | Referencia | Comprobaciones con criterio | No cumplen | Informativas | Tiempo |
|---|---|---:|---:|---:|---:|
| 1 | Valores certificados del NIST StRD | 14 | 0 | 2 | 0.0 s |
| 2 | SciPy 1.17.1 y R 4.5.3, 500 conjuntos | 37 medidas (569 840 comparaciones por referencia) | 0 | 0 | 6.4 s |
| 3 | Anexo B de la ERS v1.8 | 110 | 0 | 0 | 0.0 s |

## Nivel 1 · Valores certificados del NIST StRD

Colección *Univariate Summary Statistics*. Los archivos están en `tests/validation/datos/nist/`, con su procedencia y sus sumas SHA-256 en `FUENTE.md`. El error relativo se calcula en aritmética racional exacta frente al valor certificado; las cifras correctas son el *log relative error* del NIST, −log₁₀ del error relativo.

| Conjunto | Medida | Obtenido | Certificado | Medición | Criterio | Resultado |
|---|---|---|---|---|---|---|
| Lottery (n = 218, dificultad baja) | media | `518.9587155963303` | `518.958715596330` | error relativo 5.9 × 10⁻¹⁶; 15.23 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Lottery (n = 218, dificultad baja) | desviación típica | `291.69972747096904` | `291.699727470969` | error relativo 1.3 × 10⁻¹⁶; 15.89 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Lew (n = 200, dificultad baja) | media | `-177.435` | `-177.435000000000` | error relativo 1.3 × 10⁻¹⁷; 16.89 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Lew (n = 200, dificultad baja) | desviación típica | `277.3321680443161` | `277.332168044316` | error relativo 4.3 × 10⁻¹⁶; 15.36 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Mavro (n = 50, dificultad baja) | media | `2.001856` | `2.00185600000000` | error relativo 4.0 × 10⁻¹⁷; 16.40 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Mavro (n = 50, dificultad baja) | desviación típica | `0.0004291234540030854` | `0.000429123454003053` | error relativo 7.6 × 10⁻¹⁴; 13.12 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Michelso (n = 100) | media | `299.8524` | `299.852400000000` | error relativo 3.8 × 10⁻¹⁷; 16.42 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| Michelso (n = 100) | desviación típica | `0.07901054781905066` | `0.0790105478190518` | error relativo 1.4 × 10⁻¹⁴; 13.84 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| NumAcc1 (n = 3, dificultad baja) | media | `10000002.0` | `10000002` | coincidencia exacta | error relativo ≤ 1 × 10⁻¹² | cumple |
| NumAcc1 (n = 3, dificultad baja) | desviación típica | `1.0` | `1` | coincidencia exacta | error relativo ≤ 1 × 10⁻¹² | cumple |
| NumAcc2 (n = 1001, dificultad media) | media | `1.2` | `1.2` | error relativo 3.7 × 10⁻¹⁷; 16.43 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| NumAcc2 (n = 1001, dificultad media) | desviación típica | `0.09999999999999998` | `0.1` | error relativo 2.2 × 10⁻¹⁶; 15.65 cifras correctas | error relativo ≤ 1 × 10⁻¹² | cumple |
| NumAcc3 (n = 1001, dificultad media) | media | `1000000.2000000001` | `1000000.2` | error relativo 7.0 × 10⁻¹⁷; 16.16 cifras correctas | sin criterio en la Tabla 29 | informativa |
| NumAcc3 (n = 1001, dificultad media) | desviación típica | `0.1000000000349246` | `0.1` | error relativo 3.5 × 10⁻¹⁰; 9.46 cifras correctas | ≥ 9 cifras correctas | cumple |
| NumAcc4 (n = 1001, dificultad alta) | media | `10000000.200000001` | `10000000.2` | error relativo 1.1 × 10⁻¹⁶; 15.95 cifras correctas | sin criterio en la Tabla 29 | informativa |
| NumAcc4 (n = 1001, dificultad alta) | desviación típica | `0.10000000055879354` | `0.1` | error relativo 5.6 × 10⁻⁹; 8.25 cifras correctas | ≥ 8 cifras correctas | cumple |

En NumAcc3 y NumAcc4, la Tabla 29 solo fija criterio para la desviación típica: cifras correctas, 9 en NumAcc3 y 8 en NumAcc4. Su media se muestra a título informativo. En NumAcc4, 8.25 cifras es el máximo alcanzable en doble precisión con esos datos.

## Nivel 2 · Referencia independiente: SciPy y R

**Muestra.** 500 conjuntos generados con la semilla 20260913, de 1 a 10 000 celdas (tamaños log-uniformes hasta 10 000): 228 con valores repetidos, 235 con valores ausentes y 149 sin lo uno ni lo otro. En total, 540 914 observaciones válidas y 32 331 celdas ausentes. Órdenes de cuantil: 0, 0.01, 0.07, 1/3, 0.5, 0.9, 0.99, 1; percentiles: 1, 5, 33.3, 90, 99.

**Criterio.** Error relativo no superior a 1 × 10⁻¹⁰ frente a cada referencia (apartado 7.3.2). Los recuentos, el mínimo, el máximo y las modas se exigen idénticos. Un resultado «no calculable» solo concuerda con NaN en SciPy o NA en R, y con una referencia nula se exige igualdad exacta. Las medidas de posición se comparan con los dos métodos de cuantil. R recibe los mismos dobles en binario, sin pasar por texto decimal.

**Asimetría y curtosis con valor exacto nulo.** Son las únicas medidas del nivel que pueden valer cero con datos que varían: dos valores distintos, o datos simétricos. Frente a un cero exacto, el error relativo no está definido para ninguna implementación en coma flotante: SciPy y R devuelven ruido de redondeo, y no coinciden ni entre sí. La batería decide qué conjuntos tienen el valor exacto nulo en aritmética racional, y en ellos exige que el motor quede al menos tan cerca del cero como cada referencia; si la referencia da el cero exacto, el motor tiene que darlo.

**Pruebas de normalidad (ERS v1.8).** El estadístico y el valor p de Shapiro-Wilk, de Anderson-Darling y de Kolmogórov-Smirnov con la corrección de Lilliefors, y los cuantiles teóricos del gráfico Q-Q (Anexo A.8), se contrastan con R: `shapiro.test`, `ad.test` y `lillie.test` del paquete nortest, y `qnorm(ppoints(n))`. SciPy cuenta para A², D y los cuantiles teóricos. No cuenta para Shapiro-Wilk, que calcula en parte en precisión simple: su discrepancia se muestra a título informativo. Y no tiene el valor p de Anderson-Darling de D'Agostino y Stephens, que interpola en tablas, ni el de Lilliefors. Fuera del dominio de cada prueba —Shapiro-Wilk, de 3 a 5000 datos; Anderson-Darling, desde 8; Kolmogórov-Smirnov, desde 5— o sin variación, la prueba no es calculable en las tres implementaciones.

| Medida | Comparaciones | Error máximo frente a SciPy | Error máximo frente a R | Criterio | Resultado |
|---|---:|---|---|---|---|
| Casos válidos | 500 | idéntico | idéntico | igualdad exacta | cumple |
| Casos omitidos | 500 | idéntico | idéntico | igualdad exacta | cumple |
| Suma | 500 | 4.0 × 10⁻¹⁶ | idéntico | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Media | 500 | 3.6 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Mediana | 500 | idéntico | idéntico | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Moda | 500 | idéntico | idéntico | igualdad exacta | cumple |
| Mínimo | 500 | idéntico | idéntico | igualdad exacta | cumple |
| Máximo | 500 | idéntico | idéntico | igualdad exacta | cumple |
| Rango | 500 | idéntico | idéntico | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Varianza (n − 1) | 500 | 4.0 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Varianza (n) | 500 | 4.1 × 10⁻¹⁶ | 2.9 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Desviación típica (n − 1) | 500 | 3.0 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Desviación típica (n) | 500 | 2.2 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Coeficiente de variación (n − 1) | 500 | 6.1 × 10⁻¹⁶ | 4.8 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Coeficiente de variación (n) | 500 | 5.8 × 10⁻¹⁶ | 4.6 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Error típico de la media | 500 | 3.3 × 10⁻¹⁶ | 3.0 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Coeficiente de asimetría | 500 | 2.1 × 10⁻¹² | 1.8 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰; con valor exacto nulo, al menos tan cerca de cero como la referencia | cumple |
| Coeficiente de curtosis | 500 | 2.2 × 10⁻¹² | 2.2 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰; con valor exacto nulo, al menos tan cerca de cero como la referencia | cumple |
| Primer cuartil · tipo 7 | 500 | 2.2 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Segundo cuartil · tipo 7 | 500 | idéntico | idéntico | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Tercer cuartil · tipo 7 | 500 | 2.2 × 10⁻¹⁶ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Rango intercuartílico · tipo 7 | 500 | 5.2 × 10⁻¹⁴ | 5.2 × 10⁻¹⁴ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Cuantiles (8 órdenes) · tipo 7 | 4 000 | 6.4 × 10⁻¹⁵ | 3.7 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Percentiles (5 órdenes) · tipo 7 | 2 500 | 6.4 × 10⁻¹⁵ | 3.7 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Primer cuartil · tipo 6 | 500 | 9.2 × 10⁻¹⁶ | 9.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Segundo cuartil · tipo 6 | 500 | idéntico | idéntico | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Tercer cuartil · tipo 6 | 500 | 2.1 × 10⁻¹⁶ | 2.1 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Rango intercuartílico · tipo 6 | 500 | 1.7 × 10⁻¹⁴ | 1.7 × 10⁻¹⁴ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Cuantiles (8 órdenes) · tipo 6 | 4 000 | 8.0 × 10⁻¹⁵ | 2.6 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Percentiles (5 órdenes) · tipo 6 | 2 500 | 8.0 × 10⁻¹⁵ | 2.2 × 10⁻¹⁶ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Shapiro-Wilk · W | 500 | 1.4 × 10⁻⁹ (informativo) | 1.8 × 10⁻¹⁵ | error relativo ≤ 1 × 10⁻¹⁰ frente a R | cumple |
| Shapiro-Wilk · valor p | 500 | 1.0 × 10⁰ (informativo) | 4.9 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰ frente a R | cumple |
| Anderson-Darling · A² | 500 | 7.7 × 10⁻¹² | 4.4 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Anderson-Darling · valor p | 500 | sin equivalente en SciPy | 5.2 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰ frente a R | cumple |
| Kolmogórov-Smirnov (Lilliefors) · D | 500 | 1.7 × 10⁻¹³ | 6.6 × 10⁻¹⁴ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |
| Kolmogórov-Smirnov (Lilliefors) · valor p | 500 | sin equivalente en SciPy | 1.4 × 10⁻¹² | error relativo ≤ 1 × 10⁻¹⁰ frente a R | cumple |
| Gráfico Q-Q · cuantiles teóricos | 540 840 | idéntico | 1.0 × 10⁻¹⁵ | error relativo ≤ 1 × 10⁻¹⁰ | cumple |

### Valor exacto nulo

| Medida | Conjuntos con valor exacto nulo | Mayor valor absoluto del motor | De SciPy | De R | Resultado |
|---|---:|---|---|---|---|
| Coeficiente de asimetría | 21 | 5.4 × 10⁻¹⁷ | 2.0 × 10⁻¹⁴ | 2.0 × 10⁻¹⁴ | cumple |
| Coeficiente de curtosis | 0 | 0 | 0 | 0 | cumple |

### Funciones de referencia

| Medida | SciPy o NumPy | R |
|---|---|---|
| Casos válidos | `scipy.stats.describe` | `length` |
| Casos omitidos | `numpy.isnan` | `sum(is.na(x))` |
| Suma | `numpy.sum` | `sum` |
| Media | `scipy.stats.describe` | `mean` |
| Mediana | `numpy.median` | `median` |
| Moda | `numpy.unique` | `tabulate` |
| Mínimo | `scipy.stats.describe` | `min` |
| Máximo | `scipy.stats.describe` | `max` |
| Rango | `numpy.ptp` | `diff(range(x))` |
| Varianza (n − 1) | `scipy.stats.describe` | `var` |
| Varianza (n) | `scipy.stats.describe(ddof=0)` | `var · (n − 1) / n` |
| Desviación típica (n − 1) | `scipy.stats.tstd` | `sd` |
| Desviación típica (n) | `scipy.stats.tstd(ddof=0)` | `√(var · (n − 1) / n)` |
| Coeficiente de variación (n − 1) | `scipy.stats.variation(ddof=1)` | `sd / mean · 100` |
| Coeficiente de variación (n) | `scipy.stats.variation(ddof=0)` | `√(var · (n − 1) / n) / mean · 100` |
| Error típico de la media | `scipy.stats.sem` | `sd / √n` |
| Coeficiente de asimetría | `scipy.stats.skew(bias=True)` | `mean(d²·d) / mean(d²)^(3/2)` |
| Coeficiente de curtosis | `scipy.stats.kurtosis(fisher=True, bias=True)` | `mean(d²·d²) / mean(d²)² − 3` |
| Primer cuartil · tipo 7 | `scipy.stats.mstats.mquantiles(alphap=1, betap=1)` | `quantile(type = 7)` |
| Segundo cuartil · tipo 7 | `scipy.stats.mstats.mquantiles(alphap=1, betap=1)` | `quantile(type = 7)` |
| Tercer cuartil · tipo 7 | `scipy.stats.mstats.mquantiles(alphap=1, betap=1)` | `quantile(type = 7)` |
| Rango intercuartílico · tipo 7 | `scipy.stats.iqr(interpolation='linear')` | `IQR(type = 7)` |
| Cuantiles (8 órdenes) · tipo 7 | `scipy.stats.mstats.mquantiles(alphap=1, betap=1)` | `quantile(type = 7)` |
| Percentiles (5 órdenes) · tipo 7 | `scipy.stats.mstats.mquantiles(alphap=1, betap=1)` | `quantile(type = 7)` |
| Primer cuartil · tipo 6 | `scipy.stats.mstats.mquantiles(alphap=0, betap=0)` | `quantile(type = 6)` |
| Segundo cuartil · tipo 6 | `scipy.stats.mstats.mquantiles(alphap=0, betap=0)` | `quantile(type = 6)` |
| Tercer cuartil · tipo 6 | `scipy.stats.mstats.mquantiles(alphap=0, betap=0)` | `quantile(type = 6)` |
| Rango intercuartílico · tipo 6 | `scipy.stats.iqr(interpolation='weibull')` | `IQR(type = 6)` |
| Cuantiles (8 órdenes) · tipo 6 | `scipy.stats.mstats.mquantiles(alphap=0, betap=0)` | `quantile(type = 6)` |
| Percentiles (5 órdenes) · tipo 6 | `scipy.stats.mstats.mquantiles(alphap=0, betap=0)` | `quantile(type = 6)` |
| Shapiro-Wilk · W | `scipy.stats.shapiro` | `shapiro.test` |
| Shapiro-Wilk · valor p | `scipy.stats.shapiro` | `shapiro.test` |
| Anderson-Darling · A² | `scipy.stats.anderson` | `nortest::ad.test` |
| Anderson-Darling · valor p | `—` | `nortest::ad.test` |
| Kolmogórov-Smirnov (Lilliefors) · D | `scipy.stats.kstest sobre (x − x̄)/s` | `nortest::lillie.test` |
| Kolmogórov-Smirnov (Lilliefors) · valor p | `—` | `nortest::lillie.test` |
| Gráfico Q-Q · cuantiles teóricos | `scipy.stats.norm.ppf(ppoints)` | `qnorm(ppoints(n))` |

SciPy no tiene función propia para la suma, la mediana, la moda ni el rango; para esas medidas se usa NumPy. R no trae varianza poblacional, error típico ni coeficiente de variación, que se obtienen de `var` y `sd` como es habitual en R. Tampoco trae asimetría ni curtosis: se calculan en R base con los momentos centrales divididos entre n, sobre d = x − mean(x), como fija el Anexo A.7. Anderson-Darling y Lilliefors son del paquete nortest, de CRAN, el único que la referencia necesita fuera de la instalación base.

## Nivel 3 · Anexo B de la ERS v1.8

Conjuntos de las Tablas 35 y 42 y, en la Tabla 45, dos del NIST. Criterio del Anexo B: coincidencia hasta el sexto decimal, que se comprueba comparando el valor redondeado a seis decimales, o a los que muestre la tabla, con el texto de la ERS.

| Tabla | Medida | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| Tabla 36 | Casos válidos | 24 | 24 | cumple |
| Tabla 36 | Casos omitidos | 0 | 0 | cumple |
| Tabla 36 | Suma | 1779 | 1779 | cumple |
| Tabla 36 | Media aritmética | 74.125000 | 74.125000 | cumple |
| Tabla 36 | Mediana | 73.500000 | 73.500000 | cumple |
| Tabla 36 | Moda | 68 | 68 | cumple |
| Tabla 36 | Varianza muestral | 175.418478 | 175.418478 | cumple |
| Tabla 36 | Desviación típica muestral | 13.244564 | 13.244564 | cumple |
| Tabla 36 | Varianza poblacional | 168.109375 | 168.109375 | cumple |
| Tabla 36 | Desviación típica poblacional | 12.965700 | 12.965700 | cumple |
| Tabla 36 | Mínimo | 32 | 32 | cumple |
| Tabla 36 | Máximo | 95 | 95 | cumple |
| Tabla 36 | Rango | 63 | 63 | cumple |
| Tabla 36 | Primer cuartil (tipo 7) | 68.000000 | 68.000000 | cumple |
| Tabla 36 | Segundo cuartil (tipo 7) | 73.500000 | 73.500000 | cumple |
| Tabla 36 | Tercer cuartil (tipo 7) | 83.500000 | 83.500000 | cumple |
| Tabla 36 | Rango intercuartílico (tipo 7) | 15.500000 | 15.500000 | cumple |
| Tabla 36 | Primer cuartil (tipo 6) | 68.000000 | 68.000000 | cumple |
| Tabla 36 | Tercer cuartil (tipo 6) | 84.500000 | 84.500000 | cumple |
| Tabla 36 | Rango intercuartílico (tipo 6) | 16.500000 | 16.500000 | cumple |
| Tabla 36 | Coeficiente de variación | 17.867877 % | 17.867877 % | cumple |
| Tabla 36 | Error típico de la media | 2.703535 | 2.703535 | cumple |
| Tabla 36 | Coeficiente de asimetría | −1.098989 | −1.098989 | cumple |
| Tabla 36 | Coeficiente de curtosis | 2.388923 | 2.388923 | cumple |
| Tabla 37 | Vallado inferior | 44.750000 | 44.750000 | cumple |
| Tabla 37 | Vallado superior | 106.750000 | 106.750000 | cumple |
| Tabla 37 | Bigote inferior | 59 | 59 | cumple |
| Tabla 37 | Bigote superior | 95 | 95 | cumple |
| Tabla 37 | Valores atípicos | { 32 } | { 32 } | cumple |
| Tabla 38 | Número de clases | 5 | 5 | cumple |
| Tabla 38 | Clase [30, 45) | [30, 45) · 37.5 · 1 · 0.0417 · 1 · 0.0417 | [30, 45) · 37.5 · 1 · 0.0417 · 1 · 0.0417 | cumple |
| Tabla 38 | Clase [45, 60) | [45, 60) · 52.5 · 1 · 0.0417 · 2 · 0.0833 | [45, 60) · 52.5 · 1 · 0.0417 · 2 · 0.0833 | cumple |
| Tabla 38 | Clase [60, 75) | [60, 75) · 67.5 · 11 · 0.4583 · 13 · 0.5417 | [60, 75) · 67.5 · 11 · 0.4583 · 13 · 0.5417 | cumple |
| Tabla 38 | Clase [75, 90) | [75, 90) · 82.5 · 8 · 0.3333 · 21 · 0.8750 | [75, 90) · 82.5 · 8 · 0.3333 · 21 · 0.8750 | cumple |
| Tabla 38 | Clase [90, 105] | [90, 105] · 97.5 · 3 · 0.1250 · 24 · 1.0000 | [90, 105] · 97.5 · 3 · 0.1250 · 24 · 1.0000 | cumple |
| Tabla 39 | Número de categorías | 5 | 5 | cumple |
| Tabla 39 | Categoría Administración | Administración · 8 · 0.3333 · 8 · 0.3333 | Administración · 8 · 0.3333 · 8 · 0.3333 | cumple |
| Tabla 39 | Categoría Filosofía | Filosofía · 6 · 0.2500 · 14 · 0.5833 | Filosofía · 6 · 0.2500 · 14 · 0.5833 | cumple |
| Tabla 39 | Categoría Ciencia y Tecnología | Ciencia y Tecnología · 5 · 0.2083 · 19 · 0.7917 | Ciencia y Tecnología · 5 · 0.2083 · 19 · 0.7917 | cumple |
| Tabla 39 | Categoría Medicina | Medicina · 3 · 0.1250 · 22 · 0.9167 | Medicina · 3 · 0.1250 · 22 · 0.9167 | cumple |
| Tabla 39 | Categoría Diseño | Diseño · 2 · 0.0833 · 24 · 1.0000 | Diseño · 2 · 0.0833 · 24 · 1.0000 | cumple |
| Tabla 39 | Suma de hᵢ redondeadas a 4 decimales (RF-FRE-07) | 0.9999 | 0.9999 | cumple |
| Tabla 39 | Total presentado (RF-FRE-07) | 1.0000, con constancia del ajuste | 1.0000, con constancia del ajuste | cumple |
| Tabla 39 | Moda de Facultad (B.5) | Administración | Administración | cumple |
| Tabla 40 | M-1 · valor sin redondear | 384.145882 | 384.145882 | cumple |
| Tabla 40 | M-1 · valor exigido | 385 | 385 | cumple |
| Tabla 40 | M-1 · z | 1.959964 | 1.959964 | cumple |
| Tabla 40 | M-2 · valor sin redondear | 367.576987 | 367.576987 | cumple |
| Tabla 40 | M-2 · valor exigido | 368 | 368 | cumple |
| Tabla 40 | M-2 · corrección aplicada | sí | sí | cumple |
| Tabla 40 | M-2 · n < 385 | sí | sí | cumple |
| Tabla 40 | M-3 · valor sin redondear | 216.082059 | 216.082059 | cumple |
| Tabla 40 | M-3 · valor exigido | 217 | 217 | cumple |
| Tabla 40 | M-3 · z | 1.959964 | 1.959964 | cumple |
| Tabla 40 | M-4 · valor sin redondear | 210.749306 | 210.749306 | cumple |
| Tabla 40 | M-4 · valor exigido | 211 | 211 | cumple |
| Tabla 40 | M-4 · corrección aplicada | sí | sí | cumple |
| Tabla 40 | M-4 · n < 217 | sí | sí | cumple |
| Tabla 40 | M-5 · valor sin redondear | E = 0.050009 | E = 0.050009 | cumple |
| Tabla 40 | M-5 · valor exigido | 5.0009 % | 5.0009 % | cumple |
| Tabla 40 | M-5 · coherente con M-1: E(384) > 0.05 ≥ E(385) | sí | sí | cumple |
| Tabla 43 | Número de categorías | 5 | 5 | cumple |
| Tabla 43 | Categoría Muy baja | Muy baja · 1 · 0.0833 · 1 · 0.0833 | Muy baja · 1 · 0.0833 · 1 · 0.0833 | cumple |
| Tabla 43 | Categoría Baja | Baja · 2 · 0.1667 · 3 · 0.2500 | Baja · 2 · 0.1667 · 3 · 0.2500 | cumple |
| Tabla 43 | Categoría Media | Media · 3 · 0.2500 · 6 · 0.5000 | Media · 3 · 0.2500 · 6 · 0.5000 | cumple |
| Tabla 43 | Categoría Alta | Alta · 4 · 0.3333 · 10 · 0.8333 | Alta · 4 · 0.3333 · 10 · 0.8333 | cumple |
| Tabla 43 | Categoría Muy alta | Muy alta · 2 · 0.1667 · 12 · 1.0000 | Muy alta · 2 · 0.1667 · 12 · 1.0000 | cumple |
| Tabla 44 | Casos válidos | 12 | 12 | cumple |
| Tabla 44 | Casos omitidos | 1 | 1 | cumple |
| Tabla 44 | Moda | Alta | Alta | cumple |
| Tabla 44 | Mínimo | Muy baja | Muy baja | cumple |
| Tabla 44 | Máximo | Muy alta | Muy alta | cumple |
| Tabla 44 | Primer cuartil | Baja | Baja | cumple |
| Tabla 44 | Mediana | Media | Media | cumple |
| Tabla 44 | Tercer cuartil | Alta | Alta | cumple |
| Tabla 44 | Percentil 90 | Muy alta | Muy alta | cumple |
| Tabla 44 | Caja: bigote inferior | Muy baja | Muy baja | cumple |
| Tabla 44 | Caja: bigote superior | Muy alta | Muy alta | cumple |
| Tabla 44 | Caja: valores atípicos | no se calculan | no se calculan | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Shapiro-Wilk · W | 0.916482 | 0.916482 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Shapiro-Wilk · valor p | 0.048860 | 0.048860 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Shapiro-Wilk · rechaza la normalidad con α = 0.05 | sí | sí | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Anderson-Darling · A² | 0.445520 | 0.445520 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Anderson-Darling · valor p | 0.259445 | 0.259445 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Anderson-Darling · rechaza la normalidad con α = 0.05 | no | no | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Kolmogórov-Smirnov · D | 0.128637 | 0.128637 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Kolmogórov-Smirnov · valor p | 0.384232 | 0.384232 | cumple |
| Tabla 45 | Puntaje (Tabla 35) · Kolmogórov-Smirnov · rechaza la normalidad con α = 0.05 | no | no | cumple |
| Tabla 45 | Puntaje (Tabla 35) · pruebas recomendadas | Shapiro-Wilk | Shapiro-Wilk | cumple |
| Tabla 45 | Mavro (NIST) · Shapiro-Wilk · W | 0.900797 | 0.900797 | cumple |
| Tabla 45 | Mavro (NIST) · Shapiro-Wilk · valor p | 0.000511 | 0.000511 | cumple |
| Tabla 45 | Mavro (NIST) · Shapiro-Wilk · rechaza la normalidad con α = 0.05 | sí | sí | cumple |
| Tabla 45 | Mavro (NIST) · Anderson-Darling · A² | 1.668465 | 1.668465 | cumple |
| Tabla 45 | Mavro (NIST) · Anderson-Darling · valor p | 0.000241 | 0.000241 | cumple |
| Tabla 45 | Mavro (NIST) · Anderson-Darling · rechaza la normalidad con α = 0.05 | sí | sí | cumple |
| Tabla 45 | Mavro (NIST) · Kolmogórov-Smirnov · D | 0.144601 | 0.144601 | cumple |
| Tabla 45 | Mavro (NIST) · Kolmogórov-Smirnov · valor p | 0.010646 | 0.010646 | cumple |
| Tabla 45 | Mavro (NIST) · Kolmogórov-Smirnov · rechaza la normalidad con α = 0.05 | sí | sí | cumple |
| Tabla 45 | Mavro (NIST) · pruebas recomendadas | Anderson-Darling | Anderson-Darling | cumple |
| Tabla 45 | Michelso (NIST) · Shapiro-Wilk · W | 0.988074 | 0.988074 | cumple |
| Tabla 45 | Michelso (NIST) · Shapiro-Wilk · valor p | 0.513704 | 0.513704 | cumple |
| Tabla 45 | Michelso (NIST) · Shapiro-Wilk · rechaza la normalidad con α = 0.05 | no | no | cumple |
| Tabla 45 | Michelso (NIST) · Anderson-Darling · A² | 0.460764 | 0.460764 | cumple |
| Tabla 45 | Michelso (NIST) · Anderson-Darling · valor p | 0.254957 | 0.254957 | cumple |
| Tabla 45 | Michelso (NIST) · Anderson-Darling · rechaza la normalidad con α = 0.05 | no | no | cumple |
| Tabla 45 | Michelso (NIST) · Kolmogórov-Smirnov · D | 0.083424 | 0.083424 | cumple |
| Tabla 45 | Michelso (NIST) · Kolmogórov-Smirnov · valor p | 0.082890 | 0.082890 | cumple |
| Tabla 45 | Michelso (NIST) · Kolmogórov-Smirnov · rechaza la normalidad con α = 0.05 | no | no | cumple |
| Tabla 45 | Michelso (NIST) · pruebas recomendadas | Anderson-Darling, Kolmogórov-Smirnov | Anderson-Darling, Kolmogórov-Smirnov | cumple |
| Tabla 45 | Puntaje (Tabla 35) · primer cuantil teórico del gráfico Q-Q | −2.036834 | −2.036834 | cumple |

## Sensibilidad de la batería

Una batería que no puede fallar no demuestra nada. En cada ejecución se le presentan dos motores defectuosos y se anota qué comprobaciones los rechazan. Si alguno pasara, las pruebas de la batería fallarían.

| Motor defectuoso | Lo rechazan |
|---|---|
| Desviación típica por suma de cuadrados, √((Σx² − (Σx)²/n) / (n − 1)), con suma secuencial (sum) | nivel 1: Mavro, Michelso y NumAcc4 |
| Desviación típica por suma de cuadrados, √((Σx² − (Σx)²/n) / (n − 1)), con suma exactamente redondeada (math.fsum) | nivel 1: Mavro, Michelso y NumAcc4 |
| Desviación típica por suma de cuadrados, √((Σx² − (Σx)²/n) / (n − 1)), con suma por pares (numpy.sum) | nivel 1: Mavro, Michelso, NumAcc3 y NumAcc4 |
| Tercer cuartil del tipo 6 cuando se pide el del tipo 7, sobre 40 conjuntos | nivel 2: Tercer cuartil · tipo 7 |

La fórmula por suma de cuadrados la rechazan Mavro, Michelso y NumAcc4 con cualquier forma de sumar, pero NumAcc3 solo con alguna: su resultado depende de cómo se acumulen las sumas, y con algunas formas los errores de redondeo se compensan. Es lo que recoge la nota de la Tabla 29 de la ERS.

## Fuera del veredicto

- **Tabla 41, casos negativos.** No forma parte de esta batería, que contrasta valores: el prompt E-09 la limita a las Tablas 36 a 40, y sus nueve casos se comprueban con la misma tarea en `tests/validation/test_casos_negativos.py`. La batería añade la moda de Facultad del Anexo B.5 y las Tablas 43 y 44 del B.8, que tienen el mismo carácter de valores esperados.

## Cómo reproducirlo

```bash
python tasks.py validar
```

Hace falta R 4 o posterior: la batería busca `Rscript` en la variable de entorno `RSCRIPT`, en el `PATH` y, en Windows, en la instalación por defecto. Sin R, el nivel 2 falla en lugar de omitirse, porque el apartado 7.3.2 exige las dos referencias. La semilla es fija: dos ejecuciones con las mismas versiones producen las mismas cifras.
