#!/usr/bin/env python3
"""Memorias de calculo (Word) y cuadros de areas (Excel, formato de las tablas entregadas al municipio).
Uso: python3 memorias.py salida/PROYECTO_estado.pkl --out memorias [--params planos.json]
Parte del mismo estado de la lotificacion y de los mismos calculos que planos.py."""
import argparse, json, math, os, pickle, sys
import numpy as np
from shapely.geometry import Point
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import planos as PL

F = "Century Gothic"


# ------------------------------------------------------------------ utilerias de Word
def doc_nuevo(titulo, proyecto):
    from docx import Document
    from docx.shared import Pt, Inches, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Inches(8.5), Inches(11)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(1)
    st = d.styles["Normal"]
    st.font.name, st.font.size = F, Pt(11)
    st.element.rPr.rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia", F)
    for n, sz in (("Heading 1", 14), ("Heading 2", 12), ("Title", 18)):
        h = d.styles[n]
        h.font.name, h.font.size, h.font.bold = F, Pt(sz), True
        h.font.color.rgb = RGBColor(0x1F, 0x38, 0x64)
        h.element.rPr.rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii", F)
        h.element.rPr.rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hAnsi", F)
    p = d.add_paragraph(style="Title"); p.add_run("MEMORIA DE CALCULO")
    p = d.add_paragraph(); r = p.add_run(titulo); r.bold = True; r.font.size = Pt(14)
    p = d.add_paragraph(); r = p.add_run("Fraccionamiento: %s" % proyecto); r.font.size = Pt(12)
    p = d.add_paragraph(); r = p.add_run("Anteproyecto para revision y tramite de factibilidad. No sustituye el proyecto ejecutivo firmado por el perito responsable."); r.italic = True; r.font.size = Pt(9)
    pie = s.footer.paragraphs[0]
    pie.text = "%s  |  %s" % (proyecto, titulo)
    pie.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in pie.runs:
        r.font.size, r.font.name = Pt(8), F
    return d


def h1(d, t):
    d.add_heading(t, level=1)


def h2(d, t):
    d.add_heading(t, level=2)


def par(d, t, negr=False):
    from docx.shared import Pt
    p = d.add_paragraph()
    r = p.add_run(t); r.bold = negr
    p.paragraph_format.space_after = Pt(6)
    return p


def vin(d, items):
    for t in items:
        d.add_paragraph(t, style="List Bullet")


def tabla(d, enc, filas, anchos=None, tam=8):
    from docx.shared import Pt, Inches, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    t = d.add_table(rows=1, cols=len(enc))
    t.style = "Table Grid"
    for j, c in enumerate(enc):
        cel = t.rows[0].cells[j]
        cel.text = ""
        r = cel.paragraphs[0].add_run(str(c)); r.bold = True; r.font.size = Pt(tam); r.font.color.rgb = RGBColor(255, 255, 255)
        sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), "1F3864")
        cel._tc.get_or_add_tcPr().append(sh)
    tr = t.rows[0]._tr
    trPr = tr.get_or_add_trPr(); th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trPr.append(th)  # el encabezado se repite en cada pagina
    for f in filas:
        cs = t.add_row().cells
        for j, v in enumerate(f):
            cs[j].text = ""
            num = isinstance(v, (int, float)) and not isinstance(v, bool)
            txt = (format(v, ",.2f") if isinstance(v, float) else str(v))
            if isinstance(v, float) and v < 0:
                txt = "(%s)" % format(-v, ",.2f")
            r = cs[j].paragraphs[0].add_run(txt); r.font.size = Pt(tam)
            if num:
                cs[j].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if anchos:
        for row in t.rows:
            for j, w in enumerate(anchos):
                row.cells[j].width = Inches(w)
    d.add_paragraph()
    return t


def firmas(d):
    d.add_paragraph()
    tabla(d, ["Elaboro", "Reviso", "Perito responsable / cedula"], [["", "", ""], ["Nombre y firma", "Nombre y firma", "Nombre, firma y registro"]], [2.1, 2.1, 2.3], tam=9)


def supuestos(d, lista):
    h1(d, "Supuestos y pendientes que deben confirmarse")
    par(d, "Los siguientes datos no provienen de una factibilidad ni de un plano autorizado. Deben sustituirse por el dato oficial antes de ingresar el proyecto:")
    vin(d, lista)


