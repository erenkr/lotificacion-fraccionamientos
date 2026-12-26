#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trazo_organico.py - Trazo organico de vialidades y lotificacion sobre curvas de nivel.
Entrada: DXF con poligono (polilinea cerrada) y curvas de nivel (polilineas con elevacion).
Salida: DXF por capas, PNG de vista previa, XLSX con cuadro de areas, JSON de resumen.
Uso: python3 trazo_organico.py predio.dxf --params params.json --out salida --variantes 4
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

# NOM-004-SEDATU-2023 (DOF 12/04/2024), tablas 5, 6, 7, 68 y 72
NOM = {
    "principal":  dict(carril=(2.70, 3.00), banqueta=4.00, pend=6.0,  dv=(30, 50), vel=50, radio=75),
    "secundaria": dict(carril=(2.50, 3.00), banqueta=3.30, pend=8.0,  dv=(20, 30), vel=30, radio=24),
    "terciaria":  dict(carril=(2.50, 3.00), banqueta=2.50, pend=15.0, dv=(6, 15),  vel=30, radio=24),
}
DEF = {
    "colectora": {"tipo": "secundaria", "carriles": 2, "ancho_carril": 3.0, "banqueta": 3.3,
                  "franjas_estac": 2, "ancho_estac": 2.5, "camellon": 4.0, "ciclovia": 0.0},
    "local": {"tipo": "terciaria", "carriles": 2, "ancho_carril": 3.0, "banqueta": 2.5,
              "franjas_estac": 0, "ancho_estac": 2.4, "camellon": 0.0, "ciclovia": 0.0},
    "lote": {"frente": 10.0, "fondo": 25.0, "frente_min": 8.0, "area_min": 160.0},
    "manzana_largo": 160.0, "radio_esquina": 4.0, "radio_retorno": 10.5, "retorno_largo_max": 150.0,
    "pend_max_local": 12.0, "organico": 0.6, "semilla": 1, "acceso": None, "lotes_en_colectora": True,
    "capa_poligono": None, "capa_curvas": None, "capa_cotas": None, "celda": None, "fondo_max_factor": 1.35,
    "capa_restriccion": "ARROYO|CAUCE|RESTRIC|SERVID", "franja_restriccion": 5.0, "lotes_en_ligas": True,
}


def seccion(v):
    return (v["carriles"] * v["ancho_carril"] + 2 * v["banqueta"] + v["franjas_estac"] * v["ancho_estac"]
            + v["camellon"] + v["ciclovia"])


def merge(a, b):
    o = dict(a)
    for k, v in (b or {}).items():
        o[k] = merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return o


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
    doc = ezdxf.readfile(ruta)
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
    site = Polygon([q[:2] for q in lim["pts"]]).buffer(0)
    site = max(polis(site), key=lambda g: g.area)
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


def depurar(todas, acceso, lmin_cola, lmax_cola, tipo_fn):
    edges = lineas(unary_union(todas))
    a0 = nk(acceso)
    while True:
        edges = lineas(linemerge(MultiLineString(edges))) if len(edges) > 1 else edges
        # una linea cerrada o que pase por el acceso debe partirse ahi
        adj = {}
        for i, e in enumerate(edges):
            for c in (e.coords[0], e.coords[-1]):
                adj.setdefault(nk(c), []).append(i)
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
            cola = (len(adj[ka]) == 1 and ka != ini) or (len(adj[kb]) == 1 and kb != ini)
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
        da, dbb = len(adj[ka]) == 1 and ka != ini, len(adj[kb]) == 1 and kb != ini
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


