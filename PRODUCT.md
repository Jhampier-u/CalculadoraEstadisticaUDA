# Product

Contexto estratégico del diseño de la interfaz. El documento rector sigue siendo la ERS: si algo de
aquí la contradice, gana la ERS.

## Register

product

## Users

Tres clases de uso general (Tabla 8 de la ERS), más quien administra los contenidos:

- **Personal administrativo.** Elabora informes de gestión con datos de la universidad y tiene poca
  formación estadística. Llega con una hoja de cálculo y una pregunta concreta («¿cuál es la media
  de satisfacción por facultad?») y quiere un resultado que pueda pegar en un informe sin miedo a
  equivocarse.
- **Estudiantado.** Cursa asignaturas de estadística, en el aula o en casa, a menudo con el portátil
  en una clase proyectada. Necesita comprobar ejercicios y entender de dónde sale cada cifra, no solo
  obtenerla.
- **Personal docente e investigador.** Analiza datos de investigación y enseña con la herramienta.
  Le importa que los convenios (n − 1, tipo de cuartil, regla de intervalos) estén a la vista y se
  puedan citar.
- **Administración de contenidos.** Mantiene el catálogo de medidas, el glosario y el tutorial. Uso
  esporádico, en pantallas de gestión.

La tarea central de la pantalla de trabajo es siempre la misma: cargar datos, elegir qué calcular,
revisar las reglas de cálculo y leer los resultados con su explicación, para exportarlos después.

## Product Purpose

Calcular estadística descriptiva, gráficos y tamaño de muestra de forma **determinista, gratuita y
auditable**: cada resultado va con su fórmula, el convenio aplicado y la sustitución numérica que
lleva a él. El éxito es que una persona sin formación estadística llegue de su hoja de cálculo a un
informe correcto sin ayuda, y que una docente pueda proyectar la misma pantalla para explicar el
cálculo.

## Brand Personality

**Confiable, didáctica y serena.** Habla como una buena profesora de estadística: precisa, sin
jerga innecesaria, sin prisa y sin condescendencia. La interfaz transmite orden (se sabe siempre en
qué paso se está y qué falta) y claridad con los datos (las cifras y los gráficos son lo protagonista;
el cromo de la interfaz se retira).

Referencias que capturan partes concretas del tono:

- **Linear**: orden y precisión; jerarquía limpia, estados de los controles cuidados, nada sobra.
- **Notion**: calma para leer; tipografía cómoda, mucho aire alrededor del texto explicativo.
- **Stripe Dashboard**: claridad con datos; tablas y cifras alineadas y legibles, acciones evidentes.
- **Datawrapper / Our World in Data**: el gráfico es el protagonista y siempre va con su explicación
  en lenguaje llano.

Además de lo anterior, quien la pidió quiere una interfaz **intuitiva, llamativa, elegante,
profesional y organizada**.

## Anti-references

- **Excel o un sistema antiguo**: rejillas grises densas, barras de herramientas llenas de botones
  iguales, bordes biselados, todo con el mismo peso visual.
- **Panel oscuro «hacker»**: fondos negros con neón, tipografía monoespaciada por todas partes,
  estética de terminal. El modo oscuro existe, pero es sereno, no espectacular.
- **Portal universitario recargado**: cabeceras enormes con escudos, carruseles, banners, menús de
  diez entradas y texto institucional antes de poder hacer nada.

## Design Principles

1. **El cálculo se enseña, no se esconde.** Las reglas de cálculo y el «¿cómo se calculó?» tienen
   presencia propia, cálida y reconocible; nunca son letra pequeña.
2. **Siempre se sabe en qué paso se está.** Datos → Análisis → Resultados: cada pantalla dice qué se ha
   hecho, qué falta y cuál es la siguiente acción.
3. **Los datos mandan.** Cifras alineadas, gráficos amplios y bien rotulados; la interfaz usa color
   solo para acciones, selección y estados.
4. **Familiar antes que ingenioso.** Controles nativos, patrones conocidos, el mismo botón para la
   misma acción en todas las pantallas. Nada que obligue a aprender la herramienta antes de usarla.
5. **Accesible por construcción.** Lo que se ve bien también se entiende con teclado, lector de
   pantalla, zoom al 200 % o daltonismo; ningún dato depende solo del color.

## Accessibility & Inclusion

- **WCAG 2.2 nivel AA** en toda la aplicación (RNF-ACC de la ERS): texto a 4.5:1, controles, foco y
  gráficos a 3:1, comprobados en la batería de pruebas en los temas claro y oscuro.
- Navegación completa con teclado, enlaces de salto, foco siempre visible y nunca tapado por la
  cabecera fija; lector de pantalla con zonas y estados anunciados.
- Movimiento reducido respetado; ninguna animación necesaria para entender un cambio.
- Paleta de gráficos segura para daltonismo, con 3:1 entre series adyacentes y contornos que las
  separan del papel; ninguna información codificada solo con color.
- Funciona desde 360 px de ancho y con zoom al 200 %; letra base de 16 px.
- Uso en aulas con proyector: contraste alto también con luz ambiente fuerte.
