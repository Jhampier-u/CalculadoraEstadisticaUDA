# Archivos de ejemplo de la importación

Archivos que usan las pruebas de la importación (`tests/integration/test_importacion_archivos.py`,
E-13). Todos contienen el Anexo B.1 de la ERS (Tabla 35: Puntaje y Facultad de 24 casos) o
un derivado suyo, generados el 13 de septiembre de 2026 con el módulo `csv` de Python y,
el libro, con openpyxl. Cada uno ejercita uno de los puntos donde una importación suele
fallar.

| Archivo | Contenido | Qué comprueba | Bytes | SHA-256 |
|---|---|---|---:|---|
| anexo_b1_utf8_coma.csv | Anexo B.1 en UTF-8 sin BOM, coma, finales LF | Codificación UTF-8 y delimitador coma | 436 | `816b260c1a2e3aacadf597231e79d6f1ec3c13f22b2511056db628621d1869cb` |
| anexo_b1_utf8_bom_punto_y_coma.csv | Anexo B.1 en UTF-8 con BOM, punto y coma, finales CRLF | Codificación UTF-8 con BOM y delimitador punto y coma | 464 | `50aa063d445a648f818f4722cc81751c4596db445f65e6f9a1779fe2a6780519` |
| anexo_b1_windows1252_tabulador.tsv | Anexo B.1 en Windows-1252, tabulador, finales CRLF | Codificación Windows-1252 y delimitador tabulador | 440 | `b1adf208c5fa342e9873d319d72f0cf6921778591021552c972a6c60268f97d0` |
| anexo_b1_decimal_coma.csv | Caso y Puntaje sobre 10 («6,2»), punto y coma | Coma decimal decidida con la columna completa | 206 | `d2db0f23a9d42b307fdadfa7831de725159565ea0483556a599677f39c30af63` |
| anexo_b1_decimal_ambiguo.csv | Caso y Puntaje por 25 con separador de miles («1,550», «800»), punto y coma | Separador decimal ambiguo: la vista previa pide confirmación | 253 | `ee8585af824f9ecbe523867111d86174d1cabb418daff57d841c68e35e16159f` |
| anexo_b1_danado_comillas.csv | Anexo B.1 con la comilla del caso 5 sin cerrar | Archivo dañado: rechazo que indica la fila 5 | 437 | `a3a11d5cfc01a188a0322bd03522e487e49e4659e2d45c1927c0a32f4cf22f36` |
| anexo_b1_danado.xlsx | Libro con el Anexo B.1, cortado por la mitad | Libro dañado: el ZIP no se puede abrir | 2615 | `0cd4758fe381e17b8f09bafb19ca5ef571999c99e42ed9126f8395899779cecf` |

Los libros con fórmulas, errores de celda, varias hojas o una bomba de entidades XML no
están aquí: las pruebas los construyen pieza a pieza, para que se vea qué contiene cada
celda.

La codificación, la marca de orden de bytes y los finales de línea son lo que se prueba,
así que el `.gitattributes` de la raíz del repositorio marca estos archivos con `-text`:
Git no los normaliza. Si una herramienta los reescribiera, las sumas dejarían de coincidir
y las pruebas de detección fallarían.
