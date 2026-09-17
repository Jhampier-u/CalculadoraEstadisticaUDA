# Referencia independiente en R para el nivel 2 de la batería de validación
# (apartado 7.3.2 de la ERS). Lo invoca tests/validation/bateria.py; no depende
# de ningún paquete fuera de la instalación base de R.
#
#   Rscript --vanilla referencia.R <entrada.bin> <salida.tsv>
#
# La entrada es binaria, en little-endian, para que R lea exactamente los mismos
# números de doble precisión que el motor, sin pasar por texto decimal:
#
#   int32   número de conjuntos k
#   int32   k tamaños, en celdas (ausentes incluidas)
#   int32   número de órdenes de cuantil, y a continuación esos órdenes en float64
#   int32   número de percentiles, y a continuación esos percentiles en float64
#   float64 todas las celdas, conjunto tras conjunto; NaN marca un ausente
#
# La salida empieza con una línea de comentario con la versión de R y sigue
# con una línea por conjunto y medida: índice, clave y valores
# separados por espacios con 17 cifras significativas, que bastan para
# reconstruir el número exacto. NA marca un valor no calculable y la moda de un
# conjunto sin repeticiones sale sin valores.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2L) stop("uso: Rscript referencia.R <entrada.bin> <salida.tsv>")

entrada <- file(args[[1L]], "rb")
entero <- function(n) readBin(entrada, "integer", n = n, size = 4L, endian = "little")
real <- function(n) readBin(entrada, "double", n = n, size = 8L, endian = "little")
k <- entero(1L)
tamanos <- entero(k)
ordenes <- real(entero(1L))
percentiles <- real(entero(1L))
celdas <- real(sum(tamanos))
sobrante <- readBin(entrada, "raw", n = 1L)
close(entrada)
if (length(celdas) != sum(tamanos) || length(sobrante) != 0L) {
  stop("la entrada no tiene el tamaño que declara su cabecera")
}

texto <- function(v) {
  if (length(v) == 0L) return("")
  paste(ifelse(is.na(v), "NA", sprintf("%.17g", as.double(v))), collapse = " ")
}

lineas <- vector("list", k)
inicio <- 0L
for (i in seq_len(k)) {
  x <- celdas[inicio + seq_len(tamanos[[i]])]
  inicio <- inicio + tamanos[[i]]
  y <- x[!is.na(x)]
  n <- length(y)

  media <- mean(y)
  varianza <- if (n > 1L) var(y) else NA_real_
  desviacion <- if (n > 1L) sd(y) else NA_real_
  # R no trae varianza poblacional: se obtiene de la muestral, como es habitual.
  varianza_n <- if (n > 1L) var(y) * (n - 1) / n else 0
  distintos <- sort(unique(y))
  frecuencias <- tabulate(match(y, distintos), nbins = length(distintos))
  moda <- if (max(frecuencias) > 1L) distintos[frecuencias == max(frecuencias)] else numeric(0)
  # Anexo A.7: R base no trae asimetría ni curtosis. Se calculan con los momentos centrales
  # divididos entre n, m_r = mean(d^r) con d = y - mean(y), y las potencias como productos, las
  # mismas operaciones que el motor y que SciPy. Sin variación, m2 = 0 y no hay coeficiente.
  d <- y - media
  d2 <- d * d
  m2 <- mean(d2)
  asimetria <- if (n > 0L && m2 > 0) mean(d2 * d) / (m2 * sqrt(m2)) else NA_real_
  curtosis <- if (n > 0L && m2 > 0) mean(d2 * d2) / (m2 * m2) - 3 else NA_real_

  medidas <- list(
    n = n,
    n_omitido = sum(is.na(x)),
    suma = sum(y),
    media = media,
    mediana = median(y),
    moda = moda,
    minimo = min(y),
    maximo = max(y),
    rango = diff(range(y)),
    varianza_muestral = varianza,
    varianza_poblacional = varianza_n,
    desv_tipica_muestral = desviacion,
    desv_tipica_poblacional = sqrt(varianza_n),
    cv_muestral = desviacion / media * 100,
    cv_poblacional = sqrt(varianza_n) / media * 100,
    error_tipico = desviacion / sqrt(n),
    asimetria = asimetria,
    curtosis = curtosis
  )
  for (tipo in c(7L, 6L)) {
    sufijo <- paste0("_t", tipo)
    cuartiles <- quantile(y, probs = c(0.25, 0.5, 0.75), type = tipo, names = FALSE)
    medidas[[paste0("q1", sufijo)]] <- cuartiles[[1L]]
    medidas[[paste0("q2", sufijo)]] <- cuartiles[[2L]]
    medidas[[paste0("q3", sufijo)]] <- cuartiles[[3L]]
    medidas[[paste0("ric", sufijo)]] <- IQR(y, type = tipo)
    medidas[[paste0("cuantil", sufijo)]] <- quantile(y, probs = ordenes, type = tipo, names = FALSE)
    medidas[[paste0("percentil", sufijo)]] <-
      quantile(y, probs = percentiles / 100, type = tipo, names = FALSE)
  }
  lineas[[i]] <- paste(i - 1L, names(medidas), vapply(medidas, texto, ""), sep = "\t")
}

writeLines(c(paste("#", R.version.string), unlist(lineas)), args[[2L]], useBytes = TRUE)
