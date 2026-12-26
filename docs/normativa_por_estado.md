# Normativa por estado

La herramienta trae criterios de fraccionamientos habitacionales de **ocho estados**. Aquí se explica cuáles son, cómo elegirlos y qué tan completos están.

> **Advertencia.** Estos datos son de referencia para anteproyecto. No sustituyen la lectura de la ley. Los reglamentos y programas **municipales** (zonificación, urbanización, construcción) pueden ser más estrictos que la norma estatal, y las leyes se reforman. Confirma el texto vigente y la norma del municipio antes de cualquier trámite.

El detalle completo (cada dato con su artículo, la liga del texto consultado y la fecha de consulta) está en [`normas/README.md`](../normas/README.md). Esta página es el resumen para decidir.

## Cómo elegir el estado

**Con el asistente.** `python fraccionar.py --nuevo` pregunta el estado. Si es Jalisco, pregunta la zona (H1-U a H4-U). Si es otro, pregunta el tipo de fraccionamiento que define la ley de ese estado.

**A mano**, en la sección `[normativa]` del archivo de parámetros:

```toml
[normativa]
estado = "Nayarit"
tipo_fraccionamiento = "interes_social"
```

El nombre del estado se acepta con o sin acentos. Si dejas `tipo_fraccionamiento = ""`, se usa el tipo por omisión del estado. En Jalisco el tipo es la zona: llena `zona` y deja el tipo vacío.

Para ver en pantalla los estados y sus tipos:

```
python normas.py
```

Y el detalle de uno, con sus datos faltantes:

```
python normas.py nayarit
```

## Estados y tipos disponibles

| Estado | Escribe en `estado` | Tipos (`tipo_fraccionamiento`) |
|---|---|---|
| Jalisco | `"Jalisco"` | Se usa `zona`: `H1-U`, `H2-U`, `H3-U`, `H4-U` |
| Aguascalientes | `"Aguascalientes"` | `residencial`, `medio`, `popular`, `interes_social` |
| Chihuahua | `"Chihuahua"` | `urbano_hasta_40_viv_ha`, `urbano_40_a_80_viv_ha`, `urbano_mas_de_80_viv_ha`, `campestre` |
| Guanajuato | `"Guanajuato"` | `popular_o_interes_social`, `residencial`, `campestre` |
| Michoacán | `"Michoacan"` | `residencial`, `medio`, `interes_social` |
| Nayarit | `"Nayarit"` | `residencial`, `medio`, `interes_social`, `popular`, `campestre` |
| Nuevo León | `"Nuevo Leon"` | `urbanizacion_inmediata`, `urbanizacion_progresiva` |
| Querétaro | `"Queretaro"` | `popular`, `medio`, `residencial`, `campestre` |

Estados que se pidieron y **no** están, porque no se localizó una fuente con los datos: Estado de México, Baja California Sur, Sinaloa y Colima.

## Qué hace el programa con la norma del estado

1. **Lote mínimo.** Toma la superficie y el frente mínimos del tipo. No deja capturar un lote tipo menor.
2. **Cesión.** Calcula el porcentaje que resulta de la ley y, al terminar, lo revisa contra la base que marca esa ley.
3. **Vialidades.** Si no fijaste las secciones, ajusta la calle local y la de ingreso al derecho de vía y la banqueta mínimos del estado, cuando la ley los trae.
4. **Calle cerrada y retorno.** Aplica el largo máximo y la dimensión mínima del estado, cuando la ley los trae.
5. **Avisos.** Lo que la fuente no trae, la vigencia sin confirmar y lo que no cuenta como cesión salen en las observaciones del RESUMEN.

Con Jalisco el resultado es el de siempre: la norma solo se anota en las observaciones.

### Tres cosas que debes saber

**1. Lo que escribes manda sobre la norma.** Si tu archivo de parámetros trae `cesion_pct` o las secciones de calle, el programa usa esos valores y solo advierte si quedan abajo de la norma. El archivo que escribe el asistente trae `cesion_pct = 16.0` (el valor de Jalisco) y las secciones por omisión. Fuera de Jalisco, borra el renglón `cesion_pct`, o ponle `#` al inicio, para que el programa tome la cesión de la ley del estado.

