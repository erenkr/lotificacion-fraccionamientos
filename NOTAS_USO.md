# Notas de uso (para quien reescribe README y docs)

Revisión de la interacción con el usuario, rama `rev3-uso`. Aquí está el flujo final exacto. No se tocó `README.md` ni `docs/`.

## Qué cambió para el usuario

Antes: tres comandos encadenados a mano, dos JSON escritos a mano y un archivo `_estado.pkl` que había que pasar de un paso a otro.
Ahora: **un comando y un archivo de parámetros**. Los tres comandos anteriores siguen funcionando igual.

Archivos nuevos:

| Archivo | Para qué |
|---|---|
| `fraccionar.py` | El comando único: asistente, revisión del DXF, flujo completo, paquete de entrega y RESUMEN |
| `entradas.py` | Archivo de parámetros (lectura y validación), revisión del DXF y mensajes de error. No calcula ni dibuja |
| `ejemplos/parametros.toml` | Plantilla comentada del archivo único de parámetros (reproduce el ejemplo: 393 lotes, cesión 16.00 %) |
| `tests/test_uso.py` | 31 pruebas rápidas de parámetros, revisión del DXF, mensajes y códigos de salida |

## Flujo recomendado (tres pasos)

```bash
# 1. Primera vez: el asistente pregunta lo indispensable y escribe el archivo de parámetros
python3 fraccionar.py --nuevo predio.dxf

# 2. Revisar el DXF (segundos, no calcula nada)
python3 fraccionar.py --revisar predio.dxf

# 3. Correr todo
python3 fraccionar.py predio.dxf MiProyecto.toml --zip
```

Con el ejemplo incluido:

```bash
python3 fraccionar.py ejemplos/predio_ejemplo.dxf ejemplos/parametros.toml --zip
```

En Windows el comando es `python` en lugar de `python3`.

## Opciones de `fraccionar.py`

| Comando u opción | Qué hace |
|---|---|
| `fraccionar.py predio.dxf parametros.toml` | Corre lotificación, planos, memorias y arma el paquete. El orden de los dos archivos no importa |
| `--nuevo [predio.dxf]` | Asistente de inicio. Si se da el DXF, primero lo revisa y muestra los accesos que encontró |
| `--revisar predio.dxf [parametros.toml]` | Revisión previa del DXF (y de los parámetros, si se dan). Sale con 0 si sirve y con 1 si falta algo |
| `--salida CARPETA` | Carpeta del paquete. Por omisión `salida/NOMBRE_DEL_PROYECTO` |
| `--desde lotificacion\|planos\|memorias\|paquete` | Retoma desde esa etapa con lo ya calculado en la carpeta de salida. `--desde planos` evita repetir la lotificación |
| `--zip` | Además deja `NOMBRE_entrega_completa.zip` |
| `--silencioso` | Sin avance en pantalla: solo errores y un renglón final. Todo queda en la bitácora |
| `--parametros` | Lista todos los parámetros internos con su valor por omisión (para la sección `[avanzado]`) |
| `--params-planos planos.json` | Solo con los JSON anteriores, cuando el de planos va aparte |
| `-h`, `--help` | Ayuda en español |

Compatibilidad con los JSON anteriores:

```bash
python3 fraccionar.py predio.dxf ejemplos/parametros_lotificacion.json --params-planos ejemplos/parametros_planos.json
```

También se acepta un solo JSON con todas las claves juntas.

## Qué pregunta el asistente (`--nuevo`)

1. Nombre del fraccionamiento.
2. Ruta del DXF (opcional; si se da, lo revisa y reporta SALIDA 1 y SALIDA 2).
3. Estado.
4. Zona (muestra frente y superficie mínimos de cada una).
5. Frente y fondo del lote tipo (no deja pasar menos que el mínimo de la zona).
6. Secciones de vialidad (acepta las de omisión con Enter, o pregunta arroyo, banqueta y lados).
7. Porcentaje comercial y si lleva planta de tratamiento.
8. Tema de los nombres de calles: egipcio, griego, celta, romano, prehispánico, árboles, flores, aves, volcanes, ríos.
9. Tipo de pavimento.
10. Si lleva geocelda y en qué capa.
11. Nombre del archivo a escribir.

Enter acepta el valor entre corchetes. Una respuesta que no sirve repite la pregunta diciendo por qué. El archivo que escribe pasa la misma validación que al calcular.

## El archivo de parámetros (`.toml`)

Formato TOML (se lee con `tomllib`, que viene con Python 3.11 o posterior; sin dependencias nuevas). Admite comentarios con `#`. Cada valor trae arriba su explicación, su rango u opciones y su valor por omisión.

Secciones: `[proyecto]`, `[normativa]` (estado, tipo de fraccionamiento, zona), `[lote]`, `[areas]`, `[vialidades]`, `[vialidades.avenida]`, `[vialidades.calle]`, `[calles]`, `[pavimento]`, `[geocelda]`, `[ingenierias]`, `[dxf]`, `[trazo]` y, opcionales, `[avanzado.lotificacion]` y `[avanzado.planos]` para cualquier otro criterio con su nombre interno.

Validación (nada se calcula hasta que pasa; todos los problemas se listan juntos):

- Nombre desconocido: se rechaza y sugiere el más parecido (`"zonna"` → `Quiso decir "zona"?`). Si el nombre existe pero en otra sección, dice en cuál va.
- Tipo equivocado (texto donde va número, `"si"` donde va `true`): dice qué se esperaba.
- Fuera de rango: dice el rango y para qué sirve el valor.
- Zona inexistente, lote con frente o superficie menor al mínimo de la zona (dice el fondo mínimo que sí cumple), tema de calles inexistente, nombre de proyecto con caracteres que no van en nombres de archivo.
- Error de escritura del archivo: dice renglón y columna y muestra el renglón.

