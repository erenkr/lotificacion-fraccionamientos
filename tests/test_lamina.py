"""Composicion de la lamina: formato y escala, bloques sin encimarse, pie de plano, fondo, DXF limpio y juego numerado."""
import os
import re

import pytest
from shapely.geometry import LineString, Polygon, box

import planos
import revisar_laminas
from planos import Plano, caja_texto, crecer, rect_texto, traslape


def estado(ancho=300.0, alto=200.0):
    """Estado minimo de un predio rectangular sin calles ni lotes."""
    return dict(site=box(0, 0, ancho, alto), manzanas=[], arroyo=Polygon(), lotes=[], acd=[], islas=[], ptar=[], cb=[], cc=[], inu=[],
                fed=Polygon(), vias=[], P=dict(proyecto="PRUEBA", cesion_pct=16.0), res=dict(bruta=ancho * alto))


def plano(ancho=300.0, alto=200.0, ent=None):
    pl = Plano("X-01", "PLANO DE PRUEBA", estado(ancho, alto), ent)
    pl.capa("CUADRO", 7)
    pl.base()
    return pl


def cajas(pl, tipo):
    return [c for c in pl.cajas if c["tipo"] == tipo]


FILAS = [["CUADRO"], ["A", "B"], ["uno", 1.0]]


def test_traslape_de_cajas():
    assert traslape((0, 0, 10, 10), (5, 5, 15, 15))
    assert not traslape((0, 0, 10, 10), (10, 0, 20, 10))  # tocarse por la orilla no cuenta
    assert not traslape((0, 0, 10, 10), (0, 20, 10, 30))
    assert crecer((0, 0, 10, 10), 2) == (-2, -2, 12, 12)


def test_caja_de_texto_segun_alineacion_y_giro():
    izq, cen, der = (caja_texto("ABCD", 100, 50, 2.0, al) for al in ("ML", "MC", "MR"))
    w = izq[2] - izq[0]
    assert w == pytest.approx(4 * 2.0 * planos.ANCHO_CAR)
    assert izq[0] == pytest.approx(100) and der[2] == pytest.approx(100) and (cen[0] + cen[2]) / 2 == pytest.approx(100)
    g = caja_texto("ABCD", 100, 50, 2.0, "ML", rot=90)
    assert g[3] - g[1] == pytest.approx(w) and g[2] - g[0] == pytest.approx(2.0)
    assert rect_texto("ABCD", 100, 50, 2.0, "ML", rot=90).bounds == pytest.approx(g)


def test_tabla_y_notas_quedan_registradas():
    pl = plano()
    y = pl.tabla(330, 200, FILAS, [40, 30], "CUADRO")
    assert y == 200 - 3 * 7.0
    y2 = pl.notas(330, y - 14, "NOTAS", ["1. Una nota.", "2. Otra nota."])
    assert y2 < y - 14
    t, n = cajas(pl, "tabla")[0], cajas(pl, "notas")[0]
    assert t["box"] == (330.0, 179.0, 400.0, 200.0) and t["nombre"] == "CUADRO"
    assert not traslape(t["box"], n["box"])
    assert cajas(pl, "dibujo")[0]["box"] == (0.0, 0.0, 300.0, 200.0)


def test_un_cuadro_pedido_encima_de_otro_se_baja():
    pl = plano()
    y1 = pl.tabla(330, 200, FILAS, [40, 30], "CUADRO")
    y2 = pl.tabla(330, 195, [["OTRO"]] + FILAS[1:], [40, 30], "CUADRO")
    a, b = cajas(pl, "tabla")
    assert not traslape(a["box"], b["box"])
    assert b["box"][3] < y1 and y2 == b["box"][1]
    assert pl.traslapes() == []


@pytest.mark.parametrize("ancho,alto,escala,formato", [(120.0, 80.0, 500, (900.0, 600.0)), (300.0, 200.0, 500, (900.0, 600.0)), (480.0, 380.0, 750, (900.0, 600.0)),
                                                       (900.0, 600.0, 1500, (900.0, 600.0)), (2500.0, 1500.0, 2000, (1500.0, 900.0)), (6000.0, 3000.0, 4000, (1800.0, 900.0))])
