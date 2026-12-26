# Normas por estado

Criterios normativos de fraccionamientos habitacionales que usa el programa, un archivo JSON por estado.
Cada dato trae su artículo y la liga del texto que se consultó; ningún valor se capturó de memoria.

> **Advertencia legal.** Estos datos son de referencia para anteproyecto y no sustituyen la lectura del ordenamiento.
> Los reglamentos y programas municipales (zonificación, urbanización, construcción) pueden ser más estrictos que la
> norma estatal, y las leyes se reforman: confirme el texto vigente y la norma del municipio antes de cualquier trámite.
> Un dato marcado «sin fuente» no fue localizado en la fuente consultada: el programa lo avisa y usa el valor del usuario.

## Cómo se usa

En el JSON de parámetros de la lotificación:

```json
{"estado": "nayarit", "tipo_fraccionamiento": "interes_social"}
```

- `estado`: por omisión `jalisco`. Acepta el nombre con o sin acentos («Nuevo León», `nuevo_leon`).
- `tipo_fraccionamiento`: uno de los tipos del estado (columna «Tipo» de las tablas). Si se omite se usa `tipo_omision`
  del archivo; en Jalisco es la zona (`H1-U` a `H4-U`, parámetro `zona`).
- `habitantes_por_vivienda` (opcional): convierte la densidad que la ley da en habitantes por hectárea para poder revisarla.
- `cos` y `cus` (opcionales): cuando la norma estatal no los fija, se toman del programa municipal.
- `cesion_base_modo` (opcional): `estimada` (por omisión) o `bruta`. Ver «Base de la cesión».

Para ver los estados y tipos: `python3 normas.py`; para el detalle de uno: `python3 normas.py nayarit`.

### Qué hace el programa con la norma

1. **Lote**: superficie y frente mínimos del tipo. Si el lote tipo del usuario queda abajo, se sube al mínimo y se avisa.
   Cuando la ley da frente y fondo pero no superficie, la superficie mínima es frente por fondo.
2. **Cesión**: el objetivo se traduce a porcentaje del área bruta (así trabaja el motor) y al terminar se revisa contra
   la base real de la ley. El resultado queda en `resumen.json` (`norma.cesion.verificacion`) y en las observaciones.
3. **Vialidades**: si el usuario no fijó la sección, la calle local y la de ingreso se ajustan al derecho de vía y la
   banqueta mínimos del estado; si la fijó, se respeta y se avisa cuando no alcanza.
4. **Calle cerrada y retorno**: se bajan al máximo y se suben al mínimo del estado cuando los fija.
5. **Avisos**: datos sin fuente, vigencia sin confirmar y lo que no cuenta como cesión salen en consola, en las
   observaciones del cuadro y en `resumen.json` (`norma`).

Lo que el usuario escribe a mano en sus parámetros (cesión, secciones, largos) siempre se respeta; el programa solo advierte.
Con `estado: jalisco` el resultado es idéntico al de siempre: la norma solo se anota en las observaciones.

### Base de la cesión

Cada ley calcula la cesión sobre una superficie distinta. El motor reserva un porcentaje del área bruta, así que:

| Base de la ley | Objetivo que usa el motor (`estimada`) | Revisión al terminar |
|---|---|---|
| `bruta` (superficie total) | el porcentaje tal cual | porcentaje × área bruta |
| `neta_sin_vialidad` (Nayarit) | porcentaje × (1 − vialidad mínima esperada, `meta_vialidad[0]`) | porcentaje × (bruta − vialidad − restricciones) |
| `vendible` (Nuevo León) | porcentaje × vendible máximo esperado (`meta_vendible[1]`) | porcentaje × (habitacional + comercial), o m² por vivienda × lotes, lo mayor |
| `total_menos_vialidad_primaria_y_restricciones` (Chihuahua) | el porcentaje sobre la bruta (conservador) | porcentaje × (bruta − restricciones) |
| `neta_urbanizada_sin_definicion_verificada` (Aguascalientes) | el porcentaje sobre la bruta (conservador) | porcentaje × área bruta |

Con `cesion_base_modo: "bruta"` el porcentaje se aplica siempre al área bruta: cede de más, pero nunca queda corto.
La revisión reporta también la cesión sin áreas verdes en vialidad ni planta de tratamiento, porque varios estados no las admiten.

## Resumen por estado

