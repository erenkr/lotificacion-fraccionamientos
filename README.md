# Lotificación y planos de fraccionamiento

Programas en Python que, a partir de un DXF con el polígono del predio y sus curvas de nivel, generan un anteproyecto de fraccionamiento habitacional con criterios de Jalisco:

1. **Lotificación**: vialidades, manzanas, lotes, áreas de cesión, comercio, infraestructura y cuadro de áreas.
2. **Planos de urbanización**: lotificación, vialidades, rasantes, cesiones, drenaje sanitario, agua potable, media tensión, baja tensión, alumbrado, escurrimientos y pavimentos, en DXF, PDF y PNG.
3. **Memorias de cálculo y cuadros de áreas**: memorias en Word y cuadros en Excel con fórmulas.

## Ejemplo

Resultado sobre el predio de muestra incluido en `ejemplos/predio_ejemplo.dxf` (un terreno inventado de 9.4 hectáreas): 393 lotes H4-U, 16 % de cesión.

![Lotificación del predio de ejemplo](docs/lotificacion.jpg)

![Red de baja tensión del predio de ejemplo](docs/baja_tension.jpg)

![Drenaje sanitario del predio de ejemplo](docs/drenaje.jpg)

![Rasantes del predio de ejemplo](docs/rasantes.jpg)

## Aviso

Esto es una herramienta de **anteproyecto**. Los resultados son un punto de partida y deben ser revisados, corregidos y firmados por los profesionales responsables antes de cualquier trámite u obra. En particular:

- Los parámetros de cálculo (dotación, habitantes por vivienda, kVA por vivienda, intensidad de lluvia, CBR, tránsito) son valores por omisión y deben sustituirse con las factibilidades del organismo operador y de CFE, y con el estudio de mecánica de suelos.
- La capacidad de conducción de los cables de baja tensión (120, 155 y 250 A) es un valor de referencia para aluminio a 75 °C; debe confirmarse con la NOM-001-SEDE y los factores de agrupamiento y temperatura.
- Las terracerías pueden resultar altas en predios con ladera, porque la traza usa calles rectas.
- Las terracerías se calculan a subrasante, con despalme, abundamiento y compactación como supuestos editables; el pavimento se dimensiona por tipo de calle con AASHTO 93. El coeficiente estructural del empedrado (0.12) y el del adoquín no tienen fuente: deben confirmarse con mecánica de suelos.
- La demanda eléctrica admite una tabla de factor de coincidencia, que viene en 1.00 (sin reducción) hasta que se capture la de la factibilidad de CFE.
- No genera perfiles de drenaje ni detalles constructivos.

## Instalación

Requiere Python 3.10 o posterior.

```bash
pip install -r requirements.txt
```

## Qué debe traer el DXF

- **Polígono del predio**: una polilínea cerrada. Se reconoce por el nombre de la capa (POLIGONO, LINDERO, LIMITE, PREDIO, TERRENO) o, si no hay, se toma la polilínea cerrada más grande.
- **Curvas de nivel**: polilíneas con elevación, o puntos con cota.
- **Polígono sin capa propia**: si no hay capa de polígono, se toma la polilínea cerrada sin elevación más grande; una polilínea cerrada con elevación se considera curva de nivel y nunca se usa como predio. Al correr, el programa avisa qué capa eligió y cuántas entidades omitió.
- **Salidas** (marcarlas antes de iniciar el proyecto): un punto, círculo, bloque o texto sobre el lindero, en una capa cuyo nombre contenga SALIDA, ACCESO o ENTRADA. El número distingue cada una y puede ir en el nombre de la capa (`SALIDA 1`, `SALIDA 2`), en el nombre del bloque o en un texto junto a la marca (`SALIDA 2`).
  - `SALIDA 1` es el ingreso principal: de ahí parte el eje vial único. Una sola marca sin número se toma como SALIDA 1.
  - `SALIDA 2` se registra en el resumen (`salidas`) y en el estado, se dibuja en el DXF (capa SALIDAS) y en el PNG, y genera una observación con su distancia a la vialidad más cercana. El programa no la liga sola a la red vial: el tramo de liga lo define el proyectista.
  - Sin marcas, el ingreso se toma del parámetro `acceso` o del punto medio del lado más largo.
- **Cauces y restricciones** (opcional): capas que contengan ARROYO, CAUCE, RESTRIC, SERVID o FEDERAL. Se respeta una franja de 10 m.

Unidades en metros. Un DWG hay que guardarlo antes como DXF.

