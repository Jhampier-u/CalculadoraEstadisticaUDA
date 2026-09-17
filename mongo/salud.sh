#!/bin/bash
# Comprobación de estado de MongoDB (RNF-FIA-02, E-28).
#
# Responder a ping no basta: MongoDB lo contesta sin credenciales, con la autenticación activada o
# sin ella. Esta comprobación entra con el usuario de la aplicación y lista las colecciones de su
# base, que exige poder leerla. Si el arranque no pudo preparar el usuario, o la contraseña no es la
# que tiene la base, falla, y el vigilante (scripts/vigilante.sh) la cuenta.
#
# La contraseña llega a mongosh por el entorno, nunca en sus argumentos, que se ven con ps.
set -Eeuo pipefail

DIRECTORIO=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
readonly DIRECTORIO
# shellcheck source=mongo/clave.sh
. "$DIRECTORIO/clave.sh"

: "${CE_MONGO_USUARIO:?falta CE_MONGO_USUARIO}"
: "${CE_MONGO_BD:?falta CE_MONGO_BD}"
if [ -z "${CE_MONGO_CLAVE:-}" ]; then
  CE_MONGO_CLAVE=$(clave_guardada)
fi
if [ -z "$CE_MONGO_CLAVE" ]; then
  echo "no hay contraseña de la aplicación: ni en CE_MONGO_CLAVE ni guardada por el arranque"
  exit 1
fi
export CE_MONGO_USUARIO CE_MONGO_BD CE_MONGO_CLAVE

exec mongosh --quiet --nodb --eval '
  const conexion = connect(
    "mongodb://127.0.0.1:27017/admin?serverSelectionTimeoutMS=3000&connectTimeoutMS=3000"
  );
  conexion.auth(process.env.CE_MONGO_USUARIO, process.env.CE_MONGO_CLAVE);
  const respuesta = conexion.getSiblingDB(process.env.CE_MONGO_BD).runCommand({
    listCollections: 1,
    nameOnly: true,
    filter: { name: "comprobacion_de_estado" },
  });
  if (respuesta.ok !== 1) {
    print("MongoDB no deja a la aplicación listar las colecciones de su base");
    quit(1);
  }
  print("MongoDB responde y admite a la aplicación en su base");
'
