"""Configuracion comun de las pruebas: deja la carpeta del repositorio en la ruta de importacion."""
import os
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)


@pytest.fixture(scope="session")
def raiz():
    return RAIZ


@pytest.fixture(scope="session")
def dxf_ejemplo():
    return os.path.join(RAIZ, "ejemplos", "predio_ejemplo.dxf")