# ------------------------------------------------------------------ memorias
def m_agua(E, Q, nodos, segs, A, ruta):
    d = doc_nuevo("RED DE AGUA POTABLE", E["P"]["proyecto"])
    pob = PL._pob(Q, A["total"])
    qmed = pob * Q["dotacion"] / 86400
    tq = A.get("tanque")
    sh = PL.sep_horizontal(E, Q, segs, A)
    libres = [v["libre"] for v in sh.values() if v["libre"] is not None]
    h1(d, "1. Objeto")
    par(d, "Justificar el gasto de diseno, los diametros y las presiones disponibles de la red de distribucion de agua potable del fraccionamiento, dibujada en el plano AP-01.")
    h1(d, "2. Datos de proyecto")
    tabla(d, ["Concepto", "Valor", "Unidad"], [["Viviendas equivalentes (lotes + comercio y casa club convertidos a viviendas)", float(A["total"]), "viv"], ["Densidad de poblacion", float(Q["hab_viv"]), "hab/viv"],
          ["Poblacion de proyecto (entera, hacia arriba)", int(pob), "hab"], ["Dotacion", float(Q["dotacion"]), "l/hab/dia"], ["Coeficiente de variacion diaria", float(Q["cvd"]), ""],
          ["Coeficiente de variacion horaria", float(Q["cvh"]), ""], ["Coeficiente de Hazen-Williams", float(Q["hw_c"]), ""],
          ["Presion minima / maxima admisible", "%d / %d" % (Q["pres_min"], Q["pres_max"]), "mca"],
          ["Presion de salida de la valvula reductora (supuesto)", float(Q["vrp_salida"]), "mca"]], [3.6, 1.4, 1.5], tam=9)
    h1(d, "3. Criterios y referencias")
    vin(d, ["Densidad y dotacion: valores de proyecto editables en los parametros (por omision 5 hab/viv y 300 l/hab/dia).",
            "Coeficientes de variacion, presiones admisibles y velocidad maxima: valores editables en los parametros, tomados como supuesto del Manual de Agua Potable, Alcantarillado y Saneamiento (MAPAS) de CONAGUA; confirmar con el organismo operador.",
            "Diametros: el menor de la lista comercial de los parametros (%s mm) con el que la velocidad no pasa de %.1f m/s; resultaron tramos de %s mm. Valvulas de seccionamiento y piezas: criterio de proyecto."
            % (", ".join("%d" % round(x * 1000) for x in Q["diam_ap"]), Q["v_ap"], ", ".join("%d" % round(x * 1000) for x in sorted({r["d"] for r in A["rows"]}))),
            "Toda la red corre por vialidad. La tuberia va en el arroyo, a %.2f m de la guarnicion, siempre del lado izquierdo del eje de la calle, con %.2f m de colchon; el drenaje va al eje. "
            "Solo las tomas llegan al frente de cada lote. Distancia a la guarnicion, colchon y separaciones agua - drenaje son supuestos editables." % (Q["ap_dist_guarnicion"], Q["colchon_ap"]),
            "Separacion agua potable - drenaje: horizontal libre de al menos %.2f m y, en los cruces, el agua por arriba con al menos %.2f m libres entre su plantilla y el lomo del drenaje (supuestos a confirmar)."
            % (Q["sep_h_ap_ds"], Q["sep_v_ap_ds"])])
    h1(d, "4. Gastos de diseno")
    par(d, "Gasto medio: Qmed = P x D / 86,400.   Gasto maximo diario: QMD = Qmed x CVd.   Gasto maximo horario: QMH = QMD x CVh.")
    tabla(d, ["Gasto", "Valor (l/s)"], [["Medio diario", float(qmed)], ["Maximo diario", float(qmed * Q["cvd"])], ["Maximo horario (diseno de la red)", float(qmed * Q["cvd"] * Q["cvh"])]], [3.6, 1.6], tam=9)
    par(d, "Volumen de regulacion estimado: %s m3 (30 %% del volumen del dia de maxima demanda; se afina con la ley de demandas del organismo operador)." % format(qmed * Q["cvd"] * 86.4 * 0.3, ",.2f"))
    h1(d, "5. Funcionamiento hidraulico")
    par(d, ("La red es abierta y se alimenta por gravedad desde un tanque elevado ubicado en %s, junto al punto mas alto, que se une al crucero C-%02d con la linea de alimentacion LA-01. "
            % (tq["tipo"], nodos[A["fuente"]]["num"])) if tq else
           ("La red es abierta y se alimenta desde un punto de conexion a la red municipal en el crucero mas alto (C-%02d): junto a el no hay area de cesion o de infraestructura donde quepa un tanque. "
            % nodos[A["fuente"]]["num"]))
    par(d, "Cada tramo conduce el gasto maximo horario de las viviendas que tiene aguas abajo. "
           "La perdida por friccion se calcula con Hazen-Williams: hf = 10.674 x Q^1.852 x L / (C^1.852 x D^4.871). El diametro se elige para que la velocidad no pase de %.1f m/s." % Q["v_ap"])
    par(d, "Se revisan dos condiciones. Dinamica: con el gasto maximo horario, que da la presion mas baja. Estatica: sin gasto, cuando no hay perdidas y toda la zona queda a la cota "
           "del tanque o de la valvula reductora, que da la presion mas alta. Donde la presion estatica rebasaria la maxima admisible se coloca una valvula reductora de presion (VRP) al inicio "
           "del tramo; de ahi hacia abajo la piezometrica parte de la cota del crucero mas %.0f mca." % Q["vrp_salida"])
    filas = []
    for r in A["rows"]:
        s = segs[r["seg"]]
        v = r["q"] / 1000 / (math.pi * r["d"] ** 2 / 4)
        filas.append([s["id"], E["vias"][s["via"]].get("calle", ""), float(s["long"]), float(r["acum"]), float(r["q"]), int(round(r["d"] * 1000)), float(v), float(r["hf"]), float(r["pres"]),
                      float(r["pest"]), "VRP" if r["vrp"] else ""])
    tabla(d, ["Tramo", "Calle", "L (m)", "Viv. acum.", "Q (l/s)", "D (mm)", "V (m/s)", "hf (m)", "P. dinamica (mca)", "P. estatica (mca)", "VRP"], filas,
          [0.55, 1.1, 0.5, 0.6, 0.5, 0.5, 0.5, 0.5, 0.7, 0.7, 0.4], tam=7)
    pr = [r["pres"] for r in A["rows"]]
    pe = [r["pest"] for r in A["rows"]]
    altos, bajos = sum(1 for p in pe if p > Q["pres_max"]), sum(1 for p in pr if p < Q["pres_min"])
    fuera = altos + bajos
    nvrp = sum(1 for r in A["rows"] if r["vrp"])
    h1(d, "6. Resultados")
    vin(d, ["Longitud de red: %s m." % format(sum(segs[r["seg"]]["long"] for r in A["rows"]), ",.2f"), "Presion dinamica (con gasto maximo horario): de %.2f a %.2f mca." % (min(pr), max(pr)),
            "Presion estatica maxima (sin gasto): %.2f mca, contra %.0f mca admisibles." % (max(pe), Q["pres_max"]),
            ("Valvulas reductoras de presion: %d, que dividen la red en %d zonas de presion; estan dibujadas en el plano y ya estan consideradas en las presiones de la tabla." % (nvrp, nvrp + 1)) if nvrp
            else "No se requieren valvulas reductoras de presion: la presion estatica no rebasa la maxima en ningun tramo.",
            ("Tramos fuera del intervalo admisible: %d (%d por presion estatica alta y %d por presion dinamica baja); quedan marcados REVISAR en la memoria de calculo." % (fuera, altos, bajos)) if fuera
            else "Todos los tramos quedan dentro del intervalo admisible en las dos condiciones.",
            "Carga piezometrica en el crucero de conexion de la fuente (C-%02d): %.2f m." % (nodos[A["fuente"]]["num"], A["piez"][A["fuente"]]),
            ("Linea de alimentacion LA-01 del tanque al crucero: %.2f m de %d mm, Q = %.2f l/s, V = %.2f m/s, perdida %.2f m. Nivel minimo del agua en el tanque: %.2f m (%.2f m sobre su terreno, %.2f m)."
             % (tq["long"], round(tq["d"] * 1000), tq["q"], tq["v"], tq["hf"], tq["nivel"], PL._r2(tq["nivel"] - tq["zt"]), tq["zt"])) if tq
            else "Sin tanque: la red municipal debe entregar esa carga piezometrica en el punto de conexion; falta la factibilidad del organismo operador.",
            ("Separacion horizontal libre minima entre la tuberia de agua y el drenaje de la misma calle: %.2f m, contra %.2f m admisibles." % (min(libres), Q["sep_h_ap_ds"])) if libres
            else "No hay drenaje paralelo a la red de agua."])
    hid = A.get("hid", [])
    h1(d, "7. Hidrantes contra incendio y cruces con el drenaje")
    par(d, "Hidrantes (verificacion declarada): se ubicaron %d hidrantes en banqueta, junto a cruceros de la red, de modo que ningun crucero quede a mas de %.0f m de uno, medido sobre la red "
           "(separacion maxima de %.0f m). Toda la tuberia que lleva el agua de la fuente a cada hidrante es de %d mm o mayor: esos tramos se subieron de diametro y las perdidas y presiones de la tabla "
           "ya lo consideran. La separacion y el diametro son supuestos editables; no se reviso la red con gasto de incendio."
           % (len(hid), Q["hidrante_sep"] / 2, Q["hidrante_sep"], round(Q["hidrante_diam"] * 1000)))
    tabla(d, ["Hidrante", "Crucero", "Tramo que lo alimenta", "Diametro (mm)", "Presion dinamica (mca)", "Estatus"],
          [[h["id"], "C-%02d" % nodos[h["nodo"]]["num"], segs[h["alim"]]["id"], int(round(h["d"] * 1000)), float(h["pres"]), "REVISAR: diametro" if h["obs"] else "CUMPLE"] for h in hid], [0.9, 0.9, 1.5, 1.1, 1.4, 1.4], tam=8)
    nrev = sum(1 for h in hid if h["obs"])
    par(d, ("Hidrantes por revisar: %d de %d: la lista de diametros de los parametros no tiene uno de %d mm o mayor." % (nrev, len(hid), round(Q["hidrante_diam"] * 1000)))
           if nrev else "Todos los hidrantes quedan alimentados por tuberia del diametro minimo supuesto o mayor.")
    cr = PL.ver_cruces(E, Q, segs, A)
    if cr:
        crev = sum(1 for c in cr if not c["ok"])
        par(d, "Cruces con la red de drenaje sanitario: %d, marcados en los planos AP-01 y DS-01. El agua potable pasa por arriba. Con %.2f m de colchon, la plantilla del tubo de agua queda a colchon mas diametro "
               "bajo la rasante; la separacion vertical libre es la profundidad del lomo del drenaje menos esa profundidad y debe ser de al menos %.2f m." % (len(cr), Q["colchon_ap"], Q["sep_v_ap_ds"]))
        tabla(d, ["Cruce", "Tramo de agua", "Tramo de drenaje", "Lomo del drenaje (m)", "Plantilla del agua (m)", "Separacion vertical (m)", "Estatus"],
              [[c["id"], c["ap"], c["ds"], float(c["prof"]), float(c["prof_ap"]), float(c["sep"]), "CUMPLE" if c["ok"] else "REVISAR"] for c in cr], [0.7, 1.0, 1.1, 1.2, 1.2, 1.2, 0.9], tam=8)
        par(d, ("Cruces por revisar: %d de %d. En ellos el drenaje va con el colchon minimo y no deja la separacion: el drenaje debe bajar en ese tramo, o el agua subir o protegerse, segun fije el organismo operador."
                % (crev, len(cr))) if crev else "Todos los cruces cumplen la separacion vertical.")
    fedap = sum(PL._en_federal(E, A["G"][segs[r["seg"]]["id"]]) for r in A["rows"])
    if fedap > 0.05:
        par(d, "ATENCION: %.1f m de la red quedan dentro de la zona federal del cauce; requiere permiso de CONAGUA." % fedap, negr=True)
    supuestos(d, [("Fuente de abastecimiento: se supuso un tanque elevado en %s junto al punto alto, que da %.0f m de carga en el crucero de conexion. Falta la factibilidad del organismo operador y el proyecto del tanque." % (tq["tipo"], Q["carga_fuente"])) if tq
                  else "Fuente de abastecimiento: se supuso un punto de conexion a la red municipal en el crucero mas alto con %.0f m de carga. Falta la factibilidad del organismo operador con el punto y la presion de conexion." % Q["carga_fuente"],
                  "Posicion de la tuberia (%.2f m de la guarnicion), colchon (%.2f m) y separaciones agua - drenaje (%.2f m horizontal, %.2f m vertical): supuestos editables; confirmar con el organismo operador."
                  % (Q["ap_dist_guarnicion"], Q["colchon_ap"], Q["sep_h_ap_ds"], Q["sep_v_ap_ds"]),
                  ("Zonas de presion: con la fuente supuesta se requieren %d valvulas reductoras; su numero y ubicacion final dependen de la fuente real." % nvrp) if nvrp
                  else "Zonas de presion: con la fuente supuesta no se requieren valvulas reductoras; debe repetirse la revision estatica y dinamica cuando se conozca la fuente real.",
                  "La presion de salida de la valvula reductora (%.0f mca) y las presiones admisibles son supuestos: confirmar con el organismo operador." % Q["vrp_salida"],
                  "No se cotejo contra los lineamientos tecnicos vigentes del organismo operador (el que corresponda al municipio)."])
    firmas(d); d.save(ruta)


