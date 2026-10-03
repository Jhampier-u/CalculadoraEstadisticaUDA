"""Informe legible de la batería de validación numérica.

Se compone exclusivamente a partir de :class:`bateria.Resultados`, las mismas
filas que comprueban las pruebas, y se guarda en ``informes/validacion-numerica.md``.
"""

from __future__ import annotations

import math
import platform
import re
from pathlib import Path

import numpy as np
import scipy
from bateria import (
    CIFRAS_EXIGIDAS,
    CONJUNTOS_SENSIBILIDAD,
    MEDIDAS_NIVEL_2,
    ORDENES,
    PERCENTILES,
    SEMILLA_NIVEL_2,
    TAMANO_MAXIMO,
    VERSION_ERS,
    Contraste,
    Fila,
    Resultados,
    cientifico,
)
from nist import NOMBRES

from core.version import ENGINE_VERSION

RUTA_INFORME = Path(__file__).resolve().parents[2] / "informes" / "validacion-numerica.md"

_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)  # fmt: skip


def _miles(numero: int) -> str:
    """Separador de miles con espacio duro, como en la ERS (10 000), para que no se corte."""
    return f"{numero:,}".replace(",", "\u00a0")


def _celda(texto: str) -> str:
    return texto.replace("|", "\\|")


def _resultado(cumple: bool | None) -> str:
    return {True: "cumple", False: "**NO CUMPLE**", None: "informativa"}[cumple]


def _error(valor: float, *, exacta: bool) -> str:
    if math.isnan(valor):
        return "no ejecutado"
    if math.isinf(valor):
        return "**discrepancia**"
    if valor == 0:
        return "idéntico"
    return "difiere" if exacta else cientifico(valor)


def _frente_a_scipy(c: Contraste) -> str:
    """El error frente a SciPy, o por qué no cuenta (apartado 7.3.2 de la ERS v1.8)."""
    if c.medida.scipy == "no":
        return "sin equivalente en SciPy"
    texto = _error(c.error_scipy, exacta=c.medida.exacta)
    return f"{texto} (informativo)" if c.medida.scipy == "informa" else texto


def _enumera(elementos: tuple[str, ...]) -> str:
    if not elementos:
        return "**nada: la batería no lo detecta**"
    if len(elementos) == 1:
        return elementos[0]
    return f"{', '.join(elementos[:-1])} y {elementos[-1]}"


def _en_orden(conjuntos: set[str]) -> tuple[str, ...]:
    """Conjuntos del NIST en el orden de la Tabla 29."""
    return tuple(nombre for nombre in NOMBRES if nombre in conjuntos)


def _recuento(filas: tuple[Fila, ...]) -> tuple[int, int, int]:
    """(con criterio, fallidas, informativas)."""
    con_criterio = sum(f.cumple is not None for f in filas)
    fallidas = sum(f.cumple is False for f in filas)
    return con_criterio, fallidas, len(filas) - con_criterio


