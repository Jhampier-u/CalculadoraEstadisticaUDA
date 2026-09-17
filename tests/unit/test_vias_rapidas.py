"""Las vías rápidas dan exactamente lo mismo que el camino celda a celda (medida de rendimiento).

La medida de rendimiento del paso 3 del plan de cierre encontró que importar un archivo de 10 MB
costaba unos 5 s de CPU en la vista previa y otros 10 s al confirmar, con un solo usuario: la
fila de la Tabla 21 pide 5 s de p95 con 20. Casi todo eran pasos de Python por celda: dos
expresiones regulares por celda para decidir el separador decimal, otra para leer cada número,
comprobaciones de tipo al inferir la escala y al construir cada variable.

Las vías rápidas hacen el mismo trabajo por columnas, en C: ``all(map(patrón.fullmatch, ...))``,
``map(int, ...)``, ``set(map(type, ...))``. Y cuando una columna se sale de lo que la vía rápida
sabe tratar —un salto de línea dentro de una celda, un número que no cabe en doble precisión, un
tipo que no es número ni texto—, vuelven al camino de siempre.

Aquí cada una se contrasta con la implementación que sustituye, copiada tal cual como oráculo, sobre
celdas generadas por Hypothesis con lo que suele romper una importación: separadores de miles,
coma decimal, notación científica, «1e400», dígitos que no son ASCII, saltos de línea, celdas
ilegibles, booleanos. El resultado tiene que ser idéntico, tipos de los números incluidos: 62 y
62.0 no se muestran igual.

Escritas antes que la implementación.
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.schemas.datasets import DecimalSeparator, Delimiter
from app.services.importing import (
    UNREADABLE,
    DecimalDecision,
    ImportLimits,
    RawCell,
    Unreadable,
    _column_verdict,
    _typed_column,
    _Verdict,
    decide_decimal_separator,
    read_delimited,
)
from core.inference import IDENTIFIER_DISTINCT_LIMIT, ScaleInference, infer_scale
from core.models import CellValue, DomainError, Scalar, Scale, Variable
from core.scales import (
    Incompatibility,
    IncompatibilityKind,
    TypedVariable,
    Typing,
    category_text,
    type_variable,
)

# ─────────────────────────────── los oráculos: el código que se sustituye ───────────────────────────────

_NUMERO = {
    DecimalSeparator.POINT: re.compile(
        r"[+-]?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
    ),
    DecimalSeparator.COMMA: re.compile(
        r"[+-]?(?:(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]+)?|,[0-9]+)(?:[eE][+-]?[0-9]+)?"
    ),
}
_AGRUPACION = {DecimalSeparator.POINT: ",", DecimalSeparator.COMMA: "."}


def _oraculo_parse_number(token: str, separator: DecimalSeparator) -> int | float | None:
    pattern = _NUMERO.get(separator)
    if pattern is None or pattern.fullmatch(token) is None:
        return None
    normalized = token.replace(_AGRUPACION[separator], "")
    if separator is DecimalSeparator.COMMA:
        normalized = normalized.replace(",", ".")
    try:
        if "." not in normalized and "e" not in normalized.lower():
            return int(normalized)
        number = float(normalized)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _oraculo_column_verdict(cells: Sequence[RawCell]) -> _Verdict | None:
    point = comma = ambiguous = False
    for token in (cell for cell in cells if isinstance(cell, str)):
        as_point = _NUMERO[DecimalSeparator.POINT].fullmatch(token) is not None
        as_comma = _NUMERO[DecimalSeparator.COMMA].fullmatch(token) is not None
        if not (as_point or as_comma):
            return None
        if "," not in token and "." not in token:
            continue
        if as_point and as_comma:
            ambiguous = True
        elif as_point:
            point = True
        else:
            comma = True
    if point and comma:
        return _Verdict.CONFLICT
    if point:
        return _Verdict.POINT
    if comma:
        return _Verdict.COMMA
    return _Verdict.AMBIGUOUS if ambiguous else None


def _oraculo_is_number_de_inferencia(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _oraculo_infer_scale(values: Sequence[CellValue | bool]) -> ScaleInference:
    present = [value for value in values if value is not None]
    if all(_oraculo_is_number_de_inferencia(value) for value in present):
        return ScaleInference(scale=Scale.METRIC, identifier=False, categories_n=None)
    distinct = len(set(present))
    return ScaleInference(
        scale=Scale.NOMINAL,
        identifier=distinct > IDENTIFIER_DISTINCT_LIMIT,
        categories_n=distinct,
    )


def _oraculo_as_text(cell: str | int | float) -> str:
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return str(cell)


def _oraculo_typed_column(
    cells: Sequence[RawCell], decision: DecimalDecision, name: str
) -> tuple[list[int | float | str | None], ScaleInference, int, int]:
    missing = sum(1 for cell in cells if cell is None)
    unreadable = sum(1 for cell in cells if isinstance(cell, Unreadable))
    readable: list[str | int | float | None] = [
        None if isinstance(cell, Unreadable) else cell for cell in cells
    ]
    if name in decision.undecided:
        placeholders = [0 if isinstance(cell, str) else cell for cell in readable]
        return readable, _oraculo_infer_scale(placeholders), missing, unreadable
    # Desde la decisión 1 tras la revisión E-28, el separador es el de la columna.
    separator = decision.separators.get(name) or DecimalSeparator.POINT
    parsed = [
        _oraculo_parse_number(cell, separator) if isinstance(cell, str) else cell
        for cell in readable
    ]
    values: list[int | float | str | None]
    if all(
        value is not None for value, cell in zip(parsed, readable, strict=True) if cell is not None
    ):
        values = list(parsed)
    else:
        values = [None if cell is None else _oraculo_as_text(cell) for cell in readable]
    return values, _oraculo_infer_scale(values), missing, unreadable


_DECIMAL = re.compile(r"[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+-]?\d+)?")


def _oraculo_parse_decimal(text: str) -> int | float | None:
    token = text.strip()
    if not _DECIMAL.fullmatch(token):
        return None
    normalized = token.replace(",", ".")
    if re.fullmatch(r"[+-]?\d+", normalized):
        return int(normalized)
    number = float(normalized)
    return number if math.isfinite(number) else None


def _oraculo_as_number(value: CellValue) -> int | float | None:
    if isinstance(value, str):
        return _oraculo_parse_decimal(value)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value


def _oraculo_blank_to_none(cell: CellValue) -> CellValue:
    if isinstance(cell, str) and not cell.strip():
        return None
    return cell


def _oraculo_infer_typing(cells: Sequence[CellValue]) -> Typing:
    values = [_oraculo_blank_to_none(cell) for cell in cells]
    as_numbers = [_oraculo_as_number(value) for value in values]
    numeric = all(
        number is not None
        for number, value in zip(as_numbers, values, strict=True)
        if value is not None
    )
    inference = _oraculo_infer_scale(as_numbers if numeric else values)
    return Typing(scale=inference.scale, identifier=inference.identifier)


def _oraculo_metric_cell(
    position: int, value: Scalar
) -> tuple[CellValue | None, Incompatibility | None]:
    if isinstance(value, str):
        number = _oraculo_parse_decimal(value)
        if number is not None:
            return number, None
    # Los motivos llevan la acción correctora desde la revisión E-28 (RF-IUS-07); lo demás, igual.
    if isinstance(value, bool) or not isinstance(value, int | float):
        reason = (
            f"«{value}» no es un número, y la variable es métrica: corrija el valor o cambie la "
            "escala de la columna."
        )
        return None, Incompatibility(position, value, IncompatibilityKind.NOT_NUMERIC, reason)
    try:
        representable = math.isfinite(float(value))
    except OverflowError:
        representable = False
    if not representable:
        reason = (
            "El valor no es un número finito que quepa en doble precisión: corrija el valor o "
            "cambie la escala de la columna."
        )
        return None, Incompatibility(position, value, IncompatibilityKind.NOT_REPRESENTABLE, reason)
    return value, None


def _oraculo_ordinal_cell(
    position: int, value: Scalar, categories: tuple[str, ...]
) -> tuple[CellValue | None, Incompatibility | None]:
    text = category_text(value)
    if text in categories:
        return text, None
    reason = (
        f"«{text}» no figura en el orden de categorías declarado: corrija el valor o añada la "
        "categoría al orden de la columna."
    )
    return None, Incompatibility(position, value, IncompatibilityKind.UNDECLARED_CATEGORY, reason)


def _oraculo_type_variable(
    name: str, cells: Sequence[CellValue], typing: Typing | None = None
) -> TypedVariable:
    cells = tuple(cells)
    inferred = typing is None
    typing = _oraculo_infer_typing(cells) if typing is None else typing
    values: list[CellValue] = []
    incompatible: list[Incompatibility] = []
    for position, cell in enumerate(cells):
        value = _oraculo_blank_to_none(cell)
        if value is None:
            values.append(None)
            continue
        problem: Incompatibility | None = None
        if typing.scale is Scale.METRIC:
            value, problem = _oraculo_metric_cell(position, value)
        elif typing.scale is Scale.ORDINAL:
            assert typing.categories is not None
            value, problem = _oraculo_ordinal_cell(position, value, typing.categories)
        values.append(value)
        if problem is not None:
            incompatible.append(problem)
    variable = Variable(
        name=name,
        scale=typing.scale,
        values=tuple(values),
        categories=typing.categories,
        discrete=typing.discrete,
        identifier=typing.identifier,
    )
    return TypedVariable(cells, typing, inferred, variable, tuple(incompatible))


def _oraculo_valida_metrica(name: str, values: Sequence[object]) -> str | None:
    """El mensaje con que ``Variable`` rechazaba una métrica, o ``None`` si la admitía."""
    for index, value in enumerate(values):
        if value is None:
            continue
        if not (isinstance(value, int | float) and not isinstance(value, bool)):
            return (
                f"La variable métrica {name!r} contiene el valor no numérico "
                f"{value!r} en la posición {index}."
            )
        try:
            number = float(value)
        except OverflowError:
            return (
                f"La variable métrica {name!r} contiene en la posición {index} un "
                f"entero de {len(str(abs(int(value))))} cifras, que no cabe en doble "
                "precisión: el mayor valor representable es 1.797693 × 10³⁰⁸."
            )
        if not math.isfinite(number):
            return (
                f"La variable métrica {name!r} contiene el valor no finito "
                f"{value!r} en la posición {index}. Un NaN o un infinito "
                "contaminarían en silencio todos los cálculos; trátelo como "
                "valor ausente."
            )
    return None


def _oraculo_text_cell(field: str) -> RawCell:
    value = field.strip()
    if not value:
        return None
    if "�" in value:
        return UNREADABLE
    return value


class _IlegibleError(Exception):
    pass


def _oraculo_read_delimited(
    text_content: str, delimiter: Delimiter, *, header: bool, limits: ImportLimits
) -> tuple[list[str], list[list[RawCell]], int] | tuple[str, int | None]:
    """El resultado del camino de siempre: la tabla, o el tipo y la fila del error."""
    from app.errors import ApiError
    from app.services.importing import _generated_name, _header_names

    reader = csv.reader(
        io.StringIO(text_content, newline=""),
        delimiter={Delimiter.COMMA: ",", Delimiter.SEMICOLON: ";", Delimiter.TAB: "\t"}[delimiter],
        strict=True,
    )

    def records() -> Iterator[list[RawCell]]:
        while True:
            try:
                record = next(reader)
            except StopIteration:
                return
            except csv.Error as error:
                raise _IlegibleError from error
            if any("\x00" in field for field in record):
                raise _IlegibleError
            yield [_oraculo_text_cell(field) for field in record]

    names: list[str] | None = None
    columns: list[list[RawCell]] = []
    row_count = 0
    blank_rows = 0

    def add_row(cells: Sequence[RawCell]) -> None:
        nonlocal row_count
        row_count += 1
        if row_count <= limits.max_rows:
            for index, column in enumerate(columns):
                column.append(cells[index] if index < len(cells) else None)

    try:
        try:
            for cells in records():
                if all(cell is None for cell in cells):
                    if names is not None:
                        blank_rows += 1
                    continue
                if names is None:
                    if header:
                        names = _header_names(cells)
                    else:
                        width = max(i for i, cell in enumerate(cells) if cell is not None) + 1
                        names = [_generated_name(position) for position in range(1, width + 1)]
                    if len(names) > limits.max_columns:
                        return ("demasiadas_columnas", None)
                    columns = [[] for _ in names]
                    if header:
                        continue
                for _ in range(blank_rows):
                    add_row(())
                blank_rows = 0
                if any(cell is not None for cell in cells[len(names) :]):
                    return ("fila_con_celdas_de_mas", row_count + 1)
                add_row(cells)
        except _IlegibleError:
            if names is None and header:
                return ("archivo_danado", None)
            return ("archivo_danado", row_count + blank_rows + 1)
    except ApiError:  # pragma: no cover - el oráculo no lanza errores de la interfaz
        raise
    if row_count > limits.max_rows:
        return ("demasiadas_filas", row_count)
    return (names or [], columns, row_count)


# ─────────────────────────────── los datos que se generan ───────────────────────────────

_TEXTOS = st.sampled_from(
    [
        "abc", "N/A", "Calle 5, portal 2", "12", "-3", "+7", "007", "0", "-0", "12.5", ".5", "1.",
        "1e5", "1.5e-3", "1E+2", "12,5", ",5", "1,234", "1.234", "1.234.567", "1,234.5",
        "1.234,5", "3,000,000.25", "1..2", "--1", "1_000", "inf", "nan", "١٢", "²", "1e400",
        "-1e400", "12\n5", "5\n", "99999999999999999999", "1,23", "12.345,678", "0,5", "e5",
        "1e", "+.5", "-,5", "1.0", "2.50", "72.5", "4000.25", "Administración",
    ]
)  # fmt: skip
_DIGITOS = st.from_regex(r"[0-9]{1,6}", fullmatch=True)
_DECIMALES = st.from_regex(r"-?[0-9]{1,4}\.[0-9]{1,3}", fullmatch=True)
_CON_COMA = st.from_regex(r"-?[0-9]{1,4},[0-9]{1,3}", fullmatch=True)
_FICHAS = st.one_of(_TEXTOS, _DIGITOS, _DECIMALES, _CON_COMA)

_CELDAS_DE_ARCHIVO = st.one_of(
    st.none(),
    st.just(UNREADABLE),
    _FICHAS,
    st.integers(min_value=-(10**20), max_value=10**20),
    st.floats(allow_nan=False, allow_infinity=False),
)
"""Lo que puede traer una celda leída de un CSV o de un XLSX (``RawCell``)."""


def _columnas_homogeneas() -> st.SearchStrategy[list[RawCell]]:
    """Columnas del caso común, que es el de la vía rápida: toda de enteros, toda de decimales
    o toda de textos, con algún vacío."""
    return st.one_of(
        st.lists(st.one_of(_DIGITOS, st.none()), max_size=60),
        st.lists(st.one_of(_DECIMALES, st.none()), max_size=60),
        st.lists(st.one_of(_CON_COMA, st.none()), max_size=60),
        st.lists(st.one_of(_TEXTOS, st.none(), st.just(UNREADABLE)), max_size=60),
        st.lists(st.one_of(_DECIMALES, _DIGITOS, st.none(), st.just("")), max_size=60),
        st.lists(_CELDAS_DE_ARCHIVO, max_size=60),
    )


# ─────────────────────────────── el separador decimal ───────────────────────────────


@given(_columnas_homogeneas())
def test_el_veredicto_de_una_columna_es_el_de_siempre(celdas: list[RawCell]) -> None:
    assert _column_verdict(celdas) == _oraculo_column_verdict(celdas)


@given(st.lists(_columnas_homogeneas(), min_size=1, max_size=4))
def test_la_decision_del_separador_es_la_del_veredicto_de_cada_columna(
    columnas: list[list[RawCell]],
) -> None:
    """Decisión 1 tras la revisión E-28 (RF-IMP-05): cada columna se decide solo con sus valores.
    La que dice punto o coma se lee con él; la ambigua o la que mezcla las dos convenciones espera
    confirmación; la que no dice nada no tiene separador. Antes, la evidencia de una columna
    decidía las demás, y dos columnas con convenciones opuestas dejaban todas pendientes."""
    nombradas = [(f"C{i}", celdas) for i, celdas in enumerate(columnas)]
    veredictos = {nombre: _oraculo_column_verdict(celdas) for nombre, celdas in nombradas}
    decision = decide_decimal_separator(nombradas)
    assert dict(decision.separators) == {
        nombre: DecimalSeparator.POINT if veredicto is _Verdict.POINT else DecimalSeparator.COMMA
        for nombre, veredicto in veredictos.items()
        if veredicto in (_Verdict.POINT, _Verdict.COMMA)
    }
    assert decision.undecided == tuple(
        nombre
        for nombre, veredicto in veredictos.items()
        if veredicto in (_Verdict.AMBIGUOUS, _Verdict.CONFLICT)
    )


# ─────────────────────────────── las columnas tipadas ───────────────────────────────

_DECISIONES = st.one_of(
    st.just(DecimalDecision(separators={}, undecided=())),
    st.just(DecimalDecision(separators={"C": DecimalSeparator.POINT}, undecided=())),
    st.just(DecimalDecision(separators={"C": DecimalSeparator.COMMA}, undecided=())),
    st.just(DecimalDecision(separators={"Otra": DecimalSeparator.COMMA}, undecided=())),
    st.just(DecimalDecision(separators={}, undecided=("C",))),
)


def _con_tipos(valores: Iterable[object]) -> list[tuple[type, object]]:
    return [(type(valor), valor) for valor in valores]


@given(_columnas_homogeneas(), _DECISIONES)
def test_una_columna_tipada_es_la_de_siempre(
    celdas: list[RawCell], decision: DecimalDecision
) -> None:
    columna = _typed_column("C", celdas, decision)
    valores, inferencia, vacias, ilegibles = _oraculo_typed_column(celdas, decision, "C")
    assert _con_tipos(columna.values) == _con_tipos(valores)
    assert (columna.inference, columna.missing_n, columna.uninterpretable_n) == (
        inferencia,
        vacias,
        ilegibles,
    )


# ─────────────────────────────── la escala inferida (núcleo) ───────────────────────────────

_VALORES = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(10**30), max_value=10**30),
    st.floats(allow_nan=True, allow_infinity=True),
    _FICHAS,
)


@given(
    st.one_of(
        st.lists(st.one_of(st.none(), st.integers(-9, 9)), max_size=60),
        st.lists(st.one_of(st.none(), st.floats(allow_nan=False)), max_size=60),
        st.lists(_VALORES, max_size=60),
    )
)
def test_la_escala_inferida_es_la_de_siempre(valores: list[object]) -> None:
    assert infer_scale(valores) == _oraculo_infer_scale(valores)  # type: ignore[arg-type]


# ─────────────────────────────── la variable tipificada (núcleo) ───────────────────────────────

_CELDAS_DE_CONJUNTO = st.one_of(
    st.none(),
    st.just(""),
    st.just("  "),
    st.booleans(),
    st.integers(min_value=-(10**400), max_value=10**400),
    st.floats(allow_nan=True, allow_infinity=True),
    _FICHAS,
)
"""Lo que puede llegar a ``type_variable``: la rejilla, una importación, la interfaz."""

_TIPIFICACIONES = st.one_of(
    st.none(),
    st.just(Typing(scale=Scale.METRIC)),
    st.just(Typing(scale=Scale.METRIC, discrete=True)),
    st.just(Typing(scale=Scale.NOMINAL)),
    st.just(Typing(scale=Scale.ORDINAL, categories=("1", "2", "3", "abc"))),
)


def _tipificada_o_error(construir: object) -> tuple[str, object]:
    try:
        return ("variable", construir())  # type: ignore[operator]
    except DomainError as error:
        return ("error", str(error))


@given(
    st.one_of(
        st.lists(st.one_of(st.none(), st.integers(1, 5)), max_size=60),
        st.lists(st.one_of(st.none(), st.floats(-1e6, 1e6)), max_size=60),
        st.lists(_CELDAS_DE_CONJUNTO, max_size=60),
    ),
    _TIPIFICACIONES,
)
def test_la_variable_tipificada_es_la_de_siempre(
    celdas: list[CellValue], tipificacion: Typing | None
) -> None:
    nueva = _tipificada_o_error(lambda: type_variable("V", celdas, tipificacion))
    vieja = _tipificada_o_error(lambda: _oraculo_type_variable("V", celdas, tipificacion))
    assert nueva[0] == vieja[0]
    if nueva[0] == "error":
        assert nueva == vieja
        return
    antes: TypedVariable = vieja[1]  # type: ignore[assignment]
    ahora: TypedVariable = nueva[1]  # type: ignore[assignment]
    # Desde Python 3.13, una dataclass se compara campo a campo, y una celda NaN hace distintas
    # dos incompatibilidades idénticas. La representación lo dice todo, tipos incluidos.
    assert ahora == antes or repr(ahora) == repr(antes)
    assert _con_tipos(ahora.variable.values) == _con_tipos(antes.variable.values)


@given(st.lists(_CELDAS_DE_CONJUNTO, max_size=40))
def test_una_metrica_se_admite_o_se_rechaza_como_siempre(valores: list[object]) -> None:
    esperado = _oraculo_valida_metrica("V", valores)
    try:
        variable = Variable(name="V", scale=Scale.METRIC, values=tuple(valores))  # type: ignore[arg-type]
    except DomainError as error:
        assert str(error) == esperado
        return
    assert esperado is None
    assert (variable.valid_n, variable.missing_n) == (
        sum(v is not None for v in valores),
        sum(v is None for v in valores),
    )


# ─────────────────────────────── la lectura del CSV ───────────────────────────────

_CAMPOS = st.one_of(
    st.just(""),
    st.just("  "),
    _FICHAS,
    st.just("con � ilegible"),
    st.just("con\x00nulo"),
    st.just('"entre, comillas"'),
    st.just("Ñandú"),
)


def _csv(filas: list[list[str]], delimitador: str) -> str:
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=delimitador, lineterminator="\n")
    escritor.writerows(filas)
    return salida.getvalue()


@given(
    st.lists(st.lists(_CAMPOS, max_size=6), max_size=25),
    st.sampled_from([Delimiter.COMMA, Delimiter.SEMICOLON, Delimiter.TAB]),
    st.booleans(),
    st.integers(min_value=1, max_value=30),
    st.integers(min_value=1, max_value=8),
)
def test_la_lectura_de_un_csv_es_la_de_siempre(
    filas: list[list[str]], delimitador: Delimiter, encabezado: bool, max_filas: int, max_cols: int
) -> None:
    from app.errors import ApiError

    caracter = {Delimiter.COMMA: ",", Delimiter.SEMICOLON: ";", Delimiter.TAB: "\t"}[delimitador]
    texto = _csv(filas, caracter)
    limites = ImportLimits(max_bytes=10**9, max_rows=max_filas, max_columns=max_cols)
    esperado = _oraculo_read_delimited(texto, delimitador, header=encabezado, limits=limites)
    try:
        tabla = read_delimited(texto, delimitador, header=encabezado, limits=limites)
    except ApiError as error:
        (detalle,) = error.details
        tipo, fila = esperado  # type: ignore[misc]
        assert detalle.type == tipo
        if tipo in ("fila_con_celdas_de_mas", "archivo_danado"):
            assert detalle.row == fila
        return
    assert (tabla.names, tabla.columns, tabla.row_count) == esperado


def test_el_oraculo_de_la_lectura_distingue_los_errores() -> None:
    """Que la prueba anterior no pase por no comparar nada."""
    limites = ImportLimits(max_bytes=10**9, max_rows=100, max_columns=2)
    assert _oraculo_read_delimited("a,b,c\n", Delimiter.COMMA, header=True, limits=limites) == (
        "demasiadas_columnas",
        None,
    )
    assert _oraculo_read_delimited('a,b\n"1,2\n', Delimiter.COMMA, header=True, limits=limites)[
        0
    ] == ("archivo_danado")
    assert Counter(type(c) for c in ([None, UNREADABLE, "x"])) == Counter(
        {type(None): 1, Unreadable: 1, str: 1}
    )


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Puntaje\n62\n71\n", [[62, 71]]),
        ("Puntaje\n62.5\n71\n", [[62.5, 71]]),
        ('Puntaje\n"1,234.5"\n2\n', [[1234.5, 2]]),
    ],
)
def test_ejemplos_de_la_via_rapida(texto: str, esperado: list[list[object]]) -> None:
    limites = ImportLimits(max_bytes=10**9, max_rows=100, max_columns=5)
    tabla = read_delimited(texto, Delimiter.COMMA, header=True, limits=limites)
    decision = decide_decimal_separator(list(zip(tabla.names, tabla.columns, strict=True)))
    columnas = [
        _typed_column(n, c, decision).values
        for n, c in zip(tabla.names, tabla.columns, strict=True)
    ]
    assert _con_tipos(columnas[0]) == _con_tipos(esperado[0])
