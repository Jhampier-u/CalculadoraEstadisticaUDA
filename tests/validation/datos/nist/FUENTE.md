# Conjuntos de referencia del NIST StRD

Colección *Univariate Summary Statistics* de los *Statistical Reference Datasets* del
National Institute of Standards and Technology. Son datos de dominio público, con valores
certificados de media y desviación típica calculados con aritmética de precisión extendida.

- Origen: <https://www.itl.nist.gov/div898/strd/univ/data/>
- Descargados el 13 de septiembre de 2026, sin ninguna modificación. Conservan los finales de
  línea CRLF del original.
- Los usa la batería de validación del apartado 7.3.1 de la ERS
  (`tests/validation/test_nivel1_nist.py`). El lector (`tests/validation/nist.py`) toma de la
  cabecera de cada archivo el intervalo de líneas de datos, el número de observaciones y los
  valores certificados, y comprueba que concuerdan entre sí.

| Archivo | Observaciones | Dificultad según el NIST | SHA-256 |
|---|---:|---|---|
| Lottery.dat | 218 | baja | `956cb33392ee28683aa7978326fc356d1461e4a3b0e5a69d317fd481d02d6255` |
| Lew.dat | 200 | baja | `081b231f686d01fa00247b8072909206947c8321bd62e060d9aaae5f4866c44e` |
| Mavro.dat | 50 | baja | `6b967538d6a607fdf30df054c6fbf4ca6bfb4fa6dc2ecbe613d4f93237a0b1dd` |
| Michelso.dat | 100 | baja (el archivo no lo declara; lo indica la web del NIST) | `68cad435641539ca020adafb4c9a6b7fcc4fefe1d6ab8f2af8fb858d4f1b12ab` |
| NumAcc1.dat | 3 | baja | `ce7c7a0fc6d7cedd0d5e1f9911afb9337544be6836730beb9968ca0a4571d375` |
| NumAcc2.dat | 1001 | media | `5be29522dfbe299541f0ec98ec1c22a51a5587bf06561ba21a92c209fb7ef0f9` |
| NumAcc3.dat | 1001 | media | `66df1b96596735936f37fd889e7c1c6ce998eb2b523bfc46c98ec1737e992aec` |
| NumAcc4.dat | 1001 | alta | `ca310dc767f5130f980f8280bbe69e26ba414a4d85a89fc11b6c767b828e5fe4` |

El `.gitattributes` de la raíz del repositorio los marca con `-text` para que Git no normalice
los finales de línea. Si otra herramienta lo hiciera, las sumas de comprobación dejarían de
coincidir, pero el contenido numérico no cambia y el lector lo sigue validando.
