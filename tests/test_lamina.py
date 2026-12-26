"""Composicion de la lamina: cajas ocupadas, pie de plano sin encimarse y marco."""
import os

import pytest
from shapely.geometry import Polygon, box

import planos
from planos import Plano, caja_texto, crecer, traslape


def estado(ancho=300.0, alto=200.0):
    """Estado minimo de un predio rectangular sin calles ni lotes."""
    return dict(site=box(0, 0, ancho, alto), manzanas=[], arroyo=Polygon(), lotes=[], acd=[], islas=[], ptar=[], cb=[], cc=[], inu=[],
                fed=Polygon(), vias=[], P=dict(proyecto="PRUEBA"))


def plano(ancho=300.0, alto=200.0):
    pl = Plano("X-01", "PLANO DE PRUEBA", estado(ancho, alto))
    pl.capa("CUADRO", 7)
    pl.base()
    return pl


def cajas(pl, tipo):
    return [c for c in pl.cajas if c["tipo"] == tipo]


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


def test_tabla_y_notas_quedan_registradas():
    pl = plano()
    y = pl.tabla(330, 200, [["CUADRO"], ["A", "B"], ["uno", 1.0]], [40, 30], "CUADRO")
    assert y == 200 - 3 * 7.0
    y2 = pl.notas(330, y - 14, "NOTAS", ["1. Una nota.", "2. Otra nota."])
    assert y2 < y - 14
    t, n = cajas(pl, "tabla")[0], cajas(pl, "notas")[0]
    assert t["box"] == (330.0, 179.0, 400.0, 200.0) and t["nombre"] == "CUADRO"
    assert not traslape(t["box"], n["box"])
    assert cajas(pl, "dibujo")[0]["box"] == (0.0, 0.0, 300.0, 200.0)


def test_un_cuadro_pedido_encima_de_otro_se_baja():
    pl = plano()
    filas = [["CUADRO"], ["A", "B"], ["uno", 1.0]]
    y1 = pl.tabla(330, 200, filas, [40, 30], "CUADRO")
    y2 = pl.tabla(330, 195, [["OTRO"]] + filas[1:], [40, 30], "CUADRO")
    a, b = cajas(pl, "tabla")
    assert not traslape(a["box"], b["box"])
    assert b["box"][3] < y1 and y2 == b["box"][1]
    assert pl.traslapes() == []


@pytest.mark.parametrize("ancho,alto", [(120.0, 80.0), (300.0, 200.0), (900.0, 600.0)])
def test_pie_de_plano_sin_encimarse_en_cualquier_tamano(ancho, alto):
    pl = plano(ancho, alto)
    filas = [["CUADRO LARGO"], ["POZO", "X"]] + [["PV-%02d" % i, float(i)] for i in range(60)]
    pl.tabla(ancho + 30, alto, filas, [40, 40], "CUADRO", hf=5.0, ht=2.1)  # baja mucho mas que la planta
    pl.tabla(0, -60, [["CUADRO BAJO LA PLANTA"], ["A", "B"]] + [["r", 1.0]] * 6, [60, 40], "CUADRO")  # donde antes iba el pie
    pl.linea([(ancho + 130, alto), (ancho + 190, alto - 250)], "DIBUJO-LIBRE")  # dibujo suelto, sin registrar
    pl.componer()
    assert pl.traslapes() == []
    pie = cajas(pl, "pie")
    assert [c["nombre"] for c in pie] == ["rotulo", "cuadro de datos"]
    otras = cajas(pl, "tabla") + cajas(pl, "dibujo")
    assert not any(traslape(p["box"], o["box"]) for p in pie for o in otras)
    assert not traslape(pie[0]["box"], pie[1]["box"])


def test_marco_envuelve_todo_con_margen():
    pl = plano()
    pl.tabla(330, 200, [["CUADRO"], ["A", "B"], ["uno", 1.0]], [40, 30], "CUADRO")
    pl.componer()
    ex, m = pl.extension(), pl.marco
    assert m == pytest.approx(crecer(ex, planos.MARGEN_LAMINA))
    assert sum(1 for _p, capa, _c in pl.L if capa == "MARCO") == 1
    n = len(pl.L)
    pl.componer()  # componer dos veces no duplica el pie ni el marco
    assert len(pl.L) == n


def test_la_comprobacion_detecta_un_encimado():
    pl = plano()
    pl.tabla(330, 200, [["CUADRO"], ["A", "B"], ["uno", 1.0]], [40, 30], "CUADRO")
    pl.linea([(320, 190), (420, 190)], "DIBUJO-LIBRE")  # una linea ajena que cruza el cuadro
    pl.componer()
    mal = pl.traslapes()
    assert len(mal) == 1 and "CUADRO" in mal[0]
    pie = cajas(pl, "pie")[0]["box"]
    pl.texto("ENCIMA DEL ROTULO", pie[0] + 50, pie[1] + 10, 3.0, "DIBUJO-LIBRE")
    assert any("rotulo" in t for t in pl.traslapes())


def test_el_pie_respeta_el_dibujo_original_de_fondo():
    fondo = [dict(pts=[(-40.0, -70.0, 0.0), (340.0, -70.0, 0.0)], cerrada=False, z=0.0, zvar=0.0)]
    pl = Plano("X-01", "PLANO DE PRUEBA", estado(), fondo)
    pl.base()
    pl.componer()
    assert pl.traslapes(fondo=True) == []
    assert all(c["box"][3] < -70.0 for c in cajas(pl, "pie"))  # el pie queda debajo de la linea del original
    assert pl.marco[0] <= -40.0 - planos.MARGEN_LAMINA + 1e-6


def test_guardar_escribe_dxf_png_y_pdf(tmp_path):
    import ezdxf
    pl = plano(120.0, 80.0)
    pl.tabla(150, 80, [["CUADRO"], ["A", "B"], ["uno", 1.0]], [40, 30], "CUADRO")
    base = str(tmp_path / "lamina")
    pl.guardar(base)
    for ext in (".dxf", ".png", ".pdf"):
        assert os.path.getsize(base + ext) > 0
    doc = ezdxf.readfile(base + ".dxf")
    assert len(doc.modelspace().query('LWPOLYLINE[layer=="MARCO"]')) == 1
    assert len(doc.audit().errors) == 0
