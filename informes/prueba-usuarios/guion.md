# Prueba con cinco usuarios · Guion del facilitador

**Calculadora Estadística UDA** · ERS v1.3: criterio de aceptación 7 del apartado 7.4 y RNF-USA-01.

Este guion es para quien dirige la prueba. A cada participante solo se le entrega la
[tarjeta de la tarea](tarjeta.md); lo que se observa se anota en la [hoja de registro](hoja-de-registro.md).

## Qué se comprueba

> **Criterio 7.** Cinco usuarios representativos de las tres clases descritas en la Tabla 8 completan el
> flujo básico en menos de tres minutos sin ayuda externa.
>
> **RNF-USA-01.** Un usuario sin experiencia previa deberá completar el flujo básico —cargar 20 valores,
> obtener media, mediana y desviación típica y generar un histograma— en menos de 3 minutos, sin
> consultar documentación externa.

El criterio **se cumple** si los cinco participantes completan la tarea con éxito, cada uno en menos de
3 minutos y sin ayuda, y entre los cinco hay al menos una persona de cada clase. Si uno solo no lo
consigue, el criterio no se cumple: se analiza por qué, se corrige y se repite la prueba con personas
nuevas, porque quien ya la ha hecho ya no es «sin experiencia previa».

## Participantes

| Clase (Tabla 8) | Cuántos | Perfil |
|---|---:|---|
| Personal administrativo | 2 | Elabora informes de gestión; formación estadística baja |
| Estudiantado | 2 | Cursa asignaturas de estadística |
| Personal docente e investigador | 1 | Analiza datos de investigación |

Requisitos para participar:

- **no haber usado nunca la aplicación**, ni haber visto una demostración;
- manejar un navegador, un teclado y un ratón con soltura habitual;
- no haber participado en el desarrollo ni en la revisión del proyecto.

La clase administrador de contenidos no participa: el flujo básico es el del uso general.

## Datos personales

No se recoge ningún dato que identifique a nadie. Cada participante es **P1 a P5**, con su clase y lo
que diga de su experiencia con hojas de cálculo. Sin nombres, sin correo y sin fotografías. Solo se
graba la pantalla si la persona lo acepta expresamente, y la grabación se borra al transcribir la hoja.

## Preparación

Una vez, antes de la primera sesión:

- [ ] La aplicación desplegada y comprobada: `docker compose up -d` y `https://<servidor>/api/v1/health`
      responde `"estado": "operativo"`. Vale el servidor definitivo o el equipo de pruebas.
- [ ] Un ordenador con pantalla de al menos 1366 × 768, teclado y ratón, y un navegador actual:
      Chrome, Edge o Firefox. Sin extensiones que cambien las páginas.
- [ ] Notificaciones del sistema silenciadas y un lugar sin interrupciones.
- [ ] Un cronómetro, o el reloj del teléfono en modo cronómetro.
- [ ] Impresas: cinco [tarjetas](tarjeta.md) y cinco [hojas de registro](hoja-de-registro.md).

Antes de **cada** participante:

- [ ] Abrir **una ventana privada nueva** del navegador: cada persona empieza sin sesión, como alguien que
      entra por primera vez, y no ve lo que hizo el anterior.
- [ ] Ir a `https://<servidor>/` y esperar a que se vea la pantalla de trabajo, con la rejilla vacía.
- [ ] No tocar nada más: ni el recorrido guiado, ni el glosario, ni el tamaño de la ventana.

## Desarrollo de la sesión

Unos 10 minutos por persona. Lo que va entre comillas se dice tal cual.

### 1. Bienvenida

> «Gracias por venir. Estamos probando una calculadora estadística de la Universidad. **Lo que se
> prueba es la aplicación, no usted**: si algo no le sale, es un problema de la aplicación y eso es
> justo lo que queremos encontrar. No guardamos su nombre ni ningún dato suyo. Puede parar cuando
> quiera.»

Si se va a grabar la pantalla: *«¿Le parece bien que grabemos la pantalla, sin su cara ni su voz?
Solo la usaremos para completar las notas y luego la borraremos.»* Solo si responde que sí.

Anotar en la hoja la clase y la experiencia con hojas de cálculo: ninguna, básica o avanzada.

### 2. La tarea

Entregar la tarjeta.

> «Lea la tarjeta con calma. Cuando la haya entendido, dígamelo. Mientras la hace no le voy a poder
> ayudar con la aplicación: haga lo que haría si estuviera sola o solo. Puede usar todo lo que tiene
> la aplicación. Cuando crea que ha terminado, dígame "terminé".»

Si pregunta algo **sobre la tarea**, por ejemplo qué es un histograma, se puede volver a leer la
tarjeta, pero nada más. Cuando diga que la ha entendido:

> «Puede empezar.»

**Se pone en marcha el cronómetro** en ese momento.

### 3. Mientras trabaja