def componer_informe(r: Resultados) -> str:
    n2 = r.nivel2
    fallos_2 = [c for c in n2.contrastes if not c.cumple]
    criterio_1, fallos_1, informativas_1 = _recuento(r.nivel1)
    criterio_3, fallos_3, informativas_3 = _recuento(r.nivel3)
    comparaciones_2 = sum(c.comparaciones for c in n2.contrastes)
    total_fallos = fallos_1 + len(fallos_2) + fallos_3
    version_r = n2.version_r or "no disponible"
    numero_r = re.search(r"R version (\S+)", version_r)
    r_breve = f"R {numero_r[1]}" if numero_r else "R (no disponible)"
    fecha = r.generado
    desfase = f"{fecha:%z}"
    zona = f"UTC{desfase[0].replace('-', '−')}{desfase[1:3]}:{desfase[3:5]}"
    lineas: list[str] = []
    add = lineas.append

    add("# Informe de validación numérica")
    add("")
    add(
        f"**Calculadora Estadística UDA** · motor de cálculo {ENGINE_VERSION} · "
        f"ERS v{VERSION_ERS}, apartados 7.3.1 y 7.3.2 y Anexo B."
    )
    add("")
    add(
        f"Generado el {fecha.day} de {_MESES[fecha.month - 1]} de {fecha.year} a las "
        f"{fecha:%H:%M} ({zona}) con `python tasks.py validar`. Este archivo se "
        "sobrescribe en cada ejecución de la batería: refleja siempre la última."
    )
    add("")
    add("| Entorno | Versión |")
    add("|---|---|")
    add(f"| Python | {platform.python_version()} |")
    add(f"| NumPy | {np.__version__} |")
    add(f"| SciPy | {scipy.__version__} |")
    add(f"| R | {version_r} |")
    add(f"| Sistema | {platform.platform()} |")
    add("")

    add("## Veredicto")
    add("")
    if total_fallos == 0:
        add("**Los tres niveles pasan.** Ninguna comprobación con criterio de aceptación falla.")
    else:
        add(
            f"**La batería no pasa: {total_fallos} comprobaciones no cumplen su criterio.** "
            "El detalle está en cada nivel."
        )
    add("")
    add("| Nivel | Referencia | Comprobaciones con criterio | No cumplen | Informativas | Tiempo |")
    add("|---|---|---:|---:|---:|---:|")
    add(
        f"| 1 | Valores certificados del NIST StRD | {criterio_1} | {fallos_1} | "
        f"{informativas_1} | {r.segundos['nivel 1']:.1f} s |"
    )
    add(
        f"| 2 | SciPy {scipy.__version__} y {r_breve}, {_miles(n2.conjuntos)} conjuntos | "
        f"{len(n2.contrastes)} medidas ({_miles(comparaciones_2)} comparaciones por referencia) | "
        f"{len(fallos_2)} | 0 | {r.segundos['nivel 2']:.1f} s |"
    )
    add(
        f"| 3 | Anexo B de la ERS v{VERSION_ERS} | {criterio_3} | {fallos_3} | {informativas_3} | "
        f"{r.segundos['nivel 3']:.1f} s |"
    )
    add("")

    add("## Nivel 1 · Valores certificados del NIST StRD")
    add("")
    add(
        "Colección *Univariate Summary Statistics*. Los archivos están en "
        "`tests/validation/datos/nist/`, con su procedencia y sus sumas SHA-256 en `FUENTE.md`. "
        "El error relativo se calcula en aritmética racional exacta frente al valor certificado; "
        "las cifras correctas son el *log relative error* del NIST, −log₁₀ del error relativo."
    )
    add("")
    add("| Conjunto | Medida | Obtenido | Certificado | Medición | Criterio | Resultado |")
    add("|---|---|---|---|---|---|---|")
    for f in r.nivel1:
        add(
            f"| {f.grupo} ({f.detalle}) | {f.medida} | `{f.obtenido}` | `{f.referencia}` | "
            f"{f.medicion} | {f.criterio or 'sin criterio en la Tabla 29'} | {_resultado(f.cumple)} |"
        )
    add("")
    exigencias = " y ".join(f"{c} en {nombre}" for nombre, c in CIFRAS_EXIGIDAS.items())
    add(
        "En NumAcc3 y NumAcc4, la Tabla 29 solo fija criterio para la desviación típica: "
        f"cifras correctas, {exigencias}. Su media se muestra a título informativo. En NumAcc4, "
        "8.25 cifras es el máximo alcanzable en doble precisión con esos datos."
    )
    add("")

    add("## Nivel 2 · Referencia independiente: SciPy y R")
    add("")
    ordenes = ", ".join("1/3" if abs(p - 1 / 3) < 1e-15 else f"{p:g}" for p in ORDENES)
    percentiles = ", ".join(f"{p:g}" for p in PERCENTILES)
    add(
        f"**Muestra.** {_miles(n2.conjuntos)} conjuntos generados con la semilla {SEMILLA_NIVEL_2}, "
        f"de {_miles(n2.tamano_minimo)} a {_miles(n2.tamano_maximo)} celdas (tamaños log-uniformes "
        f"hasta {_miles(TAMANO_MAXIMO)}): {_miles(n2.con_repeticiones)} con valores repetidos, "
        f"{_miles(n2.con_ausentes)} con valores ausentes y {_miles(n2.sin_repeticiones_ni_ausentes)} "
        f"sin lo uno ni lo otro. En total, {_miles(n2.observaciones_validas)} observaciones válidas y "
        f"{_miles(n2.celdas_ausentes)} celdas ausentes. Órdenes de cuantil: {ordenes}; "
        f"percentiles: {percentiles}."
    )
    add("")
    add(
        "**Criterio.** Error relativo no superior a 1 × 10⁻¹⁰ frente a cada referencia "
        "(apartado 7.3.2). Los recuentos, el mínimo, el máximo y las modas se exigen idénticos. "
        "Un resultado «no calculable» solo concuerda con NaN en SciPy o NA en R, y con una "
        "referencia nula se exige igualdad exacta. Las medidas de posición se comparan con los "
        "dos métodos de cuantil. R recibe los mismos dobles en binario, sin pasar por texto decimal."
    )
    add("")
    add(
        "**Asimetría y curtosis con valor exacto nulo.** Son las únicas medidas del nivel que "
        "pueden valer cero con datos que varían: dos valores distintos, o datos simétricos. "
        "Frente a un cero exacto, el error relativo no está definido para ninguna implementación "
        "en coma flotante: SciPy y R devuelven ruido de redondeo, y no coinciden ni entre sí. La "
        "batería decide qué conjuntos tienen el valor exacto nulo en aritmética racional, y en "
        "ellos exige que el motor quede al menos tan cerca del cero como cada referencia; si la "
        "referencia da el cero exacto, el motor tiene que darlo."
    )
    add("")
    add(
        "**Pruebas de normalidad (ERS v1.8).** El estadístico y el valor p de Shapiro-Wilk, de "
        "Anderson-Darling y de Kolmogórov-Smirnov con la corrección de Lilliefors, y los cuantiles "
        "teóricos del gráfico Q-Q (Anexo A.8), se contrastan con R: `shapiro.test`, `ad.test` y "
        "`lillie.test` del paquete nortest, y `qnorm(ppoints(n))`. SciPy cuenta para A², D y los "
        "cuantiles teóricos. No cuenta para Shapiro-Wilk, que calcula en parte en precisión simple: "
        "su discrepancia se muestra a título informativo. Y no tiene el valor p de Anderson-Darling "
        "de D'Agostino y Stephens, que interpola en tablas, ni el de Lilliefors. Fuera del dominio "
        "de cada prueba —Shapiro-Wilk, de 3 a 5000 datos; Anderson-Darling, desde 8; "
        "Kolmogórov-Smirnov, desde 5— o sin variación, la prueba no es calculable en las tres "
        "implementaciones."
    )
    add("")
    if n2.problema_r is not None:
        add(f"**R no se ha ejecutado:** {_celda(n2.problema_r)}")
        add("")
    add(
        "| Medida | Comparaciones | Error máximo frente a SciPy | Error máximo frente a R | Criterio | Resultado |"
    )
    add("|---|---:|---|---|---|---|")
    for c in n2.contrastes:
        exacta = c.medida.exacta
        add(
            f"| {c.medida.etiqueta} | {_miles(c.comparaciones)} | {_frente_a_scipy(c)} | "
            f"{_error(c.error_r, exacta=exacta)} | {c.criterio} | {_resultado(c.cumple)} |"
        )
    add("")
    nulas = [c for c in n2.contrastes if c.medida.puede_ser_nula]
    if nulas:
        add("### Valor exacto nulo")
        add("")
        add(
            "| Medida | Conjuntos con valor exacto nulo | Mayor valor absoluto del motor | "
            "De SciPy | De R | Resultado |"
        )
        add("|---|---:|---|---|---|---|")
        for c in nulas:
            ruidos = (c.ruido_motor, c.ruido_scipy, c.ruido_r)
            textos = [
                "no ejecutado" if math.isnan(ruido) else cientifico(ruido) if ruido else "0"
                for ruido in ruidos
            ]
            add(
                f"| {c.medida.etiqueta} | {_miles(c.ceros_exactos)} | {textos[0]} | {textos[1]} | "
                f"{textos[2]} | {_resultado(c.cumple)} |"
            )
        add("")
    if fallos_2:
        add("### Discrepancias")
        add("")
        for c in fallos_2:
            for referencia, peor in (("SciPy", c.peor_scipy), ("R", c.peor_r)):
                if peor:
                    add(f"- {c.medida.etiqueta}, frente a {referencia}: {_celda(peor)}")
        add("")
    add("### Funciones de referencia")
    add("")
    add("| Medida | SciPy o NumPy | R |")
    add("|---|---|---|")
    for c in n2.contrastes:
        add(f"| {c.medida.etiqueta} | `{c.medida.funcion_scipy}` | `{c.medida.funcion_r}` |")
    add("")
    add(
        "SciPy no tiene función propia para la suma, la mediana, la moda ni el rango; para esas "
        "medidas se usa NumPy. R no trae varianza poblacional, error típico ni coeficiente de "
        "variación, que se obtienen de `var` y `sd` como es habitual en R. Tampoco trae asimetría "
        "ni curtosis: se calculan en R base con los momentos centrales divididos entre n, sobre "
        "d = x − mean(x), como fija el Anexo A.7. Anderson-Darling y Lilliefors son del paquete "
        "nortest, de CRAN, el único que la referencia necesita fuera de la instalación base."
    )
    add("")

    add(f"## Nivel 3 · Anexo B de la ERS v{VERSION_ERS}")
    add("")
    add(
        "Conjuntos de las Tablas 35 y 42 y, en la Tabla 45, dos del NIST. Criterio del Anexo B: "
        "coincidencia hasta el sexto "
        "decimal, que se comprueba comparando el valor redondeado a seis decimales, o a los que "
        "muestre la tabla, con el texto de la ERS."
    )
    add("")
    add("| Tabla | Medida | Esperado | Obtenido | Resultado |")
    add("|---|---|---|---|---|")
    for f in r.nivel3:
        add(
            f"| {f.grupo} | {_celda(f.medida)} | {_celda(f.referencia)} | {_celda(f.obtenido)} | "
            f"{_resultado(f.cumple)} |"
        )
    add("")

    add("## Sensibilidad de la batería")
    add("")
    add(
        "Una batería que no puede fallar no demuestra nada. En cada ejecución se le presentan dos "
        "motores defectuosos y se anota qué comprobaciones los rechazan. Si alguno pasara, las "
        "pruebas de la batería fallarían."
    )
    add("")
    s = r.sensibilidad
    etiquetas = {m.clave: m.etiqueta for m in MEDIDAS_NIVEL_2}
    add("| Motor defectuoso | Lo rechazan |")
    add("|---|---|")
    for forma, conjuntos in s.formula_prohibida.items():
        add(
            f"| Desviación típica por suma de cuadrados, √((Σx² − (Σx)²/n) / (n − 1)), con {forma} "
            f"| nivel 1: {_enumera(conjuntos)} |"
        )
    rechazo_2 = (
        f"nivel 2: {_enumera(tuple(etiquetas[c] for c in s.convenio_equivocado))}"
        if s.problema_r is None
        else f"no ejecutado: {_celda(s.problema_r)}"
    )
    add(
        f"| Tercer cuartil del tipo 6 cuando se pide el del tipo 7, sobre "
        f"{CONJUNTOS_SENSIBILIDAD} conjuntos | {rechazo_2} |"
    )
    add("")
    rechazos = [set(conjuntos) for conjuntos in s.formula_prohibida.values()]
    siempre = set.intersection(*rechazos) if rechazos else set()
    a_veces = set().union(*rechazos) - siempre
    if a_veces:
        add(
            f"La fórmula por suma de cuadrados la rechazan {_enumera(_en_orden(siempre))} con "
            f"cualquier forma de sumar, pero {_enumera(_en_orden(a_veces))} solo con alguna: su "
            "resultado depende de cómo se acumulen las sumas, y con algunas formas los errores de "
            "redondeo se compensan. Es lo que recoge la nota de la Tabla 29 de la ERS."
        )
        add("")

    add("## Fuera del veredicto")
    add("")
    add(
        "- **Tabla 41, casos negativos.** No forma parte de esta batería, que contrasta valores: "
        "el prompt E-09 la limita a las Tablas 36 a 40, y sus nueve casos se comprueban con la "
        "misma tarea en `tests/validation/test_casos_negativos.py`. La batería añade la moda de "
        "Facultad del Anexo B.5 y las Tablas 43 y 44 del B.8, que tienen el mismo carácter de "
        "valores esperados."
    )
    add("")

    add("## Cómo reproducirlo")
    add("")
    add("```bash")
    add("python tasks.py validar")
    add("```")
    add("")
    add(
        "Hace falta R 4 o posterior: la batería busca `Rscript` en la variable de entorno "
        "`RSCRIPT`, en el `PATH` y, en Windows, en la instalación por defecto. Sin R, el nivel 2 "
        "falla en lugar de omitirse, porque el apartado 7.3.2 exige las dos referencias. "
        "La semilla es fija: dos ejecuciones con las mismas versiones producen las mismas cifras."
    )
    add("")
    return "\n".join(lineas)


def escribir_informe(r: Resultados, ruta: Path = RUTA_INFORME) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(componer_informe(r), encoding="utf-8", newline="\n")
    return ruta