## Uso

```bash
# 1. Lotificación
python motor.py ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_lotificacion.json --out salida/lot

# 2. Planos (usa el archivo _estado.pkl que deja el paso 1)
python planos.py salida/lot/EJEMPLO_estado.pkl --out salida/planos \
    --dxf ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_planos.json

# 3. Memorias de cálculo y cuadros de áreas
python memorias.py salida/lot/EJEMPLO_estado.pkl --out salida/memorias \
    --params ejemplos/parametros_planos.json
```

El paso 1 deja un archivo `_estado.pkl` que usan los pasos 2 y 3. Es un archivo pickle de Python: abre solo los que generaste tú, nunca uno que te manden, porque un pickle ajeno puede ejecutar código en tu equipo.

El paso 1 tarda unos tres minutos con el predio de ejemplo; el paso 2, cerca de un minuto.

## Parámetros principales

**Lotificación** (`ejemplos/parametros_lotificacion.json`)

| Parámetro | Significado |
|---|---|
| `proyecto` | Nombre del fraccionamiento |
| `zona` | H1-U, H2-U, H3-U o H4-U (fija frente y superficie mínimos) |
| `lote` | Frente y fondo del lote tipo, en metros |
| `colectora`, `local` | Sección de la avenida y de las calles |
| `comercial_pct` | Porcentaje de área comercial |
| `ptar` | Reserva sitio para planta de tratamiento |
| `lote_area_max_factor` | Tope de superficie de lote, en veces el lote tipo (2.25 por omisión; criterio de proyecto, no de reglamento). El lote que lo rebasa se parte si su frente da para dos lotes |
| `lote_excedente_a_cesion` | Si el lote de más no se puede partir, su fondo excedente pasa a la cesión colindante y la misma superficie sale de un parque como lote con frente a calle (verdadero por omisión) |
| `lote_fondo_max` | Fondo a partir del cual un lote se reporta como observación (30 m por omisión) |
| `cesion_min_poligono` | Superficie mínima de un polígono de cesión (60 m² por omisión); los menores se integran al lote o comercio vecino y la cesión se repone para conservar el porcentaje |

El resto de valores por omisión está en el diccionario `DEF` al inicio de `motor.py`.

**Planos y memorias** (`ejemplos/parametros_planos.json`)

| Parámetro | Significado |
|---|---|
| `nombre_avenida`, `nombres` | Nombres de la avenida y de las calles |
| `pavimento` | empedrado, adoquin, asfalto, concreto o hibrido |
| `geocelda` | Capa donde se coloca la geocelda, si lleva |

El resto está en `DEF` al inicio de `planos.py` (dotación, Manning, diámetros, transformadores, caída de tensión, lluvia, tránsito, CBR).

## Reglas que aplica

- Cesión para destinos del 16 % del área bruta; todo lo verde cuenta como cesión.
- Frente y superficie mínimos por zona, según el Reglamento Estatal de Zonificación de Jalisco.
- Un solo eje vial en el ingreso, calles cerradas con retorno de remate recto; el retorno deja 9 m de radio de arroyo.
- Franja de 10 m junto a cauces y cuerpos de agua.
- Casa club colindando con área de cesión.
- Infraestructura limitada al 0.5 % del área.
- Todas las redes (agua, drenaje, media y baja tensión, alumbrado) corren solo por vialidad o área de cesión, nunca sobre lotes.
- Rasantes sin cambios de sentido dentro de un tramo, con curvas verticales en los quiebres; la avenida usa curvas más largas que las calles locales (K de 4 en cresta y 9 en columpio contra 3 y 6; valores de referencia por confirmar con la norma aplicable).
- Los cadenamientos a cada 20 m aparecen solo en el plano de rasantes.

## Archivos

| Archivo | Contenido |
|---|---|
| `motor.py` | Lotificación |
| `trazo_organico.py` | Lectura del DXF y funciones de trazo que usa `motor.py` |
| `planos.py` | Planos de urbanización y libro de cálculo en Excel |
| `memorias.py` | Memorias en Word y cuadros de áreas en Excel |

## Pruebas

```bash
pip install pytest
python -m pytest            # pruebas rápidas (segundos)
python -m pytest -m slow    # regresión completa: lotificación del ejemplo y revisión de las 11 láminas
```

`python revisar_laminas.py` recibe los mismos argumentos que `planos.py` y avisa si algún cuadro o el pie de plano se enciman.

## Licencia

MIT. Ver el archivo `LICENSE`.
