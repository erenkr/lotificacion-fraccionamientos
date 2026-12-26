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

### Eliminado

- Código sin uso en `trazo_organico.py` (el generador y los escritores anteriores a `motor.py`); el archivo queda como biblioteca de lectura del DXF y utilerías de trazo.
