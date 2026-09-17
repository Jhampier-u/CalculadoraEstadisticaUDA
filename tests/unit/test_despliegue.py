"""Los archivos del despliegue dicen lo que la ERS exige que digan (E-26).

Un despliegue no se puede «probar un poco»: o la máquina limpia queda operativa con un
comando (RNF-POR-01) o no. Esa comprobación es la del apartado de integración, que levanta
los contenedores de verdad. Aquí se comprueba lo que se puede leer sin levantarlos, que es
justamente lo que se rompe sin que nadie se entere:

- la imagen se construye en varias etapas y no lleva herramientas de desarrollo (RNF-POR-03);
- no corre como root, se comprueba a sí misma (RNF-FIA-02) y no depende de nada instalado en
  el anfitrión (RNF-POR-04);
- solo el proxy publica puertos, y la base de datos ninguno (RF-COM-02, Tabla 25);
- el proxy resuelve TLS 1.2 o superior y redirige HTTP (RF-COM-01), envía las cuatro
  cabeceras de RF-COM-03 y limita el tamaño de la subida (RNF-REN-03, RNF-REN-04);
- toda la configuración viene de variables de entorno documentadas (RNF-POR-02), y los
  tres entornos de la Tabla 26 comparten la imagen.

Tras la revisión E-28, además:

- MongoDB exige usuario y contraseña, que nunca están escritos (RNF-BDD-05);
- cada servicio tiene una comprobación que mira sus dependencias y un vigilante que lo termina
  ante un fallo persistente, para que la política de reinicio actúe (RNF-FIA-02);
- los errores que escribe el propio proxy están en español (RNF-USA-07);
- la dirección, el puerto y el entorno de la aplicación salen de sus variables (RNF-POR-02).

Escritas antes que la implementación.
"""

from __future__ import annotations

import json
import posixpath
import re
import shlex
from pathlib import Path

import pytest

from app.middleware import UPLOAD_FORM_ALLOWANCE
from app.pages.grid import IMPORT_PATH
from app.schemas.errors import ErrorBody
from arbol_html import Nodo, analizar

RAIZ = Path(__file__).resolve().parents[2]
DOCKERFILE = RAIZ / "Dockerfile"
IGNORADOS = RAIZ / ".dockerignore"
COMPOSE = RAIZ / "docker-compose.yml"
DESARROLLO = RAIZ / "docker-compose.desarrollo.yml"
PRUEBAS = RAIZ / "docker-compose.pruebas.yml"
NGINX = RAIZ / "nginx" / "plantillas" / "calculadora.conf.template"
ARRANQUE_DEL_PROXY = RAIZ / "nginx" / "arranque" / "15-limite-de-subida.envsh"
PUERTOS_DEL_PROXY = RAIZ / "nginx" / "arranque" / "12-puertos.envsh"
ERRORES_DEL_PROXY = RAIZ / "nginx" / "errores"
ENTRADA = RAIZ / "scripts" / "entrada.sh"
VIGILANTE_SH = RAIZ / "scripts" / "vigilante.sh"
VIGILANTE_PY = RAIZ / "scripts" / "vigilante.py"
ARRANQUE_DE_MONGO = RAIZ / "mongo" / "arranque.sh"
SALUD_DE_MONGO = RAIZ / "mongo" / "salud.sh"
CLAVE_DE_MONGO = RAIZ / "mongo" / "clave.sh"
EJEMPLO = RAIZ / ".env.example"

SERVICIOS = ("proxy", "app", "mongo")
"""Los tres servicios de la Tabla 25. El cuarto, «copias», es de la fila de producción."""