def m_sanitario(E, Q, nodos, segs, D, ruta):
    d = doc_nuevo("RED DE ALCANTARILLADO SANITARIO", E["P"]["proyecto"])
    pob = PL._pob(Q, D["total"])
    qm = pob * Q["dotacion"] * Q["aportacion"] / 86400
    M = 3.8 if pob < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(pob / 1000)))
    h1(d, "1. Objeto")
    par(d, "Justificar los gastos, diametros, pendientes y profundidades de la red de alcantarillado sanitario dibujada en el plano DS-01.")
    h1(d, "2. Datos de proyecto")
    tabla(d, ["Concepto", "Valor", "Unidad"], [["Viviendas equivalentes (lotes + comercio y casa club convertidos a viviendas)", float(D["total"]), "viv"], ["Densidad de poblacion", float(Q["hab_viv"]), "hab/viv"], ["Poblacion (entera, hacia arriba)", int(pob), "hab"],
          ["Dotacion", float(Q["dotacion"]), "l/hab/dia"], ["Aportacion (%d %% de la dotacion)" % round(100 * Q["aportacion"]), float(Q["dotacion"] * Q["aportacion"]), "l/hab/dia"], ["Sistema", "Separado", ""],
          ["Formulas", "Harmon y Manning", ""], ["Coeficiente de Harmon", float(M), ""], ["Coeficiente de seguridad", float(Q["seguridad"]), ""], ["Rugosidad de Manning", float(Q["manning"]), ""],
          ["Gasto medio", float(qm), "l/s"], ["Gasto minimo", float(max(Q["q_min"], 0.5 * qm)), "l/s"], ["Gasto maximo instantaneo", float(qm * M), "l/s"],
          ["Gasto maximo extraordinario", float(qm * M * Q["seguridad"]), "l/s"], ["Material", "PVC serie 20 metrico", ""], ["Sitio de vertido", "Planta de tratamiento" if E.get("ptar") else "Colector municipal (punto por definir con el organismo operador)", ""]], [3.6, 1.4, 1.5], tam=9)
    h1(d, "3. Criterios y referencias")
    vin(d, ["Datos de proyecto, material, diametro minimo de %d cm, descargas de 15 cm y tipos de pozo: criterios de proyecto editables en los parametros." % round(Q["diam_ds"][0] * 100),
            "Metodo: MAPAS de CONAGUA. Gasto medio Qmed = P x Ap / 86,400; Harmon M = 1 + 14 / (4 + raiz(P/1000)), con 3.8 para menos de 1,000 habitantes; Qmax inst = M x Qmed; Qmax ext = Cs x Qmax inst.",
            "Capacidad a tubo lleno con Manning: Q = (0.312 / n) x D^(8/3) x S^(1/2). El tirante y la velocidad reales se calculan con Manning en seccion circular parcialmente llena, "
            "a gasto minimo y a gasto maximo extraordinario.",
            "Limites de revision (supuestos: confirmar con el organismo operador): llenado maximo y/D = %.2f a gasto maximo extraordinario, velocidad minima de %.2f m/s a gasto minimo "
            "y velocidad maxima de %.2f m/s. No se recorta pendiente ni velocidad: el tramo que rebasa un limite queda en REVISAR." % (Q["llenado_max"], Q["v_min_ds"], Q["v_max_ds"]),
            "Solo se proyectan los tramos que conducen gasto, y cada pozo tiene una sola salida: el tramo que nace en un cruce arranca en su propia cabeza de atarjea.",
            "La contrapendiente se controla acumulada: si la profundidad en un pozo rebasaria la maxima, el tramo se desvia a la calle mas baja o la cuenca se corta con un carcamo.",
            "Colchon minimo de %.2f m y profundidad maxima de pozo comun de %.2f m. Las plantillas se fijan al centimetro y ningun tubo es de menor diametro que los que le descargan." % (Q["colchon"], Q["prof_max"]),
            "Toda la red corre por vialidad o por la franja de servicio en area de cesion. Ninguna linea cruza lotes." if not D["em"].get("cruza") else
            "La red corre por vialidad o por area de cesion, pero el emisor cruza lotes (ver Resultados)."])
    h1(d, "4. Funcionamiento hidraulico por tramo")
    filas = []
    for r in D["rows"]:
        s = segs[r["seg"]]
        filas.append([s["id"], PL.pvn(nodos, r["up"]), PL.pvn(nodos, r["dn"]), float(s["long"]), float(r["acum"]), float(r["qmin"]), float(r["qext"]), float(1000 * r["s"]),
                      int(round(r["d"] * 100)), float(r["qll"]), float(r["ymin"]), float(r["vmin"]), float(r["yext"]), float(r["vext"]), float(r["zd"] - r["idn"]),
                      "CUMPLE" if not r["obs"] else "REVISAR"])
    tabla(d, ["Tramo", "Pozo ini.", "Pozo fin", "L (m)", "Viv. acum.", "Q min (l/s)", "Q ext (l/s)", "S (mil.)", "D (cm)", "Q lleno (l/s)", "y/D min", "V min (m/s)", "y/D ext", "V ext (m/s)",
              "Prof. fin (m)", "Estatus"], filas, [0.5, 0.45, 0.45, 0.4, 0.45, 0.4, 0.45, 0.45, 0.35, 0.5, 0.4, 0.4, 0.4, 0.4, 0.45, 0.55], tam=6)
    e = D["em"]
    if e.get("entrega"):
        par(d, "Sin planta de tratamiento: la red entrega en el pozo %s, el mas bajo que queda fuera de zona federal, %.2f viviendas equivalentes y %.2f l/s a gasto maximo extraordinario, con plantilla %.2f m. "
               "El renglon EM-01 de la memoria de calculo es un tramo nominal de 1 m que representa esa entrega. El colector municipal y su punto de conexion estan por definir con el organismo operador."
               % (PL.pvn(nodos, D["salida"]), e["acum"], e["qext"], e["iu"]))
    else:
        par(d, "Emisor a la planta (EM-01): %.2f m de longitud, %d cm de diametro, recibe %.2f viviendas equivalentes; trabaja con y/D = %.2f y %.2f m/s a gasto maximo extraordinario%s."
               % (e["long"], round(e["d"] * 100), e["acum"], e["yext"], e["vext"], (" (REVISAR: %s)" % ", ".join(e["obs"])) if e["obs"] else ""))
    rev = [r for r in D["rows"] if r["obs"]]
    par(d, "Llenado maximo de la red: y/D = %.2f. Velocidad minima a gasto minimo: %.2f m/s. Velocidad maxima a gasto maximo extraordinario: %.2f m/s."
           % (max(r["yext"] for r in D["rows"]), min(r["vmin"] for r in D["rows"]), max(r["vext"] for r in D["rows"])))
    if rev:
        par(d, "Tramos por revisar: " + "; ".join("%s (%s)" % (segs[r["seg"]]["id"], ", ".join(r["obs"])) for r in rev) + ".")
    else:
        par(d, "Todos los tramos cumplen los limites de llenado, velocidad y profundidad.")
    h1(d, "5. Carcamos de bombeo")
    if D["carc"]:
        par(d, "Quedan %d puntos bajos que no alcanzan salida por gravedad sin rebasar la profundidad admisible. Se resuelven con carcamo y linea a presion por la misma calle:" % len(D["carc"]))
        tabla(d, ["Carcamo", "Pozo", "Viviendas", "Llega a", "L a presion (m)", "Desnivel (m)"],
              [[c["id"], PL.pvn(nodos, c["nodo"]), float(c["viv"]), PL.pvn(nodos, c["dest"]), float(c["long"]), float(c["desnivel"])] for c in D["carc"]], [0.9, 0.8, 0.9, 0.8, 1.3, 1.1], tam=8)
        if D.get("cortes"):
            par(d, "El control acumulado de la contrapendiente hizo %d correcciones (desvio del tramo a la calle mas baja o corte de la cuenca con carcamo) para no rebasar la profundidad maxima de pozo." % len(D["cortes"]))
        par(d, "Gasto de bombeo: el mayor entre el gasto maximo instantaneo y el que mantiene %.2f m/s en el diametro minimo de %d mm. Diametro de la linea a presion: el menor comercial con velocidad "
               "de hasta %.2f m/s. Volumen util minimo: V = (3600 / N) x Qb / 4, con N = %.0f arranques por hora. Carga dinamica total: desnivel mas perdida por friccion (Hazen-Williams)."
               % (Q["v_imp_min"], round(Q["d_imp"] * 1000), Q["v_imp_max"], Q["arranques_max"]))
        tabla(d, ["Carcamo", "Q medio (l/s)", "Q bombeo (l/s)", "D (mm)", "V (m/s)", "hf (m)", "CDT (m)", "Potencia (HP)", "Vol. util (m3)", "Arranques/h a Q medio", "Golpe de ariete (m)", "P. max. (mca)", "Estatus"],
              [[c["id"], float(c["qmed"]), float(c["qb"]), int(round(c["d"] * 1000)), float(c["v"]), float(c["hf"]), float(c["cdt"]), float(c["hp"]), float(c["vol"]), float(c["arr"]), float(c["dh"]),
                float(c["pmax"]), "CUMPLE" if not c["obs"] else "REVISAR"] for c in D["carc"]], [0.6, 0.5, 0.55, 0.45, 0.45, 0.45, 0.5, 0.55, 0.5, 0.6, 0.6, 0.55, 0.6], tam=7)
        par(d, "Golpe de ariete: estimacion PRELIMINAR con Joukowsky (cierre instantaneo), sobrepresion = a x V / g con celeridad a = %.0f m/s. La presion maxima es la carga dinamica total mas la "
               "sobrepresion y se compara con la presion de trabajo de la tuberia (%.0f mca). No sustituye el analisis de transitorios del proyecto ejecutivo." % (Q["celeridad"], Q["pres_trabajo_imp"]))
    else:
        par(d, "Toda la red descarga por gravedad; no se requieren carcamos.")
    cab = sum(1 for k in D["pozos"] if nodos[k].get("cabeza"))
    cnod = {c["nodo"] for c in D["carc"]}
    tipos = [PL.tipo_pozo(Q, k in cnod, nodos[k]["zr"] - D["inv"][k], max([r["idn"] - D["inv"][k] for r in D["rows"] if r["dn"] == k] or [0.0]), nodos[k].get("cabeza")) for k in D["pozos"]]
    cr = D.get("cruces", [])
    pze = e.get("pozos", [])
    tipos += ["de paso en el emisor"] * len(pze)
    h1(d, "6. Resultados")
    prof = max([nodos[k]["zr"] - D["inv"][k] for k in D["pozos"] if D["inv"].get(k, 1e9) < 1e8] + [z_["zr"] - z_["inv"] for z_ in pze], default=0.0)
    nq = sum(1 for k in D["pozos"] if nodos[k].get("quiebre"))
    vin(d, ["Atarjeas y colectores por vialidad: %s m." % format(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] >= 0), ",.2f"),
            "Colector por franja de servicio en area de cesion: %s m." % format(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] < 0), ",.2f"),
            "Pozos de visita: %d, numerados de corrido de norte a sur (solo los que tienen tuberia; ninguno con dos salidas). Profundidad maxima: %.2f m, contra %.2f m admisibles." % (len(D["pozos"]) + len(pze), prof, Q["prof_max"]),
            "La tuberia es recta entre pozos: en calle curva se intercalo un pozo donde el eje se separa mas de %.2f m de la recta (%d pozos de quiebre; sus tramos llevan las letras a y b)." % (Q["flecha_max_ds"], nq),
            "Tipos de pozo: %s. Se clasifica con caida el pozo donde alguna llegada queda mas de %.2f m arriba de su plantilla (supuesto)."
            % (", ".join("%d %s" % (tipos.count(t), t) for t in sorted(set(tipos))), Q["caida_pozo"]),
            "Separacion maxima entre pozos: %.2f m, contra %.0f m admisibles (supuesto a confirmar)." % (max(segs[r["seg"]]["long"] for r in D["rows"]), Q["sep_pozos_max"]),
            "Sitio de vertido: colector municipal por definir; la red entrega en %s." % PL.pvn(nodos, D["salida"]) if e.get("entrega") else
            (("Emisor: %.2f m; rebasa la separacion maxima y lleva %d pozo(s) de paso (%s), dibujados en el plano y listados en el cuadro de pozos; se ubican fuera de la zona federal y el claro mayor entre pozos queda de %.2f m%s."
              % (e["long"], e["pozos_int"], ", ".join("PV-%02d" % z_["pv"] for z_ in pze), e["tramo_max"], " (REBASA la separacion maxima: requiere proyecto especial del cruce)" if e["tramo_max"] > Q["sep_pozos_max"] + 0.005 else "")) if e["pozos_int"]
             else "Emisor: %.2f m, sin pozos de paso." % e["long"]),
            "Entrega: plantilla %.2f m en %s." % (e["iu"], PL.pvn(nodos, D["salida"])) if e.get("entrega") else
            "Llegada a la planta: plantilla %.2f m, a %.2f m bajo el terreno natural en ese punto. Colchon minimo del emisor bajo el terreno natural: %.2f m%s."
            % (e["idn"], e["zd"] - e["idn"], e["colchon_min"], " (MENOR AL MINIMO de %.2f m: proteger el tubo o profundizarlo)" % Q["colchon"] if e["colchon_min"] < Q["colchon"] - 0.005 else ""),
            ("Cruces con la red de agua potable: %d, marcados en el plano; el lomo del tubo sanitario queda entre %.2f y %.2f m bajo la rasante. La separacion vertical de cada cruce se revisa en la memoria de agua potable."
             % (len(cr), min(c["prof"] for c in cr), max(c["prof"] for c in cr))) if cr else "No hay cruces con la red de agua potable.",
            "Descargas domiciliarias: %d." % len(E["lotes"]), "Tramos por revisar: %d de %d." % (len(rev), len(D["rows"]))])
    if D.get("fed", 0.0) > 0.05:
        par(d, "ATENCION: %.1f m de tuberia quedan dentro de la zona federal del cauce%s. Requiere permiso de CONAGUA y el proyecto del cruce (encamisado o sifon); esta marcado en el plano DS-01."
               % (D["fed"], " (el emisor la cruza para llegar a la planta)" if e.get("fed", 0.0) > 0.05 else ""), negr=True)
    if e.get("cruza"):
        par(d, "ATENCION: el emisor cruza lotes; debe reubicarse la planta o el trazo del emisor.", negr=True)
    supuestos(d, ["Limites de llenado y de velocidad, gasto minimo por tramo%s: son supuestos editables en los parametros; confirmar con el organismo operador y los fabricantes."
                  % (", velocidades en la linea a presion, arranques por hora, celeridad y presion de trabajo de la tuberia" if D["carc"] else ""),
                  "El colector de la franja de servicio corre por area de cesion junto al lindero: confirmar la servidumbre y el acceso para mantenimiento." if any(segs[r["seg"]]["via"] < 0 for r in D["rows"])
                  else ("No hay planta de tratamiento ni colector municipal identificado: sin la factibilidad del organismo operador la red no tiene sitio de vertido. El pozo de entrega es el mas bajo de la red; "
                        "si el colector municipal queda mas alto o en otro frente, se requiere carcamo o cambiar el sentido de la red." if e.get("entrega")
                        else "El emisor corre fuera de vialidad, por area de cesion hasta la planta: confirmar la servidumbre y el acceso para mantenimiento."),
                  "Caida de pozo (%.2f m) y separacion maxima entre pozos (%.0f m): supuestos editables; confirmar con el organismo operador." % (Q["caida_pozo"], Q["sep_pozos_max"]),
                  "La capacidad y el tipo de planta de tratamiento no estan disenados; solo se ubica y se le lleva el gasto.",
                  "Faltan los perfiles de la red y los detalles constructivos de pozos, caidas y descargas.",
                  "No se cotejo contra los lineamientos tecnicos vigentes del organismo operador."])
    firmas(d); d.save(ruta)


