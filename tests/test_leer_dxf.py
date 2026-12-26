"""Lectura del predio de ejemplo: poligono, curvas de nivel y acceso."""
import json
import os

import pytest

import motor
import trazo_organico as T


@pytest.fixture(scope="module")
def lectura(raiz, dxf_ejemplo):
    extra = json.load(open(os.path.join(raiz, "ejemplos", "parametros_lotificacion.json"), encoding="utf-8"))
    return T.leer_dxf(dxf_ejemplo, T.merge(motor.DEF, extra))


def test_poligono_del_predio(lectura):
    site = lectura[0]
    assert site.geom_type == "Polygon" and site.is_valid
    assert site.area / 10000.0 == pytest.approx(9.38, abs=0.01)  # hectareas


def test_curvas_de_nivel_leidas(lectura):
    curvas = lectura[1]
    assert len(curvas) > 0


def test_acceso_detectado(lectura):
    site, acc = lectura[0], lectura[2]
    assert acc is not None
    x, y = float(acc[0]), float(acc[1])
    mnx, mny, mxx, mxy = site.bounds
    assert mnx - 50 <= x <= mxx + 50 and mny - 50 <= y <= mxy + 50  # el acceso cae en el predio o pegado a el


def test_dibujo_original_y_lindero(lectura):
    ent, lim = lectura[3], lectura[4]
    assert len(ent) > 0 and lim in ent
    assert all({"pts", "cerrada", "z", "zvar"} <= set(e) for e in ent)  # lo que usa planos.py para el fondo tenue
