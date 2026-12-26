"""Funciones puras: fusion de parametros y utilerias de geometria."""
from shapely.geometry import LineString, MultiPolygon, Polygon, box

import motor
import planos
import trazo_organico as T


def test_merge_fusiona_por_niveles_sin_tocar_el_original():
    base = {"lote": {"frente": 10.0, "fondo": 25.0}, "zona": "H4-U", "lista": [1, 2]}
    r = T.merge(base, {"lote": {"frente": 6.0}, "zona": "H3-U", "nuevo": 1, "lista": [9]})
    assert r == {"lote": {"frente": 6.0, "fondo": 25.0}, "zona": "H3-U", "lista": [9], "nuevo": 1}
    assert base == {"lote": {"frente": 10.0, "fondo": 25.0}, "zona": "H4-U", "lista": [1, 2]}


def test_merge_sin_cambios():
    base = {"a": 1, "b": {"c": 2}}
    assert T.merge(base, None) == base and T.merge(base, {}) == base


def test_merge_de_los_parametros_del_motor():
    P = T.merge(motor.DEF, {"proyecto": "PRUEBA", "lote": {"frente": 6.0}})
    assert P["proyecto"] == "PRUEBA" and P["lote"]["frente"] == 6.0
    assert set(motor.DEF["lote"]) == set(P["lote"])  # no se pierden las demas llaves del lote
    assert P["zona"] in motor.ZONAS


def test_fusion_de_parametros_de_planos():
    Q = dict(planos.DEF)
    Q.update({"pavimento": "asfalto"})
    assert Q["pavimento"] in planos.PAVIMENTOS and Q["dotacion"] == planos.DEF["dotacion"]
    assert planos.DEF["pavimento"] in planos.PAVIMENTOS


def test_polis():
    a, b = box(0, 0, 1, 1), box(5, 5, 6, 6)
    for f in (T.polis, planos.polis):
        assert f(None) == [] and f(Polygon()) == []
        assert f(a) == [a]
        assert len(f(MultiPolygon([a, b]))) == 2
        assert f(LineString([(0, 0), (1, 1)])) == []


def test_lineas():
    ln = LineString([(0, 0), (1, 1)])
    assert T.lineas(ln) == [ln]
    assert T.lineas(box(0, 0, 1, 1)) == []


def test_nk_es_estable_y_agrupa_puntos_cercanos():
    assert planos.nk((10.1, 20.1)) == planos.nk((10.2, 20.2))
    assert planos.nk((10.0, 20.0)) != planos.nk((11.0, 20.0))
    assert T.nk((3.0, 4.0)) == T.nk((3.0, 4.0))


def test_seccion_de_vialidad():
    v = dict(carriles=2, ancho_carril=3.0, banqueta=2.5, franjas_estac=1, ancho_estac=2.4, camellon=0.0, ciclovia=1.5)
    assert T.seccion(v) == 2 * 3.0 + 2 * 2.5 + 2.4 + 0.0 + 1.5
