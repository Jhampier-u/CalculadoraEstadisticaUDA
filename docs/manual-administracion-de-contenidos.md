# Manual de administración de contenidos

Calculadora Estadística UDA · motor 1.1.0 · ERS v1.5, apartados 4.8, RF-SES-11, RF-EXP-06 y RF-TUT-05

Este manual es para quien edita lo que la aplicación **dice**: el catálogo de estadísticos (el nombre,
la definición y la referencia que enseñan el selector, las tarjetas y el panel «¿Cómo se calculó?»), el
glosario y los pasos del recorrido guiado. Desde la administración **no se cambia lo que la aplicación
calcula**, ni se ve ningún dato ni ningún análisis de ningún usuario (RF-SES-10).

## 1. Quién puede administrar

La administración está en `/admin` y pide **dos factores** (decisión 12 del E-28, ASVS 4.0.3 V4.3.1):

| Factor | Qué es |
|---|---|
| Posesión | Haber entrado con una **cuenta institucional**, con el enlace de un solo uso que llega al correo, cuyo correo figure en `CE_ADMIN_CORREO` |
| Conocimiento | La **clave de administración**, `CE_CLAVE_ADMIN` |

Lo prepara quien opera el despliegue (ver el
[manual de instalación y despliegue](manual-instalacion-y-despliegue.md#3-variables-de-entorno)):

1. Las cuentas tienen que estar activas: `CE_REGISTRO_ACTIVO=true` y un `CE_SMTP_URL` que envíe correo.
   **Sin cuentas no hay administración**, y `/admin` lo explica.
2. `CE_ADMIN_CORREO` lleva los correos institucionales de quienes administran, separados por comas:

   ```bash
   CE_ADMIN_CORREO=contenidos@uazuay.edu.ec, docente@uazuay.edu.ec
   ```

   Una cuenta recibe el rol de administrador al entrar si su correo figura en la lista, y lo pierde en
   cuanto deja de figurar. Para quitarle el acceso a alguien, se quita su correo y se vuelve a levantar
   el despliegue.
3. La clave, `CE_CLAVE_ADMIN`, se entrega a esas personas por un canal seguro. Si no se fijó, la generó
   el primer arranque en el volumen `ce-estado`. Cambiarla es fijar otra en el `.env` y volver a
   levantar el despliegue.

## 2. Entrar y salir

1. En la pantalla principal, «Entrar o registrarse» con el correo institucional. Llega un enlace de un
   solo uso que caduca a los 10 minutos: ábralo **en el mismo navegador** desde el que lo pidió.
2. Vaya a `/admin`. Si la cuenta tiene el rol, la página pide la **clave de administración**. Si no,
   dice por qué no se entra: sin cuenta, sin el rol o sin registro de cuentas.
3. Escriba la clave y pulse «Entrar». Se abre el panel.

- La sesión de administración dura **8 horas** y es de esa persona: va ligada a su cuenta.
- Tras **10 claves incorrectas en una hora** desde la misma cuenta, la entrada se frena y la página
  dice cuántos minutos esperar; mientras dura el freno, tampoco vale la clave buena.
- «Salir» cierra la administración **y la cuenta, en todos los navegadores**. Salir de la cuenta
  cierra también la administración.

## 3. El panel

El panel lista tres grupos:

| Grupo | Qué contiene | Orden |
|---|---|---|
| Catálogo de estadísticos | Cada medida del catálogo | Por nombre |
| Pasos del recorrido | Los pasos del recorrido guiado | En el orden del recorrido |
| Entradas del glosario | Los términos del glosario: los del Anexo D y los de la interfaz | Alfabético |

Y un enlace al **registro de cambios**.

## 4. Editar el catálogo de estadísticos

Pulse una medida. El formulario tiene:

| Campo | Qué es | Dónde se ve |
|---|---|---|
| Nombre | Cómo se llama la medida | El selector de medidas, las tarjetas y las exportaciones |
| Definición | Qué mide, en lenguaje llano | El panel «¿Cómo se calculó?» y la API (`GET /api/v1/catalog`) |
| Referencia | La obra de la que sale la fórmula | El panel y la API |

«Guardar» deja el cambio en vigor en el acto, para todos. Ninguno de los tres puede quedar vacío: la
referencia es la que respalda la fórmula en el panel y en la API.

**Lo que no se edita aquí**: la fórmula, las escalas que admite cada medida y la sustitución numérica.
Son del motor de cálculo (`core/`), que es la única fuente de la matriz de compatibilidad y de las
fórmulas; cambiarlas es cambiar el programa, con sus pruebas y su batería de validación (decisión 8
del E-28).

## 5. Editar el glosario y el recorrido

Pulse una entrada del glosario o un paso del recorrido.

| Campo | Glosario | Recorrido |
|---|---|---|
| Nombre | El término | El título del paso |
| Texto | La definición | Lo que dice el paso |
| Fórmula en LaTeX | Opcional | — |
| Ejemplo | Opcional: el ejemplo numérico | — |
| Referencia | Opcional | — |

El nombre y el texto no pueden quedar vacíos. La fórmula se escribe en LaTeX, sin los delimitadores
`$`: la página la dibuja como notación matemática. La zona de la pantalla que señala cada paso y su
orden no se editan: son del programa.

**El ejemplo y la fórmula que trae la aplicación los escribe el propio motor** sobre los conjuntos del
Anexo B al sembrar el glosario. Si los cambia, deje un ejemplo que sea cierto con lo que calcula la
aplicación: un ejemplo copiado a mano puede dejar de serlo sin que nadie lo note.

## 6. Versiones, siembra y actualizaciones

- Cada «Guardar» sube la **versión** de la entrada, que el formulario enseña.
- Al arrancar, la aplicación **siembra** el catálogo y el contenido del tutorial: inserta lo que falta
  y actualiza lo que nadie ha tocado, pero **nunca pisa una edición del administrador**. Una
  actualización del programa puede traer entradas nuevas, que aparecen solas en el panel.
- Para volver al texto original de una entrada editada, escríbalo de nuevo a mano: no hay un botón de
  deshacer.

## 7. El registro de cambios

«Registro de cambios» (`/admin/auditoria`) lista los últimos cambios de contenido: **cuándo, quién (el
correo de la cuenta), qué acción, qué contenido y qué clave** (Tabla 22). Solo registra cambios de
contenido administrativo; nunca nada de los datos ni de los análisis de los usuarios. Las líneas del
registro se conservan aunque la persona borre su cuenta, y el aviso de privacidad lo dice.

## 8. Si algo va mal

| Mensaje | Qué pasa y qué hacer |
|---|---|
| «Esta instalación no tiene cuentas institucionales…» | El registro no está activo: `CE_REGISTRO_ACTIVO` y `CE_SMTP_URL` |
| «Su cuenta no tiene el rol de administrador…» | El correo no está en `CE_ADMIN_CORREO` |
| «La clave no es correcta.» | Revise la clave; tras 10 intentos fallidos en una hora, espere |
| «El nombre, la definición y la referencia no pueden quedar vacíos.» | Al editar una medida del catálogo, falta uno de los tres: no se ha guardado nada |
| «El nombre y el texto no pueden quedar vacíos.» | Al editar el glosario o el recorrido, falta uno de los dos: no se ha guardado nada |
| «No se puede administrar el contenido ahora mismo: la base de datos no responde.» | MongoDB no responde: ver el manual de despliegue, sección 7 |
| «Ese contenido no existe.» | La dirección no corresponde a ninguna medida ni entrada |
