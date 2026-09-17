# shellcheck shell=bash
# Dónde está la contraseña de la aplicación en MongoDB (RNF-BDD-05, E-28).
#
# La comparten el arranque de la base (mongo/arranque.sh), que la genera si hace falta, y su
# comprobación de estado (mongo/salud.sh), que solo la lee. La contraseña sale del entorno si llega
# en CE_MONGO_CLAVE; si no, la genera el arranque al azar la primera vez y la guarda en el volumen
# montado en CE_DIRECTORIO_CLAVE_MONGO, del que también la leen la aplicación y el servicio de
# copias (scripts/entrada.sh). Nunca está en el código, ni en la imagen, ni en compose.

# El archivo con la contraseña guardada.
archivo_de_la_clave() {
  printf '%s/clave.env' "${CE_DIRECTORIO_CLAVE_MONGO:?falta CE_DIRECTORIO_CLAVE_MONGO: el directorio donde se guarda la contraseña de la base}"
}

# La contraseña guardada, o nada si todavía no se ha guardado ninguna.
clave_guardada() {
  local archivo
  archivo=$(archivo_de_la_clave)
  if [ -r "$archivo" ]; then
    sed -n '/^CE_MONGO_CLAVE=/{s///p;q;}' "$archivo"
  fi
}
