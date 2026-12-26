#!/usr/bin/env python3
"""Revisa la composicion de las laminas: genera los planos y comprueba, lamina por lamina, que ningun cuadro, nota
ni pie de plano se encime con otra caja o con algo dibujado, y que todo quede dentro del marco.
Uso: python3 revisar_laminas.py salida/PROYECTO_estado.pkl --out planos [--dxf predio.dxf] [--params parametros.json]
Termina con codigo 1 si encuentra algun encimado."""
import sys

import planos


def revisar(argv):
    """Corre planos.main con esos argumentos y devuelve [(clave, cajas revisadas, lista de encimados)]."""
    res = []
    guardar = planos.Plano.guardar

    def guardar_y_revisar(self, base):
        guardar(self, base)
        res.append((self.clave, sum(1 for c in self.cajas if c["tipo"] in ("tabla", "notas", "pie")), self.traslapes()))

    viejo = sys.argv
    planos.Plano.guardar = guardar_y_revisar
    try:
        sys.argv = ["planos.py"] + list(argv)
        planos.main()
    finally:
        planos.Plano.guardar = guardar
        sys.argv = viejo
    return res


if __name__ == "__main__":
    r = revisar(sys.argv[1:])
    malos = 0
    for clave, n, mal in r:
        print("%-8s cajas revisadas: %2d   encimados: %d" % (clave, n, len(mal)), file=sys.stderr)
        for t in mal:
            print("   " + t, file=sys.stderr)
        malos += len(mal)
    print("LAMINAS: %d   ENCIMADOS: %d" % (len(r), malos), file=sys.stderr)
    sys.exit(1 if malos else 0)