def test_formato_y_escala_normalizados_en_cualquier_tamano(ancho, alto, escala, formato):
    pl = plano(ancho, alto)
    filas = [["CUADRO LARGO"], ["POZO", "X"]] + [["PV-%02d" % i, float(i)] for i in range(60)]
    pl.tabla(ancho + 30, alto, filas, [40, 40], "CUADRO", hf=5.0, ht=2.1)
    pl.tabla(0, -60, [["CUADRO ANCHO"], ["A", "B"]] + [["r", 1.0]] * 6, [160, 100], "CUADRO")  # mas ancho que la columna derecha
    pl.notas(0, -150, "NOTAS", ["1. Una nota.", "2. Otra nota."])
    pl.componer()
    assert pl.traslapes() == []
    assert pl.escala == escala and pl.formato == formato  # sin texto chico en la planta: la hoja mas chica y, en ella, la mayor escala que cabe
    u = pl.escala / 1000.0
    h, m = pl.hoja, pl.marco
    assert (h[2] - h[0]) / u == pytest.approx(pl.formato[0]) and (h[3] - h[1]) / u == pytest.approx(pl.formato[1])
    assert (m[0] - h[0]) / u == pytest.approx(2 * planos.MARGEN_LAMINA) and (h[2] - m[2]) / u == pytest.approx(planos.MARGEN_LAMINA)
    ex = pl.extension()
    assert m[0] <= ex[0] and m[1] <= ex[1] and ex[2] <= m[2] and ex[3] <= m[3]  # todo dentro del marco
    assert cajas(pl, "dibujo")[0]["box"][0] < 0.0 < ancho < cajas(pl, "dibujo")[0]["box"][2]  # la planta no se mueve: coordenadas reales
    assert pl.texto_minimo() >= planos.TEXTO_MIN - 1e-6
    # cuadros y notas miden impresos lo mismo a cualquier escala
    t = [c for c in cajas(pl, "tabla") if c["nombre"] == "CUADRO ANCHO"][0]
    assert (t["box"][2] - t["box"][0]) / u == pytest.approx(260.0) and t["s"] == pytest.approx(u)
    assert revisar_laminas.revisar_lamina(pl) == ([], [])


def test_pie_de_plano_abajo_a_la_derecha_con_sus_campos():
    pl = plano()
    pl.lamina = (3, 7)
    pl.E["P"].update(propietario="JUAN PEREZ", ubicacion="CAMINO REAL S/N", fecha="01/02/2027")
    pl.componer()
    pie = cajas(pl, "pie")
    assert len(pie) == 1
    u, m, b = pl.escala / 1000.0, pl.marco, pie[0]["box"]
    assert b[2] == pytest.approx(m[2] - planos.ORILLA * u) and b[1] == pytest.approx(m[1] + planos.ORILLA * u)
    assert (b[2] - b[0]) / u == pytest.approx(planos.FRANJA - 2 * planos.ORILLA) and (b[3] - b[1]) / u == pytest.approx(Plano.ALTO_PIE)
    txt = [pl.T[j][0] for j in pie[0]["iT"]]
    for campo in ("FRACCIONAMIENTO:", "PRUEBA", "UBICACION:", "CAMINO REAL S/N", "PROPIETARIO:", "JUAN PEREZ", "CONTENIDO:", "PLANO DE PRUEBA", "CLAVE:", "X-01",
                  "ESCALA:", "1:%d" % pl.escala, "FECHA:", "01/02/2027", "LAMINA:", "3 DE 7", "ACOTACIONES:", "EN METROS", "ESCALA GRAFICA:", "SELLOS DE AUTORIZACION:"):
        assert campo in txt, campo
    assert txt.count("FIRMA:") == 2  # campos de firma en blanco: solo el rotulo
    assert not any("PERITO" in t for t in txt)
    assert min(pl.T[j][3] for j in pie[0]["iT"]) / u >= planos.TEXTO_MIN - 1e-6
    enc = cajas(pl, "lamina")[0]
    te = [pl.T[j][0] for j in enc["iT"]]
    assert "CROQUIS DE LOCALIZACION" in te and "N" in te and "SIMBOLOGIA" in te and "Limite del predio" in te
    assert enc["box"][3] == pytest.approx(m[3] - planos.ORILLA * u)  # arriba de la columna derecha


