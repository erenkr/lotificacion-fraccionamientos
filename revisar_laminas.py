#!/usr/bin/env python3
"""Revisa la composicion del juego de planos: genera los planos y comprueba, lamina por lamina, que
  - ningun bloque (planta, cuadros, notas, detalles, croquis y simbologia, pie de plano) se encime con otro ni con algo dibujado,
  - todo quede dentro del marco y el marco dentro de la hoja,
  - el dibujo original salga de fondo (si se dio --dxf) y no rebase la ventana de la planta,
  - la escala sea normalizada, la hoja un formato previsto y la numeracion "n de N" corrida,
  - el texto mas chico impreso no baje del minimo (2 mm), y
  - el DXF pase la auditoria de ezdxf, con sus textos en un solo estilo y en metros.
Uso: python3 revisar_laminas.py salida/PROYECTO_estado.pkl --out planos [--dxf predio.dxf] [--params parametros.json]
Termina con codigo 1 si encuentra algun defecto; los textos chicos solo se avisan."""
import os
import sys

import planos


def revisar_lamina(pl, base=None, con_fondo=False):
    """Defectos y avisos de una lamina ya emitida. Devuelve (lista de defectos, lista de avisos)."""
    mal, avisos = list(pl.traslapes()), list(pl.avisos)
    if pl.marco is None or pl.hoja is None:
        return mal + ["%s: lamina sin componer" % pl.clave], avisos
    m, h = pl.marco, pl.hoja
    if not (h[0] < m[0] and h[1] < m[1] and m[2] < h[2] and m[3] < h[3]):
        mal.append("%s: el marco no queda dentro de la hoja" % pl.clave)
    u = pl.escala / 1000.0
    ancho, alto = (h[2] - h[0]) / u, (h[3] - h[1]) / u
    if abs(ancho - pl.formato[0]) > 0.5 or abs(alto - pl.formato[1]) > 0.5:
        mal.append("%s: la hoja mide %.0f x %.0f mm y el formato dice %.0f x %.0f" % (pl.clave, ancho, alto, pl.formato[0], pl.formato[1]))
    if pl.escala not in planos.ESCALAS + planos.ESCALAS_EXTRA:
        mal.append("%s: escala 1:%s no normalizada" % (pl.clave, pl.escala))
    if pl.formato not in planos.FORMATOS:
        avisos.append("%s: hoja fuera de los formatos normales (%d x %d cm)" % (pl.clave, pl.formato[0] / 10, pl.formato[1] / 10))
    if con_fondo and not pl._fondo:
        mal.append("%s: falta el dibujo original de fondo" % pl.clave)
    pie = [c for c in pl.cajas if c["tipo"] == "pie"]
    if pl._pie:
        if len(pie) != 1:
            mal.append("%s: debe llevar un pie de plano y lleva %d" % (pl.clave, len(pie)))
        else:  # el pie va abajo a la derecha, pegado al marco
            b = pie[0]["box"]
            if abs(b[2] - (m[2] - planos.ORILLA * u)) > 0.01 or abs(b[1] - (m[1] + planos.ORILLA * u)) > 0.01:
                mal.append("%s: el pie de plano no esta en la esquina de abajo a la derecha" % pl.clave)
            txt = [pl.T[j][0] for j in pie[0]["iT"]]
            for campo in ("FRACCIONAMIENTO:", "UBICACION:", "PROPIETARIO:", "CONTENIDO:", "CLAVE:", "ESCALA:", "FECHA:", "LAMINA:", "ACOTACIONES:", "FIRMA:"):
                if campo not in txt:
                    mal.append("%s: al pie de plano le falta el campo %s" % (pl.clave, campo))
            if "%d DE %d" % pl.lamina not in txt or "1:%s" % format(pl.escala, ",d") not in txt:
                mal.append("%s: el pie no dice su numero de lamina o su escala" % pl.clave)
    tm = pl.texto_minimo()
    if tm < planos.TEXTO_MIN - 0.005:
        avisos.append("%s: texto mas chico de %.2f mm impreso" % (pl.clave, tm))
    if base and os.path.exists(base + ".dxf"):
        import ezdxf
        doc = ezdxf.readfile(base + ".dxf")
        msp = doc.modelspace()
        ne = len(doc.audit().errors)
        if ne:
            mal.append("%s: la auditoria del DXF marca %d errores" % (pl.clave, ne))
        if doc.units != 6:
            mal.append("%s: el DXF no esta en metros" % pl.clave)
        est = {e.dxf.style for e in msp.query("TEXT")}
        if est - {planos.ESTILO_TEXTO}:
            mal.append("%s: textos con estilos distintos de %s: %s" % (pl.clave, planos.ESTILO_TEXTO, sorted(est)))
        cero = sum(1 for e in msp.query("LWPOLYLINE") if len(e) < 2 or (len(set((round(p[0], 4), round(p[1], 4)) for p in e.get_points("xy"))) < 2))
        if cero:
            mal.append("%s: %d polilineas de longitud cero" % (pl.clave, cero))
        vistos, dup = set(), 0
        for e in msp.query("LWPOLYLINE"):
            k = (e.dxf.layer, e.closed, tuple((round(p[0], 4), round(p[1], 4)) for p in e.get_points("xy")))
            dup += k in vistos
            vistos.add(k)
        if dup:
            mal.append("%s: %d polilineas duplicadas" % (pl.clave, dup))
        if con_fondo and not msp.query('INSERT[name=="ORIGINAL"]'):
            mal.append("%s: el DXF no lleva el bloque ORIGINAL de fondo" % pl.clave)
        if msp.query("WIPEOUT"):
            mal.append("%s: el DXF lleva mascaras (WIPEOUT), que dependen del visor" % pl.clave)
    for ext in (".png", ".pdf"):
        if base and not (os.path.exists(base + ext) and os.path.getsize(base + ext) > 0):
            mal.append("%s: falta %s" % (pl.clave, os.path.basename(base + ext)))
    return mal, avisos


