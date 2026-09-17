# syntax=docker/dockerfile:1
#
# Imagen de la Calculadora Estadística UDA (E-26, RNF-POR-03).
#
# Dos etapas. La primera instala las dependencias en un entorno virtual; la segunda se queda
# solo con ese entorno. En la imagen final no hay compiladores, ni caché de pip, ni ruff, ni
# mypy, ni pytest, ni las pruebas: lo que no está no se puede usar contra nadie.
#
# Una sola imagen sirve a los tres entornos de la Tabla 26 y a los dos servicios que la usan,
# la aplicación y las copias programadas. Entre los entornos solo cambia la configuración, por
# variables de entorno (apartado 6.4); entre los dos servicios, la orden. La imagen, nunca.
#
#   docker build -t ce-uda:1.1.0 .

FROM python:3.12.14-slim-trixie AS construccion

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PATH="/opt/entorno/bin:${PATH}"

WORKDIR /origen
RUN python -m venv /opt/entorno

COPY pyproject.toml README.md ./
COPY core/ core/
COPY app/ app/
RUN pip install ".[app]"


FROM python:3.12.14-slim-trixie AS final

# chromium lo necesita Kaleido para dibujar las imágenes de los gráficos (E-21) y openssl
# cifra las copias de seguridad (RNF-PRI-07) y genera los secretos y el certificado del
# primer arranque. Los dos son parte del funcionamiento, no del desarrollo.
#
# El Chromium de Debian trae las claves de API que Google asignó a Debian y activa las
# extensiones remotas; con las dos cosas, al arrancar abría conexiones a servidores de Google
# (E-27, RNF-PRI-05). Se borran, y scripts/chromium-sin-red le quita la red de fondo.
RUN apt-get update \
 && apt-get install --no-install-recommends --yes chromium openssl \
 && rm -rf /var/lib/apt/lists/* \
 && rm /etc/chromium.d/apikeys /etc/chromium.d/extensions
COPY scripts/chromium-sin-red /etc/chromium.d/calculadora

# Kaleido arranca Chromium con scripts/chromium, que le quita la red entera (E-27).
# MALLOC_ARENA_MAX: cada hilo que reserva memoria abría en glibc su propia arena, que no devuelve
# al sistema lo que libera; con el grupo de hilos del cálculo, el proceso seguía ocupando 455 MB
# en reposo tras la medida de rendimiento, memoria que en la Tabla 25 le falta a Chromium.
ENV PATH="/opt/entorno/bin:${PATH}" \
    BROWSER_PATH=/aplicacion/scripts/chromium \
    MALLOC_ARENA_MAX=2 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Sin privilegios: un proceso comprometido no es root del contenedor (RNF-SEG-01, ASVS 4.0).
# Los tres directorios que se montan como volúmenes se crean aquí con su dueño, porque
# Docker hereda de la imagen el propietario del volumen que crea vacío.
RUN groupadd --system calculadora \
 && useradd --system --gid calculadora --home-dir /aplicacion --no-log-init calculadora \
 && mkdir -p /aplicacion /estado /tls /copias \
 && chown calculadora:calculadora /aplicacion /estado /tls /copias

COPY --from=construccion /opt/entorno /opt/entorno
# De scripts/, solo lo que se ejecuta en producción (RNF-POR-03): el arranque, el vigilante de la
# comprobación de estado, las copias programadas, que lo importan, y el lanzador de Chromium. Lo
# demás es de la máquina de desarrollo o de la integración continua, como el análisis de
# vulnerabilidades, y no se copia aunque llegue al contexto.
COPY --chown=calculadora:calculadora --chmod=0755 \
     scripts/entrada.sh scripts/vigilante.py scripts/copia_seguridad.py scripts/chromium \
     /aplicacion/scripts/

WORKDIR /aplicacion
USER calculadora
# Sin EXPOSE: el puerto no es de la imagen, sino de la configuración (CE_PUERTO, RNF-POR-02).

# RNF-FIA-02: la comprobación mira también sus dependencias, el motor de cálculo y MongoDB, en
# /api/v1/health, donde dicen CE_HOST y CE_PUERTO. Un contenedor enfermo no lo reinicia Docker por
# sí solo: la política de reinicio solo actúa cuando el proceso termina. Por eso la comprobación es
# también un vigilante (scripts/vigilante.py), que en producción termina el proceso principal
# cuando la comprobación falla una vez más después de que Docker lo haya marcado como enfermo.
HEALTHCHECK --interval=30s --timeout=10s --start-period=45s --retries=3 \
  CMD ["python", "/aplicacion/scripts/vigilante.py", "aplicacion", "--reiniciar-tras", "4", "--gracia", "45", "--limite", "8"]

# La orden es el nombre de lo que se arranca. El arranque la convierte en la de uvicorn con la
# dirección, el puerto y el entorno de CE_HOST, CE_PUERTO y CE_ENTORNO (RNF-POR-02, apartado 6.4);
# en desarrollo, con recarga automática.
ENTRYPOINT ["/aplicacion/scripts/entrada.sh"]
CMD ["aplicacion"]