def m_pluvial(E, Q, nodos, segs, ady, ruta):
    d = doc_nuevo("ESCURRIMIENTOS Y GASTO PLUVIAL", E["P"]["proyecto"])
    P = PL.calc_esc(E, Q, nodos, segs, ady)
    A, qp, bajos = P["area"], P["q"], P["bajos"]
    h1(d, "1. Objeto")
    par(d, "Estimar el gasto pluvial del predio y mostrar el sentido de escurrimiento de las vialidades con la rasante propuesta, dibujado en el plano ESC-01.")
    h1(d, "2. Metodo")
    par(d, "Metodo racional: Q = 2.778 x C x i x A, con Q en l/s, i en mm/h y A en hectareas.")
    tabla(d, ["Concepto", "Valor", "Unidad"], [["Area del predio", float(A), "ha"], ["Coeficiente de escurrimiento", float(Q["c_esc"]), ""], ["Intensidad de lluvia de diseno", float(Q["i_lluvia"]), "mm/h"],
          ["Periodo de retorno declarado", float(Q["tr_pluvial"]), "anos"], ["Duracion de la tormenta declarada", float(Q["dur_lluvia"]), "min"],
          ["Gasto pluvial total", float(qp), "l/s"]], [3.6, 1.4, 1.5], tam=9)
    h1(d, "3. Escurrimiento por vialidad")
    col = 0  # columpios de la rasante que caen dentro de un tramo (lejos de sus extremos): ahi el agua no llega al nodo
    for v in E["vias"]:
        zr = [q[2] for q in (v.get("perfil") or [])]
        n = max(v.get("nseg", 1), 1)
        for i in range(1, len(zr) - 1):
            pos = i / (len(zr) - 1) * n
            col += zr[i] < zr[i - 1] - 0.02 and zr[i] < zr[i + 1] - 0.02 and abs(pos - round(pos)) > 0.05
    par(d, "Cada tramo escurre de su extremo alto a su extremo bajo con la pendiente de la rasante propuesta. %s "
           "Quedan %d puntos bajos en los nodos de la red."
           % ("Las rasantes no tienen columpios dentro de un tramo." if not col else "ATENCION: la rasante tiene %d columpios dentro de un tramo, que requieren boca de tormenta adicional o ajuste de rasante." % col, len(bajos)))
    filas = []
    for s in segs:
        if s["via"] < 0:
            continue
        za, zb = nodos[s["a"]]["zr"], nodos[s["b"]]["zr"]
        filas.append([s["id"], E["vias"][s["via"]].get("calle", ""), float(s["long"]), float(max(za, zb)), float(min(za, zb)), float(100 * abs(za - zb) / s["long"])])
    tabla(d, ["Tramo", "Calle", "L (m)", "Cota alta (m)", "Cota baja (m)", "Pendiente (%)"], filas, [0.8, 1.6, 0.8, 1.1, 1.1, 1.0], tam=8)
    h1(d, "4. Gasto por punto bajo")
    par(d, "El area tributaria de cada punto bajo son los tramos de calle, con los lotes que les dan frente, que escurren hacia el por la rasante. "
           "El gasto de cada uno es Q = 2.778 x C x i x A con su area tributaria.")
    fb = [[b["id"], "C-%02d" % nodos[b["nodo"]]["num"], float(b["area"]), float(b["q"]), b["tipo"], b["obra"]] for b in bajos]
    fb.append(["Suma a puntos bajos", "", float(sum(b["area"] for b in bajos)), float(sum(b["q"] for b in bajos)), "", ""])
    fb.append(["Fuera de vialidad (areas verdes y cesion)", "", float(P["resto"]), float(P["q_resto"]), "", "No llega a las calles"])
    tabla(d, ["Punto bajo", "Crucero", "Area tributaria (ha)", "Gasto (l/s)", "Tipo", "Obra que requiere (alcance pendiente)"], fb, [1.2, 0.6, 0.8, 0.8, 1.1, 2.6], tam=7)
    cer = [b for b in bajos if b["cerrado"]]
    h1(d, "5. Puntos bajos cerrados: alcance pendiente")
    if cer:
        par(d, "%d de los %d puntos bajos son cerrados: el agua que llega a ellos no tiene salida por la superficie. Juntos reciben %s l/s. Cada uno requiere una boca de tormenta o rejilla con tuberia de salida "
               "hasta un area de cesion, un cauce o un colector; esa obra NO esta disenada ni dimensionada en este anteproyecto y debe proyectarse con el estudio hidrologico y el permiso de descarga."
               % (len(cer), len(bajos), format(PL._r2(sum(b["q"] for b in cer)), ",.2f")), negr=True)
        vin(d, ["%s (crucero C-%02d, %s): %.2f l/s. %s.%s" % (b["id"], nodos[b["nodo"]]["num"], b["tipo"], b["q"], b["obra"],
                                                        " Area de cesion mas cercana a %.2f m." % b["cesion"] if b["cesion"] is not None else "") for b in cer])
    else:
        par(d, "Ningun punto bajo es cerrado: todos quedan en el lindero o en un acceso y salen por la superficie a la vialidad externa, cuya capacidad debe confirmarse con el municipio.")
    supuestos(d, ["Intensidad de lluvia de %.0f mm/h, periodo de retorno de %.0f anos, duracion de %.0f min y coeficiente de %.2f: son supuestos de anteproyecto. La intensidad no sale de una curva: "
                  "debe leerse de la curva intensidad-duracion-periodo de retorno oficial para el periodo y la duracion que fije el organismo operador." % (Q["i_lluvia"], Q["tr_pluvial"], Q["dur_lluvia"], Q["c_esc"]),
                  "No se disenaron bocas de tormenta, colectores pluviales ni obras de retencion; solo el sentido de escurrimiento, el gasto total, el gasto por punto bajo y la obra que cada uno requiere.",
                  "Falta el estudio hidrologico del cauce federal que cruza el predio y su delimitacion oficial por CONAGUA." if (E.get("fed") is not None and not E["fed"].is_empty)
                  else "No se identifico cauce con zona federal dentro del predio; si existe un escurrimiento natural, falta su estudio hidrologico."])
    firmas(d); d.save(ruta)


