# Lotificación y planos de fraccionamiento

Herramienta que toma el levantamiento de un predio (un archivo DXF con el lindero y las curvas de nivel) y arma un **anteproyecto de fraccionamiento habitacional**: lotifica, dibuja los planos de urbanización y escribe las memorias de cálculo y los cuadros de áreas.

Está pensada para ingenieros civiles, arquitectos y urbanistas. No hace falta saber programar: se copian unos cuantos comandos y se llena un archivo de parámetros.

## Qué hace y qué no hace

**Sí hace**

- Traza vialidades, manzanas, lotes, áreas de cesión, comercio e infraestructura, y prueba varias trazas para quedarse con la mejor.
- Entrega 11 planos (lotificación, vialidades, rasantes, cesiones, drenaje sanitario, agua potable, media tensión, baja tensión, alumbrado, escurrimientos y pavimentos) en DXF, PDF y PNG.
- Entrega 5 memorias de cálculo en Word y los cuadros de áreas y el libro de cálculo en Excel, con fórmulas.
- Marca cada revisión como CUMPLE o REVISAR y lista las observaciones que encontró.

**No hace**

- No sustituye al proyecto ejecutivo ni a los responsables que lo firman.
- No dibuja perfiles de drenaje ni detalles constructivos.
- No diseña colectores pluviales, planta de tratamiento, tanque, protecciones eléctricas ni sistema de tierras.
- No liga sola una segunda salida a la red vial: la registra y la reporta.

## Aviso de alcance

Esto es una herramienta de **anteproyecto**. Los resultados son un punto de partida. Deben ser revisados, corregidos y firmados por los profesionales responsables antes de cualquier trámite u obra.

Varios datos de cálculo son **valores por omisión** (dotación, habitantes por vivienda, kVA por vivienda, lluvia, CBR, tránsito). Hay que sustituirlos con:

- la factibilidad del organismo operador de agua,
- la factibilidad de CFE,
- el estudio de mecánica de suelos,
- la curva de lluvia oficial, y
- la norma estatal y municipal que aplique al predio.

