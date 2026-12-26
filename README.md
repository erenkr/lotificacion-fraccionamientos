# Lotificación y planos de fraccionamiento

Herramienta que toma el levantamiento de un predio (un archivo DXF con el lindero y las curvas de nivel) y arma un **anteproyecto de fraccionamiento habitacional**: lotifica, dibuja los planos de urbanización y escribe las memorias de cálculo y los cuadros de áreas.

Está pensada para ingenieros civiles, arquitectos y urbanistas. No hace falta saber programar: se copian unos cuantos comandos y se llena un archivo de parámetros.

## Qué hace y qué no hace

**Sí hace**

- Traza vialidades, manzanas, lotes, áreas de cesión, comercio e infraestructura, y prueba varias trazas para quedarse con la mejor.
- Entrega 12 planos (lotificación, vialidades, rasantes, cesiones, drenaje sanitario, agua potable, media tensión, baja tensión, alumbrado, escurrimientos y pavimentos) en lámina estándar y escala normalizada, en DXF y PDF, y un PDF único con el juego completo.
- Entrega 5 memorias de cálculo en Word y los cuadros de áreas y el libro de cálculo en Excel, con fórmulas.
- Marca cada revisión como CUMPLE o REVISAR y lista las observaciones que encontró.

**No hace**

- No sustituye al proyecto ejecutivo ni a los responsables que lo firman.
- No dibuja perfiles de drenaje ni detalles constructivos.
- No diseña colectores pluviales, planta de tratamiento, tanque, protecciones eléctricas ni sistema de tierras.
- No garantiza la liga de una segunda salida: la intenta y, si cuesta demasiados lotes, la descarta y lo explica.

## Aviso de alcance

Esto es una herramienta de **anteproyecto**. Los resultados son un punto de partida. Deben ser revisados, corregidos y firmados por los profesionales responsables antes de cualquier trámite u obra.

Varios datos de cálculo son **valores por omisión** (dotación, habitantes por vivienda, kVA por vivienda, lluvia, CBR, tránsito). Hay que sustituirlos con:

- la factibilidad del organismo operador de agua,
- la factibilidad de CFE,
- el estudio de mecánica de suelos,
- la curva de lluvia oficial, y
- la norma estatal y municipal que aplique al predio.

