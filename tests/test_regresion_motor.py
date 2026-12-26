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


def test_once_laminas_sin_encimados(salida, raiz, dxf_ejemplo, tmp_path, capsys):
    import revisar_laminas
    r = revisar_laminas.revisar([os.path.join(salida, "EJEMPLO_estado.pkl"), "--out", str(tmp_path), "--dxf", dxf_ejemplo,
                                 "--params", os.path.join(raiz, "ejemplos", "parametros_planos.json")])
    capsys.readouterr()
    assert len(r) == 11
    assert [t for _clave, _n, mal in r for t in mal] == []