def test_escala_grafica_en_tramos_redondos():
    pl = plano(480.0, 380.0)
    pl.componer()
    pie = cajas(pl, "pie")[0]
    marcas = sorted(int(pl.T[j][0].replace(" m", "")) for j in pie["iT"] if re.fullmatch(r"\d+( m)?", pl.T[j][0]))
    assert marcas[0] == 0 and len(marcas) == 5 and marcas[1] in (5, 10, 20, 25, 50, 100)
    xs = sorted(pl.T[j][1] for j in pie["iT"] if re.fullmatch(r"\d+( m)?", pl.T[j][0]))
    assert xs[1] - xs[0] == pytest.approx(marcas[1])  # la barra mide en el dibujo lo que dice


def test_detalles_sueltos_se_agrupan_con_su_titulo_y_se_acomodan():
    pl = plano()
    for n in range(3):  # tres "secciones tipo" a la derecha de la planta, cada una con su titulo 20 m arriba
        y = 150.0 - 70.0 * n
        pl.texto("SECCION %d" % n, 400, y + 22, 3.0, "DETALLE", "ML")
        pl.linea([(400, y), (480, y), (480, y - 20), (400, y - 20)], "DETALLE", True)
        pl.texto("capa", 440, y - 10, 2.0, "DETALLE")
        pl.circ(410, y - 10, 2.0, "DETALLE")
    pl.componer()
    det = cajas(pl, "detalle")
    assert len(det) == 3
    for n, c in enumerate(det):
        assert len(c["iL"]) == 1 and len(c["iT"]) == 2 and len(c["iC"]) == 1 and "SECCION %d" % n in c["nombre"]
    assert pl.escala_detalle == 1000 and pl.traslapes() == []
    m = pl.marco
    assert all(m[0] < c["box"][0] and c["box"][2] < m[2] and m[1] < c["box"][1] and c["box"][3] < m[3] for c in det)
    assert not any("DETALLE" == d for _c, d, _t in pl._simbolos(cajas(pl, "dibujo")[0]["box"]))  # la simbologia es de la planta


def test_texto_chico_de_detalle_agranda_la_escala_del_detalle():
    pl = plano()
    pl.linea([(400, 100), (480, 100)], "DETALLE")
    pl.texto("cota", 440, 103, 1.2, "DETALLE")  # 1.2 mm a 1:1000: se pasa a 1:750, donde queda de 1.6 y se sube a 2 mm
    pl.componer()
    assert pl.escala_detalle == 750
    assert pl.texto_minimo() == pytest.approx(planos.TEXTO_MIN)
    assert any("PERFILES Y DETALLES: 1:750" in t[0] for t in pl.T) == (pl.escala != 750)


def test_la_comprobacion_detecta_encimados_y_salidas_del_marco():
    pl = plano()
    pl.tabla(330, 200, FILAS, [40, 30], "CUADRO")
    pl.componer()
    assert pl.traslapes() == []
    t = cajas(pl, "tabla")[0]["box"]
    pl.linea([(t[0] - 5, (t[1] + t[3]) / 2), (t[2] + 5, (t[1] + t[3]) / 2)], "DIBUJO-LIBRE")  # una linea ajena que cruza el cuadro
    mal = pl.traslapes()
    assert len(mal) == 1 and "CUADRO" in mal[0]
    pie = cajas(pl, "pie")[0]["box"]
    pl.texto("ENCIMA DEL PIE", pie[0] + 20, pie[1] + 10, 3.0, "DIBUJO-LIBRE")
    assert any("pie de plano" in x for x in pl.traslapes())
    pl.texto("FUERA", pl.marco[2] + 50, pl.marco[3], 3.0, "DIBUJO-LIBRE")
    assert any("fuera del marco" in x for x in pl.traslapes())


