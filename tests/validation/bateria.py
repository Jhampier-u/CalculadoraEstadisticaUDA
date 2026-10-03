"""Batería de validación numérica: apartados 7.3.1 y 7.3.2 y Anexo B de la ERS.

Tres niveles, cada uno con su referencia:

* **Nivel 1.** Valores certificados del NIST StRD (Tabla 29).
* **Nivel 2.** Dos implementaciones independientes, SciPy y R, sobre 500
  conjuntos generados con semilla fija y con los dos métodos de cuantil.
* **Nivel 3.** El juego propio del Anexo B: Tablas 36 a 40, la moda de Facultad
  del B.5, desde la v1.1 las Tablas 43 y 44 de la escala ordinal y, desde la v1.8,
  la Tabla 45 de las pruebas de normalidad.

Desde la v1.8, el nivel 2 contrasta también las tres pruebas de normalidad y el
gráfico Q-Q (Anexo A.8) con R: ``stats::shapiro.test``, ``nortest::ad.test``,
``nortest::lillie.test`` y ``qnorm(ppoints(n))``. SciPy cuenta solo donde es una
referencia válida: calcula Shapiro-Wilk en parte en precisión simple, y no tiene
el valor p de Anderson-Darling de D'Agostino y Stephens ni el de Lilliefors.

Cada nivel produce filas con lo obtenido, la referencia y si se cumple el
criterio. Las pruebas exigen que no falle ninguna y el informe muestra esas
mismas filas, de modo que no puede decir algo distinto de lo que se ha
comprobado. :func:`resultados` calcula los tres niveles una sola vez por sesión
y deja el informe en ``informes/validacion-numerica.md``.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import datetime
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt
from nist import NOMBRES, leer
from scipy import stats
from scipy.stats import mstats

from core.boxplot import box_plot, ordinal_box_plot
from core.descriptive import (
    count,
    cv,
    kurtosis,
    mean,
    median,
    missing_count,
    mode,
    skewness,
    standard_error,
    std_dev,
    total,
    value_range,
    variance,
)
from core.frequency import RELATIVE_DECIMALS, frequency_table
from core.models import (
    CalcOptions,
    OrdinalBoxPlot,
    QuantileType,
    Result,
    ResultValue,
    Scale,
    Variable,
    VarianceBasis,
)
from core.normality import normality_test, qq_plot
from core.position import iqr, maximum, minimum, percentile, quantile, quartile
from core.sampling import (
    margin_of_error_for_proportion,
    sample_size_for_mean,
    sample_size_for_proportion,
)

VERSION_ERS = "1.8"
"""Versión de la ERS cuyos criterios y valores esperados aplica la batería."""

TIPO_7 = CalcOptions()
TIPO_6 = CalcOptions(quantile_type=QuantileType.TYPE_6)
MUESTRAL = CalcOptions()
POBLACIONAL = CalcOptions(variance_basis=VarianceBasis.POPULATION)

_SUPERINDICES = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def cientifico(valor: float) -> str:
    """Notación científica legible, como la de la ERS: ``5.9 × 10⁻¹⁶``."""
    if valor == 0:
        return "0"
    mantisa, exponente = f"{valor:.1e}".split("e")
    return f"{mantisa} × 10{str(int(exponente)).translate(_SUPERINDICES)}"


@dataclass(frozen=True)
class Fila:
    """Una comprobación de los niveles 1 y 3."""

    grupo: str
    """Conjunto del NIST o tabla del Anexo B."""

    medida: str
    obtenido: str
    referencia: str
    medicion: str
    """Qué se ha medido: error relativo, cifras correctas o coincidencia."""

    criterio: str | None
    """Criterio de aceptación. ``None`` en las filas solo informativas."""

    cumple: bool | None
    """``None`` en las filas solo informativas, que no cuentan para el veredicto."""

    detalle: str = ""


def _numero(resultado: Result) -> float | None:
    """Valor numérico de un resultado, o ``None`` si no es calculable."""
    valor = resultado.value
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int | float):
        raise TypeError(f"{resultado.key}: se esperaba un número y se obtuvo {valor!r}.")
    return float(valor)


def _obligatorio(resultado: Result) -> float:
    valor = _numero(resultado)
    if valor is None:
        raise ValueError(f"{resultado.key} no es calculable: {resultado.not_computable_reason}")
    return valor


# ═══════════════════════════ nivel 1: NIST StRD ═══════════════════════════

TOLERANCIA_NIST = Fraction(1, 10**12)
"""Error relativo máximo de la Tabla 29 para los conjuntos de dificultad normal."""

CIFRAS_EXIGIDAS = {"NumAcc3": 9, "NumAcc4": 8}
"""Cifras significativas correctas exigidas en la desviación típica (Tabla 29)."""

Estimador = Callable[[tuple[float, ...]], float]


def media_del_motor(datos: tuple[float, ...]) -> float:
    return _obligatorio(mean(Variable(name="NIST", scale=Scale.METRIC, values=datos)))


def desviacion_del_motor(datos: tuple[float, ...]) -> float:
    return _obligatorio(std_dev(Variable(name="NIST", scale=Scale.METRIC, values=datos)))


def error_frente_a_certificado(obtenido: float, certificado: str) -> Fraction:
    """Error relativo en aritmética racional exacta, sin redondeo propio."""
    referencia = Fraction(certificado)
    return abs(Fraction(obtenido) - referencia) / abs(referencia)


def cifras_correctas(error: Fraction) -> float:
    """Log relative error (LRE) del NIST: cifras significativas que coinciden."""
    return math.inf if error == 0 else -math.log10(error)


def nivel1(
    media: Estimador = media_del_motor, desviacion: Estimador = desviacion_del_motor
) -> tuple[Fila, ...]:
    """Contrasta la media y la desviación típica con los valores certificados.

    Los estimadores son parámetros para poder demostrar que la batería detecta
    un algoritmo defectuoso, como la fórmula por suma de cuadrados
    (``test_nivel1_nist.py``).
    """
    filas: list[Fila] = []
    for nombre in NOMBRES:
        conjunto = leer(nombre)
        detalle = f"n = {len(conjunto.datos)}"
        if conjunto.dificultad is not None:
            detalle += f", dificultad {conjunto.dificultad}"
        medidas = (
            ("media", media, conjunto.media_certificada),
            ("desviación típica", desviacion, conjunto.desviacion_certificada),
        )
        for medida, estimador, certificado in medidas:
            obtenido = estimador(conjunto.datos)
            error = error_frente_a_certificado(obtenido, certificado)
            cifras = cifras_correctas(error)
            criterio: str | None = None
            cumple: bool | None = None
            if nombre not in CIFRAS_EXIGIDAS:
                criterio, cumple = "error relativo ≤ 1 × 10⁻¹²", error <= TOLERANCIA_NIST
            elif medida == "desviación típica":
                exigidas = CIFRAS_EXIGIDAS[nombre]
                criterio, cumple = f"≥ {exigidas} cifras correctas", cifras >= exigidas
            medicion = (
                "coincidencia exacta"
                if error == 0
                else f"error relativo {cientifico(float(error))}; {cifras:.2f} cifras correctas"
            )
            filas.append(
                Fila(
                    nombre, medida, repr(obtenido), certificado, medicion, criterio, cumple, detalle
                )
            )
    return tuple(filas)


# ═══════════════════════════ nivel 2: SciPy y R ═══════════════════════════

SEMILLA_NIVEL_2 = 20260913
CONJUNTOS_NIVEL_2 = 500
TAMANO_MAXIMO = 10_000
TAMANOS_FIJOS = (1, 2, 3, TAMANO_MAXIMO)
"""Los primeros conjuntos fijan los extremos del intervalo de tamaños."""

TOLERANCIA_NIVEL_2 = 1e-10
ORDENES = (0.0, 0.01, 0.07, 1 / 3, 0.5, 0.9, 0.99, 1.0)
PERCENTILES = (1.0, 5.0, 33.3, 90.0, 99.0)

Valores = tuple[float | None, ...]
"""Valor de una medida: un elemento, varios (cuantiles, modas) o ``None`` si no es calculable."""

Vector = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Conjunto:
    """Un conjunto sintético del nivel 2."""

    celdas: tuple[float | None, ...]
    con_repeticiones: bool
    """Si algún valor válido se repite. Se mide sobre los datos, no se supone."""

    con_ausentes: bool

    @property
    def validos(self) -> tuple[float, ...]:
        return tuple(c for c in self.celdas if c is not None)


def generar_conjuntos(
    cuantos: int = CONJUNTOS_NIVEL_2, semilla: int = SEMILLA_NIVEL_2
) -> tuple[Conjunto, ...]:
    """Conjuntos de 1 a 10 000 celdas, con y sin repeticiones, con y sin ausentes.

    Los tamaños siguen una distribución log-uniforme, para cubrir por igual todos
    los órdenes de magnitud. Los datos son normales con centro entre 10⁻² y 10⁴ y
    desviación entre el 5 % y el 50 % del centro: se trata de medir la
    concordancia entre implementaciones, no de buscar datos mal condicionados,
    que son el cometido del nivel 1. Las repeticiones se obtienen muestreando con
    reemplazo de un repertorio de n/4 valores. Las cuatro combinaciones de
    repeticiones y ausentes se alternan.
    """
    generador = np.random.default_rng(semilla)
    conjuntos: list[Conjunto] = []
    for i in range(cuantos):
        if i < len(TAMANOS_FIJOS):
            n = TAMANOS_FIJOS[i]
        else:
            n = int(np.rint(10 ** generador.uniform(0, 4)))
        centro = 10 ** generador.uniform(-2, 4)
        escala = centro * generador.uniform(0.05, 0.5)
        if i % 4 in (1, 3):
            repertorio = generador.normal(centro, escala, size=max(2, n // 4))
            datos = generador.choice(repertorio, size=n)
        else:
            datos = generador.normal(centro, escala, size=n)

        ausentes = np.zeros(n, dtype=bool)
        if i % 4 in (2, 3) and n >= 2:
            ausentes = generador.random(n) < 0.1
            ausentes[generador.integers(n)] = True
            if ausentes.all():
                ausentes[generador.integers(n)] = False

        celdas = tuple(
            None if ausente else float(valor)
            for valor, ausente in zip(datos, ausentes, strict=True)
        )
        validos = [c for c in celdas if c is not None]
        conjuntos.append(
            Conjunto(
                celdas=celdas,
                con_repeticiones=len(set(validos)) < len(validos),
                con_ausentes=len(validos) < n,
            )
        )
    return tuple(conjuntos)


@dataclass(frozen=True)
class MedidaNivel2:
    clave: str
    etiqueta: str
    exacta: bool
    """Si el criterio es la igualdad exacta: recuentos, extremos observados y modas."""

    funcion_scipy: str
    funcion_r: str
    puede_ser_nula: bool = False
    """Si el valor exacto puede ser cero con datos que varían: la asimetría y la curtosis.

    Con un valor exacto nulo, el error relativo no está definido para ninguna implementación en
    coma flotante (:func:`discrepancia_ante_cero_exacto`). Las demás medidas del nivel 2 solo
    valen cero con datos idénticos, y entonces valen cero exacto en todas las implementaciones.
    """

    scipy: Literal["contrasta", "informa", "no"] = "contrasta"
    """Qué papel tiene SciPy: referencia que cuenta para el veredicto, referencia que solo se
    muestra porque no es válida a 10⁻¹⁰ (Shapiro-Wilk, calculado en parte en precisión simple), o
    ninguna, porque no tiene la función (los valores p de Anderson-Darling y de Lilliefors). R
    cuenta siempre (apartado 7.3.2 de la ERS v1.8)."""


def _medidas_nivel_2() -> tuple[MedidaNivel2, ...]:
    medidas = [
        MedidaNivel2("n", "Casos válidos", True, "scipy.stats.describe", "length"),
        MedidaNivel2("n_omitido", "Casos omitidos", True, "numpy.isnan", "sum(is.na(x))"),
        MedidaNivel2("suma", "Suma", False, "numpy.sum", "sum"),
        MedidaNivel2("media", "Media", False, "scipy.stats.describe", "mean"),
        MedidaNivel2("mediana", "Mediana", False, "numpy.median", "median"),
        MedidaNivel2("moda", "Moda", True, "numpy.unique", "tabulate"),
        MedidaNivel2("minimo", "Mínimo", True, "scipy.stats.describe", "min"),
        MedidaNivel2("maximo", "Máximo", True, "scipy.stats.describe", "max"),
        MedidaNivel2("rango", "Rango", False, "numpy.ptp", "diff(range(x))"),
        MedidaNivel2("varianza_muestral", "Varianza (n − 1)", False, "scipy.stats.describe", "var"),
        MedidaNivel2("varianza_poblacional", "Varianza (n)", False, "scipy.stats.describe(ddof=0)", "var · (n − 1) / n"),
        MedidaNivel2("desv_tipica_muestral", "Desviación típica (n − 1)", False, "scipy.stats.tstd", "sd"),
        MedidaNivel2("desv_tipica_poblacional", "Desviación típica (n)", False, "scipy.stats.tstd(ddof=0)", "√(var · (n − 1) / n)"),
        MedidaNivel2("cv_muestral", "Coeficiente de variación (n − 1)", False, "scipy.stats.variation(ddof=1)", "sd / mean · 100"),
        MedidaNivel2("cv_poblacional", "Coeficiente de variación (n)", False, "scipy.stats.variation(ddof=0)", "√(var · (n − 1) / n) / mean · 100"),
        MedidaNivel2("error_tipico", "Error típico de la media", False, "scipy.stats.sem", "sd / √n"),
        MedidaNivel2("asimetria", "Coeficiente de asimetría", False, "scipy.stats.skew(bias=True)",
                     "mean(d²·d) / mean(d²)^(3/2)", puede_ser_nula=True),
        MedidaNivel2("curtosis", "Coeficiente de curtosis", False,
                     "scipy.stats.kurtosis(fisher=True, bias=True)", "mean(d²·d²) / mean(d²)² − 3",
                     puede_ser_nula=True),
    ]  # fmt: skip
    for tipo, parametros in ((7, "alphap=1, betap=1"), (6, "alphap=0, betap=0")):
        mquantiles = f"scipy.stats.mstats.mquantiles({parametros})"
        r_quantile = f"quantile(type = {tipo})"
        interpolacion = "linear" if tipo == 7 else "weibull"
        medidas += [
            MedidaNivel2(f"q1_t{tipo}", f"Primer cuartil · tipo {tipo}", False, mquantiles, r_quantile),
            MedidaNivel2(f"q2_t{tipo}", f"Segundo cuartil · tipo {tipo}", False, mquantiles, r_quantile),
            MedidaNivel2(f"q3_t{tipo}", f"Tercer cuartil · tipo {tipo}", False, mquantiles, r_quantile),
            MedidaNivel2(f"ric_t{tipo}", f"Rango intercuartílico · tipo {tipo}", False,
                         f"scipy.stats.iqr(interpolation='{interpolacion}')", f"IQR(type = {tipo})"),
            MedidaNivel2(f"cuantil_t{tipo}", f"Cuantiles ({len(ORDENES)} órdenes) · tipo {tipo}", False,
                         mquantiles, r_quantile),
            MedidaNivel2(f"percentil_t{tipo}", f"Percentiles ({len(PERCENTILES)} órdenes) · tipo {tipo}", False,
                         mquantiles, r_quantile),
        ]  # fmt: skip
    # Anexo A.8 de la ERS v1.8: las pruebas de normalidad y el gráfico Q-Q.
    medidas += [
        MedidaNivel2("shapiro_w", "Shapiro-Wilk · W", False, "scipy.stats.shapiro", "shapiro.test", scipy="informa"),
        MedidaNivel2("shapiro_p", "Shapiro-Wilk · valor p", False, "scipy.stats.shapiro", "shapiro.test", scipy="informa"),
        MedidaNivel2("anderson_a2", "Anderson-Darling · A²", False, "scipy.stats.anderson", "nortest::ad.test"),
        MedidaNivel2("anderson_p", "Anderson-Darling · valor p", False, "—", "nortest::ad.test", scipy="no"),
        MedidaNivel2("lilliefors_d", "Kolmogórov-Smirnov (Lilliefors) · D", False,
                     "scipy.stats.kstest sobre (x − x̄)/s", "nortest::lillie.test"),
        MedidaNivel2("lilliefors_p", "Kolmogórov-Smirnov (Lilliefors) · valor p", False, "—", "nortest::lillie.test",
                     scipy="no"),
        MedidaNivel2("qq_teoricos", "Gráfico Q-Q · cuantiles teóricos", False, "scipy.stats.norm.ppf(ppoints)",
                     "qnorm(ppoints(n))"),
    ]  # fmt: skip
    return tuple(medidas)


MEDIDAS_NIVEL_2 = _medidas_nivel_2()


def valores_del_motor(conjunto: Conjunto) -> dict[str, Valores]:
    v = Variable(name="X", scale=Scale.METRIC, values=conjunto.celdas)
    modas = mode(v).value
    assert isinstance(modas, tuple)
    valores: dict[str, Valores] = {
        "n": (_numero(count(v)),),
        "n_omitido": (_numero(missing_count(v)),),
        "suma": (_numero(total(v)),),
        "media": (_numero(mean(v)),),
        "mediana": (_numero(median(v)),),
        "moda": tuple(float(m) for m in modas),
        "minimo": (_numero(minimum(v)),),
        "maximo": (_numero(maximum(v)),),
        "rango": (_numero(value_range(v)),),
        "varianza_muestral": (_numero(variance(v, MUESTRAL)),),
        "varianza_poblacional": (_numero(variance(v, POBLACIONAL)),),
        "desv_tipica_muestral": (_numero(std_dev(v, MUESTRAL)),),
        "desv_tipica_poblacional": (_numero(std_dev(v, POBLACIONAL)),),
        "cv_muestral": (_numero(cv(v, MUESTRAL)),),
        "cv_poblacional": (_numero(cv(v, POBLACIONAL)),),
        "error_tipico": (_numero(standard_error(v)),),
        "asimetria": (_numero(skewness(v)),),
        "curtosis": (_numero(kurtosis(v)),),
    }
    for opciones, tipo in ((TIPO_7, 7), (TIPO_6, 6)):
        for k in (1, 2, 3):
            valores[f"q{k}_t{tipo}"] = (_numero(quartile(v, k, opciones)),)
        valores[f"ric_t{tipo}"] = (_numero(iqr(v, opciones)),)
        valores[f"cuantil_t{tipo}"] = tuple(_numero(quantile(v, p, opciones)) for p in ORDENES)
        valores[f"percentil_t{tipo}"] = tuple(
            _numero(percentile(v, p, opciones)) for p in PERCENTILES
        )
    shapiro = normality_test(v, "shapiro_wilk")
    anderson = normality_test(v, "anderson_darling")
    lilliefors = normality_test(v, "kolmogorov_smirnov")
    grafico = qq_plot(v)
    valores |= {
        "shapiro_w": (shapiro.statistic,),
        "shapiro_p": (shapiro.p_value,),
        "anderson_a2": (anderson.statistic,),
        "anderson_p": (anderson.p_value,),
        "lilliefors_d": (lilliefors.statistic,),
        "lilliefors_p": (lilliefors.p_value,),
        "qq_teoricos": () if grafico is None else grafico.theoretical,
    }
    return valores


def _sin_nan(valores: object) -> Valores:
    """Convierte la salida de NumPy o SciPy al formato común: NaN pasa a ser ``None``."""
    numeros = np.atleast_1d(np.asarray(valores, dtype=np.float64))
    return tuple(None if math.isnan(x) else float(x) for x in numeros)


def valores_de_scipy(conjunto: Conjunto) -> dict[str, Valores]:
    x: Vector = np.array(conjunto.validos, dtype=np.float64)
    celdas = np.array([math.nan if c is None else c for c in conjunto.celdas], dtype=np.float64)
    # Con n = 1, SciPy avisa de que la base muestral no está definida y devuelve
    # NaN, que es justo lo que se compara. Los avisos no deben convertirse en
    # errores de la prueba.
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        muestral = stats.describe(x, ddof=1)
        poblacional = stats.describe(x, ddof=0)
        distintos, frecuencias = np.unique(x, return_counts=True)
        valores: dict[str, Valores] = {
            "n": _sin_nan(muestral.nobs),
            "n_omitido": _sin_nan(np.count_nonzero(np.isnan(celdas))),
            "suma": _sin_nan(np.sum(x)),
            "media": _sin_nan(muestral.mean),
            "mediana": _sin_nan(np.median(x)),
            "moda": (
                _sin_nan(distintos[frecuencias == frecuencias.max()])
                if frecuencias.max() > 1
                else ()
            ),
            "minimo": _sin_nan(muestral.minmax[0]),
            "maximo": _sin_nan(muestral.minmax[1]),
            "rango": _sin_nan(np.ptp(x)),
            "varianza_muestral": _sin_nan(muestral.variance),
            "varianza_poblacional": _sin_nan(poblacional.variance),
            "desv_tipica_muestral": _sin_nan(stats.tstd(x, ddof=1)),
            "desv_tipica_poblacional": _sin_nan(stats.tstd(x, ddof=0)),
            "cv_muestral": _sin_nan(stats.variation(x, ddof=1) * 100),
            "cv_poblacional": _sin_nan(stats.variation(x, ddof=0) * 100),
            "error_tipico": _sin_nan(stats.sem(x, ddof=1)),
            "asimetria": _sin_nan(stats.skew(x, bias=True)),
            "curtosis": _sin_nan(stats.kurtosis(x, fisher=True, bias=True)),
        }
        for (alfa, beta), interpolacion, tipo in (((1, 1), "linear", 7), ((0, 0), "weibull", 6)):
            cuartiles = mstats.mquantiles(x, prob=[0.25, 0.5, 0.75], alphap=alfa, betap=beta)
            for k in (1, 2, 3):
                valores[f"q{k}_t{tipo}"] = _sin_nan(cuartiles[k - 1])
            valores[f"ric_t{tipo}"] = _sin_nan(stats.iqr(x, interpolation=interpolacion))
            valores[f"cuantil_t{tipo}"] = _sin_nan(
                mstats.mquantiles(x, prob=list(ORDENES), alphap=alfa, betap=beta)
            )
            valores[f"percentil_t{tipo}"] = _sin_nan(
                mstats.mquantiles(x, prob=[p / 100 for p in PERCENTILES], alphap=alfa, betap=beta)
            )
        valores |= _normalidad_de_scipy(x)
    return valores


def _normalidad_de_scipy(x: Vector) -> dict[str, Valores]:
    """Las pruebas de normalidad y el gráfico Q-Q en SciPy, con los dominios del Anexo A.8.

    Fuera de su dominio, o sin variación, la prueba no es calculable, como en el motor y en R.
    """
    n = len(x)
    variable = n > 0 and float(np.ptp(x)) > 0
    nulo: Valores = (None,)
    valores: dict[str, Valores] = {
        "shapiro_w": nulo,
        "shapiro_p": nulo,
        "anderson_a2": nulo,
        "lilliefors_d": nulo,
        "qq_teoricos": (),
    }
    if variable and 3 <= n <= 5000:
        shapiro = stats.shapiro(x)
        valores["shapiro_w"] = _sin_nan(shapiro.statistic)
        valores["shapiro_p"] = _sin_nan(shapiro.pvalue)
    if variable and n >= 8:
        valores["anderson_a2"] = _sin_nan(stats.anderson(x, dist="norm").statistic)
    if variable and n >= 5:
        z = (x - np.mean(x)) / np.std(x, ddof=1)
        valores["lilliefors_d"] = _sin_nan(stats.kstest(z, "norm").statistic)
    if variable and n >= 2:
        a = 3 / 8 if n <= 10 else 1 / 2
        posiciones = (np.arange(1, n + 1) - a) / (n + 1 - 2 * a)
        valores["qq_teoricos"] = _sin_nan(stats.norm.ppf(posiciones))
    return valores


class ReferenciaNoDisponibleError(RuntimeError):
    """R no está instalado o no ha devuelto una salida completa."""


SCRIPT_R = Path(__file__).resolve().parent / "referencia.R"


def localizar_rscript() -> Path | None:
    """Busca Rscript: variable ``RSCRIPT``, ``PATH`` y, en Windows, la instalación por defecto."""
    indicado = os.environ.get("RSCRIPT") or shutil.which("Rscript")
    if indicado:
        return Path(indicado)
    if sys.platform == "win32":
        base = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "R"
        instalados = [
            ruta
            for ruta in base.glob("R-*/bin/Rscript.exe")
            if re.fullmatch(r"R-\d+(\.\d+)*", ruta.parent.parent.name)
        ]
        if instalados:
            return max(
                instalados,
                key=lambda ruta: tuple(int(c) for c in ruta.parent.parent.name[2:].split(".")),
            )
    return None


def _codificar_para_r(conjuntos: tuple[Conjunto, ...]) -> bytes:
    """Entrada binaria de ``referencia.R``: los mismos dobles exactos que recibe el motor."""
    tamanos = [len(c.celdas) for c in conjuntos]
    partes = [
        struct.pack(f"<i{len(tamanos)}i", len(tamanos), *tamanos),
        struct.pack(f"<i{len(ORDENES)}d", len(ORDENES), *ORDENES),
        struct.pack(f"<i{len(PERCENTILES)}d", len(PERCENTILES), *PERCENTILES),
    ]
    for conjunto in conjuntos:
        celdas = [math.nan if c is None else c for c in conjunto.celdas]
        partes.append(struct.pack(f"<{len(celdas)}d", *celdas))
    return b"".join(partes)


def _leer_salida_de_r(texto: str, cuantos: int) -> tuple[str, list[dict[str, Valores]]]:
    version = "R (versión no declarada)"
    valores: list[dict[str, Valores]] = [{} for _ in range(cuantos)]
    for linea in texto.splitlines():
        if linea.startswith("#"):
            version = linea.lstrip("# ").strip()
            continue
        indice, clave, datos = linea.split("\t")
        valores[int(indice)][clave] = tuple(
            None if token == "NA" else float(token) for token in datos.split()
        )
    claves = {medida.clave for medida in MEDIDAS_NIVEL_2}
    incompletos = [i for i, medidas in enumerate(valores) if set(medidas) != claves]
    if incompletos:
        raise ReferenciaNoDisponibleError(
            f"La salida de R no trae todas las medidas de {len(incompletos)} conjuntos "
            f"(el primero, el {incompletos[0]})."
        )
    return version, valores


def valores_de_r(conjuntos: tuple[Conjunto, ...]) -> tuple[str, list[dict[str, Valores]]]:
    """Ejecuta ``referencia.R`` sobre todos los conjuntos en una sola invocación."""
    rscript = localizar_rscript()
    if rscript is None:
        raise ReferenciaNoDisponibleError(
            "No se encuentra Rscript. El apartado 7.3.2 exige contrastar con R además de con "
            "SciPy: instala R 4 o indica la ruta de Rscript en la variable de entorno RSCRIPT."
        )
    with tempfile.TemporaryDirectory(prefix="ce-uda-validacion-") as carpeta:
        entrada = Path(carpeta) / "conjuntos.bin"
        salida = Path(carpeta) / "referencia.tsv"
        entrada.write_bytes(_codificar_para_r(conjuntos))
        orden = [str(rscript), "--vanilla", str(SCRIPT_R), str(entrada), str(salida)]
        try:
            proceso = subprocess.run(
                orden,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ReferenciaNoDisponibleError(f"No se pudo ejecutar {rscript}: {error}") from error
        if proceso.returncode != 0 or not salida.exists():
            raise ReferenciaNoDisponibleError(
                f"R terminó con código {proceso.returncode}: {proceso.stderr.strip()}"
            )
        texto = salida.read_text(encoding="utf-8")
    return _leer_salida_de_r(texto, len(conjuntos))


def error_relativo(obtenido: float | None, referencia: float | None) -> float:
    """Error relativo frente a la referencia.

    «No calculable» solo concuerda con «no calculable». Con referencia nula, el
    error relativo no está definido y se exige la igualdad exacta: es un
    criterio más estricto, no más laxo.
    """
    if obtenido is None or referencia is None:
        return 0.0 if obtenido is None and referencia is None else math.inf
    if obtenido == referencia:
        return 0.0
    if referencia == 0.0:
        return math.inf
    return abs(obtenido - referencia) / abs(referencia)


def discrepancia(obtenidos: Valores, referencias: Valores, *, exacta: bool) -> float:
    """Mayor error relativo entre dos valores de una medida, elemento a elemento."""
    if len(obtenidos) != len(referencias):
        return math.inf
    if exacta:
        return 0.0 if obtenidos == referencias else math.inf
    return max(
        (error_relativo(o, r) for o, r in zip(obtenidos, referencias, strict=True)), default=0.0
    )


def forma_exactamente_nula(validos: tuple[float, ...]) -> dict[str, bool]:
    """Si la asimetría y la curtosis de unos datos valen cero exacto, en aritmética racional.

    Cada doble es un racional cuyo denominador es una potencia de dos. Con K, el mayor de ellos,
    los valores son los enteros Xᵢ = xᵢ·K, y las desviaciones multiplicadas por n·K, los enteros
    Dᵢ = n·Xᵢ − ΣXⱼ. Con Aᵣ = ΣDᵢʳ, g₁ = √n·A₃ / A₂^(3/2) vale cero si y solo si A₃ = 0, y
    g₂ = n·A₄ / A₂² − 3, si y solo si n·A₄ = 3·A₂². Sin variación, A₂ = 0 y no hay coeficiente,
    ni nulo ni de otro valor.
    """
    n = len(validos)
    fracciones = [valor.as_integer_ratio() for valor in validos]
    comun = max((denominador for _, denominador in fracciones), default=1)
    enteros = [numerador * (comun // denominador) for numerador, denominador in fracciones]
    suma = sum(enteros)
    desviaciones = [n * entero - suma for entero in enteros]
    cuadrados = [d * d for d in desviaciones]
    a2 = sum(cuadrados)
    if a2 == 0:
        return {"asimetria": False, "curtosis": False}
    a3 = sum(c * d for c, d in zip(cuadrados, desviaciones, strict=True))
    a4 = sum(c * c for c in cuadrados)
    return {"asimetria": a3 == 0, "curtosis": n * a4 == 3 * a2 * a2}


def discrepancia_ante_cero_exacto(obtenidos: Valores, referencias: Valores) -> float:
    """El criterio cuando el valor exacto de la medida es cero y los datos varían.

    El error relativo no está definido: frente a un cero exacto, cualquier implementación en coma
    flotante devuelve ruido de redondeo, y SciPy y R no coinciden ni entre sí, a veces ni en el
    signo. Se exige lo único que tiene sentido sin ser más laxo: que el motor quede al menos tan
    cerca del valor exacto como la referencia. Si la referencia da el cero exacto, el motor tiene
    que darlo; «no calculable» solo concuerda con «no calculable», como siempre.
    """
    if len(obtenidos) != len(referencias):
        return math.inf
    for obtenido, referencia in zip(obtenidos, referencias, strict=True):
        if obtenido is None or referencia is None:
            if obtenido is not referencia:
                return math.inf
        elif abs(obtenido) > abs(referencia):
            return math.inf
    return 0.0


@dataclass(frozen=True)
class Contraste:
    """Resultado agregado de una medida del nivel 2 sobre todos los conjuntos."""

    medida: MedidaNivel2
    comparaciones: int
    error_scipy: float
    error_r: float
    """``NaN`` si R no ha podido ejecutarse."""

    peor_scipy: str
    peor_r: str
    ceros_exactos: int = 0
    """Conjuntos en los que el valor exacto de la medida es cero con datos que varían."""

    ruido_motor: float = 0.0
    """En esos conjuntos, el mayor valor absoluto que da el motor: su ruido de redondeo."""

    ruido_scipy: float = 0.0
    ruido_r: float = 0.0
    """``NaN`` si R no ha podido ejecutarse."""

    @property
    def criterio(self) -> str:
        if self.medida.exacta:
            return "igualdad exacta"
        if self.medida.puede_ser_nula:
            return (
                "error relativo ≤ 1 × 10⁻¹⁰; con valor exacto nulo, al menos tan cerca de cero "
                "como la referencia"
            )
        if self.medida.scipy != "contrasta":
            return "error relativo ≤ 1 × 10⁻¹⁰ frente a R"
        return "error relativo ≤ 1 × 10⁻¹⁰"

    @property
    def cumple(self) -> bool:
        limite = 0.0 if self.medida.exacta else TOLERANCIA_NIVEL_2
        cuenta_scipy = self.medida.scipy == "contrasta"
        return (not cuenta_scipy or self.error_scipy <= limite) and self.error_r <= limite


@dataclass(frozen=True)
class Nivel2:
    contrastes: tuple[Contraste, ...]
    conjuntos: int
    semilla: int
    tamano_minimo: int
    tamano_maximo: int
    con_repeticiones: int
    con_ausentes: int
    sin_repeticiones_ni_ausentes: int
    observaciones_validas: int
    celdas_ausentes: int
    version_r: str | None
    problema_r: str | None


def nivel2(
    cuantos: int = CONJUNTOS_NIVEL_2,
    semilla: int = SEMILLA_NIVEL_2,
    calcula: Callable[[Conjunto], dict[str, Valores]] = valores_del_motor,
) -> Nivel2:
    """Compara cada medida del motor con SciPy y con R sobre los conjuntos generados.

    ``calcula`` es un parámetro para poder demostrar que la batería detecta un
    motor que aplica un convenio distinto del declarado.
    """
    conjuntos = generar_conjuntos(cuantos, semilla)
    motor = [calcula(c) for c in conjuntos]
    scipy_ = [valores_de_scipy(c) for c in conjuntos]
    version_r: str | None = None
    problema_r: str | None = None
    r: list[dict[str, Valores]] | None = None
    try:
        version_r, r = valores_de_r(conjuntos)
    except ReferenciaNoDisponibleError as fallo:
        problema_r = str(fallo)

    nulos = [forma_exactamente_nula(conjunto.validos) for conjunto in conjuntos]
    contrastes: list[Contraste] = []
    for medida in MEDIDAS_NIVEL_2:
        comparaciones = ceros = 0
        errores = {
            "scipy": 0.0 if medida.scipy != "no" else math.nan,
            "r": 0.0 if r is not None else math.nan,
        }
        peores = {"scipy": "", "r": ""}
        ruidos = {"motor": 0.0, "scipy": 0.0, "r": 0.0 if r is not None else math.nan}
        for i, conjunto in enumerate(conjuntos):
            obtenido = motor[i][medida.clave]
            comparaciones += 1 if medida.exacta else len(obtenido)
            referencias: dict[str, Valores] = {}
            if medida.scipy != "no":
                referencias["scipy"] = scipy_[i][medida.clave]
            if r is not None:
                referencias["r"] = r[i][medida.clave]
            nulo = medida.puede_ser_nula and nulos[i][medida.clave]
            if nulo:
                ceros += 1
                for nombre, valores in {"motor": obtenido, **referencias}.items():
                    ruido = max((abs(v) for v in valores if v is not None), default=0.0)
                    ruidos[nombre] = max(ruidos[nombre], ruido)
            for nombre, referencia in referencias.items():
                if nulo:
                    error = discrepancia_ante_cero_exacto(obtenido, referencia)
                else:
                    error = discrepancia(obtenido, referencia, exacta=medida.exacta)
                if error > errores[nombre]:
                    errores[nombre] = error
                    validos = len(conjunto.validos)
                    peores[nombre] = (
                        f"conjunto {i}: n = {validos}"
                        + (f" de {len(conjunto.celdas)} celdas" if conjunto.con_ausentes else "")
                        + (", valor exacto nulo" if nulo else "")
                        + f"; motor {obtenido!r}, referencia {referencia!r}"
                    )
        contrastes.append(
            Contraste(
                medida=medida,
                comparaciones=comparaciones,
                error_scipy=errores["scipy"],
                error_r=errores["r"],
                peor_scipy=peores["scipy"],
                peor_r=peores["r"],
                ceros_exactos=ceros,
                ruido_motor=ruidos["motor"],
                ruido_scipy=ruidos["scipy"],
                ruido_r=ruidos["r"],
            )
        )

    tamanos = [len(c.celdas) for c in conjuntos]
    return Nivel2(
        contrastes=tuple(contrastes),
        conjuntos=len(conjuntos),
        semilla=semilla,
        tamano_minimo=min(tamanos),
        tamano_maximo=max(tamanos),
        con_repeticiones=sum(c.con_repeticiones for c in conjuntos),
        con_ausentes=sum(c.con_ausentes for c in conjuntos),
        sin_repeticiones_ni_ausentes=sum(
            not c.con_repeticiones and not c.con_ausentes for c in conjuntos
        ),
        observaciones_validas=sum(len(c.validos) for c in conjuntos),
        celdas_ausentes=sum(len(c.celdas) - len(c.validos) for c in conjuntos),
        version_r=version_r,
        problema_r=problema_r,
    )


# ═══════════════════════════ nivel 3: Anexo B ═══════════════════════════

PUNTAJES: tuple[float, ...] = (
    62, 71, 68, 85, 74, 79, 91, 68, 32, 77, 83, 68,
    90, 72, 64, 88, 76, 81, 70, 95, 59, 73, 86, 67,
)  # fmt: skip
"""Variable Puntaje de la Tabla 35, casos 1 a 24."""

FACULTADES: tuple[str, ...] = (
    "Administración", "Filosofía", "Ciencia y Tecnología", "Administración",
    "Medicina", "Filosofía", "Administración", "Ciencia y Tecnología",
    "Diseño", "Administración", "Filosofía", "Ciencia y Tecnología",
    "Administración", "Medicina", "Filosofía", "Administración",
    "Ciencia y Tecnología", "Filosofía", "Diseño", "Administración",
    "Medicina", "Ciencia y Tecnología", "Administración", "Filosofía",
)  # fmt: skip
"""Variable Facultad de la Tabla 35, casos 1 a 24."""

ORDEN_SATISFACCION: tuple[str, ...] = ("Muy baja", "Baja", "Media", "Alta", "Muy alta")
SATISFACCION: tuple[str | None, ...] = (
    "Alta", "Media", "Muy alta", "Baja", None, "Alta", "Muy baja",
    "Media", "Alta", "Baja", "Muy alta", "Media", "Alta",
)  # fmt: skip
"""Variable Satisfacción de la Tabla 42, casos 1 a 13."""


def _seis(valor: float | None) -> str:
    """Seis decimales: el criterio del Anexo B es coincidir hasta el sexto."""
    return "no calculable" if valor is None else f"{valor:.6f}"


def _entero(valor: float | None) -> str:
    return "no calculable" if valor is None else f"{valor:g}"


def _con_menos(texto: str) -> str:
    """El signo menos tipográfico con el que la ERS escribe los negativos: −1.098989."""
    return texto.replace("-", "−")


def _lista(valor: ResultValue) -> str:
    elementos = valor if isinstance(valor, tuple) else (valor,)
    return ", ".join(e if isinstance(e, str) else f"{e:g}" for e in elementos if e is not None)


def _comprueba(tabla: str, medida: str, obtenido: str, esperado: str) -> Fila:
    return Fila(
        grupo=tabla,
        medida=medida,
        obtenido=obtenido,
        referencia=esperado,
        medicion="coincide" if obtenido == esperado else "no coincide",
        criterio="coincidencia hasta el sexto decimal",
        cumple=obtenido == esperado,
    )


def _tabla_36() -> list[Fila]:
    t = "Tabla 36"
    p = Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES)
    filas = [
        _comprueba(t, "Casos válidos", _entero(_numero(count(p))), "24"),
        _comprueba(t, "Casos omitidos", _entero(_numero(missing_count(p))), "0"),
        _comprueba(t, "Suma", _entero(_numero(total(p))), "1779"),
        _comprueba(t, "Media aritmética", _seis(_numero(mean(p))), "74.125000"),
        _comprueba(t, "Mediana", _seis(_numero(median(p))), "73.500000"),
        _comprueba(t, "Moda", _lista(mode(p).value), "68"),
        _comprueba(t, "Varianza muestral", _seis(_numero(variance(p, MUESTRAL))), "175.418478"),
        _comprueba(t, "Desviación típica muestral", _seis(_numero(std_dev(p, MUESTRAL))), "13.244564"),
        _comprueba(t, "Varianza poblacional", _seis(_numero(variance(p, POBLACIONAL))), "168.109375"),
        _comprueba(t, "Desviación típica poblacional", _seis(_numero(std_dev(p, POBLACIONAL))), "12.965700"),
        _comprueba(t, "Mínimo", _entero(_numero(minimum(p))), "32"),
        _comprueba(t, "Máximo", _entero(_numero(maximum(p))), "95"),
        _comprueba(t, "Rango", _entero(_numero(value_range(p))), "63"),
        _comprueba(t, "Primer cuartil (tipo 7)", _seis(_numero(quartile(p, 1, TIPO_7))), "68.000000"),
        _comprueba(t, "Segundo cuartil (tipo 7)", _seis(_numero(quartile(p, 2, TIPO_7))), "73.500000"),
        _comprueba(t, "Tercer cuartil (tipo 7)", _seis(_numero(quartile(p, 3, TIPO_7))), "83.500000"),
        _comprueba(t, "Rango intercuartílico (tipo 7)", _seis(_numero(iqr(p, TIPO_7))), "15.500000"),
        _comprueba(t, "Primer cuartil (tipo 6)", _seis(_numero(quartile(p, 1, TIPO_6))), "68.000000"),
        _comprueba(t, "Tercer cuartil (tipo 6)", _seis(_numero(quartile(p, 3, TIPO_6))), "84.500000"),
        _comprueba(t, "Rango intercuartílico (tipo 6)", _seis(_numero(iqr(p, TIPO_6))), "16.500000"),
        _comprueba(t, "Coeficiente de variación", f"{_seis(_numero(cv(p)))} %", "17.867877 %"),
        _comprueba(t, "Error típico de la media", _seis(_numero(standard_error(p))), "2.703535"),
        _comprueba(t, "Coeficiente de asimetría", _con_menos(_seis(_numero(skewness(p)))), "−1.098989"),
        _comprueba(t, "Coeficiente de curtosis", _con_menos(_seis(_numero(kurtosis(p)))), "2.388923"),
    ]  # fmt: skip
    return filas


def _tabla_37() -> list[Fila]:
    t = "Tabla 37"
    caja = box_plot(Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES), TIPO_7)
    return [
        _comprueba(t, "Vallado inferior", _seis(caja.lower_fence), "44.750000"),
        _comprueba(t, "Vallado superior", _seis(caja.upper_fence), "106.750000"),
        _comprueba(t, "Bigote inferior", _entero(caja.lower_whisker), "59"),
        _comprueba(t, "Bigote superior", _entero(caja.upper_whisker), "95"),
        _comprueba(t, "Valores atípicos", "{ " + _lista(caja.outliers) + " }", "{ 32 }"),
    ]


def _fila_de_frecuencias(*campos: str) -> str:
    return " · ".join(campos)


def _tabla_38() -> list[Fila]:
    t = "Tabla 38"
    tabla = frequency_table(Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES), TIPO_7)
    esperadas = (
        ("[30, 45)", "37.5", "1", "0.0417", "1", "0.0417"),
        ("[45, 60)", "52.5", "1", "0.0417", "2", "0.0833"),
        ("[60, 75)", "67.5", "11", "0.4583", "13", "0.5417"),
        ("[75, 90)", "82.5", "8", "0.3333", "21", "0.8750"),
        ("[90, 105]", "97.5", "3", "0.1250", "24", "1.0000"),
    )
    filas = [_comprueba(t, "Número de clases", str(tabla.n_classes), str(len(esperadas)))]
    for clase, esperada in zip(tabla.classes, esperadas, strict=False):
        marca = "sin marca" if clase.midpoint is None else f"{clase.midpoint:g}"
        obtenida = _fila_de_frecuencias(
            clase.label,
            marca,
            str(clase.absolute),
            f"{clase.relative:.4f}",
            str(clase.cumulative_absolute),
            f"{clase.cumulative_relative:.4f}",
        )
        filas.append(
            _comprueba(t, f"Clase {esperada[0]}", obtenida, _fila_de_frecuencias(*esperada))
        )
    return filas


def _frecuencias_por_categoria(
    tabla: str, variable: Variable, esperadas: tuple[tuple[str, ...], ...]
) -> list[Fila]:
    frecuencias = frequency_table(variable, TIPO_7)
    filas = [
        _comprueba(tabla, "Número de categorías", str(frecuencias.n_classes), str(len(esperadas)))
    ]
    for clase, esperada in zip(frecuencias.classes, esperadas, strict=False):
        obtenida = _fila_de_frecuencias(
            clase.label,
            str(clase.absolute),
            f"{clase.relative:.4f}",
            str(clase.cumulative_absolute),
            f"{clase.cumulative_relative:.4f}",
        )
        filas.append(
            _comprueba(tabla, f"Categoría {esperada[0]}", obtenida, _fila_de_frecuencias(*esperada))
        )
    return filas


def _tabla_39() -> list[Fila]:
    t = "Tabla 39"
    facultad = Variable(name="Facultad", scale=Scale.NOMINAL, values=FACULTADES)
    filas = _frecuencias_por_categoria(
        t,
        facultad,
        (
            ("Administración", "8", "0.3333", "8", "0.3333"),
            ("Filosofía", "6", "0.2500", "14", "0.5833"),
            ("Ciencia y Tecnología", "5", "0.2083", "19", "0.7917"),
            ("Medicina", "3", "0.1250", "22", "0.9167"),
            ("Diseño", "2", "0.0833", "24", "1.0000"),
        ),
    )
    tabla = frequency_table(facultad, TIPO_7)
    nota = tabla.rounding_note(RELATIVE_DECIMALS)
    suma = f"{tabla.rounded_relative_sum(RELATIVE_DECIMALS):.4f}"
    constancia = (
        "1.0000, con constancia del ajuste"
        if nota is not None and nota in tabla.warnings and "se presenta como 1.0000" in nota
        else "sin constancia del ajuste"
    )
    filas += [
        _comprueba(t, "Suma de hᵢ redondeadas a 4 decimales (RF-FRE-07)", suma, "0.9999"),
        _comprueba(t, "Total presentado (RF-FRE-07)", constancia, "1.0000, con constancia del ajuste"),
        _comprueba(t, "Moda de Facultad (B.5)", _lista(mode(facultad).value), "Administración"),
    ]  # fmt: skip
    return filas


def _tabla_40() -> list[Fila]:
    t = "Tabla 40"
    m1 = sample_size_for_proportion(confidence=0.95, margin_of_error=0.05, proportion=0.5)
    m2 = sample_size_for_proportion(
        confidence=0.95, margin_of_error=0.05, proportion=0.5, population_size=8500
    )
    m3 = sample_size_for_mean(confidence=0.95, margin_of_error=2, std_dev=15)
    m4 = sample_size_for_mean(confidence=0.95, margin_of_error=2, std_dev=15, population_size=8500)
    m5 = margin_of_error_for_proportion(confidence=0.95, sample_size=384, proportion=0.5)
    con_385 = margin_of_error_for_proportion(confidence=0.95, sample_size=385, proportion=0.5)
    si_no = {True: "sí", False: "no"}
    return [
        _comprueba(t, "M-1 · valor sin redondear", _seis(m1.unrounded_n), "384.145882"),
        _comprueba(t, "M-1 · valor exigido", str(m1.n), "385"),
        _comprueba(t, "M-1 · z", f"{m1.z:.6f}", "1.959964"),
        _comprueba(t, "M-2 · valor sin redondear", _seis(m2.unrounded_n), "367.576987"),
        _comprueba(t, "M-2 · valor exigido", str(m2.n), "368"),
        _comprueba(t, "M-2 · corrección aplicada", si_no[m2.fpc_applied], "sí"),
        _comprueba(t, "M-2 · n < 385", si_no[m2.n < m1.n], "sí"),
        _comprueba(t, "M-3 · valor sin redondear", _seis(m3.unrounded_n), "216.082059"),
        _comprueba(t, "M-3 · valor exigido", str(m3.n), "217"),
        _comprueba(t, "M-3 · z", f"{m3.z:.6f}", "1.959964"),
        _comprueba(t, "M-4 · valor sin redondear", _seis(m4.unrounded_n), "210.749306"),
        _comprueba(t, "M-4 · valor exigido", str(m4.n), "211"),
        _comprueba(t, "M-4 · corrección aplicada", si_no[m4.fpc_applied], "sí"),
        _comprueba(t, "M-4 · n < 217", si_no[m4.n < m3.n], "sí"),
        _comprueba(t, "M-5 · valor sin redondear", f"E = {m5.margin_of_error:.6f}", "E = 0.050009"),
        _comprueba(t, "M-5 · valor exigido", f"{m5.margin_of_error * 100:.4f} %", "5.0009 %"),
        _comprueba(t, "M-5 · coherente con M-1: E(384) > 0.05 ≥ E(385)",
                   si_no[m5.margin_of_error > 0.05 >= con_385.margin_of_error], "sí"),
    ]  # fmt: skip


def _tablas_43_y_44() -> list[Fila]:
    nivel = Variable(
        name="Satisfacción",
        scale=Scale.ORDINAL,
        values=SATISFACCION,
        categories=ORDEN_SATISFACCION,
    )
    filas = _frecuencias_por_categoria(
        "Tabla 43",
        nivel,
        (
            ("Muy baja", "1", "0.0833", "1", "0.0833"),
            ("Baja", "2", "0.1667", "3", "0.2500"),
            ("Media", "3", "0.2500", "6", "0.5000"),
            ("Alta", "4", "0.3333", "10", "0.8333"),
            ("Muy alta", "2", "0.1667", "12", "1.0000"),
        ),
    )
    t = "Tabla 44"
    caja = ordinal_box_plot(nivel)
    atributos = {campo.name for campo in fields(OrdinalBoxPlot)}
    sin_atipicos = not atributos & {"outliers", "lower_fence", "upper_fence", "iqr"}
    filas += [
        _comprueba(t, "Casos válidos", _lista(count(nivel).value), "12"),
        _comprueba(t, "Casos omitidos", _lista(missing_count(nivel).value), "1"),
        _comprueba(t, "Moda", _lista(mode(nivel).value), "Alta"),
        _comprueba(t, "Mínimo", _lista(minimum(nivel).value), "Muy baja"),
        _comprueba(t, "Máximo", _lista(maximum(nivel).value), "Muy alta"),
        _comprueba(t, "Primer cuartil", _lista(quartile(nivel, 1).value), "Baja"),
        _comprueba(t, "Mediana", _lista(median(nivel).value), "Media"),
        _comprueba(t, "Tercer cuartil", _lista(quartile(nivel, 3).value), "Alta"),
        _comprueba(t, "Percentil 90", _lista(percentile(nivel, 90).value), "Muy alta"),
        _comprueba(t, "Caja: bigote inferior", caja.lower_whisker, "Muy baja"),
        _comprueba(t, "Caja: bigote superior", caja.upper_whisker, "Muy alta"),
        _comprueba(t, "Caja: valores atípicos", "no se calculan" if sin_atipicos else "se calculan",
                   "no se calculan"),
    ]  # fmt: skip
    return filas


# Tabla 45 (Anexo B.9 de la ERS v1.8): estadístico, valor p y conclusión con α = 0.05 de las tres
# pruebas de normalidad, y las que recomienda el acta para cada n. Valores de R 4.5.3, con
# stats::shapiro.test y nortest 1.0.4 (ad.test y lillie.test), redondeados a seis decimales.
TABLA_45: dict[str, tuple[str, dict[str, tuple[str, str, str]]]] = {
    "Puntaje (Tabla 35)": ("Shapiro-Wilk", {
        "shapiro_wilk": ("0.916482", "0.048860", "sí"),
        "anderson_darling": ("0.445520", "0.259445", "no"),
        "kolmogorov_smirnov": ("0.128637", "0.384232", "no"),
    }),
    "Mavro (NIST)": ("Anderson-Darling", {
        "shapiro_wilk": ("0.900797", "0.000511", "sí"),
        "anderson_darling": ("1.668465", "0.000241", "sí"),
        "kolmogorov_smirnov": ("0.144601", "0.010646", "sí"),
    }),
    "Michelso (NIST)": ("Anderson-Darling, Kolmogórov-Smirnov", {
        "shapiro_wilk": ("0.988074", "0.513704", "no"),
        "anderson_darling": ("0.460764", "0.254957", "no"),
        "kolmogorov_smirnov": ("0.083424", "0.082890", "no"),
    }),
}  # fmt: skip

_NOMBRES_DE_PRUEBA: dict[str, str] = {
    "anderson_darling": "Anderson-Darling",
    "kolmogorov_smirnov": "Kolmogórov-Smirnov",
    "shapiro_wilk": "Shapiro-Wilk",
}
_SIMBOLOS: dict[str, str] = {
    "anderson_darling": "A²",
    "kolmogorov_smirnov": "D",
    "shapiro_wilk": "W",
}


def _datos_de_la_tabla_45(conjunto: str) -> tuple[float, ...]:
    if conjunto.startswith("Puntaje"):
        return PUNTAJES
    return leer(conjunto.split(" ")[0]).datos


def _tabla_45() -> list[Fila]:
    t = "Tabla 45"
    si_no = {True: "sí", False: "no"}
    filas: list[Fila] = []
    for conjunto, (recomendadas, pruebas) in TABLA_45.items():
        variable = Variable(
            name=conjunto, scale=Scale.METRIC, values=_datos_de_la_tabla_45(conjunto)
        )
        for clave, (estadistico, valor_p, rechaza) in pruebas.items():
            prueba = normality_test(variable, clave)  # type: ignore[arg-type]
            nombre = f"{conjunto} · {_NOMBRES_DE_PRUEBA[clave]}"
            simbolo = _SIMBOLOS[clave]
            rechazada = (
                "no calculable"
                if prueba.rejects_normality is None
                else si_no[prueba.rejects_normality]
            )
            filas += [
                _comprueba(t, f"{nombre} · {simbolo}", _seis(prueba.statistic), estadistico),
                _comprueba(t, f"{nombre} · valor p", _seis(prueba.p_value), valor_p),
                _comprueba(t, f"{nombre} · rechaza la normalidad con α = 0.05", rechazada, rechaza),
            ]
        recomendadas_por_el_motor = ", ".join(
            _NOMBRES_DE_PRUEBA[clave]
            for clave in pruebas
            if normality_test(variable, clave).recommended  # type: ignore[arg-type]
        )
        filas.append(
            _comprueba(
                t, f"{conjunto} · pruebas recomendadas", recomendadas_por_el_motor, recomendadas
            )
        )
    grafico = qq_plot(Variable(name="Puntaje", scale=Scale.METRIC, values=PUNTAJES))
    primero = "no calculable" if grafico is None else _con_menos(_seis(grafico.theoretical[0]))
    filas.append(
        _comprueba(
            t, "Puntaje (Tabla 35) · primer cuantil teórico del gráfico Q-Q", primero, "−2.036834"
        )
    )
    return filas


def nivel3() -> tuple[Fila, ...]:
    return (
        *_tabla_36(),
        *_tabla_37(),
        *_tabla_38(),
        *_tabla_39(),
        *_tabla_40(),
        *_tablas_43_y_44(),
        *_tabla_45(),
    )


# ═══════════════════════════ sensibilidad ═══════════════════════════
#
# Una batería que no puede fallar no demuestra nada. Aquí se le dan dos motores
# defectuosos y se anota qué comprobaciones los rechazan.

Suma = Callable[[list[float]], float]


def desviacion_por_suma_de_cuadrados(sumar: Suma) -> Estimador:
    """La fórmula que prohíbe CLAUDE.md, √((Σx² − (Σx)²/n) / (n − 1)), con una suma dada."""

    def desviacion(datos: tuple[float, ...]) -> float:
        n = len(datos)
        suma = sumar(list(datos))
        cuadrados = sumar([x * x for x in datos])
        return math.sqrt(max(0.0, (cuadrados - suma * suma / n) / (n - 1)))

    return desviacion


def _suma_secuencial(valores: list[float]) -> float:
    return sum(valores, 0.0)


def _suma_de_numpy(valores: list[float]) -> float:
    return float(np.sum(np.array(valores, dtype=np.float64)))


SUMAS_INGENUAS: dict[str, Suma] = {
    "suma secuencial (sum)": _suma_secuencial,
    "suma exactamente redondeada (math.fsum)": math.fsum,
    "suma por pares (numpy.sum)": _suma_de_numpy,
}
"""El resultado de la fórmula prohibida depende de cómo se sume (nota de la Tabla 29, v1.3)."""

CONJUNTOS_SENSIBILIDAD = 40


def con_el_tercer_cuartil_del_otro_metodo(conjunto: Conjunto) -> dict[str, Valores]:
    """Un motor defectuoso: devuelve el Q3 del tipo 6 cuando se le pide el del tipo 7.

    Es el error que el recuadro del Anexo B.2 señala como el más directo de
    detectar: 84.5 en lugar de 83.5 no está «casi bien», es otro método.
    """
    valores = valores_del_motor(conjunto)
    valores["q3_t7"] = valores["q3_t6"]
    return valores


@dataclass(frozen=True)
class Sensibilidad:
    formula_prohibida: dict[str, tuple[str, ...]]
    """Para cada forma de sumar, los conjuntos del NIST que rechazan la fórmula prohibida."""

    convenio_equivocado: tuple[str, ...]
    """Medidas del nivel 2 que rechazan un motor con el Q3 del tipo 6 en lugar del 7."""

    problema_r: str | None


def sensibilidad() -> Sensibilidad:
    formula_prohibida = {
        forma: tuple(
            f.grupo
            for f in nivel1(desviacion=desviacion_por_suma_de_cuadrados(sumar))
            if f.cumple is False
        )
        for forma, sumar in SUMAS_INGENUAS.items()
    }
    defectuoso = nivel2(
        cuantos=CONJUNTOS_SENSIBILIDAD, calcula=con_el_tercer_cuartil_del_otro_metodo
    )
    return Sensibilidad(
        formula_prohibida=formula_prohibida,
        convenio_equivocado=tuple(c.medida.clave for c in defectuoso.contrastes if not c.cumple),
        problema_r=defectuoso.problema_r,
    )


# ═══════════════════════════ ejecución ═══════════════════════════


@dataclass(frozen=True)
class Resultados:
    nivel1: tuple[Fila, ...]
    nivel2: Nivel2
    nivel3: tuple[Fila, ...]
    sensibilidad: Sensibilidad
    segundos: dict[str, float]
    generado: datetime


def _cronometra[T](funcion: Callable[[], T]) -> tuple[T, float]:
    inicio = time.perf_counter()
    salida = funcion()
    return salida, time.perf_counter() - inicio


@cache
def resultados() -> Resultados:
    """Calcula los tres niveles una sola vez por sesión y deja el informe escrito."""
    from informe import escribir_informe

    generado = datetime.now().astimezone()
    filas1, t1 = _cronometra(nivel1)
    filas2, t2 = _cronometra(nivel2)
    filas3, t3 = _cronometra(nivel3)
    salida = Resultados(
        nivel1=filas1,
        nivel2=filas2,
        nivel3=filas3,
        sensibilidad=sensibilidad(),
        segundos={"nivel 1": t1, "nivel 2": t2, "nivel 3": t3},
        generado=generado,
    )
    escribir_informe(salida)
    return salida
