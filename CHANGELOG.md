# Cambios

Todos los cambios relevantes del proyecto se anotan aquí. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [SemVer](https://semver.org/lang/es/).

## [0.2.0] - 2026-12-26

Resultado de las rondas de revisión por especialidad (urbanismo, vialidad, hidráulica, eléctrica, documentación y uso).

### Agregado

- **Salidas marcadas en el DXF.** Las capas `SALIDA 1` y `SALIDA 2` (o `ACCESO`, `ENTRADA`) fijan el ingreso principal y la segunda salida.
- **Pavimento por tipo de calle.** La avenida y la calle local se dimensionan por separado con AASHTO 93, cada una con su tránsito de diseño. El programa engrosa base y subbase lo necesario.
- **Eléctrico con fases y capacidades.** Balance de fases en media tensión, selección de la menor capacidad de transformador que cumple, revisión de corriente contra la capacidad del cable además de la caída de tensión, tabla de factor de coincidencia editable y circuitos de alumbrado calculados.
- **Drenaje a tubo parcialmente lleno.** Cada tramo se revisa con su tirante, llenado y velocidades reales; lo que rebasa un límite queda en REVISAR. Hoja de relaciones hidráulicas, cárcamos y líneas a presión en el libro de cálculo.
- Depuración de lotes: tope de superficie, lotes de más que ceden su fondo a la cesión, polígonos mínimos de cesión y observación de fondos largos (`lote_area_max_factor`, `lote_excedente_a_cesion`, `cesion_min_poligono`, `lote_fondo_max`).
- Curvas verticales con el K de la tabla de la SCT según la velocidad de proyecto (`vel_local`, `vel_avenida`), y cuadro de cruceros que dice si la curva cabe.
- Documentación para quien no programa: guía de uso, cómo leer los resultados, problemas frecuentes y reglas de diseño (carpeta `docs/`).
- `ejemplos/plantilla_predio.dxf`: plantilla de AutoCAD con las capas reconocidas ya creadas, con color, y las instrucciones dentro del dibujo.
- **Un solo comando, `fraccionar.py`.** Corre lotificación, planos, memorias y arma el paquete de entrega con un solo archivo de parámetros. Trae asistente de inicio (`--nuevo`), revisión previa del DXF en segundos (`--revisar`), avance con tiempo faltante, reanudación por etapa (`--desde`) y paquete en zip (`--zip`). Los tres programas anteriores siguen funcionando.
- **Archivo de parámetros comentado (`.toml`)**, con la explicación, el rango y el valor por omisión de cada dato (`ejemplos/parametros.toml`). Requiere Python 3.11 o posterior; con 3.10 siguen sirviendo los `.json` anteriores. Los parámetros se validan completos antes de calcular, con mensajes en español llano.
- **Paquete de entrega ordenado**: `RESUMEN.html` y `RESUMEN.txt` (números clave, puntos por revisar, observaciones, avisos y supuestos por confirmar) y carpetas `01_Planos_PDF`, `02_Planos_DXF`, `03_Memorias_de_calculo`, `04_Cuadros_de_areas` y `05_Programas`.
- **Normativa por estado** en la carpeta `normas/`, un archivo por estado con artículo y liga de cada dato: Jalisco, Aguascalientes, Chihuahua, Guanajuato, Michoacán, Nayarit, Nuevo León y Querétaro. El estado y el tipo de fraccionamiento se eligen en la sección `[normativa]` o en el asistente. Los datos que la fuente no trae quedan con el valor por omisión y se avisan en las observaciones.
- **Láminas en formato estándar**: hoja apaisada de 90 × 60 a 180 × 90 cm, escala normalizada, fondo tenue del dibujo original en DXF y PDF, planos numerados y un PDF único del juego con índice.
- **Liga de la segunda salida.** `SALIDA 2` se intenta ligar a la red con un tramo de calle local; si cuesta más lotes que el límite, se descarta y se explica.
- Revisión de unidades del DXF: detecta milímetros, centímetros y coordenadas geográficas, y dice el factor de escala.
- Documentación: `docs/normativa_por_estado.md`.

### Cambiado

- **Terracerías unificadas.** Un solo cálculo, a subrasante, con despalme, abundamiento y compactación, alimenta el resumen, los planos N-R-01 y PAV-01, el Excel y la memoria en Word.
- **Láminas sin encimados.** Cuadros, notas y pie de plano se colocan donde no se enciman, en cualquier tamaño de predio; se comprueba en las 12 láminas.
- Rasantes con pendiente mínima de 0.5 %, obligada en todos los tramos; el terraplén que resulte se reporta.
- Alumbrado: los postes se llevan al lindero entre dos lotes y se agregan los necesarios para no rebasar la separación máxima.
- El polígono del predio ya no se confunde con una curva de nivel cerrada: una polilínea cerrada con elevación nunca se toma como predio, y el programa avisa qué capa eligió y qué entidades no leyó.
- README reescrito para un lector que no usa terminal; el detalle pasó a las guías de `docs/`.

### Corregido

- Rasantes: la pendiente mínima se obliga en todos los tramos. Los cruces se fijan de abajo hacia arriba desde las salidas del agua y nunca se bajan; el desnivel que falta se da con terraplén, que se reporta.
- Empate con la avenida dentro de la rasante: la calle local que baja desde la avenida sigue el bombeo hasta la guarnición y sale con una sola curva vertical, sin punto bajo; la que sube conserva su tangente y su quiebre se reporta con su valor. Ya no se dibuja ninguna rasante distinta de la calculada: perfiles, terracerías, drenaje y agua usan el mismo perfil.
- Rasantes en dos láminas: N-R-01 (planta con cadenamientos, cotas y cuadros) y N-R-02 (perfiles), con textos de 2 mm impresos. En las plantas, el eje se interrumpe bajo el nombre de la calle.
- Estaciones de perfil y de terracerías: los cruces y los cadenamientos cerrados a cada 20 m de la planta. Los perfiles se dibujan con el cadenamiento creciente de izquierda a derecha, con escala de elevaciones y datos completos de curva vertical.
- El motor recibe `pavimento` y `geocelda`; `resumen.json` dice con qué pavimento midió la caja de las terracerías.
- Adoquín: 8 cm sobre cama de 3 cm con a = 0.42, que da el SN de 1.82 de ICPI Tech Spec 4 (antes 0.44 sobre 12 cm, sin fuente).
- Hoja TERRACERIAS: altura en el eje, curva masa por tramo y aviso de altura mayor al límite. PAV-01 y VTRA-01: secciones acotadas, sin encimados; VTRA-01 ya no rotula cadenamientos.
- N-R-01: cuadro de puntos bajos de rasante con la salida del agua de cada uno.

## [0.1.0] - 2026-12-26

### Agregado

- Lotificación desde un DXF con polígono y curvas de nivel (`motor.py`): vialidades, manzanas, lotes, áreas de cesión, comercio, infraestructura y cuadro de áreas.
- Once planos de urbanización en DXF, PDF y PNG (`planos.py`): lotificación, vialidades, rasantes, cesiones, drenaje sanitario, agua potable, media tensión, baja tensión, alumbrado, escurrimientos y pavimentos, con el libro de cálculo en Excel.
- Memorias de cálculo en Word y cuadros de áreas en Excel (`memorias.py`).
- Composición de lámina: cada plano lleva el registro de lo que ocupa cada cuadro, nota y dibujo; el pie de plano (rótulo, escala gráfica y cuadro de datos) se coloca donde no se encima con nada, en cualquier tamaño de predio, y la lámina se cierra con un marco con margen. El PNG y el PDF salen centrados y completos.
- En el DXF, máscara bajo los cuadros por donde pasa el dibujo original de fondo.
- `revisar_laminas.py`: genera los planos y comprueba que ningún cuadro, nota ni pie de plano se encime.
- Pruebas automáticas con pytest (`tests/`) e integración continua en GitHub Actions para Python 3.10 y 3.12.
- `pyproject.toml` con los datos del paquete y sus dependencias.

### Eliminado

- Código sin uso en `trazo_organico.py` (el generador y los escritores anteriores a `motor.py`); el archivo queda como biblioteca de lectura del DXF y utilerías de trazo.