def _texto(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _etapas(dockerfile: str) -> list[str]:
    """El texto de cada etapa del Dockerfile, en orden."""
    trozos = re.split(r"^FROM\s+", dockerfile, flags=re.MULTILINE)
    return [f"FROM {trozo}" for trozo in trozos[1:]]


def _bloques(compose: str) -> dict[str, str]:
    """Los bloques de primer nivel de un compose: ``services``, ``networks``, ``volumes``…"""
    bloques: dict[str, list[str]] = {}
    actual: list[str] | None = None
    for linea in compose.splitlines():
        if re.match(r"^[a-z]", linea):
            actual = bloques.setdefault(linea.split(":")[0], [])
        elif actual is not None:
            actual.append(linea)
    return {nombre: "\n".join(lineas) for nombre, lineas in bloques.items()}


def _servicios(compose: str) -> dict[str, str]:
    """El texto de cada servicio, por su nombre."""
    servicios: dict[str, list[str]] = {}
    actual: list[str] | None = None
    for linea in _bloques(compose).get("services", "").splitlines():
        if re.match(r"^  [a-z]", linea):
            actual = servicios.setdefault(linea.strip().rstrip(":"), [])
        elif actual is not None and linea.strip():
            actual.append(linea)
    return {nombre: "\n".join(lineas) for nombre, lineas in servicios.items()}


# ───────────────────── la imagen: varias etapas y sin herramientas ─────────────────────


def test_la_imagen_se_construye_en_varias_etapas() -> None:
    """RNF-POR-03. La etapa de construcción no llega a la imagen final."""
    etapas = _etapas(_texto(DOCKERFILE))
    assert len(etapas) >= 2
    assert all(re.search(r"\bAS\s+\w+", etapa.splitlines()[0]) for etapa in etapas)


def test_las_etapas_parten_de_la_misma_imagen_fijada_por_version() -> None:
    """Sin versión exacta, la misma orden construye imágenes distintas cada mes."""
    bases = re.findall(r"^FROM\s+(\S+)", _texto(DOCKERFILE), flags=re.MULTILINE)
    assert len(set(bases)) == 1, f"las etapas parten de imágenes distintas: {bases}"
    assert re.fullmatch(r"python:3\.12\.\d+-slim-\w+", bases[0]), bases[0]


HERRAMIENTAS_DE_DESARROLLO = ["pytest", "ruff", "mypy", "hypothesis", "--group dev", "[dev]"]


@pytest.mark.parametrize("herramienta", HERRAMIENTAS_DE_DESARROLLO)
def test_la_imagen_final_no_lleva_herramientas_de_desarrollo(herramienta: str) -> None:
    """RNF-POR-03. Lo que no está en la imagen no amplía su superficie de ataque."""
    assert herramienta not in _etapas(_texto(DOCKERFILE))[-1]


def test_la_imagen_no_lleva_las_pruebas_ni_la_configuracion_local() -> None:
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert not re.search(r"^COPY\s+.*\btests\b", final, flags=re.MULTILINE)
    assert not re.search(r"^COPY\s+.*\.env\b", final, flags=re.MULTILINE)


def test_la_aplicacion_no_corre_como_root() -> None:
    """OWASP ASVS y RNF-SEG-01: un proceso comprometido no debe ser root del contenedor."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    usuarios = re.findall(r"^USER\s+(\S+)", final, flags=re.MULTILINE)
    assert usuarios, "la imagen final no cambia de usuario"
    assert usuarios[-1] not in {"root", "0"}


def test_la_imagen_se_comprueba_a_si_misma() -> None:
    """RNF-FIA-02: la imagen lleva su comprobación de estado, también fuera de compose.

    Antes la comprobación pedía ``http://127.0.0.1:8000/api/v1/health`` escrito en el Dockerfile.
    Desde la E-28 la hace el vigilante de la aplicación, que toma la dirección y el puerto de
    CE_HOST y CE_PUERTO (RNF-POR-02) y pide esa misma ruta (``tests/unit/test_vigilante.py``).
    """
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert "HEALTHCHECK" in final
    orden, _ = _comprobacion_de_la_imagen(final)
    assert orden[:3] == ["python", "/aplicacion/scripts/vigilante.py", "aplicacion"]


def test_la_imagen_lleva_lo_que_necesita_para_dibujar_y_para_cifrar() -> None:
    """Chrome lo usa Kaleido (E-21) y openssl, las copias cifradas (RNF-PRI-07)."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert "chromium" in final and "BROWSER_PATH" in final
    assert "openssl" in final


def test_la_imagen_limita_las_arenas_de_memoria_de_glibc() -> None:
    """Medido con la Tabla 25: tras la carga, el proceso seguía ocupando 455 MB en reposo. Cada
    hilo que reserva memoria abre en glibc su propia arena, que no devuelve al sistema lo que
    libera, y la aplicación calcula en un grupo de hasta 40 hilos."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert re.search(r"\bMALLOC_ARENA_MAX=2\b", final)


def test_la_imagen_no_deja_las_listas_de_paquetes_dentro() -> None:
    assert "rm -rf /var/lib/apt/lists/*" in _texto(DOCKERFILE)


@pytest.mark.parametrize(
    "excluido",
    [
        ".venv",
        ".git",
        ".env",
        "tests",
        "__pycache__",
        "informes",
        ".mypy_cache",
        # La prueba de rendimiento se ejecuta contra el despliegue, no dentro de él.
        "scripts/rendimiento.py",
        # Y la comprobación en vivo de las comunicaciones (RF-COM-01), también.
        "scripts/comprobar_despliegue.py",
        # El análisis de vulnerabilidades es de la integración continua (RNF-SEG-07).
        "scripts/vulnerabilidades.py",
        # Lo que usan los contenedores de MongoDB y del proxy, que no son esta imagen.
        "mongo",
        "scripts/vigilante.sh",
    ],
)
def test_el_contexto_de_construccion_excluye_lo_que_no_es_la_aplicacion(excluido: str) -> None:
    assert _ignorado(excluido)


# ─────────────── el contexto de construcción, tal como lo lee Docker ───────────────


def _expresion_de_docker(patron: str) -> re.Pattern[str]:
    """Un patrón de ``.dockerignore`` compilado como lo compila Docker (moby/patternmatcher).

    ``*`` y ``?`` no cruzan carpetas y ``**`` cruza cualquier número de ellas, también ninguna. El
    patrón se aplica desde la raíz del contexto: ``__pycache__`` es la carpeta de la raíz, no la de
    ``scripts/``.
    """
    expresion = ""
    posicion = 0
    while posicion < len(patron):
        if patron.startswith("**", posicion):
            posicion += 2
            if patron.startswith("/", posicion):
                posicion += 1
            expresion += ".*" if posicion == len(patron) else "(.*/)?"
            continue
        caracter = patron[posicion]
        if caracter == "*":
            expresion += "[^/]*"
        elif caracter == "?":
            expresion += "[^/]"
        elif caracter in "[]":
            expresion += caracter
        elif caracter == "\\" and posicion + 1 < len(patron):
            posicion += 1
            expresion += re.escape(patron[posicion])
        else:
            expresion += re.escape(caracter)
        posicion += 1
    return re.compile(expresion)


def _reglas_de_docker(texto: str) -> list[tuple[bool, re.Pattern[str]]]:
    """Las reglas de un ``.dockerignore`` en su orden: si es una excepción («!») y su patrón."""
    reglas: list[tuple[bool, re.Pattern[str]]] = []
    for linea in texto.splitlines():
        if linea.startswith("#") or not linea.strip():
            continue
        patron = linea.strip()
        excepcion = patron.startswith("!")
        patron = posixpath.normpath(patron.removeprefix("!").strip()).removeprefix("/")
        reglas.append((excepcion, _expresion_de_docker(patron)))
    return reglas


def _ignorado(ruta: str, ignorados: str | None = None) -> bool:
    """Si Docker deja fuera del contexto la ruta, relativa a su raíz.

    Como Docker: una ruta queda fuera si la cubre un patrón, ella o alguna de sus carpetas, y una
    excepción posterior la vuelve a meter.
    """
    reglas = _reglas_de_docker(_texto(IGNORADOS) if ignorados is None else ignorados)
    partes = ruta.split("/")
    candidatas = ["/".join(partes[: cuantas + 1]) for cuantas in range(len(partes))]
    fuera = False
    for excepcion, expresion in reglas:
        if excepcion != fuera:
            continue
        if any(expresion.fullmatch(candidata) for candidata in candidatas):
            fuera = not excepcion
    return fuera


@pytest.mark.parametrize(
    ("patron", "ruta", "fuera"),
    [
        ("__pycache__", "__pycache__/tasks.cpython-312.pyc", True),
        ("__pycache__", "scripts/__pycache__/rendimiento.cpython-314.pyc", False),
        ("**/__pycache__", "scripts/__pycache__/rendimiento.cpython-314.pyc", True),
        ("**/__pycache__", "__pycache__/tasks.cpython-312.pyc", True),
        ("*.py[cod]", "tasks.pyc", True),
        ("*.py[cod]", "app/main.pyc", False),
        ("**/*.py[cod]", "app/services/charts.pyo", True),
        ("scripts/rendimiento.py", "scripts/rendimiento.py", True),
        ("scripts/rendimiento.py", "scripts/rendimiento.pyc", False),
        ("tests", "tests/unit/test_despliegue.py", True),
        ("docker-compose*.yml", "docker-compose.pruebas.yml", True),
        ("scripts\n!scripts/entrada.sh", "scripts/entrada.sh", False),
    ],
)
def test_las_exclusiones_se_leen_como_las_lee_docker(patron: str, ruta: str, fuera: bool) -> None:
    """La documentación de Docker: «**» cruza cualquier número de carpetas, y sin él un patrón solo
    cubre lo que cuelga de la raíz del contexto. Así lee estas pruebas el archivo de verdad."""
    assert _ignorado(ruta, patron) is fuera


@pytest.mark.parametrize(
    "cache",
    [
        "__pycache__/tasks.cpython-312.pyc",
        "app/__pycache__/main.cpython-312.pyc",
        "app/services/__pycache__/charts.cpython-314.pyc",
        "core/__pycache__/models.cpython-312.pyc",
        "scripts/__pycache__/rendimiento.cpython-314.pyc",
        "app/services/charts.pyc",
        "core/models.pyo",
        "app/pages/grid.pyd",
    ],
)
def test_el_contexto_no_lleva_las_caches_de_python_de_ninguna_carpeta(cache: str) -> None:
    """RNF-POR-03. ``__pycache__`` y ``*.py[cod]`` solo se excluían en la raíz del contexto: al
    construir desde una copia de trabajo, ``scripts/__pycache__`` o ``app/__pycache__`` entraban
    en la imagen."""
    assert _ignorado(cache)


def _copias_a(etapa: str, destino: str) -> list[str]:
    """Los orígenes de las instrucciones COPY de una etapa hacia ``destino``, en el contexto.

    Las que copian de otra etapa (``--from``) no cuentan: no leen el contexto.
    """
    origenes: list[str] = []
    for instruccion in re.findall(r"^COPY\s+(.*)$", re.sub(r"\\\n\s*", " ", etapa), re.MULTILINE):
        palabras = shlex.split(instruccion)
        opciones = [palabra for palabra in palabras if palabra.startswith("--")]
        rutas = [palabra for palabra in palabras if not palabra.startswith("--")]
        if rutas[-1] == destino and not any(o.startswith("--from=") for o in opciones):
            origenes += rutas[:-1]
    return origenes


def _en_la_imagen(etapa: str, destino: str) -> set[str]:
    """Lo que acaba en ``destino`` de la imagen al construirla desde esta copia de trabajo.

    Un directorio de origen deja su contenido, y un archivo, su nombre; nada de lo que excluye
    ``.dockerignore``, que Docker ni siquiera recibe.
    """
    copiados: set[str] = set()
    for origen in _copias_a(etapa, destino):
        ruta = RAIZ / origen
        if ruta.is_file():
            if not _ignorado(origen):
                copiados.add(ruta.name)
            continue
        for archivo in ruta.rglob("*"):
            relativa = archivo.relative_to(RAIZ).as_posix()
            if archivo.is_file() and not _ignorado(relativa):
                copiados.add(archivo.relative_to(ruta).as_posix())
    return copiados


def _guiones_de_produccion() -> set[str]:
    """Los guiones que se ejecutan en producción desde ``/aplicacion/scripts``.

    Los que nombra la imagen —el arranque, la comprobación de estado, el lanzador de Chromium— y
    los servicios que la usan —la aplicación y las copias programadas—, más los que importan.
    """
    nombrados = set(re.findall(r"/aplicacion/scripts/([\w.-]+)", _etapas(_texto(DOCKERFILE))[-1]))
    for bloque in _servicios(_texto(COMPOSE)).values():
        if re.search(r"^\s+image:\s*ce-uda:", bloque, flags=re.MULTILINE):
            nombrados |= set(re.findall(r'(?:"|/aplicacion/)scripts/([\w.-]+)', bloque))
    pendientes = [nombre for nombre in nombrados if nombre.endswith(".py")]
    while pendientes:
        codigo = _texto(RAIZ / "scripts" / pendientes.pop())
        for modulo in re.findall(r"^(?:from|import)\s+(\w+)", codigo, flags=re.MULTILINE):
            importado = f"{modulo}.py"
            if (RAIZ / "scripts" / importado).is_file() and importado not in nombrados:
                nombrados.add(importado)
                pendientes.append(importado)
    return nombrados


def test_produccion_ejecuta_el_arranque_el_vigilante_las_copias_y_chromium() -> None:
    """Lo que se deduce de la imagen y de ``docker-compose.yml``, escrito aquí para que un guion que
    deje de nombrarse no pase inadvertido."""
    assert _guiones_de_produccion() == {
        "entrada.sh",
        "vigilante.py",
        "copia_seguridad.py",
        "chromium",
    }


def test_la_imagen_solo_lleva_en_scripts_lo_que_se_ejecuta_en_produccion() -> None:
    """RNF-POR-03. La imagen copiaba ``scripts/`` entero, y con él ``vulnerabilidades.py``, que es de
    la integración continua (RNF-SEG-07), y cualquier archivo que hubiera en la carpeta de la copia
    de trabajo desde la que se construye."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert _en_la_imagen(final, "/aplicacion/scripts/") == _guiones_de_produccion()


# ───────────────────── los servicios: puertos, estado y reinicio ─────────────────────


def test_estan_los_tres_servicios_de_la_tabla_25() -> None:
    assert set(SERVICIOS) <= set(_servicios(_texto(COMPOSE)))


def test_solo_el_proxy_publica_puertos() -> None:
    """RF-COM-02 y Tabla 25: ningún servicio salvo el proxy publica puertos al exterior."""
    servicios = _servicios(_texto(COMPOSE))
    publican = {nombre for nombre, bloque in servicios.items() if "\n    ports:" in f"\n{bloque}"}
    assert publican == {"proxy"}


def test_el_proxy_publica_el_443_y_el_80() -> None:
    """RF-COM-01: HTTPS, y el 80 solo existe para redirigir a él.

    Desde la E-28 el puerto publicado en la máquina sale de CE_PUERTO_HTTPS y CE_PUERTO_HTTP, con
    443 y 80 por defecto (RNF-POR-02): antes estaba escrito, ``"443:443"``. Dentro del contenedor
    Nginx sigue escuchando en el 443 y el 80.
    """
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    assert re.search(r'"\$\{CE_PUERTO_HTTPS:-443\}:443"', proxy)
    assert re.search(r'"\$\{CE_PUERTO_HTTP:-80\}:80"', proxy)


@pytest.mark.parametrize("servicio", SERVICIOS)
def test_cada_servicio_se_comprueba_y_se_reinicia_solo(servicio: str) -> None:
    """RNF-FIA-02: comprobación de estado propia y reinicio automático ante fallo."""
    bloque = _servicios(_texto(COMPOSE))[servicio]
    assert "healthcheck:" in bloque
    assert re.search(r"^\s+restart:\s*(unless-stopped|always)", bloque, flags=re.MULTILINE)


def test_la_aplicacion_arranca_con_un_init_que_recoge_los_procesos_huerfanos() -> None:
    """Visto en la medida de rendimiento: el proceso 1 del contenedor era uvicorn, que no recoge
    a los hijos que no son suyos, y cada navegador de Kaleido que se cerraba dejaba cuatro procesos
    de Chromium como zombis. Con ``init``, el proceso 1 es el init de Docker, que los recoge."""
    app = _servicios(_texto(COMPOSE))["app"]
    assert re.search(r"^\s+init:\s*true$", app, flags=re.MULTILINE)


def test_la_base_de_datos_guarda_sus_datos_en_un_volumen() -> None:
    """Tabla 25. Sin volumen, reconstruir la imagen borraría la base."""
    compose = _texto(COMPOSE)
    assert "volumes" in _bloques(compose)
    assert "/data/db" in _servicios(compose)["mongo"]


def test_la_base_de_datos_vive_en_una_red_interna() -> None:
    """RF-COM-02. La red de datos no sale a ninguna parte."""
    compose = _texto(COMPOSE)
    assert "internal: true" in _bloques(compose)["networks"]


def test_ningun_servicio_depende_de_una_ruta_del_anfitrion() -> None:
    """RNF-POR-04. Los montajes son volúmenes con nombre o rutas del propio repositorio."""
    for bloque in _servicios(_texto(COMPOSE)).values():
        # Solo los montajes: el destino de uno es una ruta absoluta, y el de un puerto no.
        for origen in re.findall(r"^\s+- ([^:\s]+):/\S*$", bloque, flags=re.MULTILINE):
            assert origen.startswith("./") or re.fullmatch(r"[a-z-]+", origen), origen


def test_solo_quien_tiene_el_volumen_del_certificado_lo_genera() -> None:
    """Un contenedor que no sirve TLS no debe crear una clave privada que no va a usar."""
    servicios = _servicios(_texto(COMPOSE))
    declaran = {n for n, bloque in servicios.items() if "CE_DIRECTORIO_TLS" in bloque}
    montan = {n for n, bloque in servicios.items() if "- ce-tls:/tls" in bloque}
    assert declaran == {"app"}
    assert declaran <= montan


def test_el_servicio_de_copias_no_se_comprueba_como_si_fuera_la_aplicacion() -> None:
    """La comprobación de la imagen pregunta por uvicorn, que el planificador no ejecuta.

    Antes la desactivaba (``disable: true``). RNF-FIA-02 pide una comprobación en **cada** servicio
    (E-28), así que ahora tiene la suya, que mira al programador y no a la aplicación.
    """
    copias = _servicios(_texto(COMPOSE))["copias"]
    assert "disable: true" not in copias
    orden, _ = _comprobacion(copias)
    assert orden[1:4] == ["python", "/aplicacion/scripts/vigilante.py", "copias"]


def test_los_tres_entornos_comparten_la_imagen() -> None:
    """Tabla 26: «la misma imagen de aplicación y distinta configuración»."""
    for archivo in (DESARROLLO, PRUEBAS):
        servicios = _servicios(_texto(archivo))
        for nombre, bloque in servicios.items():
            assert "build:" not in bloque, f"{archivo.name}: {nombre} reconstruye la imagen"
            assert "image:" not in bloque, f"{archivo.name}: {nombre} usa otra imagen"


def test_el_entorno_de_pruebas_no_conserva_la_base_ni_sale_a_la_red() -> None:
    """Tabla 26: base efímera que se recrea en cada ejecución, sin red externa."""
    pruebas = _texto(PRUEBAS)
    assert "tmpfs" in _servicios(pruebas)["mongo"]
    assert "internal: true" in _bloques(pruebas)["networks"]


def test_el_entorno_de_desarrollo_recarga_y_registra_con_detalle() -> None:
    """Tabla 26: recarga automática, registro detallado, sin TLS.

    Antes la superposición cambiaba la orden y le añadía ``--reload``. El apartado 6.4 pide «la
    misma imagen de aplicación y distinta configuración, aportada exclusivamente mediante variables
    de entorno» (E-28): ahora cambia CE_ENTORNO, y es el arranque de la imagen el que recarga en
    desarrollo (``test_en_desarrollo_el_arranque_recarga_al_cambiar_el_codigo``).
    """
    desarrollo = _texto(DESARROLLO)
    assert "CE_ENTORNO: desarrollo" in _servicios(desarrollo)["app"]
    assert "CE_NIVEL_LOG: DEBUG" in desarrollo
    assert "profiles:" in _servicios(desarrollo)["proxy"], "sin TLS: el proxy no se levanta"


# ───────────────────── el proxy: TLS, cabeceras y límite de subida ─────────────────────


def test_el_proxy_exige_tls_1_2_o_superior() -> None:
    """RF-COM-01."""
    protocolos = re.search(r"ssl_protocols\s+([^;]+);", _texto(NGINX))
    assert protocolos is not None
    assert set(protocolos[1].split()) == {"TLSv1.2", "TLSv1.3"}


def test_el_proxy_redirige_http_a_https() -> None:
    """RF-COM-01: «Las peticiones en HTTP deberán redirigirse a HTTPS»."""
    assert re.search(r"return\s+301\s+https://", _texto(NGINX))


CABECERAS = [
    "Content-Security-Policy",
    "X-Content-Type-Options",
    "Referrer-Policy",
    "Strict-Transport-Security",
]


@pytest.mark.parametrize("cabecera", CABECERAS)
def test_el_proxy_envia_las_cabeceras_de_seguridad(cabecera: str) -> None:
    """RF-COM-03, con los cuatro nombres que da la ERS."""
    assert re.search(rf"add_header\s+{cabecera}\s", _texto(NGINX))


def test_la_politica_de_contenido_no_admite_nada_de_fuera() -> None:
    """RNF-PRI-05: nada de terceros. Todo el JavaScript se sirve desde /static."""
    politica = re.search(r'add_header\s+Content-Security-Policy\s+"([^"]+)"', _texto(NGINX))
    assert politica is not None
    assert "default-src 'self'" in politica[1]
    assert "https://" not in politica[1]


def test_la_politica_de_contenido_no_deja_ejecutar_un_script_inyectado() -> None:
    """La directiva que de verdad para un ataque no admite ninguna excepción."""
    politica = re.search(r'add_header\s+Content-Security-Policy\s+"([^"]+)"', _texto(NGINX))
    assert politica is not None
    directivas = dict([*trozo.split(" ", 1), ""][:2] for trozo in politica[1].split("; ") if trozo)
    assert directivas["script-src"] == "'self'"
    assert directivas["default-src"] == "'self'"
    # La única excepción es la hoja de estilos que inserta plotly.js al dibujar una figura,
    # comprobada en el navegador: sin ella la figura pierde su estilo.
    con_excepcion = [d for d, v in directivas.items() if "unsafe" in v]
    assert con_excepcion == ["style-src"]


def test_el_proxy_limita_el_tamano_de_la_subida() -> None:
    """RNF-REN-03 y RNF-REN-04. El límite sale de la misma variable que el de la aplicación.

    Antes decía RNF-REN-02, que es el de filas y columnas: corregido al revisar el límite."""
    assert re.search(r"client_max_body_size\s+\$\{CE_MAX_MB_ARCHIVO\}m;", _texto(NGINX))


def _bloque_nginx(texto: str, cabecera: str) -> str:
    """Las directivas de un bloque de Nginx, desde su cabecera hasta su llave de cierre."""
    bloque = re.search(
        rf"^(?P<sangria> *){re.escape(cabecera)} \{{\n(?P<cuerpo>.*?)^(?P=sangria)\}}",
        texto,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert bloque is not None, f"falta «{cabecera}» en el proxy"
    return bloque["cuerpo"]


def _rutas_nginx(servidor: str) -> dict[str, str]:
    """Las rutas de un servidor, por su cabecera: «location / », «location @nombre»…"""
    return {
        ruta["cabecera"]: ruta["cuerpo"]
        for ruta in re.finditer(
            r"^    (?P<cabecera>location [^{\n]*?) \{\n(?P<cuerpo>.*?)^    \}",
            servidor,
            flags=re.MULTILINE | re.DOTALL,
        )
    }


def _servidor_https(plantilla: str) -> str:
    servidores = re.finditer(r"^server \{\n(?P<cuerpo>.*?)^\}", plantilla, flags=re.M | re.S)
    (https,) = [s["cuerpo"] for s in servidores if re.search(r"listen\s+443 ssl;", s["cuerpo"])]
    return https


IMPORTACION = "location = /api/v1/datasets/import"
IMPORTACION_EN_PANTALLA = f"location = {IMPORT_PATH}"
"""La misma subida desde la zona B (CU-02): el mismo límite y la misma negativa."""
IMPORTACIONES = [IMPORTACION, IMPORTACION_EN_PANTALLA]
NEGATIVA = "location @subida_demasiado_grande"
RUTA_DE_LA_NEGATIVA = "/interno/subida-demasiado-grande"
"""La ruta de la aplicación que escribe la negativa del proxy (app/proxy.py)."""


@pytest.mark.parametrize("importacion", IMPORTACIONES)
def test_la_importacion_admite_un_archivo_del_tamano_maximo(importacion: str) -> None:
    """RNF-REN-03: Nginx mide el cuerpo entero de la petición, formulario incluido.

    Con CE_MAX_MB_ARCHIVO a secas, un archivo de exactamente 10 MB recibía un 413 del proxy:
    el formulario le añade sus separadores y sus campos. Encontrado al preparar la medida de
    rendimiento, con el despliegue de verdad.

    El destino era ``http://app:8000``; desde la E-28 es el grupo ``aplicacion``, con el puerto de
    CE_PUERTO (``test_el_proxy_toma_el_puerto_de_la_aplicacion_de_su_variable``).
    """
    bloque = _bloque_nginx(_texto(NGINX), importacion)
    assert re.search(r"client_max_body_size\s+\$\{CE_MAX_KB_SUBIDA\}k;", bloque)
    assert re.search(r"proxy_pass\s+http://aplicacion;", bloque)


def test_el_limite_del_proxy_suma_al_archivo_el_mismo_margen_que_la_aplicacion() -> None:
    """Si el margen del proxy fuera menor que el de la aplicación, el proxy rechazaría envíos
    que la aplicación admite; si fuera mayor, la negativa llegaría de la aplicación."""
    arranque = _texto(ARRANQUE_DEL_PROXY)
    calculo = re.search(
        r"^CE_MAX_KB_SUBIDA=\$\(\(\$\{CE_MAX_MB_ARCHIVO:\?[^}]*\} \* 1024 \+ (\d+)\)\)$",
        arranque,
        flags=re.MULTILINE,
    )
    assert calculo is not None, "el arranque del proxy no calcula el límite de la subida"
    assert int(calculo[1]) * 1024 == UPLOAD_FORM_ALLOWANCE
    assert re.search(r"^export CE_MAX_KB_SUBIDA$", arranque, flags=re.MULTILINE)


def test_el_arranque_del_proxy_esta_donde_lo_lee_nginx() -> None:
    """La imagen de Nginx lee los .envsh de /docker-entrypoint.d antes de sustituir las
    plantillas, y lo que exportan llega a la sustitución."""
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    nombre = ARRANQUE_DEL_PROXY.name
    assert re.search(
        rf"^\s+- \./nginx/arranque/{re.escape(nombre)}:/docker-entrypoint\.d/{re.escape(nombre)}:ro$",
        proxy,
        flags=re.MULTILINE,
    )
    assert re.fullmatch(r"1\d-[a-z-]+\.envsh", nombre), "debe ejecutarse antes que 20-envsubst"


NEGATIVA_GENERAL = "location @envio_demasiado_grande"
RUTA_DE_LA_NEGATIVA_GENERAL = "/interno/envio-demasiado-grande"
"""La de cualquier otro envío que no cabe: un conjunto en JSON, un pegado en la rejilla."""


def _sin_rutas(servidor: str) -> str:
    """Las directivas del servidor que no están dentro de ninguna ruta."""
    return re.sub(
        r"^    location [^{\n]*? \{\n.*?^    \}\n?", "", servidor, flags=re.MULTILINE | re.DOTALL
    )


@pytest.mark.parametrize("importacion", IMPORTACIONES)
def test_una_subida_demasiado_grande_la_explica_la_aplicacion(importacion: str) -> None:
    """RNF-REN-04: el mensaje con el límite y el tamaño recibido, no la página de Nginx."""
    rutas = _rutas_nginx(_servidor_https(_texto(NGINX)))
    assert re.search(r"error_page\s+413\s+@subida_demasiado_grande;", rutas[importacion])


def test_cualquier_envio_demasiado_grande_lo_explica_la_aplicacion() -> None:
    """RNF-REN-04, medido: un conjunto de 100 000 × 50 decimales en JSON (24 MB) recibía la
    página genérica de Nginx. El límite general sigue en el proxy; su negativa, no."""
    assert re.search(
        r"error_page\s+413\s+@envio_demasiado_grande;",
        _sin_rutas(_servidor_https(_texto(NGINX))),
    )


@pytest.mark.parametrize(
    ("cabecera", "ruta"),
    [(NEGATIVA, RUTA_DE_LA_NEGATIVA), (NEGATIVA_GENERAL, RUTA_DE_LA_NEGATIVA_GENERAL)],
)
def test_la_negativa_se_pide_a_la_aplicacion_sin_el_cuerpo(cabecera: str, ruta: str) -> None:
    """Nginx no sabe escribir ese mensaje con los textos de la aplicación ni con el formato de
    error de la interfaz, así que le pide a la aplicación que responda por él: sin el cuerpo,
    que ya ha rechazado, y con el tamaño que declaraba la petición.
    """
    negativa = _rutas_nginx(_servidor_https(_texto(NGINX)))[cabecera]
    assert re.search(rf"rewrite\s+\^\s+{re.escape(ruta)}\?\s+break;", negativa), (
        "la consulta original no debe pasar a la aplicación"
    )
    assert re.search(r"proxy_method\s+GET;", negativa)
    assert re.search(r"proxy_pass_request_body\s+off;", negativa)
    # Sin cuerpo, la aplicación se quedaría esperando los bytes que anuncian estas dos.
    assert re.search(r'proxy_set_header\s+Content-Length\s+"";', negativa)
    assert re.search(r'proxy_set_header\s+Transfer-Encoding\s+"";', negativa)
    # El tamaño declarado, y solo ese: sin Content-Length, $content_length da lo que Nginx llegó
    # a leer antes de cortar, y el mensaje diría que el envío ocupa menos de lo que ocupa.
    assert re.search(
        r"proxy_set_header\s+X-Original-Content-Length\s+\$http_content_length;", negativa
    )
    # Antes, http://app:8000: el puerto sale ahora de CE_PUERTO (E-28, RNF-POR-02).
    assert re.search(r"proxy_pass\s+http://aplicacion;", negativa)


def _destinatario_de_la_negativa(plantilla: str) -> dict[str, str]:
    mapa = re.search(
        r"^map\s+\$request_uri\s+\$ce_destinatario_de_la_negativa\s*\{\n(.*?)^\}",
        plantilla,
        flags=re.M | re.S,
    )
    assert mapa is not None, "falta quién lee la negativa de un envío demasiado grande"
    return dict(re.findall(r"^\s+(\S+)\s+(\S+);", mapa[1], flags=re.MULTILINE))


@pytest.mark.parametrize(
    ("ruta", "destinatario"),
    [
        ("/api/v1/datasets", "api"),
        ("/api", "api"),
        ("/api?x=1", "api"),
        ("/fragmentos/rejilla/celdas", "screen"),
        ("/fragmentos/rejilla/pegado", "screen"),
        ("/", "screen"),
        ("/apis", "screen"),
    ],
)
def test_la_negativa_general_dice_a_la_aplicacion_quien_la_va_a_leer(
    ruta: str, destinatario: str
) -> None:
    """RNF-USA-07, nota de WP5 en la integración de la E-28: a quien pega más de lo que cabe en la
    rejilla, la negativa le aconsejaba importar el conjunto «que ocupa menos que en JSON». La
    aplicación solo ve la ruta interna; el proxy le dice si el envío iba a /api o a la pantalla,
    con la misma regla que usa la aplicación para sus propios errores."""
    plantilla = _texto(NGINX)
    mapa = _destinatario_de_la_negativa(plantilla)
    elegido = mapa["default"]
    for patron, valor in mapa.items():
        if patron.startswith("~") and re.search(patron[1:], ruta):
            elegido = valor
            break
    assert elegido == destinatario
    negativa = _rutas_nginx(_servidor_https(plantilla))[NEGATIVA_GENERAL]
    assert re.search(
        r"proxy_set_header\s+X-Rejected-Audience\s+\$ce_destinatario_de_la_negativa;", negativa
    )


def test_la_ruta_de_la_negativa_no_se_alcanza_desde_fuera() -> None:
    """Solo la usa el proxy. Desde fuera no hay nada que ver en ella."""
    rutas = _rutas_nginx(_servidor_https(_texto(NGINX)))
    assert RUTA_DE_LA_NEGATIVA.startswith("/interno/")
    assert RUTA_DE_LA_NEGATIVA_GENERAL.startswith("/interno/")
    assert re.search(r"return\s+404;", rutas["location ^~ /interno/"])


CABECERAS_HACIA_LA_APLICACION = {
    "Host": "$host",
    "X-Real-IP": "$remote_addr",
    "X-Forwarded-For": "$remote_addr",
    "X-Forwarded-Proto": "https",
    "X-Request-ID": "$request_id",
}


def test_toda_ruta_hacia_la_aplicacion_lleva_la_direccion_y_el_identificador() -> None:
    """Nginx solo hereda las proxy_set_header del servidor en la ruta que no fija ninguna: la
    que fija una pierde todas las demás, y la aplicación contaría las peticiones de todos con
    la dirección del proxy (RF-API-05) sin identificador de correlación (RNF-FIA-04)."""
    servidor = _servidor_https(_texto(NGINX))
    rutas = _rutas_nginx(servidor)

    def cabeceras(texto: str) -> dict[str, str]:
        return dict(re.findall(r"proxy_set_header\s+(\S+)\s+([^;]+);", texto))

    del_servidor = cabeceras(_sin_rutas(servidor))
    hacia_la_aplicacion = {c: r for c, r in rutas.items() if "proxy_pass" in r}
    assert set(hacia_la_aplicacion) >= {"location /", IMPORTACION, NEGATIVA, NEGATIVA_GENERAL}
    for cabecera, ruta in hacia_la_aplicacion.items():
        efectivas = cabeceras(ruta) or del_servidor
        assert CABECERAS_HACIA_LA_APLICACION.items() <= efectivas.items(), cabecera


def test_el_proxy_no_carga_el_servidor_de_serie_de_la_imagen() -> None:
    """La imagen de Nginx trae /etc/nginx/conf.d/default.conf con «server_name localhost». Para
    ``http://localhost/``, ese servidor gana por nombre al de la plantilla: respondía 404 con la
    página de Nginx en lugar de redirigir a HTTPS (RF-COM-01), y anotaba la dirección del cliente y
    la línea de la petición con el formato «main» (RNF-FIA-04). Lo encontró la comprobación en vivo
    de las comunicaciones en la demostración de la E-28. Con conf.d en un tmpfs, la única
    configuración es la que escribe la plantilla al arrancar."""
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    assert re.search(r"^\s+tmpfs:\n\s+- /etc/nginx/conf\.d$", proxy, flags=re.MULTILINE)


def test_el_proxy_no_dice_su_version() -> None:
    """RNF-SEG-06: ni trazas, ni rutas, ni versiones de biblioteca."""
    assert re.search(r"server_tokens\s+off;", _texto(NGINX))


def test_el_proxy_habla_con_la_aplicacion_por_su_nombre_de_servicio() -> None:
    """RNF-POR-04: nada de direcciones del anfitrión.

    Antes cada destino era ``http://app:8000``. Desde la E-28 todos van al grupo ``aplicacion``,
    cuyo único servidor es el servicio ``app`` en el puerto de CE_PUERTO: la dirección sigue siendo
    el nombre del servicio, y el puerto ya no está escrito (RNF-POR-02).
    """
    plantilla = _texto(NGINX)
    destinos = re.findall(r"proxy_pass\s+(\S+);", plantilla)
    assert destinos
    assert all(re.fullmatch(r"http://aplicacion(/\S*)?", destino) for destino in destinos)
    grupo = re.search(r"^upstream aplicacion \{\n(.*?)^\}", plantilla, flags=re.M | re.S)
    assert grupo is not None
    assert re.findall(r"^\s+server\s+([^;]+);", grupo[1], flags=re.MULTILINE) == [
        "app:${CE_PUERTO} resolve"
    ]


# ───────────────────── la configuración: toda del entorno ─────────────────────


def test_el_arranque_no_lleva_ningun_secreto_escrito() -> None:
    """RNF-BDD-05 y RNF-POR-02: lo que falte se genera al azar, no se fija en el código."""
    entrada = _texto(ENTRADA)
    assert "openssl rand" in entrada
    assert not re.search(r"CE_CLAVE_\w+=(?!\$)\S", entrada)


def test_el_ejemplo_de_configuracion_no_trae_ninguna_clave_de_verdad() -> None:
    ejemplo = _texto(EJEMPLO)
    for nombre, valor in re.findall(r"^(CE_CLAVE_[A-Z_]+)=([^#\n]*)", ejemplo, flags=re.MULTILINE):
        assert "cambiar" in valor.lower() or not valor.strip(), nombre


def test_el_compose_no_fija_ninguna_clave() -> None:
    """Las claves llegan del entorno o las genera el arranque; nunca están en el repositorio."""
    for archivo in (COMPOSE, DESARROLLO, PRUEBAS):
        for nombre, valor in re.findall(
            r"(CE_CLAVE_[A-Z_]+):\s*([^\n]*)", _texto(archivo), flags=re.MULTILINE
        ):
            assert valor.strip().startswith("${"), f"{archivo.name}: {nombre} fija un valor"


# ───────────── los registros del proxy y la dirección de origen (E-27) ─────────────

#: Lo que el formato de registro del proxy no puede escribir nunca. La dirección identifica a
#: una persona (LOPDP); la ruta lleva los nombres de las variables de
#: ``/api/v1/datasets/{id}/variables``, y la consulta llevaba, hasta el E-28, el enlace de un solo
#: uso de ``/cuenta/verificar``.
DATOS_DEL_USUARIO_EN_NGINX = [
    "$remote_addr",
    "$binary_remote_addr",
    "$realip_remote_addr",
    "$http_x_forwarded_for",
    "$proxy_add_x_forwarded_for",
    "$request",
    "$request_uri",
    "$uri",
    "$document_uri",
    "$args",
    "$query_string",
    "$http_user_agent",
    "$http_referer",
    "$http_cookie",
]


def _formato_de_registro(plantilla: str) -> str:
    formato = re.search(r"log_format\s+calculadora\b(.*?);", plantilla, flags=re.DOTALL)
    assert formato is not None, "falta el formato de registro propio"
    return formato[1]


@pytest.mark.parametrize("variable", DATOS_DEL_USUARIO_EN_NGINX)
def test_el_registro_del_proxy_no_escribe_datos_del_usuario(variable: str) -> None:
    """RNF-FIA-04: «sin incluir jamás datos del usuario en los registros». RNF-PRI-01."""
    assert not re.search(rf"\{re.escape(variable)}\b", _formato_de_registro(_texto(NGINX)))


def test_el_registro_del_proxy_es_estructurado_y_se_correlaciona_con_la_aplicacion() -> None:
    """RNF-FIA-04: el mismo identificador de correlación en el proxy y en la aplicación."""
    plantilla = _texto(NGINX)
    formato = _formato_de_registro(plantilla)
    assert "escape=json" in formato
    assert "$request_id" in formato
    assert re.search(r"proxy_set_header\s+X-Request-ID\s+\$request_id;", plantilla)


def test_ningun_servidor_usa_el_registro_de_serie_que_escribe_la_direccion() -> None:
    """El formato «main» de la imagen de Nginx empieza por $remote_addr."""
    plantilla = _texto(NGINX)
    servidores = plantilla.count("server {")
    assert len(re.findall(r"access_log\s+/dev/stdout\s+calculadora;", plantilla)) == servidores
    assert not re.search(r"access_log\s+\S+\s+main\b", plantilla)


def test_el_registro_de_errores_del_proxy_no_anota_clientes() -> None:
    """Por debajo de «crit», Nginx añade a cada error la dirección y la línea de la petición.

    Lo que se deja de ver ahí sigue en el registro de accesos: un 413 o un 502 quedan con su
    código, su duración y su identificador de correlación.
    """
    assert re.search(r"^error_log\s+/dev/stderr\s+crit;", _texto(NGINX), flags=re.MULTILINE)


def test_el_proxy_da_a_la_aplicacion_la_direccion_real_y_no_la_que_diga_el_cliente() -> None:
    """RF-API-05 cuenta por dirección de origen. Añadir a X-Forwarded-For lo que ya trae la
    petición dejaría al cliente escribir la dirección que quisiera y saltarse el límite."""
    plantilla = _texto(NGINX)
    assert re.search(r"proxy_set_header\s+X-Forwarded-For\s+\$remote_addr;", plantilla)
    assert "$proxy_add_x_forwarded_for" not in plantilla


def test_la_aplicacion_cree_al_proxy_sobre_la_direccion_de_origen() -> None:
    """Sin esto, Uvicorn solo cree a 127.0.0.1 y todos los usuarios llegan con la dirección
    del proxy: el límite de RF-API-05 sería uno solo para toda la Universidad. Es seguro
    porque el 8000 de la aplicación no se publica: solo el proxy llega a él (RF-COM-02)."""
    app = _servicios(_texto(COMPOSE))["app"]
    assert re.search(r'FORWARDED_ALLOW_IPS:\s*"\*"', app)
    assert "ports:" not in app


# ───────────── el Chromium de Kaleido no habla con nadie (E-27, RNF-PRI-05) ─────────────

CHROMIUM_SIN_RED = RAIZ / "scripts" / "chromium-sin-red"
LANZADOR_CHROMIUM = RAIZ / "scripts" / "chromium"


def test_la_imagen_quita_a_chromium_las_claves_de_google() -> None:
    """RNF-PRI-05. Comprobado en el contenedor: al dibujar el primer gráfico, Chromium abría
    doce conexiones a servidores de Google, entre ellas la del puerto 5228 de mensajería.

    El lanzador de Debian exporta las claves de API que Google asignó a Debian
    (/etc/chromium.d/apikeys) y activa las extensiones remotas (/etc/chromium.d/extensions),
    lo que además le impide añadir por su cuenta --disable-background-networking.
    """
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert "/etc/chromium.d/apikeys" in final
    assert "/etc/chromium.d/extensions" in final
    assert re.search(r"rm\s+(-f\s+)?/etc/chromium\.d/apikeys\s+/etc/chromium\.d/extensions", final)


def test_la_imagen_arranca_chromium_sin_red_de_fondo() -> None:
    """El lanzador de Debian vacía CHROMIUM_FLAGS al empezar: una variable de entorno no
    llegaría. Lo que sí lee son los archivos de /etc/chromium.d."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert re.search(
        r"^COPY\s+.*scripts/chromium-sin-red\s+/etc/chromium\.d/\S+", final, flags=re.MULTILINE
    )


@pytest.mark.parametrize(
    "bandera",
    [
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-domain-reliability",
        "--disable-client-side-phishing-detection",
        "--disable-sync",
        "--no-pings",
    ],
)
def test_chromium_no_tiene_por_donde_llamar_a_casa(bandera: str) -> None:
    banderas = _texto(CHROMIUM_SIN_RED)
    assert re.search(rf'CHROMIUM_FLAGS="\$CHROMIUM_FLAGS {re.escape(bandera)}\b', banderas)


def test_ninguna_bandera_de_chromium_lleva_espacios() -> None:
    """El lanzador de Debian expande CHROMIUM_FLAGS sin comillas: una bandera con espacios se
    partiría en varias, y un asterisco se expandiría con los archivos del directorio."""
    for bandera in re.findall(
        r'CHROMIUM_FLAGS="\$CHROMIUM_FLAGS ([^"]*)"', _texto(CHROMIUM_SIN_RED)
    ):
        assert " " not in bandera and "*" not in bandera, bandera


def test_kaleido_arranca_chromium_con_el_lanzador_sin_red() -> None:
    """Comprobado con el registro de red del propio Chromium 152: aun con las banderas de
    /etc/chromium.d seguía pidiendo android.clients.google.com, www.google.com,
    clients2.google.com y accounts.google.com. Chromium no necesita red para dibujar —Kaleido le
    habla por tubería y plotly.js se carga como archivo—, así que no se le deja ninguna."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert re.search(r"BROWSER_PATH=/aplicacion/scripts/chromium\b", final)


def test_el_lanzador_deja_que_el_dibujante_recoja_la_basura_de_chromium() -> None:
    """Medido en el contenedor: el proceso que dibuja retiene el lienzo de cada imagen, 21 MB, hasta
    que su recolector de basura decide pasar, y en 20 dibujos crecía de 46 a 499 MB. Tras cada
    dibujo el dibujante llama a ``gc()``, que Chromium solo ofrece con esta bandera
    (:mod:`app.services.chart_images`)."""
    orden = re.search(
        r"^exec /usr/bin/chromium (.*)$", _texto(LANZADOR_CHROMIUM), flags=re.MULTILINE
    )
    assert orden is not None
    assert "--js-flags=--expose-gc" in orden[1].split()


def test_el_lanzador_no_deja_resolver_ningun_nombre_ni_conectar_con_nadie() -> None:
    lanzador = _texto(LANZADOR_CHROMIUM)
    assert lanzador.startswith("#!/bin/sh")
    orden = re.search(r"^exec /usr/bin/chromium (.*)$", lanzador, flags=re.MULTILINE)
    assert orden is not None
    # Ningún nombre se resuelve, ni siquiera se pregunta al DNS: la regla se aplica antes.
    assert '"--host-resolver-rules=MAP * ~NOTFOUND"' in orden[1]
    # Y lo que llegue con una dirección escrita va a un puerto donde no escucha nadie.
    assert "--proxy-server=127.0.0.1:9" in orden[1]
    # Lo que pasa Kaleido llega intacto, con sus comillas.
    assert orden[1].rstrip().endswith('"$@"')


# ─────────────────────── ayudas de las pruebas de la E-28 ───────────────────────


def _lista(bloque: str, clave: str) -> list[str]:
    """Una lista escrita en una sola línea de un servicio: ``command: ["mongod", "--auth"]``."""
    linea = re.search(rf"^\s+{clave}:\s*(\[.*\])\s*$", bloque, flags=re.MULTILINE)
    assert linea is not None, f"falta «{clave}» en una sola línea"
    valor: list[str] = json.loads(linea[1])
    return valor


def _segundos(duracion: str) -> int:
    """Una duración de Docker, «30s», «1m30s» o «45», en segundos."""
    partes = re.fullmatch(r"(?:(\d+)m)?(?:(\d+)s?)?", duracion)
    assert partes is not None and duracion, duracion
    return int(partes[1] or 0) * 60 + int(partes[2] or 0)


def _comprobacion(bloque: str) -> tuple[list[str], dict[str, str]]:
    """La orden de la comprobación de estado de un servicio y sus plazos."""
    plazos = dict(
        re.findall(
            r"^\s+(interval|timeout|retries|start_period):\s*(\S+)\s*$",
            bloque,
            flags=re.MULTILINE,
        )
    )
    return _lista(bloque, "test"), plazos


def _comprobacion_de_la_imagen(etapa: str) -> tuple[list[str], dict[str, str]]:
    """La orden del HEALTHCHECK del Dockerfile y sus plazos, con los nombres de compose."""
    instruccion = re.search(
        r"^HEALTHCHECK\s+(?P<opciones>(?:--[a-z-]+=\S+\s+)+)\\\n\s+CMD\s+(?P<orden>\[.*\])\s*$",
        etapa,
        flags=re.MULTILINE,
    )
    assert instruccion is not None, "falta el HEALTHCHECK con su orden en forma de lista"
    opciones = dict(re.findall(r"--([a-z-]+)=(\S+)", instruccion["opciones"]))
    plazos = {nombre.replace("-", "_"): valor for nombre, valor in opciones.items()}
    orden: list[str] = json.loads(instruccion["orden"])
    return orden, plazos


def _opcion(orden: list[str], nombre: str) -> str:
    assert nombre in orden, f"la comprobación no lleva {nombre}: {orden}"
    return orden[orden.index(nombre) + 1]


def _servidor_http(plantilla: str) -> str:
    servidores = re.finditer(r"^server \{\n(?P<cuerpo>.*?)^\}", plantilla, flags=re.M | re.S)
    (http,) = [s["cuerpo"] for s in servidores if re.search(r"listen\s+80;", s["cuerpo"])]
    return http


def _variables_de_entorno(bloque: str) -> dict[str, str]:
    """Las variables que declara un servicio o el bloque común de la configuración."""
    return {
        nombre: valor.strip().strip('"')
        for nombre, valor in re.findall(r"^\s+([A-Z][A-Z_]+):\s*(.*)$", bloque, flags=re.MULTILINE)
    }


# ─────────────── MongoDB con autenticación (E-28, RNF-BDD-05) ───────────────


def test_mongo_arranca_con_la_autenticacion_activada() -> None:
    """RNF-BDD-05. La revisión E-28 lo encontró: ``mongod --bind_ip_all`` sin ``--auth`` acepta a
    quien llegue a su puerto, y fijar CE_MONGO_USUARIO y CE_MONGO_CLAVE no creaba ningún usuario.

    El arranque propio crea o actualiza el usuario de la aplicación antes de pasar al de la imagen
    (``tests/integration/test_mongo_con_autenticacion.py``).
    """
    mongo = _servicios(_texto(COMPOSE))["mongo"]
    orden = _lista(mongo, "command")
    assert orden[0] == "mongod"
    assert "--auth" in orden
    assert _lista(mongo, "entrypoint") == ["bash", "/ce-uda/mongo/arranque.sh"]
    assert re.search(r"^\s+- \./mongo:/ce-uda/mongo:ro$", mongo, flags=re.MULTILINE)


def test_la_contrasena_de_la_base_sale_del_entorno_y_nunca_esta_escrita() -> None:
    """RNF-BDD-05: «deberán proceder de variables de entorno y no figurar en el código ni en las
    imágenes». Compose solo la pasa si llega del entorno; si no llega, la genera el arranque de
    MongoDB al azar y la guarda en su volumen (RNF-POR-01: sin .env)."""
    for archivo in (COMPOSE, DESARROLLO, PRUEBAS):
        for valor in re.findall(r"CE_MONGO_CLAVE:\s*([^\n]*)", _texto(archivo)):
            assert valor.strip() == "${CE_MONGO_CLAVE:-}", f"{archivo.name} fija la contraseña"
    for script in (ARRANQUE_DE_MONGO, CLAVE_DE_MONGO, SALUD_DE_MONGO, ENTRADA, DOCKERFILE):
        assert not re.search(r"CE_MONGO_CLAVE=(?![\"']?\$|%s|/)\S", _texto(script)), script.name
    assert "openssl rand" in _texto(ARRANQUE_DE_MONGO)


def test_la_base_tiene_un_usuario_por_defecto() -> None:
    """Sin usuario no hay autenticación, y el despliegue sin .env necesita uno (RNF-POR-01). El
    nombre no es un secreto; la contraseña sí."""
    compose = _texto(COMPOSE)
    assert re.search(r"CE_MONGO_USUARIO:\s*\$\{CE_MONGO_USUARIO:-[a-z_]+\}", compose)


def test_solo_mongo_escribe_su_contrasena_y_la_aplicacion_y_las_copias_la_leen() -> None:
    """La genera el arranque de MongoDB, que es quien primero la necesita; la aplicación y el
    servicio de copias la leen del mismo volumen, sin poder cambiarla."""
    compose = _texto(COMPOSE)
    servicios = _servicios(compose)
    montajes = {
        nombre: re.findall(r"^\s+- ce-clave-mongo:/clave-mongo(:ro)?$", bloque, flags=re.M)
        for nombre, bloque in servicios.items()
    }
    assert montajes == {"proxy": [], "app": [":ro"], "mongo": [""], "copias": [":ro"]}
    comunes = _variables_de_entorno(_bloques(compose)["x-configuracion"])
    assert comunes["CE_DIRECTORIO_CLAVE_MONGO"] == "/clave-mongo"
    assert _variables_de_entorno(servicios["mongo"])["CE_DIRECTORIO_CLAVE_MONGO"] == "/clave-mongo"


def test_mongo_no_ve_los_secretos_de_la_aplicacion() -> None:
    """La clave de las sesiones, la de administración y la de las copias no le hacen falta."""
    assert "ce-estado" not in _servicios(_texto(COMPOSE))["mongo"]


def test_el_arranque_de_la_aplicacion_lee_la_contrasena_de_la_base_sin_generarla() -> None:
    entrada = _texto(ENTRADA)
    assert "CE_DIRECTORIO_CLAVE_MONGO" in entrada
    assert not re.search(r"secreto\s+CE_MONGO_CLAVE", entrada)


# ───────── comprobación de estado y reinicio ante fallo persistente (E-28, RNF-FIA-02) ─────────

SERVICIOS_VIGILADOS = ("proxy", "app", "mongo", "copias")
"""Los tres de la Tabla 25 y el de las copias de la fila de producción de la Tabla 26."""

VIGILANTES = {
    "proxy": ["sh", "/ce-uda/vigilante.sh"],
    "mongo": ["sh", "/ce-uda/vigilante.sh"],
    "app": ["python", "/aplicacion/scripts/vigilante.py", "aplicacion"],
    "copias": ["python", "/aplicacion/scripts/vigilante.py", "copias"],
}
"""En Python donde la imagen lo tiene; en shell, en las de MongoDB y Nginx, que no lo tienen."""


@pytest.mark.parametrize("servicio", SERVICIOS_VIGILADOS)
def test_la_comprobacion_de_cada_servicio_es_su_vigilante(servicio: str) -> None:
    """RNF-FIA-02: «reiniciarse automáticamente ante un fallo persistente».

    Con docker compose, ``restart`` solo actúa si el proceso termina: un contenedor ``unhealthy``
    sigue en marcha (E-28). Así que la comprobación de cada servicio es un vigilante que, además de
    comprobarlo, termina su proceso principal ante un fallo persistente.
    """
    orden, _ = _comprobacion(_servicios(_texto(COMPOSE))[servicio])
    esperado = VIGILANTES[servicio]
    assert orden[0] == "CMD"
    assert orden[1 : 1 + len(esperado)] == esperado


@pytest.mark.parametrize("servicio", SERVICIOS_VIGILADOS)
def test_docker_lo_ve_enfermo_antes_de_que_el_vigilante_lo_reinicie(servicio: str) -> None:
    """Docker lo marca ``unhealthy`` tras ``retries`` fallos seguidos, y el vigilante lo termina en
    el siguiente: el estado enfermo se ve en ``docker compose ps`` antes del reinicio. Los dos
    perdonan los fallos del mismo periodo de arranque."""
    orden, plazos = _comprobacion(_servicios(_texto(COMPOSE))[servicio])
    assert int(_opcion(orden, "--reiniciar-tras")) == int(plazos["retries"]) + 1
    assert int(_opcion(orden, "--gracia")) == _segundos(plazos["start_period"])


@pytest.mark.parametrize("servicio", SERVICIOS_VIGILADOS)
def test_el_vigilante_acaba_antes_de_que_docker_corte_la_comprobacion(servicio: str) -> None:
    """Una comprobación que Docker corta por su plazo no llega a anotar su fallo, y un servicio
    colgado, que es el que más lo necesita, no se reiniciaría nunca. El vigilante corta la suya
    antes, con margen para arrancar el intérprete y guardar la cuenta."""
    orden, plazos = _comprobacion(_servicios(_texto(COMPOSE))[servicio])
    assert float(_opcion(orden, "--limite")) + 2 <= _segundos(plazos["timeout"])


@pytest.mark.parametrize("servicio", SERVICIOS_VIGILADOS)
def test_cada_servicio_arranca_con_un_init_que_recibe_la_senal_del_vigilante(servicio: str) -> None:
    """El vigilante termina el proceso 1 del contenedor. Un proceso 1 sin manejador de SIGTERM, como
    Python en el servicio de copias, la ignora; con ``init``, el proceso 1 es el init de Docker, que
    la reenvía, y si el proceso no acaba, el vigilante mata a los demás y el init termina con ellos.
    """
    bloque = _servicios(_texto(COMPOSE))[servicio]
    assert re.search(r"^\s+init:\s*true$", bloque, flags=re.MULTILINE)


def test_la_comprobacion_de_la_imagen_es_la_misma_que_la_de_compose() -> None:
    """La imagen se comprueba sola también fuera de compose, del mismo modo y con los mismos plazos."""
    orden_imagen, plazos_imagen = _comprobacion_de_la_imagen(_etapas(_texto(DOCKERFILE))[-1])
    orden_compose, plazos_compose = _comprobacion(_servicios(_texto(COMPOSE))["app"])
    assert ["CMD", *orden_imagen] == orden_compose
    assert plazos_imagen == plazos_compose


def test_la_comprobacion_del_proxy_pasa_por_la_aplicacion() -> None:
    """RNF-FIA-02: el proxy verifica que la aplicación le responde. Antes ``/estado-del-proxy``
    devolvía 200 siempre, con la aplicación en marcha o sin ella (E-28)."""
    orden, _ = _comprobacion(_servicios(_texto(COMPOSE))["proxy"])
    assert orden[-1] == "http://127.0.0.1/estado-del-proxy"
    ruta = _rutas_nginx(_servidor_http(_texto(NGINX)))["location = /estado-del-proxy"]
    assert re.search(r"proxy_pass\s+http://aplicacion/api/v1/health;", ruta)
    assert not re.search(r"\breturn\b", ruta)
    # Basta con que la aplicación responda. Si responde 503 es que le falla una dependencia suya, y
    # eso lo vigila su propia comprobación: reiniciar el proxy no lo arreglaría.
    assert re.search(r"proxy_intercept_errors\s+on;", ruta)
    assert re.search(r"error_page\s+503\s+=200\s+@la_aplicacion_responde;", ruta)
    assert re.search(r"deny\s+all;", ruta), "solo responde desde dentro del contenedor"


def test_la_comprobacion_de_mongo_entra_con_las_credenciales_de_la_aplicacion() -> None:
    """Responder a ``ping`` no basta: MongoDB lo contesta sin credenciales. La comprobación entra con
    el usuario de la aplicación y lista las colecciones de su base, que sí las exige; la contraseña
    le llega por el entorno, nunca en los argumentos, que cualquiera ve con ``ps``."""
    salud = _texto(SALUD_DE_MONGO)
    assert "listCollections" in salud
    assert "process.env.CE_MONGO_CLAVE" in salud
    orden, _ = _comprobacion(_servicios(_texto(COMPOSE))["mongo"])
    assert orden[-2:] == ["bash", "/ce-uda/mongo/salud.sh"]


@pytest.mark.parametrize("servicio", ["proxy", "mongo"])
def test_el_vigilante_en_shell_esta_donde_lo_busca_la_comprobacion(servicio: str) -> None:
    bloque = _servicios(_texto(COMPOSE))[servicio]
    assert re.search(
        r"^\s+- \./scripts/vigilante\.sh:/ce-uda/vigilante\.sh:ro$", bloque, flags=re.MULTILINE
    )


# ─────────────── los errores del proxy, en español (E-28, RNF-USA-07) ───────────────

CODIGOS_DEL_PROXY = (404, 502, 503, 504)
"""Los errores que escribe el propio Nginx. Los de la aplicación pasan tal como ella los escribe.

El 404 solo lo da a quien pide una ruta interna del proxy (``/interno/``, ``/errores-del-proxy/``).
"""


def _formato_de_error(plantilla: str) -> dict[str, str]:
    mapa = re.search(
        r"^map\s+\$request_uri\s+\$ce_formato_de_error\s*\{\n(.*?)^\}", plantilla, flags=re.M | re.S
    )
    assert mapa is not None, "falta la elección del formato de los errores del proxy"
    return dict(re.findall(r"^\s+(\S+)\s+(\S+);", mapa[1], flags=re.MULTILINE))


@pytest.mark.parametrize(
    ("ruta", "formato"),
    [
        ("/api/v1/analyses", "json"),
        ("/api/v1/health?x=1", "json"),
        ("/fragmentos/rejilla/celdas", "json"),
        ("/", "html"),
        ("/glosario", "html"),
        ("/apis/v1", "html"),
        ("/static/css/estilos.css", "html"),
    ],
)
def test_el_proxy_explica_sus_errores_en_json_a_los_programas_y_en_html_a_las_personas(
    ruta: str, formato: str
) -> None:
    """``/api/`` lo leen programas, que esperan el cuerpo de error común (RF-API-03); ``/fragmentos/``
    lo pide el JavaScript de la pantalla, que enseña su «mensaje»; lo demás, una persona."""
    mapa = _formato_de_error(_texto(NGINX))
    elegido = mapa["default"]
    for patron, valor in mapa.items():
        if patron.startswith("~") and re.search(patron[1:], ruta):
            elegido = valor
            break
    assert elegido == formato


PAGINAS_DE_ERROR = {
    404: r"/errores-del-proxy/404\.\$ce_formato_de_error",
    502: r"/errores-del-proxy/502\.\$ce_formato_de_error",
    503: r"/errores-del-proxy/503\.\$ce_formato_de_error",
    504: r"/errores-del-proxy/\$ce_pagina_del_504\.\$ce_formato_de_error",
}
"""La página de cada error. La del 504 depende de si Nginx llegó a conectar con la aplicación."""


@pytest.mark.parametrize("codigo", CODIGOS_DEL_PROXY)
def test_el_proxy_responde_sus_errores_con_sus_propias_paginas(codigo: int) -> None:
    """RNF-USA-07. Antes un 502 o un 504 enseñaban la página de Nginx, en inglés y solo con el código.
    Con ``proxy_intercept_errors`` apagado, esto no toca los errores de la aplicación."""
    servidor = _sin_rutas(_servidor_https(_texto(NGINX)))
    assert re.search(rf"error_page\s+{codigo}\s+{PAGINAS_DE_ERROR[codigo]};", servidor)
    assert not re.search(r"proxy_intercept_errors\s+on;", servidor)


def test_las_rutas_con_sus_propias_paginas_de_error_repiten_las_del_proxy() -> None:
    """Nginx solo hereda los ``error_page`` del servidor en la ruta que no declara ninguno: la
    importación, que declara el suyo del 413, perdería los demás y enseñaría la página de Nginx."""
    rutas = _rutas_nginx(_servidor_https(_texto(NGINX)))
    propias = {c: r for c, r in rutas.items() if "proxy_pass" in r and "error_page" in r}
    assert set(propias) >= set(IMPORTACIONES)
    for cabecera, ruta in propias.items():
        for codigo in (502, 503, 504):
            assert re.search(rf"error_page\s+{codigo}\s+{PAGINAS_DE_ERROR[codigo]};", ruta), (
                f"{cabecera}: {codigo}"
            )


@pytest.mark.parametrize(
    ("tiempo_de_conexion", "pagina"),
    [("-", "502"), ("", "502"), ("-, -", "502"), ("0.001", "504"), ("0.002, 0.001", "504")],
)
def test_un_504_sin_conexion_explica_que_la_aplicacion_no_responde(
    tiempo_de_conexion: str, pagina: str
) -> None:
    """Visto con la aplicación recién parada: la dirección de un contenedor que ya no existe no
    rechaza la conexión, se pierde, y vence proxy_connect_timeout con un 504. Decir entonces que la
    calculadora «ha tardado demasiado» sería falso: no ha llegado a recibir nada (E-28)."""
    mapa = re.search(
        r"^map\s+\$upstream_connect_time\s+\$ce_pagina_del_504\s*\{\n(.*?)^\}",
        _texto(NGINX),
        flags=re.M | re.S,
    )
    assert mapa is not None
    reglas = dict(re.findall(r"^\s+(\S+)\s+(\S+);", mapa[1], flags=re.MULTILINE))
    elegida = reglas["default"]
    for patron, valor in reglas.items():
        if patron.startswith("~") and re.search(patron[1:], tiempo_de_conexion):
            elegida = valor
            break
    assert elegida == pagina


def test_una_negativa_que_no_llega_a_la_aplicacion_tambien_se_explica() -> None:
    """La negativa de un envío demasiado grande la escribe la aplicación (RNF-REN-04). Si la
    aplicación no responde, el 502 del proxy ocupa su lugar en vez de la página de Nginx: sin
    ``recursive_error_pages``, un error dentro de una página de error no se vuelve a tratar."""
    servidor = _sin_rutas(_servidor_https(_texto(NGINX)))
    assert re.search(r"recursive_error_pages\s+on;", servidor)


def test_las_paginas_de_error_del_proxy_solo_se_sirven_como_respuesta_de_error() -> None:
    ruta = _rutas_nginx(_servidor_https(_texto(NGINX)))["location ^~ /errores-del-proxy/"]
    assert re.search(r"^\s+internal;$", ruta, flags=re.MULTILINE)
    assert re.search(r"alias\s+/usr/share/nginx/errores/;", ruta)
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    assert re.search(r"^\s+- \./nginx/errores:/usr/share/nginx/errores:ro$", proxy, flags=re.M)


def test_la_pagina_de_error_no_vuelve_a_pasar_por_el_limite_del_envio() -> None:
    """Por HTTP/2, Nginx no da por descartado el cuerpo tras un 413: con el límite general, pedir la
    página del 502 volvía a dar 413, diez veces, hasta un 500 de Nginx en inglés. Encontrado con
    ``tests/integration/test_proxy_en_contenedor.py`` (E-28)."""
    ruta = _rutas_nginx(_servidor_https(_texto(NGINX)))["location ^~ /errores-del-proxy/"]
    assert re.search(r"client_max_body_size\s+0;", ruta)


def test_el_proxy_no_espera_un_minuto_a_una_aplicacion_parada() -> None:
    """Con la dirección de un contenedor que ya no existe, la conexión no se rechaza: se pierde, y
    Nginx esperaba el plazo de serie, 60 s, antes de explicar el error. Visto con la aplicación
    recién parada (E-28)."""
    plazo = re.search(
        r"proxy_connect_timeout\s+(\d+)s;", _sin_rutas(_servidor_https(_texto(NGINX)))
    )
    assert plazo is not None
    assert int(plazo[1]) <= 10


def _cuerpo_de_error(codigo: int) -> dict[str, object]:
    cuerpo: dict[str, object] = json.loads(_texto(ERRORES_DEL_PROXY / f"{codigo}.json"))
    return cuerpo


def _pagina_de_error(codigo: int) -> Nodo:
    return analizar(_texto(ERRORES_DEL_PROXY / f"{codigo}.html"))


@pytest.mark.parametrize("codigo", CODIGOS_DEL_PROXY)
def test_el_error_del_proxy_en_json_tiene_el_cuerpo_comun_de_la_interfaz(codigo: int) -> None:
    """RF-API-03: todo error responde con ``{codigo, mensaje, detalles}``, sea cual sea su origen."""
    cuerpo = _cuerpo_de_error(codigo)
    assert list(cuerpo) == ["codigo", "mensaje", "detalles"]
    ErrorBody.model_validate(cuerpo)
    assert cuerpo["detalles"] == []
    assert re.fullmatch(r"[a-z]+(_[a-z]+)*", str(cuerpo["codigo"]))


@pytest.mark.parametrize("codigo", CODIGOS_DEL_PROXY)
def test_el_mensaje_del_proxy_dice_que_pasa_y_que_hacer_sin_codigos_ni_jerga(codigo: int) -> None:
    """RNF-USA-07: «en español neutro, sin jerga técnica innecesaria y sin códigos de error como
    único contenido». Una frase para la causa y al menos otra para lo que puede hacer quien lo lee."""
    mensaje = str(_cuerpo_de_error(codigo)["mensaje"])
    assert str(codigo) not in mensaje
    for jerga in ("proxy", "nginx", "upstream", "gateway", "timeout", "http", "servidor web"):
        assert jerga not in mensaje.lower(), jerga
    oraciones = [oracion for oracion in re.split(r"(?<=\.)\s+", mensaje.strip()) if oracion]
    assert len(oraciones) >= 2, mensaje
    assert all(oracion[0].isupper() and oracion.endswith(".") for oracion in oraciones), mensaje


ELEMENTOS_QUE_CARGAN_O_EJECUTAN = {
    "script",
    "style",
    "link",
    "img",
    "iframe",
    "object",
    "embed",
    "form",
    "base",
    "svg",
}


@pytest.mark.parametrize("codigo", CODIGOS_DEL_PROXY)
def test_la_pagina_de_error_del_proxy_esta_en_espanol_y_no_carga_nada(codigo: int) -> None:
    """Sin la aplicación no hay ``/static``: la página no puede pedir nada. Y la política de
    contenidos no deja ejecutar scripts de la página (RF-COM-03, RNF-PRI-05): sin estilos ni
    scripts en línea, la página no depende de las excepciones de esa política."""
    pagina = _pagina_de_error(codigo)
    (html,) = pagina.buscar(lambda nodo: nodo.etiqueta == "html")
    assert html.get("lang") == "es"
    metas = pagina.buscar(lambda nodo: nodo.etiqueta == "meta")
    assert any(meta.get("charset") == "utf-8" for meta in metas)
    assert any(meta.get("name") == "viewport" for meta in metas)
    (titulo,) = pagina.buscar(lambda nodo: nodo.etiqueta == "title")
    (encabezado,) = pagina.buscar(lambda nodo: nodo.etiqueta == "h1")
    assert titulo.texto() and encabezado.texto()
    for nodo in pagina.elementos():
        assert nodo.etiqueta not in ELEMENTOS_QUE_CARGAN_O_EJECUTAN, nodo.etiqueta
        for atributo in nodo.atributos:
            assert not atributo.startswith("on"), atributo
            assert atributo not in {"style", "src", "srcset", "action"}, atributo
        enlace = nodo.get("href")
        if enlace is not None:
            assert enlace.startswith("/") and not enlace.startswith("//"), enlace


@pytest.mark.parametrize("codigo", CODIGOS_DEL_PROXY)
def test_la_pagina_y_el_json_del_mismo_error_dicen_lo_mismo(codigo: int) -> None:
    """Un mismo error no se explica de dos maneras según quién lo pida."""
    pagina = _pagina_de_error(codigo)
    parrafos = " ".join(nodo.texto() for nodo in pagina.buscar(lambda nodo: nodo.etiqueta == "p"))
    assert parrafos == _cuerpo_de_error(codigo)["mensaje"]


# ─────────────── configuración solo por variables de entorno (E-28, RNF-POR-02) ───────────────


def test_la_imagen_arranca_la_aplicacion_por_su_nombre_y_no_con_una_orden_fija() -> None:
    """RNF-POR-02. Antes la orden de la imagen era uvicorn con ``--host 0.0.0.0 --port 8000``
    escritos: CE_HOST y CE_PUERTO eran obligatorias y nadie las leía (E-28). Ahora la orden es el
    nombre de lo que se arranca, y el arranque de la imagen lo construye con las variables."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    orden = re.search(r"^CMD\s+(\[.*\])\s*$", final, flags=re.MULTILINE)
    assert orden is not None
    assert json.loads(orden[1]) == ["aplicacion"]


def _sin_comentarios(texto: str) -> str:
    return "\n".join(linea for linea in texto.splitlines() if not linea.lstrip().startswith("#"))


@pytest.mark.parametrize("archivo", [DOCKERFILE, COMPOSE, DESARROLLO, PRUEBAS, NGINX, ENTRADA])
def test_el_puerto_de_la_aplicacion_no_esta_escrito(archivo: Path) -> None:
    """RNF-POR-02: estaba escrito en el Dockerfile, en las comprobaciones de estado, en compose y
    en el ``proxy_pass`` (E-28). Solo queda como valor por defecto de CE_PUERTO en compose."""
    texto = _sin_comentarios(_texto(archivo)).replace("${CE_PUERTO:-8000}", "${CE_PUERTO}")
    assert "8000" not in texto


def test_el_arranque_de_la_aplicacion_toma_la_direccion_y_el_puerto_del_entorno() -> None:
    entrada = _texto(ENTRADA)
    orden = re.search(r"set -- uvicorn app\.main:create_app --factory (.*)$", entrada, flags=re.M)
    assert orden is not None, "el arranque no construye la orden de la aplicación"
    assert '--host "$CE_HOST"' in orden[1]
    assert '--port "$CE_PUERTO"' in orden[1]
    assert "--no-server-header" in orden[1]


def test_en_desarrollo_el_arranque_recarga_al_cambiar_el_codigo() -> None:
    """Tabla 26: «recarga automática» en desarrollo, y solo en desarrollo. La decide CE_ENTORNO."""
    entrada = _texto(ENTRADA)
    recarga = re.search(
        r'if \[ "\$CE_ENTORNO" = desarrollo \]; then\n\s+set -- "\$@" --reload (.*)$',
        entrada,
        flags=re.MULTILINE,
    )
    assert recarga is not None
    assert "--reload-dir app" in recarga[1] and "--reload-dir core" in recarga[1]
    assert entrada.count("--reload ") == 1


@pytest.mark.parametrize("archivo", [DESARROLLO, PRUEBAS])
def test_las_superposiciones_cambian_variables_y_no_la_orden_de_la_aplicacion(
    archivo: Path,
) -> None:
    """Apartado 6.4: «la misma imagen de aplicación y distinta configuración, aportada
    exclusivamente mediante variables de entorno»."""
    servicios = _servicios(_texto(archivo))
    assert "command:" not in servicios["app"]
    assert "entrypoint:" not in servicios["app"]


@pytest.mark.parametrize(("archivo", "entorno"), [(DESARROLLO, "desarrollo"), (PRUEBAS, "pruebas")])
def test_cada_superposicion_declara_su_entorno_en_la_aplicacion_y_en_la_base(
    archivo: Path, entorno: str
) -> None:
    """El vigilante solo reinicia en producción (Tabla 26): la base de un entorno de desarrollo o de
    pruebas tampoco debe reiniciarse por su cuenta."""
    servicios = _servicios(_texto(archivo))
    for servicio in ("app", "mongo"):
        assert _variables_de_entorno(servicios[servicio])["CE_ENTORNO"] == entorno, servicio


def test_la_direccion_y_el_puerto_de_la_aplicacion_salen_del_entorno_en_compose() -> None:
    comunes = _variables_de_entorno(_bloques(_texto(COMPOSE))["x-configuracion"])
    assert comunes["CE_HOST"] == "${CE_HOST:-0.0.0.0}"
    assert comunes["CE_PUERTO"] == "${CE_PUERTO:-8000}"
    assert comunes["CE_ENTORNO"] == "${CE_ENTORNO:-produccion}"


def test_el_proxy_toma_el_puerto_de_la_aplicacion_de_su_variable() -> None:
    """El mismo CE_PUERTO que la aplicación: cambiarlo no deja al proxy hablando con un puerto vacío."""
    proxy = _variables_de_entorno(_servicios(_texto(COMPOSE))["proxy"])
    assert proxy["CE_PUERTO"] == "${CE_PUERTO:-8000}"
    assert re.search(r"server\s+app:\$\{CE_PUERTO\}\s+resolve;", _texto(NGINX))


def test_el_proxy_encuentra_a_la_aplicacion_aunque_se_reinicie() -> None:
    """Con ``resolve``, Nginx vuelve a preguntar la dirección de ``app`` al DNS de Docker: arranca
    aunque la aplicación aún no exista y la encuentra cuando vuelve, con la misma dirección o con
    otra. Sin él, un proxy reiniciado por su vigilante con la aplicación parada no arrancaría:
    «host not found in upstream». Comprobado con la imagen 1.31.6 (E-28)."""
    plantilla = _texto(NGINX)
    assert re.search(r"^resolver\s+\$\{NGINX_LOCAL_RESOLVERS\}\s+valid=\d+s", plantilla, flags=re.M)
    assert re.search(r"^\s+zone\s+aplicacion\s+\d+k;$", plantilla, flags=re.MULTILINE)
    proxy = _variables_de_entorno(_servicios(_texto(COMPOSE))["proxy"])
    assert proxy["NGINX_ENTRYPOINT_LOCAL_RESOLVERS"] == "1"


def test_la_redireccion_lleva_al_puerto_https_publicado() -> None:
    """RF-COM-01: «a la misma ruta en HTTPS». Con el 443 publicado en otro puerto, redirigir a
    ``https://$host`` llevaría a un puerto donde no escucha la calculadora."""
    plantilla = _texto(NGINX)
    assert re.search(
        r"return\s+301\s+https://\$host\$\{CE_PUERTO_HTTPS_EN_URL\}\$request_uri;", plantilla
    )
    proxy = _variables_de_entorno(_servicios(_texto(COMPOSE))["proxy"])
    assert proxy["CE_PUERTO_HTTPS"] == "${CE_PUERTO_HTTPS:-443}"


def test_el_arranque_del_proxy_calcula_los_puertos_antes_de_las_plantillas() -> None:
    """Como el límite de la subida: un ``.envsh`` de /docker-entrypoint.d que se ejecuta antes que
    20-envsubst-on-templates.sh. Sin CE_PUERTO o sin CE_PUERTO_HTTPS, el proxy no arranca."""
    arranque = _texto(PUERTOS_DEL_PROXY)
    assert re.search(r"\$\{CE_PUERTO:\?", arranque)
    assert re.search(r"\$\{CE_PUERTO_HTTPS:\?", arranque)
    assert re.search(r"^export CE_PUERTO_HTTPS_EN_URL$", arranque, flags=re.MULTILINE)
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    nombre = PUERTOS_DEL_PROXY.name
    assert re.search(
        rf"^\s+- \./nginx/arranque/{re.escape(nombre)}:/docker-entrypoint\.d/{re.escape(nombre)}:ro$",
        proxy,
        flags=re.MULTILINE,
    )
    assert re.fullmatch(r"1\d-[a-z-]+\.envsh", nombre), "debe ejecutarse antes que 20-envsubst"
