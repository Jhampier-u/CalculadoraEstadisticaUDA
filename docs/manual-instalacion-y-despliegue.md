# Manual de instalación y despliegue

Calculadora Estadística UDA · motor 1.1.0 · ERS v1.6, apartados 4.8, 6.3 y 6.4

Este manual es para quien instala y opera la aplicación en un servidor. Explica qué hace falta, cómo
se configura, y cómo se arranca, se para y se actualiza. Los detalles de cada pieza, con sus
motivos, están en el [README](../README.md#despliegue); aquí va lo que hay que hacer.

## 1. Qué se despliega

Cuatro servicios en contenedores, descritos en `docker-compose.yml`:

| Servicio | Qué hace | Puertos | Recursos (Tabla 25) |
|---|---|---|---|
| `proxy` | Nginx: HTTPS, cabeceras de seguridad, límite de subida y páginas de error en español | 443 publicado; el 80 redirige a HTTPS | 0,5 vCPU, 256 MB |
| `app` | La aplicación (FastAPI) | `CE_PUERTO`, solo en la red interna | 2 vCPU, 1 GB |
| `mongo` | La base de datos, con autenticación | 27017, solo en la red interna | 1 vCPU, 1 GB, volumen persistente |
| `copias` | Copias de seguridad cifradas diarias (perfil `copias`, opcional) | ninguno | 0,5 vCPU, 512 MB |

Solo el proxy publica puertos. `mongo` y `copias` están en una red interna sin salida.

Los datos viven en volúmenes con nombre, que sobreviven a parar, borrar y reconstruir los
contenedores: `ce-datos` (la base), `ce-clave-mongo` (la contraseña de la aplicación en MongoDB),
`ce-estado` (las claves que genera el primer arranque), `ce-tls` (el certificado) y `ce-copias` (las
copias).

## 2. Requisitos previos

- Un servidor con **Docker Engine** y el complemento **docker compose v2** (el despliegue se ha
  probado con Docker 29.5 y Compose 5.1). Nada más: ni Python, ni MongoDB, ni Nginx en el servidor.
- Los recursos de la Tabla 25: al menos **4 vCPU y 3 GB de memoria** libres para los cuatro
  servicios, más el espacio de la base y de las copias.
- Los puertos **80 y 443** libres (o los que se elijan con `CE_PUERTO_HTTP` y `CE_PUERTO_HTTPS`).
- Para el primer arranque, **acceso a internet**: la construcción de la imagen descarga la imagen base
  de Python, los paquetes de Python y el Chromium de Debian (lo usa Kaleido para dibujar los
  gráficos). Una vez construida, la aplicación no necesita salir a internet.
- Para las **cuentas** (opcionales): un servidor SMTP que acepte el envío desde el servidor. Al
  registrarse se admite cualquier dirección de correo (errata E-22 de la ERS v1.6), así que el
  servidor tiene que poder escribir también fuera de la Universidad. Sin él la aplicación funciona entera en modo anónimo, que cubre todo lo
  de prioridad A; lo que no hay es cuentas ni administración de contenidos.
- Para producción: el **nombre del servidor** en el DNS de la Universidad y su **certificado**.

## 3. Variables de entorno

Toda la configuración son variables de entorno (RNF-POR-02, apartado 6.4). En los contenedores,
`docker-compose.yml` da a cada una su valor por defecto; se cambian con un archivo `.env` al lado de
`docker-compose.yml`, que docker compose lee solo, **con lo que cambia y nada más**.

No copie `.env.example` tal cual para un servidor: es la configuración de la máquina de desarrollo
(`CE_ENTORNO=desarrollo`, MongoDB en `localhost`).

### Aplicación

| Variable | Por defecto en compose | Para qué |
|---|---|---|
| `CE_ENTORNO` | `produccion` | `desarrollo` (recarga al cambiar el código), `pruebas` o `produccion` (reinicio ante un fallo persistente) |
| `CE_HOST` | `0.0.0.0` | Dirección en la que escucha la aplicación dentro de su contenedor |
| `CE_PUERTO` | `8000` | Puerto de la aplicación; el proxy usa el mismo |
| `CE_URL_BASE` | `https://localhost` | Dirección pública, con la que se escriben los enlaces de acceso de los correos |
| `CE_NIVEL_LOG` | `INFO` | `DEBUG`, `INFO`, `WARNING` o `ERROR`. Los registros nunca llevan datos de los usuarios |
| `CE_PETICIONES_POR_MINUTO` | `120` | Límite de peticiones por dirección de origen (RF-API-05) |

### Despliegue (solo de compose)

| Variable | Por defecto | Para qué |
|---|---|---|
| `CE_SERVIDOR_NOMBRE` | `localhost` | Nombre del servidor, para Nginx y para el certificado propio |
| `CE_PUERTO_HTTP` | `80` | Puerto publicado del HTTP, que redirige a HTTPS |
| `CE_PUERTO_HTTPS` | `443` | Puerto publicado del HTTPS |

### Base de datos

| Variable | Por defecto | Para qué |
|---|---|---|
| `CE_MONGO_URI` | `mongodb://mongo:27017` | Dónde está MongoDB |
| `CE_MONGO_BD` | `ce_uda` | Nombre de la base |
| `CE_MONGO_USUARIO` | `calculadora` | Usuario de la aplicación en MongoDB |
| `CE_MONGO_CLAVE` | vacía | Su contraseña. Vacía, la genera al azar el arranque de MongoDB y la guarda en `ce-clave-mongo` |
| `CE_MONGO_TIMEOUT_MS` | `2000` | Plazo de conexión y de la comprobación de estado |

### Límites, sesiones y claves

| Variable | Por defecto | Para qué |
|---|---|---|
| `CE_MAX_MB_ARCHIVO` | `10` | Tamaño máximo de un archivo importado (RNF-REN-02) |
| `CE_MAX_FILAS` / `CE_MAX_COLUMNAS` | `100000` / `50` | Tamaño máximo de un conjunto |
| `CE_HORAS_CADUCIDAD_SESION` | `24` | Lo que dura lo que no se guarda (RF-SES-02) |
| `CE_CLAVE_SESION` | vacía | Firma de las sesiones. Vacía, la genera el primer arranque |
| `CE_CLAVE_ADMIN` | vacía | Clave de administración. Vacía, la genera el primer arranque |
| `CE_CLAVE_COPIAS` | vacía | Contraseña de las copias cifradas. Vacía, la genera el primer arranque |

Las tres claves `CE_CLAVE_*` se comprueban al arrancar (RNF-SEG-05): la aplicación no arranca con las
de `.env.example`, con una de menos de 32 caracteres o con una que repita casi siempre los mismos
caracteres, y el error dice cuál. Una propia se genera con:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Cuentas y administración

| Variable | Por defecto | Para qué |
|---|---|---|
| `CE_REGISTRO_ACTIVO` | `false` | `true` activa las cuentas, con cualquier correo (necesita `CE_SMTP_URL`) |
| `CE_SMTP_URL` | vacía | Servidor de correo, por ejemplo `smtp+starttls://usuario:clave@correo.uazuay.edu.ec:587` |
| `CE_CORREO_REMITENTE` | `calculadora@uazuay.edu.ec` | Remitente de los enlaces de acceso |
| `CE_ADMIN_CORREO` | `contenidos@uazuay.edu.ec` | Correos, separados por comas, que reciben el rol de administrador al entrar |

### Copias de seguridad

| Variable | Por defecto | Para qué |
|---|---|---|
| `CE_COPIAS_DIRECTORIO` | `/copias` | Dónde deja las copias el servicio `copias` |
| `CE_COPIAS_HORA` | `3` | Hora UTC de la copia diaria (las 22:00 en Ecuador) |
| `CE_COPIAS_DIAS` | `7` | Días que se conserva una copia antes de borrarse |

## 4. Arranque

### Primera vez, para probarlo

En una máquina con Docker, desde la carpeta del proyecto y sin crear ningún archivo:

```bash
docker compose up -d --build
```

La primera construcción tarda unos minutos. El primer arranque genera las tres claves, la contraseña
de MongoDB y un certificado propio. Cuando `docker compose ps` enseña los servicios `healthy`, la
pantalla está en `https://localhost/`. El navegador avisará de que el certificado no lo firma ninguna
autoridad conocida: es lo esperado con el certificado propio.

### En el servidor de la Universidad

1. Cree el `.env` al lado de `docker-compose.yml`, solo con lo que cambia:

   ```bash
   CE_SERVIDOR_NOMBRE=estadistica.uazuay.edu.ec
   CE_URL_BASE=https://estadistica.uazuay.edu.ec
   CE_CLAVE_SESION=…          # tres claves propias, generadas como se indica arriba
   CE_CLAVE_ADMIN=…
   CE_CLAVE_COPIAS=…          # guárdela también fuera del servidor
   # Si hay cuentas:
   CE_REGISTRO_ACTIVO=true
   CE_SMTP_URL=smtp+starttls://…@correo.uazuay.edu.ec:587
   CE_ADMIN_CORREO=contenidos@uazuay.edu.ec
   ```

2. Arranque con las copias programadas:

   ```bash
   docker compose --profile copias up -d --build
   ```

3. Ponga el certificado de la Universidad en el volumen `ce-tls`, con los nombres
   `certificado.pem` (la cadena completa) y `clave.pem`, y reinicie el proxy. El proxy monta ese
   volumen en solo lectura; la aplicación lo monta con escritura, así que se copia a través de ella.
   El arranque solo genera un certificado propio cuando no hay ninguno: el de la Universidad no se
   sobrescribe.

   ```bash
   docker compose cp certificado.pem app:/tls/certificado.pem
   docker compose cp clave.pem app:/tls/clave.pem
   docker compose restart proxy
   ```

4. Compruebe el despliegue desde otra máquina (sección 7).

## 5. Parada

```bash
docker compose stop            # para los contenedores; datos, claves, certificado y copias siguen ahí
docker compose start           # los vuelve a arrancar
docker compose down            # los para y los borra; los volúmenes se conservan
docker compose down --volumes  # borra también los datos, las copias, las claves y el certificado
```

`down --volumes` es irreversible: úselo solo para empezar de cero, y después de una copia.

## 6. Actualización

1. Haga una copia de seguridad antes (ver el
   [procedimiento de copia y restauración](copia-de-seguridad-y-restauracion.md)).
2. Traiga la versión nueva y vuelva a levantar el despliegue:

   ```bash
   git pull
   docker compose --profile copias up -d --build
   ```

Compose reconstruye la imagen y sustituye solo los contenedores que cambian; los volúmenes no se
tocan. El proxy no arranca hasta que la aplicación nueva responde a su comprobación de estado.

- **Volver atrás**: vuelva al commit anterior y repita la orden. La imagen se identifica por la
  versión del proyecto (`ce-uda:1.1.0`).
- **Base anterior al E-28, sin autenticación**: no hay que hacer nada. El arranque de `mongo` crea el
  usuario de la aplicación sobre los datos que ya hay (`docker compose logs mongo | grep "usuario de la aplicación"`).
- **Cambio de versión del motor**: los análisis guardados con una versión anterior avisan al abrirlos
  y ofrecen recalcularlos con la vigente (RF-SES-07). No hay que migrar nada.

## 7. Comprobación y vigilancia

```bash
docker compose ps                                     # estado y salud de cada servicio
docker compose logs -f app                            # registro de la aplicación, una línea JSON por evento
python scripts/comprobar_despliegue.py --servidor estadistica.uazuay.edu.ec
```

`comprobar_despliegue.py` comprueba desde fuera lo que ve un navegador: el 301 de HTTP a HTTPS, TLS 1.2
y 1.3 aceptados y TLS 1.1 rechazado, las cabeceras de seguridad y `/api/v1/health` con MongoDB
operativa (RF-COM-01). Sale con 1 si algo falla. Con el certificado de la Universidad, añada
`--ca autoridad.pem` para verificarlo.

Cada servicio se vigila a sí mismo (RNF-FIA-02): si su comprobación falla varias veces seguidas en
producción, termina su proceso y Docker lo reinicia, y el reinicio queda en su registro
(`vigilante_termina_el_proceso`). Un servicio que deja de funcionar se ve enfermo en torno al minuto y
medio y se reinicia a los dos minutos.

| Síntoma | Qué mirar |
|---|---|
| La pantalla dice que la aplicación no responde (502) | `docker compose ps` y `docker compose logs app`: se está reiniciando o no arranca |
| `app` no llega a `healthy` | `docker compose logs app`: una variable que falta o una clave débil lo dicen al arrancar |
| `mongo` no llega a `healthy` | `docker compose logs mongo`: cada paso de su arranque lleva el prefijo `arranque de mongo:` |
| No llegan los enlaces de acceso | `CE_SMTP_URL`, y que el servidor de correo acepte el envío desde este servidor |
| Muchos 429 | `CE_PETICIONES_POR_MINUTO`: todas las peticiones salen de la misma dirección detrás de otro proxy |
| El navegador muestra un aviso del antivirus en lugar de la pantalla (por ejemplo, «Se evitó la visita a un sitio web no confiable») | El antivirus analiza el HTTPS y no acepta el certificado propio del primer arranque. Monte el certificado de la Universidad (apartado 4), o añada una excepción para esa dirección si quien administra el equipo lo permite |
