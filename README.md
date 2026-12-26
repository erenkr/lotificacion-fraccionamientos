# Lotificación y planos de fraccionamiento

Programas en Python que, a partir de un DXF con el polígono del predio y sus curvas de nivel, generan un anteproyecto de fraccionamiento habitacional con criterios de Jalisco:

1. **Lotificación**: vialidades, manzanas, lotes, áreas de cesión, comercio, infraestructura y cuadro de áreas.
2. **Planos de urbanización**: lotificación, vialidades, rasantes, cesiones, drenaje sanitario, agua potable, media tensión, baja tensión, alumbrado, escurrimientos y pavimentos, en DXF, PDF y PNG.
3. **Memorias de cálculo y cuadros de áreas**: memorias en Word y cuadros en Excel con fórmulas.

## Ejemplo

Resultado sobre el predio de muestra incluido en `ejemplos/predio_ejemplo.dxf` (un terreno inventado de 9.4 hectáreas): 385 lotes H4-U, 16 % de cesión.

![Lotificación del predio de ejemplo](docs/lotificacion.jpg)

![Red de baja tensión del predio de ejemplo](docs/baja_tension.jpg)

## Aviso

Esto es una herramienta de **anteproyecto**. Los resultados son un punto de partida y deben ser revisados, corregidos y firmados por los profesionales responsables antes de cualquier trámite u obra. En particular:

- Los parámetros de cálculo (dotación, habitantes por vivienda, kVA por vivienda, intensidad de lluvia, CBR, tránsito) son valores por omisión y deben sustituirse con las factibilidades del organismo operador y de CFE, y con el estudio de mecánica de suelos.
- La capacidad de conducción de los cables de baja tensión (120, 155 y 250 A) es un valor de referencia para aluminio a 75 °C; debe confirmarse con la NOM-001-SEDE y los factores de agrupamiento y temperatura.
- Las terracerías pueden resultar altas en predios con ladera, porque la traza usa calles rectas.
- No genera perfiles de drenaje ni detalles constructivos.
- En predios chicos, el pie de plano puede encimarse con los cuadros largos (pozos de visita, rasantes); hay que reacomodarlo en el DXF.

## Instalación

Requiere Python 3.10 o posterior.

```bash
pip install -r requirements.txt
```

## Qué debe traer el DXF

- **Polígono del predio**: una polilínea cerrada. Se reconoce por el nombre de la capa (POLIGONO, LINDERO, LIMITE, PREDIO, TERRENO) o, si no hay, se toma la polilínea cerrada más grande.
- **Curvas de nivel**: polilíneas con elevación, o puntos con cota.
- **Acceso** (opcional): un punto, círculo o bloque en una capa que contenga ACCESO o ENTRADA.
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