def m_electrica(E, Q, nodos, segs, R, ruta):
    Q = PL._qre(Q)
    d = doc_nuevo("RED ELECTRICA: MEDIA TENSION, BAJA TENSION Y ALUMBRADO PUBLICO", E["P"]["proyecto"])
    dem = R["dem"]
    lmt = R["lmt"]
    sen = math.sqrt(max(0.0, 1 - Q["fp"] ** 2))
    tri = bool(R.get("tri"))
    h1(d, "1. Objeto")
    par(d, "Justificar la demanda, el numero y la capacidad de transformadores, el reparto de fases, los circuitos de baja tension y el alumbrado publico, dibujados en los planos MT-01, BT-01 y AL-01.")
    h1(d, "2. Criterios y referencias")
    vin(d, ["Especificaciones de materiales y obra civil: criterios de proyecto editables, a cotejar con la factibilidad y las normas de CFE (transformador pedestal monofasico, "
            "conductor de aluminio XLP 1/0 en ducto PAD, registros de media y baja tension, luminaria LED de %d W en poste de 7 m)." % Q["w_lum"],
            "Toda la red es subterranea y corre por vialidad o banqueta; ninguna linea pasa sobre un lote (lineas o equipos sobre propiedad privada: %d). "
            "Los transformadores, registros y postes van en banqueta, nunca dentro del arroyo de la calle (dentro del arroyo: %d). Solo la acometida llega al frente del lote." % (R["cruzan"], R.get("en_arroyo", 0)),
            "Los cruces de calle se hacen perpendiculares al eje, en los cruceros o frente al transformador, y la linea sigue por la banqueta.",
            "En los retornos las lineas rodean por la banqueta. Separacion minima entre postes, registros y transformadores, y de ellos a pozos de visita, cruceros de agua e hidrantes: "
            "%s m (supuesto de proyecto). Pares de equipos a menos de esa distancia: %d; equipos junto a otra red: %d." % (format(Q["sep_min_equipos"], "g"), len(R.get("choques", [])), R.get("sobre_otras", 0)),
            "Caida de tension maxima en baja tension: %.1f %%. Carga maxima de transformador: %d %% de su capacidad." % (Q["dv_max"], round(100 * Q["carga_trafo"])),
            "Caida de tension con R cos fi + X sen fi: factor de potencia %.2f y reactancia de baja tension de %.2f ohm/km (parametros declarados, editables en la hoja ELECTRICO del Excel)." % (Q["fp"], Q["x_bt"]),
            "Capacidad de conduccion de los conductores: " + PL.NOM_AMP + ".",
            "Factor de coincidencia: " + Q["coinc_fuente"] + ".",
            PL._com_txt(Q, R)])
    h1(d, "3. Demanda y transformadores")
    par(d, "Demanda de cada transformador = viviendas x kVA por vivienda x factor de coincidencia (segun el numero de viviendas que alimenta) + alumbrado que alimenta. "
           "La capacidad es la menor de la serie %s kVA que no rebasa la carga maxima. El comercio con transformador propio se toma sin coincidencia%s." % (
               ", ".join(format(k, "g") for k in sorted(Q["kvas_trafo"]) if k <= Q["kva_trafo"] + 1e-9),
               " y con la serie trifasica %s kVA" % ", ".join(format(k, "g") for k in sorted(Q["kvas_trafo_3f"])) if tri else ""))
    tabla(d, ["Viviendas desde", "Factor de coincidencia"], [[int(n0), float(f_)] for n0, f_ in sorted(Q["coinc"])], [2.0, 2.0], tam=9)
    if all(abs(f_ - 1.0) < 1e-9 for _, f_ in Q["coinc"]):
        par(d, "La tabla de coincidencia esta en 1.00 (sin reduccion) porque no se encontro una fuente publica verificable; se debe capturar la de la factibilidad o de las bases de diseno de CFE.")
    tabla(d, ["Concepto", "Valor", "Unidad"], [["Viviendas (incluye equivalentes)", float(R["total"]), "viv"], ["Viviendas en los transformadores (suma del cuadro)", float(sum(t["viv"] for t in R["tr"])), "viv"],
          ["Demanda por vivienda", float(Q["kva_viv"]), "kVA"],
          ["Demanda de alumbrado", float(sum(t.get("kva_al", 0.0) for t in R["tr"])), "kVA"], ["Demanda total coincidente", float(dem), "kVA"],
          ["Transformadores", len(R["tr"]), "pieza"], ["Capacidad instalada", float(sum(t["kva"] for t in R["tr"])), "kVA"]], [3.6, 1.4, 1.5], tam=9)
    par(d, "Los lotes se agrupan por calle y cadenamiento; cada grupo tiene su transformador en la banqueta de esa misma calle, en el lindero entre dos lotes. "
           "Una calle con menos de %d viviendas no lleva transformador propio: se alimenta en baja tension del transformador vecino si cumple caida de tension y cargabilidad "
           "(viviendas alimentadas asi: %d). El comercio con demanda de hasta %s kVA se alimenta igual; el resto lleva transformador propio." % (
               int(Q["viv_min_trafo"]), sum(t.get("colgadas", 0) for t in R["tr"]), format(Q["com_kva_bt"], "g")))
    tabla(d, ["Transf.", "Calle", "Viviendas o equiv.", "F. coinc.", "Alumb. (kVA)", "Demanda (kVA)", "Capac. (kVA)", "Carga (%)", "Fase"],
          [["T-%02d" % (j + 1), t.get("calle") or "comercio", float(t["viv"]), float(t["fc"]), float(t.get("kva_al", 0.0)), float(t["dem"]), float(t["kva"]), float(100 * t["dem"] / t["kva"]), t["fase"]]
           for j, t in enumerate(R["tr"])], [0.6, 1.3, 0.75, 0.6, 0.7, 0.8, 0.7, 0.65, 0.45], tam=7)
    h1(d, "4. Media tension y balance de fases")
    vln = Q["kv_mt"] / math.sqrt(3)
    imax = max(R["fases"].values()) / vln
    dvmt = 100 * imax * (Q["r_mt"] * Q["fp"] + Q["x_mt"] * sen) * (lmt / 1000) / (vln * 1000)
    par(d, "Sistema subterraneo de 200 A, 3 fases 4 hilos, %s kV entre fases y %.2f kV de fase a neutro, con conductor de aluminio XLP calibre 1/0. Los transformadores de vivienda son monofasicos "
           "y se conectan entre una fase y el neutro%s. La linea corre por la banqueta, cruza el arroyo solo en los cruceros (perpendicular a la calle) y llega hasta cada transformador "
           "(longitud dibujada, con cruces y derivaciones: %s m)." % (format(Q["kv_mt"], "g"), vln, "; los de comercio son trifasicos y reparten su carga por igual en las tres fases" if tri else "", format(lmt, ",.2f")))
    par(d, "Corriente de cada fase = carga de la fase / tension de fase a neutro. Cada transformador monofasico se asigna a la fase menos cargada, del mayor al menor, y despues se intercambian mientras baje la diferencia entre fases:")
    tabla(d, ["Fase", "Transformadores monofasicos", "Carga (kVA)", "Corriente (A)"],
          [[f_, sum(1 for t in R["tr"] if t["fase"] == f_), float(R["fases"][f_]), float(R["fases"][f_] / vln)] for f_ in "ABC"], [1.0, 1.5, 1.5, 1.5], tam=9)
    par(d, "Desbalance entre fases, (maxima - minima) / promedio: %.2f %%. Corriente de la fase mas cargada: %.2f A, muy por debajo de los 200 A del sistema. "
           "Caida de tension de fase a neutro con esa corriente y toda la longitud de la red como si fuera un solo alimentador (sin el retorno por neutro): "
           "100 x I x (R cos fi + X sen fi) x L / V = %.3f %%. Transformadores sin conexion a la linea: %d." % (R["desb"], imax, dvmt, R["mt_sin"]))
    par(d, "Neutro y puesta a tierra: el neutro es corrido a lo largo de toda la red y se aterriza en cada transformador y en los registros; cada transformador lleva sus electrodos de tierra. "
           "El calibre del neutro, el numero de electrodos y la resistencia a tierra no se calculan en este anteproyecto: se fijan con la norma de CFE y con la medicion de resistividad del terreno.")
    par(d, "La red es radial por la avenida, con derivaciones a cada calle cerrada. Los transformadores se especifican para operacion en anillo, pero el cierre del anillo requiere un segundo punto de alimentacion de CFE.")
    h1(d, "5. Baja tension")
    par(d, "Circuitos monofasicos 240/120 V por los dos paramentos de la calle. Cada circuito sale del transformador en dos ramales; se revisa el mas cargado con la carga repartida: "
           "caida (%%) = 100 x 2 x I x (R cos fi + X sen fi) x Leq / 1000 / V, con I = lotes x kVA x factor de coincidencia x 1000 / V, V = %d V, cos fi = %.2f, X = %.2f ohm/km "
           "y Leq = la mitad del largo del ramal mas el cruce de calle. En una calle alimentada desde el transformador vecino, I es la corriente de toda la calle y Leq incluye el alimentador completo. "
           "La corriente maxima de cada circuito se compara con la capacidad de conduccion del conductor." % (Q["v_bt"], Q["fp"], Q["x_bt"]))
    cir = [b for b in R["bt"] if not b.get("liga")]
    ok = lambda b: b["dv"] <= Q["dv_max"] and b.get("imax", 0) <= b.get("cap", 1e9)
    tabla(d, ["Circuito", "Transf.", "Calle", "Lotes", "L equiv. (m)", "I (A)", "Conductor", "Caida (%)", "Estatus"],
          [["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"], float(b["lotes"]) if b.get("com") else int(b["lotes"]), float(b["leq"]), float(b["amp"]), b["cable"], float(b["dv"]), "CUMPLE" if ok(b) else "REVISAR"] for i, b in enumerate(cir)],
          [0.6, 0.55, 1.15, 0.45, 0.75, 0.6, 1.2, 0.6, 0.7], tam=7)
    par(d, "Longitud de circuitos de baja tension (con alimentadores y cruces): %s m. Caida maxima: %.2f %%. Circuitos que no cumplen: %d." % (
        format(sum(b["geom"].length for b in R["bt"]), ",.2f"), max([b["dv"] for b in cir] or [0]), sum(1 for b in cir if not ok(b))))
    par(d, "Registros de baja tension: %d, en banqueta, en el lindero entre dos lotes (donde un poste ocupa el lindero, el registro se recorre sobre la misma linea). Acometidas a lote: %d. Acometidas por registro: maximo real %d, permitido %d. Acometida mas larga: %.2f m, maximo permitido %s m. "
           "Registros o acometidas fuera de limite: %d." % (len(R["reg"]), len(R["acom"]), R["acom_reg_max"], Q["max_acom_reg"], R["acom_long_max"], format(Q["long_acom_max"], "g"), R["acom_fuera"]))
    h1(d, "6. Alumbrado publico")
    nl = len(R["lum"])
    il = Q["w_lum"] / Q["fp"] / Q["v_al"]
    par(d, "Luminarias LED de %d W a %d V (dos fases del secundario) en poste metalico de 7 m, en todas las calles. El poste va en banqueta, en el lindero entre dos lotes, nunca dentro del arroyo; "
           "el poste de esquina sirve a las dos calles y el retorno lleva el suyo en la banqueta del fondo. Distancia maxima de proyecto entre postes %.0f m; distancia real maxima entre postes consecutivos %.2f m." % (
               Q["w_lum"], Q["v_al"], Q["sep_lum"], R["sep_real"]))
    par(d, "Cada calle es un circuito con su control y medicion en murete junto al transformador que lo alimenta; su carga esta sumada a la demanda de ese transformador. "
           "Caida (%) = 100 x 2 x i x (R cos fi + X sen fi) x (luminarias x alimentador + momento del ramal mas cargado) / 1000 / V, con i = W / (fp x V) por luminaria.")
    tabla(d, ["Concepto", "Valor", "Unidad"], [["Luminarias", nl, "pieza"], ["Carga instalada", float(nl * Q["w_lum"] / 1000), "kW"], ["Corriente por luminaria", float(il), "A"],
          ["Circuitos de alumbrado", len(R["al"]), "circuito"], ["Lineas de alumbrado y alimentadores", float(sum(g_.length for g_ in R["cir"] + R["al_geo"])), "m"],
          ["Caida de tension maxima", float(max([a_["dv"] for a_ in R["al"]] or [0])), "%"],
          ["Caida de tension admisible", float(Q["dv_al_max"]), "%"]], [3.9, 1.1, 1.5], tam=9)
    tabla(d, ["Circuito", "Calle", "Transf.", "Lumin.", "Aliment. (m)", "Momento (lum x m)", "I (A)", "Conductor", "Caida (%)", "Estatus"],
          [["AL-%02d" % (i + 1), a_["calle"], "T-%02d" % (a_["tr"] + 1), int(a_["n"]), float(a_["l0"]), float(a_["mom"]), float(a_["amp"]), a_["cable"], float(a_["dv"]),
            "CUMPLE" if a_["dv"] <= Q["dv_al_max"] and a_["amp"] <= a_["cap"] else "REVISAR"] for i, a_ in enumerate(R["al"])], [0.55, 1.05, 0.5, 0.5, 0.65, 0.8, 0.5, 0.95, 0.55, 0.65], tam=7)
    h1(d, "7. Alcance pendiente (no calculado en este anteproyecto)")
    vin(d, ["Corto circuito: no se calcula; requiere la potencia de corto circuito en el punto de conexion, que entrega CFE.",
            "Coordinacion de protecciones (fusibles de media tension, protecciones de baja tension y del alumbrado): no se calcula.",
            "Sistema de tierras y neutro: no se calculan; requieren la medicion de la resistividad del terreno y la norma de CFE aplicable.",
            "Estudio fotometrico del alumbrado (niveles de iluminacion y uniformidad): no se calcula; la separacion de postes es un criterio de proyecto.",
            "Regulacion de tension en media tension: solo se da la caida global de la seccion 4; el perfil por tramo se hace con el punto de conexion definido por CFE.",
            "Carga del comercio: se tomo como vivienda equivalente por superficie (area del lote entre el lote tipo), en sistema %s; se debe sustituir por la carga real del giro." % ("trifasico" if tri else "monofasico")])
    supuestos(d, ["Demanda de %.1f kVA por vivienda: no viene en los planos de referencia; la fija CFE en las bases de diseno." % Q["kva_viv"],
                  "Tabla de factores de coincidencia: " + Q["coinc_fuente"] + ".",
                  "Punto de conexion y disponibilidad de carga en media tension: falta la factibilidad de CFE.",
                  "Factor de potencia de %.2f, resistencias y reactancias de conductor: valores tipicos sin fuente verificada; se confirman con la ficha del fabricante." % Q["fp"],
                  "Maximo de %d acometidas por registro y %s m de acometida: criterios de proyecto; confirmar con CFE." % (Q["max_acom_reg"], format(Q["long_acom_max"], "g")),
                  "Series de capacidades de transformador, minimo de %d viviendas para transformador propio y comercio en baja tension hasta %s kVA: criterios de proyecto editables; confirmar con CFE." % (
                      int(Q["viv_min_trafo"]), format(Q["com_kva_bt"], "g")),
                  "Alumbrado alimentado de los transformadores de la red con servicio medido: confirmar con CFE y con el municipio si exigen transformador o circuito exclusivo.",
                  "El proyecto electrico debe firmarlo una unidad de verificacion o perito autorizado; esta memoria es de anteproyecto."])
    firmas(d); d.save(ruta)


