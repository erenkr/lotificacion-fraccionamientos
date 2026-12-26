# Reglas de diseño

Estas son las reglas que aplica la herramienta al lotificar y al calcular. Cada una dice de dónde sale:

- **Norma**: el valor viene de un reglamento o norma. El valor exacto depende del estado y del municipio. Consulta el archivo de tu estado en `normas/` y verifica contra el texto vigente.
- **Criterio**: es una decisión de diseño de la herramienta. Puedes cambiarla con el parámetro indicado.
- **Supuesto**: es un valor de cálculo provisional. Debes sustituirlo con un dato oficial (factibilidad, mecánica de suelos, curva de lluvia).

<!-- CONFIRMAR AL FUSIONAR: normativa por estado. Hoy los valores de norma están fijos en el código con los criterios de Jalisco (tablas ZONAS y JERARQ de motor.py). Cuando entre normas/ con un JSON por estado y los parámetros "estado" y "tipo_fraccionamiento", confirmar qué reglas de esta página toman su valor de ahí (cesión, lote mínimo, secciones, pendientes) y ajustar la columna "Origen". -->
Esta página no cita artículos. Lo normativo, con su fuente, está en `normas/`. La herramienta no sustituye la lectura de la norma ni el dictamen de la autoridad.

---

## 1. Áreas

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| Cesión para destinos, como porcentaje del área bruta | 16 % | Norma (varía por estado y tipo de fraccionamiento) | `cesion_pct` |
| Todo lo verde cuenta como cesión: parques, franjas, ribera, isletas. El sitio de la planta de tratamiento también se suma ahí | — | Criterio. Confirma con el municipio qué áreas acepta como cesión | — |
| Un polígono de cesión muy chico no se deja suelto: se integra al lote o comercio vecino y la misma superficie se repone junto a un parque | Menor a 60 m² | Criterio | `cesion_min_poligono` |
| Infraestructura urbana limitada a un tope del área bruta | 0.5 % | Criterio | `infra_max_pct` |
| Metas de área vendible y de vialidad. Sirven para comparar trazas y para el estatus del cuadro | Vendible 56 a 65 %; vialidad 19 a 23 % | Criterio | `meta_vendible`, `meta_vialidad` |
| Área comercial como porcentaje del predio | 0 % | Criterio (la norma local puede pedir un mínimo) | `comercial_pct` |

## 2. Lotes

| Regla | Valor por omisión | Origen | Parámetro |
|---|---|---|---|
| Frente y superficie mínimos del lote según la zona | H4-U: 6 m y 90 m² (tabla completa en la [Guía de uso](guia_de_uso.md#81-lotificación-archivo-de-motorpy)) | Norma | `zona` |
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
| El ingreso principal es `SALIDA 1`. Una segunda salida se registra y se reporta, pero no se liga sola | — | Criterio | Se marca en el DXF |
| **Calles cerradas con retorno**, con remate recto de lotes | 4 lotes en el remate | Criterio | `retorno_lotes`, `retorno_lotes_n` |
| Radio del retorno | 10.2 m a paramento (9 m de arroyo con banqueta de 1.2 m) | Criterio; confirma el radio que pide el municipio y protección civil | `radio_retorno` |
| Largo máximo de calle cerrada | 150 m | Criterio; la norma local puede fijar otro | `retorno_largo_max` |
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
| Pendiente mínima para que el agua corra. Se acepta el terraplén que resulte | 0.5 % | Criterio | `pend_min` |
| Curvas verticales en los quiebres. El K mínimo sale de la velocidad de proyecto, con la tabla del manual de proyecto geométrico de la SCT que trae el programa | 30 km/h en calle local, 40 km/h en avenida | Norma de referencia + supuesto de velocidad | `vel_local`, `vel_avenida`, `kv_*` |
| Meseta antes de desembocar en la avenida | 6 m | Criterio | `meseta_largo` |
| Las curvas verticales de los cruces se verifican (si caben o no), pero no se dibujan en el perfil: se proyectan en el ejecutivo | — | Alcance | — |
| **Cadenamientos a cada 20 m solo en el plano de rasantes** (N-R-01). Los demás planos no los llevan, para no encimar información | — | Criterio | — |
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
| Geocelda en base o subbase: el factor de mejora se aplica solo a la altura de la celda | 1.3 en 0.15 m | Supuesto; lo define el fabricante | `geocelda`, `geocelda_factor` |
| Bombeo del arroyo | 2 % | Criterio | `bombeo` |

## 9. Planos

| Regla | Origen |
|---|---|
| Cada plano lleva solo lo de su especialidad | Criterio |
| El dibujo original del predio va de fondo, en tono tenue | Criterio |
| Ningún cuadro, nota o pie de plano se encima con otro ni con el dibujo. Se comprueba con `revisar_laminas.py` | Criterio |

<!-- CONFIRMAR AL FUSIONAR: agregar aquí la regla de lámina estándar y escala normalizada cuando entre. -->

---

## Cómo se elige la traza

El programa arma varias trazas (malla recta en varias orientaciones, malla curva paralela a las curvas de nivel, orgánica) y les pone un puntaje. Gana la de mayor puntaje. El puntaje:

- sube con el porcentaje de área vendible;
- baja si la vialidad rebasa su meta máxima;
- baja si quedan zonas sin calle que las sirva;
- baja con el volumen de terracerías de las calles.

Todas las trazas probadas quedan en la hoja COMPARATIVO de `_cuadros.xlsx`. Si prefieres otra, fuerza el estilo con el parámetro `modo`.

## Si no estás de acuerdo con una regla

- Si es **criterio** con parámetro: cámbialo en tu archivo de parámetros y vuelve a correr.
- Si es **criterio** sin parámetro: ajusta el resultado a mano en el DXF, o propón el cambio (ver [CONTRIBUTING.md](../CONTRIBUTING.md)).
- Si es **norma** y el valor no corresponde a tu estado o municipio: corrige el parámetro y avísanos para actualizar `normas/`.
