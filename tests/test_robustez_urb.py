"""Robustez geometrica del motor: casos que antes tumbaban la corrida (rapidas, sin correr el motor completo)."""
import pytest
from shapely.geometry import LineString, Polygon

import motor
import trazo_organico as T


def test_depurar_descarta_segmentos_de_longitud_nula():
    # dos calles que se tocan con error de redondeo dejaban un tramo de 1e-14 m que llegaba como frente de lotes
    calles = [LineString([(0, 0), (100, 0)]), LineString([(50, 0), (50, 80)]),
              LineString([(78.07623000962406, 0.0), (78.07623000962406, 1e-14)])]
    edges, _finales, _ini = T.depurar(calles, (0, 0), 18.0, 150.0, lambda e: "L")
    assert edges and all(e.length > 0.02 for e in edges)


def test_depurar_sin_red_avisa_en_claro():
    with pytest.raises(ValueError, match="sin tramos"):
        T.depurar([], (0, 0), 18.0, 150.0, lambda e: "L")


def test_lotificar_no_truena_con_frentes_repetidos_o_nulos():
    manz = Polygon([(0, 5), (60, 5), (60, 45), (0, 45)])
    calle = LineString([(0, 0), (60, 0)])
    nulo = LineString([(30.0, 0.0), (30.0, 1e-14)])
    L = dict(frente=6.0, fondo=20.0, frente_min=6.0, area_min=90.0)
    lotes = motor.lotificar([(calle, 10.0), (calle, 10.0), (nulo, 10.0)], manz, L, 1.35)
    assert len(lotes) >= 8
    assert all(l["geom"].area >= 90.0 for l in lotes)


def test_union_tolerante_con_poligono_invalido():
    mono = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])  # se cruza a si mismo
    u = T.unary_union([mono, Polygon([(5, 0), (15, 0), (15, 10), (5, 10)])])
    assert u.is_valid and u.area > 100.0


def test_tramo_recto_de_un_frente_en_esquina():
    fl = LineString([(0, 0), (40, 0), (40, 9)])
    tr = motor.tramo_recto(fl)
    assert tr.length == pytest.approx(40.0, abs=0.5)


def test_partir_lote_de_esquina_por_su_tramo_recto():
    g = Polygon([(0, 0), (40, 0), (40, 9), (0, 9)])
    calle = Polygon([(-10, -10), (50, -10), (50, 0), (0, 0), (0, 20), (-10, 20)]).buffer(0.12)  # calle al sur y al poniente
    f, fl = motor.frente_real(g, calle)
    L = dict(frente=6.0, fondo=20.0, frente_min=6.0, area_min=90.0)
    pz = motor.partir_lote(g, fl, f, calle, L, 120.0)
    assert pz and len(pz) >= 2
    assert all(q.area >= 90.0 and fq >= 6.0 for q, fq in pz)


def test_dxf_inexistente_termina_con_mensaje(tmp_path):
    with pytest.raises(SystemExit) as ex:
        T.leer_dxf(str(tmp_path / "no_existe.dxf"), dict(motor.DEF))
    assert "no existe" in str(ex.value)


def test_rotulo_de_zona_legible_fuera_de_jalisco():
    P = dict(zona="nayarit:interes_social", _norma=dict(estado="nayarit", nombre_estado="Nayarit", nombre_tipo="Habitacional de interes social"))
    assert motor.rotulo_zona(P) == "Habitacional de interes social (Nayarit)"
    assert motor.rotulo_zona(dict(zona="H4-U", _norma=dict(estado="jalisco", nombre_tipo="Habitacional unifamiliar H4-U"))) == "H4-U"


def test_puntaje_castiga_invadir_zona_federal():
    base = dict(bruta=10000.0, habitacional=5500.0, comercial=300.0, casa_club=0.0, vialidad=2200.0, residual=0.0, corte=0.0, relleno=0.0)
    P = dict(meta_vialidad=[19.0, 23.0])
    limpio = motor.puntaje(dict(res=dict(base, invade_restriccion=0.0)), P)
    sucio = motor.puntaje(dict(res=dict(base, invade_restriccion=458.0)), P)
    assert sucio < limpio - 10.0