**2. Lo que la ley no trae queda con el valor por omisión.** Si la fuente consultada no dice, por ejemplo, el ancho de calle, el programa usa su valor por omisión (calle de 10 m, avenida de 13 m, retorno de 10.2 m de radio, cerrada de 150 m) y lo avisa en las observaciones con la leyenda "sin fuente verificada". Ese dato hay que tomarlo del reglamento municipal y capturarlo.

**3. La cesión no se mide igual en todos los estados.** El programa siempre reserva un porcentaje del área bruta. Cuando la ley mide sobre otra superficie, lo convierte:

| Estado | La ley mide la cesión sobre | Qué hace el programa |
|---|---|---|
| Jalisco, Guanajuato, Michoacán, Querétaro | Superficie total (bruta) | Aplica el porcentaje tal cual |
| Nayarit | Superficie sin vialidades | Estima el equivalente sobre la bruta y revisa al terminar |
| Nuevo León | Superficie vendible, o m² por vivienda (lo mayor) | Estima el equivalente y revisa al terminar |
| Chihuahua | Total menos vialidad primaria y restricciones | Aplica el porcentaje sobre la bruta (cede de más, no de menos) |
| Aguascalientes | "Neta urbanizada", sin definición verificada | Aplica el porcentaje sobre la bruta |

Si prefieres decidir tú el porcentaje sobre el área bruta, escríbelo en `cesion_pct`: lo que escribes manda. (La opción `cesion_base_modo` que describe `normas/README.md` solo se puede usar hoy con los archivos `.json` y `motor.py`; el archivo `.toml` no la acepta.)

## Qué tan completo está cada estado

"Sí" quiere decir que el dato se localizó en la ley, con su artículo. "Falta" quiere decir que la fuente no lo trae: el programa usa su valor por omisión y lo avisa.

| Estado | Cesión | Lote y frente mínimos | Sección de calle | Calle cerrada y retorno | Vigencia del texto |
|---|---|---|---|---|---|
| Jalisco | Sí | Sí | Sí (falta la banqueta) | Sí | Sin confirmar |
| Aguascalientes | Sí | Sí | Sí | Falta | Sin confirmar (copia de 2016) |
| Chihuahua | Sí (en el tipo de más de 80 viviendas por hectárea es en m² por vivienda) | Sí (falta en `campestre`) | Falta: la ley remite al reglamento municipal | Falta | Confirmada |
| Guanajuato | Sí | Superficie sí; frente falta (ambos faltan en `campestre`) | Derecho de vía sí; banqueta falta | Falta | Confirmada |
| Michoacán | Sí | Sí | Sí | Retorno sí; largo de cerrada falta | Sin confirmar (reformas a 2022) |
| Nayarit | Sí | Frente sí; la superficie solo en `interes_social` (en los demás se toma frente por fondo mínimos) | Falta: depende de un reglamento que no se localizó | Falta | Confirmada |
| Nuevo León | Sí | Sí | Calle local sí; vialidad de ingreso falta | Sí | Confirmada |
| Querétaro | Sí | **Falta**: el código remite a los programas municipales | Solo la banqueta | Falta | Sin confirmar (reformas a 2019) |

Otros datos que conviene saber:

- **Densidad máxima.** Falta en Aguascalientes, Guanajuato, Nuevo León y Querétaro. Nayarit y Michoacán la dan en habitantes por hectárea, y el programa avisa que no la revisa sola. Revísala tú: lotes por hectárea por habitantes por vivienda.
- **Querétaro.** Sin lote ni frente mínimos de ley, el programa no tiene contra qué validar tu lote tipo. Tómalos del programa municipal.
- **Jalisco.** Los valores que ya traía el programa se compararon con la fuente. Coinciden, con dos condiciones que el programa no evalúa: la colectora de 20 m y su pendiente de 8 % solo aplican en ciertos casos, y arriba de 137 viviendas por hectárea la cesión se calcula distinto. El detalle está en `normas/README.md`.

La lista exacta de datos faltantes, por estado y por tipo, está al final de [`normas/README.md`](../normas/README.md), en "Pendientes".

## Si tu estado no está, o un dato está mal

- Puedes trabajar con el estado más parecido y capturar a mano lote, cesión y secciones: lo que escribes manda.
- Para agregar un estado o corregir un dato, sigue "Cómo agregar un estado" en [`normas/README.md`](../normas/README.md). Cada dato debe llevar su artículo y la liga del texto oficial. No se aceptan valores de memoria.