- No hablar, no señalar, no asentir cuando va bien ni hacer gestos cuando va mal.
- Si pregunta cómo se hace algo en la aplicación, contestar solo: *«Haga lo que haría si estuviera
  sola o solo.»* Anotar la pregunta en la hoja.
- **Sí puede** usar el recorrido guiado, el glosario, la ayuda de la pantalla y el panel «¿Cómo se
  calculó?»: son de la aplicación. **No puede** buscar en internet, consultar un manual ni preguntar a
  nadie: eso es documentación o ayuda externa, y la tarea no cuenta como completada.
- Anotar lo que se observe: por dónde empieza, si hace el recorrido guiado, dónde duda, qué busca y
  no encuentra, errores al escribir los valores y cómo los corrige.

### 4. Parar el cronómetro

Cuando diga *«terminé»*, comprobar en la pantalla, sin tocar nada, que están las tres cosas:

1. una tarjeta con la **media**, la **mediana** y la **desviación típica** de los 20 valores;
2. un **histograma** de esos valores;
3. los valores son los esperados (tabla siguiente).

Si está todo, **se para el cronómetro** y se anota el tiempo. Si falta algo, no se dice qué: *«¿Ha
terminado todo lo que pide la tarjeta?»*, y el cronómetro sigue.

**A los 3:00 se para la tarea** aunque no haya terminado: *«Gracias, con esto es suficiente.»* Se anota
como no completada y hasta dónde llegó.

### Resultados esperados

Solo para el facilitador: no se enseñan al participante.

| Resultado | Valor en pantalla (3 decimales, convenios por defecto) | Comprobación independiente |
|---|---|---|
| Media | 74.700 | 1494 / 20 = 74,7 |
| Mediana | 75.000 | (74 + 76) / 2 = 75 |
| Desviación típica | 13.777 (base muestral, n − 1) | √(3606,2 / 19) = 13,7768… |
| Histograma | 5 barras: [30, 45) → 1; [45, 60) → 0; [60, 75) → 9; [75, 90) → 7; [90, 105] → 3 | 1 + 0 + 9 + 7 + 3 = 20 |

- Si el participante cambia a propósito la base de la varianza a poblacional, la desviación típica será
  **13.428**. Es correcta con ese convenio: se da por buena y se anota.
- Si ha escrito mal un valor y no lo corrige, los resultados no coinciden: **no completada**. El
  tiempo sigue corriendo mientras lo corrige.
- El histograma puede verse con otros títulos o colores si los cambia: lo que cuenta son las clases y
  sus frecuencias.

### 5. Preguntas finales

Con la tarea ya terminada, o parada:

1. *«En una escala del 1 al 7, en la que 1 es muy difícil y 7 muy fácil, ¿qué tan fácil le resultó la
   tarea?»* Es la pregunta SEQ, *Single Ease Question*.
2. *«¿Qué fue lo que más le costó?»*
3. *«¿Hubo alguna palabra o algún mensaje que no entendiera?»*
4. *«¿Esperaba encontrar algo que no encontró?»*

Anotar las respuestas con sus palabras.

### 6. Cierre

> «Muchas gracias. Nos ha sido muy útil.»

Si no completó la tarea y la persona quiere, ahora sí se le puede enseñar cómo se hacía: la prueba
ya ha terminado. Cerrar la ventana privada.

## Después de las cinco sesiones

1. Pasar a limpio las hojas en la tabla de resumen del final de la [hoja de registro](hoja-de-registro.md).
2. Veredicto: se cumple si las cinco sesiones son **completadas, en menos de 3:00 y sin ayuda**, con al
   menos una persona de cada clase.
3. Si no se cumple, anotar para cada sesión fallida dónde se atascó y qué lo habría evitado. Es la
   entrada para corregir la pantalla antes de repetir la prueba.
4. Borrar las grabaciones, si las hubo, una vez transcritas.

## Piloto técnico

Antes de redactar este guion se recorrió el flujo en la aplicación, el 16 de septiembre de 2026, en
un navegador controlado por el asistente de desarrollo. No sustituye a la prueba con personas y no
sirve para medir tiempos, pero comprobó que el flujo se puede completar sin salir de la pantalla de
trabajo. Tampoco da ninguna pista al facilitador:

- al entrar aparece la invitación al recorrido guiado, que se puede aceptar o descartar;
- en la rejilla, Intro guarda la celda y baja a la siguiente;
- en la zona «Variables», la columna aparece como métrica con 20 válidos, y al elegirla se ofrecen las
  medidas; «Calcular» añade la tarjeta con los resultados esperados;
- en el módulo «Gráficos», con la misma columna, el histograma sale con las cinco clases esperadas.

El piloto encontró un defecto que habría afectado a la prueba, y está corregido: al marcar varias
medidas seguidas, más deprisa de lo que tarda en volver la respuesta de la primera, se perdían las
siguientes. Con la red de un servidor real, marcar media, mediana y desviación típica de un tirón podía
dejar solo la media marcada.