def lotificar(frentes, manz, L, ffac=1.35, alcance_extra=1.0):
    """frentes: lista de (linea, R). manz: union de manzanas."""
    pts, ids = [], []
    for k, (e, R) in enumerate(frentes):
        n = max(2, int(e.length / 2.0))
        for i in range(n):
            pts.append(e.interpolate((i + 0.5) * e.length / n).coords[0]); ids.append(k)
    cells = polis(shapely.voronoi_polygons(MultiPoint(pts), extend_to=manz.envelope.buffer(50)))
    tr = STRtree(cells)
    grupos = {}
    for p, k in zip(pts, ids):
        hit = tr.query(Point(p), predicate="intersects")
        if len(hit):
            grupos.setdefault(k, []).append(cells[int(hit[0])])
    fmax = L["fondo"] * ffac
    lotes, amin = [], L["area_min"]
    for k, cs in grupos.items():
        e, R = frentes[k]
        banda = unary_union(cs).intersection(manz).intersection(e.buffer(R / 2 + fmax))
        frente_zona = e.buffer(R / 2 + 0.6, cap_style="flat")
        n = max(1, round(e.length / L["frente"]))
        cut = []
        al = R / 2 + fmax + alcance_extra
        for i in range(n + 1):
            s_ = i * e.length / n
            p = np.array(e.interpolate(s_).coords[0])
            t = np.array(e.interpolate(min(s_ + 0.5, e.length)).coords[0]) - np.array(e.interpolate(max(s_ - 0.5, 0)).coords[0])
            nn = np.array([-t[1], t[0]]) / (np.linalg.norm(t) + 1e-12)
            cut.append(LineString([p - nn * al, p + nn * al]))
        for b in polis(banda):
            if b.area < 1.0:
                continue
            pzs = [q for q in polygonize(unary_union([b.boundary] + cut)) if b.buffer(0.01).contains(q.representative_point())]
            for q in fusionar(pzs, amin):
                if q.interiors and sum(Polygon(r).area for r in q.interiors) < 2.0:
                    q = Polygon(q.exterior)
                fr = q.boundary.intersection(frente_zona).length
                if q.area >= amin and fr >= L["frente_min"]:
                    lotes.append(dict(geom=q, frente=fr, via=k))
    return lotes


