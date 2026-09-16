"""Pasos del recorrido guiado (RF-TUT-01, Tabla 20).

El recorrido cubre el flujo completo que pide RF-TUT-01 —cargar datos, tipificar variables,
seleccionar medidas, interpretar el resultado y exportar— sobre la interfaz real y con el
conjunto de ejemplo ya cargado: no es un documento aparte, sino una secuencia de pasos que
señalan la zona de la que hablan (Tabla 13).

El recorrido vive en la base de datos y lo edita el administrador (RF-TUT-05): esto es solo la
semilla, y es también el único sitio donde están escritos sus textos (RNF-I18N-01).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

__all__ = ["TOUR", "TourStep"]


@dataclass(frozen=True, slots=True)
class TourStep:
    """Un paso del recorrido: lo que cuenta y la zona de la pantalla que señala."""

    key: str
    order: int
    zone: str
    """El identificador de la zona que se resalta mientras dura el paso (Tabla 13)."""

    title: str
    text: str


TOUR: Final[tuple[TourStep, ...]] = (
    TourStep(
        key="datos",
        order=1,
        zone="zona-datos",
        title="1. Cargue sus datos",
        text=(
            "Esta es la rejilla: se escribe en ella como en una hoja de cálculo y admite pegar "
            "un bloque copiado de otra. Con «Importar archivo» se carga un CSV, TSV o XLSX, "
            "después de revisar su vista previa. Para el recorrido hemos cargado el ejemplo del Anexo B.1 "
            "de la especificación: 24 estudiantes con su puntaje y su facultad. Con «Cargar un "
            "ejemplo» puede volver a él cuando quiera."
        ),
    ),
    TourStep(
        key="tipificar",
        order=2,
        zone="zona-datos",
        title="2. Revise la escala de cada variable",
        text=(
            "Bajo el nombre de cada columna está su escala de medida, que el programa infiere y "
            "usted puede cambiar. No es un detalle: la escala decide qué se puede calcular. "
            "Puntaje es métrica, así que admite media y varianza; Facultad es nominal, así que "
            "no las admite, y el programa no se las ofrecerá."
        ),
    ),
    TourStep(
        key="seleccionar",
        order=3,
        zone="zona-variables",
        title="3. Elija qué calcular",
        text=(
            "Elija una o varias variables y marque las medidas. Solo se ofrece lo que admiten "
            "todas las variables elegidas; lo demás está bajo «No disponibles», con el motivo de "
            "cada una. Arriba, la barra de módulos cambia entre descriptivos, frecuencias, "
            "gráficos y tamaño de muestra."
        ),
    ),
    TourStep(
        key="convenios",
        order=4,
        zone="zona-convenios",
        title="4. Compruebe el convenio vigente",
        text=(
            "Dos programas correctos pueden dar cifras distintas porque aplican convenios "
            "distintos. Aquí están los suyos a la vista: base de la varianza, método de cuantil, "
            "regla de intervalos, criterio de valores atípicos y decimales. Si los cambia, los "
            "resultados que ya tenga se recalculan solos."
        ),
    ),
    TourStep(
        key="interpretar",
        order=5,
        zone="zona-resultados",
        title="5. Interprete el resultado",
        text=(
            "Cada cálculo añade una tarjeta, y las anteriores se quedan. La tarjeta dice con qué "
            "convenio y con qué versión del motor se obtuvo, cuántos valores válidos y omitidos "
            "usó, y junto a cada cifra tiene «Cómo se calculó»: la fórmula, la sustitución con "
            "sus números y la referencia. Ninguna cifra aparece sin poder explicarse."
        ),
    ),
    TourStep(
        key="exportar",
        order=6,
        zone="zona-exportacion",
        title="6. Llévese el resultado",
        text=(
            "Con una tarjeta en el lienzo aparece la barra de exportación: PDF con portada, "
            "datos de origen y convenios, o XLSX con una hoja por tabla. Cada tarjeta se exporta "
            "también por separado, cada gráfico en PNG y SVG, y cualquier tabla se copia al "
            "portapapeles. Las cifras del documento son exactamente las de la pantalla."
        ),
    ),
)
"""Los pasos, en orden. Cubren las cinco etapas de RF-TUT-01."""
