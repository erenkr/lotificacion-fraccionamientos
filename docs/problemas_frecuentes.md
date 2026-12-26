# Problemas frecuentes

Busca aquí el mensaje que te salió o el síntoma que ves. Cada caso dice la causa y la solución.

Cuando el programa falla, escribe varios renglones en inglés (se llama *traceback*). **El que importa es el último.** Compáralo con los de esta página.

- [Al instalar](#al-instalar)
- [Al leer el DXF](#al-leer-el-dxf)
- [Con el archivo de parámetros](#con-el-archivo-de-parámetros)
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

### `ModuleNotFoundError: No module named 'ezdxf'` (o `shapely`, `docx`, `openpyxl`...)

**Causa.** Falta instalar las bibliotecas, o se instalaron en otro Python.

**Solución.** Dentro de la carpeta del proyecto:

```
python -m pip install -r requirements.txt
```

### `can't open file ... motor.py: No such file or directory`

**Causa.** La terminal no está en la carpeta del proyecto.

**Solución.** Abre la terminal desde la carpeta donde está `motor.py` (ver [Guía de uso, paso 3 de instalar](guia_de_uso.md#1-instalar)).

---

## Al leer el DXF

Al iniciar, el programa escribe lo que entendió de tu dibujo. Lee siempre estos renglones:

```
  poligono del predio: capa POLIGONO (...), 93764.00 m2; ...
  salidas marcadas en el DXF: SALIDA 1 (155.00, -6.00); ...
  topografia: 21 curvas de nivel y 0 puntos con cota.
  terreno: planicie | pendiente media 3.4 % | ...
```

<!-- CONFIRMAR AL FUSIONAR: fraccionar.py --revisar hace esta revisión sin correr todo; indicar aquí qué casos de esta sección detecta solo. -->

### `ERROR: el DXF no tiene ninguna polilinea cerrada para usar como poligono.`

**Causa.** El lindero no está cerrado, o está hecho de líneas sueltas.

**Solución.** En AutoCAD:

1. Si son líneas sueltas, únelas: comando `PEDIT`, opción "Múltiple", selecciona todas, opción "Unir".
2. Selecciona la polilínea, abre Propiedades (Ctrl+1) y pon **Cerrado: Sí**.
3. Guarda de nuevo como DXF.

### `ERROR: no se encontro el poligono del predio. Hay N polilineas cerradas, pero todas tienen elevacion...`

**Causa.** Las únicas polilíneas cerradas del dibujo tienen elevación (son curvas de nivel) o están en capas de curvas. El lindero tiene elevación o no existe como polilínea cerrada.

**Solución.** Selecciona el lindero, pon **Elevación: 0** en Propiedades y pásalo a la capa `POLIGONO`.

### `OSError: File '...' is not a DXF file.`

**Causa.** Le diste un DWG (o un DXF dañado). El programa solo lee DXF.

**Solución.** Abre el DWG en AutoCAD y usa **Guardar como > AutoCAD 2010 DXF**.

### `FileNotFoundError: ... No such file or directory`

**Causa.** La ruta del archivo está mal escrita, o tiene espacios y no va entre comillas.

**Solución.** Revisa el nombre. Si la ruta tiene espacios, enciérrala entre comillas: `"mi predio/levantamiento.dxf"`.

### El programa tomó otro polígono como predio

**Síntoma.** El renglón `poligono del predio` dice una capa o una superficie que no es la tuya, y agrega "sin capa de polígono: se tomó la polilínea cerrada sin elevación más grande".

**Causa.** Tu lindero está en una capa que el programa no reconoce, y eligió otra polilínea cerrada (una manzana vecina, el marco del plano).

**Solución.** Una de dos:

- Pasa el lindero a una capa llamada `POLIGONO`.
- O deja tu capa e indícala en los parámetros: `"capa_poligono": "NOMBRE DE TU CAPA"`.

Ojo: si hay varias polilíneas cerradas en capas de lindero, se toma la más grande. Deja solo una.

### La superficie sale enorme: el dibujo está en milímetros

**Síntoma.** El renglón `poligono del predio` reporta una superficie un millón de veces mayor a la real (por ejemplo, 60,000,000,000 m² para un predio de 6 hectáreas). El programa no detecta las unidades: toma los números como metros.

**Solución.** En AutoCAD, selecciona todo, comando `SCALE` (`ESCALA`), punto base `0,0`, factor `0.001`. Si está en centímetros, factor `0.01`. Revisa que las elevaciones de las curvas también queden en metros. Guarda como DXF.

### Dice 0 curvas, o no aparece el renglón de topografía

**Síntoma.** No sale el renglón `topografia: ...`, y en las observaciones aparece "El DXF no trae curvas ni cotas con elevación: se trazó como terreno plano".

**Causa.** Las curvas no tienen elevación (dibujo aplanado), están dentro de un bloque, o capturaste `capa_curvas` con un nombre que no coincide.

**Solución.**

1. Selecciona una curva y lee **Elevación** en Propiedades. Si dice 0, pide a topografía el archivo con elevaciones.
2. Si las curvas son un bloque, descomponlo con `EXPLODE`.
3. Si usas `capa_curvas`, revisa que el nombre coincida con tu capa.

El resultado con terreno plano **no sirve** para rasantes, terracerías ni redes.

### La topografía sale rara: desniveles absurdos

**Causa.** Hay dibujo que no es topografía pero tiene elevación (instalaciones o construcciones en 3D). El programa toma como curva cualquier línea o polilínea con elevación.

**Solución.** Aplana ese dibujo con `FLATTEN`, o indica la capa de curvas: `"capa_curvas": "CURVAS"`.

### No reconoció mis salidas

**Síntoma.** Dice "el DXF no trae salidas marcadas".

**Causa.** La marca no es un punto, círculo o bloque, o su capa no contiene `SALIDA`, `ACCESO` ni `ENTRADA`.

**Solución.** Dibuja un punto o un círculo sobre el lindero en una capa llamada `SALIDA 1`. Una línea o una polilínea no sirven como marca.

### `aviso: SALIDA 1 esta marcada mas de una vez; se usa la primera.`

**Causa.** Hay dos marcas con el mismo número. También pasa si un texto del dibujo dice "SALIDA 1": el programa toma como marca cualquier texto con esa forma.

**Solución.** Deja una sola marca por número y borra los textos que repitan "SALIDA 1" o "ACCESO 1" lejos de la marca.

### `entidades del DXF que no se leyeron: 18 TEXT, 4 HATCH...`

No es un error. Es un aviso de lo que el programa ignora (textos, sombreados, cotas, bloques). Solo preocúpate si ahí está algo que sí necesitabas, como curvas dentro de un bloque (`INSERT`).

---

## Con el archivo de parámetros

### `json.decoder.JSONDecodeError: ...`

**Causa.** El archivo `.json` tiene un error de escritura. El mensaje dice en qué renglón y columna (`line 1 column 33`).

**Solución.** Los errores más comunes:

- Una coma después del último dato (`Illegal trailing comma`).
- Falta una coma entre dos datos.
- Comillas simples o comillas tipográficas (“ ”) en lugar de comillas dobles rectas (").
- Coma decimal (`6,5`) en lugar de punto (`6.5`).
- `True`, `Sí` o `si` en lugar de `true`.

Edita con el Bloc de notas, no con Word: Word cambia las comillas.

### `ERROR: la zona 'X' no existe. Zonas validas: H1-U, H2-U, H3-U, H4-U.`

**Causa.** El valor de `zona` no es uno de los cuatro que conoce el programa.

**Solución.** Usa la zona más cercana y ajusta el lote tipo con `lote`. Puedes subir los mínimos con `"lote": {"frente": 7.0, "fondo": 18.0, "frente_min": 7.0, "area_min": 120.0}`.
<!-- CONFIRMAR AL FUSIONAR: con normas/ por estado, las zonas válidas dependen del estado; actualizar el mensaje y la solución. -->

### Cambié un parámetro y el resultado no cambió

**Causas posibles.**

- Lo escribiste con otro nombre. Un parámetro mal escrito no da error: simplemente se ignora. Compara con la [lista de parámetros](guia_de_uso.md#8-todos-los-parámetros).
- Lo pusiste en el archivo equivocado. Los de lotificación van en el archivo de `motor.py`; los de cálculo, en el de `planos.py` y `memorias.py`.
- Cambiaste un parámetro de lotificación y solo repetiste planos. Hay que repetir los tres pasos.
- Cambiaste el dato en el Excel. El Excel no alimenta al programa: captura el valor en el `.json`.

### Puse `nombre_avenida` y la avenida sigue llamándose AV. PRINCIPAL

**Causa.** Hoy ese parámetro solo se aplica si también capturas la lista `nombres`.

**Solución.** Agrega `nombres` con al menos un nombre de calle.

---

## Con el resultado

### `ERROR: ninguna traza fue viable con estos parametros.`

**Causa.** Ninguna de las trazas que probó el programa pudo armarse con ese predio y esos parámetros.

**Solución.** Prueba, en este orden: un lote tipo más chico, secciones de calle menores, `"modo": "todos"` para que pruebe más estilos. Revisa también que el predio esté en metros y que `SALIDA 1` esté sobre el lindero.

### El predio es muy chico y salen muy pocos lotes

**Síntoma.** Sale un puñado de lotes, la vialidad se lleva un tercio del predio y el RESUMEN marca REVISAR.

**Causa.** La herramienta está pensada para fraccionamientos de varias hectáreas, con avenida de ingreso, calles locales y parques. En un predio de unos cuantos lotes no hay espacio para ese esquema. El programa no avisa: entrega el resultado que pudo.

**Solución.** Para predios chicos, la herramienta no es la adecuada. Puedes probar con secciones de calle menores y `comercial_pct` en 0, pero revisa el resultado con criterio.

### El predio es muy inclinado: terracerías enormes

**Síntoma.** El renglón `terreno:` dice `ladera fuerte` o `cerro`. En las observaciones aparecen cortes o terraplenes "de hasta N m... requiere muro", y los volúmenes son altos.

**Causa.** Las calles de las trazas rectas suben la ladera de frente. Además, la pendiente mínima de 0.5 % puede obligar a terraplenes.

**Solución.**

- Prueba `"modo": "hibrido"` (calles paralelas a las curvas de nivel) u `"organico"`.
- Revisa `pend_max_local` (10 % por omisión) contra lo que acepte el municipio.
- Mira el plano N-R-01 y la hoja TERRACERIAS para ubicar los tramos que más mueven tierra.
- En ladera fuerte, el anteproyecto es solo una primera idea: la rasante hay que trabajarla a mano.

### La corrida es muy lenta

La lotificación del ejemplo (9.4 hectáreas) tarda de 3 a 5 minutos. Predios más grandes tardan más. Es normal que pasen minutos sin que se escriba nada.

Si necesitas acortarla mientras haces pruebas:

- Baja las variantes: `"variantes_organico": 1, "fases": 1`.
- Fija el estilo de traza: `"modo": "ordenado"`.
- Agranda la malla del terreno: `"celda": 6.0`.

Para la corrida final, regresa a los valores por omisión. Con menos variantes el programa compara menos trazas.

Si pasan más de 30 minutos, detén con Ctrl+C y revisa que el dibujo esté en metros: un predio en milímetros es, para el programa, un predio gigantesco.

### Hay tramos de drenaje, agua o eléctrico en REVISAR

No es una falla. Lee [Qué significan CUMPLE y REVISAR](como_leer_los_resultados.md#5-qué-significan-cumple-y-revisar).

### La segunda salida quedó sin calle

Es lo esperado. El programa registra `SALIDA 2`, la dibuja y dice a qué distancia quedó de la vialidad más cercana, pero no traza la liga. Ese tramo, y su efecto en lotes y cesión, lo define el proyectista.

### No puedo abrir el DXF de un plano, o se ve vacío

Haz zoom a la extensión del dibujo: en AutoCAD, escribe `ZOOM`, Enter, `E`, Enter. Los planos están en las coordenadas reales del predio, que pueden quedar lejos del origen.

---

## Qué mandar al pedir ayuda

Abre un reporte (*issue*) en la página del proyecto en GitHub con esto:

1. **Qué esperabas y qué salió.** Di el plano, la memoria o la hoja, y el valor.
2. **El mensaje completo de la terminal.** Selecciónalo, cópialo y pégalo como texto. Incluye los renglones `poligono del predio`, `salidas`, `topografia` y `terreno`.
3. **Tus archivos de parámetros** (`.json`).
4. **Tu DXF**, si lo puedes compartir. Si no, una imagen del predio y la lista de capas.
5. **El archivo `_resumen.json`**, si la corrida terminó.
6. **Tu sistema**: Windows, macOS o Linux, y lo que contesta `python --version`.

**No mandes archivos `_estado.pkl`**, ni abras uno que te manden. Un archivo de ese tipo hecho por otra persona puede ejecutar instrucciones en tu equipo.
