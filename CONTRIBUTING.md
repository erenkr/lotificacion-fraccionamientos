# Cómo contribuir

Gracias por el interés. Esto es una herramienta de anteproyecto: lo más valioso son los casos reales donde el resultado no cumple un criterio normativo o de buena práctica.

## Reportar un problema

Abre un *issue* con:

- Qué esperabas y qué salió (plano, cuadro o memoria, y el valor).
- Los parámetros usados (los archivos `.json`) y, si se puede compartir, el DXF del predio. No subas archivos `_estado.pkl`.
- La versión de Python y del sistema operativo.

## Proponer un cambio

1. Haz una rama a partir de `main`.
2. Instala lo necesario: `pip install -r requirements.txt pytest`.
3. Corre las pruebas rápidas antes de subir: `python -m pytest`. Si tocaste la lotificación o los planos, corre también las lentas: `python -m pytest -m slow`.
4. Si cambiaste la colocación de cuadros o notas en un plano, corre `python revisar_laminas.py` sobre el estado del ejemplo: debe terminar con `ENCIMADOS: 0`.
5. Abre un *pull request* que explique qué cambia y por qué. Si cambia un resultado de cálculo, di cuál, de cuánto a cuánto y con qué criterio o norma.

## Criterios del proyecto

- Cada plano lleva solo lo de su especialidad; los cadenamientos a cada 20 m van solo en el plano de rasantes.
- El dibujo original del predio va de fondo, en tono tenue.
- Los cuadros y las notas se dibujan con `Plano.tabla` y `Plano.notas`, para que queden registrados y el pie de plano no se les encime.
- Los parámetros de cálculo van en `DEF` y se pueden sustituir con el archivo `--params`; no se dejan valores fijos dentro de las funciones.
- Los archivos `.py` se quedan en la raíz del repositorio; los programas se corren como indica el `README.md`.
- Comentarios y mensajes de *commit* en español.

## Licencia

Al contribuir aceptas que tu aportación se publique bajo la licencia MIT del proyecto.