def m_vial(E, Q, ruta):
    d = doc_nuevo("RASANTES, TERRACERIAS Y PAVIMENTOS", E["P"]["proyecto"])
    J = E.get("jerarq") or {}
    P = E["P"]
    TE = PL.terracerias(E["vias"], P, Q)  # misma funcion que el plano N-R-01 y la hoja TERRACERIAS del Excel
    pav, T = TE["pav"], TE["tot"]
    TR = PL.transiciones(E["vias"], P, Q)
    kl, ka = PL.kv_vial(P, False, Q), PL.kv_vial(P, True, Q)
    pmn = float(P.get("pend_min", 0.5))
    hlim = float(P.get("altura_max_talud", 3.0))
    mil = lambda x: format(x, ",.2f")
    h1(d, "1. Objeto")
    par(d, "Justificar las rasantes propuestas, el movimiento de tierras y la estructura de pavimento, dibujados en los planos N-R-01 (planta y cuadros), N-R-02 (perfiles) y PAV-01.")
    h1(d, "2. Criterios de rasante")
    vin(d, ["Cada tramo es una tangente de pendiente uniforme, o dos cuando eso ahorra terracerias. No se admiten bordos (subir para volver a bajar) ni columpios dentro de un tramo.",
            "Pendiente maxima segun la jerarquia de la vialidad (valores del Reglamento Estatal de Zonificacion de Jalisco, tomados como referencia) y minima obligada de %.1f %% en cada tangente para que el agua escurra." % pmn,
            "Para cumplir la pendiente minima en todos los tramos, las cotas de los cruces se fijan de abajo hacia arriba desde las salidas del agua: cada cruce queda arriba de sus vecinos mas bajos "
            "lo que pide la pendiente minima. Nunca se baja un cruce; el desnivel que falta se da con terraplen, que se acepta y se reporta en el capitulo 4.",
            "En cada cambio de pendiente dentro de un tramo se proyecta una curva vertical parabolica de longitud L = K x A. K minimo de %.0f en cresta y %.0f en columpio en calles locales (%.0f km/h), "
            "y de %.0f y %.0f en la avenida (%.0f km/h); longitud minima de %.0f m. %s" % (
                kl[0], kl[1], kl[3], ka[0], ka[1], ka[3], kl[2],
                "Fuente: " + PL.FUENTES_VIAL["kv"] if kl[4] == "SCT 2018" else "Valores de K capturados por el usuario."),
            "Solo se acepta un quiebre cuando su curva vertical cabe completa en el tramo con el K minimo.",
            "Empate con la avenida: del eje de la avenida a su guarnicion manda el bombeo de la avenida (%.1f %%). La calle local que baja desde la avenida sigue esa superficie hasta la guarnicion "
            "y de ahi sale con una sola curva vertical dentro de la calle, siempre bajando, sin punto bajo. La calle que sube desde la avenida no se empata a la guarnicion, porque ahi quedaria "
            "un punto bajo cerrado: conserva su tangente desde el eje y el quiebre contra el bombeo se reporta con su valor." % Q["bombeo"],
            "La rasante es una sola: la de los perfiles del plano N-R-02 es, punto por punto, la que usan las terracerias, el drenaje sanitario y el agua potable.",
            "El nivel de rasante es el del pavimento terminado en el eje y es la referencia para todas las ingenierias."])
    h1(d, "3. Rasantes por tramo")
    filas, planas, kmal = [], [], []
    for v in E["vias"]:
        if v["long"] < 5:
            continue
        cv = v.get("cv")
        if (cv and cv["K"] < cv.get("K_min", 0) - 1e-6) or any(e["tipo"] == "curva" and not e["ok"] for e in v.get("emp") or []):
            kmal.append(v["id"])
        if v["long"] > 10 and v.get("ras_min", pmn) < pmn - 0.005:
            planas.append(v["id"])
        c0_, c1_ = (v["perfil"][-1][2], v["perfil"][0][2]) if v.get("cad_inv") else (v["perfil"][0][2], v["perfil"][-1][2])  # en el sentido del cadenamiento, como en el plano
        filas.append([v["id"], v.get("calle", ""), float(v["long"]), float(c0_), float(c1_), float(v.get("ras_max", 0.0)), float(J.get(v["jer"], {}).get("pend", 10.0)),
                      float(v.get("ras_min", 0.0)), "; ".join(([("%s L=%.0f K=%.1f" % (cv["tipo"], cv["L"], cv["K"]))] if cv else [])
                                                               + ["empate %s L=%.0f K=%.1f" % (e["cv"], e["L"], e["K"]) for e in v.get("emp") or [] if e["tipo"] == "curva"]) or "sin curva"])
    tabla(d, ["Tramo", "Calle", "L (m)", "Cota ini.", "Cota fin", "Pend. max (%)", "Permitida (%)", "Pend. min (%)", "Curvas verticales"], filas, [0.5, 1.1, 0.6, 0.7, 0.7, 0.7, 0.7, 0.7, 1.6], tam=7)
    par(d, "Las pendientes maxima y minima de cada tramo se miden en el perfil calculado, a cada 5 m, fuera del arroyo de la avenida (donde manda su bombeo).")
    if planas:
        par(d, "Tramos que quedan con pendiente menor a la minima de %.1f %%: %s. El desnivel entre sus cruces no alcanza para darla sin hacer columpio o bordo; "
               "hay que resolver su escurrimiento (bombeo, cuneta o boca de tormenta) o mover la cota de los cruces." % (pmn, ", ".join(planas)), negr=True)
    else:
        par(d, "Todos los tramos cumplen la pendiente minima de %.1f %% en todo su perfil." % pmn)
    cvs = [(v, c, PL.cv_elementos(v), c["tipo"]) for v in E["vias"] if v.get("cv") and v["long"] >= 5 for c in [v["cv"]]]
    cvs += [(v, e, PL.emp_elementos(v, e), "empate, " + e["cv"]) for v in E["vias"] for e in v.get("emp") or [] if e["tipo"] == "curva"]
    if cvs:
        h2(d, "Curvas verticales")
        fc = []
        for v, c, (el, ga, gb, A_, E_), tip in cvs:
            fc.append([v["id"], tip] + [x for _n, s_, z_ in el for x in (PL.cad_txt(PL.cad_de(v, s_)), float(z_))] + ["%+.2f" % ga, "%+.2f" % gb, float(A_), float(c["L"]), float(c["K"]),
                                                                                                                 float(c.get("K_min", 0.0)), "%.3f" % E_])
        tabla(d, ["Tramo", "Tipo", "PCV cad.", "PCV cota", "PIV cad.", "PIV cota", "PTV cad.", "PTV cota", "g1 (%)", "g2 (%)", "A (%)", "L (m)", "K", "K min", "E (m)"], fc,
              [0.45, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.6, 0.45, 0.45, 0.4, 0.45, 0.4, 0.4, 0.45], tam=6)
        par(d, "PCV, PIV y PTV son el principio, el punto de inflexion y el final de la curva, en el sentido del cadenamiento; g1 y g2 son las pendientes de entrada y de salida; A es el cambio de pendiente, "
               "K = L / A y E = A x L / 800 es la ordenada entre el PIV y la curva. Un quiebre menor a 0.3 % no lleva curva. Las curvas de empate arrancan en la guarnicion de la avenida.")
    if kmal:
        par(d, "ALERTA: la curva vertical de %s quedo recortada por falta de espacio y su K es menor al minimo; alargar el tramo o suavizar el quiebre." % ", ".join(kmal), negr=True)
    elif cvs:
        par(d, "Todas las curvas verticales cumplen el K minimo.")
    h2(d, "Cruces: empates y quiebres que quedan")
    par(d, "En el eje de la avenida la cota de la calle es la de la avenida. La tabla lista los empates con la avenida que ya estan dentro de la rasante calculada y los quiebres de pendiente "
           "mayores a %.1f %% que la rasante deja sin curva vertical: calles que suben desde la avenida (quiebre contra su bombeo; el desnivel en la guarnicion es lo que la tangente de la calle "
           "se separa de la superficie de la avenida en su guarnicion) y cambios de pendiente entre dos tramos de la misma calle. Esos quiebres no se dibujan con otra rasante: "
           "se resuelven en el proyecto ejecutivo." % PL.pvial("quiebre_tol", Q, P))
    if TR:
        tabla(d, ["Tramo", "Contra", "Caso", "Quiebre A (%)", "Desnivel en guarnicion (m)", "Estatus", "Detalle"],
              [[q["a"], q["b"], q["caso"], float(q["A"]), float(q["esc"]) if q["esc"] else "-", "resuelto" if q["resuelto"] else "QUIEBRE POR RESOLVER", q["detalle"]] for q in TR],
              [0.5, 0.6, 2.0, 0.6, 0.7, 0.9, 1.6], tam=7)
        nq = [q for q in TR if not q["resuelto"]]
        par(d, ("Quedan %d quiebres por resolver en el proyecto ejecutivo; el mayor es de %.2f %% (%s con %s)." % (len(nq), max(q["A"] for q in nq), *max(((q["A"], q["a"], q["b"]) for q in nq))[1:]))
            if nq else "Todos los cruces listados quedan resueltos dentro de la rasante.", negr=bool(nq))
    else:
        par(d, "No hay quiebres mayores a la tolerancia en los cruces.")
    h1(d, "4. Terracerias")
    par(d, "Se calculan hasta la subrasante por el metodo del promedio de areas extremas: en cada estacion (los cruces y los cadenamientos cerrados a cada 20 m) se calcula el area de corte "
           "y la de terraplen de la seccion, y el volumen entre dos estaciones es el promedio de sus areas por la distancia. Taludes %.1f:1 en corte y en terraplen. "
           "La caja del pavimento de %s (%.2f m en la avenida y %.2f m en calles locales) se excava solo bajo el arroyo; bajo las banquetas la terraceria llega al nivel de rasante. "
           "Antes se retira un despalme de %.2f m en todo el ancho de la terraceria; corte y terraplen se miden desde el terreno ya despalmado. Son los mismos volumenes del plano N-R-01 "
           "y de la hoja TERRACERIAS de la memoria en Excel, donde esta el detalle por cadenamiento y la curva masa de cada tramo." % (
               TE["talud"], Q["pavimento"], pav["avenida"]["esp"], pav["local"]["esp"], TE["despalme"]))
    om = {}
    for f in TE["filas"]:
        om[f["via"]["id"]] = f["om"]  # ultima ordenada de curva masa del tramo
    filas = [[v["id"], v.get("calle", ""), float(v["long"]), float(v.get("h_corte", 0.0)), float(v.get("h_relleno", 0.0)), float(v["corte"]), float(v["relleno"]), float(v["despalme"]),
              float(om.get(v["id"], 0.0))] for v in E["vias"] if len(v.get("perfil") or []) >= 2]
    filas.append(["TOTAL", "", float(sum(f[2] for f in filas)), "", "", float(T["corte"]), float(T["terraplen"]), float(T["despalme"]), ""])
    tabla(d, ["Tramo", "Calle", "L (m)", "Corte max en el eje (m)", "Terraplen max en el eje (m)", "Corte (m3)", "Terraplen (m3)", "Despalme (m3)", "Sobra (+) o falta (-) (m3 compactos)"], filas,
          [0.55, 1.1, 0.65, 0.8, 0.8, 0.85, 0.85, 0.85, 0.9], tam=7)
    par(d, "La ultima columna es la curva masa del tramo: su corte por el factor de compactacion menos su terraplen. Las alturas en el eje se miden de rasante a terreno natural.")
    h2(d, "Balance de terracerias")
    tabla(d, ["Concepto", "Volumen (m3)", "Criterio"],
          [["Despalme", float(T["despalme"]), "%.2f m de espesor; se retira aparte" % TE["despalme"]],
           ["Corte a subrasante, medido en banco", float(T["corte"]), "promedio de areas extremas"],
           ["Terraplen a subrasante, compacto", float(T["terraplen"]), "promedio de areas extremas"],
           ["Corte abundado para acarreo, suelto", float(T["suelto"]), "factor de abundamiento %.2f" % TE["abundamiento"]],
           ["Terraplen que se forma con el corte", float(T["formado"]), "factor de compactacion %.2f" % TE["compactacion"]],
           ["Balance: sobra (+) o falta (-), compacto", float(T["balance"]), "formado menos requerido"],
           ["Material de prestamo de banco", float(T["prestamo"]), "medido en banco"],
           ["Sobrante a tiro, suelto", float(T["sobrante"]), "abundado"]], [2.6, 1.1, 2.6], tam=8)
    if T["balance"] >= 0:
        par(d, "El corte alcanza para formar los terraplenes: sobran %s m3 compactos, que salen a tiro como %s m3 sueltos. No se requiere material de prestamo." % (mil(T["balance"]), mil(T["sobrante"])), negr=True)
    else:
        par(d, "El corte no alcanza para formar los terraplenes: faltan %s m3 compactos, que piden %s m3 de material de prestamo medido en banco." % (mil(-T["balance"]), mil(T["prestamo"])), negr=True)
    hm = max(max(v.get("h_corte", 0), v.get("h_relleno", 0)) for v in E["vias"])
    altos = [v["id"] for v in E["vias"] if max(v.get("h_corte", 0), v.get("h_relleno", 0)) > hlim]
    par(d, "Altura maxima de corte o terraplen en el eje, a nivel de rasante: %.2f m. Con alturas mayores de %.1f m se requiere muro de contencion o estudio de estabilidad de taludes." % (hm, hlim), negr=True)
    if altos:
        par(d, "ALERTA: rebasan esa altura los tramos %s; estan senalados en los planos N-R-01 y N-R-02 y en la hoja TERRACERIAS." % ", ".join(altos), negr=True)
    h1(d, "5. Estructura de pavimento")
    rig = pav["rigido"]
    A_, L_ = pav["avenida"], pav["local"]
    par(d, "Pavimento elegido: %s. Cada tipo de calle se dimensiona con sus propios ejes equivalentes de diseno: %s en la avenida de ingreso y %s en las calles locales." % (
        Q["pavimento"], format(A_["esal"], ",.0f"), format(L_["esal"], ",.0f")))
    for dd in (A_, L_):
        h2(d, dd["nombre"].capitalize())
        if rig:
            tabla(d, ["Capa", "Espesor (cm)"], [[c["nombre"], float(c["esp"] * 100)] for c in dd["capas"]] + [["Espesor total sobre subrasante", float(dd["esp"] * 100)]], [4.4, 1.2], tam=8)
            par(d, "Espesor de losa requerido: %.2f cm; provisto: %.2f cm. La losa provista resiste W18 = %s ejes equivalentes contra %s de diseno: %s." % (
                dd["d_req"], dd["capas"][0]["esp"] * 100, format(dd["w18"], ",.0f"), format(dd["esal"], ",.0f"), "CUMPLE" if dd["ok"] else "REVISAR"), negr=True)
        else:
            tabla(d, ["Capa", "Espesor (cm)", "Coef. a", "Altura con geocelda (cm)", "Factor geocelda", "Aporte a SN"],
                  [[c["nombre"], float(c["esp"] * 100), float(c["a"]), float(c["hgeo"] * 100), float(c["fgeo"]), float(c["aporte"])] for c in dd["capas"]]
                  + [["Total", float(dd["esp"] * 100), "", "", "", float(dd["sn"])]], [3.0, 0.8, 0.6, 1.0, 0.8, 0.8], tam=8)
            par(d, "SN requerido: %.2f; SN provisto: %.2f. La estructura resiste W18 = %s ejes equivalentes contra %s de diseno: %s." % (
                dd["sn_req"], dd["sn"], format(dd["w18"], ",.0f"), format(dd["esal"], ",.0f"), "CUMPLE" if dd["ok"] else "REVISAR"), negr=True)
            if dd["nota"]:
                par(d, "Por revisar: %s." % dd["nota"], negr=True)
    h2(d, "Metodo")
    if rig:
        R = pav["rig"]
        par(d, "Ecuacion AASHTO 93 de pavimento rigido, resuelta para el espesor de losa. Datos: modulo de ruptura MR = %.0f kg/cm2 (S'c = %s psi), Ec = %s psi, modulo de reaccion k = %.0f pci, "
               "transferencia de carga J = %.1f, drenaje Cd = %.1f, ZR = %.3f, So = %.2f, serviciabilidad final pt = %.1f y perdida de %.2f." % (
                   PL.pvial("mr_concreto", Q), format(R["sc"], ",.0f"), format(R["ec"], ",.0f"), R["k"], R["J"], R["cd"], Q["confiabilidad_zr"], R["so"], R["pt"], R["dpsi"]))
        if Q["pavimento"] == "hibrido":
            par(d, "En el pavimento hibrido las huellas de concreto toman la rodada y se revisan como losa; el empedrado zampeado entre huellas no se cuenta como estructura.")
        par(d, "Fuente: " + PL.FUENTES_VIAL["rigido"])
    else:
        par(d, "Ecuacion AASHTO 93 de pavimento flexible, resuelta para el numero estructural requerido y comparada contra el provisto (suma de espesor en pulgadas x coeficiente a x drenaje m). "
               "Datos: CBR de la subrasante %.0f %%, modulo resiliente Mr = 1,500 x CBR = %s psi, ZR = %.3f, So = %.2f y perdida de serviciabilidad %.1f. "
               "Cuando el SN provisto no alcanza, se engrosa la base y despues la subbase de %d en %d cm." % (
                   Q["cbr"], format(pav["mr"], ",.0f"), Q["confiabilidad_zr"], Q["so"], Q["dpsi"], round(PL.pvial("paso_capa", Q) * 100), round(PL.pvial("paso_capa", Q) * 100)))
        par(d, "Fuente: " + PL.FUENTES_VIAL["flexible"])
    if pav["gi"] is not None:
        hg = A_["capas"][pav["gi"]]["hgeo"] * 100
        par(d, ("Geocelda de confinamiento de %.0f cm de altura en el fondo de la capa de %s, sobre geotextil separador. " % (hg, A_["capas"][pav["gi"]]["nombre"].split()[0].lower()))
            + ("No entra al calculo de la losa." if rig else "El factor de mejora de %.2f se aplica solo a esos %.0f cm, no a toda la capa." % (Q["geocelda_factor"], hg)))
    sup = ["CBR de la subrasante de %.0f %% y transito de diseno: son supuestos; se sustituyen con el estudio de mecanica de suelos y el aforo." % Q["cbr"],
           "Despalme de %.2f m, abundamiento de %.2f y compactacion de %.2f: supuestos por confirmar con mecanica de suelos. El balance supone que todo el corte sirve para terraplen." % (TE["despalme"], TE["abundamiento"], TE["compactacion"]),
           "Las areas de terraceria toman el terreno a nivel en el sentido transversal (cota del eje) y no descuentan el bombeo.",
           "Velocidad de proyecto de %.0f km/h en calles locales y %.0f km/h en la avenida: supuesto editable del que sale el K de las curvas verticales." % (kl[3], ka[3])]
    if Q["pavimento"] == "empedrado":
        sup.append("Coeficiente estructural del empedrado a = %.2f: valor conservador de anteproyecto por confirmar con mecanica de suelos. %s" % (A_["capas"][0]["a"], PL.FUENTES_VIAL["empedrado"]))
    elif Q["pavimento"] == "adoquin":
        sup.append("Coeficiente estructural del adoquin con su cama de arena a = %.2f sobre 11 cm, que da el SN de 1.82 de la fuente; validar con el fabricante. %s" % (A_["capas"][0]["a"], PL.FUENTES_VIAL["adoquin"]))
    if rig:
        sup.append("MR, f'c, k, J, Cd, So y serviciabilidad del pavimento rigido son supuestos de anteproyecto, editables en la hoja PAVIMENTO.")
    else:
        sup.append("Los coeficientes de base (0.14) y subbase (0.11) son valores usuales de anteproyecto; se confirman con la calidad real de los bancos.")
    if pav["gi"] is not None and not rig:
        sup.append("El factor de mejora por geocelda (%.2f) es de anteproyecto; lo define el fabricante con su metodo de diseno." % Q["geocelda_factor"])
    if any(not q["resuelto"] for q in TR):
        sup.append("Los quiebres de pendiente que quedan en los cruces (tabla del capitulo 3) se resuelven en el proyecto ejecutivo; la rasante, los volumenes y las redes de este anteproyecto no los incluyen.")
    sup.append("Los grados de compactacion y espesores de capa anotados en el plano PAV-01 son de anteproyecto; los fija el estudio de mecanica de suelos.")
    sup.append(("Las alturas de corte y terraplen de este trazo son altas (%.2f m); conviene evaluar una traza mas pegada a las curvas de nivel antes de pasar a ejecutivo." % hm) if hm > hlim else ("La altura maxima de corte o terraplen en el eje es de %.2f m; no requiere muro de contencion por altura." % hm))
    supuestos(d, sup)
    firmas(d); d.save(ruta)