# ------------------------------------------------------------------ proceso principal
def generar(site, curvas, acceso, P, semilla):
    rng = np.random.default_rng(semilla)
    L, VC, VL = P["lote"], P["colectora"], P["local"]
    Rs, Rl = seccion(VC), seccion(VL)
    celda = P["celda"] or float(min(6.0, max(1.5, math.sqrt(site.area) / 160)))
    campo = Campo(site, curvas, celda)
    if acceso is None:
        c = list(site.exterior.coords)
        i = max(range(len(c) - 1), key=lambda i: math.dist(c[i], c[i + 1]))
        acceso = ((c[i][0] + c[i + 1][0]) / 2, (c[i][1] + c[i + 1][1]) / 2)
    acceso = site.exterior.interpolate(site.exterior.project(Point(acceso))).coords[0]
    esp = espina(campo, site, acceso, Rs, NOM[VC["tipo"]]["pend"] / 100)
    ce = np.array(esp.coords)
    cuerda = ce[-1] - ce[0]
    campo.tensor(math.atan2(cuerda[1], cuerda[0]) + math.pi / 2, P["organico"], rng)
    h = 3.0
    margen = P["radio_retorno"] + 1.0
    dom = site.buffer(-margen)
    dsep = 2 * L["fondo"] + Rl
    n = max(3, int(esp.length / h))
    esp_pts = [esp.interpolate(i * esp.length / n).coords[0] for i in range(n + 1)]
    ob = Obst(); ob.add(esp_pts, L["fondo"] + (Rs + Rl) / 2)
    rmin_l = NOM[VL["tipo"]]["radio"]
    may = red(campo.mayor, dom, ob, h, rmin_l, dsep, 2.5 * L["frente"] + margen, rng)
    ob2 = Obst(); ob2.add(esp_pts, P["manzana_largo"] * 0.6)
    smax_l = min(P["pend_max_local"], NOM[VL["tipo"]]["pend"]) / 100
    con = red(campo.menor_fn(smax_l), dom, ob2, h, rmin_l, P["manzana_largo"], dsep * 0.9, rng)
    def tipo_fn(e):
        m = e.interpolate(0.5, normalized=True)
        if esp.distance(m) < 0.05:
            return "C"
        dm = min((g.distance(m) for g in may), default=1e9)
        dc = min((g.distance(m) for g in con), default=1e9)
        return "L" if dm <= dc else "X"

    lmin_cola = max(20.0, 2 * L["frente"])
    fmen = campo.menor_fn(smax_l)
    for _ in range(4):  # ligar calles que quedaron sin conexion a la red
        edges, finales, ini = depurar([esp] + may + con, acceso, lmin_cola, P["retorno_largo_max"], tipo_fn)
        U = unary_union(edges)
        sueltas = [g for g in may if g.length > 35 and U.distance(g.interpolate(0.5, normalized=True)) > 1.0]
        if not sueltas:
            break
        for g in sueltas:
            ln = trazar(g.interpolate(0.5, normalized=True).coords[0], fmen, prep(dom), Obst(), h, rmin_l, 1e9)
            if len(ln) > 3:
                con.append(LineString(ln))
    vias = []
    for e in edges:
        tipo = tipo_fn(e)
        V = VC if tipo == "C" else VL
        R = Rs if tipo == "C" else Rl
        vias.append(dict(geom=e, tipo=tipo, R=R, arroyo=R - 2 * V["banqueta"], clase=V["tipo"],
                         long=e.length, pend=pend_max(campo, e), radio=radio_min(e)))
    rr = P["radio_retorno"]
    bulbos = [Point(c).buffer(rr, 32) for c in finales]
    vial = unary_union([v["geom"].buffer(v["R"] / 2) for v in vias] + bulbos).intersection(site)
    re_ = P["radio_esquina"]
    lejos = vial.buffer(2.2 * re_)
    manzanas = []
    for b in polis(site.difference(vial)):
        b2 = unary_union([b.buffer(-re_).buffer(re_, 16), b.difference(lejos)]).buffer(0)
        manzanas += [g for g in polis(b2) if g.area >= L["area_min"]]
    manz = unary_union(manzanas)
    vial = site.difference(manz)
    arroyo = unary_union([v["geom"].buffer(v["arroyo"] / 2) for v in vias]
                         + [Point(c).buffer(rr - VL["banqueta"], 32) for c in finales]).intersection(site)
    frentes = [(v["geom"], v["R"]) for v in vias if v["tipo"] == "L" or (v["tipo"] == "X" and P["lotes_en_ligas"])
               or (v["tipo"] == "C" and P["lotes_en_colectora"])]
    lotes = lotificar(frentes, manz, L, P["fondo_max_factor"]) if frentes and not manz.is_empty else []
    zr = unary_union(P.get("_restr") or []).buffer(P["franja_restriccion"]).intersection(site) if P.get("_restr") else None
    n_rec = 0
    if zr is not None and not zr.is_empty:  # los lotes no invaden la franja de restriccion
        vb = vial.buffer(0.6)
        buenos = []
        for l in lotes:
            if l["geom"].intersects(zr):
                n_rec += 1
                g = max(polis(l["geom"].difference(zr)), key=lambda q: q.area, default=None)
                if g is None:
                    continue
                fr = g.boundary.intersection(vb).length
                if g.area < L["area_min"] or fr < L["frente_min"]:
                    continue
                l["geom"], l["frente"] = g, min(fr, l["frente"])
            buenos.append(l)
        lotes = buenos
    tm = STRtree(manzanas) if manzanas else None
    for l in lotes:
        rp = l["geom"].representative_point()
        hit = tm.query(rp, predicate="intersects")
        l["mz"] = int(hit[0]) + 1 if len(hit) else 0
        g = campo.grad(rp.x, rp.y)
        l["pend"] = float(np.hypot(*g) * 100); l["cota"] = float(campo.z(rp.x, rp.y)); l["area"] = l["geom"].area
    lotes.sort(key=lambda l: (l["mz"], round(l["geom"].centroid.y, 0), l["geom"].centroid.x))
    cnt = {}
    for l in lotes:
        cnt[l["mz"]] = cnt.get(l["mz"], 0) + 1
        l["num"] = "M%02d-L%02d" % (l["mz"], cnt[l["mz"]])
    verde = manz.difference(unary_union([l["geom"].buffer(0.01) for l in lotes])) if lotes else manz
    verde = [g for g in polis(verde.buffer(-0.05).buffer(0.05)) if g.area > 5]
    # observaciones contra norma
    obs = []
    for nom, V, R in (("Colectora", VC, Rs), ("Local", VL, Rl)):
        N = NOM[V["tipo"]]
        if not N["carril"][0] <= V["ancho_carril"] <= N["carril"][1]:
            obs.append("%s: carril de %.2f m fuera del rango %.2f-%.2f m (via %s)." % (nom, V["ancho_carril"], *N["carril"], V["tipo"]))
        if V["banqueta"] < N["banqueta"]:
            obs.append("%s: banqueta de %.2f m menor al minimo de %.2f m (via %s)." % (nom, V["banqueta"], N["banqueta"], V["tipo"]))
        if not N["dv"][0] <= R <= N["dv"][1]:
            obs.append("%s: seccion total de %.2f m fuera del derecho de via %d-%d m (via %s)." % (nom, R, *N["dv"], V["tipo"]))
    for i, v in enumerate(vias):
        N = NOM[v["clase"]]
        v["id"] = "V%02d" % (i + 1)
        if v["pend"] > N["pend"] + 0.05:
            obs.append("%s (%s): pendiente maxima %.1f %% rebasa %.0f %%." % (v["id"], v["clase"], v["pend"], N["pend"]))
        if v["radio"] < N["radio"] - 0.5:
            obs.append("%s (%s): radio minimo %.0f m menor a %d m (%d km/h)." % (v["id"], v["clase"], v["radio"], N["radio"], N["vel"]))
    agudos = 0
    nod = {}
    for v in vias:
        e = v["geom"]
        for c, s_ in ((e.coords[0], min(8.0, e.length)), (e.coords[-1], max(e.length - 8.0, 0))):
            q = e.interpolate(s_).coords[0]
            nod.setdefault(nk(c), []).append(math.atan2(q[1] - c[1], q[0] - c[0]))
    for k, an in nod.items():
        if len(an) >= 3:
            an = sorted(an)
            if min((b - a) % (2 * math.pi) for a, b in zip(an, an[1:] + an[:1])) < math.radians(60):
                agudos += 1
    if agudos:
        obs.append("%d interseccion(es) con angulo menor a 60 grados: requieren diseno especifico." % agudos)
    if zr is not None and not zr.is_empty:
        cr = [v["id"] for v in vias if any(v["geom"].intersects(r) for r in P["_restr"])]
        obs.append("Franja de restriccion de %.1f m por lado: %d lotes recortados o eliminados; vialidades que la cruzan: %s (requieren obra de cruce)." % (
            P["franja_restriccion"], n_rec, ", ".join(cr) or "ninguna"))
    if campo.plano:
        obs.append("El DXF no trae curvas ni cotas con elevacion: se trazo como terreno plano.")
    a_lot = sum(l["area"] for l in lotes)
    res = dict(area_total=site.area, area_vendible=a_lot, area_vial=vial.area,
               area_verde=site.area - a_lot - vial.area, lotes=len(lotes),
               long_colectora=sum(v["long"] for v in vias if v["tipo"] == "C"),
               long_local=sum(v["long"] for v in vias if v["tipo"] != "C"),
               retornos=len(finales), semilla=semilla, seccion_colectora=Rs, seccion_local=Rl, celda=celda)
    return dict(site=site, campo=campo, vias=vias, vial=vial, arroyo=arroyo, manzanas=manzanas, lotes=lotes,
                verde=verde, finales=finales, acceso=acceso, obs=obs, res=res, P=P, zr=zr)


