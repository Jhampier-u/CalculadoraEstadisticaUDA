#!/bin/sh
# Arranque de los contenedores de la Calculadora Estadística UDA (E-26, RNF-POR-01).
#
# Prepara lo que un despliegue nuevo necesita y que no puede venir escrito en el repositorio,
# y después ejecuta la orden que se le haya dado. Es lo que permite que una máquina limpia
# quede operativa con un solo comando, sin crear antes ningún archivo:
#
#   - los secretos que falten, generados al azar y guardados en el volumen de estado. Nunca
#     en la imagen ni en el repositorio (RNF-BDD-05, RNF-POR-02). Si llegan del entorno, que
#     es lo que hará la Universidad, no se genera ninguno y este archivo no se escribe;
#   - la contraseña de MongoDB, que no se genera aquí: la genera el arranque de la base
#     (mongo/arranque.sh), que es quien primero la necesita, y aquí solo se lee de su volumen si
#     no llega del entorno (E-28);
#   - un certificado propio, para que el proxy hable TLS desde el primer arranque
#     (RF-COM-01). Solo se crea si no hay ninguno: montar el certificado de la Universidad
#     sobre el volumen lo sustituye sin tocar nada más.
#
# Ninguna de estas cosas se hace por su cuenta: cada una necesita que el servicio diga en qué
# directorio tiene montado su volumen, con CE_DIRECTORIO_ESTADO, CE_DIRECTORIO_CLAVE_MONGO y
# CE_DIRECTORIO_TLS. Un contenedor que no los declare no escribe secretos ni genera claves que no
# va a usar.
#
# La orden «aplicacion», la de la imagen, arranca la aplicación con la dirección, el puerto y el
# entorno de CE_HOST, CE_PUERTO y CE_ENTORNO (RNF-POR-02, E-28). Lo que distingue a los entornos
# de la Tabla 26 lo decide esa variable: en desarrollo, la recarga automática al cambiar el código.
# Cualquier otra orden, como la del servicio de copias, se ejecuta tal cual.
set -eu

ESTADO=${CE_DIRECTORIO_ESTADO:-}
TLS=${CE_DIRECTORIO_TLS:-}
CLAVE_MONGO=${CE_DIRECTORIO_CLAVE_MONGO:-}
SECRETOS="$ESTADO/secretos.env"

# Un secreto ya guardado, o uno nuevo al azar si todavía no lo hay. 48 bytes en base64 dan
# de sobra los 32 caracteres que exige la configuración aun quitando los símbolos.
secreto() {
  valor=""
  if [ -f "$SECRETOS" ]; then
    valor=$(sed -n "s/^$1=//p" "$SECRETOS" | head -n 1)
  fi
  if [ -z "$valor" ]; then
    valor=$(openssl rand -base64 48 | tr -d '\n=+/')
    printf '%s=%s\n' "$1" "$valor" >>"$SECRETOS"
    echo "arranque: generado $1 en $SECRETOS" >&2
  fi
  printf '%s' "$valor"
}

if [ -n "$ESTADO" ] && [ -d "$ESTADO" ] && [ -w "$ESTADO" ]; then
  umask 077
  : "${CE_CLAVE_SESION:=$(secreto CE_CLAVE_SESION)}"
  : "${CE_CLAVE_ADMIN:=$(secreto CE_CLAVE_ADMIN)}"
  : "${CE_CLAVE_COPIAS:=$(secreto CE_CLAVE_COPIAS)}"
  export CE_CLAVE_SESION CE_CLAVE_ADMIN CE_CLAVE_COPIAS
fi

if [ -z "${CE_MONGO_CLAVE:-}" ] && [ -n "$CLAVE_MONGO" ] && [ -r "$CLAVE_MONGO/clave.env" ]; then
  CE_MONGO_CLAVE=$(sed -n '/^CE_MONGO_CLAVE=/{s///p;q;}' "$CLAVE_MONGO/clave.env")
  export CE_MONGO_CLAVE
fi

if [ -n "$TLS" ] && [ -d "$TLS" ] && [ -w "$TLS" ] && [ ! -f "$TLS/certificado.pem" ]; then
  nombre=${CE_SERVIDOR_NOMBRE:-localhost}
  echo "arranque: sin certificado en $TLS; se genera uno propio para $nombre" >&2
  echo "arranque: para producción, monte sobre $TLS el certificado de la Universidad" >&2
  umask 077
  openssl req -x509 -newkey rsa:2048 -noenc -days 365 \
    -subj "/C=EC/O=Universidad del Azuay/CN=$nombre" \
    -addext "subjectAltName=DNS:$nombre,DNS:localhost,IP:127.0.0.1" \
    -keyout "$TLS/clave.pem" -out "$TLS/certificado.pem" >/dev/null 2>&1
  chmod 644 "$TLS/certificado.pem"
fi

if [ "${1:-}" = aplicacion ]; then
  shift
  : "${CE_HOST:?falta CE_HOST: la dirección en la que escucha la aplicación}"
  : "${CE_PUERTO:?falta CE_PUERTO: el puerto en el que escucha la aplicación}"
  : "${CE_ENTORNO:?falta CE_ENTORNO: desarrollo, pruebas o produccion}"
  set -- uvicorn app.main:create_app --factory --host "$CE_HOST" --port "$CE_PUERTO" --no-server-header "$@"
  if [ "$CE_ENTORNO" = desarrollo ]; then
    set -- "$@" --reload --reload-dir app --reload-dir core
  fi
fi

exec "$@"
