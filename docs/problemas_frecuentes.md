# Problemas frecuentes

Busca aquí el mensaje que te salió o el síntoma que ves. Cada caso dice la causa y la solución.

El programa escribe sus mensajes en español y, casi siempre, dice qué hacer. **Lee el mensaje completo antes de buscar aquí.**

Antes de calcular, pide siempre la revisión del dibujo. Tarda segundos y detecta la mayoría de los problemas de esta página:

```
python fraccionar.py --revisar mi_predio.dxf
```

- [Al instalar](#al-instalar)
- [Al revisar el DXF](#al-revisar-el-dxf)
- [Con el archivo de parámetros](#con-el-archivo-de-parámetros)
- [Durante el cálculo](#durante-el-cálculo)
- [Con el resultado](#con-el-resultado)
- [Qué mandar al pedir ayuda](#qué-mandar-al-pedir-ayuda)

---

## Al instalar

### Windows dice que `python` no se reconoce

> `"python" no se reconoce como un comando interno o externo`

**Causa.** Python no está instalado, o se instaló sin la casilla "Add python.exe to PATH".

**Solución.**

1. Prueba con `py` en lugar de `python`: `py --version`. Si contesta, usa `py` en todos los comandos (y `py -m pip` en lugar de `pip`).
2. Si tampoco, vuelve a correr el instalador de Python, elige "Modify" y marca la casilla del PATH. O desinstala y reinstala marcándola desde el principio.
3. Cierra la terminal y ábrela de nuevo.

### El mensaje del programa dice `python3` y en Windows no funciona

Los mensajes del programa sugieren comandos con `python3`. En Windows escribe `python` (o `py`).

### `Para leer parametros en formato .toml se necesita Python 3.11 o posterior`

**Causa.** Tienes Python 3.10. El archivo `.toml` solo se puede leer con 3.11 o posterior.

**Solución.** Instala la versión actual de Python desde python.org. Si no puedes, usa los archivos `.json` anteriores (ver [Guía de uso, sección 6](guia_de_uso.md#6-correr-el-programa-con-tu-predio)).

### `ModuleNotFoundError: No module named 'ezdxf'` (o `shapely`, `docx`, `openpyxl`...)

**Causa.** Falta instalar las bibliotecas, o se instalaron en otro Python.

**Solución.** Dentro de la carpeta del proyecto:

```
python -m pip install -r requirements.txt
```

### `can't open file ... fraccionar.py: No such file or directory`

**Causa.** La terminal no está en la carpeta del proyecto.

**Solución.** Abre la terminal desde la carpeta donde está `fraccionar.py` (ver [Guía de uso, paso 3 de instalar](guia_de_uso.md#1-instalar)).

---

## Al revisar el DXF

La revisión marca cada punto con **[OK]**, **[AVISO]** (se puede calcular, pero revísalo) o **[FALTA]** (hay que corregirlo antes de calcular).

### `[FALTA] ... el DXF no tiene ninguna polilinea cerrada`

**Causa.** El lindero no existe como polilínea, o está hecho de líneas sueltas.

**Solución.** En AutoCAD, une las líneas: comando `PEDIT` (`EDITPOL`), opción "Múltiple", selecciona todas, opción "Unir". Luego ciérrala y pásala a la capa `POLIGONO`. Guarda de nuevo como DXF.

### `[FALTA] ... hay una polilinea de N m de largo que esta ABIERTA (... faltan N m)`

**Causa.** El lindero está dibujado, pero no está cerrado. El mensaje dice cuántos metros faltan entre el primer punto y el último.

**Solución.** Selecciónala, comando `PEDIT` (`EDITPOL`) > "Cerrar". O en Propiedades (Ctrl+1), pon **Cerrado: Sí**. Guarda de nuevo.

### `no se encontro el poligono del predio. Hay N polilineas cerradas, pero todas tienen elevacion...`

**Causa.** Las únicas polilíneas cerradas del dibujo tienen elevación (son curvas de nivel) o están en capas de curvas.

**Solución.** Selecciona el lindero, pon **Elevación: 0** en Propiedades y pásalo a la capa `POLIGONO`.

### `[FALTA] ... el dibujo no esta en metros`

> `el predio mide 60000000000 m2 (300000 x 200000): el dibujo no esta en metros. Si esta en milimetros mediria 6.00 ha: escale todo el dibujo por 0.001...`

**Causa.** El dibujo está en milímetros o en centímetros.

**Solución.** En AutoCAD, selecciona todo, comando `SCALE` (`ESCALA`), punto base `0,0`, y el factor que dice el mensaje (`0.001` para milímetros, `0.01` para centímetros). Revisa que las elevaciones de las curvas también queden en metros. Guarda como DXF.

### `El dibujo parece estar en coordenadas geograficas`

**Causa.** El dibujo está en grados de longitud y latitud, no en metros.

**Solución.** Pide a topografía el levantamiento en coordenadas UTM (metros), o conviértelo en tu programa de topografía.

### `[FALTA] "archivo.dwg" es un DWG`

**Solución.** Abre el DWG en AutoCAD y usa **Guardar como > AutoCAD 2010 DXF** (o 2013).

### `[FALTA] No se encuentra el archivo`

**Causa.** El nombre o la carpeta están mal escritos, o la ruta tiene espacios y no va entre comillas. El mensaje dice dónde lo buscó.

**Solución.** Revisa el nombre. Si la ruta tiene espacios, enciérrala entre comillas: `"mi predio/levantamiento.dxf"`.

### `[AVISO] No hay curvas de nivel ni puntos con cota: el terreno se calculara como si fuera PLANO`

**Causa.** Las curvas no tienen elevación (dibujo aplanado), están dentro de un bloque, o indicaste una capa de curvas que no coincide.

**Solución.**

1. Selecciona una curva y lee **Elevación** en Propiedades. Si dice 0, pide a topografía el archivo con elevaciones.
2. Si las curvas son un bloque, descomponlo con `EXPLODE`.
3. Si llenaste `capa_curvas` en la sección `[dxf]`, revisa que coincida con tu capa.

El programa sí calcula con terreno plano, pero las rasantes, terracerías, drenaje y pluvial de ese resultado **no sirven**.

### `[AVISO] No hay accesos marcados`

**Causa.** La marca no es un punto, círculo o bloque, o su capa no contiene `SALIDA`, `ACCESO` ni `ENTRADA`.

**Solución.** Dibuja un punto o un círculo sobre el lindero en una capa llamada `SALIDA 1`. Una línea o una polilínea no sirven como marca. Sin marca, el ingreso se pone a la mitad del lado más largo.

### `[AVISO] Hay N polilineas cerradas mas sin elevacion; se tomo como predio la de la capa ...`

**Qué hacer.** Confirma que la superficie que reporta es la de tu predio. Si tomó otra polilínea (una manzana vecina, el marco del plano), pasa tu lindero a la capa `POLIGONO`, o indica tu capa en `[dxf] capa_poligono`.

### `[AVISO] Entidades que el programa no usa y se ignoraron: 18 TEXT...`

No es un error. El programa ignora textos, sombreados, cotas y bloques. Solo preocúpate si ahí venía algo que sí necesitabas, como curvas dentro de un bloque.

### La revisión dice que `SALIDA 2` "no se liga sola"

Ese aviso de la revisión es más pesimista que el cálculo. Al calcular, el programa sí intenta ligarla; el resultado queda en las observaciones del RESUMEN (ver [La segunda salida quedó sin calle](#la-segunda-salida-quedó-sin-calle)).

### El acceso quedó en otro lado, o `SALIDA 1 esta marcada mas de una vez`

**Causa.** Hay dos marcas con el mismo número. También pasa si un texto cualquiera del dibujo dice "SALIDA 1" o "ACCESO 1": el programa toma como marca cualquier texto con esa forma.

**Solución.** Deja una sola marca por número y borra los textos que repitan "SALIDA 1" o "ACCESO 1" lejos de la marca. Confirma las coordenadas en el renglón "Accesos" de la revisión.

### La topografía sale rara: desniveles absurdos

**Causa.** Hay dibujo que no es topografía pero tiene elevación (instalaciones o construcciones en 3D). El programa toma como curva cualquier línea o polilínea con elevación. La revisión reporta el rango de elevaciones: si no es el de tu terreno, es esto.

**Solución.** Aplana ese dibujo con `FLATTEN`, o indica la capa de curvas en `[dxf] capa_curvas`.

---

## Con el archivo de parámetros

El programa revisa todo el archivo antes de calcular y lista todos los problemas juntos. **No calcula nada hasta que esté bien.**

### `no existe el parametro "zonna". Quiso decir "zona"?`

**Causa.** Un nombre mal escrito, o un dato en la sección equivocada (en ese caso el mensaje dice en cuál va).

**Solución.** Corrige el nombre. No cambies los títulos entre corchetes.

### `"frente" vale "seis", pero debe ser un numero (sin comillas)`

**Causa.** Un texto donde va un número, o `"si"` donde va `true`.

**Solución.** Números sin comillas y con punto decimal; sí y no como `true` y `false`.

### El mensaje señala un renglón y una columna

**Causa.** Un error de escritura del archivo. Los más comunes: falta una comilla de cierre, comillas tipográficas (“ ”) en lugar de rectas ("), coma decimal (`6,5`).

**Solución.** Ve al renglón que dice el mensaje. Edita con el Bloc de notas, no con Word: Word cambia las comillas.

### `el lote tipo tiene ... de frente y la zona ... pide ... como minimo`

**Causa.** El lote tipo es menor al mínimo de la zona (Jalisco) o del tipo de fraccionamiento (otros estados).

**Solución.** Sube el frente o el fondo. El mensaje dice el valor mínimo que sí cumple, o qué zonas admiten ese frente.

### `la zona "X" no existe` o no reconoce el estado o el tipo

**Causa.** El valor no es uno de los del catálogo.

**Solución.** El mensaje lista los disponibles. Los estados y sus tipos están en [Normativa por estado](normativa_por_estado.md).

### Elegí otro estado y la cesión sigue en 16 %

**Causa.** Tu archivo trae escrito `cesion_pct = 16.0`, y lo escrito manda sobre la norma.

**Solución.** Borra ese renglón, o ponle `#` al inicio, para que se use la cesión de la ley del estado. Lo mismo aplica a las secciones de calle.

### Cambié un dato y el resultado no cambió

**Causas posibles.**

- Cambiaste un dato de lotificación (lote, zona, secciones, cesión) y corriste con `--desde planos`. Corre todo, sin `--desde`.
- Cambiaste el dato en el Excel. El Excel no alimenta al programa: captura el valor en el archivo de parámetros.
- Editaste otro archivo `.toml` distinto del que le diste al comando. El RESUMEN dice, arriba, qué archivo de parámetros se usó.

---

## Durante el cálculo

### `con este predio (...) y el lote tipo de ... no sale un fraccionamiento`

**Causa.** El predio es muy chico, muy angosto o está muy cortado por restricciones. No cabe una calle con lotes y la cesión. El mensaje dice qué dio la mejor traza.

**Solución.** La herramienta está pensada para fraccionamientos de varias hectáreas, con avenida de ingreso, calles y parques. Si tu predio sí es de ese tamaño, revisa el polígono, prueba un lote tipo más chico o secciones de calle menores.

### `Ninguna traza cupo en el predio con estos parametros`

**Solución.** Prueba, en este orden: un lote tipo más chico, secciones de calle menores, y `modo = "todos"` en `[trazo]` para que pruebe más estilos. Revisa también que `SALIDA 1` esté sobre el lindero.

### La corrida es muy lenta

La lotificación del ejemplo (9.4 hectáreas) tarda de 3.5 a 9 minutos. Predios más grandes tardan más. El programa muestra el avance por variante de traza y el tiempo que falta; ese tiempo es aproximado y se afina a partir de la segunda corrida en la misma carpeta.

Si necesitas acortarla mientras haces pruebas:

- En `[trazo]`: `variantes_organico = 1`, o fija el estilo con `modo = "ordenado"`.
- En `[avanzado.lotificacion]`: `fases = 1`.
- Si solo cambiaste datos de planos o de cálculo, usa `--desde planos`.

Para la corrida final, regresa a los valores por omisión: con menos variantes el programa compara menos trazas.

### El programa se detuvo con "falla interna"

**Causa.** Un error del programa, no de tus datos.

**Solución.** El detalle técnico queda en la bitácora (`_trabajo/bitacora.log` dentro de la carpeta de salida) o en un archivo cuyo nombre contiene `_falla_`. Mándalo con tu reporte (ver [Qué mandar al pedir ayuda](#qué-mandar-al-pedir-ayuda)).

### Interrumpí la corrida con Ctrl+C

Lo que haya en la carpeta de salida puede estar incompleto. Vuelve a correr el comando completo.

---

## Con el resultado

### El RESUMEN trae "Puntos por revisar"

No es una falla. Son las cosas que quedaron fuera de lo pedido: cesión distinta, vendible o vialidad fuera de meta, zonas sin calle, o revisiones de ingeniería que no pasan. Lee [Qué significan CUMPLE y REVISAR](como_leer_los_resultados.md#5-qué-significan-cumple-y-revisar).

### El predio es muy inclinado: terracerías enormes

**Síntoma.** En las observaciones aparecen cortes o terraplenes "de hasta N m... requiere muro", y los volúmenes son altos.

**Causa.** Las calles de las trazas rectas suben la ladera de frente. Además, la pendiente mínima de 0.5 % es obligada en todos los tramos: donde el terreno no la da, se logra con terraplén.

**Solución.**

- En `[trazo]`, prueba `modo = "hibrido"` (calles paralelas a las curvas de nivel) u `"organico"`.
- Revisa `pendiente_maxima_calle` (10 % por omisión) contra lo que acepte el municipio.
- Mira el plano N-R-01 y la hoja TERRACERIAS para ubicar los tramos que más mueven tierra.
- En ladera fuerte, el anteproyecto es solo una primera idea: la rasante hay que trabajarla a mano.

### La segunda salida quedó sin calle

El programa intenta ligar `SALIDA 2` a la red con un tramo de calle local. La descarta si el tramo mide más de 90 m, si cuesta más de 6 lotes, si descuadra la cesión o si deja zonas sin servir. Las observaciones dicen el motivo.

**Qué hacer.** Acerca la marca a una calle del trazo, sube los límites (`salida_liga_max`, `salida_liga_lotes_max` en `[avanzado.lotificacion]`), o define tú el tramo en el DXF del plano.

### Aviso de textos de menos de 2 mm impresos

**Causa.** El plano cupo en la lámina a una escala a la que algunos textos quedan muy chicos en papel.

**Solución.** Consulta ese plano en pantalla o en el DXF, o imprímelo ampliado.

### Hay datos "sin fuente verificada" en las observaciones

La ley consultada del estado no trae ese dato, y el programa usó su valor por omisión. Tómalo del reglamento municipal y captúralo. Ver [Normativa por estado](normativa_por_estado.md).

### No puedo abrir el DXF de un plano, o se ve vacío

Haz zoom a la extensión del dibujo: en AutoCAD, escribe `ZOOM`, Enter, `E`, Enter.

---

## Qué mandar al pedir ayuda

Abre un reporte (*issue*) en la página del proyecto en GitHub con esto:

1. **Qué esperabas y qué salió.** Di el plano, la memoria o la hoja, y el valor.
2. **Lo que contestó `python fraccionar.py --revisar mi_predio.dxf`.** Selecciónalo, cópialo y pégalo como texto.
3. **Tu archivo de parámetros** (`.toml`).
4. **`RESUMEN.txt`**, si la corrida terminó.
5. **La bitácora** (`_trabajo/bitacora.log`) y, si lo hay, el archivo `_falla_`, cuando el programa se detuvo.
6. **Tu DXF**, si lo puedes compartir. Si no, una imagen del predio y la lista de capas.
7. **Tu sistema**: Windows, macOS o Linux, y lo que contesta `python --version`.

**No mandes la carpeta `_trabajo` completa ni archivos `_estado.pkl`**, ni abras uno que te manden. Un archivo de ese tipo hecho por otra persona puede ejecutar instrucciones en tu equipo.
