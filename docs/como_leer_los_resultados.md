# Cómo leer los resultados

Qué es cada archivo que entrega la herramienta, cómo interpretarlo y qué datos debes sustituir antes de usarlo en un trámite.

Contenido:

1. [Por dónde empezar](#1-por-dónde-empezar)
2. [Los planos](#2-los-planos)
3. [Las memorias de cálculo](#3-las-memorias-de-cálculo)
4. [Los libros de Excel](#4-los-libros-de-excel)
5. [Qué significan CUMPLE y REVISAR](#5-qué-significan-cumple-y-revisar)
6. [Cómo cambiar un dato en azul](#6-cómo-cambiar-un-dato-en-azul)
7. [Supuestos que debes sustituir](#supuestos-que-debes-sustituir)

Los nombres de archivo de esta guía son los del ejemplo incluido. Con tu predio, en lugar de `EJEMPLO` aparece el nombre de tu proyecto.

---

## 1. Por dónde empezar

<!-- CONFIRMAR AL FUSIONAR: nombre y formato del RESUMEN que deja fraccionar.py, y carpetas 01 a 04. Hoy el resumen es el archivo _resumen.json y la hoja RESUMEN de _cuadros.xlsx. -->
1. **El RESUMEN.** Superficies, número de lotes y observaciones.
2. **Las observaciones.** Es la lista de lo que el programa encontró y no resolvió solo. Están en la hoja OBSERVACIONES de `EJEMPLO_cuadros.xlsx`. Cada una dice qué pasa y, casi siempre, qué hacer.
3. **La imagen de la lotificación** (`EJEMPLO_lotificacion.png`). Un vistazo basta para saber si la traza tiene sentido.
4. Después, los planos y las memorias.

Ejemplos de observaciones reales del predio de muestra:

- "Local: banqueta de 1.20 m en 2 lado(s); la NOM-004-SEDATU-2023 pide 2.50 m mínimo en vía terciaria... Confirmar con el municipio o el régimen de condominio."
- "Lotes mayores a 270 m² (2.25 veces el lote tipo): 5... Su frente no alcanza para partirlos..."
- "Cruces: 3 quiebres de pendiente mayores a 0.5 %... piden curva vertical o meseta en el ejecutivo."

Una observación no es un error del programa. Es un punto que debe decidir el proyectista.

---

## 2. Los planos

Son 11. Cada uno sale en tres formatos: **DXF** (para editar en AutoCAD), **PDF** (para imprimir y compartir) y **PNG** (imagen para ver rápido).

<!-- CONFIRMAR AL FUSIONAR: formato de lámina estándar, escala normalizada y PDF único del juego de planos. Indicar aquí el tamaño de lámina, las escalas posibles y el nombre del PDF único. -->
Los planos salen en formato de lámina estándar, a una escala normalizada, y además en un solo PDF con el juego completo.

Todos los planos llevan el dibujo original del predio de fondo, en tono tenue; el norte; el rótulo con escala gráfica, y un cuadro de datos. Cada plano trae solo lo de su especialidad.

| Clave | Plano | Qué muestra | Qué revisar |
|---|---|---|---|
| LOT-01 | Manzanero y lotificación | Manzanas y lotes numerados, usos, cuadro de manzanas y cuadro de áreas | Que la traza y el número de lotes sean lo que esperabas |
| VTRA-01 | Vialidades | Ejes de calle con su tramo, jerarquía y sección; radios de retorno; cuadro de vialidades; secciones tipo | Secciones contra lo que pide el municipio |
| N-R-01 | Niveles y rasantes | Planta con cadenamientos a cada 20 m y perfiles longitudinales (terreno y rasante) de cada calle; cuadro de cruceros | Pendientes, cortes y terraplenes; cruces que piden curva vertical |
| ACD-01 | Áreas de cesión | Cada polígono de cesión con su superficie; cuadro de áreas de cesión | Que la cesión sume el porcentaje requerido y tenga frente a calle |
| DS-01 | Drenaje sanitario | Atarjeas y colectores por vialidad, con diámetro, longitud y pendiente por tramo; pozos de visita; cuadro de pozos y resumen de la red | Tramos marcados REVISAR; profundidad de pozos; punto de descarga |
| AP-01 | Agua potable | Red por vialidad con diámetros; resumen de la red | Presiones; la fuente es un tanque supuesto |
| MT-01 | Media tensión | Línea de media tensión y transformadores; balance de fases | Punto de conexión con CFE |
| BT-01 | Baja tensión | Circuitos de 240/120 V, registros y acometidas; cuadro de circuitos | Caída de tensión y capacidad del cable por circuito |
| AL-01 | Alumbrado público | Postes y circuitos; luminarias por calle y resumen | Separación entre postes; falta el estudio fotométrico |
| ESC-01 | Escurrimientos pluviales | Sentido en que corre el agua por cada calle, con su pendiente; puntos bajos y gasto en cada uno | Puntos bajos: ahí hace falta una obra de captación |
| PAV-01 | Secciones y pavimento | Secciones tipo y estructura de pavimento por tipo de calle (avenida y local) | Espesores contra mecánica de suelos |

Notas para leerlos:

- Los **cadenamientos a cada 20 m** aparecen solo en N-R-01. En VTRA-01 cada tramo trae anotado su cadenamiento inicial y final.
- En N-R-01 y PAV-01 la **escala vertical está exagerada 5 veces** para que se aprecien las pendientes.
- Todas las redes (agua, drenaje, eléctrica, alumbrado) corren **solo por vialidad o área de cesión**, nunca sobre lotes.
- Si marcaste `SALIDA 2`, aparece dibujada. Recuerda que el programa no la liga a la red vial.

El paso de lotificación deja además tres imágenes rápidas: `_lotificacion.png` (la traza), `_cos.png` (la lotificación con el desplante máximo de cada lote) y `_rasantes.png` (rasantes sobre el terreno), y un `_lotificacion.dxf`.

---

## 3. Las memorias de cálculo

Son 5 documentos de Word. Todos terminan con la sección **"Supuestos y pendientes que deben confirmarse"**. Léela siempre: dice qué datos no vienen de una factibilidad ni de un estudio.

| Archivo | Qué calcula | Qué no incluye |
|---|---|---|
| `EJEMPLO_memoria_agua_potable.docx` | Gastos de diseño (medio, máximo diario, máximo horario), pérdidas y presiones por tramo, con gasto y sin gasto | La fuente real: supone un tanque en el punto alto |
| `EJEMPLO_memoria_alcantarillado_sanitario.docx` | Gastos y funcionamiento hidráulico por tramo, a tubo lleno y parcialmente lleno; cárcamos de bombeo si se necesitan | Perfiles de la red, detalles de pozos, diseño de la planta de tratamiento |
| `EJEMPLO_memoria_pluvial.docx` | Sentido de escurrimiento por vialidad y gasto por punto bajo, con el método racional | Colectores pluviales, obras de retención, estudio hidrológico de cauces |
| `EJEMPLO_memoria_electrica.docx` | Demanda y transformadores, media tensión y balance de fases, caída de tensión en baja tensión, alumbrado | Corto circuito, coordinación de protecciones, sistema de tierras, estudio fotométrico |
| `EJEMPLO_memoria_rasantes_y_pavimentos.docx` | Rasantes por tramo, transiciones en los cruces, terracerías y su balance, estructura de pavimento por tipo de calle con AASHTO 93 | Curvas verticales dibujadas en el perfil; estabilidad de taludes |

---

## 4. Los libros de Excel

Son tres. Tienen fórmulas: si cambias un dato, los resultados que dependen de él se recalculan.

### 4.1 `EJEMPLO_cuadros.xlsx` (lo deja la lotificación)

| Hoja | Contenido |
|---|---|
| RESUMEN | Cuadro de superficies: área bruta, habitacional, comercial, vendible, vialidad, cesión, infraestructura. Con metas y estatus. También lotes, lote promedio, densidad y terracerías |
| LOTES | Cada lote con su manzana, superficie, frente, desplante (COS) y construcción (CUS) máximos, y si cumple frente y superficie mínimos |
| MANZANAS | Lotes y superficie por manzana |
| ACD_CB | Cada polígono de cesión, comercio, infraestructura y casa club con su superficie |
| VIALIDADES | Cada tramo con longitud, sección, pendiente, radio, corte y relleno, y si cumple |
| COMPARATIVO | Las trazas que probó el programa, con lotes y porcentajes. La elegida es la de mayor puntaje |
| PARAMETROS | Los parámetros con que se corrió |
| OBSERVACIONES | La lista de observaciones |
| RASANTES | Perfil de cada calle a cada 5 m: terreno natural y rasante |

### 4.2 `EJEMPLO_memoria_calculo.xlsx` (lo deja el paso de planos)

Es el libro de cálculo de las ingenierías. Es el respaldo numérico de los planos y de las memorias en Word.

| Hoja | Contenido |
|---|---|
| PARAMETROS | Todos los datos de diseño, con su unidad y su criterio. En azul, los que puedes cambiar |
| SANITARIO | Gastos y funcionamiento hidráulico por tramo de drenaje, con estatus |
| REL_HIDRAULICAS | Tabla de consulta del tubo circular parcialmente lleno. No se edita |
| CARCAMOS | Cárcamos de bombeo y líneas a presión. El golpe de ariete es una estimación preliminar |
| POZOS | Cuadro de pozos de visita con su profundidad y estatus |
| AGUA_POTABLE | Gastos, pérdidas y presiones por tramo, con estatus |
| PLUVIAL | Gasto por punto bajo |
| ELECTRICO | Cuadro de cargas por transformador, balance de fases y alumbrado. Los parámetros eléctricos están en azul, en las columnas N a Q |
| BAJA_TENSION | Caída de tensión y capacidad por circuito, con estatus |
| TERRACERIAS | Volúmenes de corte y terraplén por cadenamiento |
| PAVIMENTO | Estructura por tipo de calle y revisión AASHTO 93. Los espesores están en azul |

### 4.3 `EJEMPLO_cuadros_de_areas.xlsx` (lo deja el paso de memorias)

Los cuadros en el formato que se acostumbra entregar con el plano de lotificación.

| Hoja | Contenido |
|---|---|
| Tabla General | Cuadro de superficies del fraccionamiento |
| Tabla de Manzanas | Lote por lote, agrupados por manzana |
| Habitacional | Resumen habitacional por manzana |
| Tabla ACD | Áreas de cesión para destinos |
| Comercio Barrial | Lotes comerciales |
| IN-U | Infraestructura urbana |
| Casa Club | Casa club (área privativa) |
| Tabla Vialidad | Superficie, longitud y sección por calle |

---

## 5. Qué significan CUMPLE y REVISAR

Cada renglón que se compara contra un límite trae una columna de estatus.

- **CUMPLE**: el valor está dentro del límite capturado en los parámetros.
- **REVISAR**: el valor rebasa el límite. El programa **no lo corrige solo**: te lo señala para que decidas.

Dos cosas importantes:

1. **CUMPLE no quiere decir "aprobado".** Quiere decir que cumple con el límite que está en los parámetros. Si ese límite es un supuesto (y varios lo son), el CUMPLE vale lo que valga el supuesto.
2. **REVISAR no quiere decir "está mal".** Quiere decir que una persona debe verlo.

Dónde aparece y qué hacer:

| Dónde | Qué se compara | Qué hacer si dice REVISAR |
|---|---|---|
| RESUMEN (cuadros) | Vendible y vialidad contra sus metas; cesión contra el porcentaje requerido | Ajustar lote tipo, secciones o metas y volver a lotificar |
| LOTES | Frente y superficie de cada lote contra el mínimo de la zona | Ver el lote en el plano; ajustarlo a mano o cambiar el lote tipo |
| VIALIDADES | Pendiente y radio de cada tramo contra su jerarquía | Revisar el tramo en N-R-01 |
| SANITARIO y plano DS-01 | Llenado del tubo, velocidad mínima y máxima, profundidad | Cambiar diámetro o pendiente del tramo. El programa no recorta pendiente ni velocidad |
| POZOS | Profundidad contra el máximo | Revisar caídas o el trazo de la red |
| CARCAMOS | Velocidad en la línea, arranques por hora, presión de trabajo | Revisar el equipo y la clase de tubería |
| AGUA_POTABLE | Presión contra el mínimo y el máximo. Dice "ALTA: REVISAR" o "BAJA: REVISAR" | Alta: válvula reductora. Baja: revisar la fuente o los diámetros |
| ELECTRICO | Carga de transformadores, acometidas por registro, largo de acometida, circuitos de alumbrado | Agregar transformador o registro |
| BAJA_TENSION | Caída de tensión y corriente contra la capacidad del cable | Cable mayor o circuito más corto |
| PAVIMENTO | Estructura provista contra la requerida | Ajustar los espesores en azul |

Otros textos que verás:

- **PEND. MINIMA** (rasantes): el tramo quedó en la pendiente mínima. Es aviso, no falla.
- **CABE / NO CABE: REVISAR** (cuadro de cruceros): si la curva vertical cabe en el espacio disponible del cruce.

---

## 6. Cómo cambiar un dato en azul

En los libros de Excel, **el texto en azul es un dato que puedes cambiar**. Lo que no está en azul es fórmula o resultado: no lo sobrescribas.

Para probar un valor:

1. Abre `EJEMPLO_memoria_calculo.xlsx` y ve a la hoja PARAMETROS.
2. Cambia el dato en azul. Por ejemplo, la dotación de 300 a 250.
3. Las hojas que dependen de él se recalculan al momento. Revisa los estatus.

**Importante: el Excel no actualiza los planos ni las memorias en Word.** Sirve para probar. Cuando ya decidiste el valor:

1. Escríbelo en tu archivo de parámetros (`.json`). Por ejemplo: `"dotacion": 250.0`. El nombre de cada parámetro está en la [Guía de uso](guia_de_uso.md#8-todos-los-parámetros).
2. Vuelve a correr planos y memorias.

En `EJEMPLO_cuadros.xlsx`, la hoja PARAMETROS también tiene datos en azul (metas, cesión, lote tipo). Las metas se reflejan en el estatus del RESUMEN. Para que cambie la lotificación hay que capturar el valor en el archivo de parámetros y volver a correr la lotificación.

---

## Supuestos que debes sustituir

El programa trabaja con valores por omisión para poder entregar un anteproyecto completo. Antes de cualquier trámite, sustitúyelos con el dato real.

### Del organismo operador de agua (factibilidad y lineamientos técnicos)

| Dato | Valor supuesto | Parámetro |
|---|---|---|
| Dotación | 300 l/hab/día | `dotacion` |
| Habitantes por vivienda | 5 | `hab_viv` |
| Coeficientes de variación diaria y horaria | 1.40 y 1.55 | `cvd`, `cvh` |
| Fuente de abastecimiento | Tanque en el punto alto con 15 m de carga | `carga_fuente` |
| Presiones admisibles | 10 a 50 mca | `pres_min`, `pres_max` |
| Aportación al drenaje | 80 % de la dotación | `aportacion` |
| Llenado máximo, velocidades y gasto mínimo del drenaje | 0.80; 0.30 a 5.0 m/s; 1.5 l/s | `llenado_max`, `v_min_ds`, `v_max_ds`, `q_min` |
| Punto de descarga y planta de tratamiento | Solo se ubica el sitio y se le lleva el gasto | — |

### De CFE (factibilidad y bases de diseño)

| Dato | Valor supuesto | Parámetro |
|---|---|---|
| Demanda por vivienda | 1.5 kVA | `kva_viv` |
| Factor de coincidencia | 1.00 (sin reducción) | `coinc` |
| Punto de conexión en media tensión | No definido | — |
| Tensión de media tensión | 23 kV | `kv_mt` |
| Acometidas por registro y largo de acometida | 4 y 15 m | `max_acom_reg`, `long_acom_max` |
| Capacidad de conducción de los cables | 120, 155 y 250 A (referencia, aluminio a 75 °C) | `cables_bt` |
| Alimentación del alumbrado | De los transformadores de la red, con servicio medido | — |

El proyecto eléctrico debe firmarlo una unidad de verificación o perito autorizado.

### Del estudio de mecánica de suelos

| Dato | Valor supuesto | Parámetro |
|---|---|---|
| CBR de la subrasante | 5 % | `cbr` |
| Talud de corte y terraplén | 1.5 : 1 | `talud` |
| Despalme | 0.20 m | `despalme` |
| Abundamiento y compactación | 1.25 y 0.90 | `abundamiento`, `compactacion` |
| Coeficiente estructural del empedrado | 0.12 (AASHTO 93 no lo trae) | — |
| Coeficientes de base y subbase | 0.14 y 0.11 | — |
| Factor de mejora de la geocelda | 1.3 (lo define el fabricante) | `geocelda_factor` |

El balance de terracerías supone que todo el corte sirve para terraplén. Mecánica de suelos dirá si es cierto.

### Del aforo o estudio de tránsito

| Dato | Valor supuesto | Parámetro |
|---|---|---|
| Ejes equivalentes de diseño | 200,000 en avenida y 50,000 en calle local | `esal` |
| Velocidad de proyecto | 40 km/h en avenida y 30 km/h en calle local | `vel_avenida`, `vel_local` |

### De la curva de lluvia oficial

| Dato | Valor supuesto | Parámetro |
|---|---|---|
| Intensidad de lluvia | 80 mm/h. **No sale de una curva** | `i_lluvia` |
| Periodo de retorno y duración | 10 años y 10 minutos | `tr_pluvial`, `dur_lluvia` |
| Coeficiente de escurrimiento | 0.75 | `c_esc` |

La intensidad se lee de la curva intensidad-duración-periodo de retorno de la localidad (la da el organismo operador o el municipio).

### De la norma estatal y municipal

<!-- CONFIRMAR AL FUSIONAR: con normas/ por estado, indicar aquí qué valores toma el programa del JSON del estado (cesión, lote mínimo, secciones) y cuáles sigue habiendo que capturar a mano. -->
| Dato | Valor supuesto | Parámetro |
|---|---|---|
| Porcentaje de cesión | 16 % | `cesion_pct` |
| Frente y superficie mínimos de lote, COS, CUS, densidad | Según `zona` (tabla de Jalisco) | `zona`, `lote` |
| Secciones de vialidad y ancho de banqueta | Arroyo 10.6 y 7.6 m, banqueta 1.2 m | `colectora`, `local` |
| Franja junto a cauces | 10 m por lado | `franja_restriccion` |

Verifica cada uno contra el plan parcial, el reglamento municipal y el archivo del estado en `normas/`. La franja junto a cauces la fija la delimitación de zona federal de CONAGUA.

### Lo que la herramienta no calcula

- Perfiles de drenaje y detalles constructivos.
- Colectores pluviales y obras de retención.
- Diseño de la planta de tratamiento y del tanque.
- Corto circuito, coordinación de protecciones, sistema de tierras y estudio fotométrico.
- Muros de contención y estabilidad de taludes.
- El tramo de liga de una segunda salida.