La lista completa, con el origen de cada dato, está en [Cómo leer los resultados](docs/como_leer_los_resultados.md#supuestos-que-debes-sustituir).

Trae criterios de ocho estados: Jalisco, Aguascalientes, Chihuahua, Guanajuato, Michoacán, Nayarit, Nuevo León y Querétaro. Cada dato de ley está en la carpeta `normas/` con su artículo y la liga del texto consultado. Los datos que la fuente no trae quedan con el valor por omisión del programa, y el programa lo avisa. Lee [Normativa por estado](docs/normativa_por_estado.md) antes de trabajar fuera de Jalisco.

## Qué entrega

Resultado sobre el predio de muestra incluido (`ejemplos/predio_ejemplo.dxf`, un terreno inventado de 9.4 hectáreas): 393 lotes H4-U y 16.00 % de cesión.

**Lotificación**

![Lotificación del predio de ejemplo](docs/lotificacion.jpg)

![Plano manzanero del predio de ejemplo, en lámina](docs/manzanero.jpg)

**Rasantes y perfiles**

![Rasantes del predio de ejemplo](docs/rasantes.jpg)

**Drenaje sanitario**

![Drenaje sanitario del predio de ejemplo](docs/drenaje.jpg)

**Baja tensión**

![Red de baja tensión del predio de ejemplo](docs/baja_tension.jpg)

## Inicio rápido con el ejemplo

Necesitas Python 3.11 o posterior. Si nunca lo has instalado, sigue primero la [Guía de uso](docs/guia_de_uso.md#1-instalar), que lo explica desde cero para Windows.

1. Descarga el proyecto y descomprímelo.
2. Abre una terminal dentro de la carpeta del proyecto.
3. Instala lo necesario (una sola vez):

```
pip install -r requirements.txt
```

4. Corre el ejemplo:

```
python fraccionar.py ejemplos/predio_ejemplo.dxf ejemplos/parametros.toml --zip
```

En macOS y Linux escribe `python3` en lugar de `python`.

La lotificación es lo que más tarda: de 3.5 a 9 minutos con el ejemplo, según la computadora. El programa muestra el avance y el tiempo que falta.

5. Abre `salida/EJEMPLO/RESUMEN.html`. Debe decir 393 lotes y cesión de 16.00 %. Ahí mismo están los puntos por revisar y los supuestos por confirmar.

## Con tu propio predio

Son tres comandos:

```
python fraccionar.py --nuevo mi_predio.dxf
```

El asistente te hace 11 preguntas (nombre, estado, zona o tipo de fraccionamiento, lote, calles, comercio, nombres de calles, pavimento) y escribe el archivo de parámetros.

```
python fraccionar.py --revisar mi_predio.dxf
```

Revisa tu dibujo en segundos y te dice qué encontró y qué falta, antes de calcular.

```
python fraccionar.py mi_predio.dxf MiProyecto.toml --zip
```

Calcula todo y deja el paquete de entrega:

| Carpeta o archivo | Contenido |
|---|---|
| `RESUMEN.html` y `RESUMEN.txt` | Números clave, puntos por revisar, observaciones y supuestos. Empieza por aquí |
| `01_Planos_PDF` | Los 12 planos en PDF y el juego completo en un solo PDF, con índice |
| `02_Planos_DXF` | Los planos para AutoCAD |
| `03_Memorias_de_calculo` | 5 memorias en Word y el libro de cálculo en Excel |
| `04_Cuadros_de_areas` | Cuadros de áreas en Excel |
| `05_Programas` | Copia de los programas y de los parámetros usados |

El archivo de parámetros es un `.toml`: texto con una explicación arriba de cada dato. Se edita con el Bloc de notas. Con Python 3.10 no se puede leer; en ese caso sirven los archivos `.json` anteriores (ver la [Guía de uso](docs/guia_de_uso.md#6-correr-el-programa-con-tu-predio)).

Los tres programas originales (`motor.py`, `planos.py` y `memorias.py`) siguen funcionando por separado, como uso avanzado.

## Guías

| Guía | Para qué sirve |
|---|---|
| [Guía de uso](docs/guia_de_uso.md) | Instalar, preparar el DXF en AutoCAD, llenar los parámetros y correr el programa, paso a paso |
| [Cómo leer los resultados](docs/como_leer_los_resultados.md) | Qué es cada plano, memoria y hoja de Excel; qué significan CUMPLE y REVISAR; qué supuestos debes sustituir |
| [Problemas frecuentes](docs/problemas_frecuentes.md) | Qué hacer cuando algo falla y qué mandar al pedir ayuda |
| [Reglas de diseño](docs/reglas_de_diseno.md) | Qué reglas aplica el programa, cuáles vienen de norma y cuáles son criterio ajustable |
| [Normativa por estado](docs/normativa_por_estado.md) | Qué estados hay, cómo elegirlos y qué datos de cada ley faltan |

También hay una plantilla para AutoCAD con las capas ya creadas: [`ejemplos/plantilla_predio.dxf`](ejemplos/plantilla_predio.dxf).

## Archivos del proyecto

| Archivo | Contenido |
|---|---|
| `fraccionar.py` | El comando único: asistente, revisión del DXF, flujo completo y paquete de entrega |
| `entradas.py` | Lectura y validación de los parámetros y del DXF; mensajes de error |
| `normas.py` y `normas/` | Normativa por estado, un archivo por estado |
| `motor.py` | Lotificación |
| `trazo_organico.py` | Lectura del DXF y funciones de trazo que usa `motor.py` |
| `planos.py` | Planos de urbanización y libro de cálculo en Excel |
| `memorias.py` | Memorias en Word y cuadros de áreas en Excel |
| `revisar_laminas.py` | Comprueba que en los planos ningún cuadro, nota o pie se encime |
| `ejemplos/` | Predio de muestra, plantilla de parámetros (`parametros.toml`) y plantilla de capas para AutoCAD |
| `docs/` | Guías e imágenes |

## Pruebas

Para quien modifica el programa:

```bash
pip install pytest
python -m pytest            # pruebas rápidas (segundos)
python -m pytest -m slow    # regresión completa: lotificación del ejemplo y revisión de las 12 láminas
```

`python revisar_laminas.py` recibe los mismos argumentos que `planos.py` y avisa si algún cuadro o el pie de plano se enciman.

Para proponer cambios, lee [CONTRIBUTING.md](CONTRIBUTING.md). El historial está en [CHANGELOG.md](CHANGELOG.md).

## Licencia

MIT. Ver el archivo `LICENSE`.