# ------------------------------------------------------------------ salidas
def escribir_dxf(S, ent, ruta):
    doc = ezdxf.new("R2010", setup=True)
    doc.units = 6
    capas = {"00-ORIGINAL": 8, "POLIGONO": 7, "VIAL-EJE-COLECTORA": 1, "VIAL-EJE-LOCAL": 30, "VIAL-PARAMENTO": 5,
             "VIAL-GUARNICION": 9, "LOTES": 2, "LOTES-TEXTO": 7, "AREA-VERDE-RESERVA": 3, "VIAL-TEXTO": 1}
    for k, c in capas.items():
        doc.layers.add(k, color=c)
    msp = doc.modelspace()
    blk = doc.blocks.new("ORIGINAL")
    for e in ent:
        if e["zvar"] < 1e-9:
            blk.add_lwpolyline([q[:2] for q in e["pts"]], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8, "elevation": e["z"]})
        else:
            blk.add_polyline3d(e["pts"], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8})
    msp.add_blockref("ORIGINAL", (0, 0), dxfattribs={"layer": "00-ORIGINAL"})

    def pol(g, capa):
        for p in polis(g):
            msp.add_lwpolyline(list(p.exterior.coords), close=True, dxfattribs={"layer": capa})
            for r in p.interiors:
                msp.add_lwpolyline(list(r.coords), close=True, dxfattribs={"layer": capa})

    def txt(s, x, y, hh, capa):
        from ezdxf.enums import TextEntityAlignment
        msp.add_text(s, height=hh, dxfattribs={"layer": capa}).set_placement((x, y), align=TextEntityAlignment.MIDDLE_CENTER)

    pol(S["site"], "POLIGONO")
    for v in S["vias"]:
        msp.add_lwpolyline(list(v["geom"].coords), dxfattribs={"layer": "VIAL-EJE-COLECTORA" if v["tipo"] == "C" else "VIAL-EJE-LOCAL"})
        m = v["geom"].interpolate(0.5, normalized=True)
        txt("%s %.2f m" % (v["id"], v["R"]), m.x, m.y, 1.2, "VIAL-TEXTO")
    pol(unary_union(S["manzanas"]), "VIAL-PARAMENTO")
    pol(S["arroyo"], "VIAL-GUARNICION")
    for l in S["lotes"]:
        pol(l["geom"], "LOTES")
        c = l["geom"].representative_point()
        txt(l["num"], c.x, c.y + 0.9, 1.0, "LOTES-TEXTO")
        txt("%.2f m2" % l["area"], c.x, c.y - 0.9, 0.8, "LOTES-TEXTO")
    for g in S["verde"]:
        pol(g, "AREA-VERDE-RESERVA")
    if S.get("zr") is not None:
        doc.layers.add("RESTRICCION", color=4)
        pol(S["zr"], "RESTRICCION")
    doc.saveas(ruta)


