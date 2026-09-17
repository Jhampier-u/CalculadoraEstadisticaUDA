#!/bin/sh
# Vigilante de los contenedores sin Python: MongoDB y el proxy (RNF-FIA-02, E-28).
#
# RNF-FIA-02: «Cada servicio deberá exponer una comprobación de estado que verifique también sus
# dependencias, y reiniciarse automáticamente ante un fallo persistente.» Con docker compose, la
# política restart solo actúa cuando el proceso principal del contenedor termina: un contenedor
# unhealthy sigue en marcha indefinidamente. Este guion es la comprobación de estado del
# contenedor y, además, su vigilante. Es la versión en shell de scripts/vigilante.py, con la misma
# lógica, para las imágenes que no tienen Python:
#
#   1. ejecuta la comprobación que recibe, con un límite de tiempo menor que el de Docker: una
#      comprobación que Docker corta no llega a anotar su fallo, y un servicio colgado, que es el
#      que más lo necesita, no se reiniciaría nunca;
#   2. cuenta los fallos seguidos, sin contar los del periodo de arranque mientras no haya habido
#      ningún acierto, como hace Docker;
#   3. al llegar a --reiniciar-tras fallos, y solo en producción (Tabla 26), termina el proceso
#      principal: SIGTERM al proceso 1, el init del contenedor, que la reenvía; y la política
#      restart lo vuelve a arrancar. Si en la comprobación siguiente sigue fallando, mata con
#      SIGKILL a todos los demás procesos, y el init termina con ellos.
#
# Docker marca el contenedor unhealthy tras «retries» fallos, y el vigilante se configura con uno
# más: el estado enfermo se ve en docker compose ps antes del reinicio.
#
# La cuenta se guarda junto al arranque del proceso 1, que cambia en cada reinicio: el sistema de
# archivos del contenedor sobrevive al reinicio, y la cuenta de antes no debe contar después.
#
# Uso, desde la comprobación de estado de docker-compose.yml:
#
#   sh /ce-uda/vigilante.sh --reiniciar-tras 4 --gracia 30 --limite 8 -- orden de la comprobación
#
# Sale con 0 si la comprobación es correcta y con 1 si no. Funciona con el sh de BusyBox (Nginx) y
# con dash (MongoDB): tests/integration/test_vigilante_en_contenedor.py lo prueba con los dos.
set -u

uso() {
  echo "uso: vigilante.sh --reiniciar-tras FALLOS --gracia SEGUNDOS --limite SEGUNDOS -- ORDEN" >&2
  exit 2
}

# Un entero sin signo, o se sale diciendo cómo se usa.
entero() {
  case "$1" in
    '' | *[!0-9]*) uso ;;
  esac
}

umbral=""
gracia=""
limite=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --reiniciar-tras | --gracia | --limite)
      [ "$#" -ge 2 ] || uso
      case "$1" in
        --reiniciar-tras) umbral=$2 ;;
        --gracia) gracia=$2 ;;
        --limite) limite=$2 ;;
      esac
      shift 2
      ;;
    --)
      shift
      break
      ;;
    *) uso ;;
  esac
done
entero "$umbral"
entero "$gracia"
entero "$limite"
[ "$#" -gt 0 ] || uso

estado=${TMPDIR:-/tmp}/ce-vigilante.estado

# El arranque del proceso 1, en tics desde el arranque del sistema: el campo 22 de /proc/1/stat,
# contado desde el último paréntesis, porque el segundo campo, el nombre, puede llevar espacios.
inicio=$(sed -e 's/^.*) //' /proc/1/stat | cut -d ' ' -f 20)
tics=$(getconf CLK_TCK 2>/dev/null) || tics=100
read -r sistema _ </proc/uptime
vida=$((${sistema%.*} - inicio / tics))

fallos=0
sano=0
senal=0
if [ -r "$estado" ]; then
  read -r e_inicio e_fallos e_sano e_senal <"$estado" || true
  if [ "${e_inicio:-}" = "$inicio" ]; then
    for valor in "${e_fallos:-}" "${e_sano:-}" "${e_senal:-}"; do
      case "$valor" in
        '' | *[!0-9]*) e_fallos=0 e_sano=0 e_senal=0 ;;
      esac
    done
    fallos=$e_fallos
    sano=$e_sano
    senal=$e_senal
  fi
fi

if timeout "$limite" "$@"; then
  resultado=0
  fallos=0
  sano=1
  senal=0
else
  resultado=1
  if [ "$sano" -eq 1 ] || [ "$vida" -ge "$gracia" ]; then
    fallos=$((fallos + 1))
  fi
fi

accion=""
if [ "$resultado" -ne 0 ] && [ "${CE_ENTORNO:-}" = produccion ] && [ "$fallos" -ge "$umbral" ]; then
  if [ "$senal" -eq 0 ]; then
    accion=TERM
    senal=1
  else
    accion=KILL
  fi
fi

# La cuenta, en un temporal que se pone en su sitio: nadie la lee nunca a medias.
printf '%s %s %s %s\n' "$inicio" "$fallos" "$sano" "$senal" >"$estado.$$" && mv -f "$estado.$$" "$estado"

if [ -n "$accion" ]; then
  # Lo que escribe una comprobación solo se ve con docker inspect; el reinicio tiene que verse en
  # docker compose logs, que es la salida del proceso 1.
  aviso="vigilante: $fallos fallos seguidos de la comprobación de estado; SIG$accion para que Docker reinicie el contenedor"
  if ! { printf '%s\n' "$aviso" >>/proc/1/fd/1; } 2>/dev/null; then
    printf '%s\n' "$aviso" >&2
  fi
  if [ "$accion" = TERM ]; then
    kill -TERM 1
  else
    kill -KILL -1
  fi
fi

exit "$resultado"