def test_el_dibujo_original_va_de_fondo_recortado_a_la_planta(tmp_path):
    import ezdxf
    fondo = [dict(capa="CURVAS", pts=[(-400.0, 100.0, 5.0), (900.0, 100.0, 5.0)], cerrada=False, z=5.0, zvar=0.0),  # cruza toda la lamina
             dict(capa="CURVAS", pts=[(10.0, 10.0, 1.0), (50.0, 60.0, 2.0)], cerrada=False, z=1.5, zvar=0.5),
             dict(capa="LEJOS", pts=[(-900.0, -900.0, 0.0), (-800.0, -900.0, 0.0)], cerrada=False, z=0.0, zvar=0.0)]  # fuera de la ventana: no sale
    pl = plano(ent=fondo)
    pl.tabla(330, 200, FILAS, [40, 30], "CUADRO")
    base = str(tmp_path / "lamina")
    pl.guardar(base)
    assert pl.traslapes(fondo=True) == []
    v = cajas(pl, "dibujo")[0]["box"]
    assert len(pl._fondo) == 2
    rec = pl._fondo[0]["pts"]
    assert rec[0][0] == pytest.approx(v[0]) and rec[-1][0] == pytest.approx(v[2]) and rec[0][2] == 5.0  # recortado a la ventana, con su elevacion
    assert revisar_laminas.revisar_lamina(pl, base, con_fondo=True)[0] == []
    doc = ezdxf.readfile(base + ".dxf")
    msp = doc.modelspace()
    assert msp[0].dxftype() == "INSERT" and msp[0].dxf.name == "ORIGINAL"  # primero en el orden de dibujo: detras de todo
    blk = doc.blocks.get("ORIGINAL")
    assert sorted(e.dxftype() for e in blk) == ["LWPOLYLINE", "POLYLINE"] and all(e.dxf.layer == "00-ORIGINAL" for e in blk)
    assert doc.layers.get("00-ORIGINAL").dxf.color == 9 and not msp.query("WIPEOUT")
    xs = [p[0] for e in blk.query("LWPOLYLINE") for p in e.get_points("xy")]
    assert min(xs) == pytest.approx(v[0]) and max(xs) == pytest.approx(v[2])
    assert "Dibujo original (fondo)" in [t.dxf.text for t in msp.query("TEXT")]
    # en el PNG el fondo tambien sale: tenue, hay pixeles grises claros sobre la linea a media altura de la planta
    from PIL import Image
    im = Image.open(base + ".png").convert("RGB")
    h = pl.hoja
    px = lambda x, y: (int((x - h[0]) / (h[2] - h[0]) * im.size[0]), int((h[3] - y) / (h[3] - h[1]) * im.size[1]))
    cx, cy = px(150.0, 100.0)
    col = [im.getpixel((cx, cy + d)) for d in range(-3, 4)]
    assert any(170 < c[0] < 250 and abs(c[0] - c[1]) < 12 and abs(c[1] - c[2]) < 12 for c in col)