def escribir_png(S, ruta, titulo):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path
    site, C = S["site"], S["campo"]
    minx, miny, maxx, maxy = site.bounds
    fig, ax = plt.subplots(figsize=(13, 13 * (maxy - miny) / (maxx - minx) + 1.6), dpi=130)

    def fill(g, **kw):
        for p in polis(g):
            vs, cs = [], []
            for r in [p.exterior] + list(p.interiors):
                a = np.array(r.coords)
                vs += list(a); cs += [Path.MOVETO] + [Path.LINETO] * (len(a) - 2) + [Path.CLOSEPOLY]
            ax.add_patch(PathPatch(Path(vs, cs), **kw))

    fill(site, fc="#f4f1ea", ec="none")
    fill(S["vial"], fc="#d9d9d9", ec="none")
    fill(S["arroyo"], fc="#8c8f94", ec="none")
    for g in S["verde"]:
        fill(g, fc="#b9d3a0", ec="#7fa060", lw=0.3)
    for l in S["lotes"]:
        fill(l["geom"], fc="#f3d58a" if l["via"] is not None else "#eee", ec="#6b5a2a", lw=0.5)
    if S.get("zr") is not None:
        fill(S["zr"], fc="#9cc7e8", ec="#3b7fb5", lw=0.6, alpha=0.7)
    if not C.plano:
        zmin, zmax = float(C.Z.min()), float(C.Z.max())
        paso = next(p for p in (0.5, 1, 2, 5, 10, 20, 50) if (zmax - zmin) / p <= 28)
        cs = ax.contour(C.X, C.Y, C.Z, levels=np.arange(math.floor(zmin), zmax, paso), colors="#7a5c3c", linewidths=0.6, alpha=0.85)
        ax.clabel(cs, cs.levels[::2], fmt="%g", fontsize=7)
    for v in S["vias"]:
        a = np.array(v["geom"].coords)
        ax.plot(a[:, 0], a[:, 1], color="#b3261e" if v["tipo"] == "C" else "#1f3a93", lw=1.1 if v["tipo"] == "C" else 0.6, ls="-.")
    ax.plot(*site.exterior.xy, color="k", lw=1.6)
    ax.plot(*S["acceso"], marker="^", color="#b3261e", ms=13)
    r = S["res"]
    ax.set_title("%s\n%d lotes | vendible %.1f %% | vialidad %.1f %% | area verde/reserva %.1f %% | %.2f ha" % (
        titulo, r["lotes"], 100 * r["area_vendible"] / r["area_total"], 100 * r["area_vial"] / r["area_total"],
        100 * r["area_verde"] / r["area_total"], r["area_total"] / 1e4), fontsize=12)
    ax.set_aspect("equal"); ax.set_xlim(minx - 10, maxx + 10); ax.set_ylim(miny - 10, maxy + 10); ax.axis("off")
    fig.savefig(ruta, bbox_inches="tight"); plt.close(fig)


