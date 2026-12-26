# Cómo contribuir

Gracias por el interés. Esto es una herramienta de anteproyecto. Lo más valioso que puedes aportar son **casos reales** donde el resultado no cumple un criterio normativo o de buena práctica, y **normas locales** con su fuente.

No hace falta saber programar para ayudar: reportar un problema bien documentado o corregir una guía ya es una contribución.

## Reportar un problema

Abre un reporte (*issue*) en la página del proyecto en GitHub con:

- Qué esperabas y qué salió: el plano, cuadro o memoria, y el valor.
- El texto completo que escribió la terminal, incluidos los renglones `poligono del predio`, `salidas`, `topografia` y `terreno`.
- Los parámetros usados (los archivos `.json`) y, si se puede compartir, el DXF del predio.
- La versión de Python y el sistema operativo.

**No subas archivos `_estado.pkl`.** Antes de reportar, revisa [Problemas frecuentes](docs/problemas_frecuentes.md).

## Aportar una norma estatal o municipal

<!-- CONFIRMAR AL FUSIONAR: carpeta normas/ con un JSON por estado. Indicar aquí el nombre de archivo, los campos obligatorios y la prueba que valida el formato. -->
La normativa vive en la carpeta `normas/`, un archivo por estado. Para agregar o corregir un estado:

- Cada valor debe llevar su **fuente**: nombre de la ley o reglamento, artículo y fecha de la versión consultada, con enlace a la publicación oficial.
- No captures valores "de memoria" ni de resúmenes de terceros. Si un valor no se pudo verificar en el texto oficial, márcalo como por confirmar.
- Si la norma municipal difiere de la estatal, dilo en el reporte: hoy el programa no distingue municipios.

## Proponer un cambio al programa

1. Haz una rama a partir de `main`.
2. Instala lo necesario: `pip install -r requirements.txt pytest`.
3. Corre las pruebas rápidas antes de subir: `python -m pytest`. Si tocaste la lotificación o los planos, corre también las lentas: `python -m pytest -m slow`.
4. Si cambiaste la colocación de cuadros o notas en un plano, corre `python revisar_laminas.py` sobre el estado del ejemplo: debe terminar con `ENCIMADOS: 0`.
5. Anota el cambio en `CHANGELOG.md`, en la sección de la versión en curso.
6. Abre un *pull request* que explique qué cambia y por qué. Si cambia un resultado de cálculo, di cuál, de cuánto a cuánto y con qué criterio o norma.

## Criterios del proyecto

**Cálculo**

- Los parámetros de cálculo van en los diccionarios de valores por omisión (`DEF` en `motor.py`; `DEF`, `DEF_VIAL` y `DEF_RE` en `planos.py`) y se pueden sustituir con el archivo `--params`. No se dejan valores fijos dentro de las funciones.
- Todo valor que no venga de una norma verificada se declara como supuesto, con su fuente o con la leyenda de que no la tiene, y aparece en la sección "Supuestos y pendientes" de la memoria.
- El programa no corrige en silencio lo que rebasa un límite: lo marca REVISAR y lo reporta en las observaciones.
- Un mismo número sale de un solo cálculo. El resumen, los planos, el Excel y la memoria en Word leen la misma función.
- En los libros de Excel, los datos editables van en azul y los resultados van con fórmula.

**Planos**

- Cada plano lleva solo lo de su especialidad; los cadenamientos a cada 20 m van solo en el plano de rasantes.
- El dibujo original del predio va de fondo, en tono tenue.
- Los cuadros y las notas se dibujan con `Plano.tabla` y `Plano.notas`, para que queden registrados y el pie de plano no se les encime.
- Las redes corren solo por vialidad o área de cesión.

**Lectura del DXF**

- Si agregas una capa o un tipo de entidad que el programa reconoce (función `leer_dxf` de `trazo_organico.py`), actualiza tres cosas: la tabla de capas de `docs/guia_de_uso.md`, la plantilla `ejemplos/plantilla_predio.dxf` y `tests/test_leer_dxf.py`.
- En la plantilla, ningún texto debe llevar las palabras SALIDA, ACCESO o ENTRADA seguidas de un número: el programa lo tomaría como marca de salida.

**Código**

- Los archivos `.py` se quedan en la raíz del repositorio; los programas se corren como indica el `README.md`.
- Comentarios y mensajes de *commit* en español.

## Documentación

La documentación está escrita para ingenieros civiles, arquitectos y urbanistas que no programan.

- Español de México, frases cortas, sin jerga de programación sin explicar.
- Comandos en bloques de código, en un solo renglón, listos para copiar en Windows.
- Tablas solo para datos enumerables (capas, parámetros, archivos).
- **Todo lo que se afirma del programa debe estar comprobado**, leyendo el código o corriéndolo. No se documentan funciones que no existen.
- Si cambias un valor por omisión, un nombre de parámetro, un mensaje de error o un archivo de salida, actualiza la guía que lo menciona:

| Si cambias... | Actualiza |
|---|---|
| Capas o entidades que se leen del DXF | `docs/guia_de_uso.md` (sección 4) y la plantilla |
| Parámetros o valores por omisión | `docs/guia_de_uso.md` (sección 8) y `docs/como_leer_los_resultados.md` (supuestos) |
| Planos, memorias u hojas de Excel | `docs/como_leer_los_resultados.md` |
| Mensajes de error o avisos | `docs/problemas_frecuentes.md` |
| Reglas de trazo o de cálculo | `docs/reglas_de_diseno.md` |

- No se citan artículos de ley en las guías. Lo normativo va en `normas/`, con su fuente.

## Licencia

Al contribuir aceptas que tu aportación se publique bajo la licencia MIT del proyecto.
