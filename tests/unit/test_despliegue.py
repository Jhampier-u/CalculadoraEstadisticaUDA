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

Escritas antes que la implementación.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.middleware import UPLOAD_FORM_ALLOWANCE
from app.pages.grid import IMPORT_PATH

RAIZ = Path(__file__).resolve().parents[2]
DOCKERFILE = RAIZ / "Dockerfile"
IGNORADOS = RAIZ / ".dockerignore"
COMPOSE = RAIZ / "docker-compose.yml"
DESARROLLO = RAIZ / "docker-compose.desarrollo.yml"
PRUEBAS = RAIZ / "docker-compose.pruebas.yml"
NGINX = RAIZ / "nginx" / "plantillas" / "calculadora.conf.template"
ARRANQUE_DEL_PROXY = RAIZ / "nginx" / "arranque" / "15-limite-de-subida.envsh"
ENTRADA = RAIZ / "scripts" / "entrada.sh"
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
    """RNF-FIA-02: la comprobación de estado es la que usa el orquestador para reiniciar."""
    final = _etapas(_texto(DOCKERFILE))[-1]
    assert "HEALTHCHECK" in final
    assert "/api/v1/health" in final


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
    ],
)
def test_el_contexto_de_construccion_excluye_lo_que_no_es_la_aplicacion(excluido: str) -> None:
    lineas = {linea.strip().rstrip("/") for linea in _texto(IGNORADOS).splitlines()}
    assert excluido in lineas


# ───────────────────── los servicios: puertos, estado y reinicio ─────────────────────


def test_estan_los_tres_servicios_de_la_tabla_25() -> None:
    assert set(SERVICIOS) <= set(_servicios(_texto(COMPOSE)))


def test_solo_el_proxy_publica_puertos() -> None:
    """RF-COM-02 y Tabla 25: ningún servicio salvo el proxy publica puertos al exterior."""
    servicios = _servicios(_texto(COMPOSE))
    publican = {nombre for nombre, bloque in servicios.items() if "\n    ports:" in f"\n{bloque}"}
    assert publican == {"proxy"}


def test_el_proxy_publica_el_443_y_el_80() -> None:
    """RF-COM-01: HTTPS, y el 80 solo existe para redirigir a él."""
    proxy = _servicios(_texto(COMPOSE))["proxy"]
    assert re.search(r'"443:443"', proxy)
    assert re.search(r'"80:80"', proxy)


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
    """La comprobación de la imagen pregunta por uvicorn, que el planificador no ejecuta."""
    copias = _servicios(_texto(COMPOSE))["copias"]
    assert re.search(r"healthcheck:\s+disable: true", copias)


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
    """Tabla 26: recarga automática, registro detallado, sin TLS."""
    desarrollo = _texto(DESARROLLO)
    assert "--reload" in desarrollo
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
    """
    bloque = _bloque_nginx(_texto(NGINX), importacion)
    assert re.search(r"client_max_body_size\s+\$\{CE_MAX_KB_SUBIDA\}k;", bloque)
    assert re.search(r"proxy_pass\s+http://app:8000;", bloque)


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
    assert re.search(r"proxy_pass\s+http://app:8000;", negativa)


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


def test_el_proxy_no_dice_su_version() -> None:
    """RNF-SEG-06: ni trazas, ni rutas, ni versiones de biblioteca."""
    assert re.search(r"server_tokens\s+off;", _texto(NGINX))


def test_el_proxy_habla_con_la_aplicacion_por_su_nombre_de_servicio() -> None:
    """RNF-POR-04: nada de direcciones del anfitrión."""
    destinos = re.findall(r"proxy_pass\s+(\S+);", _texto(NGINX))
    assert destinos
    assert all(destino.startswith("http://app:") for destino in destinos)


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
#: una persona (LOPDP); la ruta y la consulta llevan el enlace de un solo uso de
#: ``/cuenta/verificar`` y los nombres de las variables de ``/api/v1/datasets/{id}/variables``.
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
