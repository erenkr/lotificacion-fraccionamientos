"""Rasantes, terracerias y pavimento: utilerias de planos.py que no necesitan correr el motor."""
import math

import pytest

import planos


def test_estaciones_en_cadenamientos_cerrados():
    v = dict(long=52.58, cad0=0.0, cad_inv=False)
    assert planos.estaciones(v) == [0.0, 20.0, 40.0, 52.58]
    v = dict(long=50.0, cad0=52.58, cad_inv=False)  # 0+060, 0+080 y 0+100; 0+100 no cae a menos de 2.5 m del cruce
    assert planos.estaciones(v) == pytest.approx([0.0, 7.42, 27.42, 47.42, 50.0])
    v = dict(long=150.0, cad0=0.0, cad_inv=True)  # tramo dibujado al reves: las estaciones siguen siendo los cadenamientos cerrados
    assert [round(planos.cad_de(v, s), 2) for s in planos.estaciones(v)] == [150.0, 140.0, 120.0, 100.0, 80.0, 60.0, 40.0, 20.0, 0.0]
    assert planos.estaciones(dict(long=45.0)) == [0.0, 20.0, 40.0, 45.0]  # sin cadenamiento asignado


def test_cadenamiento_como_texto():
    assert planos.cad_txt(120) == "0+120" and planos.cad_txt(52.58) == "0+052.58" and planos.cad_txt(1040.0) == "1+040"


@pytest.mark.parametrize("tipo", list(planos.PAVIMENTOS))
@pytest.mark.parametrize("geo", ["base", "no"])
def test_pavimento_cumple_con_los_parametros_por_omision(tipo, geo):
    r = planos.pavimento(dict(planos.DEF, pavimento=tipo, geocelda=geo))
    for cl in ("avenida", "local"):
        d = r[cl]
        assert d["ok"] and d["w18"] >= d["esal"]
        if r["rigido"]:
            assert d["capas"][0]["esp"] * 100 >= d["d_req"]
        else:  # la ecuacion AASHTO 93 evaluada en el SN requerido devuelve los ejes de diseno
            assert planos._logw_flex(d["sn_req"], planos.DEF["confiabilidad_zr"], planos.DEF["so"], planos.DEF["dpsi"], r["mr"]) == pytest.approx(math.log10(d["esal"]), abs=0.02)


def test_adoquin_da_el_numero_estructural_de_la_fuente():
    c = planos.pavimento(dict(planos.DEF, pavimento="adoquin", geocelda="no"))["local"]["capas"][0]
    assert c["aporte"] == pytest.approx(1.82, abs=0.005)  # ICPI Tech Spec 4: 4.125 pulg x 0.44


def test_geocelda_solo_mejora_la_altura_de_la_celda():
    sin = planos.pavimento(dict(planos.DEF, pavimento="asfalto", geocelda="no"))["local"]["capas"][1]
    con = planos.pavimento(dict(planos.DEF, pavimento="asfalto", geocelda="base"))["local"]["capas"][1]
    hg = planos.DEF_VIAL["geocelda_altura"]
    assert con["aporte"] - sin["aporte"] == pytest.approx(hg * con["a"] * (planos.DEF["geocelda_factor"] - 1) / 0.0254, abs=0.011)


def test_transicion_es_continua_y_tangente():
    q = dict(caso="desemboca", L=20.0, A=3.0, sg=1.0, g=1.0, z0=100.0, s1=12.5, sp=22.5, zp=100.0 - 0.02 * 22.5, lib=60.0, zlib=0.0, b=2.0)
    z = lambda u: planos.z_transicion(q, u)
    assert z(0) == 100.0 and z(12.5) == pytest.approx(100.0 - 0.25)
    assert z(32.5) == pytest.approx(q["zp"] + 0.01 * 10)  # el PTV cae sobre la tangente de salida
    assert (z(32.5) - z(32.49)) / 0.01 == pytest.approx(0.01, abs=1e-4) and (z(12.51) - z(12.5)) / 0.01 == pytest.approx(-0.02, abs=1e-4)
    c = dict(caso="continua", L=20.0, A=2.0, sg=-1.0, g=-1.5, z0=50.0)
    assert planos.z_transicion(c, 0) == pytest.approx(50.0 - 2.0 * 20.0 / 800) and planos.z_transicion(c, 10.0) == pytest.approx(50.0 - 0.15)
    assert planos.z_transicion(c, 11.0) is None


def test_terracerias_seccion_en_terraplen_y_curva_masa():
    from shapely.geometry import LineString
    v = dict(id="V01", tipo="L", long=40.0, R=10.0, arroyo=7.6, geom=LineString([(0, 0), (40, 0)]), perfil=[((0, 0), 100.0, 101.0), ((20, 0), 100.0, 101.0), ((40, 0), 100.0, 101.0)])
    Q = dict(planos.DEF, pavimento="empedrado", geocelda="no")
    T = planos.terracerias([v], {}, Q)
    caja = T["pav"]["local"]["esp"]
    hb, hs = 1.0 + 0.20, 1.0 + 0.20 - caja  # sobre el terreno despalmado: bajo banquetas y bajo el arroyo
    area = 7.6 * hs + 2.4 * hb + 1.5 * hb ** 2
    assert T["filas"][0]["at"] == pytest.approx(area, abs=0.006) and T["filas"][0]["ac"] == 0.0
    assert v["relleno"] == pytest.approx(area * 40.0, abs=0.5) and v["corte"] == 0.0
    assert v["despalme"] == pytest.approx((10.0 + 2 * 1.5 * hb) * 40.0 * 0.20, abs=0.05)
    assert T["filas"][-1]["om"] == pytest.approx(-v["relleno"], abs=0.02) and T["tot"]["prestamo"] == pytest.approx(v["relleno"] / 0.90, abs=0.02)
