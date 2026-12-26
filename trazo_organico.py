#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trazo_organico.py - Biblioteca que usa motor.py: lectura del DXF (poligono, curvas de nivel, acceso), campo de terreno
y utilerias de trazo de vialidades. No se ejecuta sola; la lotificacion se corre con motor.py.
"""
import sys, json, math, argparse, heapq, os, re
import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import Polygon, LineString, Point, MultiLineString, MultiPoint
from shapely.ops import unary_union, polygonize, linemerge, substring
from shapely.prepared import prep
from shapely.strtree import STRtree
import ezdxf
from ezdxf import path as ezpath


def seccion(v):
    return (v["carriles"] * v["ancho_carril"] + 2 * v["banqueta"] + v["franjas_estac"] * v["ancho_estac"]
            + v["camellon"] + v["ciclovia"])


def merge(a, b):
    o = dict(a)
    for k, v in (b or {}).items():
        o[k] = merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return o


_union_geos = unary_union


def unary_union(gs):
    """Union tolerante: si GEOS truena por geometrias invalidas o casi coincidentes (TopologyException),
    se reintenta con las piezas validadas y, como ultimo recurso, llevadas a una rejilla de 0.1 mm."""
    try:
        return _union_geos(gs)
    except shapely.errors.GEOSException:
        gl = [gs] if hasattr(gs, "geom_type") else list(gs)
        gl = [shapely.make_valid(g) for g in gl if g is not None and not g.is_empty]
        try:
            return _union_geos(gl)
        except shapely.errors.GEOSException:
            return _union_geos([shapely.set_precision(g, 1e-4) for g in gl])


def polis(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [x for x in getattr(g, "geoms", []) for x in polis(x)]


def lineas(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "LineString":
        return [g]
    return [x for x in getattr(g, "geoms", []) for x in lineas(x)]


# ------------------------------------------------------------------ lectura DXF
def leer_dxf(ruta, P):
    if not os.path.isfile(ruta):
        sys.exit("ERROR: no existe el archivo '%s'." % ruta)
    try:
        doc = ezdxf.readfile(ruta)
    except (IOError, ezdxf.DXFError, UnicodeDecodeError, ValueError) as ex:
        sys.exit("ERROR: '%s' no se pudo leer como DXF (%s). Si el plano esta en DWG, guardelo desde AutoCAD como DXF (version 2010 o posterior)." % (ruta, str(ex)[:120]))
    ent, cotas, restr, afect = [], [], [], []
    marcas, omit = [], {}  # marcas de salida: [numero o None, (x, y), es_texto]
    pat_s = r"SALIDA|ACCES|ENTRADA"

    def num_salida(s_):
        m = re.search(r"(?:SALIDA|ACCESO?|ENTRADA)\D{0,3}(\d+)", s_.upper())
        return int(m.group(1)) if m else None

    for e in doc.modelspace():
        t, capa = e.dxftype(), e.dxf.layer.upper()
        if t in ("POINT", "CIRCLE", "INSERT") and re.search(pat_s, capa):
            c = e.dxf.location if t == "POINT" else (e.dxf.center if t == "CIRCLE" else e.dxf.insert)
            marcas.append([num_salida(capa) or (num_salida(e.dxf.name) if t == "INSERT" else None), (c.x, c.y), False])
            continue
        if t in ("TEXT", "MTEXT"):
            s_ = e.plain_text() if t == "MTEXT" else e.dxf.text
            if re.search(pat_s, capa) or num_salida(s_):
                c = e.dxf.insert
                marcas.append([num_salida(s_) or num_salida(capa), (c.x, c.y), True])
            else:
                omit[t] = omit.get(t, 0) + 1
            continue
        if t == "POINT" and abs(e.dxf.location.z) > 1e-9 and (not P["capa_cotas"] or re.search(P["capa_cotas"].upper(), capa)):
            cotas.append(dict(capa=capa, pts=[(e.dxf.location.x, e.dxf.location.y, e.dxf.location.z)], cerrada=False,
                              z=e.dxf.location.z, zvar=0.0))
            continue
        if t not in ("LWPOLYLINE", "POLYLINE", "SPLINE", "LINE", "ARC"):
            omit[t] = omit.get(t, 0) + 1
            continue
        try:
            p = ezpath.make_path(e)
            pts = [(v.x, v.y, v.z) for v in p.flattening(0.2)]
        except Exception:
            continue
        if len(pts) < 2:
            continue
        if P.get("capa_afectacion") and re.search(P["capa_afectacion"].upper(), capa):
            afect.append(LineString([q[:2] for q in pts]))
            continue
        if P["capa_restriccion"] and re.search(P["capa_restriccion"].upper(), capa):
            c2 = [q[:2] for q in pts]
            cerrado = bool(getattr(e, "closed", False) or getattr(e, "is_closed", False)) or (len(c2) > 3 and math.dist(c2[0], c2[-1]) < 1e-6)
            # cuerpo de agua dibujado por su ribera (cerrado): la franja se mide desde la orilla; eje de cauce (abierto): desde el centro
            g_ = Polygon(c2).buffer(0) if cerrado and len(c2) >= 4 else LineString(c2)
            restr.append(g_)
            continue
        cerr = bool(getattr(e, "closed", False) or getattr(e, "is_closed", False)) or \
            (len(pts) > 3 and math.dist(pts[0][:2], pts[-1][:2]) < 1e-6)
        z = np.array([q[2] for q in pts])
        ent.append(dict(capa=capa, pts=pts, cerrada=cerr, z=float(z.mean()), zvar=float(np.ptp(z))))
    pat_p = P["capa_poligono"].upper() if P["capa_poligono"] else "POLIG|LINDER|LIMITE|PREDIO|TERRENO|BOUND"
    cand = [e for e in ent if e["cerrada"] and len(e["pts"]) >= 4]
    if not cand:
        sys.exit("ERROR: el DXF no tiene ninguna polilinea cerrada para usar como poligono.")
    por_capa = [e for e in cand if re.search(pat_p, e["capa"])]
    # sin capa de poligono: una polilinea cerrada con elevacion es una curva de nivel, no el predio
    planas = [e for e in cand if abs(e["z"]) < 1e-9 and e["zvar"] < 1e-9 and not re.search("CURVA|NIVEL|CONTOUR|TOPO", e["capa"])]
    grupo = por_capa or planas
    if not grupo:
        sys.exit("ERROR: no se encontro el poligono del predio. Hay %d polilineas cerradas, pero todas tienen elevacion o estan en capas de curvas de nivel "
                 "y no se toman como predio. Dibuje el lindero como polilinea cerrada en una capa llamada POLIGONO (o LINDERO, LIMITE, PREDIO, TERRENO), "
                 "o indique la capa con el parametro capa_poligono." % len(cand))
    lim = max(grupo, key=lambda e: Polygon([q[:2] for q in e["pts"]]).area)
    crudo = Polygon([q[:2] for q in lim["pts"]])
    site = crudo.buffer(0)
    bx_ = crudo.bounds if not crudo.is_empty else (0, 0, 0, 0)
    if (not polis(site) or site.area < 1.0) and -180 <= bx_[0] and bx_[2] <= 180 and -90 <= bx_[1] and bx_[3] <= 90 and (bx_[2] - bx_[0]) > 0:
        sys.exit("ERROR: el dibujo parece estar en coordenadas geograficas (grados de longitud y latitud): el predio mide %.5f x %.5f unidades. "
                 "El programa trabaja en metros: exporte el levantamiento en coordenadas UTM (metros) y vuelva a guardar el DXF." % (bx_[2] - bx_[0], bx_[3] - bx_[1]))
    if not polis(site) or site.area < 1.0:
        sys.exit("ERROR: el poligono del predio (capa %s) no encierra superficie; revise que el lindero este cerrado y no sea una linea doblada sobre si misma." % lim["capa"])
    site = max(polis(site), key=lambda g: g.area)
    if not crudo.is_valid:
        print("  aviso: el lindero se cruza a si mismo; se uso la parte mayor (%.2f m2). Revise el poligono en el DXF." % site.area, file=sys.stderr)
    mnx_, mny_, mxx_, mxy_ = site.bounds
    if site.area > 2.5e7 or max(mxx_ - mnx_, mxy_ - mny_) > 2.0e4:
        sys.exit("ERROR: el predio mide %.0f m2 (%.0f x %.0f): el dibujo no esta en metros. Si esta en milimetros mediria %.2f ha: escale todo el dibujo por 0.001; "
                 "si esta en centimetros mediria %.2f ha: escale por 0.01 (orden ESCALA, punto base 0,0). Guarde de nuevo y vuelva a correr." % (
            site.area, mxx_ - mnx_, mxy_ - mny_, site.area / 1e6 / 1e4, site.area / 1e4 / 1e4))
    if site.area < 1000.0:
        print("  aviso: el predio mide solo %.2f m2; confirme que el DXF esta dibujado en metros." % site.area, file=sys.stderr)
    print("  poligono del predio: capa %s (%s), %.2f m2; %d polilineas cerradas mas no se usaron como predio (%d de ellas con elevacion)%s." % (
        lim["capa"], "reconocida por el nombre de la capa" if por_capa else "sin capa de poligono: se tomo la polilinea cerrada sin elevacion mas grande", site.area,
        len(cand) - 1, sum(1 for e in cand if e is not lim and (abs(e["z"]) > 1e-9 or e["zvar"] > 1e-9)),
        "" if por_capa else "; para evitar dudas ponga el lindero en una capa POLIGONO"), file=sys.stderr)
    if omit:
        print("  entidades del DXF que no se leyeron: %s." % ", ".join("%d %s" % (n, k) for k, n in sorted(omit.items())), file=sys.stderr)
    # salidas marcadas por el usuario: SALIDA 1 es el ingreso principal; el numero viene en la capa, en el bloque o en un texto junto a la marca
    for m in [m for m in marcas if m[2] and m[0]]:  # un texto numerado bautiza a la marca sin numero mas cercana
        cerca = [q for q in marcas if not q[2] and q[0] is None and math.dist(q[1], m[1]) <= P.get("salida_texto_radio", 25.0)]
        if cerca:
            min(cerca, key=lambda q: math.dist(q[1], m[1]))[0] = m[0]
            m[0] = -1
    salidas = {}
    for m in [m for m in marcas if m[0] != -1 and not (m[2] and m[0] is None and any(not q[2] for q in marcas))]:
        n = m[0] or next(k for k in range(1, 99) if k not in salidas and k not in [q[0] for q in marcas])
        if n in salidas:
            print("  aviso: SALIDA %d esta marcada mas de una vez; se usa la primera." % n, file=sys.stderr)
            continue
        salidas[n] = m[1]
    acc = None
    if salidas:
        n1 = min(salidas)
        acc = salidas[n1]
        print("  salidas marcadas en el DXF: %s; el ingreso principal es SALIDA %d." % (
            ", ".join("SALIDA %d (%.2f, %.2f)" % (k, v[0], v[1]) for k, v in sorted(salidas.items())), n1), file=sys.stderr)
    else:
        print("  el DXF no trae salidas marcadas (capa SALIDA 1 / SALIDA 2): el ingreso se toma del parametro acceso o del lado mas largo del predio.", file=sys.stderr)
    P["_salidas"] = salidas
    pat_c = P["capa_curvas"].upper() if P["capa_curvas"] else None
    curvas = []
    for e in ent:
        if e is lim:
            continue
        if pat_c and not re.search(pat_c, e["capa"]):
            continue
        if abs(e["z"]) < 1e-9 and e["zvar"] < 1e-9:
            continue  # sin elevacion: no sirve como curva
        curvas.append(e)
    P["_restr"] = restr
    P["_afect"] = afect
    if curvas or cotas:
        print("  topografia: %d curvas de nivel y %d puntos con cota." % (len(curvas), len(cotas)), file=sys.stderr)
    return site, curvas + cotas, acc, ent, lim


# ------------------------------------------------------------------ terreno y campo de direcciones
class Campo:
    def __init__(s, site, curvas, celda):
        minx, miny, maxx, maxy = site.buffer(4 * celda).bounds
        s.c, s.x0, s.y0 = celda, minx, miny
        xs = np.arange(minx, maxx + celda, celda)
        ys = np.arange(miny, maxy + celda, celda)
        s.X, s.Y = np.meshgrid(xs, ys)
        zona = site.buffer(max(60, 0.3 * math.sqrt(site.area)))
        P3 = []
        for e in curvas:
            if len(e["pts"]) == 1:  # cota puntual
                if zona.contains(Point(e["pts"][0][:2])):
                    P3.append(np.array(e["pts"], float))
                continue
            ln = LineString([q[:2] for q in e["pts"]])
            if not ln.intersects(zona):
                continue
            a = np.array(e["pts"])
            d = np.r_[0, np.cumsum(np.hypot(np.diff(a[:, 0]), np.diff(a[:, 1])))]
            if d[-1] <= 0:
                continue
            t = np.arange(0, d[-1], celda)
            P3.append(np.c_[np.interp(t, d, a[:, 0]), np.interp(t, d, a[:, 1]), np.interp(t, d, a[:, 2])])
        s.plano = len(P3) == 0
        if s.plano:
            s.Z = np.zeros_like(s.X)
        else:
            P3 = np.vstack(P3)
            _, iu = np.unique(np.round(P3[:, :2], 2), axis=0, return_index=True)
            P3 = P3[iu]
            try:
                Z = LinearNDInterpolator(P3[:, :2], P3[:, 2])(s.X, s.Y)
            except Exception:  # menos de 3 puntos o colineales
                Z = np.full(s.X.shape, np.nan)
            m = np.isnan(Z)
            if m.any():
                Z[m] = NearestNDInterpolator(P3[:, :2], P3[:, 2])(s.X[m], s.Y[m])
            s.Z = gaussian_filter(Z, max(1.5, 9.0 / celda))
        s.GY, s.GX = np.gradient(s.Z, celda)

    def _b(s, A, x, y):
        fx, fy = (x - s.x0) / s.c, (y - s.y0) / s.c
        ny, nx = A.shape
        fx, fy = min(max(fx, 0), nx - 1.001), min(max(fy, 0), ny - 1.001)
        ix, iy = int(fx), int(fy)
        tx, ty = fx - ix, fy - iy
        return (A[iy, ix] * (1 - tx) * (1 - ty) + A[iy, ix + 1] * tx * (1 - ty)
                + A[iy + 1, ix] * (1 - tx) * ty + A[iy + 1, ix + 1] * tx * ty)

    def z(s, x, y):
        return s._b(s.Z, x, y)

    def grad(s, x, y):
        return np.array([s._b(s.GX, x, y), s._b(s.GY, x, y)])

    def tensor(s, ang_base, organico, rng):
        pend = np.hypot(s.GX, s.GY)
        w = pend / (pend + 0.02)
        thc = np.arctan2(s.GX, -s.GY)  # direccion de la curva de nivel
        ruido = gaussian_filter(rng.standard_normal(s.Z.shape), 70.0 / s.c)
        ruido /= (np.abs(ruido).max() + 1e-12)
        thb = ang_base + math.radians(55) * organico * ruido
        sg = 14.0 / s.c
        s.A = gaussian_filter(w * np.cos(2 * thc) + (1 - w) * np.cos(2 * thb), sg)
        s.B = gaussian_filter(w * np.sin(2 * thc) + (1 - w) * np.sin(2 * thb), sg)

    def mayor(s, p, dprev=None):
        th = 0.5 * math.atan2(s._b(s.B, p[0], p[1]), s._b(s.A, p[0], p[1]))
        d = np.array([math.cos(th), math.sin(th)])
        return d if dprev is None or d @ dprev >= 0 else -d

    def menor_fn(s, smax):
        def f(p, dprev=None):
            M = s.mayor(p)
            m = np.array([-M[1], M[0]])
            gm = s.grad(p[0], p[1]) @ m
            if abs(gm) > smax:  # desviar en diagonal para no rebasar la pendiente maxima
                ca = smax / abs(gm)
                sa = math.sqrt(1 - ca * ca)
                c1, c2 = ca * m + sa * M, ca * m - sa * M
                if dprev is None:
                    m = c1
                else:
                    m = max((c1, c2, -c1, -c2), key=lambda v: v @ dprev)
            return m if dprev is None or m @ dprev >= 0 else -m
        return f


class Obst:
    def __init__(s):
        s.p, s.t, s.sep, s.tree = [], [], [], None

    def add(s, pts, sep):
        a = np.asarray(pts)
        t = np.gradient(a, axis=0)
        t /= (np.linalg.norm(t, axis=1, keepdims=True) + 1e-12)
        s.p += list(a); s.t += list(t); s.sep += [sep] * len(a)
        s.tree = cKDTree(np.array(s.p))
        s.smax = max(s.sep)

    def semilla_ok(s, q):
        if s.tree is None:
            return True
        return all(math.dist(q, s.p[i]) >= 0.9 * s.sep[i] for i in s.tree.query_ball_point(q, s.smax))

    def cerca(s, q, d):
        if s.tree is None:
            return False
        for i in s.tree.query_ball_point(q, 0.55 * s.smax):
            if math.dist(q, s.p[i]) < 0.55 * s.sep[i] and abs(d @ s.t[i]) > 0.8:
                return True
        return False


def trazar(seed, dirfn, dom, obst, h, rmin, dsep, maxpts=3000):
    lados = []
    d0 = dirfn(np.array(seed, float), None)
    for sg in (1, -1):
        p, d, pts = np.array(seed, float), d0 * sg, []
        for i in range(maxpts):
            d1 = dirfn(p, d)
            d2 = dirfn(p + 0.5 * h * d1, d1)
            ang = math.atan2(d[0] * d2[1] - d[1] * d2[0], d @ d2)
            ang = max(-h / rmin, min(h / rmin, ang))
            c, sn = math.cos(ang), math.sin(ang)
            d = np.array([c * d[0] - sn * d[1], sn * d[0] + c * d[1]])
            q = p + h * d
            if not dom.contains(Point(q)) or obst.cerca(q, d):
                break
            if i % 4 == 0 and i > 40:
                prop = (lados[0] if lados else []) + pts[:-40]
                if prop and np.min(np.linalg.norm(np.array(prop) - q, axis=1)) < 0.5 * dsep:
                    break
            pts.append(q); p = q
        lados.append(pts)
    return lados[1][::-1] + [np.array(seed, float)] + lados[0]


def red(dirfn, dom_g, obst, h, rmin, dsep, lmin, rng):
    dom = prep(dom_g)
    minx, miny, maxx, maxy = dom_g.bounds
    reserva = [(x, y) for x in np.arange(minx, maxx, dsep * 0.5) for y in np.arange(miny, maxy, dsep * 0.5)]
    rng.shuffle(reserva)
    cola, out = [], []
    while cola or reserva:
        sd = cola.pop(0) if cola else reserva.pop()
        if not dom.contains(Point(sd)) or not obst.semilla_ok(sd):
            continue
        ln = trazar(sd, dirfn, dom, obst, h, rmin, dsep)
        if len(ln) * h < lmin:
            continue
        out.append(LineString(ln))
        obst.add(ln, dsep)
        a = np.array(ln)
        paso = max(1, int(dsep / 2 / h))
        for i in range(0, len(a), paso):
            t = a[min(i + 1, len(a) - 1)] - a[max(i - 1, 0)]
            n = np.array([-t[1], t[0]]) / (np.linalg.norm(t) + 1e-12)
            cola += [tuple(a[i] + n * dsep), tuple(a[i] - n * dsep)]
    return out


# ------------------------------------------------------------------ colectora (espina)
def espina(campo, site, acceso, Rs, smax):
    dom = max(polis(site.buffer(-(Rs / 2 + 0.5))), key=lambda g: g.area, default=None)
    if dom is None:
        sys.exit("ERROR: el predio es demasiado angosto para la seccion de la colectora.")
    cs = max(2 * campo.c, math.sqrt(site.area) / 55)
    minx, miny, maxx, maxy = dom.bounds
    xs, ys = np.arange(minx, maxx + cs, cs), np.arange(miny, maxy + cs, cs)
    X, Y = np.meshgrid(xs, ys)
    ins = shapely.contains_xy(dom, X, Y)
    db = shapely.distance(site.exterior, shapely.points(X, Y))
    Zg = np.vectorize(campo.z)(X, Y)
    d2a = np.where(ins, np.hypot(X - acceso[0], Y - acceso[1]), np.nan)
    ini = np.unravel_index(np.nanargmin(d2a), X.shape)
    fin = np.unravel_index(np.nanargmax(d2a), X.shape)
    mov = [(i, j) for i in range(-2, 3) for j in range(-2, 3) if (i, j) != (0, 0) and math.gcd(i, j) == 1]
    amov = [math.atan2(i, j) for i, j in mov]
    ny, nx = X.shape
    # estado = (nodo, direccion de llegada): el giro cuesta, para que no haga zigzag a escala de celda
    dist = {(ini, -1): 0.0}; prev = {}; pq = [(0.0, ini, -1)]; meta = None
    while pq:
        dd, u, mu = heapq.heappop(pq)
        if u == fin:
            meta = (u, mu)
            break
        if dd > dist.get((u, mu), 1e18):
            continue
        for mv, (di, dj) in enumerate(mov):
            v = (u[0] + di, u[1] + dj)
            if not (0 <= v[0] < ny and 0 <= v[1] < nx) or not ins[v]:
                continue
            L = cs * math.hypot(di, dj)
            g = abs(Zg[v] - Zg[u]) / L
            c = L * (1 + 60 * max(0.0, g / smax - 0.75) ** 2 + 0.8 * math.exp(-db[v] / 35.0))
            if g > 1.15 * smax:
                c *= 25
            if mu >= 0:
                da = abs((amov[mv] - amov[mu] + math.pi) % (2 * math.pi) - math.pi)
                c += 22.0 * da * da
            if dd + c < dist.get((v, mv), 1e18):
                dist[(v, mv)] = dd + c; prev[(v, mv)] = (u, mu); heapq.heappush(pq, (dd + c, v, mv))
    if meta is None:
        sys.exit("ERROR: no se encontro ruta para la colectora.")
    cam = [meta]
    while cam[-1][0] != ini or cam[-1][1] != -1:
        cam.append(prev[cam[-1]])
    cam = [k[0] for k in cam]
    pts = [tuple(acceso)] + [(X[k], Y[k]) for k in cam[::-1]]
    ln = LineString(pts)
    n = max(4, int(ln.length / 4))
    a = np.array([ln.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)])
    sm = np.c_[gaussian_filter1d(a[:, 0], 4, mode="nearest"), gaussian_filter1d(a[:, 1], 4, mode="nearest")]
    sm[0], sm[-1] = a[0], a[-1]
    ln = LineString(sm).intersection(site.buffer(0.01))
    return max(lineas(ln), key=lambda g: g.length)


# ------------------------------------------------------------------ red vial: depuracion
def nk(c):
    return (round(c[0], 2), round(c[1], 2))


def depurar(todas, acceso, lmin_cola, lmax_cola, tipo_fn, anclas=()):
    """Limpia la red: quita lo desligado del acceso y las colas cortas. `anclas` son puntos del lindero (salidas ligadas) cuyo tramo no es cola aunque sea corto."""
    anc = {nk(c) for c in anclas}
    # el nodado deja a veces segmentos de longitud casi nula (dos lineas que se tocan con error de redondeo):
    # no son calles y, como frente de lotes, generan puntos repetidos que tumban el Voronoi
    edges = [e for e in lineas(unary_union(todas)) if e.length > 0.02 or nk(e.coords[0]) != nk(e.coords[-1])]
    a0 = nk(acceso)
    while True:
        edges = lineas(linemerge(MultiLineString(edges))) if len(edges) > 1 else edges
        # una linea cerrada o que pase por el acceso debe partirse ahi
        adj = {}
        for i, e in enumerate(edges):
            for c in (e.coords[0], e.coords[-1]):
                adj.setdefault(nk(c), []).append(i)
        if not adj:
            raise ValueError("la red vial quedo sin tramos dentro del predio")
        ini = min(adj, key=lambda k: math.dist(k, a0))
        vis, pend = set(), [ini]
        nodos = {ini}
        while pend:
            n = pend.pop()
            for i in adj[n]:
                if i in vis:
                    continue
                vis.add(i)
                for c in (edges[i].coords[0], edges[i].coords[-1]):
                    if nk(c) not in nodos:
                        nodos.add(nk(c)); pend.append(nk(c))
        cambio = len(vis) < len(edges)
        keep = []
        for i in sorted(vis):
            e = edges[i]
            ka, kb = nk(e.coords[0]), nk(e.coords[-1])
            cola = (len(adj[ka]) == 1 and ka != ini and ka not in anc) or (len(adj[kb]) == 1 and kb != ini and kb not in anc)
            if cola and ka != kb and (e.length < lmin_cola or tipo_fn(e) == "X"):
                cambio = True
                continue
            keep.append(e)
        edges = keep
        if not cambio:
            break
    out, finales = [], []
    for i, e in enumerate(edges):
        ka, kb = nk(e.coords[0]), nk(e.coords[-1])
        da, dbb = len(adj[ka]) == 1 and ka != ini and ka not in anc, len(adj[kb]) == 1 and kb != ini and kb not in anc
        if (da or dbb) and e.length > lmax_cola and tipo_fn(e) != "C":
            e = substring(e, e.length - lmax_cola, e.length) if da else substring(e, 0, lmax_cola)
        if da:
            finales.append(e.coords[0])
        if dbb:
            finales.append(e.coords[-1])
        out.append(e)
    return out, finales, ini


def pend_max(campo, ln, paso=10.0):
    n = max(1, int(ln.length / paso))
    z = [campo.z(*ln.interpolate(i * ln.length / n).coords[0]) for i in range(n + 1)]
    return max(abs(np.diff(z))) / (ln.length / n) * 100 if n >= 1 else 0.0


def radio_min(ln, paso=6.0):
    n = int(ln.length / paso)
    if n < 3:
        return 9999.0
    a = np.array([ln.interpolate(i * ln.length / n).coords[0] for i in range(n + 1)])
    r = 9999.0
    for i in range(1, n):
        A, B, C = a[i - 1], a[i], a[i + 1]
        cr = abs((B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0]))
        if cr > 1e-9:
            r = min(r, np.linalg.norm(B - A) * np.linalg.norm(C - B) * np.linalg.norm(C - A) / (2 * cr))
    return float(min(r, 9999.0))


# ------------------------------------------------------------------ lotes
def fusionar(pzs, amin):
    pzs = list(pzs)
    while True:
        pzs.sort(key=lambda g: g.area)
        hecho = False
        for i, p in enumerate(pzs):
            if p.area >= amin:
                break
            best, bl = None, 0.5
            for j, q in enumerate(pzs):
                if j != i and p.distance(q) < 0.01:
                    l = p.boundary.intersection(q.boundary).length
                    if l > bl:
                        best, bl = j, l
            if best is not None:
                u = pzs[best].union(p).buffer(0)
                if u.geom_type == "Polygon":
                    pzs[best] = u; del pzs[i]; hecho = True
                    break
        if not hecho:
            return pzs
