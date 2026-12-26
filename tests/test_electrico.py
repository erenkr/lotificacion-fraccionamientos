"""Red electrica: separaciones minimas entre equipos y trazos en escuadra o por banqueta (funciones puras, sin correr el motor)."""
import math

from shapely.geometry import LineString, Point, Polygon, box

import planos


def test_separacion_minima_es_parametro_declarado():
    Q = planos._qre({})
    assert Q["sep_min_equipos"] > 0
    assert planos._qre({"sep_min_equipos": 3.5})["sep_min_equipos"] == 3.5


def test_choques_cuenta_cada_par_a_menos_de_la_separacion():
    R = dict(lum=[(0.0, 0.0), (30.0, 0.0)], reg=[(0.5, 0.0), (60.0, 0.0)], regmt=[(30.0, 1.0)], tr=[dict(xy=(61.0, 0.0)), dict(xy=(100.0, 0.0))])
    pares, sobre = planos._choques(R, 2.0)
    assert sorted((a, b) for a, b, _ in pares) == [("poste", "registro BT"), ("poste", "registro MT"), ("registro BT", "transformador")]
    assert sobre == 0
    assert all(d < 2.0 for _, _, d in pares)


def test_choques_sin_pares_cuando_todo_guarda_la_separacion():
    R = dict(lum=[(0.0, 0.0)], reg=[(2.0, 0.0)], regmt=[(0.0, 2.0)], tr=[dict(xy=(4.0, 0.0))])
    assert planos._choques(R, 2.0) == ([], 0)


def test_choques_con_otras_redes():
    R = dict(lum=[(0.0, 0.0)], reg=[(10.0, 0.0)], regmt=[], tr=[dict(xy=(20.0, 0.0))])
    pares, sobre = planos._choques(R, 2.0, otras=[(10.5, 0.5), (50.0, 50.0)])  # un pozo de visita junto al registro
    assert pares == [] and sobre == 1


def test_une_cruza_en_escuadra_sin_diagonal():
    g1, g2 = LineString([(0, 0), (10, 0)]), LineString([(14, 4), (14, 14)])
    u = planos._une(g1, g2, (12, 2), Polygon())
    c = list(u.coords)
    assert c[0] == (10.0, 0.0) and c[-1] == (14.0, 4.0) and len(c) == 3
    for a, b in zip(c, c[1:]):  # cada pedazo es horizontal o vertical
        assert abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9


def test_arco_rodea_por_el_lado_corto_del_anillo():
    anillo = Point(0, 0).buffer(10.0, 64).exterior
    g = planos._arco(anillo, (10.0, 0.0), (0.0, 10.0))
    assert g is not None
    assert math.isclose(g.length, math.pi * 10 / 2, rel_tol=0.02)  # un cuarto de vuelta, no tres cuartos
    assert math.dist(g.coords[0], (10.0, 0.0)) < 0.5 and math.dist(g.coords[-1], (0.0, 10.0)) < 0.5
    assert all(abs(math.hypot(x, y) - 10.0) < 0.1 for x, y in g.coords)  # sigue la banqueta, no cruza el retorno


def test_arco_no_pasa_sobre_un_lote():
    anillo = Point(0, 0).buffer(10.0, 64).exterior
    lote = box(6.0, 6.0, 9.0, 9.0)
    assert planos._arco(anillo, (10.0, 0.0), (0.0, 10.0), lote) is None