def test_guardar_escribe_dxf_limpio_png_y_pdf(tmp_path):
    import ezdxf
    pl = plano(120.0, 80.0)
    pl.tabla(150, 80, FILAS, [40, 30], "CUADRO")
    pl.linea([(10, 10), (60, 40)], "VIAL-EJE"); pl.capa("VIAL-EJE", 1)
    pl.linea([(10, 10), (60, 40)], "OTRA")  # duplicada: se queda una
    pl.linea([(60, 40), (10, 10)], "OTRA")  # la misma al reves
    pl.linea([(5, 5), (5, 5)], "OTRA")  # longitud cero
    pl.linea([(5, 5)], "OTRA")
    pl.texto("", 20, 20, 2.0, "OTRA")  # texto vacio
    pl.texto("unico", 20, 30, 2.0, "OTRA"); pl.texto("unico", 20, 30, 2.0, "OTRA")
    pl.circ(30, 30, 0.0, "OTRA")
    base = str(tmp_path / "lamina")
    pl.guardar(base)
    for ext in (".dxf", ".png", ".pdf"):
        assert os.path.getsize(base + ext) > 0
    doc = ezdxf.readfile(base + ".dxf")
    msp = doc.modelspace()
    assert doc.dxfversion == "AC1024" and doc.units == 6 and len(doc.audit().errors) == 0
    assert len(msp.query('LWPOLYLINE[layer=="LAM-MARCO"]')) == 1 and len(msp.query('LWPOLYLINE[layer=="LAM-HOJA"]')) == 1
    assert {"LAM-PIE", "LAM-CUADRO", "POLIGONO"} <= {l.dxf.name for l in doc.layers} and "MARCO" not in doc.layers
    assert {e.dxf.style for e in msp.query("TEXT")} == {planos.ESTILO_TEXTO}
    assert [s.dxf.name for s in doc.styles if s.dxf.name != "Standard"] == [planos.ESTILO_TEXTO]
    diag = [e for e in msp.query("LWPOLYLINE") if sorted((round(p[0]), round(p[1])) for p in e.get_points("xy")) == [(10, 10), (60, 40)]]
    assert len(diag) == 1
    assert not msp.query('LWPOLYLINE[layer=="OTRA"]') or all(len(e) >= 2 for e in msp.query('LWPOLYLINE[layer=="OTRA"]'))
    assert len([e for e in msp.query("TEXT") if e.dxf.text == "unico"]) == 1 and not [e for e in msp.query("TEXT") if not e.dxf.text.strip()]
    assert not [e for e in msp.query("CIRCLE") if e.dxf.radius <= 0]
    assert doc.layers.get("VIAL-EJE").dxf.linetype == "CENTER" and doc.layers.get("LAM-MARCO").dxf.lineweight == 70
    vp = [e for e in doc.layouts.get("X-01").query("VIEWPORT") if e.dxf.get("view_height", 0) and abs(e.dxf.width - pl.formato[0]) < 1e-6]
    assert vp and vp[0].dxf.view_height / vp[0].dxf.height == pytest.approx(pl.escala / 1000.0)  # la ventana de papel esta a la escala del plano
    assert revisar_laminas.revisar_lamina(pl, base)[0] == []
    # el PDF mide lo que la hoja
    pdf = open(base + ".pdf", "rb").read()
    caja = [float(v) for v in re.search(rb"/MediaBox \[\s*([\d. ]+)\]", pdf).group(1).split()]
    assert caja[2] == pytest.approx(pl.formato[0] / 25.4 * 72, abs=0.5) and caja[3] == pytest.approx(pl.formato[1] / 25.4 * 72, abs=0.5)
    n = len(pl.L)
    pl.componer()  # componer dos veces no duplica el pie ni el marco
    assert len(pl.L) == n and len(cajas(pl, "pie")) == 1 and len(cajas(pl, "marco")) == 1


def test_juego_numera_ordena_y_junta_las_laminas(tmp_path):
    base = str(tmp_path / "PRUEBA")
    juego = planos.Juego(base)
    assert Plano.juego is juego
    for clave in ("DS-01", "LOT-01", "ZZ-09", "ACD-01"):  # se guardan en desorden
        pl = Plano(clave, "PLANO " + clave, estado(480.0, 380.0) if clave == "DS-01" else estado())
        pl.capa("CUADRO", 7)
        pl.base()
        pl.tabla(330, 200, FILAS, [40, 30], "CUADRO")
        pl.guardar(base + "_" + clave)
        assert not os.path.exists(base + "_" + clave + ".dxf")  # con juego abierto, guardar solo apunta la lamina
    emitidas = juego.emitir()
    assert Plano.juego is None
    assert [pl.clave for pl, _b in emitidas] == ["LOT-01", "ACD-01", "DS-01", "ZZ-09"]  # orden del juego; lo desconocido, al final
    assert [pl.lamina for pl, _b in emitidas] == [(1, 4), (2, 4), (3, 4), (4, 4)]
    for pl, b in emitidas:
        assert "%d DE 4" % pl.lamina[0] in [t[0] for t in pl.T]
        assert revisar_laminas.revisar_lamina(pl, b)[0] == []
    p1 = emitidas[0][0]
    ind = [c for c in p1.cajas if c["nombre"] == "INDICE DE PLANOS"]
    assert len(ind) == 1 and not any(c["nombre"] == "INDICE DE PLANOS" for pl, _b in emitidas[1:] for c in pl.cajas)
    ti = [p1.T[j][0] for j in sorted(ind[0]["iT"])]
    for pl, _b in emitidas:  # cada lamina en el indice con su escala y su hoja reales
        k = ti.index(pl.clave)
        assert ti[k + 1] == pl.titulo and ti[k + 2] == "1:%d" % pl.escala and ti[k + 3] == "%d x %d" % (pl.formato[0] / 10, pl.formato[1] / 10)
    assert emitidas[2][0].escala == 750 and emitidas[0][0].escala == 500
    pdf = open(base + "_planos.pdf", "rb").read()
    assert len(re.findall(rb"/Type /Page\b(?!s)", pdf)) == 4
    csv = open(base + "_indice_planos.csv", encoding="utf-8").read().strip().split("\n")
    assert len(csv) == 5 and csv[1].startswith("1 de 4,LOT-01,") and csv[4].startswith("4 de 4,ZZ-09,")


