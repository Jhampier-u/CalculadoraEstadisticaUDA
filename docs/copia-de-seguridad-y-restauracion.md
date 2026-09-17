# Procedimiento de copia de seguridad y restauración

Calculadora Estadística UDA · motor 1.1.0 · ERS v1.5, apartado 4.8, RNF-BDD-04 y RNF-PRI-07

Este procedimiento es para quien opera el despliegue. Dice qué se copia, cómo se protege la copia,
cómo se programan las copias diarias y **cómo se recupera el servicio a partir de una copia**. La
constancia de una restauración efectiva está en
[`informes/prueba-restauracion.md`](../informes/prueba-restauracion.md).

> En Git Bash de Windows, anteponga `MSYS_NO_PATHCONV=1` a las órdenes con rutas del contenedor
> (`/copias/…`, `/estado/…`), o Git Bash las convierte en rutas de Windows.

Todo lo hace una sola herramienta, [`scripts/copia_seguridad.py`](../scripts/copia_seguridad.py), con
cuatro órdenes:

| Orden | Qué hace | Toca la base |
|---|---|---|
| `respaldar --archivo RUTA` | Copia cifrada de la base de `CE_MONGO_BD` | Solo la lee |
| `verificar --archivo RUTA` | Comprueba que una copia está íntegra y que la contraseña es la suya | No |
| `restaurar --archivo RUTA --base NOMBRE` | Restaura la copia en una base **vacía**, que se nombra siempre de forma explícita | Escribe solo en `NOMBRE` |
| `programar` | Una copia cada día a la hora configurada y el borrado de las caducadas: lo que ejecuta el servicio `copias` | Solo la lee |

La herramienta usa las mismas variables de entorno que la aplicación: las credenciales nunca van en la
línea de órdenes. Sale con 0 si todo va bien, con 1 si la copia o la restauración no se han podido
hacer (con el motivo) y con 2 si la orden está mal escrita.

## 1. Qué se copia

**Lo que la base guarda sin fecha de caducidad, y nada más** (RNF-PRI-07). El trabajo sin guardar vive
24 horas en la base, y no puede sobrevivir días en una copia.

| Colección | Qué se copia | Qué no |
|---|---|---|
| `usuarios` | Las cuentas institucionales | — |
| `analisis` | Los análisis guardados con un nombre, con su instantánea | Los análisis sin guardar, de las sesiones anónimas o de las cuentas |
| `conjuntos_datos` | La copia de los datos de cada análisis guardado | Los conjuntos de trabajo de la rejilla |
| `catalogo_estadisticos` | El catálogo, con las ediciones del administrador | — |
| `contenido_tutorial` | El recorrido y el glosario, con sus ediciones | — |
| `auditoria` | El registro de cambios de contenido | — |

La copia es un ZIP con un `manifiesto.json` (base de origen, fecha y, por colección, el número de
documentos, la huella SHA-256 y los índices, incluido el TTL) y un archivo BSON por colección, con los
documentos tal como los guarda MongoDB, byte a byte. Se hace con la propia imagen de la aplicación, sin
herramientas de MongoDB.

**No van en la copia**:

- **las claves**, que son variables de entorno o viven en el volumen `ce-estado`;
- **la lista de administradores**, `CE_ADMIN_CORREO`, que también es una variable de entorno;
- **el certificado**, que está en `ce-tls`.

## 2. Cómo se protege

- **Cifrada siempre.** Sin `CE_CLAVE_COPIAS`, `respaldar` no escribe nada: antes que una copia en
  claro, ninguna copia. El archivo lleva:
  - una cabecera propia, `CE-UDA-COPIA-CIFRADA/1`;
  - una sal aleatoria;
  - el contenido cifrado con `openssl enc -aes-256-cbc -pbkdf2` (600 000 iteraciones);
  - un sello HMAC-SHA256 que se comprueba **antes** de descifrar. Un archivo manipulado o una
    contraseña equivocada se rechazan siempre.
- **La contraseña no viaja en la línea de órdenes** ni aparece en la lista de procesos del servidor.
- **La misma política de conservación que los datos vivos.** El servicio `copias` borra las copias
  con más de `CE_COPIAS_DIAS` días, y solo borra archivos cuyo nombre ha escrito él mismo
  (`ce_uda-AAAAMMDD-HHMM.zip.cifrada`).
- **Restaurar nunca pisa datos.** La restauración se niega a escribir en una base que tenga alguna
  colección.

> **Guarde `CE_CLAVE_COPIAS` fuera del servidor**, en el gestor de contraseñas de quien opera el
> servicio. Sin ella, una copia no sirve para nada: es lo que se quiere de una copia que salga de la
> Universidad, pero también lo que la pierde si el servidor desaparece con la única clave.

Si la clave no se fijó en el `.env`, la generó el primer arranque en el volumen `ce-estado`. Para
leerla y guardarla fuera:

```bash
docker compose --profile copias run --rm --no-deps copias sed -n "s/^CE_CLAVE_COPIAS=//p" /estado/secretos.env
```

