# Reglas de diseño

Estas son las reglas que aplica la herramienta al lotificar y al calcular. Cada una dice de dónde sale:

- **Norma**: el valor viene de una ley o reglamento. Depende del estado y del tipo de fraccionamiento que elijas en `[normativa]`, y el municipio puede pedir algo más estricto. Ver [Normativa por estado](normativa_por_estado.md).
- **Criterio**: es una decisión de diseño de la herramienta. Puedes cambiarla con el parámetro indicado.
- **Supuesto**: es un valor de cálculo provisional. Debes sustituirlo con un dato oficial (factibilidad, mecánica de suelos, curva de lluvia).

Esta página no cita artículos. Lo normativo, con su artículo y la liga del texto consultado, está en [`normas/README.md`](../normas/README.md). Los valores que se muestran aquí como "por omisión" son los de Jalisco. Cuando la ley de un estado no trae un dato, el programa usa el valor por omisión y lo avisa en las observaciones.

La columna "Parámetro" trae el nombre interno (el de `[avanzado.lotificacion]` y `[avanzado.planos]`). Los más usados tienen su lugar en las secciones principales del archivo de parámetros: ver la [Guía de uso](guia_de_uso.md#8-todos-los-parámetros).

La herramienta no sustituye la lectura de la norma ni el dictamen de la autoridad.

---

## 1. Áreas

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| Cesión para destinos, como porcentaje del área bruta. Si la ley del estado la mide sobre otra superficie, el programa la convierte y la revisa al terminar | 16 % | Norma (varía por estado y tipo de fraccionamiento). Lo que escribas en `cesion_pct` manda | `cesion_pct` |
| Todo lo verde cuenta como cesión: parques, franjas, ribera, isletas. El sitio de la planta de tratamiento también se suma ahí | — | Criterio. Confirma con el municipio qué áreas acepta como cesión | — |
| Un polígono de cesión muy chico no se deja suelto: se integra al lote o comercio vecino y la misma superficie se repone junto a un parque | Menor a 60 m² | Criterio | `cesion_min_poligono` |
| Infraestructura urbana limitada a un tope del área bruta | 0.5 % | Criterio | `infra_max_pct` |
| Metas de área vendible y de vialidad. Sirven para comparar trazas y para el estatus del cuadro | Vendible 56 a 65 %; vialidad 19 a 23 % | Criterio | `meta_vendible`, `meta_vialidad` |
| Área comercial como porcentaje del predio | 0 % | Criterio (la norma local puede pedir un mínimo) | `comercial_pct` |

## 2. Lotes

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| Frente y superficie mínimos del lote según la zona | H4-U: 6 m y 90 m² (tabla completa en la [Guía de uso](guia_de_uso.md#81-las-secciones-del-archivo-toml)) | Norma | `zona` |
| El lote tipo nunca baja del mínimo de la zona. Puedes pedir un mínimo mayor | — | Norma + criterio | `lote` |
| Densidad máxima de viviendas por hectárea según la zona. Si se rebasa, se observa | H4-U: 58 | Norma | `zona` |
| COS y CUS por zona, para calcular desplante y construcción máximos de cada lote | H4-U: 0.8 y 1.6 | Norma | `zona` |
| Todo lote tiene frente a calle. El lote sin frente mínimo se fusiona con su vecino o se reubica | — | Criterio | — |
| El frente se mide como cuerda sobre el paramento | — | Criterio | — |
| Tope de superficie de lote. El que lo rebasa se parte en dos si su frente alcanza | 2.25 veces el lote tipo | Criterio | `lote_area_max_factor` |
| Si un lote de más no se puede partir, su fondo excedente pasa a la cesión vecina y la misma superficie sale de un parque como lotes con frente a calle. La cesión no cambia de tamaño, pero pierde frente a calle | Activado | Criterio | `lote_excedente_a_cesion` |
| Lote con fondo muy largo: se reporta | Más de 30 m | Criterio | `lote_fondo_max` |
| En los retornos, el frente del lote es mayor para que quepa el acceso vehicular | 1.25 veces el frente tipo | Criterio | `frente_retorno_factor` |

## 3. Vialidad

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Un solo eje vial en el ingreso.** Alrededor de la entrada solo corre la avenida | Despeje de 60 m | Criterio | `despeje_acceso` |
| El ingreso principal es `SALIDA 1`. Una segunda salida se intenta ligar a la red con un tramo de calle local. Si el tramo es muy largo, cuesta demasiados lotes, descuadra la cesión o deja zonas sin servir, la liga se descarta y se explica | Tramo de hasta 90 m; hasta 6 lotes | Criterio | Se marca en el DXF; `salida_liga_max`, `salida_liga_lotes_max` |
| **Calles cerradas con retorno**, con remate recto de lotes | 4 lotes en el remate | Criterio | `retorno_lotes`, `retorno_lotes_n` |
| Radio del retorno | 10.2 m a paramento (9 m de arroyo con banqueta de 1.2 m) | Norma cuando el estado la fija; si no, criterio. Confirma con el municipio y protección civil | `radio_retorno` |
| Largo máximo de calle cerrada | 150 m | Norma cuando el estado lo fija (el programa baja al máximo del estado); si no, criterio | `retorno_largo_max` |
| Largo máximo de manzana | 180 m | Criterio; la norma local puede fijar otro | `manzana_largo` |
| Sección mínima (derecho de vía) según la jerarquía de la calle. Si tu sección es menor, se observa | Subcolectora 13 m; local 10 m | Norma | `colectora`, `local` |
| Pendiente máxima y radio mínimo según la jerarquía. Se revisa tramo por tramo | Local: 10 % y 30 m; colectoras: 8 % y 42 m | Norma | `colectora`, `local` |
| Ancho de banqueta. Si es menor a 2.50 m o no hay banqueta en ambos lados, se observa | Banqueta de 1.2 m en 2 lados | Norma (el programa cita la NOM-004-SEDATU-2023; confirma con el municipio o el régimen de condominio) | `colectora`, `local` |

## 4. Cauces, restricciones y afectaciones

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Franja junto a cauces y cuerpos de agua**: no se lotifica | 10 m por lado | Norma (la fija la delimitación de zona federal; confirma con CONAGUA) | `franja_restriccion` |
| Un cauce dibujado por su eje recibe un semiancho | 10 m | Supuesto; sustituye con el levantamiento del cauce | `cauce_semiancho` |
| Un cuerpo de agua dibujado por su orilla: la franja se mide desde la orilla | — | Criterio | — |
| La franja de ribera cuenta como cesión | — | Criterio; confirma con el municipio | — |
| A una vialidad existente o afectación que cruza el predio se le reserva su sección | 20 m | Supuesto; sustituye con la sección oficial | `afectacion_seccion` |

## 5. Casa club e infraestructura

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Casa club** colindando con área verde de cesión, al fondo de una calle. Es área privativa | Una por cada 80 lotes en H3-U y H4-U; una por cada 40 en las demás | Criterio | `casa_club_cada` |
| Separación entre casas club | 110 m | Criterio | `casa_club_sep` |
| **Infraestructura urbana** (sitios para equipos de las redes) con tope | 0.5 % del área bruta | Criterio | `infra_max_pct` |
| Sitio para planta de tratamiento, si se pide. Solo se reserva el sitio; no se diseña la planta | 600 m² | Criterio | `ptar`, `ptar_m2` |

## 6. Redes

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Todas las redes corren solo por vialidad o área de cesión, nunca sobre lotes.** Aplica a agua, drenaje, media tensión, baja tensión y alumbrado | — | Criterio | — |
| Drenaje por gravedad siempre que el terreno lo permita; cárcamo de bombeo solo donde no | — | Criterio | `contra`, `contra_tol` |
| Drenaje revisado **a tubo parcialmente lleno**: llenado máximo y velocidades mínima y máxima. Lo que rebasa queda en REVISAR; el programa no recorta pendiente ni velocidad | Llenado 0.80; 0.30 a 5.0 m/s | Supuesto; confirma con el organismo operador | `llenado_max`, `v_min_ds`, `v_max_ds` |
| Colchón mínimo sobre el tubo, pendiente mínima y distancia máxima entre pozos | 0.90 m; 0.004; 80 m | Supuesto; confirma con el organismo operador | `colchon`, `s_min`, `tramo_max` |
| Agua potable: presiones admisibles con gasto y sin gasto | 10 a 50 mca | Supuesto; confirma con el organismo operador | `pres_min`, `pres_max` |
| Transformadores: se elige la menor capacidad que cumple, sin pasar de la carga máxima | 80 % de carga; hasta 100 kVA | Supuesto; confirma con CFE | `carga_trafo`, `kvas_trafo`, `kva_trafo` |
| Media tensión con balance de fases | — | Criterio | — |
| Baja tensión: caída de tensión máxima y corriente dentro de la capacidad del cable | 3 % | Supuesto; confirma con CFE y la NOM-001-SEDE | `dv_max`, `cables_bt` |
| Acometidas por registro y largo de acometida | 4 y 15 m | Criterio; confirma con CFE | `max_acom_reg`, `long_acom_max` |
| Alumbrado en todas las calles, con separación máxima entre postes. Cada poste se lleva al lindero entre dos lotes más cercano; si con eso se abre un claro mayor al máximo, se agrega un poste | 30 m | Criterio; falta el estudio fotométrico | `sep_lum` |
| Cada transformador se ubica en área verde, en lote comercial o en banqueta entre dos lotes. La hoja ELECTRICO dice dónde quedó cada uno | — | Criterio; confirma con CFE | — |
| El alumbrado se alimenta de los transformadores de la red | — | Criterio; confirma con CFE y el municipio | — |

## 7. Rasantes y terracerías

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Rasantes sin columpios**: dentro de un tramo la rasante no baja y vuelve a subir, para no dejar puntos bajos donde se junte el agua | Activado | Criterio | `rasante_sin_columpios` |
| **Pendiente mínima obligada** en todos los tramos, para que el agua corra. Donde el terreno no la da, se logra con terraplén, que se reporta | 0.5 % | Criterio | `pend_min` (en el `.toml`: `[vialidades] pendiente_minima`) |
| Curvas verticales en los quiebres. El K mínimo sale de la velocidad de proyecto, con la tabla del manual de proyecto geométrico de la SCT que trae el programa | 30 km/h en calle local, 40 km/h en avenida | Norma de referencia + supuesto de velocidad | `vel_local`, `vel_avenida`, `kv_*` |
| Meseta antes de desembocar en la avenida | 6 m | Criterio | `meseta_largo` |
| La calle que baja desde la avenida empata con una sola curva vertical, siempre bajando; en la que sube, el quiebre se deja y se reporta con su valor, porque suavizarlo crearía un columpio | Quiebre mayor a 0.5 % | Criterio | `quiebre_tol` |
| **Cadenamientos solo en el plano de rasantes** (N-R-01), a cada 20 m. Los demás planos no los llevan, para no encimar información | — | Criterio | — |
| Terracerías calculadas a subrasante, por promedio de áreas extremas, con despalme, abundamiento y compactación | 0.20 m; 1.25; 0.90 | Supuesto; confirma con mecánica de suelos | `despalme`, `abundamiento`, `compactacion` |
| Un solo cálculo de terracerías para el resumen, los planos, el Excel y la memoria | — | Criterio | — |
| Corte o terraplén alto: se observa que hace falta muro o estudio de estabilidad | Más de 3 m | Criterio | `altura_max_talud` |

## 8. Pavimento

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| **Pavimento por tipo de calle**: la avenida y la calle local se dimensionan por separado, cada una con su tránsito | 200,000 y 50,000 ejes equivalentes | Supuesto; sustituye con el aforo | `esal` |
| Método AASHTO 93. Flexible para empedrado, adoquín y asfalto; rígido para concreto e híbrido | — | Método de referencia | `pavimento` |
| Cada tipo de pavimento parte de espesores mínimos. El programa engrosa base y subbase lo necesario, hasta un tope | Base hasta 0.30 m; subbase hasta 0.40 m | Criterio | `base_max`, `subbase_max` |
| Resistencia del terreno | CBR 5 % | Supuesto; sustituye con mecánica de suelos | `cbr` |
| Coeficiente estructural del empedrado | 0.12 | Supuesto sin tabla oficial (AASHTO 93 no trae empedrado); confirma con mecánica de suelos | — |
| Adoquín de 8 cm sobre cama de arena: su aporte es el número estructural de 1.82 de ICPI Tech Spec 4 | — | Referencia con fuente; valida con el fabricante | — |
| Geocelda en base o subbase: el factor de mejora se aplica solo a la altura de la celda | 1.3 en 0.15 m | Supuesto; lo define el fabricante | `geocelda`, `geocelda_factor` |
| Bombeo del arroyo | 2 % | Criterio | `bombeo` |

## 9. Planos

| Regla | Origen |
|---|---|
| Cada plano lleva solo lo de su especialidad | Criterio |
| Lámina apaisada de tamaño estándar (de 90 × 60 a 180 × 90 cm) y escala normalizada (de 1:500 a 1:2000). Un predio que no cabe pide lámina más larga o escala menor | Criterio |
| Los planos se numeran "n de N", con índice en la primera lámina, y se juntan en un solo PDF | Criterio |
| El dibujo original del predio va de fondo, en tono tenue, en el DXF y en el PDF | Criterio |
| Ningún cuadro, nota o pie de plano se encima con otro ni con el dibujo. Se comprueba con `revisar_laminas.py` | Criterio |

---

## Cómo se elige la traza

El programa arma varias trazas (malla recta en varias orientaciones, malla curva paralela a las curvas de nivel, orgánica) y les pone un puntaje. Gana la de mayor puntaje. El puntaje:

- sube con el porcentaje de área vendible;
- baja si la vialidad rebasa su meta máxima;
- baja si quedan zonas sin calle que las sirva;
- baja con el volumen de terracerías de las calles.

Todas las trazas probadas quedan en el RESUMEN ("Trazas evaluadas") y en la hoja COMPARATIVO de `_cuadros.xlsx`. Si prefieres otra, fuerza el estilo con `modo`, en la sección `[trazo]`.

## Si no estás de acuerdo con una regla

- Si es **criterio** con parámetro: cámbialo en tu archivo de parámetros y vuelve a correr.
- Si es **criterio** sin parámetro: ajusta el resultado a mano en el DXF, o propón el cambio (ver [CONTRIBUTING.md](../CONTRIBUTING.md)).
- Si es **norma** y el valor no corresponde a tu municipio: captura el valor correcto en tu archivo (lo que escribes manda). Si el dato de la ley estatal está mal o falta, avísanos para actualizar `normas/`.