Consulta de todas las fuentes: 2026-12-26. «sin fuente» = dato en `null` con la nota `sin fuente verificada: capturar del ordenamiento vigente`.

### Aguascalientes (`aguascalientes.json`)

- Codigo de Ordenamiento Territorial, Desarrollo Urbano y Vivienda para el Estado de Aguascalientes. [Texto consultado](https://www.aguascalientes.gob.mx/seguot/prod/marcolegal/coteduyvi.pdf) el 2026-12-26. Vigencia: **sin confirmar**.
  - Copia del portal estatal impresa el 11/02/2016 con reformas citadas a junio de 2015: el Codigo se ha reformado despues. Usar solo como referencia hasta capturar el texto vigente.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `residencial` | 13 % (art. 362 fr. I) | neta urbanizada sin definicion verificada | 300 m² (art. 362 fr. I) | 10 m (art. 362 fr. I) | sin fuente | 15 m (art. 362 fr. I) / 2 m (art. 362 fr. I) | sin fuente | sin fuente | 10 obras listadas (art. 365) |
| `medio` | 15 % (art. 362 fr. II) | neta urbanizada sin definicion verificada | 160 m² (art. 362 fr. II) | 8 m (art. 362 fr. II) | sin fuente | 12 m (art. 362 fr. II) / 2 m (art. 362 fr. II) | sin fuente | sin fuente | 10 obras listadas (art. 365) |
| `popular` | 15 % (art. 362 fr. III) | neta urbanizada sin definicion verificada | 75 m² (art. 362 fr. III) | 5 m (art. 362 fr. III) | sin fuente | 12 m (art. 362 fr. III) / 2 m (art. 362 fr. III) | sin fuente | sin fuente | 10 obras listadas (art. 365) |
| `interes_social` | 15 % (art. 363 (remite al popular, 362 fr. III)) | neta urbanizada sin definicion verificada | 75 m² (art. 363 (remite al popular, 362 fr. III)) | 5 m (art. 363 (remite al popular, 362 fr. III)) | sin fuente | 12 m (art. 363 (remite al popular, 362 fr. III)) / 2 m (art. 363 (remite al popular, 362 fr. III)) | sin fuente | sin fuente | 10 obras listadas (art. 365) |
- No se localizo en los articulos leidos que superficies no cuentan como donacion.
- El campestre es fraccionamiento especial (art. 371): 25 m de frente, 1,000 m2 y 10 % de donacion; no se capturo como tipo.

### Chihuahua (`chihuahua.json`)

- Ley de Asentamientos Humanos, Ordenamiento Territorial y Desarrollo Urbano del Estado de Chihuahua. [Texto consultado](https://congresochihuahua2.gob.mx/biblioteca/leyes/archivosLeyes/1536.pdf) el 2026-12-26. Vigencia: confirmada en la fuente. Periodico Oficial No. 79 del 2 de octubre de 2021; ultima reforma POE 2026.04.18 No. 31.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `urbano_hasta_40_viv_ha` | 11 % (art. 271 fr. I inciso a) | total menos vialidad primaria y restricciones | 120 m² (art. 240 fr. I) | 7 m (art. 240 fr. III) | 40 viv/ha (art. 271 fr. I) | sin fuente / sin fuente | sin fuente | sin fuente | 11 obras listadas (art. 247) |
| `urbano_40_a_80_viv_ha` | 12 % (art. 271 fr. I inciso b) | total menos vialidad primaria y restricciones | 120 m² (art. 240 fr. I) | 7 m (art. 240 fr. III) | 80 viv/ha (art. 271 fr. I) | sin fuente / sin fuente | sin fuente | sin fuente | 11 obras listadas (art. 247) |
| `urbano_mas_de_80_viv_ha` | 20 m² por vivienda (art. 271 fr. I inciso c) | total menos vialidad primaria y restricciones | 120 m² (art. 240 fr. I) | 7 m (art. 240 fr. III) | sin fuente | sin fuente / sin fuente | sin fuente | sin fuente | 11 obras listadas (art. 247) |
| `campestre` | 10 % (art. 271 fr. IV) | total menos vialidad primaria y restricciones | sin fuente | sin fuente | sin fuente | sin fuente / sin fuente | sin fuente | sin fuente | 11 obras listadas (art. 247) |

No cuenta como cesión o donación: predios con pendiente mayor a 15 % (para parques y jardines se aceptan hasta 20 %) (art. 272 fr. I); zonas con restricciones federales, estatales o municipales (art. 272 fr. II); terrenos nivelados con escombro o basura (art. 272 fr. III); camellones de vialidades primarias, secundarias y colectoras; en locales solo si el camellon promedia 10 m o mas (art. 272 fr. IV).
- La ley clasifica en habitacional urbano y suburbano, rural o campestre (arts. 232, 240 y 241); los tipos de este archivo son los rangos de densidad que graduan la cesion.
- No fija secciones viales, calle cerrada ni retorno: remite a los reglamentos municipales (art. 256).
- En condominio se cede la mitad, mas una superficie igual de parques y jardines de uso comun (art. 271 fr. V).

### Guanajuato (`guanajuato.json`)

- Codigo Territorial para el Estado y los Municipios de Guanajuato. [Texto consultado](https://congreso-gto.s3.amazonaws.com/uploads/reforma/pdf/3717/d408088a-d425-49ce-bd8e-c9c455e4df2a.pdf) el 2026-12-26. Vigencia: confirmada en la fuente. ultima reforma citada: Periodico Oficial 105, tercera parte, 27 de mayo de 2026.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `popular_o_interes_social` | 12 % (art. 416 fr. I) | bruta | 105 m² (art. 405) | sin fuente | sin fuente | 11 m (art. 297) / sin fuente | sin fuente | sin fuente | 6 obras listadas (art. 410) |
| `residencial` | 12 % (art. 416 fr. I) | bruta | 105 m² (art. 405) | sin fuente | sin fuente | 11 m (art. 297) / sin fuente | sin fuente | sin fuente | 6 obras listadas (art. 410) |
| `campestre` | 5 % (art. 416 fr. III) | bruta | sin fuente | sin fuente | sin fuente | 11 m (art. 297) / sin fuente | sin fuente | sin fuente | 6 obras listadas (art. 410) |

No cuenta como cesión o donación: areas residuales, inundables, de riesgo o con topografia que dificulte su aprovechamiento (art. 419); las areas verdes van en una sola porcion, salvo que no sea viable (art. 419); las afectaciones por equipamiento o vialidades del programa municipal pueden contar como donacion; no las restricciones federales (art. 445).
- Clasificacion en populares, de interes social, residenciales y campestres (art. 402).
- En condominio habitacional la donacion no baja de 4 % de la superficie total (art. 416 fr. II).

### Jalisco (`jalisco.json`)

- Codigo Urbano para el Estado de Jalisco. [Texto consultado](https://transparencia.info.jalisco.gob.mx/sites/default/files/C%C3%93DIGO%20URBANO%20PARA%20EL%20ESTADO%20DE%20JALISCO.pdf) el 2026-12-26. Vigencia: **sin confirmar**.
  - La copia del portal de transparencia no muestra la fecha de la ultima reforma; el articulo 176 coincide con la copia de leyes-mx.com actualizada al 22/12/2026.
- Reglamento Estatal de Zonificacion de Jalisco. [Texto consultado](https://transparencia.info.jalisco.gob.mx/sites/default/files/Reglamento%20Estatal%20de%20Zonificacion.pdf) el 2026-12-26. Vigencia: **sin confirmar**. Periodico Oficial El Estado de Jalisco, 27 de octubre de 2001.
  - Texto de 2001; en muchos municipios lo sustituye el reglamento municipal de zonificacion o de urbanizacion: confirmar cual rige en el municipio del predio.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `H1-U` | 16 % (art. 176 fr. I) | bruta | 600 m² (art. 57 y cuadro 11) | 20 m (art. 57 y cuadro 11) | 10 viv/ha (art. 57 y cuadro 11) | 10 m (art. 307 fr. IX y cuadro 46) / sin fuente | 300 m (art. 307 fr. VIII (local) y 306 fr. VII (subcolectora)) | radio 9.0 m (art. 307 fr. IX) | 2 obras listadas (art. 257 fr. I inciso g, 184 a 186) |
| `H2-U` | 16 % (art. 176 fr. I) | bruta | 300 m² (art. 58 y cuadro 12) | 10 m (art. 58 y cuadro 12) | 19 viv/ha (art. 58 y cuadro 12) | 10 m (art. 307 fr. IX y cuadro 46) / sin fuente | 300 m (art. 307 fr. VIII (local) y 306 fr. VII (subcolectora)) | radio 9.0 m (art. 307 fr. IX) | 2 obras listadas (art. 257 fr. I inciso g, 184 a 186) |
| `H3-U` | 16 % (art. 176 fr. I) | bruta | 140 m² (art. 59 y cuadro 13) | 8 m (art. 59 y cuadro 13) | 39 viv/ha (art. 59 y cuadro 13) | 10 m (art. 307 fr. IX y cuadro 46) / sin fuente | 300 m (art. 307 fr. VIII (local) y 306 fr. VII (subcolectora)) | radio 9.0 m (art. 307 fr. IX) | 2 obras listadas (art. 257 fr. I inciso g, 184 a 186) |
| `H4-U` | 16 % (art. 176 fr. I) | bruta | 90 m² (art. 60 y cuadro 14) | 6 m (art. 60 y cuadro 14) | 58 viv/ha (art. 60 y cuadro 14) | 10 m (art. 307 fr. IX y cuadro 46) / sin fuente | 300 m (art. 307 fr. VIII (local) y 306 fr. VII (subcolectora)) | radio 9.0 m (art. 307 fr. IX) | 2 obras listadas (art. 257 fr. I inciso g, 184 a 186) |

No cuenta como cesión o donación: playas, zonas federales, cauces, escurrimientos, arroyos y cuerpos de agua (bienes nacionales) (art. 181); las areas de restriccion o proteccion natural o civil no generan cesion ni entran a su calculo (art. 236); los predios menores de 300 m2 no cuentan como cesion, salvo que el porcentaje arroje una superficie menor (art. 183 fr. IV); las areas de cesion no se permutan por vialidades; la permuta es parcial y nunca en efectivo (art. 177 y 178).
- El programa conserva las reglas fijadas con los planos autorizados del propietario del programa; las diferencias con la fuente se reportan en verificacion_motor y no se corrigen solas.
- En zonas consolidadas la cesion la fijan los reglamentos municipales (CUEJ art. 176).

### Michoacan (`michoacan.json`)

- Codigo de Desarrollo Urbano del Estado de Michoacan de Ocampo. [Texto consultado](https://sedum.morelia.gob.mx/wp-content/uploads/2025/03/02-Codigo-de-Desarrollo-Urbano-del-Estado-de-Michoacan.pdf) el 2026-12-26. Vigencia: **sin confirmar**.
  - Copia publicada por el municipio de Morelia; la reforma mas reciente que cita es del 31 de agosto de 2022. Confirmar contra el texto del Congreso.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `residencial` | 13 % (art. 329 fr. I) | bruta | 300 m² (art. 314) | 12 m (art. 314) | 150 hab/ha (art. 314) | 12 m (art. 314) / 2 m (art. 314) | sin fuente | diametro 20.0 m (art. 304) | 10 obras listadas (art. 314) |
| `medio` | 13 % (art. 329 fr. I) | bruta | 200 m² (art. 315) | 8 m (art. 315) | 300 hab/ha (art. 315) | 12 m (art. 315) / 1.5 m (art. 315) | sin fuente | diametro 20.0 m (art. 304) | 9 obras listadas (art. 315) |
| `interes_social` | 13 % (art. 329 fr. I) | bruta | 80 m² (art. 316) | 5 m (art. 316) | 500 hab/ha (art. 316) | 10.5 m (art. 316) / 1.2 m (art. 316) | sin fuente | diametro 20.0 m (art. 304) | 7 obras listadas (art. 316) |

No cuenta como cesión o donación: andadores: no cuentan como area verde ni como donacion (art. 305); jardines de la seccion vial (camellones, banquetas), salvo las condiciones del articulo (art. 297); predios con fallas geologicas, derechos federales (lineas de CFE, cuerpos de agua, carreteras, poliductos) o inundables (art. 297).
- Frente sobre colectoras y principales: 15 m residencial, 10 m medio y 6 m interes social.
- El tipo popular (arts. 317 a 319) solo lo gestionan organismos publicos de vivienda y no trae lote ni secciones propias: no se capturo. El campestre (art. 321) pide 1,200 m2 y 30 m de frente, con donacion de fraccionamiento suburbano (5 % mas 5 %, art. 329 fr. III).
- Manzanas de 150 m de largo como maximo (art. 308).

### Nayarit (`nayarit.json`)

- Ley de Fraccionamientos y Acciones de Urbanizacion del Estado de Nayarit. [Texto consultado](https://sds.nayarit.gob.mx/Content/files/Transparencia/Normatividad/LEY_FRACC_ACCIONES_URBANIZACION_NAY.pdf) el 2026-12-26. Vigencia: confirmada en la fuente. Periodico Oficial, 4 de abril de 2023; ultima reforma publicada el 8 de abril de 2024.
  - El reglamento de la ley (transitorio octavo) no se localizo: de el dependen las secciones viales.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `residencial` | 10 % (art. 56) | neta sin vialidad | fondo mínimo 35 m (art. 39) | 15 m (art. 39) | 110 hab/ha (art. 39) | sin fuente / sin fuente | sin fuente | sin fuente | 10 obras listadas (art. 77) |
| `medio` | 15 % (art. 57) | neta sin vialidad | fondo mínimo 25 m (art. 40) | 10 m (art. 40) | 150 hab/ha (art. 40) | sin fuente / sin fuente | sin fuente | sin fuente | 10 obras listadas (art. 77) |
| `interes_social` | 15 % (art. 58) | neta sin vialidad | 90 m² (art. 41) | 6 m (art. 41) | 300 hab/ha (art. 41) | sin fuente / sin fuente | sin fuente | sin fuente | 10 obras listadas (art. 77) |
| `popular` | 15 % (art. 58) | neta sin vialidad | fondo mínimo 18 m (art. 42) | 7 m (art. 42) | 300 hab/ha (art. 42) | sin fuente / sin fuente | sin fuente | sin fuente | 10 obras listadas (art. 77) |
| `campestre` | 5 % (art. 59) | neta sin vialidad | fondo mínimo 50 m (art. 46) | 20 m (art. 46) | 50 hab/ha (art. 46) | sin fuente / sin fuente | sin fuente | sin fuente | sin fuente |

No cuenta como cesión o donación: escurrimientos pluviales, zonas inundables, insalubres o pantanosas, grietas, cavernas, minas y fallas geologicas (art. 64); zonas de afectacion de depositos de combustible, lineas de alta tension, derechos federales o municipales, ductos de PEMEX e industrias contaminantes (art. 64); vias publicas, obras hidraulicas y sanitarias, camellones y banquetas se descuentan antes de calcular la donacion (art. 121 fr. II).
- La ley no fija largo maximo de calle cerrada ni dimension del retorno.
- Interes social: hasta 50 % de la superficie vendible puede ser multifamiliar y 15 % comercial (art. 41).
- Restricciones de construccion del residencial: 7 m en avenida y calle primaria, 5 m en secundaria y terciaria, 4 m en calle cerrada (art. 39).

### Nuevo Leon (`nuevo_leon.json`)

- Ley de Asentamientos Humanos, Ordenamiento Territorial y Desarrollo Urbano para el Estado de Nuevo Leon. [Texto consultado](https://www.hcnl.gob.mx/trabajo_legislativo/leyes/pdf/LEY%20DE%20ASENTAMIENTOS%20HUMANOS%20ORDENAMIENTO%20TERRITORIAL%20Y%20DESARROLLO%20URBANO%20PARA%20EL%20ESTADO%20DE%20NUEVO%20LEON.pdf) el 2026-12-26. Vigencia: confirmada en la fuente. Periodico Oficial 146-III del 27 de noviembre de 2017; ultima reforma 9 de marzo de 2026.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `urbanizacion_inmediata` | 17 % (art. 210 fr. I) o 22 m² por vivienda | vendible | 98 m² (art. 213 frs. I y II) | 7 m (art. 213 frs. I y II) | sin fuente | 13 m (art. 213 fr. VIII y 169 fr. VIII) / 2.5 m (art. 213 fr. VIII) | 200 m (art. 169 fr. VIII) | diametro 23.0 m (art. 213 fr. VIII) | 12 obras listadas (art. 208) |
| `urbanizacion_progresiva` | 17 % (art. 210 fr. I) o 22 m² por vivienda | vendible | 98 m² (art. 217) | 7 m (art. 217) | sin fuente | 13 m (art. 213 fr. VIII y 169 fr. VIII) / 2.5 m (art. 213 fr. VIII) | 200 m (art. 169 fr. VIII) | diametro 23.0 m (art. 213 fr. VIII) | 12 obras listadas (art. 208) |

No cuenta como cesión o donación: areas en canadas con periodo de retorno pluvial de 20 anos (art. 211); areas con restricciones federales o estatales (art. 211); cada area de cesion mide al menos 1,000 m2 (art. 211); hasta 30 % de la cesion puede ir en camellones o rotondas de 4 m o mas en vias colectoras o menores (art. 210); la cesion no se cubre en efectivo, salvo las excepciones de la ley (art. 210 y 212).
- La ley clasifica los habitacionales en urbanizacion inmediata y progresiva (art. 206).
- Plazo maximo de las obras: cinco anos desde la autorizacion (art. 208 fr. XIV).

### Queretaro (`queretaro.json`)

- Codigo Urbano del Estado de Queretaro. [Texto consultado](https://poderjudicialqro.gob.mx/biblio/leeDoc.php?cual=30333) el 2026-12-26. Vigencia: **sin confirmar**.
  - La copia consultada cita reformas hasta el Periodico Oficial del 21 de enero de 2019; confirmar reformas posteriores. La clasificacion de fraccionamientos esta en el articulo 139.

| Tipo | Cesión | Base | Lote mínimo | Frente mínimo | Densidad máxima | Calle local (derecho de vía / banqueta) | Cerrada: largo máximo | Retorno | Obras mínimas |
|---|---|---|---|---|---|---|---|---|---|
| `popular` | 10 % (art. 156) | bruta | sin fuente | sin fuente | sin fuente | sin fuente / 1.2 m (art. 152) | sin fuente | sin fuente | 11 obras listadas (art. 161 y 163) |
| `medio` | 10 % (art. 156) | bruta | sin fuente | sin fuente | sin fuente | sin fuente / 1.2 m (art. 152) | sin fuente | sin fuente | 11 obras listadas (art. 161 y 163) |
| `residencial` | 10 % (art. 156) | bruta | sin fuente | sin fuente | sin fuente | sin fuente / 1.2 m (art. 152) | sin fuente | sin fuente | 11 obras listadas (art. 161 y 163) |
| `campestre` | 10 % (art. 156) | bruta | sin fuente | sin fuente | sin fuente | sin fuente / 1.2 m (art. 152) | sin fuente | sin fuente | 11 obras listadas (art. 161 y 163) |

No cuenta como cesión o donación: fallas geologicas, barrancas, servidumbres de paso, acueductos, rios, cuerpos de agua, canales y drenes (art. 156 fr. X); lineas de alta tension, pozos, tanques, ductos, bancos de materiales y derechos de via de carreteras y vias ferreas (art. 156 fr. X); zonas arqueologicas e historicas, areas ambientales decretadas y plantas de tratamiento (art. 156 fr. X).
- El Codigo no fija lote ni frente minimos, densidades, secciones de arroyo, largo de calle cerrada ni retorno: estan en los programas y reglamentos municipales.
- Al menos 70 % de plantas nativas en la superficie de equipamiento (art. 138 bis).

## Jalisco: valores del programa contra la fuente

Los valores de Jalisco que ya traía el programa (tablas `ZONAS` y `JERARQ` de `motor.py`, cesión de 16 %) se compararon con la fuente.
No se cambió ninguno: las diferencias quedan aquí y en `verificacion_motor` de `jalisco.json` para que las decida el responsable del proyecto.

| Dato | En el programa | En la fuente | Resultado |
|---|---|---|---|
| ZONAS H1-U a H4-U: superficie, frente, COS, CUS, densidad, restricciones frontal y posterior | tabla ZONAS de motor.py | REZJ arts. 57 a 60, cuadros 11 a 14 | **coincide** |
| Cesion de 16 % del area bruta | cesion_pct = 16.0 | CUEJ art. 176 fr. I | **coincide**. El 16 % se sustituye por 3 m2 por habitante (tope 24 %) arriba de 137 viviendas por hectarea; el programa no evalua ese supuesto. |
| Derecho de via: colectora menor 17, subcolectora 13, local 10, tranquilizada 7 m | tabla JERARQ | REZJ arts. 305 a 307 y cuadro 46 | **coincide**. 13 y 10 m son las opciones menores que admite el reglamento (tambien 15 y 12 m). |
| Derecho de via de la colectora: 20 m | JERARQ colectora dv = 20 | REZJ art. 305 fr. X | **condicionado**. La regla general es 25 m; 20 m solo con lotes de 30 m o mas de frente y uso de baja intensidad. No se cambio el programa. |
| Pendiente maxima de la colectora: 8 % | JERARQ colectora pend = 8 | REZJ art. 305 fr. VII | **condicionado**. 8 % es para lomerio; en terreno plano el articulo da 4 %. No se cambio el programa. |
| Pendiente maxima: subcolectora 8 %, local 10 %; radio minimo: subcolectora 42 m, local 30 m | tabla JERARQ | REZJ arts. 306 fr. III y IV, 307 fr. III y IV | **coincide** |
| Radio minimo de colectora y colectora menor (42 m); pendiente y radio de la tranquilizada (10 % y 30 m) | tabla JERARQ | REZJ | **no localizado**. No aparecieron en los articulos leidos (305 a 308); falta leer el cuadro 46 en el original. |
| Largo maximo de calle con retorno | retorno_largo_max = 150 m; retorno_largo_ladera = 280 m | REZJ arts. 306 fr. VII y 307 fr. VIII: 300 m | **programa mas estricto** |
| Radio del retorno | radio_retorno = 10.2 m | REZJ arts. 306 fr. VIII y 307 fr. IX: 9 m (local de 10 o 12 m), 10 m (subcolectora de 13 m) | **programa cumple** |

## Pendientes

Estados pedidos que **no** se capturaron por no haber abierto una fuente que dijera los datos: Estado de México, Baja California Sur, Sinaloa y Colima.

Datos sin fuente por estado y tipo (el programa los avisa en cada corrida):

- **Aguascalientes, `residencial`**: densidad maxima; largo maximo de calle cerrada; dimension del retorno.
- **Aguascalientes, `medio`**: densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad de ingreso.
- **Aguascalientes, `popular`**: densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad de ingreso.
- **Aguascalientes, `interes_social`**: densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad de ingreso.
- **Chihuahua, `urbano_hasta_40_viv_ha`**: largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Chihuahua, `urbano_40_a_80_viv_ha`**: largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Chihuahua, `urbano_mas_de_80_viv_ha`**: porcentaje de cesion o donacion; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Chihuahua, `campestre`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Guanajuato, `popular_o_interes_social`**: frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad local; banqueta de la vialidad de ingreso.
- **Guanajuato, `residencial`**: frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad local; banqueta de la vialidad de ingreso.
- **Guanajuato, `campestre`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; banqueta de la vialidad local; banqueta de la vialidad de ingreso.
- **Jalisco, `H1-U`**: banqueta de la vialidad local.
- **Jalisco, `H2-U`**: banqueta de la vialidad local.
- **Jalisco, `H3-U`**: banqueta de la vialidad local.
- **Jalisco, `H4-U`**: banqueta de la vialidad local.
- **Michoacan, `residencial`**: largo maximo de calle cerrada.
- **Michoacan, `medio`**: largo maximo de calle cerrada.
- **Michoacan, `interes_social`**: largo maximo de calle cerrada.
- **Nayarit, `residencial`**: superficie minima de lote; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nayarit, `medio`**: superficie minima de lote; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nayarit, `interes_social`**: largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nayarit, `popular`**: superficie minima de lote; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nayarit, `campestre`**: superficie minima de lote; largo maximo de calle cerrada; dimension del retorno; obras minimas de urbanizacion; derecho de via de la vialidad local; banqueta de la vialidad local; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nuevo Leon, `urbanizacion_inmediata`**: densidad maxima; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Nuevo Leon, `urbanizacion_progresiva`**: densidad maxima; derecho de via de la vialidad de ingreso; banqueta de la vialidad de ingreso.
- **Queretaro, `popular`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; derecho de via de la vialidad de ingreso.
- **Queretaro, `medio`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; derecho de via de la vialidad de ingreso.
- **Queretaro, `residencial`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; derecho de via de la vialidad de ingreso.
- **Queretaro, `campestre`**: superficie minima de lote; frente minimo de lote; densidad maxima; largo maximo de calle cerrada; dimension del retorno; derecho de via de la vialidad local; derecho de via de la vialidad de ingreso.

Otros pendientes:

- Nayarit: localizar el reglamento de la ley (transitorio octavo), del que dependen las secciones viales.
- Querétaro, Michoacán y Aguascalientes: confirmar las reformas posteriores a la copia consultada; la de Aguascalientes es de 2016.
- Jalisco: leer el cuadro 46 del Reglamento Estatal de Zonificación en el original (arroyos y banquetas por jerarquía) y confirmar qué reglamento municipal rige.
- `planos.py` y `memorias.py` rotulan «16 % del área bruta» de forma fija en el cuadro y la memoria de cesión: con otro estado el rótulo debe leer `cesion_pct` y la norma guardada en el estado (`P["_norma"]`).
- La regla de Jalisco de 3 m² por habitante arriba de 137 viviendas por hectárea y los rangos de densidad de Nuevo León para la calle local no se evalúan solos.

## Estructura del archivo

```json
{
 "estado": "Nayarit", "clave": "nayarit", "tipo_omision": "interes_social",
 "ordenamientos": {"LFAUN": {"nombre": "...", "url": "https://...", "consulta": "2026-12-26", "publicacion": "...", "vigencia": "confirmada_en_fuente", "nota": "..."}},
 "equivalencia_motor": {"local": "secundaria", "colectora": "primaria"},
 "no_computa_cesion": [{"valor": "...", "articulo": "64", "fuente": "LFAUN"}],
 "tipos": {
  "interes_social": {
   "nombre": "Habitacional de interes social",
   "cesion_pct": {"valor": 15.0, "articulo": "58", "fuente": "LFAUN", "nota": "..."},
   "base_cesion": {"valor": "neta_sin_vialidad", "articulo": "55 y 64", "fuente": "LFAUN"},
   "lote_min_m2": {"valor": 90.0, "articulo": "41", "fuente": "LFAUN"},
   "frente_min_m": {"valor": 6.0, "articulo": "41", "fuente": "LFAUN"},
   "densidad_max": {"valor": 300, "articulo": "41", "fuente": "LFAUN", "unidad": "hab/ha"},
   "vialidades": {"secundaria": {"derecho_via_m": {"valor": null, "articulo": null, "fuente": null, "nota": "sin fuente verificada: capturar del ordenamiento vigente"}, "arroyo_m": {}, "banqueta_m": {}}},
   "cerrada_max_m": {"valor": null, "articulo": null, "fuente": null, "nota": "sin fuente verificada: capturar del ordenamiento vigente"},
   "retorno": {"valor": {"diametro_m": 23.0}, "articulo": "...", "fuente": "..."},
   "obras_minimas": {"valor": ["Agua potable", "..."], "articulo": "77", "fuente": "LFAUN"}
  }
 },
 "notas": ["..."]
}
```

- Cada dato es `{"valor", "articulo", "fuente"}` más `nota` opcional; `fuente` es la clave de un ordenamiento del mismo archivo.
- Un dato que no se encontró va con `valor: null` y la nota `sin fuente verificada: capturar del ordenamiento vigente`. Nunca se rellena con un valor estimado.
- Opcionales por tipo: `cesion_m2_por_vivienda`, `fondo_min_m`, `cos`, `cus`, `restriccion_frontal_m`, `restriccion_posterior_m`.
- `densidad_max` lleva `unidad`: `viv/ha` o `hab/ha`.
- `base_cesion` es una de las claves de la tabla «Base de la cesión».
- `equivalencia_motor` dice qué vialidad del estado alimenta la calle local y la de ingreso del motor.
- `vigencia` del ordenamiento: `confirmada_en_fuente` cuando el texto consultado muestra su última reforma; si no, `no_confirmada` y el programa lo avisa.

## Cómo agregar un estado

1. Abra el texto vigente de la ley, código o reglamento en el sitio del congreso estatal o del periódico oficial y anote la liga y la fecha de consulta.
2. Copie un archivo parecido (por ejemplo `nayarit.json`) a `normas/<estado>.json`, con `clave` igual al nombre del archivo.
3. Capture cada dato con su artículo. Registre el dato, no el párrafo de la ley. Lo que no encuentre déjelo en `null` con la nota de «sin fuente».
4. Valide: `python3 normas.py <estado>` y `python3 -m pytest -q tests/test_normas.py` (las pruebas recorren todos los archivos de la carpeta).
5. Agregue el estado a las tablas de este documento.