La lista completa, con el origen de cada dato, está en [Cómo leer los resultados](docs/como_leer_los_resultados.md#supuestos-que-debes-sustituir).

<!-- CONFIRMAR AL FUSIONAR: normativa por estado. Hoy el código trae fijos los criterios de Jalisco (tabla ZONAS de motor.py). Cuando entre la carpeta normas/ con un JSON por estado y los parámetros "estado" y "tipo_fraccionamiento", ajustar el párrafo siguiente con la lista real de estados. -->
Los criterios de zona (frente y superficie mínimos de lote) que trae el programa son los de Jalisco. La normativa por estado (Jalisco, Nayarit, Querétaro, Chihuahua y otros) vive en la carpeta `normas/`, un archivo por estado.

## Qué entrega

Resultado sobre el predio de muestra incluido (`ejemplos/predio_ejemplo.dxf`, un terreno inventado de 9.4 hectáreas): 393 lotes H4-U y 16 % de cesión.

**Lotificación**

![Lotificación del predio de ejemplo](docs/lotificacion.jpg)

**Rasantes y perfiles**

![Rasantes del predio de ejemplo](docs/rasantes.jpg)

**Drenaje sanitario**

![Drenaje sanitario del predio de ejemplo](docs/drenaje.jpg)

**Baja tensión**

![Red de baja tensión del predio de ejemplo](docs/baja_tension.jpg)

## Inicio rápido con el ejemplo

Necesitas Python 3.10 o posterior. Si nunca lo has instalado, sigue primero la [Guía de uso](docs/guia_de_uso.md#1-instalar), que lo explica desde cero para Windows.

1. Descarga el proyecto y descomprímelo.
2. Abre una terminal dentro de la carpeta del proyecto.
3. Instala lo necesario (una sola vez):

```
pip install -r requirements.txt
```

4. Corre el ejemplo:

<!-- CONFIRMAR AL FUSIONAR: comando único fraccionar.py. Confirmar el nombre del archivo de parámetros del ejemplo y la forma exacta de llamarlo. Si no entra, borrar este bloque y dejar solo los tres comandos de abajo. -->
```
python fraccionar.py ejemplos/parametros_ejemplo.json
```

Tarda de 5 a 7 minutos. Al terminar, abre la carpeta de salida: los planos están en `01_Planos_PDF`, las memorias en `03_Memorias_de_calculo` y los cuadros en `04_Cuadros_de_areas`. Empieza por el archivo RESUMEN.

Para tu propio predio:

<!-- CONFIRMAR AL FUSIONAR: opciones --revisar y --nuevo de fraccionar.py (nombres y forma de uso). -->
```
python fraccionar.py --revisar mi_predio.dxf
python fraccionar.py --nuevo
```

El primero revisa tu DXF antes de trabajar. El segundo te hace las preguntas y arma el archivo de parámetros.

### Uso avanzado: los tres pasos por separado

Los tres programas originales siguen funcionando. Sirven para repetir solo una parte (por ejemplo, volver a sacar planos con otro pavimento sin lotificar de nuevo).

```
python motor.py ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_lotificacion.json --out salida/lot
```

```
python planos.py salida/lot/EJEMPLO_estado.pkl --out salida/planos --dxf ejemplos/predio_ejemplo.dxf --params ejemplos/parametros_planos.json
```

```
python memorias.py salida/lot/EJEMPLO_estado.pkl --out salida/memorias --params ejemplos/parametros_planos.json
```

El primer paso (lotificación) tarda de 3 a 5 minutos con el ejemplo. El segundo (planos), cerca de minuto y medio. El tercero (memorias), unos segundos.

El primer paso deja un archivo `_estado.pkl` que usan los otros dos. **Abre solo los que generaste tú, nunca uno que te manden**: un archivo de ese tipo hecho por otra persona puede ejecutar instrucciones en tu equipo.

## Guías

| Guía | Para qué sirve |
|---|---|
| [Guía de uso](docs/guia_de_uso.md) | Instalar, preparar el DXF en AutoCAD, llenar los parámetros y correr el programa, paso a paso |
| [Cómo leer los resultados](docs/como_leer_los_resultados.md) | Qué es cada plano, memoria y hoja de Excel; qué significan CUMPLE y REVISAR; qué supuestos debes sustituir |
| [Problemas frecuentes](docs/problemas_frecuentes.md) | Qué hacer cuando algo falla y qué mandar al pedir ayuda |
| [Reglas de diseño](docs/reglas_de_diseno.md) | Qué reglas aplica el programa, cuáles vienen de norma y cuáles son criterio ajustable |

También hay una plantilla para AutoCAD con las capas ya creadas: [`ejemplos/plantilla_predio.dxf`](ejemplos/plantilla_predio.dxf).

## Archivos del proyecto

| Archivo | Contenido |
|---|---|
| `motor.py` | Lotificación |
| `trazo_organico.py` | Lectura del DXF y funciones de trazo que usa `motor.py` |
| `planos.py` | Planos de urbanización y libro de cálculo en Excel |
| `memorias.py` | Memorias en Word y cuadros de áreas en Excel |
| `revisar_laminas.py` | Comprueba que en los planos ningún cuadro, nota o pie se encime |
| `ejemplos/` | Predio de muestra, sus parámetros y la plantilla de capas |
| `docs/` | Guías e imágenes |

## Pruebas

Para quien modifica el programa:

```bash
pip install pytest
python -m pytest            # pruebas rápidas (segundos)
python -m pytest -m slow    # regresión completa: lotificación del ejemplo y revisión de las 11 láminas
```

`python revisar_laminas.py` recibe los mismos argumentos que `planos.py` y avisa si algún cuadro o el pie de plano se enciman.

Para proponer cambios, lee [CONTRIBUTING.md](CONTRIBUTING.md). El historial está en [CHANGELOG.md](CHANGELOG.md).

## Licencia

MIT. Ver el archivo `LICENSE`.
