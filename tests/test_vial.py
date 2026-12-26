"""Rasantes, terracerias y pavimento: utilerias de planos.py que no necesitan correr el motor."""
import math

import pytest

import planos


def test_estaciones_en_cadenamientos_cerrados():
    v = dict(long=52.58, cad0=0.0, cad_inv=False)
    assert planos.estaciones(v) == [0.0, 20.0, 40.0, 52.58]
    v = dict(long=50.0, cad0=52.58, cad_inv=False)  # 0+060 y 0+080; 0+100 cae a menos de 3 m del cruce y se toma en el cruce
    assert planos.estaciones(v) == pytest.approx([0.0, 7.42, 27.42, 50.0])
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


def test_cruces_reportan_empates_y_quiebres_de_la_rasante_calculada():
    from shapely.geometry import LineString
    av = dict(id="V01", tipo="C", long=60.0, R=13.0, arroyo=10.6, geom=LineString([(0, 0), (0, 60)]), perfil=[((0, y), 0.0, 100.0 + 0.02 * y) for y in range(0, 61, 5)])
    sube = dict(id="V02", tipo="L", long=60.0, R=10.0, arroyo=7.6, geom=LineString([(0, 0), (60, 0)]), perfil=[((x, 0), 0.0, 100.0 + 0.01 * x) for x in range(0, 61, 5)],
                emp=[dict(fin=False, tipo="sube", A=3.0)])
    baja = dict(id="V03", tipo="L", long=60.0, R=10.0, arroyo=7.6, geom=LineString([(0, 0), (-60, 0)]), perfil=[((-x, 0), 0.0, 100.0 - 0.02 * x) for x in range(0, 61, 5)],
                emp=[dict(fin=False, tipo="curva", A=1.0, L=20.0, K=20.0, K_min=6.0, cv="columpio", ok=True)])
    r = {q["a"]: q for q in planos.transiciones([av, sube, baja], {}, dict(planos.DEF))}
    assert r["V02"]["resuelto"] is False and r["V02"]["A"] == pytest.approx(3.0) and r["V02"]["esc"] == pytest.approx(0.03 * 5.3)
    assert r["V03"]["resuelto"] is True and "curva en columpio" in r["V03"]["detalle"]
    assert planos.cota_ras(sube, 12.5) == pytest.approx(100.125)  # la cota de cualquier estacion sale del perfil calculado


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
