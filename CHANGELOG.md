# Cambios

Todos los cambios relevantes del proyecto se anotan aquí. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [SemVer](https://semver.org/lang/es/).

## [0.2.0] - 2026-12-26

Resultado de las rondas de revisión por especialidad (urbanismo, vialidad, hidráulica, eléctrica, documentación y uso).

### Agregado

- **Salidas marcadas en el DXF.** Las capas `SALIDA 1` y `SALIDA 2` (o `ACCESO`, `ENTRADA`) fijan el ingreso principal y la segunda salida. La segunda se registra, se dibuja y se reporta con su distancia a la vialidad más cercana; el programa no la liga sola.
- **Pavimento por tipo de calle.** La avenida y la calle local se dimensionan por separado con AASHTO 93, cada una con su tránsito de diseño. El programa engrosa base y subbase lo necesario.
- **Eléctrico con fases y capacidades.** Balance de fases en media tensión, selección de la menor capacidad de transformador que cumple, revisión de corriente contra la capacidad del cable además de la caída de tensión, tabla de factor de coincidencia editable y circuitos de alumbrado calculados.
- **Drenaje a tubo parcialmente lleno.** Cada tramo se revisa con su tirante, llenado y velocidades reales; lo que rebasa un límite queda en REVISAR. Hoja de relaciones hidráulicas, cárcamos y líneas a presión en el libro de cálculo.
- Depuración de lotes: tope de superficie, lotes de más que ceden su fondo a la cesión, polígonos mínimos de cesión y observación de fondos largos (`lote_area_max_factor`, `lote_excedente_a_cesion`, `cesion_min_poligono`, `lote_fondo_max`).
- Curvas verticales con el K de la tabla de la SCT según la velocidad de proyecto (`vel_local`, `vel_avenida`), y cuadro de cruceros que dice si la curva cabe.
- Documentación para quien no programa: guía de uso, cómo leer los resultados, problemas frecuentes y reglas de diseño (carpeta `docs/`).
- `ejemplos/plantilla_predio.dxf`: plantilla de AutoCAD con las capas reconocidas ya creadas, con color, y las instrucciones dentro del dibujo.
<!-- CONFIRMAR AL FUSIONAR: dejar los tres renglones siguientes solo si entran en esta versión; ajustar nombres. -->
- Comando único `fraccionar.py`: corre todo el flujo con un solo archivo de parámetros, con asistente (`--nuevo`), revisión previa del DXF (`--revisar`) y salida ordenada en carpetas más un RESUMEN.
- Normativa por estado en la carpeta `normas/` (un archivo por estado) y parámetros `estado` y `tipo_fraccionamiento`.
- Planos en formato de lámina estándar, con escala normalizada, y un PDF único con el juego completo.

### Cambiado

- **Terracerías unificadas.** Un solo cálculo, a subrasante, con despalme, abundamiento y compactación, alimenta el resumen, los planos N-R-01 y PAV-01, el Excel y la memoria en Word.
- **Láminas sin encimados.** Cuadros, notas y pie de plano se colocan donde no se enciman, en cualquier tamaño de predio; se comprueba en las 11 láminas.
- Rasantes con pendiente mínima de 0.5 % para que el agua corra; se acepta el terraplén que resulte.
- Alumbrado: los postes se llevan al lindero entre dos lotes y se agregan los necesarios para no rebasar la separación máxima.
- El polígono del predio ya no se confunde con una curva de nivel cerrada: una polilínea cerrada con elevación nunca se toma como predio, y el programa avisa qué capa eligió y qué entidades no leyó.
- README reescrito para un lector que no usa terminal; el detalle pasó a las guías de `docs/`.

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

### Corregido (tercera revisión de vialidad)

- Rasantes: la pendiente mínima se obliga en todos los tramos. Los cruces se fijan de abajo hacia arriba desde las salidas del agua y nunca se bajan; el desnivel que falta se da con terraplén, que se reporta.
- Transiciones en los cruces: una calle local que sale de la avenida siempre se revisa contra el bombeo de la avenida (antes, si cruzaba al otro lado, solo se revisaba como calle continua). Se dibujan punteadas en los perfiles de N-R-01.
- Estaciones de perfil y de terracerías: los cruces y los cadenamientos cerrados a cada 20 m de la planta. Los perfiles se dibujan con el cadenamiento creciente de izquierda a derecha, con escala de elevaciones y datos completos de curva vertical.
- El motor recibe `pavimento` y `geocelda`; `resumen.json` dice con qué pavimento midió la caja de las terracerías.
- Adoquín: 8 cm sobre cama de 3 cm con a = 0.42, que da el SN de 1.82 de ICPI Tech Spec 4 (antes 0.44 sobre 12 cm, sin fuente).
- Hoja TERRACERIAS: altura en el eje, curva masa por tramo y aviso de altura mayor al límite. PAV-01 y VTRA-01: secciones acotadas, sin encimados; VTRA-01 ya no rotula cadenamientos.
- N-R-01: cuadro de puntos bajos de rasante con la salida del agua de cada uno.

### Eliminado

- Código sin uso en `trazo_organico.py` (el generador y los escritores anteriores a `motor.py`); el archivo queda como biblioteca de lectura del DXF y utilerías de trazo.
