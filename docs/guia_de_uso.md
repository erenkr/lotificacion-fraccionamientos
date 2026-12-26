# Guía de uso

Esta guía te lleva desde cero hasta tener los planos abiertos. No necesitas saber programar.

Contenido:

1. [Instalar](#1-instalar)
2. [Probar con el ejemplo](#2-probar-con-el-ejemplo)
3. [Preguntas que conviene contestar antes de empezar](#3-preguntas-que-conviene-contestar-antes-de-empezar)
4. [Preparar tu DXF en AutoCAD](#4-preparar-tu-dxf-en-autocad)
5. [Llenar los parámetros](#5-llenar-los-parámetros)
6. [Correr el programa con tu predio](#6-correr-el-programa-con-tu-predio)
7. [Abrir los resultados](#7-abrir-los-resultados)
8. [Todos los parámetros](#8-todos-los-parámetros)

---

## 1. Instalar

Se hace una sola vez.

### Windows

**Paso 1. Instala Python.**

1. Entra a [python.org/downloads](https://www.python.org/downloads/) y descarga el instalador para Windows (versión 3.10 o posterior).
2. Ábrelo. **Antes de dar clic en "Install Now", marca la casilla "Add python.exe to PATH"** (abajo de la ventana). Sin esa casilla, Windows no encuentra el programa.
3. Da clic en "Install Now" y espera a que termine.

**Paso 2. Descarga la herramienta.**

1. En la página del proyecto en GitHub, da clic en el botón verde **Code** y luego en **Download ZIP**.
2. Descomprime el ZIP en una carpeta fácil de ubicar, por ejemplo `C:\lotificacion`.

**Paso 3. Abre una terminal dentro de esa carpeta.**

La terminal es una ventana donde se escriben comandos. Para abrirla en la carpeta correcta:

1. Abre la carpeta en el Explorador de archivos. Debes ver archivos como `motor.py` y `README.md`.
2. Da clic en la barra de direcciones (donde dice la ruta de la carpeta), escribe `cmd` y presiona Enter.

Se abre una ventana negra. Ahí vas a pegar los comandos de esta guía (clic derecho pega).

**Paso 4. Comprueba que Python quedó instalado.**

```
python --version
```

Debe contestar algo como `Python 3.12.4`. Si dice que no reconoce el comando, ve a [Problemas frecuentes](problemas_frecuentes.md#windows-dice-que-python-no-se-reconoce).

**Paso 5. Instala las piezas que usa la herramienta.**

```
pip install -r requirements.txt
```

Descarga de internet ocho bibliotecas (para leer DXF, calcular geometría y escribir Excel, Word y PDF). Tarda uno o dos minutos. Termina con un renglón que empieza con `Successfully installed`.

### macOS y Linux

Abre la aplicación Terminal, entra a la carpeta del proyecto con `cd` y usa `python3` y `pip3`:

```bash
cd ~/lotificacion
python3 --version
pip3 install -r requirements.txt
```

En el resto de la guía, donde dice `python` escribe `python3`.

---

## 2. Probar con el ejemplo

Antes de usar tu predio, corre el ejemplo incluido. Así compruebas que todo quedó instalado y ves cómo son los resultados.

<!-- CONFIRMAR AL FUSIONAR: comando único fraccionar.py. Confirmar el nombre del archivo de parámetros del ejemplo, la forma de llamarlo, el nombre de la carpeta de salida y del archivo RESUMEN. Si no entra, dejar solo la sección "Los tres pasos por separado". -->
### Con un solo comando

```
python fraccionar.py ejemplos/parametros_ejemplo.json
```

El programa corre la lotificación, los planos y las memorias, uno tras otro. Deja todo ordenado en cuatro carpetas y un RESUMEN (ver [Abrir los resultados](#7-abrir-los-resultados)).

### Los tres pasos por separado

Sirve igual, y permite repetir solo una parte. Pega los comandos uno por uno y espera a que cada uno termine.

**Paso 1. Lotificación** (de 3 a 5 minutos):

```
python motor.py ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_lotificacion.json --out salida/lot
```

**Paso 2. Planos** (cerca de minuto y medio):

```
python planos.py salida/lot/EJEMPLO_estado.pkl --out salida/planos --dxf ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_planos.json
```

**Paso 3. Memorias y cuadros** (unos segundos):

```
python memorias.py salida/lot/EJEMPLO_estado.pkl --out salida/memorias --params ejemplos/parametros_planos.json
```

Cómo leer cada comando:

- Lo primero después del nombre del programa es el archivo de entrada. En el paso 1 es tu DXF. En los pasos 2 y 3 es el archivo `_estado.pkl` que dejó el paso 1.
- `--params` indica el archivo de parámetros.
- `--out` indica la carpeta donde se guardan los resultados. Si no existe, se crea.
- `--dxf` (solo en el paso 2) es tu dibujo original. Se pone de fondo, en tono tenue, en cada plano.

Mientras trabaja, el programa escribe renglones de avance. Es normal que el paso 1 se quede varios minutos sin escribir nada: está probando trazas.

Sobre el archivo `_estado.pkl`: guarda la lotificación para que los pasos 2 y 3 no tengan que repetirla. **Usa solo los que generaste tú.** No abras uno que te manden: un archivo de ese tipo hecho por otra persona puede ejecutar instrucciones en tu equipo.

---

## 3. Preguntas que conviene contestar antes de empezar

Ten estas respuestas a la mano. Son las decisiones que el programa necesita de ti.

| Pregunta | Para qué se usa | Dónde se captura |
|---|---|---|
| ¿Cómo se llama el fraccionamiento? | Rótulo de los planos y nombre de los archivos | `proyecto` |
| ¿En qué estado y municipio está? | Norma que aplica | `estado` <!-- CONFIRMAR AL FUSIONAR: parámetro "estado" --> |
| ¿Qué tipo de fraccionamiento es? | Cesión y lote mínimos según la norma del estado | `tipo_fraccionamiento` <!-- CONFIRMAR AL FUSIONAR: parámetro "tipo_fraccionamiento" y sus valores --> |
| ¿Qué zona o densidad tiene el predio? | Frente y superficie mínimos del lote | `zona` |
| ¿De qué medida quieres el lote tipo? | Frente y fondo del lote | `lote` |
| ¿Por dónde entra la avenida? ¿Hay segunda salida? | Punto de ingreso | Se marca en el DXF: capas `SALIDA 1` y `SALIDA 2` |
| ¿Cruza un arroyo o hay un cuerpo de agua? | Franja que se respeta | Se dibuja en el DXF: capa `CAUCE` |
| ¿Cruza una vialidad existente o una afectación? | Se respeta su sección | Se dibuja en el DXF: capa `AFECTACION` |
| ¿Quieres área comercial? ¿Qué porcentaje? | Lotes comerciales | `comercial_pct` |
| ¿Lleva planta de tratamiento? | Reserva el sitio | `ptar` |
| ¿Qué pavimento? | Estructura y plano de pavimentos | `pavimento` |
| ¿Lleva geocelda? ¿En base o en subbase? | Estructura de pavimento | `geocelda` |
| ¿Cómo se van a llamar las calles? | Nombres en planos y memorias. Puede ser un tema: árboles, ríos, aves | `nombre_avenida` y `nombres` |
| ¿Tienes ya las factibilidades y la mecánica de suelos? | Sustituir los supuestos de cálculo | Parámetros de cálculo (sección 8) |

Si todavía no tienes factibilidades ni mecánica de suelos, puedes correr con los valores por omisión. Las memorias dicen cuáles datos son supuestos.

---

## 4. Preparar tu DXF en AutoCAD

El programa lee un archivo DXF. Si tu levantamiento está en DWG, ábrelo en AutoCAD y guárdalo como DXF (paso 4.6).

Lo más fácil es partir de la plantilla [`ejemplos/plantilla_predio.dxf`](../ejemplos/plantilla_predio.dxf). Ya trae las capas creadas, con color, y las instrucciones escritas dentro del dibujo. Ábrela, pega tu levantamiento con sus coordenadas originales (comando `PASTEORIG`, "Pegar en coordenadas originales") y cambia cada cosa a su capa.

### 4.1 Lo mínimo indispensable

1. **El lindero del predio**: una sola polilínea **cerrada**, en la capa `POLIGONO`.
2. **La topografía**: curvas de nivel con su elevación, o puntos con cota.
3. **Unidades en metros.**

Lo demás es opcional, pero las salidas conviene marcarlas siempre.

### 4.2 Capas que reconoce el programa

El programa busca palabras dentro del nombre de la capa. No importan mayúsculas ni minúsculas. `LINDERO`, `Lindero norte` y `01-LINDERO` se reconocen igual.

| Qué es | La capa debe contener | Qué dibujar | Notas |
|---|---|---|---|
| Lindero del predio | `POLIG`, `LINDER`, `LIMITE`, `PREDIO`, `TERRENO` o `BOUND` | Polilínea cerrada | Si hay varias, se toma la de mayor superficie |
| Curvas de nivel | Cualquier nombre | Polilíneas, líneas, arcos o splines **con elevación** | Se reconocen por tener elevación, no por la capa |
| Puntos con cota | Cualquier nombre | Puntos (`POINT`) con coordenada Z distinta de cero | Pueden ir solos o junto con las curvas |
| Salidas | `SALIDA`, `ACCES` o `ENTRADA` | Un punto, un círculo o un bloque sobre el lindero | El número va en el nombre de la capa: `SALIDA 1`, `SALIDA 2` |
| Cauces y restricciones | `ARROYO`, `CAUCE`, `RESTRIC`, `SERVID` o `FEDERAL` | Línea o polilínea | Abierta: eje del cauce. Cerrada: orilla del cuerpo de agua |
| Vialidad existente o afectación | `AFECT`, `VIAL-EXIST` o `VIALIDAD-EXIST` | Línea o polilínea por el eje | Se le reserva una sección de 20 m (`afectacion_seccion`) |
| Dibujo de apoyo | Cualquier otro nombre | Polilíneas, líneas, arcos, splines **sin elevación** | No se calcula. Sale de fondo en los planos |

Lo que el programa **no lee**: textos (salvo los que marcan una salida), sombreados, cotas de dibujo, círculos fuera de las capas de salida y bloques fuera de las capas de salida. Si tus curvas están dentro de un bloque, explótalo (comando `EXPLODE`, "Descomponer"). Al correr, el programa avisa cuántas entidades de cada tipo no leyó.

### 4.3 El lindero

- Debe ser **una polilínea cerrada**. Selecciónala y revisa en la paleta de Propiedades (Ctrl+1) que diga **Cerrado: Sí**. Si dice No, cámbialo ahí mismo.
- Si el lindero está hecho de líneas sueltas, únelas con el comando `PEDIT` (opción "Unir") o `JOIN`, y luego ciérralo.
- Su **elevación debe ser 0**. Una polilínea cerrada con elevación se toma como curva de nivel, nunca como predio.
- Ponlo en la capa `POLIGONO`. Si no hay ninguna capa de lindero, el programa toma la polilínea cerrada sin elevación más grande y te avisa cuál eligió. Es mejor no dejarlo a la suerte.

### 4.4 Las curvas de nivel

- Cada curva debe tener **su elevación en metros**. Selecciona una y lee el campo **Elevación** en Propiedades. Si todas dicen 0, el dibujo está "aplanado" y no sirve: pide a topografía el archivo con elevaciones.
- No necesitan una capa especial. Aun así, ponlas en `CURVAS` para tener orden.
- Conviene que las curvas **rebasen el lindero** unos metros por todos lados. Así el terreno queda bien definido en las orillas.
- También sirven los puntos con cota (el punto debe tener su Z; un texto con el número no basta).
- **Cuidado con el dibujo de apoyo en 3D.** Cualquier línea o polilínea con elevación se toma como topografía. Si pegas construcciones o instalaciones dibujadas con Z, aplánalas (comando `FLATTEN`) o indica cuál es la capa de curvas con el parámetro `capa_curvas`.
- Si el DXF no trae elevaciones, el programa no se detiene: traza como **terreno plano** y lo anota en las observaciones. Las rasantes, terracerías y redes de ese resultado no sirven.

### 4.5 Salidas, cauces y afectaciones

**Salidas.** Márcalas antes de iniciar el proyecto.

1. Crea (o usa de la plantilla) las capas `SALIDA 1` y `SALIDA 2`.
2. En cada una dibuja **un punto o un círculo** sobre el lindero, donde va la salida.

- `SALIDA 1` es el **ingreso principal**. De ahí parte el eje vial único.
- `SALIDA 2` se registra y se dibuja en los planos. El programa **no la liga sola** a la red vial: reporta a qué distancia quedó de la calle más cercana, y el tramo de liga lo defines tú.
- Una sola marca sin número se toma como SALIDA 1.
- Si la marca quedó a más de 5 m del lindero, el programa la lleva al punto más cercano del lindero y lo anota.
- Otras formas que también funcionan: poner las marcas en una capa `ACCESOS` y escribir junto a cada una (a menos de 25 m) un texto `SALIDA 1`, `SALIDA 2`; o usar bloques llamados `SALIDA 1`, `SALIDA 2`.
- Si no marcas ninguna, el ingreso se toma del punto medio del lado más largo del predio.
- El parámetro `acceso` (un par de coordenadas `[x, y]`), si lo capturas, manda sobre las marcas del dibujo.

**Cauces y cuerpos de agua.** Dibújalos en la capa `CAUCE`.

- Un **arroyo** se dibuja por su eje, con una polilínea abierta. El programa le da 10 m de semiancho (`cauce_semiancho`) y además respeta la franja de restricción.
- Un **cuerpo de agua** (laguna, bordo) se dibuja por su orilla, con una polilínea cerrada. La franja se mide desde la orilla.
- La franja es de 10 m por lado (`franja_restriccion`). Confirma el ancho real con la delimitación de zona federal de CONAGUA.

**Vialidad existente o afectación.** Dibuja su eje en la capa `AFECTACION`.

### 4.6 Unidades y guardado

1. Escribe el comando `UNITS` (`UNIDADES`) y confirma que el dibujo está en **metros**.
2. Mide un lado conocido con `DIST`. Si un lado de 150 m mide 150000, el dibujo está en milímetros: escálalo con `SCALE` (`ESCALA`), factor `0.001`, punto base `0,0`.
3. Guarda: **Archivo > Guardar como**, tipo de archivo **AutoCAD 2010 DXF** (o posterior).

### 4.7 Lista de revisión antes de correr

- [ ] El lindero es una polilínea cerrada, con elevación 0, en la capa `POLIGONO`.
- [ ] Las curvas tienen elevación y rebasan el lindero.
- [ ] El dibujo está en metros.
- [ ] `SALIDA 1` está marcada con un punto o círculo sobre el lindero.
- [ ] Los cauces están en la capa `CAUCE`.
- [ ] El archivo está guardado como DXF.

<!-- CONFIRMAR AL FUSIONAR: revisión previa del DXF con fraccionar.py --revisar (forma de uso y qué reporta). -->
Para que el programa haga esta revisión por ti antes de trabajar:

```
python fraccionar.py --revisar mi_predio.dxf
```

Al iniciar cualquier corrida, el programa escribe lo que entendió de tu DXF. Con el ejemplo se ve así:

```
  poligono del predio: capa POLIGONO (reconocida por el nombre de la capa), 93764.00 m2; ...
  salidas marcadas en el DXF: SALIDA 1 (155.00, -6.00); el ingreso principal es SALIDA 1.
  topografia: 21 curvas de nivel y 0 puntos con cota.
  terreno: ... | pendiente media ... % | P90 ... % | desnivel ... m
```

**Lee esos renglones.** Si la superficie no es la de tu predio, o dice 0 curvas, detén la corrida (Ctrl+C) y corrige el DXF.

---

## 5. Llenar los parámetros

Los parámetros van en archivos de texto con extensión `.json`. Se abren y editan con el Bloc de notas.

<!-- CONFIRMAR AL FUSIONAR: con fraccionar.py habrá un solo archivo de parámetros y un asistente (--nuevo) que lo arma con preguntas. Confirmar si el archivo único lleva todos los parámetros en un mismo nivel o en secciones. -->
La forma más sencilla es dejar que el asistente te pregunte y arme el archivo:

```
python fraccionar.py --nuevo
```

Si prefieres hacerlo a mano, copia los archivos del ejemplo y cámbiales los valores:

- `ejemplos/parametros_lotificacion.json`: lo que decide la lotificación (lo usa `motor.py`).
- `ejemplos/parametros_planos.json`: lo que decide planos y memorias (lo usan `planos.py` y `memorias.py`).

Así se ve el de lotificación del ejemplo:

```json
{"proyecto": "EJEMPLO", "zona": "H4-U", "modo": "auto", "lote": {"frente": 6.0, "fondo": 20.0},
 "colectora": {"jerarquia": "subcolectora", "arroyo": 10.6, "banqueta": 1.2, "lados_banqueta": 2},
 "local": {"jerarquia": "local", "arroyo": 7.6, "banqueta": 1.2, "lados_banqueta": 2},
 "comercial_pct": 4.0, "manzana_min_lotes": 6, "variantes_organico": 3, "ptar": true}
```

Y el de planos:

```json
{"nombre_avenida": "AV. PRINCIPAL", "nombres": ["CALLE 1", "CALLE 2", "CALLE 3"],
 "pavimento": "empedrado", "geocelda": "base"}
```

Reglas para no romper el archivo:

- Los nombres de parámetro y los textos van entre **comillas dobles**: `"zona": "H4-U"`.
- Los números van sin comillas y con **punto decimal**: `6.0`, no `6,0`.
- Sí y no se escriben `true` y `false`, en minúsculas y sin comillas.
- Cada dato se separa del siguiente con una coma. **Después del último no va coma.**
- Solo escribe los parámetros que quieras cambiar. Los que no pongas toman su valor por omisión.

Los parámetros que casi siempre se cambian:

| Parámetro | Qué es | Ejemplo |
|---|---|---|
| `proyecto` | Nombre del fraccionamiento | `"LOMAS DEL VALLE"` |
| `zona` | Zona habitacional: `H1-U`, `H2-U`, `H3-U` o `H4-U` | `"H4-U"` |
| `lote` | Frente y fondo del lote tipo, en metros | `{"frente": 6.0, "fondo": 20.0}` |
| `comercial_pct` | Porcentaje del predio para comercio | `4.0` |
| `ptar` | Reserva sitio para planta de tratamiento | `true` |
| `pavimento` | `empedrado`, `adoquin`, `asfalto`, `concreto` o `hibrido` | `"empedrado"` |
| `geocelda` | `base`, `subbase` o `null` (sin geocelda) | `"base"` |
| `nombre_avenida` | Nombre de la avenida de ingreso | `"AV. DE LOS ENCINOS"` |
| `nombres` | Nombres de las calles, en orden | `["ROBLE", "FRESNO", "SABINO"]` |

La lista completa está en la [sección 8](#8-todos-los-parámetros).

---

## 6. Correr el programa con tu predio

Pon tu DXF y tus archivos de parámetros en una carpeta, por ejemplo `mi_predio` dentro de la carpeta del proyecto.

<!-- CONFIRMAR AL FUSIONAR: comando único fraccionar.py con el archivo de parámetros del usuario. -->
Con un solo comando:

```
python fraccionar.py mi_predio/parametros.json
```

O por pasos. En los pasos 2 y 3, el nombre del archivo `_estado.pkl` empieza con el nombre que pusiste en `proyecto` (los espacios se cambian por guiones bajos: `LOMAS DEL VALLE` da `LOMAS_DEL_VALLE_estado.pkl`).

```
python motor.py mi_predio/levantamiento.dxf --params mi_predio/lotificacion.json --out mi_predio/lot
```

```
python planos.py mi_predio/lot/LOMAS_DEL_VALLE_estado.pkl --out mi_predio/planos --dxf mi_predio/levantamiento.dxf --params mi_predio/planos.json
```

```
python memorias.py mi_predio/lot/LOMAS_DEL_VALLE_estado.pkl --out mi_predio/memorias --params mi_predio/planos.json
```

Evita espacios y acentos en los nombres de carpetas y archivos. Si los hay, encierra la ruta entre comillas: `"mi predio/levantamiento.dxf"`.

**Cuándo repetir cada paso**

| Si cambiaste... | Repite |
|---|---|
| El DXF, la zona, el lote, las secciones de calle, la cesión, el comercio | Los tres pasos |
| El pavimento, la geocelda, los nombres de calle, la dotación, los datos eléctricos, la lluvia, el CBR | Solo planos y memorias |

Si algo falla, ve a [Problemas frecuentes](problemas_frecuentes.md).

---

## 7. Abrir los resultados

<!-- CONFIRMAR AL FUSIONAR: estructura de salida de fraccionar.py (01_Planos_PDF, 02_Planos_DXF, 03_Memorias_de_calculo, 04_Cuadros_de_areas, RESUMEN), formato del RESUMEN y PDF único del juego de planos. -->
Con el comando único, la carpeta de salida queda así:

| Carpeta o archivo | Contenido | Con qué se abre |
|---|---|---|
| `RESUMEN` | Superficies, número de lotes y observaciones. **Empieza por aquí** | — |
| `01_Planos_PDF` | Los 11 planos y un PDF único con el juego completo | Lector de PDF |
| `02_Planos_DXF` | Los mismos planos para editar | AutoCAD |
| `03_Memorias_de_calculo` | 5 memorias en Word y el libro de cálculo en Excel | Word y Excel |
| `04_Cuadros_de_areas` | Cuadros de áreas en Excel | Excel |

Con los tres pasos por separado, cada paso deja sus archivos en la carpeta que indicaste con `--out`. Todos empiezan con el nombre del proyecto:

| Paso | Archivos |
|---|---|
| 1. `motor.py` | `_lotificacion.dxf`, `_lotificacion.png`, `_cos.png`, `_rasantes.png`, `_cuadros.xlsx`, `_resumen.json`, `_estado.pkl` |
| 2. `planos.py` | 11 planos, cada uno en `.dxf`, `.pdf` y `.png`, y `_memoria_calculo.xlsx` |
| 3. `memorias.py` | 5 memorias `.docx` y `_cuadros_de_areas.xlsx` |

Orden sugerido para revisar:

1. La imagen `_lotificacion.png`: ¿la traza tiene sentido?
2. Las **observaciones** (hoja OBSERVACIONES de `_cuadros.xlsx`): lo que el programa encontró y no pudo resolver solo.
3. El cuadro de superficies (hoja RESUMEN): ¿cumple cesión, vendible y vialidad?
4. Los planos en PDF.
5. Las memorias: lee siempre la sección final, **"Supuestos y pendientes que deben confirmarse"**.

El detalle de cada archivo está en [Cómo leer los resultados](como_leer_los_resultados.md).

---

## 8. Todos los parámetros

"Por omisión" es el valor que usa el programa si no escribes el parámetro.

### 8.1 Lotificación (archivo de `motor.py`)

**Datos generales**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `proyecto` | `"PREDIO"` | Nombre del fraccionamiento. Sale en rótulos y en el nombre de los archivos. Cámbialo siempre |
| `estado` | por confirmar <!-- CONFIRMAR AL FUSIONAR: valor por omisión --> | Estado de la República. Decide qué archivo de `normas/` se usa |
| `tipo_fraccionamiento` | por confirmar <!-- CONFIRMAR AL FUSIONAR: valor por omisión y valores válidos --> | Tipo de fraccionamiento según la norma del estado |
| `zona` | `"H4-U"` | Zona habitacional. Fija frente y superficie mínimos del lote (ver tabla abajo) |
| `modo` | `"auto"` | Tipo de traza. `auto` prueba varias y elige la de mejor puntaje. Otros valores: `ordenado` (malla recta), `hibrido` (malla curva paralela a una curva de nivel), `organico`, `urbanista`, `todos`. Déjalo en `auto` salvo que quieras forzar un estilo |
| `lote` | frente 6.0, fondo 15.0 | Medidas del lote tipo en metros. `frente_min` y `area_min` (opcionales) suben el mínimo de la zona; nunca lo bajan |
| `acceso` | sin valor | Coordenadas `[x, y]` del ingreso. Solo si no puedes marcar `SALIDA 1` en el DXF. Si lo capturas, manda sobre el dibujo |

Mínimos por zona que trae el programa (Jalisco; verifica contra `normas/` y el plan parcial de tu predio):

| Zona | Superficie mínima (m²) | Frente mínimo (m) | COS | CUS | Viviendas por hectárea, máximo |
|---|---|---|---|---|---|
| H1-U | 600 | 20 | 0.4 | 0.8 | 10 |
| H2-U | 300 | 10 | 0.6 | 1.2 | 19 |
| H3-U | 140 | 8 | 0.7 | 1.4 | 39 |
| H4-U | 90 | 6 | 0.8 | 1.6 | 58 |

**Calles**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `colectora` | subcolectora, arroyo 10.6, banqueta 1.2, 2 lados | Sección de la avenida de ingreso. `jerarquia` puede ser `colectora`, `colectora menor`, `subcolectora`, `local` o `tranquilizada`. Cámbiala si el municipio pide otra sección |
| `local` | local, arroyo 7.6, banqueta 1.2, 2 lados | Sección de las calles. El programa observa si la banqueta es menor a 2.50 m |
| `manzana_largo` | 180.0 | Largo máximo de manzana, en metros |
| `manzana_min_lotes` | 10 | Lotes mínimos para que un grupo tenga número de manzana propio. Los grupos más chicos (remates, esquinas) se suman a la manzana vecina |
| `radio_esquina` | 5.0 | Radio de las esquinas, en metros |
| `radio_retorno` | 10.2 | Radio del retorno de las cerradas, en metros |
| `retorno_largo_max` | 150.0 | Largo máximo de una calle cerrada, en metros |
| `retorno_lotes` | `"recto"` | Forma de los lotes en el remate del retorno |
| `retorno_lotes_n` | 4 | Número de lotes en el remate del retorno |
| `frente_retorno_factor` | 1.25 | Cuánto más ancho es el frente de los lotes de retorno respecto al lote tipo |
| `pend_max_local` | 10.0 | Pendiente máxima de calle local, en % |
| `pend_min` | 0.5 | Pendiente mínima de rasante para que el agua corra, en % |
| `lotes_en_colectora` | `true` | Permite lotes con frente a la avenida |
| `lotes_en_ligas` | `true` | Permite lotes con frente a las calles de liga |
| `capa_afectacion` | `"AFECT\|VIAL-EXIST\|VIALIDAD-EXIST"` | Palabras que identifican la capa de vialidad existente |
| `afectacion_seccion` | 20.0 | Sección que se reserva a la vialidad existente, en metros |
| `lotes_en_afectacion` | `true` | Permite lotes con frente a la vialidad existente |

**Áreas**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `cesion_pct` | 16.0 | Porcentaje de cesión sobre el área bruta. Cámbialo según la norma de tu estado y tipo de fraccionamiento |
| `cesion_ubicacion` | `"auto"` | Dónde nace el parque principal. `auto`: al remate del eje de ingreso. `restriccion`: junto al cauce. También acepta coordenadas `[x, y]` |
| `cesion_min_poligono` | 60.0 | Un polígono de cesión menor a esto (m²) se integra al vecino y la cesión se repone junto a un parque |
| `comercial_pct` | 0.0 | Porcentaje del predio para comercio |
| `meta_vendible` | `[56.0, 65.0]` | Intervalo deseado de área vendible, en %. Fuera de él, el cuadro marca REVISAR |
| `meta_vialidad` | `[19.0, 23.0]` | Intervalo deseado de vialidad, en % |
| `ptar` | `false` | Reserva sitio para planta de tratamiento |
| `ptar_m2` | 600.0 | Superficie del sitio de la planta, en m² |
| `infra_pct` | 1.0 | Porcentaje que se busca para infraestructura |
| `infra_max_pct` | 0.5 | Tope de infraestructura, en % del área bruta. Manda sobre el anterior |
| `casa_club_cada` | sin valor | Una casa club por cada tantos lotes. Sin valor: 80 lotes en H3-U y H4-U, 40 en las demás |
| `casa_club_sep` | 110.0 | Separación entre casas club, en metros |
| `senderos_pct` | 6.0 | Porcentaje para franjas verdes con sendero |
| `sendero_cada` | 150.0 | Una franja verde cada tantos metros |
| `estac_fondo` | 5.5 | Fondo del estacionamiento dentro de la cesión, en metros |

**Depuración de lotes** (criterios de proyecto, no de reglamento)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `lote_area_max_factor` | 2.25 | Tope de superficie de lote, en veces el lote tipo. El que lo rebasa se parte si su frente da para dos |
| `lote_excedente_a_cesion` | `true` | Si el lote de más no se puede partir, su fondo excedente pasa a la cesión vecina y la misma superficie sale de un parque como lote con frente a calle |
| `lote_fondo_max` | 30.0 | Fondo a partir del cual un lote se reporta como observación, en metros |
| `fondo_max_factor` | 1.35 | Cuánto puede crecer el fondo de un lote respecto al tipo al llenar la manzana |

**Cauces y restricciones**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `capa_restriccion` | `"ARROYO\|CAUCE\|RESTRIC\|SERVID\|FEDERAL"` | Palabras que identifican la capa de cauces |
| `franja_restriccion` | 10.0 | Franja que se respeta por lado, en metros. Ajústala a la delimitación oficial |
| `cauce_semiancho` | 10.0 | Semiancho que se le da a un cauce dibujado por su eje, en metros |

**Lectura del DXF** (solo si tus capas tienen otros nombres)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `capa_poligono` | sin valor | Nombre (o parte del nombre) de la capa del lindero, si no es de las reconocidas |
| `capa_curvas` | sin valor | Si lo capturas, solo esa capa se toma como curvas de nivel. Útil cuando hay dibujo de apoyo con elevación |
| `capa_cotas` | sin valor | Si lo capturas, solo los puntos de esa capa se toman como cotas |
| `salida_texto_radio` | 25.0 | Distancia máxima, en metros, entre una marca de salida y el texto que le da número |
| `celda` | sin valor | Tamaño de la malla del terreno, en metros. Sin valor se calcula solo (entre 1.5 y 6 m, según el tamaño del predio) |

**Rasantes y terracerías**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `rasante_sin_columpios` | `true` | Evita puntos bajos dentro de un tramo |
| `rasante_nivelacion_max` | 4.0 | Cuánto puede subir la rasante, en metros, para quitar un punto bajo |
| `rasante_piv_min` | 60.0 | Largo mínimo de tramo, en metros, para permitir un quiebre intermedio de pendiente |
| `vel_local`, `vel_avenida` | 30.0 y 40.0 | Velocidad de proyecto en km/h. De ella sale el K de las curvas verticales |
| `kv_cresta`, `kv_columpio`, `kv_cresta_avenida`, `kv_columpio_avenida` | sin valor | K mínimo de curva vertical. Sin valor sale de la tabla de la SCT según la velocidad. Si capturas un número, manda el tuyo |
| `cv_min` | 20.0 | Longitud mínima de curva vertical, en metros |
| `quiebre_tol` | 0.5 | Quiebre de pendiente en cruce, en %, que no pide curva vertical |
| `meseta_largo` | 6.0 | Meseta antes de desembocar en la avenida, en metros |
| `talud` | 1.5 | Talud de corte y terraplén (horizontal por 1 vertical). Confírmalo con mecánica de suelos |
| `altura_max_talud` | 3.0 | Altura de corte o terraplén, en metros, a partir de la cual se observa que hace falta muro |
| `despalme` | 0.20 | Espesor de despalme, en metros. Supuesto: mecánica de suelos |
| `abundamiento` | 1.25 | m³ sueltos por m³ en banco. Supuesto: mecánica de suelos |
| `compactacion` | 0.90 | m³ compactos por m³ en banco. Supuesto: mecánica de suelos |

**Ajuste fino del trazo.** Gobiernan cómo busca el programa las trazas. Normalmente no se tocan.

| Parámetro | Por omisión | Qué es |
|---|---|---|
| `variantes_organico` | 4 | Cuántas variantes de traza orgánica prueba. Menos variantes, corrida más corta |
| `fases` | 3 | Cuántos corrimientos de la malla prueba por orientación. Menos, corrida más corta |
| `semilla` | 1 | Número de arranque de la traza orgánica. Cambiarlo da otra variante |
| `organico` | 0.6 | Qué tanto se curva la traza orgánica |
| `despeje_acceso` | 60.0 | Radio alrededor del ingreso, en metros, donde solo corre el eje de entrada |
| `circuito_max_ha` | 5.0 | Predios mayores a esto, en hectáreas, no usan la traza de circuito |
| `redondeo_circuito` | 15.0 | Radio de las esquinas del circuito, en metros |
| `glorieta_radio` | 14.0 | Radio de la glorieta, en metros |
| `bulevar_largo_max` | 160.0 | Largo máximo del eje de ingreso antes de rematar, en metros |
| `retorno_largo_ladera` | 280.0 | Largo de referencia de las cerradas en ladera, en metros |
| `rampa_cada_factor` | 1.7 | Separación entre calles de liga (rampas) en ladera, en veces el largo anterior |
| `rampa_extremo`, `rampa_extremo_holgura` | `false`, 30.0 | Agrega una segunda rampa cerca del extremo para volver calles de paso las cerradas muy largas |
| `tren_extra`, `tren_extra_min`, `tren_extra_liga_max` | `true`, 45.0, 160.0 | Agrega calles en las zonas que quedaron sin servir |
| `franja_servicio`, `franja_desnivel`, `franja_alcance` | 3.0, 1.0, 130.0 | Franja de servicio en el lindero bajo, por donde corre el colector cuando el terreno lo pide |
| `sendero_lotes_min` | 2.0 | Ancho mínimo de una franja verde, en veces el frente del lote |
| `residual_min_acd` | 400.0 | Un sobrante mayor a esto, en m², se cuenta como cesión |

### 8.2 Planos y memorias (archivo de `planos.py` y `memorias.py`)

**Nombres**

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `nombres` | CALLE 1, CALLE 2... | Lista de nombres de calle, en el orden CALLE 1, CALLE 2... Si faltan nombres, las calles restantes conservan su número |
| `nombre_avenida` | `"AV. PRINCIPAL"` | Nombre de la avenida de ingreso. Hoy solo se aplica si también capturas `nombres` |

**Pavimento** (confirmar todo con mecánica de suelos)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `pavimento` | `"empedrado"` | `empedrado`, `adoquin`, `asfalto`, `concreto` o `hibrido` (huellas de concreto con empedrado) |
| `geocelda` | `"base"` | Capa donde va la geocelda: `base`, `subbase` o `null` para no usarla |
| `geocelda_factor` | 1.3 | Factor de mejora de la capa con geocelda. Lo define el fabricante |
| `geocelda_altura` | 0.15 | Altura de la celda, en metros |
| `esal` | `[200000, 50000]` | Tránsito de diseño en ejes equivalentes: avenida y calle local. Sustitúyelo con el aforo |
| `cbr` | 5.0 | CBR de la subrasante, en %. Sustitúyelo con mecánica de suelos |
| `confiabilidad_zr`, `so`, `dpsi` | −0.674, 0.45, 2.2 | Datos del método AASHTO 93 para pavimento flexible |
| `mr_concreto`, `fc_concreto`, `k_subrasante`, `j_transferencia`, `cd_drenaje`, `so_rigido`, `po_rigido`, `pt`, `losa_min` | 42, 300, 140, 3.8, 1.0, 0.35, 4.5, 2.0, 0.15 | Datos del método AASHTO 93 para pavimento de concreto |
| `base_max`, `subbase_max`, `paso_capa` | 0.30, 0.40, 0.05 | Topes y paso, en metros, al engrosar base y subbase |
| `bombeo` | 2.0 | Pendiente transversal del arroyo, en % |

**Agua potable** (confirmar con el organismo operador)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `hab_viv` | 5.0 | Habitantes por vivienda |
| `dotacion` | 300.0 | Litros por habitante al día. Sale de la factibilidad |
| `cvd`, `cvh` | 1.40, 1.55 | Coeficientes de variación diaria y horaria |
| `carga_fuente` | 15.0 | Carga del tanque supuesto en el punto alto, en metros. Sustitúyelo con el punto y presión de conexión reales |
| `pres_min`, `pres_max` | 10.0, 50.0 | Presiones admisibles, en metros de columna de agua |
| `vrp_salida` | 20.0 | Presión a la salida de la válvula reductora |
| `hw_c` | 150.0 | Coeficiente de Hazen-Williams de la tubería |
| `v_ap` | 1.5 | Velocidad máxima para elegir diámetro, en m/s |
| `diam_ap` | 0.076 a 0.305 | Diámetros disponibles, en metros |

**Drenaje sanitario** (confirmar con el organismo operador)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `aportacion` | 0.80 | Fracción de la dotación que llega al drenaje |
| `manning` | 0.010 | Rugosidad de la tubería |
| `seguridad` | 1.5 | Coeficiente de seguridad del gasto |
| `q_min` | 1.5 | Gasto mínimo por tramo, en l/s |
| `llenado_max` | 0.80 | Tirante máximo respecto al diámetro |
| `v_min_ds`, `v_max_ds` | 0.30, 5.0 | Velocidades mínima y máxima, en m/s |
| `s_min` | 0.004 | Pendiente mínima de tubería |
| `colchon` | 0.90 | Colchón mínimo sobre el tubo, en metros |
| `prof_max` | 5.5 | Profundidad máxima de pozo, en metros |
| `tramo_max` | 80.0 | Distancia máxima entre pozos, en metros |
| `diam_ds` | 0.25 a 0.61 | Diámetros disponibles, en metros |
| `contra`, `contra_tol` | 60.0, 2.0 | Cómo elige la red su camino a la descarga: `contra` castiga los tramos que irían cuesta arriba; `contra_tol` es cuánto puede subir el terreno, en metros, sin dejar de ir por gravedad |
| `ef_bomba`, `d_imp`, `diam_imp`, `v_imp_min`, `v_imp_max`, `arranques_max`, `celeridad`, `pres_trabajo_imp` | 0.6, 0.100, 0.100 a 0.300, 0.6, 1.5, 6, 400, 100 | Cárcamos de bombeo y líneas a presión, cuando se necesitan |

**Pluvial** (confirmar con la curva de lluvia oficial)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `i_lluvia` | 80.0 | Intensidad de lluvia de diseño, en mm/h. **No sale de una curva**: léela de la curva intensidad-duración-periodo de retorno de tu localidad |
| `tr_pluvial`, `dur_lluvia` | 10, 10 | Periodo de retorno (años) y duración (minutos) con los que se lee la intensidad |
| `c_esc` | 0.75 | Coeficiente de escurrimiento |

**Eléctrico** (confirmar con CFE)

| Parámetro | Por omisión | Qué es y cuándo cambiarlo |
|---|---|---|
| `kva_viv` | 1.5 | Demanda por vivienda, en kVA. La fija CFE |
| `coinc` | 1.0 en todos los escalones | Tabla de factor de coincidencia: pares `[viviendas desde, factor]`. Viene sin reducción hasta que captures la de CFE |
| `kva_trafo` | 100.0 | Capacidad máxima de transformador admitida, en kVA |
| `kvas_trafo` | 25, 37.5, 50, 75, 100 | Capacidades disponibles. Se elige la menor que cumple |
| `carga_trafo` | 0.80 | Carga máxima del transformador, como fracción |
| `dv_max` | 3.0 | Caída de tensión máxima en baja tensión, en % |
| `cables_bt` | Al XLP 1/0, 3/0 y 350 kcmil | Cables de baja tensión: nombre, resistencia (ohm/km) y capacidad (A). Las capacidades de 120, 155 y 250 A son de referencia para aluminio a 75 °C: confírmalas con la NOM-001-SEDE y los factores de agrupamiento y temperatura |
| `fp`, `x_bt`, `v_bt` | 0.90, 0.14, 240 | Factor de potencia, reactancia (ohm/km) y tensión de baja tensión |
| `max_acom_reg`, `long_acom_max` | 4, 15.0 | Acometidas por registro y largo máximo de acometida, en metros |
| `kv_mt`, `r_mt`, `x_mt` | 23.0, 0.69, 0.17 | Tensión (kV) y datos del conductor de media tensión |
| `w_lum` | 60.0 | Potencia de cada luminaria, en watts |
| `sep_lum` | 30.0 | Separación máxima entre postes de alumbrado, en metros |
| `v_al`, `dv_al_max`, `cables_al` | 240, 3.0, Al XLP 6, 4 y 2 AWG | Tensión, caída máxima y cables de los circuitos de alumbrado |

Los valores por omisión se leyeron del código: diccionario `DEF` de `motor.py`, y `DEF`, `DEF_VIAL` y `DEF_RE` de `planos.py`.
