"""Regresion del motor completo sobre el predio de ejemplo (lenta: corre la lotificacion y los planos).
Se corre con: pytest -m slow"""
import json
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def salida(raiz, dxf_ejemplo, tmp_path_factory):
    out = str(tmp_path_factory.mktemp("lot"))
    r = subprocess.run([sys.executable, os.path.join(raiz, "motor.py"), dxf_ejemplo, "--params", os.path.join(raiz, "ejemplos", "parametros_lotificacion.json"), "--out", out],
                       capture_output=True, text=True, cwd=raiz)
    assert r.returncode == 0, r.stderr[-2000:]
    return out


def test_cesion_del_16_por_ciento(salida):
    res = json.load(open(os.path.join(salida, "EJEMPLO_resumen.json"), encoding="utf-8"))
    assert res["pct"]["cesion"] == pytest.approx(16.00, abs=0.02)
    assert res["lotes"] > 0


def test_laminas_sin_encimados(salida, raiz, dxf_ejemplo, tmp_path, capsys):
    import revisar_laminas
    r = revisar_laminas.revisar([os.path.join(salida, "EJEMPLO_estado.pkl"), "--out", str(tmp_path), "--dxf", dxf_ejemplo,
                                 "--params", os.path.join(raiz, "ejemplos", "parametros_planos.json")])
    capsys.readouterr()
    assert len(r) == len(planos_orden()) == 12  # once planos; el de rasantes va en dos laminas (planta y perfiles)
    assert [t for _clave, _n, mal, _avisos, _pl in r for t in mal] == []  # sin encimados, todo en el marco, fondo presente, DXF limpio
    assert [pl.lamina for *_x, pl in r] == [(n + 1, 12) for n in range(12)]  # numeracion corrida del juego
    assert [clave for clave, *_x in r] == planos_orden()
    assert all(pl.escala in (500, 750, 1000, 1250, 1500, 2000) and pl.formato[1] in (600.0, 900.0) for *_x, pl in r)
    assert all(pl.texto_minimo() >= 2.0 - 1e-6 for *_x, pl in r)
    for nombre in ("EJEMPLO_planos.pdf", "EJEMPLO_indice_planos.csv"):
        assert os.path.getsize(os.path.join(str(tmp_path), nombre)) > 0


def planos_orden():
    import planos
    return list(planos.ORDEN_JUEGO)