def revisar(argv):
    """Corre planos.main con esos argumentos y devuelve [(clave, bloques revisados, defectos, avisos, lamina)] en el orden del juego."""
    juegos = []
    emitir = planos.Juego.emitir

    def emitir_y_guardar(self):
        r = emitir(self)
        juegos.append(self)
        return r

    viejo = sys.argv
    planos.Juego.emitir = emitir_y_guardar
    try:
        sys.argv = ["planos.py"] + list(argv)
        planos.main()
    finally:
        planos.Juego.emitir = emitir
        sys.argv = viejo
    con_fondo = "--dxf" in argv
    res = []
    for j in juegos:
        N = len(j.planos)
        for n, (pl, base) in enumerate(j.planos):
            mal, avisos = revisar_lamina(pl, base, con_fondo)
            if pl.lamina != (n + 1, N):
                mal.append("%s: numeracion de lamina %s y le toca %d de %d" % (pl.clave, pl.lamina, n + 1, N))
            res.append((pl.clave, sum(1 for c in pl.cajas if c["tipo"] in ("tabla", "notas", "detalle", "lamina", "pie")), mal, avisos, pl))
        for nombre in ("_planos.pdf", "_indice_planos.csv"):
            if not os.path.exists(j.base + nombre):
                res[-1][2].append("falta %s" % os.path.basename(j.base + nombre))
        if j.planos and not any(c["nombre"] == "INDICE DE PLANOS" for c in j.planos[0][0].cajas):
            res[0][2].append("%s: la primera lamina no lleva el indice de planos" % j.planos[0][0].clave)
    return res


if __name__ == "__main__":
    r = revisar(sys.argv[1:])
    malos = 0
    for clave, n, mal, avisos, pl in r:
        print("%-8s lamina %2d de %2d   hoja %3d x %2d cm   escala 1:%-5s texto minimo %.2f mm   bloques: %2d   defectos: %d" % (
            clave, pl.lamina[0], pl.lamina[1], pl.formato[0] / 10, pl.formato[1] / 10, format(pl.escala, ",d"), pl.texto_minimo(), n, len(mal)), file=sys.stderr)
        for t in mal:
            print("   DEFECTO: " + t, file=sys.stderr)
        for t in avisos:
            print("   aviso: " + t, file=sys.stderr)
        malos += len(mal)
    print("LAMINAS: %d   DEFECTOS: %d" % (len(r), malos), file=sys.stderr)
    sys.exit(1 if malos else 0)
