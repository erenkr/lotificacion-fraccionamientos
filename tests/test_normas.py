"""Normas por estado: carga y validacion de cada JSON y traduccion a los parametros del motor (pruebas rapidas)."""
import copy
import json
import os

import pytest

import normas

ESTADOS = normas.listar_estados()


def _P(**k):
    import motor
    import trazo_organico as T
    return T.merge(motor.DEF, k)


def test_hay_estados_base():
    for e in ("jalisco", "nayarit", "queretaro", "chihuahua"):
        assert e in ESTADOS


@pytest.mark.parametrize("estado", ESTADOS)
def test_carga_y_validacion(estado):
    N = normas.cargar(estado)
    assert normas.validar(N) == []
    assert N["clave"] == estado
    assert N["tipo_omision"] in N["tipos"]
    for o in N["ordenamientos"].values():
        assert o["url"].startswith("https://") and o["consulta"]


@pytest.mark.parametrize("estado", ESTADOS)
def test_todo_dato_trae_articulo_o_nota_sin_fuente(estado):
    N = normas.cargar(estado)

    def rec(x):
        if isinstance(x, dict):
            if set(("valor", "articulo", "fuente")) <= set(x):
                if x["valor"] is None:
                    assert normas.SIN_FUENTE in x["nota"]
                else:
                    assert x["articulo"] and x["fuente"] in N["ordenamientos"]
            for v in x.values():
                rec(v)
        elif isinstance(x, list):
            for v in x:
                rec(v)
    rec(N)


@pytest.mark.parametrize("estado", ESTADOS)
def test_aplicar_cada_tipo(estado):
    N = normas.cargar(estado)
    for tipo in N["tipos"]:
        R = normas.aplicar(_P(), estado, tipo)
        P, Z = R["P"], R["zona_motor"]
        assert P["estado"] == estado and P["tipo_fraccionamiento"] == tipo
        assert 0 < P["cesion_pct"] <= 30
        assert Z["sup"] >= 0 and Z["frente"] > 0 and 0 < Z["cos"] <= 1
        if estado != "jalisco":  # en Jalisco el programa no toca el lote tipo: solo lo observa
            assert P["lote"]["frente"] >= Z["frente"] - 1e-9
            assert P["lote"]["frente"] * P["lote"]["fondo"] >= Z["sup"] - 1e-9
        assert isinstance(R["sin_fuente"], list) and isinstance(R["advertencias"], list)
        json.dumps(P["_norma"])  # debe poder escribirse en resumen.json


def test_estado_o_tipo_inexistente():
    with pytest.raises(ValueError, match="Estados disponibles"):
        normas.cargar("atlantida")
    with pytest.raises(ValueError, match="Tipos validos"):
        normas.aplicar(_P(), "nayarit", "inexistente")


def test_clave_de_estado():
    assert normas.clave("Nuevo León") == "nuevo_leon"
    assert normas.clave(" Querétaro ") == "queretaro"


def test_validar_detecta_errores():
    N = normas.cargar("nayarit")
    M = copy.deepcopy(N)
    M["tipos"]["popular"]["cesion_pct"] = {"valor": 15.0, "articulo": None, "fuente": "LFAUN"}
    assert any("falta el articulo" in e for e in normas.validar(M))
    M = copy.deepcopy(N)
    M["tipos"]["popular"]["frente_min_m"] = {"valor": None, "articulo": None, "fuente": None}
    assert any("null" in e for e in normas.validar(M))
    M = copy.deepcopy(N)
    M["tipos"]["popular"]["base_cesion"]["valor"] = "inventada"
    assert any("base_cesion" in e for e in normas.validar(M))
    M = copy.deepcopy(N)
    del M["ordenamientos"]
    assert normas.validar(M)


def test_jalisco_no_cambia_los_parametros():
    import motor
    P0 = _P(zona="H4-U", lote={"frente": 6.0, "fondo": 20.0}, comercial_pct=4.0)
    R = normas.aplicar(P0, "jalisco", None, usuario={"zona": "H4-U"}, zonas=motor.ZONAS)
    P = R["P"]
    for k, v in P0.items():
        assert P[k] == v, k
    assert P["cesion_pct"] == 16.0 and P["zona"] == "H4-U"
    assert R["zona_motor"] == motor.ZONAS["H4-U"]
    assert not [a for a in R["advertencias"] if "difiere" in a]


def test_jalisco_json_coincide_con_la_tabla_del_motor():
    import motor
    N = normas.cargar("jalisco")
    assert set(N["tipos"]) == set(motor.ZONAS)
    for z, Z in motor.ZONAS.items():
        t = N["tipos"][z]
        assert t["cesion_pct"]["valor"] == motor.DEF["cesion_pct"] == 16.0 and t["base_cesion"]["valor"] == "bruta"
        assert t["lote_min_m2"]["valor"] == Z["sup"] and t["frente_min_m"]["valor"] == Z["frente"]
        assert t["densidad_max"]["valor"] == Z["dens"] and t["cos"]["valor"] == Z["cos"] and t["cus"]["valor"] == Z["cus"]
        assert t["restriccion_frontal_m"]["valor"] == Z["rf"] and t["restriccion_posterior_m"]["valor"] == Z["rp"]
        for j in ("colectora menor", "subcolectora", "local", "tranquilizada", "colectora"):
            assert t["vialidades"][j]["derecho_via_m"]["valor"] == motor.JERARQ[j]["dv"]


