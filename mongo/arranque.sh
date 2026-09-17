#!/bin/bash
# Arranque de MongoDB con autenticación (RNF-BDD-05, E-28).
#
# La revisión E-28 encontró la base sin autenticación: mongod --bind_ip_all, sin --auth, y fijar
# CE_MONGO_USUARIO y CE_MONGO_CLAVE no creaba ningún usuario. Este arranque va delante del de la
# imagen oficial de MongoDB y hace tres cosas:
#
#   1. La contraseña de la aplicación sale del entorno si llega en CE_MONGO_CLAVE. Si no, se genera
#      al azar la primera vez y se guarda en el volumen de CE_DIRECTORIO_CLAVE_MONGO, del que la
#      leen la aplicación y el servicio de copias. Así el despliegue sigue siendo un solo comando y
#      sin .env (RNF-POR-01), y la contraseña no está en el código, en la imagen ni en compose.
#
#   2. Crea el usuario de la aplicación, o lo pone al día, en cada arranque. Lo hace con un mongod
#      provisional sin autenticación que solo escucha en el bucle local del contenedor y en otro
#      puerto, y que se apaga antes de arrancar el de verdad: es lo que hace la imagen oficial en
#      su primer arranque. Por eso funciona igual con un volumen nuevo, con uno creado antes sin
#      autenticación y tras cambiar la contraseña del entorno.
#
#   3. Pasa a la orden de la imagen oficial, que tiene que llevar --auth: sin ella no arranca.
#
# El usuario tiene el papel readWriteAnyDatabase: lee y escribe las bases de la aplicación, también
# la base nueva en la que se restaura una copia (RNF-BDD-04), y no puede administrar usuarios ni el
# servidor. La instancia no guarda más que esta aplicación.
set -Eeuo pipefail

DIRECTORIO=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
readonly DIRECTORIO
# shellcheck source=mongo/clave.sh
. "$DIRECTORIO/clave.sh"

readonly DATOS=/data/db
readonly PUERTO_PROVISIONAL=27018
readonly REGISTRO_PROVISIONAL=/tmp/ce-mongod-provisional.log
readonly PID_PROVISIONAL=/tmp/ce-mongod-provisional.pid

aviso() {
  printf 'arranque de mongo: %s\n' "$*" >&2
}

falla() {
  aviso "$*"
  exit 1
}

[ "$(id -u)" = 0 ] || falla "tiene que arrancar como root, como la imagen oficial, para preparar los datos"

[ -n "${CE_MONGO_USUARIO:-}" ] ||
  falla "falta CE_MONGO_USUARIO: sin usuario, la base quedaría sin autenticación (RNF-BDD-05)"

case " $* " in
  *" --auth "*) ;;
  *) falla "la orden no lleva --auth: MongoDB admitiría a cualquiera que llegue a su puerto (RNF-BDD-05)" ;;
esac

# ── 1. la contraseña ──
if [ -n "${CE_MONGO_CLAVE:-}" ]; then
  clave=$CE_MONGO_CLAVE
else
  clave=$(clave_guardada)
  if [ -z "$clave" ]; then
    archivo=$(archivo_de_la_clave)
    clave=$(openssl rand -base64 48 | tr -d '\n=+/')
    # Legible por todos: la leen la aplicación y las copias, con otro usuario y desde un montaje de
    # solo lectura. Ningún otro contenedor monta este volumen.
    (umask 022 && printf 'CE_MONGO_CLAVE=%s\n' "$clave" >"$archivo.nuevo")
    mv -f "$archivo.nuevo" "$archivo"
    aviso "generada al azar la contraseña de la aplicación, guardada en $archivo"
  fi
fi
export CE_MONGO_USUARIO
export CE_MONGO_CLAVE=$clave

# ── 2. el usuario, con un mongod provisional ──
# Los datos, del usuario mongodb, como los deja la imagen oficial antes de arrancar.
find -L "$DATOS" \! -user mongodb -exec chown mongodb '{}' +

apaga_el_provisional() {
  gosu mongodb mongod --dbpath "$DATOS" --shutdown >/dev/null 2>&1 || true
}

rm -f "$PID_PROVISIONAL"
if ! gosu mongodb mongod --dbpath "$DATOS" --bind_ip 127.0.0.1 --port "$PUERTO_PROVISIONAL" \
  --fork --logpath "$REGISTRO_PROVISIONAL" --pidfilepath "$PID_PROVISIONAL" >/dev/null; then
  cat "$REGISTRO_PROVISIONAL" >&2 || true
  falla "el mongod provisional con el que se prepara el usuario no arranca"
fi

listo=0
for _ in $(seq 60); do
  if mongosh --quiet --host 127.0.0.1 --port "$PUERTO_PROVISIONAL" --eval 'quit(0)' >/dev/null 2>&1; then
    listo=1
    break
  fi
  sleep 1
done
if [ "$listo" != 1 ]; then
  apaga_el_provisional
  falla "el mongod provisional no acepta conexiones"
fi

# La contraseña llega a mongosh por el entorno, nunca en sus argumentos, que se ven con ps.
if ! resultado=$(mongosh --quiet --host 127.0.0.1 --port "$PUERTO_PROVISIONAL" admin --eval '
  const usuario = process.env.CE_MONGO_USUARIO;
  const clave = process.env.CE_MONGO_CLAVE;
  const papeles = [{ role: "readWriteAnyDatabase", db: "admin" }];
  const mecanismos = ["SCRAM-SHA-256"];
  if (db.getUser(usuario) === null) {
    db.createUser({ user: usuario, pwd: clave, roles: papeles, mechanisms: mecanismos });
    print("creado el usuario de la aplicación: " + usuario);
  } else {
    db.updateUser(usuario, { pwd: clave, roles: papeles, mechanisms: mecanismos });
    print("al día el usuario de la aplicación: " + usuario);
  }
' 2>&1); then
  apaga_el_provisional
  falla "no se ha podido preparar el usuario de la aplicación: $resultado"
fi
aviso "$resultado"

gosu mongodb mongod --dbpath "$DATOS" --shutdown >/dev/null ||
  falla "el mongod provisional no se apaga"

# ── 3. la orden de la imagen oficial, con --auth ──
# mongod no necesita la contraseña de la aplicación: no se le deja en el entorno.
unset CE_MONGO_CLAVE
exec /usr/local/bin/docker-entrypoint.sh "$@"