Lo mejor es fijarla en el `.env` desde el principio (ver el
[manual de instalación y despliegue](manual-instalacion-y-despliegue.md#3-variables-de-entorno)).

## 3. Copias automáticas

El servicio `copias` está en el perfil `copias` del `docker-compose.yml` y se arranca con él:

```bash
docker compose --profile copias up -d
```

| Variable | Por defecto | Qué es |
|---|---|---|
| `CE_CLAVE_COPIAS` | generada en `ce-estado` | La contraseña de las copias |
| `CE_COPIAS_HORA` | `3` | La hora **UTC** de la copia diaria: las 22:00 en Ecuador |
| `CE_COPIAS_DIAS` | `7` | Los días que se conserva una copia |
| `CE_COPIAS_DIRECTORIO` | `/copias` | Dónde las deja, en el volumen `ce-copias` |

Lo que hace se ve en su registro:

```bash
docker compose logs copias
```

Con líneas como estas (las cifras son de ejemplo):

```text
Copias programadas: cada día a las 03:00 UTC en /copias, cifradas y conservadas 7 días.
Siguiente copia: 2026-09-17 03:00 UTC.
Copia hecha en /copias/ce_uda-20260917-0300.zip.cifrada: 6 colecciones, 108 documentos.
Copia caducada borrada: ce_uda-20260910-0300.zip.cifrada.
```

**Mientras espera, da señales de vida** (RNF-FIA-02). Cada 30 segundos comprueba que MongoDB le
responde y deja un latido, que lee la comprobación de estado del servicio. Si deja de latir, o si
MongoDB no le responde de forma persistente, el servicio se marca enfermo y se reinicia.

**Las copias viven en el volumen `ce-copias`, en el mismo servidor**, y eso no basta para recuperarse
de la pérdida del servidor. Llévelas también a otro sitio con los medios de la Universidad. Van
cifradas, así que pueden salir sin exponer nada. Para sacar una:

```bash
docker compose cp copias:/copias/ce_uda-20260917-0300.zip.cifrada .
```

(`docker compose cp` necesita que el contenedor `copias` exista.)

## 4. Copia manual

Antes de una actualización, de un `down --volumes` o de cualquier operación delicada:

```bash
docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py respaldar --archivo /copias/antes-de-actualizar.zip.cifrada
```

Fuera de los contenedores, con las variables del despliegue en el entorno, es la misma orden:

```bash
python scripts/copia_seguridad.py respaldar --archivo copias/ce_uda.zip.cifrada
```

Una copia manual no lleva el nombre que escribe el servicio `copias`, así que ese servicio no la
borra: la borra quien la hizo, cuando deje de hacer falta.

## 5. Comprobar una copia

Sin tocar ninguna base, y con la contraseña con la que se hizo:

```bash
docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py verificar --archivo /copias/ce_uda-20260917-0300.zip.cifrada
```

Si está bien, responde con una línea como esta:

```text
Copia cifrada íntegra: 6 colecciones, 108 documentos de la base «ce_uda».
```

Conviene comprobar de vez en cuando la copia más reciente, y siempre antes de restaurarla.

## 6. Restaurar

La restauración **nunca escribe en la base en uso**. Se restaura en una base nueva y vacía, se
comprueba y se apunta la aplicación a ella. La base anterior queda intacta por si hiciera falta volver.

1. **Elija la copia**, la más reciente que esté sana:

   ```bash
   docker compose --profile copias run --rm --no-deps copias ls -l /copias
   ```

2. **Compruébela** (apartado 5). Si dice que se ha manipulado o que la contraseña no es la suya, pruebe
   con la anterior.
3. **Asegúrese de que MongoDB está en marcha:**

   ```bash
   docker compose up -d mongo
   ```

4. **Restáurela en una base nueva**, con un nombre que diga de cuándo es:

   ```bash
   docker compose --profile copias run --rm --no-deps copias python scripts/copia_seguridad.py restaurar --archivo /copias/ce_uda-20260917-0300.zip.cifrada --base ce_uda_20260917
   ```

   Si todo va bien, termina con:

   ```text
   Restaurada en «ce_uda_20260917», con la integridad comprobada: 6 colecciones, 108 documentos.
   ```

   Antes de escribir nada, la herramienta comprueba la copia entera. Al terminar, comprueba que la base
   restaurada tiene los mismos documentos, byte a byte, y los mismos índices. El TTL de la caducidad se
   crea el último, para que no borre nada mientras se comprueba. El usuario de la aplicación en MongoDB
   tiene el papel `readWriteAnyDatabase`, que le permite escribir en la base nueva.
5. **Apunte la aplicación a la base restaurada y cambie la clave de sesión.** En el `.env`:

   ```bash
   CE_MONGO_BD=ce_uda_20260917
   CE_CLAVE_SESION=…
   ```

   La clave nueva se genera con `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Cambiarla cierra todas las sesiones, y es necesario: el cierre de sesiones se guarda en la base, y
   restaurar una copia anterior lo deshace. Sin cambiar la clave, una sesión que se cerró después de la
   copia, o la de una cuenta borrada después, volvería a valer hasta que caducara (30 días una cuenta,
   8 horas la administración). Con la clave nueva, cada persona vuelve a entrar con un enlace y
   encuentra lo suyo. Después:

   ```bash
   docker compose --profile copias up -d
   ```

   Compose vuelve a crear la aplicación y el servicio de copias con la base y la clave nuevas.
6. **Compruebe el servicio:**
   - `python scripts/comprobar_despliegue.py` responde con todo correcto;
   - la pantalla carga, y una cuenta que tenía análisis guardados los ve en «Mi cuenta» y los abre;
   - el registro de cambios de la administración muestra lo de antes.
7. **Conserve la base anterior** hasta estar seguro; borrarla después es tarea de quien administra
   MongoDB.

### Lo que hay que saber al restaurar

- **Se pierde lo posterior a la copia**: lo guardado, las cuentas nuevas y las ediciones de contenido
  desde entonces. Lo que no estaba guardado no se recupera nunca, porque no se copia.
- **Vuelve lo que se borró después de la copia.** Una cuenta que alguien haya borrado después aparece
  de nuevo, porque la aplicación no guarda quién se ha ido. Por eso una copia se restaura solo para
  recuperarse de un desastre, y de las más recientes. Si hubo borrados de cuentas desde la copia,
  quien opera el servicio debe repetirlos: la persona tiene derecho a que sus datos no vuelvan (LOPDP).
- **Las sesiones se cierran al restaurar**, con la clave de sesión nueva del paso 5. Las cuentas no
  dependen de la clave: cada persona vuelve a entrar con un enlace nuevo y encuentra lo suyo, que es
  lo que hizo la prueba de restauración.
- **La administración** depende de `CE_ADMIN_CORREO` y `CE_CLAVE_ADMIN`, que no están en la copia.

## 7. Si algo va mal

| Mensaje | Qué pasa y qué hacer |
|---|---|
| `Error: sin CE_CLAVE_COPIAS no se escribe ninguna copia: RNF-PRI-07 exige que se almacenen cifradas` | Falta la contraseña. Fíjela en el `.env`, o ejecute la orden dentro del contenedor, que la lee de `ce-estado` |
| `Error: la copia está cifrada y CE_CLAVE_COPIAS está vacía` | Igual, al comprobar o restaurar |
| `Error: <archivo> se ha manipulado o la contraseña no es la suya` | La contraseña no es la de esa copia, o el archivo está dañado. Pruebe la contraseña correcta; si persiste, use otra copia |
| `Error: El archivo no es una copia de seguridad legible.` | No es una copia de esta aplicación, o está truncada |
| `Error: La copia de «<colección>» está dañada: no coincide con su manifiesto.` | El contenido no es el que se copió. Use otra copia |
| `Error: La base «<nombre>» no está vacía: tiene N colecciones. Se restaura siempre en una base vacía.` | Elija otro nombre de base. Nunca se restaura encima de datos |
| `Error: La colección «<colección>» restaurada no coincide con la copia.` o `Los índices de «<colección>» restaurados no son los de la copia.` | La restauración no se completó bien. No apunte la aplicación a esa base; repita en otra base nueva |
| `Error: no hay openssl con el que cifrar la copia` | Fuera de los contenedores, instale OpenSSL (Git para Windows lo trae) |
| El servicio `copias` aparece `unhealthy` | No late o MongoDB no le responde: `docker compose logs copias` y la [sección 7 del manual de despliegue](manual-instalacion-y-despliegue.md#7-comprobación-y-vigilancia) |

## 8. Constancia

- **Prueba de restauración efectiva, el 16 de septiembre de 2026:** una base en uso, llenada por las
  rutas de la propia aplicación, copiada, comprobada y restaurada con esta herramienta, comparada
  documento a documento, y la aplicación abriendo sobre la base restaurada el análisis guardado de una
  docente con los valores del Anexo B.1. Salida literal en
  [`informes/prueba-restauracion.md`](../informes/prueba-restauracion.md).
- **Pruebas automáticas:**
  - `tests/unit/test_copias.py`: cifrado, sello, contraseña equivocada, archivo manipulado, nombres y
    conservación;
  - `tests/unit/test_programador_de_copias.py`: el latido y la espera;
  - `tests/integration/test_copia_seguridad.py`: copiar y restaurar en una base vacía con la integridad
    comprobada, y ninguna copia sin contraseña.
- **Dentro de los contenedores, el 16 de septiembre de 2026,** sobre la imagen 1.0.0 construida sin
  caché. Se ejecutaron las órdenes de los apartados 2 a 6:
  - el servicio `copias`, sano y programado;
  - la clave generada en `ce-estado`;
  - copia manual, comprobación, lista y restauración en una base nueva;
  - la negativa a restaurar sobre datos;
  - la copia sacada con `docker compose cp`, que sin la contraseña no es un ZIP legible;
  - la recuperación del paso 5, con `CE_MONGO_BD` y una clave de sesión nueva en el `.env`, y la
    comprobación del paso 6.

  La salida está en [`informes/despliegue-limpio.md`](../informes/despliegue-limpio.md).