def test_nayarit_interes_social():
    P0 = _P(lote={"frente": 6.0, "fondo": 20.0})
    R = normas.aplicar(P0, "Nayarit", "interes_social", usuario={})
    P = R["P"]
    assert P["zona"] == "nayarit:interes_social"
    assert R["zona_motor"]["sup"] == 90.0 and R["zona_motor"]["frente"] == 6.0
    # 15 % del area neta (bruta menos vialidad): con la vialidad minima esperada de 19 % son 12.15 % de la bruta
    assert P["cesion_pct"] == pytest.approx(15.0 * (1 - P0["meta_vialidad"][0] / 100), abs=0.011)
    assert R["cesion"]["base"] == "neta_sin_vialidad"
    assert any("derecho de via" in s for s in R["sin_fuente"])
    assert any("habitantes_por_vivienda" in a for a in R["advertencias"])
    assert P0["zona"] == "H4-U" and "estado" not in P0  # no modifica el original
    # criterio conservador: el porcentaje se aplica al area bruta
    assert normas.aplicar(_P(cesion_base_modo="bruta"), "nayarit", "interes_social")["P"]["cesion_pct"] == 15.0
    # lo que el usuario fija a mano se respeta y se advierte
    R2 = normas.aplicar(_P(cesion_pct=8.0), "nayarit", "interes_social", usuario={"cesion_pct": 8.0})
    assert R2["P"]["cesion_pct"] == 8.0 and any("menor al objetivo" in a for a in R2["advertencias"])


def test_nayarit_popular_sube_el_lote_tipo():
    R = normas.aplicar(_P(lote={"frente": 6.0, "fondo": 15.0}), "nayarit", "popular")
    assert R["P"]["lote"]["frente"] == 7.0 and R["P"]["lote"]["fondo"] == 18.0
    assert R["zona_motor"]["sup"] == 126.0 and R["zona_motor"]["cos"] == 0.75


def test_nuevo_leon_cesion_vialidad_y_retorno():
    R = normas.aplicar(_P(), "nuevo_leon", None, usuario={})
    P = R["P"]
    assert P["lote"]["frente"] == 7.0 and P["lote"]["frente"] * P["lote"]["fondo"] >= 98.0
    assert P["local"]["arroyo"] + 2 * P["local"]["banqueta"] == pytest.approx(13.0) and P["local"]["banqueta"] == 2.5
    assert P["radio_retorno"] == 11.5 and P["retorno_largo_max"] == 150.0 and P["retorno_largo_ladera"] == 200.0
    # lo mayor entre 17 % del vendible y 22 m2 por vivienda
    a = P["lote"]["frente"] * P["lote"]["fondo"]
    assert P["cesion_pct"] == pytest.approx(max(17.0 * 0.65, 22.0 / a * 65.0), abs=0.011)
    # la seccion que fija el usuario se respeta y se advierte
    R2 = normas.aplicar(_P(), "nuevo_leon", None, usuario={"local": {"arroyo": 7.6, "banqueta": 1.2}})
    assert R2["P"]["local"]["arroyo"] == 7.6 and any("derecho de via minimo de 13.00" in a for a in R2["advertencias"])


def test_chihuahua_rangos_de_densidad():
    R = normas.aplicar(_P(), "chihuahua", None)
    assert R["tipo"] == "urbano_40_a_80_viv_ha" and R["P"]["cesion_pct"] == 12.0 and R["zona_motor"]["dens"] == 80
    assert R["zona_motor"]["sup"] == 120.0 and R["zona_motor"]["frente"] == 7.0
    R = normas.aplicar(_P(), "chihuahua", "urbano_mas_de_80_viv_ha")
    assert R["cesion"]["pct_norma"] is None and R["cesion"]["m2_por_vivienda"] == 20.0 and R["P"]["cesion_pct"] > 0


def test_queretaro_sin_lote_minimo_avisa():
    R = normas.aplicar(_P(lote={"frente": 6.0, "fondo": 15.0}), "queretaro", "popular")
    assert R["P"]["cesion_pct"] == 10.0
    assert any("superficie minima de lote" in s for s in R["sin_fuente"])
    assert any("no fija frente ni superficie minimos" in a for a in R["advertencias"])
    assert R["zona_motor"]["frente"] == 6.0


def test_verificar_cesion_y_observaciones():
    R = normas.aplicar(_P(), "nayarit", "interes_social")
    res = dict(bruta=100000.0, vialidad=22000.0, restriccion=0.0, habitacional=58000.0, comercial=4000.0, cesion=12150.0, verde_vial=300.0, ptar=500.0, lotes=400)
    v = normas.verificar_cesion(R, res)
    assert v["requerida_m2"] == pytest.approx(0.15 * 78000.0) and v["cumple"] is True and v["cumple_sin_verde_vial_ni_ptar"] is False
    obs = normas.observaciones(R, res, ["Local: seccion menor (Reglamento Estatal de Zonificacion de Jalisco, cuadro 46)."])
    assert "rige su propia norma" in obs[0]
    assert any(o.startswith("Norma aplicada: Nayarit") and "https://" in o for o in obs)
    assert any("sin fuente verificada" in o for o in obs)
    assert any("NO CUMPLE" in o for o in obs)
    json.dumps(normas.resumen(R, res))
    # Nuevo Leon: manda lo mayor entre el porcentaje del vendible y los m2 por vivienda
    R = normas.aplicar(_P(), "nuevo_leon")
    v = normas.verificar_cesion(R, dict(res, lotes=600))
    assert v["requerida_m2"] == pytest.approx(max(0.17 * 62000.0, 22.0 * 600))


def test_readme_de_normas_lista_cada_estado(raiz):
    txt = open(os.path.join(raiz, "normas", "README.md"), encoding="utf-8").read()
    for e in ESTADOS:
        assert normas.cargar(e)["estado"] in txt