## Qué deja en la carpeta de salida

```
salida/PROYECTO/
  RESUMEN.html              empezar por aquí: números clave, imagen, puntos por revisar, observaciones, avisos, supuestos
  RESUMEN.txt               lo mismo en texto
  01_Planos_PDF/            11 planos en PDF y las imágenes de lotificación, COS y rasantes
  02_Planos_DXF/            11 planos en DXF y el DXF de lotificación
  03_Memorias_de_calculo/   5 memorias en Word y la memoria de cálculo en Excel
  04_Cuadros_de_areas/      cuadros de áreas (formato del municipio) y cuadros de la lotificación
  05_Programas/             los programas y el archivo de parámetros usados
  PROYECTO_entrega_completa.zip    solo con --zip
  _trabajo/                 interno: bitacora.log, archivo de estado, parámetros convertidos, PNG de cada plano
```

El RESUMEN agrupa: **puntos por revisar** (cesión distinta a la pedida, residual, vendible o vialidad fuera de meta, revisiones de ingeniería que no pasan), **observaciones de la lotificación**, **avisos de los datos de entrada** y **supuestos por confirmar** (los valores de cálculo que siguen por omisión, con quién los confirma: organismo operador, CFE, mecánica de suelos, estudio hidrológico).

## Avance y tiempos

Cada etapa muestra porcentaje, detalle, tiempo transcurrido y tiempo faltante. En la lotificación el avance es por variante de traza evaluada (`variante 5 de ~12`); en planos y memorias, por archivo terminado. El avance se estima desde fuera, sin tocar el cálculo. El total de variantes es aproximado (el motor decide sobre la marcha cuántas prueba) y se corrige con la corrida anterior de la misma carpeta.

Tiempos medidos con el ejemplo (9.4 ha, máquina de 2 núcleos): lotificación de 3.5 a 9 minutos según la carga de la máquina; planos de 15 a 45 s; memorias de 2 a 5 s.

## Archivo de estado (pickle)

El usuario ya no lo toca: vive en `_trabajo/lot/`. Al retomar con `--desde`, `fraccionar.py` solo abre el estado que él mismo generó en esa carpeta: guarda su huella SHA-256 al crearlo y se niega a abrirlo si no coincide. Si desde la lotificación cambió el DXF, los parámetros de lotificación o el programa, avisa que los planos usan la lotificación anterior. La advertencia del README sobre pickles ajenos sigue aplicando a quien use `planos.py` y `memorias.py` directamente.

## Códigos de salida

| Código | Significado |
|---|---|
| 0 | Terminó bien (puede traer avisos) |
| 1 | Hay que corregir un dato de entrada (DXF, parámetros, carpeta) |
| 2 | Comando mal escrito |
| 3 | Falla interna; el detalle técnico queda en un archivo `*_falla_*.log` o en la bitácora |
| 130 | Interrumpido con Ctrl+C |

Ningún error de entrada muestra una traza de Python, tampoco al correr `motor.py`, `planos.py` o `memorias.py` directamente. Para ver la traza completa al desarrollar: variable de entorno `FRACCIONAR_TRAZA=1`.

## Qué revisa del DXF (`--revisar`)

Capa, área y medidas del polígono; unidades probables (detecta milímetros, centímetros y coordenadas geográficas, y dice el factor de escala); polilínea de lindero abierta (dice cuántos metros faltan para cerrar); número de curvas y puntos con cota, capa, rango de elevaciones y equidistancia; curvas que no tocan el predio; accesos SALIDA 1 y SALIDA 2 y su distancia al lindero; cauces y afectaciones; entidades ignoradas; tiempo estimado. Usa la misma lectura que la lotificación (`trazo_organico.leer_dxf`), así que lo que reporta es lo que el motor va a usar.

Sin curvas de nivel el programa sí calcula, como terreno plano, pero lo avisa antes y lo deja escrito en el RESUMEN.

## Pendientes y notas para integrar

- **Criterios por estado.** `[normativa] estado` y `tipo_fraccionamiento` ya están en la plantilla y en el asistente. Solo se pasan al motor si `motor.DEF` trae la clave `estado`; mientras no la traiga, un estado distinto de Jalisco produce un aviso («se calculó con los criterios de Jalisco»). Al integrar la rama de estados: `entradas.catalogo_estados()` busca en `motor` un diccionario llamado `ESTADOS`, `NORMAS`, `NORMATIVA`, `NORMATIVAS` o `CRITERIOS_ESTADO`, y `entradas.catalogo_tipos()` uno llamado `TIPOS_FRACCIONAMIENTO`, `TIPOS` o `TIPOS_FRACC`; si el catálogo quedó con otro nombre o en otro módulo, hay que ajustar esas dos funciones. La zona y el lote mínimo se validan contra `motor.ZONAS` solo cuando el estado es Jalisco; para otros estados se deja al motor.
- **Cambios en los tres programas.** Solo el arranque (las dos últimas líneas de cada uno): `entradas.correr(main, "motor")` revisa las entradas antes de `main()` y convierte cualquier falla en mensaje llano. La función `main` y todo el cálculo quedaron intactos.
- **Python.** El `.toml` pide Python 3.11 o posterior; `pyproject.toml` declara 3.10. Con 3.10 el programa lo dice y siguen sirviendo los JSON. Conviene decidir si se sube el mínimo a 3.11.
- **PDF único.** El paquete lleva un PDF por plano; no se juntan en uno solo porque haría falta una dependencia nueva.
- **Textos sin acentos** en la consola y en la plantilla, como el resto de los programas; el RESUMEN sí los lleva en sus títulos.
