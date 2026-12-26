# Cambios

Todos los cambios relevantes del proyecto se anotan aquí. El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen [SemVer](https://semver.org/lang/es/).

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