# ------------------------------------------------------------------ manzanero y cesiones
def estado_lotes():
    """Dos manzanas de dos hileras de lotes de 7 x 18 m, una calle al centro, un area de cesion amplia y una angosta."""
    E = estado(200.0, 130.0)
    lotes, mzs = [], []
    via = LineString([(10, 65), (190, 65)])
    for m, y0 in ((1, 10.0), (2, 71.0)):
        k = 0
        for fila in range(2):
            for i in range(8):
                k += 1
                g = box(20 + 7 * i, y0 + 18 * fila, 27 + 7 * i, y0 + 18 * (fila + 1))
                lotes.append(dict(geom=g, num="M%02d-L%02d" % (m, k), area=g.area, mz=m, via=0))
        mzs.append(box(20, y0, 76, y0 + 36))
    E.update(lotes=lotes, manzanas=mzs, vias=[dict(geom=via, long=via.length, calle="CALLE 1")],
             acd=[box(100, 10, 160, 50), box(100, 71, 101.5, 107), box(170, 10, 190, 12)], ptar=[box(100, 115, 120, 128)], cb=[box(120, 71, 160, 107)])
    r = dict(bruta=26000.0, restriccion=0.0, habitacional=sum(l["area"] for l in lotes), comercial=1440.0, casa_club=0.0, vialidad=5000.0, infra=260.0, cesion=2494.0)
    E["res"] = r
    return E


def rotulos(pl, capas):
    return [(t[0], rect_texto(t[0], t[1], t[2], t[3], t[5], t[6])) for t in pl.T if t[4] in capas]


def test_manzanero_rotula_lotes_y_manzanas_sin_encimarse(tmp_path):
    E = estado_lotes()
    base = str(tmp_path / "P")
    assert planos.plano_lot(E, None, base) == 2
    pl = None

    class Espia(Plano):
        pass
    viejo = Plano.guardar
    cap = []
    Plano.guardar = lambda self, b: cap.append(self)
    try:
        planos.plano_lot(E, None, base)
    finally:
        Plano.guardar = viejo
    pl = cap[0]
    assert pl.rotulos == dict(lotes_apretados=0, manzanas_encimadas=0, areas_sin_rotulo=["ACD-02", "ACD-03"])
    num, sup, mz = rotulos(pl, ("LOT-NUMERO",)), rotulos(pl, ("LOT-AREA",)), rotulos(pl, ("LOT-MANZANA",))
    assert len(num) == len(sup) == 32 and [t for t, _r in mz] == ["MZ-01", "MZ-02"]
    for l, (tn, rn), (ts, rs) in zip(E["lotes"], num, sup):  # cada numero y cada superficie dentro de su lote
        assert tn == l["num"][-2:] and ts == "126.00"
        assert l["geom"].buffer(0.11).contains(rn) and l["geom"].buffer(0.11).contains(rs) and not rn.intersects(rs)
    todos = [r for _t, r in num + sup + mz + rotulos(pl, ("LOT-USO",))]
    assert not any(a.intersects(b) for i, a in enumerate(todos) for b in todos[i + 1:])
    # el numero va hacia el frente: en la hilera pegada a la calle (y = 65), mas cerca de la calle que la superficie
    l0 = [i for i, l in enumerate(E["lotes"]) if l["mz"] == 1 and l["geom"].bounds[3] == 46.0][0]
    assert num[l0][1].centroid.y > sup[l0][1].centroid.y
    uso = [t for t, _r in rotulos(pl, ("LOT-USO",))]
    assert any(t.startswith("ACD-01 = 2,400.00 m2") for t in uso) and any(t.startswith("CB-01") for t in uso) and any(t.startswith("PTAR-01") for t in uso)
    nombres = [c["nombre"] for c in pl.cajas]
    assert {"CUADRO DE MANZANAS", "CUADRO DE AREAS", "CUADRO DE CONSTRUCCION DEL POLIGONO", "NOTAS"} <= set(nombres)
    pl.componer()
    assert pl.traslapes() == [] and pl.texto_minimo() >= planos.TEXTO_MIN - 1e-6
    assert os.path.getsize(base + "_LOT-01_manzanero.dxf") > 0


