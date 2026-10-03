"""Prueba de normalidad: si los datos de una variable se ajustan a una distribución normal.

Ruta ``POST /api/v1/normality`` de la Tabla 14 (ERS v1.8). Requisitos RF-NOR-01 a RF-NOR-06 y
Anexos A.8 y B.9. La pidió el solicitante en la reunión de avance del 30 de septiembre de 2026:
un tipo de cálculo más, por variable y no por grupos, en el que lo importante es el valor p.

Cada resultado lleva lo que muestra Minitab —n, media, desviación típica, estadístico y valor p—,
la conclusión con α = 0.05, si la prueba es la que recomienda el acta para ese n, y su explicación,
obligatoria como la de toda medida (RF-EXP-02). Con cada variable van los puntos de su gráfico
Q-Q normal y la recta de la normal ajustada.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictInt, field_validator

from app.schemas.common import (
    ExplanationBlock,
    NonBlankText,
    RequestModel,
    ResourceId,
    ResponseModel,
    contract_error,
)

__all__ = [
    "NormalityRequest",
    "NormalityResponse",
    "NormalityTestName",
    "NormalityTestResult",
    "NormalityVariableResult",
    "QQPlotData",
]

NormalityTestName = Literal["anderson_darling", "kolmogorov_smirnov", "shapiro_wilk"]
"""Las tres pruebas del acta, con las claves del núcleo (Anexo A.8)."""


class NormalityRequest(RequestModel):
    """Qué variables de un conjunto de la sesión se prueban y con qué pruebas."""

    dataset_id: ResourceId = Field(
        alias="conjuntoId", description="Conjunto de datos de la sesión."
    )
    variables: list[NonBlankText] = Field(
        min_length=1,
        description="Variables métricas cuya normalidad se prueba, cada una por separado, sin repetir.",
    )
    tests: list[NormalityTestName] = Field(
        alias="pruebas",
        min_length=1,
        description=(
            "Pruebas que se aplican a cada variable, sin repetir. Las tres se ofrecen siempre; el "
            "resultado dice si la elegida es la recomendada para su n: Anderson-Darling con más "
            "de 30 datos, Kolmogórov-Smirnov con más de 50 y Shapiro-Wilk con menos de 50."
        ),
    )
    decimals: StrictInt = Field(
        default=3,
        ge=0,
        le=10,
        alias="decimales",
        description="Decimales de presentación. El cálculo interno nunca redondea (RF-CAL-11).",
    )

    @field_validator("variables", "tests")
    @classmethod
    def _without_repetitions(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise contract_error("valor_repetido")
        return values


class NormalityTestResult(ResponseModel):
    """Una prueba sobre una variable (Anexo A.8)."""

    test: NormalityTestName = Field(alias="prueba")
    name: str = Field(alias="nombre", description="Nombre de la prueba, para mostrarlo.")
    symbol: str = Field(alias="simbolo", description="Símbolo del estadístico: A², D o W.")
    statistic: float | None = Field(
        alias="estadistico",
        description="El estadístico, en doble precisión; null si la prueba no es calculable.",
    )
    adjusted_statistic: float | None = Field(
        alias="estadisticoAjustado",
        description=(
            "En Anderson-Darling, A*² = A²(1 + 0.75/n + 2.25/n²), del que sale el valor p; "
            "null en las otras dos."
        ),
    )
    p_value: float | None = Field(alias="valorP", description="El valor p, en doble precisión.")
    presented_statistic: str | None = Field(
        alias="estadisticoPresentado",
        description="El estadístico con los decimales del criterio de presentación.",
    )
    presented_p_value: str | None = Field(
        alias="valorPPresentado",
        description=(
            "El valor p con los decimales del criterio de presentación, en notación científica "
            "si con ellos se leería cero."
        ),
    )
    alpha: float = Field(alias="alfa", description="Nivel de significación: 0.05.")
    rejects_normality: bool | None = Field(
        alias="rechazaNormalidad",
        description="true si el valor p es menor que α; null si la prueba no es calculable.",
    )
    conclusion: str = Field(description="La conclusión, en palabras; vacía si no es calculable.")
    recommended: bool = Field(
        alias="recomendada", description="Si es una de las que el acta recomienda para este n."
    )
    valid_n: int = Field(alias="nValidos")
    missing_n: int = Field(alias="nOmitidos")
    mean: float | None = Field(alias="media", description="Media de la muestra.")
    std_dev: float | None = Field(
        alias="desviacionTipica",
        description="Desviación típica de la muestra, con n − 1, sea cual sea el criterio.",
    )
    warnings: list[str] = Field(alias="advertencias")
    not_computable_reason: str | None = Field(alias="motivoNoCalculable")
    explanation: ExplanationBlock = Field(alias="explicacion")
    engine_version: str = Field(alias="motorVersion")


class QQPlotData(ResponseModel):
    """Los puntos del gráfico Q-Q normal de una variable y su recta de referencia."""

    theoretical: list[float] = Field(
        alias="teoricos",
        description="Cuantiles de la normal tipificada: Φ⁻¹ de ppoints(n), como qqnorm de R.",
    )
    observed: list[float] = Field(alias="observados", description="Los datos, ordenados.")
    intercept: float = Field(alias="ordenada", description="x̄: la recta es y = x̄ + s·z.")
    slope: float = Field(alias="pendiente", description="s, la desviación típica muestral.")
    line_x: list[float] = Field(
        alias="rectaX",
        description="Los extremos de la recta en el eje teórico: el menor y el mayor cuantil.",
    )
    line_y: list[float] = Field(
        alias="rectaY", description="x̄ + s·z en esos extremos, para dibujarla sin calcular nada."
    )
    explanation: ExplanationBlock = Field(
        alias="explicacion",
        description="Cómo se obtienen los puntos: posiciones de Blom, como qqnorm de R (RF-EXP-02).",
    )


class NormalityVariableResult(ResponseModel):
    """Las pruebas de una variable, en el orden en que se pidieron, y su gráfico Q-Q."""

    variable: str
    recommended_tests: list[NormalityTestName] = Field(
        alias="pruebasRecomendadas",
        description="Las que recomienda el acta para el n de esta variable.",
    )
    results: list[NormalityTestResult] = Field(alias="resultados")
    qq: QQPlotData | None = Field(
        description="El gráfico Q-Q; null si la variable no tiene variación que dibujar."
    )


class NormalityResponse(ResponseModel):
    """La prueba de normalidad de cada variable pedida."""

    dataset_id: str = Field(alias="conjuntoId")
    engine_version: str = Field(alias="motorVersion")
    variables: list[NormalityVariableResult]