# ------------------------------------------------------------------ cuadros de areas en el formato de las tablas del municipio
def cuadros(E, Q, ruta):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    f0, fb = Font(name=F, size=10), Font(name=F, size=10, bold=True)
    fe = Font(name=F, size=10, bold=True, color="FFFFFF"); ft = Font(name=F, size=13, bold=True)
    rell = PatternFill("solid", fgColor="1F3864")
    bd = Border(*(Side(style="thin", color="BFBFBF"),) * 4)
    num = '#,##0.00;(#,##0.00)'

    def enc(ws, r, cols, anchos):
        for j, (c, a) in enumerate(zip(cols, anchos)):
            x = ws.cell(r, j + 1, c); x.font, x.fill, x.border = fe, rell, bd
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[x.column_letter].width = a

    def fila(ws, r, vals, negr=False, pct=()):
        for j, v in enumerate(vals):
            x = ws.cell(r, j + 1, v); x.font, x.border = (fb if negr else f0), bd
            if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("=")):
                x.number_format = "0.00%" if j in pct else num

    uso = E["P"].get("zona_rotulo") or E["P"]["zona"]
    lot = sorted(E["lotes"], key=lambda l: (l["mz"], l["num"]))
    # --- Tabla de Manzanas (manzana, lote, uso, superficie)
    wm = wb.active; wm.title = "Tabla de Manzanas"
    enc(wm, 1, ["No. Manzana", "No. Lote", "Uso", "Superficie (m2)", "Frente (m)"], [14, 10, 10, 16, 12])
    for i, l in enumerate(lot):
        fila(wm, 2 + i, ["MZN-%02d" % l["mz"], int(l["num"].split("-L")[1]), uso, round(l["area"], 2), round(l.get("frente", 0.0), 2)])
    ul = 1 + len(lot)
    fila(wm, ul + 1, ["Total", "=COUNTA(B2:B%d)" % ul, "", "=ROUND(SUM(D2:D%d),2)" % ul], negr=True)
    # --- Habitacional por manzana
    wh = wb.create_sheet("Habitacional")
    wh["A1"] = "Habitacional %s" % uso; wh["A1"].font = ft
    enc(wh, 2, ["Manzana", "Total de Lotes", "Superficie m2", "Lote promedio m2", "Lote menor m2", "Lote mayor m2"], [14, 14, 16, 16, 14, 14])
    mzs = sorted({l["mz"] for l in lot})
    for i, m in enumerate(mzs):
        r = 3 + i
        fila(wh, r, ["MZN-%02d" % m, "=COUNTIF('Tabla de Manzanas'!$A$2:$A$%d,A%d)" % (ul, r), "=ROUND(SUMIF('Tabla de Manzanas'!$A$2:$A$%d,A%d,'Tabla de Manzanas'!$D$2:$D$%d),2)" % (ul, r, ul),
                     "=IF(B%d>0,ROUND(C%d/B%d,2),0)" % (r, r, r), round(min(l["area"] for l in lot if l["mz"] == m), 2), round(max(l["area"] for l in lot if l["mz"] == m), 2)])
    uh = 2 + len(mzs)
    fila(wh, uh + 1, ["Total", "=SUM(B3:B%d)" % uh, "=ROUND(SUM(C3:C%d),2)" % uh, "=IF(B%d>0,ROUND(C%d/B%d,2),0)" % (uh + 1, uh + 1, uh + 1)], negr=True)

    def lista(nombre, tit, clave, geoms, col):
        ws = wb.create_sheet(nombre)
        ws["A1"] = tit; ws["A1"].font = ft
        enc(ws, 2, [col, "Superficie m2"], [16, 18])
        for i, g in enumerate(geoms):
            fila(ws, 3 + i, ["%s-%02d" % (clave, i + 1), round(g.area, 2)])
        u = 2 + max(len(geoms), 1)
        fila(ws, u + 1, ["Total", "=ROUND(SUM(B3:B%d),2)" % u], negr=True)
        return "'%s'!B%d" % (nombre, u + 1)

    ref_acd = lista("Tabla ACD", "ACD (areas de cesion para destinos: franjas, parques, ribera, isletas y planta)", "ACD", list(E["acd"]) + list(E["islas"]) + list(E["ptar"]), "ACD")
    ref_cb = lista("Comercio Barrial", "Comercio Barrial", "CB", E["cb"], "CB")
    ref_inu = lista("IN-U", "Infraestructura Urbana", "IN-U", E["inu"], "IN-U")
    ref_cc = lista("Casa Club", "Casa club (area privativa)", "CC", E["cc"], "CC")
    # --- Vialidad por calle
    wv = wb.create_sheet("Tabla Vialidad")
    wv["A1"] = "Vialidad"; wv["A1"].font = ft
    enc(wv, 2, ["Vialidad", "Superficie m2", "Longitud m", "Seccion m"], [34, 18, 14, 12])
    hecho, r = None, 3
    por = {}
    for v in E["vias"]:
        if v["long"] >= 5:
            por.setdefault(v.get("calle", v["id"]), []).append(v)
    for nom, vs in por.items():
        g = unary_union([v["geom"].buffer(v["R"] / 2, cap_style="flat") for v in vs]).intersection(E["site"])
        if hecho is not None:
            g = g.difference(hecho)
        hecho = g if hecho is None else hecho.union(g)
        fila(wv, r, [nom.title(), round(g.area, 2), round(sum(v["long"] for v in vs), 2), round(vs[0]["R"], 2)]); r += 1
    fila(wv, r, ["Retornos, glorieta e intersecciones", "=ROUND(B%d-SUM(B3:B%d),2)" % (r + 1, r - 1)]); r += 1
    fila(wv, r, ["Total", round(E["res"]["vialidad"], 2), "=ROUND(SUM(C3:C%d),2)" % (r - 2)], negr=True)
    ref_v = "'Tabla Vialidad'!B%d" % r
    # --- Tabla General
    wg = wb.create_sheet("Tabla General", 0)
    wg["A1"] = "Cuadro de Superficies"; wg["A1"].font = ft
    wg["A2"] = E["P"]["proyecto"]; wg["A2"].font = fb
    enc(wg, 4, ["Concepto", "Superficie m2", "% del area bruta"], [52, 18, 16])
    filas = [("Area bruta", round(E["res"]["bruta"], 2)), ("Area de restriccion (zona federal y afectaciones)", round(E["res"]["restriccion"], 2)), ("Area neta", "=ROUND(B5-B6,2)"),
             ("Habitacional (%s)" % uso, "='Habitacional'!C%d" % (uh + 1)), ("Casa club (privativa)", "=" + ref_cc), ("Comercio Barrial (CB)", "=" + ref_cb), ("Vialidad (V)", "=" + ref_v),
             ("Infraestructura Urbana (IN-U)", "=" + ref_inu), ("Areas de cesion para destinos (ACD)", "=" + ref_acd), ("Zonas sin calle que las sirva", round(E["res"].get("residual", 0.0), 2))]
    for i, (c, v) in enumerate(filas):
        fila(wg, 5 + i, [c, v, "=B%d/$B$5" % (5 + i)], pct=(2,))
    fila(wg, 15, ["TOTAL (restriccion + usos)", "=ROUND(B6+SUM(B8:B14),2)", "=B15/$B$5"], negr=True, pct=(2,))
    fila(wg, 16, ["Diferencia contra el area bruta", "=ROUND(B5-B15,2)"])
    fila(wg, 18, ["Cesion requerida (%s %% del area bruta, segun la norma aplicada)" % ("%g" % round(float(E["P"].get("cesion_pct", 16.0)), 2)), "=ROUND(B5*%s/100,2)" % repr(round(float(E["P"].get("cesion_pct", 16.0)), 4))]); fila(wg, 19, ["Cesion del proyecto", "=B13", "=B19/$B$5"], pct=(2,))
    fila(wg, 20, ["Vendible / privativo (habitacional + casa club + comercio)", "=ROUND(B8+B9+B10,2)", "=B20/$B$5"], pct=(2,))
    fila(wg, 21, ["Numero de lotes habitacionales", "='Habitacional'!B%d" % (uh + 1)])
    wb.save(ruta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("estado"); ap.add_argument("--out", default="memorias"); ap.add_argument("--params")
    a = ap.parse_args()
    E = pickle.load(open(a.estado, "rb"))
    Q = dict(PL.DEF)
    U_ = json.load(open(a.params, encoding="utf-8")) if a.params else {}
    Q.update(U_)
    for k_ in ("pavimento", "geocelda"):  # si el usuario no lo indica aqui, se hereda el que uso la lotificacion
        if k_ not in U_ and E["P"].get(k_) is not None:
            Q[k_] = E["P"][k_]
    os.makedirs(a.out, exist_ok=True)
    base = os.path.join(a.out, E["P"]["proyecto"].replace(" ", "_"))
    nodos, segs, ady = PL.red(E, Q)
    A = PL.calc_ap(E, Q, nodos, segs, ady)
    R = PL.calc_re(E, Q, nodos, segs, ady)
    nS, sS, aS = PL.red_ds(E, Q, nodos, segs, ady)
    D = PL.calc_ds(E, Q, nS, sS, aS)
    m_agua(E, Q, nodos, segs, A, base + "_memoria_agua_potable.docx")
    m_sanitario(E, Q, nS, sS, D, base + "_memoria_alcantarillado_sanitario.docx")
    m_pluvial(E, Q, nodos, segs, ady, base + "_memoria_pluvial.docx")
    m_electrica(E, Q, nodos, segs, R, base + "_memoria_electrica.docx")
    m_vial(E, Q, base + "_memoria_rasantes_y_pavimentos.docx")
    cuadros(E, Q, base + "_cuadros_de_areas.xlsx")
    print("memorias y cuadros en", a.out)


if __name__ == "__main__":
    import entradas  # revisa las entradas y convierte cualquier falla en un mensaje llano, sin traza
    entradas.correr(main, "memorias")