def escribir_xlsx(S, ruta, nombre):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    F = "Century Gothic"
    f0, fb, fh = Font(name=F, size=10), Font(name=F, size=10, bold=True), Font(name=F, size=10, bold=True, color="FFFFFF")
    fin = Font(name=F, size=10, color="0000FF")
    hd = PatternFill("solid", fgColor="1F3864")
    NF = '#,##0.00;(#,##0.00)'
    bd = Border(bottom=Side(style="thin", color="999999"))
    wb = Workbook()

    def hoja(ws, tit, cols, anchos):
        ws["A1"] = tit; ws["A1"].font = Font(name=F, size=13, bold=True, color="1F3864")
        ws["A2"] = nombre; ws["A2"].font = f0
        for j, c in enumerate(cols, 1):
            x = ws.cell(4, j, c); x.font = fh; x.fill = hd; x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[x.column_letter].width = anchos[j - 1]
        ws.freeze_panes = "A5"

    def fila(ws, r, vals, fuente=f0):
        for j, v in enumerate(vals, 1):
            x = ws.cell(r, j, v); x.font = fuente; x.border = bd
            if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("=")):
                x.number_format = NF

    wr = wb.active; wr.title = "RESUMEN"
    wl = wb.create_sheet("LOTES"); wv = wb.create_sheet("VIALIDADES"); wp = wb.create_sheet("PARAMETROS"); wo = wb.create_sheet("OBSERVACIONES")
    hoja(wl, "CUADRO DE LOTES", ["Lote", "Manzana", "Area (m2)", "Frente (m)", "Fondo medio (m)", "Cota (m)", "Pendiente (%)"], [14, 11, 14, 13, 16, 12, 14])
    r = 5
    for l in S["lotes"]:
        fila(wl, r, [l["num"], l["mz"], round(l["area"], 2), round(l["frente"], 2), "=ROUND(C%d/D%d,2)" % (r, r), round(l["cota"], 2), round(l["pend"], 2)])
        wl.cell(r, 2).number_format = "0"
        r += 1
    ul = max(r - 1, 5)
    fila(wl, r, ["TOTAL", "=COUNTA(A5:A%d)" % ul, "=ROUND(SUM(C5:C%d),2)" % ul], fb); wl.cell(r, 2).number_format = "0"
    hoja(wv, "VIALIDADES", ["Tramo", "Jerarquia", "Clase NOM", "Longitud (m)", "Seccion (m)", "Arroyo (m)", "Pend. max (%)", "Pend. norma (%)",
                            "Radio min (m)", "Radio norma (m)", "Pendiente", "Radio"], [9, 13, 13, 13, 12, 11, 13, 14, 13, 14, 12, 12])
    r = 5
    for v in S["vias"]:
        N = NOM[v["clase"]]
        fila(wv, r, [v["id"], {"C": "Colectora", "L": "Local", "X": "Local (liga)"}[v["tipo"]], v["clase"], round(v["long"], 2), round(v["R"], 2),
                     round(v["arroyo"], 2), round(v["pend"], 2), N["pend"], round(v["radio"], 2), N["radio"],
                     '=IF(G%d<=H%d,"CUMPLE","REVISAR")' % (r, r), '=IF(I%d>=J%d,"CUMPLE","REVISAR")' % (r, r)])
        r += 1
    uv = max(r - 1, 5)
    fila(wv, r, ["TOTAL", "", "", "=ROUND(SUM(D5:D%d),2)" % uv], fb)
    hoja(wr, "RESUMEN DE TRAZO Y LOTIFICACION", ["Concepto", "Cantidad", "Unidad", "% del predio"], [44, 16, 10, 14])
    R = S["res"]
    filas = [("Area total del predio", round(R["area_total"], 2), "m2", "=ROUND(B5/$B$5*100,2)"),
             ("Area vendible (lotes)", "=LOTES!C%d" % (ul + 1), "m2", "=ROUND(B6/$B$5*100,2)"),
             ("Area de vialidad", round(R["area_vial"], 2), "m2", "=ROUND(B7/$B$5*100,2)"),
             ("Area verde / cesion / reserva", "=ROUND(B5-B6-B7,2)", "m2", "=ROUND(B8/$B$5*100,2)"),
             ("Numero de lotes", "=LOTES!B%d" % (ul + 1), "lote", ""),
             ("Lote promedio", "=IF(B9>0,ROUND(B6/B9,2),0)", "m2", ""),
             ("Longitud de colectora", '=ROUND(SUMIF(VIALIDADES!B5:B%d,"Colectora",VIALIDADES!D5:D%d),2)' % (uv, uv), "m", ""),
             ("Longitud de calles locales", "=ROUND(VIALIDADES!D%d-B11,2)" % (uv + 1), "m", ""),
             ("Retornos (calles cerradas)", R["retornos"], "pza", ""),
             ("Lotes por hectarea bruta", "=IF(B5>0,ROUND(B9/(B5/10000),2),0)", "lote/ha", "")]
    for i, f in enumerate(filas):
        fila(wr, 5 + i, list(f))
    wr["B9"].number_format = "0"; wr["B13"].number_format = "0"
    hoja(wp, "PARAMETROS DE LA CORRIDA", ["Parametro", "Valor"], [44, 18])
    P = S["P"]; r = 5
    for g in ("colectora", "local", "lote"):
        for k, v in P[g].items():
            fila(wp, r, ["%s: %s" % (g, k), v], fin); wp.cell(r, 1).font = f0; r += 1
    for k in ("manzana_largo", "radio_esquina", "radio_retorno", "retorno_largo_max", "pend_max_local", "organico", "lotes_en_colectora", "lotes_en_ligas", "fondo_max_factor", "franja_restriccion"):
        fila(wp, r, [k, P[k]], fin); wp.cell(r, 1).font = f0; r += 1
    fila(wp, r, ["semilla de la variante", R["semilla"]], fin); wp.cell(r, 1).font = f0
    hoja(wo, "OBSERVACIONES CONTRA NOM-004-SEDATU-2023", ["Observacion"], [120])
    for i, o in enumerate(S["obs"] or ["Sin observaciones."]):
        fila(wo, 5 + i, [o])
    wb.save(ruta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dxf"); ap.add_argument("--params"); ap.add_argument("--out", default="salida")
    ap.add_argument("--variantes", type=int, default=1); ap.add_argument("--nombre", default="PREDIO")
    a = ap.parse_args()
    P = merge(DEF, json.load(open(a.params, encoding="utf-8")) if a.params else {})
    site, curvas, acc, ent, lim = leer_dxf(a.dxf, P)
    acceso = P["acceso"] or acc
    os.makedirs(a.out, exist_ok=True)
    corr = []
    for k in range(max(1, a.variantes)):
        S = generar(site, curvas, acceso, P, P["semilla"] + k)
        corr.append(S)
        r = S["res"]
        print("variante semilla %d: %d lotes, vendible %.1f %%, vialidad %.1f %%" % (
            r["semilla"], r["lotes"], 100 * r["area_vendible"] / r["area_total"], 100 * r["area_vial"] / r["area_total"]), file=sys.stderr)
    S = max(corr, key=lambda s: s["res"]["area_vendible"])
    base = os.path.join(a.out, a.nombre)
    escribir_dxf(S, ent, base + "_trazo.dxf")
    escribir_png(S, base + "_trazo.png", a.nombre)
    escribir_xlsx(S, base + "_cuadro.xlsx", a.nombre)
    out = dict(S["res"], curvas_leidas=len(curvas), acceso=list(S["acceso"]), observaciones=S["obs"],
               variantes=[dict(semilla=c["res"]["semilla"], lotes=c["res"]["lotes"], vendible=round(c["res"]["area_vendible"], 2)) for c in corr])
    json.dump(out, open(base + "_resumen.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