def test_cesiones_todas_identificadas_con_clave(tmp_path):
    E = estado_lotes()
    cap = []
    viejo = Plano.guardar
    Plano.guardar = lambda self, b: cap.append(self)
    try:
        tot = planos.plano_acd(E, None, str(tmp_path / "P"))
    finally:
        Plano.guardar = viejo
    pl = cap[0]
    assert tot == pytest.approx(2400.0 + 54.0 + 40.0 + 260.0)
    txt = [t[0] for t in pl.T if t[4] == "ACD-TEXTO"]
    assert any(t.startswith("ACD-01 = ") for t in txt) and any(t.startswith("PTAR-01") for t in txt)
    assert "ACD-02" in txt and "ACD-03" in txt  # las angostas llevan su clave con raya de referencia
    assert pl.rotulos == dict(areas_con_clave_encimada=[], areas_con_referencia=["ACD-02", "ACD-03"])
    assert sum(1 for l in pl.L if l[1] == "ACD-REFERENCIA") == 2
    rs = [r for _t, r in rotulos(pl, ("ACD-TEXTO",))]
    assert not any(a.intersects(b) for i, a in enumerate(rs) for b in rs[i + 1:])
    t = [c for c in pl.cajas if c["nombre"] == "CUADRO DE AREAS DE CESION"][0]
    tt = [pl.T[j][0] for j in sorted(t["iT"])]
    assert all(k in tt for k in ("ACD-01", "ACD-02", "ACD-03", "PTAR-01", "TOTAL", "Requerido (16 % del area bruta)"))
    pl.componer()
    assert pl.traslapes() == []


def test_cuadro_de_construccion_rumbos_y_colindancias():
    E = estado(100.0, 50.0)
    E["P"]["colindancias"] = ["CALLE HIDALGO", "", "LOTE 7"]
    pl = Plano("X-01", "P", E)
    f = planos.cuadro_construccion(pl, E)
    assert f[0] == ["CUADRO DE CONSTRUCCION DEL POLIGONO"] and len(f) == 2 + 4 + 1
    lados = f[2:6]
    assert [r[0] for r in lados] == ["1 - 2", "2 - 3", "3 - 4", "4 - 1"]
    assert sorted(r[2] for r in lados) == pytest.approx([50.0, 50.0, 100.0, 100.0])
    assert {r[1][0] + r[1][-1] for r in lados} <= {"NE", "SE", "SW", "NW", "NW"} and all("°" in r[1] for r in lados)
    assert [r[6] for r in lados] == ["CALLE HIDALGO", "por indicar", "LOTE 7", "por indicar"]
    assert f[-1][0] == "SUPERFICIE" and f[-1][2] == pytest.approx(5000.0)
    assert len(pl.C) == 4 and [t[0] for t in pl.T if t[0].isdigit()] == ["1", "2", "3", "4"]
    assert sum(1 for t in pl.T if t[0].startswith("COLINDA CON")) == 2
    assert planos._rumbo(1.0, 1.0) == "N 45°00'00\" E" and planos._rumbo(-1.0, -1.0) == "S 45°00'00\" W" and planos._rumbo(0.0, 10.0).startswith("N 00°00'00\"")
    curvo = estado()
    curvo["site"] = box(0, 0, 100, 100).buffer(30.0)
    assert planos.cuadro_construccion(Plano("X-01", "P", curvo), curvo) is None  # lindero curvo: demasiados vertices para un cuadro
