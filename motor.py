#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""motor.py - Lotificacion con metas de areas (vendible, vialidad, cesion, comercial).
Trazas: ordenado (malla recta), hibrido (malla curva paralela a una curva de nivel) y organico.
Usa trazo_organico.py (mismo directorio) para lectura de DXF, terreno y utilerias.
Uso: python3 motor.py predio.dxf --params params.json --out salida
"""
import sys, os, json, math, argparse
import numpy as np
from scipy.ndimage import gaussian_filter1d
import shapely
from shapely.geometry import Polygon, LineString, Point, MultiPoint
from shapely.ops import unary_union, polygonize, substring, linemerge
from shapely.strtree import STRtree
from shapely.prepared import prep
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trazo_organico as T
polis, lineas = T.polis, T.lineas
unary_union = T.unary_union  # union tolerante a geometrias invalidas (ver trazo_organico)


class TrazaInviable(Exception):
    """La traza no pudo construirse por un problema geometrico; se descarta y se sigue con las demas."""

# Reglamento Estatal de Zonificacion de Jalisco, cuadros 11 a 14 (arts. 57 a 60)
ZONAS = {
    "H1-U": dict(sup=600.0, frente=20.0, cos=0.4, cus=0.8, dens=10, rf=5.0, rp=3.0),
    "H2-U": dict(sup=300.0, frente=10.0, cos=0.6, cus=1.2, dens=19, rf=5.0, rp=3.0),
    "H3-U": dict(sup=140.0, frente=8.0, cos=0.7, cus=1.4, dens=39, rf=3.0, rp=3.0),
    "H4-U": dict(sup=90.0, frente=6.0, cos=0.8, cus=1.6, dens=58, rf=2.0, rp=3.0),
}
# Reglamento Estatal de Zonificacion de Jalisco, arts. 305 a 307 y cuadro 46
JERARQ = {
    "colectora": dict(dv=20.0, pend=8.0, radio=42.0),
    "colectora menor": dict(dv=17.0, pend=8.0, radio=42.0),
    "subcolectora": dict(dv=13.0, pend=8.0, radio=42.0),
    "local": dict(dv=10.0, pend=10.0, radio=30.0),
    "tranquilizada": dict(dv=7.0, pend=10.0, radio=30.0),
}
DEF = {
    "proyecto": "PREDIO", "zona": "H4-U", "modo": "auto",
    "colectora": {"jerarquia": "subcolectora", "arroyo": 10.6, "banqueta": 1.2, "lados_banqueta": 2},
    "local": {"jerarquia": "local", "arroyo": 7.6, "banqueta": 1.2, "lados_banqueta": 2},
    "lote": {"frente": 6.0, "fondo": 15.0, "frente_min": None, "area_min": None},
    "cesion_pct": 16.0, "cesion_ubicacion": "auto", "residual_min_acd": 400.0,
    "comercial_pct": 0.0,
    "retorno_largo_ladera": 280.0, "rampa_cada_factor": 1.7, "tren_extra": True, "rampa_extremo": False, "rampa_extremo_holgura": 30.0, "tren_extra_min": 45.0, "tren_extra_liga_max": 160.0,
    "sendero_lotes_min": 2.0, "infra_max_pct": 0.5, "franja_servicio": 3.0, "franja_desnivel": 1.0, "franja_alcance": 130.0, "rasante_sin_columpios": True, "rasante_nivelacion_max": 4.0, "rasante_piv_min": 60.0, "kv_cresta": 3.0, "kv_columpio": 6.0, "kv_cresta_avenida": 4.0, "kv_columpio_avenida": 9.0, "cv_min": 20.0, "despeje_acceso": 60.0, "manzana_min_lotes": 10, "retorno_lotes": "recto", "retorno_lotes_n": 4, "casa_club_sep": 110.0, "circuito_max_ha": 5.0, "pend_min": 0.5, "talud": 1.5, "altura_max_talud": 3.0,
    "capa_afectacion": "AFECT|VIAL-EXIST|VIALIDAD-EXIST", "afectacion_seccion": 20.0, "lotes_en_afectacion": True,
    "senderos_pct": 6.0, "sendero_cada": 150.0, "estac_fondo": 5.5,
    "glorieta_radio": 14.0, "bulevar_largo_max": 160.0, "redondeo_circuito": 15.0,
    "casa_club_cada": None, "infra_pct": 1.0, "ptar": False, "ptar_m2": 600.0,
    "meta_vendible": [56.0, 65.0], "meta_vialidad": [19.0, 23.0],
    "manzana_largo": 180.0, "radio_esquina": 5.0, "radio_retorno": 10.2, "retorno_largo_max": 150.0,
    "fondo_max_factor": 1.35, "lotes_en_colectora": True, "lotes_en_ligas": True,
    "pend_max_local": 10.0, "organico": 0.6, "semilla": 1, "variantes_organico": 4, "fases": 3,
    "acceso": None, "capa_poligono": None, "capa_curvas": None, "capa_cotas": None, "celda": None,
    "capa_restriccion": "ARROYO|CAUCE|RESTRIC|SERVID|FEDERAL", "franja_restriccion": 10.0, "cauce_semiancho": 10.0, "frente_retorno_factor": 1.25,
    # criterios de depuracion final (no son articulos de reglamento: se ajustan por proyecto)
    "cesion_tol_pct": 0.05, "vendible_min_viable": 20.0,  # tolerancia (puntos) para dar por cerrada la cesion; vendible minimo (%) para entregar una traza que no la cierra
    "terraceria_h_max_aceptable": 6.0,  # m de corte o relleno en eje de calle sobre los cuales se siguen probando otras trazas (terrazas, organica)
    "salida_liga_max": 90.0, "salida_liga_lotes_max": 6,  # largo maximo (m) del tramo que liga una SALIDA adicional y lotes que se acepta perder por ligarla (0 en el largo: no ligar)
    "cauce_parte_min": 2000.0,  # m2: si el cauce parte el predio en dos o mas porciones de al menos esta superficie, la avenida (o el circuito) lo cruza con puente declarado; si no, ninguna calle entra a la franja
    "casa_club": True,  # false = sin casas club
    "cesion_umbral_no_computa": 300.0,  # m2: poligonos de cesion menores que un municipio podria no computar (solo se informa; el calculo no cambia)
    "sin_servir_a_cesion": False,  # (apagado por omision) la zona que quedo sin calle pasa a cesion y la misma superficie sale de un parque con frente a calle como lotes (la cesion no cambia)
    "cesion_frente_min": 6.0,  # m de frente a calle bajo los cuales un poligono de cesion se reporta como sin acceso
    "casa_club_lindero_min": 4.0,  # m de lindero comun con la cesion que debe tener cada casa club (si lo pierde, se cambia por un lote que si colinde)
    "lote_rectangularidad_min": 0.7,  # al partir un lote de mas, cada pieza debe llenar al menos esta fraccion de su rectangulo envolvente (evita cuñas)
    "lote_area_max_factor": 2.25, "lote_excedente_a_cesion": True, "lote_fondo_max": 30.0, "cesion_min_poligono": 60.0,
}


def sec(v):
    return v["arroyo"] + v["banqueta"] * v["lados_banqueta"]


# ------------------------------------------------------------------ guia y malla
def guia(site, campo, modo, ang):
    cx, cy = site.centroid.coords[0]
    minx, miny, maxx, maxy = site.bounds
    diag = math.hypot(maxx - minx, maxy - miny)

    def recta(a):
        s = np.arange(-1.5 * diag, 1.5 * diag, 3.0)
        return np.c_[cx + s * math.cos(a), cy + s * math.sin(a)]

    if modo != "hibrido" or campo.plano:
        return recta(ang)
    from skimage import measure
    ins = shapely.contains_xy(site, campo.X, campo.Y)
    lev = float(np.median(campo.Z[ins]))
    best, bl = None, 0.0
    for c in measure.find_contours(campo.Z, lev):
        if len(c) < 4:
            continue
        ln = LineString(np.c_[campo.x0 + c[:, 1] * campo.c, campo.y0 + c[:, 0] * campo.c])
        l = ln.intersection(site).length
        if l > bl:
            best, bl = ln, l
    if best is None or bl < 0.35 * math.sqrt(site.area):
        return recta(ang)
    part = max(lineas(best.intersection(site.buffer(20))), key=lambda g: g.length)
    n = max(8, int(part.length / 3))
    a = np.array([part.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)])
    ch = a[-1] - a[0]
    ch /= np.linalg.norm(ch)
    k = int(1.5 * diag / 3)
    g = np.vstack([a[0] - ch * 3 * np.arange(k, 0, -1)[:, None], a, a[-1] + ch * 3 * np.arange(1, k + 1)[:, None]])
    verts = np.array(site.exterior.coords)
    for sg in (8, 15, 30, 60, 120, 240):
        sm = np.c_[gaussian_filter1d(g[:, 0], sg, mode="nearest"), gaussian_filter1d(g[:, 1], sg, mode="nearest")]
        ln = LineString(sm)
        tmax = max(ln.distance(Point(v)) for v in verts)
        if T.radio_min(ln, 9.0) >= 1.25 * tmax:
            return sm
    return recta(math.atan2(ch[1], ch[0]))


def zona_federal(site, P):
    """Cuerpo de agua: su ribera si viene dibujada cerrada; si solo viene el eje, 10 m a cada lado."""
    r = P.get("_restr") or []
    if not r:
        return Polygon()
    return unary_union([g if g.geom_type in ("Polygon", "MultiPolygon") else g.buffer(P["cauce_semiancho"]) for g in r]).intersection(site)


def zona_restr(site, P, extra=0.0):
    """Zona federal mas la franja de amortiguamiento despues de la ribera (esa franja es area de cesion)."""
    f = zona_federal(site, P)
    return f.buffer(P["franja_restriccion"] + extra).intersection(site) if not f.is_empty else Polygon()


def tan_rampa(campo, site, P):
    """Tangente del angulo de las ligas respecto a la curva de nivel: 90 grados si el terreno lo permite,
    en diagonal (rampa) cuando la pendiente natural rebasa la maxima de la calle local."""
    if campo.plano:
        return None
    ins = shapely.contains_xy(site, campo.X, campo.Y)
    sp = float(np.percentile(np.hypot(campo.GX, campo.GY)[ins], 60))
    gm = 0.9 * JERARQ[P["local"]["jerarquia"]]["pend"] / 100
    if sp <= gm:
        return None
    sn = gm / sp
    return sn / math.sqrt(1 - sn * sn)


def liga(G, N, S, s, tmin, tmax, tref, tanf):
    if tanf is None:
        i = min(int(np.searchsorted(S, s)), len(S) - 1)
        return LineString([G[i] + tmin * N[i], G[i] + tmax * N[i]])
    pts = []
    for t in np.linspace(tmin, tmax, 60):
        i = min(max(int(np.searchsorted(S, s + (t - tref) / tanf)), 0), len(S) - 1)
        pts.append(G[i] + t * N[i])
    return LineString(pts)


def red_malla(site, campo, acceso, P, modo, ang, ft, fs):
    G = guia(site, campo, modo, ang)
    dG = np.gradient(G, axis=0)
    Tg = dG / (np.linalg.norm(dG, axis=1, keepdims=True) + 1e-12)
    N = np.c_[-Tg[:, 1], Tg[:, 0]]
    S = np.r_[0, np.cumsum(np.linalg.norm(np.diff(G, axis=0), axis=1))]
    L = P["lote"]
    Rc, Rl, D = sec(P["colectora"]), sec(P["local"]), L["fondo"]
    verts = np.array(site.exterior.coords)
    Gs = G[::4]
    idx = np.linalg.norm(verts[:, None, :] - Gs[None, :, :], axis=2).argmin(1) * 4
    tv = np.einsum("ij,ij->i", verts - G[idx], N[idx])
    tmin, tmax, smin, smax = tv.min() - 5, tv.max() + 5, S[idx].min() - 5, S[idx].max() + 5
    A = np.array(acceso)
    ia = int(np.linalg.norm(G - A, axis=1).argmin())
    ta, sa = float((A - G[ia]) @ N[ia]), float(S[ia])
    inw = np.array(site.centroid.coords[0]) - A
    inw /= np.linalg.norm(inw)
    cruz = abs(inw @ N[ia]) >= abs(inw @ Tg[ia])
    dsep, Lm = 2 * D + Rl, P["manzana_largo"] + Rl
    tanf = tan_rampa(campo, site, P) if P.get("_ladera") else None
    if tanf is not None:  # las rampas recorren mas largo: se siembran tambien fuera del rango del predio
        ex = (tmax - tmin) / tanf
        smin, smax = smin - ex, smax + ex
    if cruz:
        ts = list(np.arange(tmin + ft * dsep, tmax, dsep))
        p1 = (Rc + Rl) / 2 + P["manzana_largo"]
        ss = [sa + p1 + k * Lm for k in range(200) if sa + p1 + k * Lm < smax] + \
             [sa - p1 - k * Lm for k in range(200) if sa - p1 - k * Lm > smin]
    else:
        p1 = (Rc + Rl) / 2 + 2 * D
        ts = [ta + p1 + k * dsep for k in range(200) if ta + p1 + k * dsep < tmax] + \
             [ta - p1 - k * dsep for k in range(200) if ta - p1 - k * dsep > tmin]
        ss = list(np.arange(smin + fs * Lm, smax, Lm))
    margen = P["radio_retorno"] + 1.0
    dom = site.buffer(-margen).difference(zona_restr(site, P, margen))
    lmin = 2.5 * L["frente"]

    def par(t):
        return LineString(G + t * N)

    def cru(s):
        return liga(G, N, S, s, tmin, tmax, ta, tanf)

    may = [g for t in ts for g in lineas(par(t).intersection(dom)) if g.length >= lmin]
    con = [g for s in ss for g in lineas(cru(s).intersection(dom)) if g.length >= lmin]
    def colect(cl):
        pz = [g for g in lineas(cl.intersection(site.buffer(0.5))) if g.distance(Point(acceso)) < 3.0]
        if not pz:
            return None
        c = max(pz, key=lambda g: g.length)
        co = list(c.coords)
        if math.dist(co[-1], acceso) < math.dist(co[0], acceso):
            co = co[::-1]
        c = LineString([tuple(acceso)] + co[1:])
        return substring(c, 0, c.length - margen) if c.length > 3 * margen else c

    lreq = 0.3 * math.sqrt(site.area)
    c = colect(cru(sa) if cruz else par(ta))
    frente_c = not cruz
    if c is None or c.length < lreq:  # entrada oblicua: recta del acceso hacia el interior
        cen = np.array(site.representative_point().coords[0]) if not site.contains(site.centroid) else np.array(site.centroid.coords[0])
        d = cen - A
        c = colect(LineString([A, A + d / np.linalg.norm(d) * 3 * math.hypot(*(np.array(site.bounds[2:]) - site.bounds[:2]))]))
        frente_c = False
        if c is None:
            return None
        c = substring(c, 0, min(c.length, np.linalg.norm(d) + dsep))
    out = dict(esp=c, may=may, con=con, col_frente=frente_c, marco=(G, N, S, tmin, tmax, max(smin, S[idx].min()), min(smax, S[idx].max())))
    if may or con:  # glorieta en el primer cruce del ingreso y parque como remate del eje
        h = c.intersection(unary_union(may + con))
        pts = [q for q in getattr(h, "geoms", [h]) if not q.is_empty and q.geom_type == "Point"]
        if pts:
            g0 = min(pts, key=lambda q: c.project(q))
            out["glorieta"] = (g0.coords[0], P["glorieta_radio"])
            out["seed"] = c.interpolate(min(c.length, c.project(g0) + 2 * D + Rl)).coords[0]
    return out


def clasificar(site, campo):
    """Lee el relieve: planicie, lomerio, ladera fuerte o cerro (cima dentro del predio)."""
    if campo.plano:
        return dict(clase="planicie", pend=0.0, p90=0.0, desnivel=0.0, cima=False)
    ins = shapely.contains_xy(site, campo.X, campo.Y)
    p = np.hypot(campo.GX, campo.GY)[ins] * 100
    pm = float(p.mean())
    Zi = np.where(ins, campo.Z, -1e9)
    iy, ix = np.unravel_index(Zi.argmax(), Zi.shape)
    cima = site.exterior.distance(Point(campo.X[iy, ix], campo.Y[iy, ix])) > 0.15 * math.sqrt(site.area)
    clase = "planicie" if pm < 5 else ("lomerio" if pm < 15 else "ladera fuerte")
    if cima and pm >= 5:
        clase = "cerro"
    return dict(clase=clase, pend=pm, p90=float(np.percentile(p, 90)), desnivel=float(campo.Z[ins].max() - campo.Z[ins].min()), cima=bool(cima))


def red_urbanista(site, campo, acceso, P, modo, ang, ft, fs):
    """Composicion: portico y bulevar de ingreso, glorieta, circuito con lotes de respaldo al lindero,
    calles interiores de circuito a circuito (rectas en planicie, paralelas a la curva de nivel en ladera)."""
    L = P["lote"]
    Rl, D = sec(P["local"]), L["fondo"]
    rr = P["redondeo_circuito"]
    base = site.buffer(-(D + Rl / 2))
    I = max(polis(base.buffer(-rr).buffer(rr, 24)), key=lambda g: g.area, default=None)
    if I is None or I.buffer(-(Rl / 2 + 0.8 * D)).is_empty or site.area > P["circuito_max_ha"] * 1e4:
        return None  # el circuito con lotes al lindero solo se usa en predios chicos
    ring = LineString(I.exterior.coords)
    I2 = I.buffer(-(Rl / 2 + 1.7 * D))
    G = guia(site, campo, modo, ang)
    dG = np.gradient(G, axis=0)
    Tg = dG / (np.linalg.norm(dG, axis=1, keepdims=True) + 1e-12)
    N = np.c_[-Tg[:, 1], Tg[:, 0]]
    S = np.r_[0, np.cumsum(np.linalg.norm(np.diff(G, axis=0), axis=1))]
    verts = np.array(site.exterior.coords)
    idx = np.linalg.norm(verts[:, None, :] - G[None, ::4, :], axis=2).argmin(1) * 4
    tv = np.einsum("ij,ij->i", verts - G[idx], N[idx])
    tmin, tmax, smin, smax = tv.min() - 5, tv.max() + 5, S[idx].min() - 5, S[idx].max() + 5
    dsep, Lm, lmin = 2 * D + Rl, P["manzana_largo"] + Rl, 2.5 * L["frente"]
    may, con = [ring], []
    if not I2.is_empty:
        for t in np.arange(tmin + ft * dsep, tmax, dsep):
            for g in lineas(LineString(G + t * N).intersection(I)):
                if g.length >= lmin and g.intersection(I2).length >= 0.45 * g.length:
                    may.append(g)
        tanf = tan_rampa(campo, site, P) if P.get("_ladera") else None
        ex = (tmax - tmin) / tanf if tanf is not None else 0.0
        for s_ in np.arange(smin - ex + fs * Lm, smax + ex, Lm):
            for g in lineas(liga(G, N, S, s_, tmin, tmax, 0.0, tanf).intersection(I)):
                if g.length >= lmin and g.intersection(I2).length >= 0.45 * g.length:
                    con.append(g)
    ZRu = zona_restr(site, P, P["radio_retorno"] + 1.0)
    if not ZRu.is_empty:
        # solo el circuito cruza el cauce (cada cruce es un puente o alcantarilla); las calles interiores rematan antes de la franja
        may = [ring] + [q for g in may[1:] for q in lineas(g.difference(ZRu)) if q.length >= lmin]
        con = [q for g in con for q in lineas(g.difference(ZRu)) if q.length >= lmin]
    A = np.array(acceso)
    pr = np.array(ring.interpolate(ring.project(Point(acceso))).coords[0])
    d = (pr - A) / (np.linalg.norm(pr - A) + 1e-9)
    L0 = float(np.linalg.norm(pr - A))
    fin = pr
    if len(may) + len(con) > 1:
        far = LineString([pr + d * 5, pr + d * P["bulevar_largo_max"]])
        h = far.intersection(unary_union(may[1:] + con))
        pts = [np.array(q.coords[0]) for q in getattr(h, "geoms", [h]) if not q.is_empty and q.geom_type == "Point"]
        if pts:
            fin = min(pts, key=lambda q: np.linalg.norm(q - A))
    if np.linalg.norm(fin - pr) < 1:
        fin = pr + d * 1.5  # cruza el eje del circuito para que el nodo quede ligado
    return dict(esp=LineString([tuple(A), tuple(fin)]), may=may, con=con, col_frente=False, anillo=ring,
                glorieta=(tuple(pr), P["glorieta_radio"]), seed=tuple(fin if np.linalg.norm(fin - pr) > 2 else pr + d * (D + Rl)))


def red_terrazas(site, campo, acceso, P, modo, ang, ft):
    """Ladera: calles a nivel (terrazas) en cerrada y una rampa de ingreso trazada al limite de pendiente
    que las liga a todas; solo se agregan mas rampas donde la cerrada rebasaria el largo permitido."""
    G = guia(site, campo, modo, ang)
    dG = np.gradient(G, axis=0)
    Tg = dG / (np.linalg.norm(dG, axis=1, keepdims=True) + 1e-12)
    N = np.c_[-Tg[:, 1], Tg[:, 0]]
    S = np.r_[0, np.cumsum(np.linalg.norm(np.diff(G, axis=0), axis=1))]
    L = P["lote"]
    Rl, D = sec(P["local"]), L["fondo"]
    verts = np.array(site.exterior.coords)
    idx = np.linalg.norm(verts[:, None, :] - G[None, ::4, :], axis=2).argmin(1) * 4
    tv = np.einsum("ij,ij->i", verts - G[idx], N[idx])
    tmin, tmax, smin, smax = tv.min() - 5, tv.max() + 5, S[idx].min(), S[idx].max()
    dsep, lmin = 2 * D + Rl, 2.5 * L["frente"]
    dom = site.buffer(-(P["radio_retorno"] + 1.0)).difference(zona_restr(site, P, P["radio_retorno"] + 1.0))
    dom = dom.difference(Point(acceso).buffer(P["despeje_acceso"]))  # en el ingreso solo corre el eje de entrada
    may = [g for t in np.arange(tmin + ft * dsep, tmax, dsep) for g in lineas(LineString(G + t * N).intersection(dom)) if g.length >= lmin]
    dom2 = prep(site.buffer(-1.0).difference(zona_restr(site, P, P["radio_retorno"] + 1.0)))

    def rampa(seed, jer):
        fm = campo.menor_fn(0.9 * JERARQ[jer]["pend"] / 100)
        ln = T.trazar(seed, fm, dom2, T.Obst(), 3.0, JERARQ[jer]["radio"], 8.0)
        return LineString(ln) if len(ln) > 3 else None

    A = np.array(acceso)
    cen = np.array(site.representative_point().coords[0]) if not site.contains(site.centroid) else np.array(site.centroid.coords[0])
    d = (cen - A) / np.linalg.norm(cen - A)
    c = rampa(tuple(A + d * 4), P["colectora"]["jerarquia"])
    if c is None or c.length < 0.3 * math.sqrt(site.area):
        return None
    co = list(c.coords)
    if math.dist(co[-1], acceso) < math.dist(co[0], acceso):
        co = co[::-1]
    c = LineString([tuple(A)] + co)
    Lc, con = P["retorno_largo_ladera"], []
    mid = np.array(c.interpolate(0.5, normalized=True).coords[0])
    i0 = int(np.linalg.norm(G - mid, axis=1).argmin())
    tm = float((mid - G[i0]) @ N[i0])
    zona = site.buffer(-12)
    for k in (1, 2, 3):
        for sg in (1, -1):
            s_ = S[i0] + sg * k * P["rampa_cada_factor"] * Lc
            if not (smin < s_ < smax):
                continue
            i = min(int(np.searchsorted(S, s_)), len(S) - 1)
            pq = G[i] + tm * N[i]
            if zona.contains(Point(pq)):
                r = rampa(tuple(pq), P["local"]["jerarquia"])
                if r is not None and r.length > 60:
                    con.append(r)
    if P["rampa_extremo"]:  # donde las cerradas rebasarian su largo maximo, una segunda rampa cerca del extremo las vuelve calles de paso
        for sg in (1, -1):
            o = (smax - S[i0]) if sg == 1 else (S[i0] - smin)
            if o <= Lc + P["rampa_extremo_holgura"] or any(abs((S[int(np.linalg.norm(G - np.array(r.interpolate(0.5, normalized=True).coords[0]), axis=1).argmin())] - S[i0]) * sg - (o - 0.45 * Lc)) < 80 for r in con):
                continue
            for dt in (0.0, 0.5 * dsep, -0.5 * dsep, dsep, -dsep):
                i = min(int(np.searchsorted(S, S[i0] + sg * (o - 0.45 * Lc))), len(S) - 1)
                pq = G[i] + (tm + dt) * N[i]
                if zona.contains(Point(pq)):
                    r = rampa(tuple(pq), P["local"]["jerarquia"])
                    if r is not None and r.length > 60:
                        con.append(r)
                        break
    if P["tren_extra"]:
        lig = [c] + con
        pend = sorted([g for g in may if g.length >= P["tren_extra_min"]], key=lambda g: -g.length)
        for _ in range(3):
            U = unary_union(lig + [g for g in may if unary_union(lig).distance(g) < 0.5])
            for _k in range(6):  # propagar conectividad
                U2 = unary_union(lig + [g for g in may if U.distance(g) < 0.5])
                if U2.length <= U.length + 0.1:
                    break
                U = U2
            sueltas = [g for g in pend if U.distance(g) >= 0.5]
            if not sueltas:
                break
            nuevo = False
            for g in sueltas:
                best = None
                for fr_ in (0.5, 0.3, 0.7, 0.15, 0.85):
                    sd = g.interpolate(fr_, normalized=True)
                    r = rampa(sd.coords[0], P["local"]["jerarquia"])
                    if r is None:
                        continue
                    s0r = r.project(sd)
                    for a_, b_ in ((s0r, r.length), (0.0, s0r)):
                        if b_ - a_ < 5:
                            continue
                        leg = substring(r, a_, b_)
                        if a_ == 0.0:
                            leg = LineString(list(leg.coords)[::-1])
                        h = leg.intersection(U)
                        pts = [q for q in getattr(h, "geoms", [h]) if not q.is_empty and q.geom_type == "Point"]
                        if not pts:
                            continue
                        dq = min(leg.project(q) for q in pts)
                        if dq > 8 and (best is None or dq < best.length):
                            best = substring(leg, 0, dq)
                if best is not None and best.length <= P["tren_extra_liga_max"]:
                    con.append(LineString([g.interpolate(g.project(Point(best.coords[0]))).coords[0]] + list(best.coords)[1:]))
                    lig.append(con[-1]); nuevo = True
                    U = unary_union([U, con[-1], g])
            if not nuevo:
                break
    out = dict(esp=c, may=may, con=con, col_frente=False, lmax=Lc, marco=(G, N, S, tmin, tmax, smin, smax))
    if may:
        h = c.intersection(unary_union(may))
        pts = [q for q in getattr(h, "geoms", [h]) if not q.is_empty and q.geom_type == "Point"]
        if pts:
            g0 = min(pts, key=lambda q: c.project(q))
            out["glorieta"] = (g0.coords[0], P["glorieta_radio"])
            out["seed"] = c.interpolate(min(c.length, c.project(g0) + 2 * D + Rl)).coords[0]
    return out


def red_organica(site, campo, acceso, P, semilla):
    rng = np.random.default_rng(semilla)
    L = P["lote"]
    Rc, Rl = sec(P["colectora"]), sec(P["local"])
    esp = T.espina(campo, site, acceso, Rc, JERARQ[P["colectora"]["jerarquia"]]["pend"] / 100)
    ce = np.array(esp.coords)
    cu = ce[-1] - ce[0]
    campo.tensor(math.atan2(cu[1], cu[0]) + math.pi / 2, P["organico"], rng)
    h, margen = 3.0, P["radio_retorno"] + 1.0
    dom = site.buffer(-margen)
    dsep = 2 * L["fondo"] + Rl
    n = max(3, int(esp.length / h))
    ep = [esp.interpolate(i * esp.length / n).coords[0] for i in range(n + 1)]
    ob = T.Obst(); ob.add(ep, L["fondo"] + (Rc + Rl) / 2)
    rmin = JERARQ[P["local"]["jerarquia"]]["radio"]
    may = T.red(campo.mayor, dom, ob, h, rmin, dsep, 2.5 * L["frente"] + margen, rng)
    ob2 = T.Obst(); ob2.add(ep, P["manzana_largo"] * 0.6)
    fm = campo.menor_fn(P["pend_max_local"] / 100)
    con = T.red(fm, dom, ob2, h, rmin, P["manzana_largo"], dsep * 0.9, rng)
    return dict(esp=esp, may=may, con=con, col_frente=True, organico=(fm, dom, h, rmin))


# ------------------------------------------------------------------ lotes
def lotificar(frentes, manz, L, ffac, fmul=None, quita=None):
    fmul = fmul or {}
    quita = quita or {}
    pts, ids, vistos = [], [], set()
    for k, (e, R) in enumerate(frentes):
        if e.length < 0.5:
            continue  # tramo degenerado: no da frente
        n = max(2, int(e.length / 2.0))
        for i in range(n):
            c = e.interpolate((i + 0.5) * e.length / n).coords[0]
            kc = (round(c[0], 3), round(c[1], 3))
            if kc not in vistos:  # puntos repetidos (dos frentes que se enciman) invalidan el Voronoi
                vistos.add(kc); pts.append(c); ids.append(k)
    if len(pts) < 2:
        return []
    cells = polis(shapely.voronoi_polygons(MultiPoint(pts), extend_to=manz.envelope.buffer(50)))
    tr = STRtree(cells)
    grupos = {}
    for p, k in zip(pts, ids):
        hit = tr.query(Point(p), predicate="intersects")
        if len(hit):
            grupos.setdefault(k, []).append(cells[int(hit[0])])
    fmax, amin, lotes = L["fondo"] * ffac, L["area_min"], []
    for k, cs in grupos.items():
        e, R = frentes[k]
        fmx = 0.9 * L["fondo"] if k in fmul else fmax  # los lotes del retorno conservan el fondo tipo, no se alargan
        banda = unary_union([c.buffer(0) for c in cs]).buffer(0).intersection(manz.buffer(0)).intersection(e.buffer(R / 2 + fmx))
        if k in quita:
            banda = banda.difference(quita[k])
        zona_f = e.buffer(R / 2 + 0.6, cap_style="flat")
        al = R / 2 + fmx + 1.0
        for b in polis(banda):
            if b.area < 1.0:
                continue
            fl = b.boundary.intersection(zona_f).length  # frente disponible de esta banda
            fk_ = L["frente"] * fmul.get(k, 1.0)
            n = int(fl // fk_)
            if n < 1:
                continue
            # estaciones repartidas sobre el tramo de calle que da frente a la banda
            s0, s1 = e.project(Point(b.bounds[0], b.bounds[1])), 0
            ss = [e.project(Point(c)) for c in b.exterior.coords]
            s0, s1 = min(ss), max(ss)
            m = max(1, int((s1 - s0) // fk_))
            cut = []
            for i in range(m + 1):
                s_ = s0 + i * (s1 - s0) / m
                p = np.array(e.interpolate(s_).coords[0])
                t = np.array(e.interpolate(min(s_ + 0.5, e.length)).coords[0]) - np.array(e.interpolate(max(s_ - 0.5, 0)).coords[0])
                nn = np.array([-t[1], t[0]]) / (np.linalg.norm(t) + 1e-12)
                cut.append(LineString([p - nn * al, p + nn * al]))
            pzs = [q for q in polygonize(unary_union([b.boundary] + cut)) if b.buffer(0.01).contains(q.representative_point())]
            for q in T.fusionar(pzs, amin):
                if q.interiors and sum(Polygon(r).area for r in q.interiors) < 2.0:
                    q = Polygon(q.exterior)
                fr = q.boundary.intersection(zona_f).length
                if q.area >= amin and fr >= L["frente_min"] - 0.01:
                    lotes.append(dict(geom=q, frente=fr, via=k, abanico=k in fmul))
    return lotes


def partir_grandes(lotes, frentes, L):
    """Un lote muy grande con frente de sobra se parte en lotes con frente a la misma calle."""
    nom, out = L["frente"] * L["fondo"], []
    for l in lotes:
        if l["via"] < 0:
            out.append(l); continue
        q, (e, R) = l["geom"], frentes[l["via"]]
        k = min(int(l["frente"] // L["frente"]), int(round(q.area / nom)))
        if q.area <= 1.7 * nom or k < 2 or l.get("abanico"):
            out.append(l); continue
        zf = e.buffer(R / 2 + 0.6, cap_style="flat")
        ss = [e.project(Point(c)) for g in lineas(q.boundary.intersection(zf)) for c in g.coords]
        if not ss:
            out.append(l); continue
        s0, s1 = min(ss), max(ss)
        al, cut = 4 * L["fondo"], []
        for i in range(1, k):
            s_ = s0 + i * (s1 - s0) / k
            p = np.array(e.interpolate(s_).coords[0])
            t = np.array(e.interpolate(min(s_ + 0.5, e.length)).coords[0]) - np.array(e.interpolate(max(s_ - 0.5, 0)).coords[0])
            nn = np.array([-t[1], t[0]]) / (np.linalg.norm(t) + 1e-12)
            cut.append(LineString([p - nn * al, p + nn * al]))
        pz = [g for g in polygonize(unary_union([q.boundary] + cut)) if q.buffer(0.01).contains(g.representative_point())]
        nv = [dict(geom=g, frente=g.boundary.intersection(zf).length, via=l["via"], abanico=False) for g in pz]
        if len(nv) >= 2 and all(n["geom"].area >= L["area_min"] and n["frente"] >= L["frente_min"] - 0.01 for n in nv):
            out += nv
        else:
            out.append(l)
    return out


# ------------------------------------------------------------------ construccion comun
def construir(site, campo, acceso, P, red, etiqueta):
    """La cesion (franjas, ribera, parques, isletas y planta) debe sumar exactamente el porcentaje: se ajusta el ancho de las franjas hasta cerrar."""
    ob, S, nb = None, None, None
    for _ in range(9):
        S = _construir(site, campo, acceso, P, red, etiqueta, ob, nb)
        exc, ab = S["exc"], S["a_bandas"]
        if ab <= 0 or abs(exc) < 0.0002 * site.area:
            break
        if exc > 0 and S["banda_min"]:
            if S["n_bandas"] <= 1:
                break
            nb, ob = S["n_bandas"] - 1, None  # ya en su ancho minimo: caben menos franjas dentro de la cesion
            continue
        ob = max(1.0, ab - exc)
    return S


def _construir(site, campo, acceso, P, red, etiqueta, obj_b_fix=None, nb_fix=None):
    L, VC, VL = P["lote"], P["colectora"], P["local"]
    L["_rect_min"] = P["lote_rectangularidad_min"]
    Rc, Rl = sec(VC), sec(VL)
    esp, may, con = red["esp"], list(red["may"]), list(red["con"])
    afl = [g for a_ in (P.get("_afect") or []) for g in lineas(a_.intersection(site.buffer(0.5))) if g.length > 5]
    Ra = P["afectacion_seccion"]

    def tipo_fn(e):
        m = e.interpolate(0.5, normalized=True)
        if esp.distance(m) < 0.05:
            return "C"
        if any(g.distance(m) < 0.05 for g in afl):
            return "A"
        dm = min((g.distance(m) for g in may), default=1e9)
        dc = min((g.distance(m) for g in con), default=1e9)
        return "L" if dm <= dc else "X"

    malla = "organico" not in red

    def tipo_dep(e):
        t = tipo_fn(e)
        return "C" if t == "A" else ("L" if (t == "X" and malla) else t)

    lmin_cola = max(18.0, 2.5 * L["frente"])
    # Ninguna calle ni retorno entra a la zona federal ni a su franja. Solo la avenida de ingreso o el circuito cruzan el cauce, y solo cuando
    # este parte el predio en porciones que de otro modo quedarian sin acceso: ese cruce se declara como puente vehicular.
    zr0_ = zona_restr(site, P)
    ZRv = zona_restr(site, P, Rl / 2 + 0.3)  # el cuerpo de una calle puede correr junto a la franja, sin pisarla
    ZRc = zona_restr(site, P, Rc / 2 + 0.3)
    cruces_decl = []
    partes_ = [g for g in polis(site.difference(zr0_)) if g.area >= P["cauce_parte_min"]] if not zr0_.is_empty else []

    def fuera_cauce(g, puede_cruzar=False, Z_=None):
        Z_ = ZRv if Z_ is None else Z_
        if Z_.is_empty or not g.intersects(Z_):
            return [g]
        fuera = [q for q in lineas(g.difference(Z_)) if q.length > 1.0]
        if puede_cruzar and len(partes_) >= 2:
            toca = {i for i, pt in enumerate(partes_) for q in fuera if q.length >= lmin_cola and pt.intersects(q)}
            if len(toca) >= 2:
                cruces_decl.extend(q for q in lineas(g.intersection(zr0_)) if q.length > 1.0)
                return [g]
        return fuera

    if not ZRv.is_empty:
        pz_ = fuera_cauce(esp, True, ZRc)
        if len(pz_) != 1 or pz_[0] is not esp:
            pz_.sort(key=lambda q: esp.project(Point(q.coords[0])))
            if not pz_:
                raise TrazaInviable("la avenida de ingreso queda dentro de la zona federal o de su franja")
            s1_ = max(esp.project(Point(pz_[0].coords[0])), esp.project(Point(pz_[0].coords[-1])))
            if esp.project(Point(pz_[0].coords[0])) > 1.0:  # el ingreso mismo esta junto al cauce: ese primer tramo es un cruce declarado
                cruces_decl.extend(q for q in lineas(substring(esp, 0, s1_).intersection(zr0_)) if q.length > 1.0)
            esp = substring(esp, 0, s1_)
        anillo_ = red.get("anillo")
        may = [q for g in may for q in fuera_cauce(g, g is anillo_)]
        con = [q for g in con for q in fuera_cauce(g)]
    anclas = [g.coords[0] for g in red.get("ligas", [])]  # salidas adicionales ligadas: su tramo llega al lindero y no se poda por corto
    lmaxr = red.get("lmax", P["retorno_largo_max"])
    rr_ = P["radio_retorno"]
    ZRb = zona_restr(site, P, rr_ + 0.5)
    n_poda = 0
    for it_ in range(9):
        edges, finales, ini = T.depurar([esp] + afl + may + con, acceso, lmin_cola, lmaxr, tipo_dep, anclas)
        finales = [c for c in finales if site.exterior.distance(Point(c)) > 1.5]  # lo que llega al lindero conecta, no es retorno
        # el retorno de una cerrada tampoco pisa la franja: el tramo que remata ahi se recorta hasta donde su retorno cabe fuera
        malos = {T.nk(c) for c in finales if zr0_.distance(Point(c)) < rr_ + 0.3} if not zr0_.is_empty else set()
        if malos and n_poda < 5:
            n_poda += 1
            ed_ = [e for e in edges if T.nk(e.coords[0]) in malos or T.nk(e.coords[-1]) in malos]
            poda = unary_union([e.buffer(0.5) for e in ed_]).intersection(ZRb)
            may = [q for g in may for q in lineas(g.difference(poda)) if q.length > 1.0]
            con = [q for g in con for q in lineas(g.difference(poda)) if q.length > 1.0]
            if esp.intersects(poda):
                pe_ = [q for q in lineas(esp.difference(poda)) if q.length > 1.0]
                pe_.sort(key=lambda q: q.distance(Point(acceso)))
                if not pe_:
                    raise TrazaInviable("la avenida de ingreso no cabe fuera de la franja del cauce")
                esp = pe_[0]
            continue
        if it_ - n_poda >= 3:
            break
        if "organico" not in red:
            break
        fm, dom, h, rmin = red["organico"]
        U = unary_union(edges)
        su = [g for g in may if g.length > 35 and U.distance(g.interpolate(0.5, normalized=True)) > 1.0]
        if not su:
            break
        for g in su:
            ln = T.trazar(g.interpolate(0.5, normalized=True).coords[0], fm, prep(dom), T.Obst(), h, rmin, 1e9)
            if len(ln) > 3:
                con += fuera_cauce(LineString(ln))

    restr = P.get("_restr") or []
    fed, zr = zona_federal(site, P), zona_restr(site, P)
    rr, re_ = P["radio_retorno"], P["radio_esquina"]

    def geometria(edges, finales):
        vias = []
        for e in edges:
            tp = tipo_fn(e)
            V, R = (VC, Rc) if tp == "C" else (VL, Rl)
            if tp == "A":
                vias.append(dict(geom=e, tipo=tp, R=Ra, arroyo=Ra - 2 * VC["banqueta"], jer="colectora"))
                continue
            vias.append(dict(geom=e, tipo=tp, R=R, arroyo=V["arroyo"], jer=V["jerarquia"]))
        glo = [Point(red["glorieta"][0]).buffer(red["glorieta"][1] + VL["banqueta"], 48)] if red.get("glorieta") else []
        vial = unary_union([v["geom"].buffer(v["R"] / 2) for v in vias] + [Point(c).buffer(rr, 32) for c in finales] + glo).intersection(site)
        lejos = vial.buffer(2.2 * re_)
        mz, isl = [], []
        for b in polis(site.difference(vial)):
            b2 = unary_union([b.buffer(-re_).buffer(re_, 16), b.difference(lejos)]).buffer(0)
            for g in polis(b2):
                if g.area >= L["area_min"]:
                    mz.append(g)
                elif g.area >= 12.0:
                    isl += [q for q in polis(g.difference(zr))] if not zr.is_empty else [g]  # lo que cae en la ribera es cesion de ribera o zona federal, no isleta
        islas[:] = [q for q in isl if q.area >= 12.0]
        return vias, mz

    islas = []
    banda_min, n_bandas = False, 0
    franja, franja_lin, franja_fin = Polygon(), [], set()
    bandas, ejes_s = Polygon(), []
    vias, manzanas = geometria(edges, finales)
    bruta = site.area

    def lotes_de(vias, manzanas, excl):
        MH = unary_union([m for i, m in enumerate(manzanas) if i not in excl]) if manzanas else Polygon()
        if not bandas.is_empty:
            MH = MH.difference(bandas)
        if not franja.is_empty:
            MH = MH.difference(franja)
        vial = site.difference(unary_union(manzanas + islas)) if manzanas else site
        fk = {T.nk(c) for c in finales}
        fr = []
        for v in vias:
            e = v["geom"]
            cola = T.nk(e.coords[0]) in fk or T.nk(e.coords[-1]) in fk
            if v["tipo"] == "L" or (v["tipo"] == "A" and P["lotes_en_afectacion"]) or (v["tipo"] == "C" and P["lotes_en_colectora"] and red["col_frente"]) \
                    or (v["tipo"] == "X" and ((not malla and P["lotes_en_ligas"]) or (malla and cola))):
                fr.append((e, v["R"]))
        fmul_, quita_, rem = {}, {}, []
        recto = P["retorno_lotes"] == "recto"
        idx_e = {id(v["geom"]): None for v in vias}
        for k_, (e_, _) in enumerate(fr):
            if id(e_) in idx_e:
                idx_e[id(e_)] = k_
        for c in finales:  # lotes del retorno
            ev = [v["geom"] for v in vias if T.nk(v["geom"].coords[0]) == T.nk(c) or T.nk(v["geom"].coords[-1]) == T.nk(c)]
            if not ev:
                continue
            e = ev[0]
            ini_ = T.nk(e.coords[0]) == T.nk(c)
            q = np.array(e.interpolate(min(6.0, e.length) if ini_ else max(e.length - 6.0, 0.0)).coords[0])
            if recto:
                # remate recto: lotes rectangulares de frente al retorno (lados paralelos, no abren hacia atras)
                cc_ = np.array(c)
                d_ = cc_ - q
                d_ /= (np.linalg.norm(d_) + 1e-12)
                n_ = np.array([-d_[1], d_[0]])
                pt2 = lambda x, y: tuple(cc_ + n_ * x + d_ * y)
                nl = int(P["retorno_lotes_n"])
                We, De = nl * L["frente"] / 2, rr + max(L["area_min"] / L["frente"], L["fondo"] - (rr - Rl / 2))
                nuevos = []
                xw = Rl / 2 + L["fondo"]
                gap = P["franja_servicio"] / 2 if T.nk(c) in franja_fin else 0.0
                for i in range(nl):
                    x0, x1 = -We + i * L["frente"], -We + (i + 1) * L["frente"]
                    x0, x1 = (x0 - gap, x1 - gap) if i < nl // 2 else (x0 + gap, x1 + gap)
                    if i == 0:
                        x0 = -xw
                    if i == nl - 1:
                        x1 = xw
                    g = Polygon([pt2(x0, 0), pt2(x1, 0), pt2(x1, De), pt2(x0, De)]).intersection(MH)
                    g = max(polis(g.buffer(0)), key=lambda z: z.area, default=None)
                    if g is None:
                        continue
                    f_ = g.boundary.intersection(vial.buffer(0.6)).length
                    if g.area >= L["area_min"] and f_ >= L["frente_min"] - 0.01 and g.area >= 0.75 * (x1 - x0) * (De - rr) * (0.5 if i in (0, nl - 1) else 1.0):
                        nuevos.append(dict(geom=g, frente=f_, via=-2, abanico=True))
                if nuevos:
                    rem += nuevos
                    k_ = idx_e.get(id(e))
                    if k_ is not None:
                        quita_[k_] = Polygon([pt2(-80, 0), pt2(80, 0), pt2(80, 120), pt2(-80, 120)])
                    continue
            th = math.atan2(q[1] - c[1], q[0] - c[0]) + np.linspace(0, 2 * math.pi, 41)
            fmul_[len(fr)] = P["frente_retorno_factor"]
            fr.append((LineString(np.c_[c[0] + rr / 2 * np.cos(th), c[1] + rr / 2 * np.sin(th)]), rr))
        MHl = MH.difference(unary_union([l["geom"].buffer(0.01) for l in rem])) if rem else MH
        lo = partir_grandes(lotificar(fr, MHl, L, P["fondo_max_factor"], fmul_, quita_), fr, L) if fr and not MHl.is_empty else []
        lo += rem
        nrec = 0
        if not zr.is_empty:
            vb, bu = vial.buffer(0.6), []
            for l in lo:
                if l["geom"].intersects(zr):
                    nrec += 1
                    g = max(polis(l["geom"].difference(zr)), key=lambda q: q.area, default=None)
                    if g is None:
                        continue
                    f_ = g.boundary.intersection(vb).length
                    if g.area < L["area_min"] or f_ < L["frente_min"]:
                        continue
                    l["geom"], l["frente"] = g, min(f_, l["frente"])
                bu.append(l)
            lo = bu
        for l in lo:
            l["area"] = l["geom"].area
        UL = unary_union([l["geom"].buffer(0.01) for l in lo]) if lo else Polygon()
        rs = polis(MH.difference(UL).difference(zr).buffer(-0.05).buffer(0.05)) if not MH.is_empty else []
        # los retazos chicos se anexan al lote colindante (lote irregular mas grande) en vez de quedar sin uso
        if lo and rs:
            tl = STRtree([l["geom"] for l in lo])
            queda = []
            for g in rs:
                if g.area >= P["residual_min_acd"]:
                    queda.append(g); continue
                best, bl = None, 1.0
                for j in tl.query(g.buffer(0.3)):
                    ln = g.buffer(0.15).intersection(lo[int(j)]["geom"].boundary).length
                    if ln > bl:
                        best, bl = int(j), ln
                u = None
                if best is not None:
                    ot = [lo[int(j)]["geom"] for j in tl.query(g.buffer(0.3)) if int(j) != best]
                    u = lo[best]["geom"].union(g.buffer(0.06)).intersection(MH)
                    if ot:
                        u = u.difference(unary_union(ot))
                    u = max(polis(u.buffer(0)), key=lambda q: q.area, default=None)
                if u is not None and u.geom_type == "Polygon" and u.area <= 1.6 * L["frente"] * L["fondo"]:
                    lo[best]["geom"] = Polygon(u.exterior) if u.interiors and sum(Polygon(r).area for r in u.interiors) < 2 else u
                    lo[best]["area"] = lo[best]["geom"].area
                    tl = STRtree([l["geom"] for l in lo])
                else:
                    queda.append(g)
            rs = queda
        return lo, rs, vial, MH, nrec

    if P["franja_servicio"] > 0 and not campo.plano and finales:
        ring = LineString(site.exterior.coords)
        ss_ = np.arange(0, ring.length, 5.0)
        zb = np.array([campo.z(*ring.interpolate(s_).coords[0]) for s_ in ss_])
        # el colector remata en el punto mas bajo del lindero que colinda con un parque (ahi cabe la planta de tratamiento)
        _, rs_pre, _, _, _ = lotes_de(vias, manzanas, set())
        parques = [g for g in rs_pre if g.area >= 1500.0]
        if parques:
            UP_ = unary_union(parques).buffer(-12.0).buffer(15.0)
            enp = np.array([UP_.contains(ring.interpolate(s_)) or UP_.distance(ring.interpolate(s_)) < 1.0 for s_ in ss_])
            if enp.any():
                zb = np.where(enp, zb, 1e9)
        sT = float(ss_[int(zb.argmin())])
        for c in finales:
            ev = [v["geom"] for v in vias if T.nk(v["geom"].coords[0]) == T.nk(c) or T.nk(v["geom"].coords[-1]) == T.nk(c)]
            if not ev:
                continue
            e = ev[0]
            ini_ = T.nk(e.coords[0]) == T.nk(c)
            otro = e.coords[-1] if ini_ else e.coords[0]
            zmx = max(campo.z(*e.interpolate(t_, normalized=True).coords[0]) for t_ in np.linspace(0, 1, 25))
            if zmx - campo.z(*c) < P["franja_desnivel"]:
                continue  # esta cerrada escurre hacia su entronque: no necesita franja
            q = np.array(e.interpolate(min(6.0, e.length) if ini_ else max(e.length - 6.0, 0.0)).coords[0])
            d_ = np.array(c) - q
            d_ /= (np.linalg.norm(d_) + 1e-12)
            h = LineString([tuple(c), tuple(np.array(c) + d_ * 400)]).intersection(ring)
            pts = [g for g in getattr(h, "geoms", [h]) if not g.is_empty and g.geom_type == "Point"]
            if not pts:
                continue
            pb = min(pts, key=lambda g: g.distance(Point(c)))
            if pb.distance(Point(c)) > P["franja_alcance"]:
                continue
            sb = ring.project(pb)
            a_, b_ = min(sb, sT), max(sb, sT)
            c1 = substring(ring, a_, b_)
            c2 = LineString(list(substring(ring, b_, ring.length).coords) + list(substring(ring, 0, a_).coords)[1:]) if (ring.length - (b_ - a_)) > 1 else c1
            cam = c1 if c1.length <= c2.length else c2
            co = list(cam.coords)
            if math.dist(co[0], pb.coords[0]) > math.dist(co[-1], pb.coords[0]):
                co = co[::-1]
            franja_fin.add(T.nk(c))
            franja_lin.append(LineString([tuple(c), pb.coords[0]] + co[1:]))
        if franja_lin:
            fw = P["franja_servicio"]
            # la franja corre por dentro del predio, pegada al lindero
            franja = unary_union([g.buffer(fw, cap_style="flat") for g in franja_lin]).intersection(site).intersection(site.boundary.buffer(fw).union(
                unary_union([LineString(g.coords[:2]).buffer(fw / 2, cap_style="flat") for g in franja_lin])))
            franja = franja.difference(fed)
    _, rs0, _, _, _ = lotes_de(vias, manzanas, set())
    obj_tot = P["cesion_pct"] / 100 * bruta
    obj_acd = max(0.0, obj_tot - sum(g.area for g in rs0 if g.area >= P["residual_min_acd"]) - zr.difference(fed).area)
    # --- cesion en franjas verdes de calle a calle, alineadas entre manzanas para formar un sendero continuo
    if red.get("marco") is not None and P["senderos_pct"] > 0 and manzanas:
        G_, N_, S_, t0_, t1_, s0_, s1_ = red["marco"]
        UM = unary_union(manzanas).difference(zr)

        def pt_(sv, tv):
            i = min(max(int(np.searchsorted(S_, sv)), 1), len(S_) - 1)
            f = (sv - S_[i - 1]) / max(S_[i] - S_[i - 1], 1e-9)
            return (G_[i - 1] + (G_[i] - G_[i - 1]) * f) + tv * N_[i]

        nb_ = nb_fix or max(1, int(round((s1_ - s0_) / P["sendero_cada"])))
        n_bandas = nb_
        pos_ = [s0_ + (j + 0.5) * (s1_ - s0_) / nb_ for j in range(nb_)]

        def bandas_de(w):
            return unary_union([Polygon([pt_(sc - w / 2, t0_), pt_(sc - w / 2, t1_), pt_(sc + w / 2, t1_), pt_(sc + w / 2, t0_)]).buffer(0)
                                for sc in pos_]).intersection(UM)

        obj_b = max(P["senderos_pct"] / 100 * bruta, obj_acd) if obj_b_fix is None else obj_b_fix
        lo_, hi_ = P["sendero_lotes_min"] * L["frente"], 80.0  # cada franja mide al menos dos lotes de frente
        banda_min = bandas_de(lo_).area >= obj_b
        for _ in range(30):
            md_ = (lo_ + hi_) / 2
            if bandas_de(md_).area < obj_b:
                lo_ = md_
            else:
                hi_ = md_
        bandas = bandas_de(hi_)
        ejes_s = [g for sc in pos_ for g in lineas(LineString([pt_(sc, t0_), pt_(sc, t1_)]).intersection(site)) if g.length > 10]
        obj_acd = 0.0  # la cesion ya no se toma por manzanas completas
    # semilla del area de cesion
    cu = P["cesion_ubicacion"]
    if isinstance(cu, (list, tuple)):
        seed = Point(cu)
    elif red.get("seed") and cu == "auto":
        seed = Point(red["seed"])  # el parque remata el eje de ingreso
    elif not zr.is_empty and cu in ("auto", "restriccion"):
        seed = zr.centroid
    else:
        seed = site.representative_point() if not site.contains(site.centroid) else site.centroid
    util = [m.difference(zr) for m in manzanas]
    orden = sorted(range(len(manzanas)), key=lambda i: manzanas[i].distance(seed) + 0.05 * manzanas[i].centroid.distance(seed))
    acd_i, acum = [], 0.0
    for i in orden:
        a = util[i].area
        if acum + a <= obj_acd * 1.01:
            acd_i.append(i); acum += a
        elif acum >= obj_acd * 0.6:
            break
    # quitar calles que quedan con cesion a ambos lados
    if acd_i:
        UA = unary_union([manzanas[i] for i in acd_i])
        quitar = []
        for k, e in enumerate(edges):
            if tipo_fn(e) in ("C", "A") or e.length < 4:
                continue
            p = np.array(e.interpolate(0.5, normalized=True).coords[0])
            q = np.array(e.interpolate(min(e.length, e.length / 2 + 1)).coords[0]) - p
            n = np.array([-q[1], q[0]]) / (np.linalg.norm(q) + 1e-12)
            lad = [Point(p + s * n * (Rl / 2 + 3)) for s in (1, -1)]
            en = [UA.contains(x) for x in lad]
            if all(en) or (any(en) and not all(site.contains(x) for x in lad)):
                quitar.append(k)
        if quitar:
            rest = [e for k, e in enumerate(edges) if k not in quitar]
            e2, f2, _ = T.depurar(rest, acceso, lmin_cola, lmaxr, tipo_dep, anclas)
            f2 = [c for c in f2 if site.exterior.distance(Point(c)) > 1.5]
            if sum(e.length for e in e2) >= 0.97 * sum(e.length for e in rest):
                edges, finales = e2, f2
                vias, manzanas = geometria(edges, finales)
                AM = UA.buffer(Rl / 2 + 1.5)
                acd_i = [i for i, m in enumerate(manzanas) if AM.contains(m.representative_point())]
    acd = [manzanas[i].difference(zr) for i in acd_i]
    for i, v in enumerate(vias):
        v["id"] = "V%02d" % (i + 1); v["long"] = v["geom"].length
        v["pend"] = T.pend_max(campo, v["geom"]); v["radio"] = T.radio_min(v["geom"])
    arroyo = unary_union([v["geom"].buffer(v["arroyo"] / 2) for v in vias]
                         + [Point(c).buffer(max(rr - VL["banqueta"], 1.0), 32) for c in finales]
                         + ([Point(red["glorieta"][0]).buffer(red["glorieta"][1], 48)] if red.get("glorieta") else [])).intersection(site)
    crudo = arroyo
    arroyo = arroyo.buffer(re_, 12).buffer(-re_, 12).intersection(site)  # radio de giro en las esquinas
    # donde dos vias se juntan en angulo cerrado, la cuna entre arroyos no es via: queda como isleta verde
    cunas = [g for g in polis(arroyo.difference(crudo).buffer(-0.3).buffer(0.3)) if g.area > 15.0]
    if cunas:
        arroyo = arroyo.difference(unary_union(cunas))
    islas_v = cunas
    if islas:
        arroyo = arroyo.difference(unary_union(islas))
    lotes, resid, vial, MH, n_rec = lotes_de(vias, manzanas, set(acd_i))
    # paramento de la calle (engrosado unos cm) para medir el frente real de cada lote, y tope de superficie de lote
    calle = unary_union([v["geom"].buffer(v["R"] / 2) for v in vias] + [Point(c).buffer(rr, 32) for c in finales]
                        + ([Point(red["glorieta"][0]).buffer(red["glorieta"][1] + VL["banqueta"], 48)] if red.get("glorieta") else []))
    vpar = vial.intersection(calle.buffer(re_ + 1.0)).buffer(0.12)
    nomL = L["frente"] * L["fondo"]
    amax_l = max(P["lote_area_max_factor"] * nomL, 2 * L["area_min"])
    # los 10 m despues de la ribera son area de cesion (no se construye, pero cuenta)
    calleS = calle.intersection(site)
    ribera_ = zr.difference(fed).difference(calleS) if not zr.is_empty else Polygon()
    acd += [g for g in polis(ribera_.buffer(-0.02).buffer(0.02)) if g.area > 2.0]
    acd += [g for g in polis(bandas) if g.area > 5.0]
    if not franja.is_empty:
        acd += [g for g in polis(franja.intersection(unary_union(manzanas)).difference(bandas).difference(zr)) if g.area > 2.0]
    a_bandas = sum(g.area for g in polis(bandas))
    obj_acd = obj_tot - sum(g.area for g in islas) - sum(g.area for g in islas_v)
    # residuales grandes cuentan como cesion; luego completar con lotes cercanos a la semilla
    acd += [g for g in resid if g.area >= P["residual_min_acd"]]
    resid = [g for g in resid if 2.0 < g.area < P["residual_min_acd"]]
    a_acd = sum(g.area for g in acd)
    if a_acd < obj_acd and lotes:
        ref = unary_union(acd) if acd else seed
        lotes.sort(key=lambda l: l["geom"].distance(ref) + 0.02 * l["geom"].distance(seed))
        while lotes and a_acd < obj_acd:
            l = lotes.pop(0); acd.append(l["geom"]); a_acd += l["area"]
    # comercial: lotes mas cercanos al acceso
    cb, a_cb, obj_cb = [], 0.0, P["comercial_pct"] / 100 * bruta
    if obj_cb > 0 and lotes:
        pa = Point(acceso)
        lotes.sort(key=lambda l: l["geom"].distance(pa))
        while lotes and a_cb < obj_cb:
            l = lotes.pop(0); cb.append(l["geom"]); a_cb += l["area"]

    for l in lotes:
        rp = l["geom"].representative_point()
        l["cota"] = float(campo.z(rp.x, rp.y))
    ptar, inu, cc, am = [], [], [], []
    # --- cero residual: cada retazo se integra a la cesion, al lote colindante o queda como isleta verde
    if resid:
        tl = STRtree([l["geom"] for l in lotes]) if lotes else None
        UA_ = unary_union(acd) if acd else Polygon()
        for g in resid:
            if not UA_.is_empty and g.distance(UA_) < 0.8:
                acd.append(g); continue
            best, bl = None, 0.3
            if tl is not None:
                for j in tl.query(g.buffer(0.4)):
                    ln = g.buffer(0.2).intersection(lotes[int(j)]["geom"].boundary).length
                    if ln > bl:
                        best, bl = int(j), ln
            if best is not None:
                ot = [lotes[int(j)]["geom"] for j in tl.query(g.buffer(0.4)) if int(j) != best]
                u = lotes[best]["geom"].union(g.buffer(0.06)).buffer(0)
                if ot:
                    u = u.difference(unary_union(ot))
                u = max(polis(u.difference(vial.buffer(-0.05))), key=lambda q: q.area, default=None)
                if u is not None:
                    lotes[best]["geom"] = Polygon(u.exterior) if u.interiors and sum(Polygon(r_).area for r_ in u.interiors) < 2 else u
                    lotes[best]["area"] = lotes[best]["geom"].area
                    continue
            islas.append(g)
        resid = []
    # --- casa club: una por grupo de casas, al fondo de la calle y pegada a area verde
    # regla de Pablo: una casa club por cada 80 viviendas en H4 y H3 y por cada 40 en H2 y H1; en otros estados se aplica por equivalencia
    # con la superficie minima de lote del tipo (hasta 220 m2 equivale a H4/H3; mayor, a H2/H1)
    cada = P["casa_club_cada"] or (80 if ZONAS[P["zona"]]["sup"] <= 220.0 else 40)
    ncc = len(lotes) // cada if (cada > 0 and P["casa_club"]) else 0
    if ncc:
        VERDE = unary_union(acd + ([zr] if not zr.is_empty else []))
        C_ = np.array([l["geom"].centroid.coords[0] for l in lotes])
        if ncc > 1:
            from scipy.cluster.vq import kmeans2
            _, lab = kmeans2(C_, ncc, minit="++", seed=1)
        else:
            lab = np.zeros(len(lotes), int)
        F = np.array(finales) if finales else None
        dv = np.array([l["geom"].distance(VERDE) if not VERDE.is_empty else 1e9 for l in lotes])
        df = np.min(np.linalg.norm(C_[:, None, :] - F[None, :, :], axis=2), axis=1) if F is not None else np.full(len(lotes), 1e9)
        # regular: casi rectangular, con frente completo a la calle (entra un vehiculo de servicio) y sin ser abanico de retorno
        reg = np.array([(not l.get("abanico")) and l["frente"] >= L["frente"] - 0.05 and l["area"] >= 0.95 * L["frente"] * L["fondo"]
                        and l["area"] / l["geom"].minimum_rotated_rectangle.area >= 0.85 for l in lotes])
        qc = []
        VB = VERDE.buffer(0.5) if not VERDE.is_empty else None
        nomA = L["frente"] * L["fondo"]
        # contacto de cada lote con el area de cesion (m de lindero compartido)
        ct = np.array([l["geom"].boundary.intersection(VB).length if (VB is not None and dv[i] < 0.6) else 0.0 for i, l in enumerate(lotes)])
        apto = np.array([l["frente"] >= L["frente_min"] - 0.05 and 0.9 * L["area_min"] <= l["area"] <= 3 * nomA for l in lotes])
        sep = P["casa_club_sep"]
        cents = [C_[lab == j].mean(0) for j in range(ncc) if (lab == j).any()]
        for cj in cents:
            dsel = np.min(np.linalg.norm(C_[:, None, :] - C_[qc][None, :, :], axis=2), axis=1) if qc else np.full(len(lotes), 1e9)
            dj = np.linalg.norm(C_ - cj, axis=1)
            pool = None
            libre = np.ones(len(lotes), bool)
            libre[qc] = False
            # la colindancia con cesion manda sobre la separacion entre casas club: solo si ningun lote toca area verde se toma uno regular
            for msk in ((ct >= 8) & apto & (dsel >= sep), (ct >= 4) & apto & (dsel >= sep), (ct >= 4) & apto & (dsel >= 0.6 * sep), (ct > 0.5) & (dsel >= 0.5 * sep),
                        (ct >= 4) & apto & libre, (ct > 0.5) & libre, reg & (dsel >= sep), reg & libre, libre, np.ones(len(lotes), bool)):
                if msk.any():
                    pool = np.where(msk)[0]
                    break
            # cerca de sus casas, con el mayor lindero posible hacia el area verde
            qc.append(int(pool[(dj[pool] - 4.0 * np.minimum(ct[pool], 25.0)).argmin()]))
        cc = [lotes[k]["geom"] for k in qc]
        lotes = [l for k, l in enumerate(lotes) if k not in set(qc)]
    # --- planta de tratamiento: dentro de la cesion, en el punto mas bajo y sin colindar con casas
    UA_ = unary_union([x.buffer(0.02) for x in acd]).buffer(-0.02) if acd else Polygon()
    ULh = unary_union([l["geom"] for l in lotes] + cc) if lotes else Polygon()
    if P["ptar"] and not UA_.is_empty:
        mnx, mny, mxx, mxy = UA_.bounds
        gx, gy = np.meshgrid(np.arange(mnx, mxx, 6.0), np.arange(mny, mxy, 6.0))
        rp_ = math.sqrt(P["ptar_m2"] / math.pi)
        UAp = UA_.difference(zr) if not zr.is_empty else UA_  # la franja del cauce es cesion pero no recibe construccion
        ok = shapely.contains_xy(UAp.buffer(-min(rp_, 6.0)), gx, gy)
        cx_, cy_ = gx[ok], gy[ok]
        if len(cx_):
            dl = shapely.distance(ULh, shapely.points(cx_, cy_)) if not ULh.is_empty else np.full(len(cx_), 1e9)
            lim = rp_ + 15.0
            sel = dl >= lim if (dl >= lim).any() else dl >= np.percentile(dl, 90)
            zz = np.array([campo.z(x_, y_) for x_, y_ in zip(cx_[sel], cy_[sel])])
            if franja_lin:  # la planta queda donde remata el colector de la franja de servicio
                pT = franja_lin[0].coords[-1]
                zz = zz + 1.0 * np.hypot(cx_[sel] - pT[0], cy_[sel] - pT[1])
            k = int(zz.argmin())
            g_ = Point(cx_[sel][k], cy_[sel][k]).buffer(rp_, 32).intersection(UAp)
            ptar = polis(g_)
            UA_ = UA_.difference(g_.buffer(0.01))
    # --- infraestructura (transformadores, carcamos): pastillas sobre el frente de la cesion, lejos de las casas
    if P["infra_pct"] > 0 and not UA_.is_empty:
        pad_a = max(L["frente"] * L["fondo"], 100.0)
        npad = min(12, max(1, math.ceil(P["infra_pct"] / 100 * bruta / pad_a)))
        cs = [ln.interpolate(s_).coords[0] for ln in lineas(UA_.boundary.intersection(vial.buffer(0.8))) for s_ in np.arange(4.0, ln.length, 8.0)]
        cs = [c for c in cs if ULh.is_empty or Point(c).distance(ULh) >= 10.0]
        if not zr.is_empty:  # ninguna pastilla dentro de la franja del cauce
            cs = [c for c in cs if zr.distance(Point(c)) > 1.0]
        if cs:
            A_ = np.array(cs)
            esc = [int(np.argmax([Point(c).distance(ULh) if not ULh.is_empty else 0 for c in cs]))]
            while len(esc) < min(npad, len(cs)):
                dmin = np.min(np.linalg.norm(A_[:, None, :] - A_[esc][None, :, :], axis=2), axis=1)
                if dmin.max() < 25.0:
                    break
                esc.append(int(dmin.argmax()))
            rpad = math.sqrt(2 * pad_a / math.pi)
            for i in esc:
                g_ = max(polis(Point(cs[i]).buffer(rpad, 24).intersection(UA_).difference(zr)), key=lambda q: q.area, default=None)
                if g_ is not None and g_.area > max(20.0, 0.25 * math.pi * rpad * rpad):  # ni astillas ni medias lunas
                    inu.append(g_); UA_ = UA_.difference(g_.buffer(0.01))
    # ningun lote queda pegado a una pastilla de infraestructura: el lote mal logrado se suma a ella, o la pastilla se retira; tope de superficie
    if inu:
        tope = P["infra_max_pct"] / 100 * bruta
        inu.sort(key=lambda g: -g.area)
        nuevos_inu = []
        for g in inu:
            toca = [j for j, l in enumerate(lotes) if l["geom"].distance(g) < 0.3 and l["geom"].boundary.intersection(g.buffer(0.3)).length >= 4.0]
            a_ex = sum(lotes[j]["area"] for j in toca)
            usado = sum(x.area for x in nuevos_inu)
            if usado + g.area + a_ex <= tope and len(toca) <= 2:
                if toca:
                    u = unary_union([g.buffer(0.05)] + [lotes[j]["geom"].buffer(0.05) for j in toca]).buffer(-0.05)
                    nuevos_inu += polis(u)
                    lotes = [l for j, l in enumerate(lotes) if j not in set(toca)]
                else:
                    nuevos_inu.append(g)
            else:
                UA_ = UA_.union(g.buffer(0.01))  # se retira la pastilla: vuelve a ser area verde
        inu = nuevos_inu
        ULh = unary_union([l["geom"] for l in lotes] + cc) if lotes else Polygon()
    # --- cesion exacta: franjas + ribera + parques + isletas + planta = porcentaje de cesion; nada verde queda fuera de ella
    acd = [g for g in polis(UA_) if g.area > 1.0]
    a_verde = sum(g.area for g in islas) + sum(g.area for g in islas_v)
    obj_c = max(0.0, obj_tot - sum(g.area for g in ptar) - a_verde)
    tot = sum(g.area for g in acd)
    exc0 = tot - obj_c
    if tot < obj_c and lotes:
        ref = unary_union(acd) if acd else seed
        lotes.sort(key=lambda l: l["geom"].distance(ref))
        while lotes and tot < obj_c:
            l = lotes.pop(0); acd.append(l["geom"]); tot += l["area"]
        acd = polis(unary_union([x.buffer(0.02) for x in acd]).buffer(-0.02))
        tot = sum(g.area for g in acd)
    if tot > obj_c:
        exc, keep = tot - obj_c, []
        prot = unary_union([bandas, franja, zr.difference(fed)]).buffer(0.01)
        fuera = [q for g in acd for q in polis(g.difference(prot)) if q.area > 0.5]
        dentro = [q for g in acd for q in polis(g.intersection(prot)) if q.area > 0.5]
        ULx = unary_union([l["geom"] for l in lotes]).buffer(0.3) if lotes else Polygon()
        # sale primero lo que colinda con lotes (se les integra); las franjas y la ribera al final
        for g in sorted(fuera, key=lambda q: (not q.intersects(ULx), q.area)) + sorted(dentro, key=lambda q: q.area):
            if exc <= 0.05:
                keep.append(g)
            elif g.area <= exc:
                am.append(g); exc -= g.area
            else:
                p1, p2 = cortar_area(g, exc)
                am += polis(p1); keep += polis(p2); exc = 0.0
        acd = keep
    # el excedente no es cesion ni area comun: se vuelve habitacional (lote nuevo si tiene frente, o se integra al lote vecino)
    n_integ, n_macro = 0, 0
    if am:
        vb = vial.buffer(0.6)
        nom_ = L["frente"] * L["fondo"]

        def colocar(g):
            g = g.buffer(0)
            f_, fl_ = frente_real(g, vpar) if g.geom_type == "Polygon" else (0.0, None)
            if L["area_min"] <= g.area <= 4 * nom_ and g.boundary.intersection(vb).length >= L["frente_min"]:
                pz = [(g, f_)] if (g.area <= amax_l or fl_ is None) else None
                if pz is None and f_ >= 2 * L["frente_min"]:  # pieza grande con frente: sale en varios lotes, no en uno de mas
                    pz = partir_lote(g, fl_, f_, vpar, L, nom_)
                for q, fq in pz or [(g, f_)]:  # si no se pudo partir entra entera; la depuracion final la recorta o la reporta
                    rp = q.representative_point()
                    lotes.append(dict(geom=q, frente=fq, via=-1, abanico=False, area=q.area, cota=float(campo.z(rp.x, rp.y))))
                return True
            best, bl = None, 0.5
            for j, l in enumerate(lotes):
                if l["geom"].distance(g) < 0.3:
                    ln = g.buffer(0.2).intersection(l["geom"].boundary).length
                    if ln > bl and l["area"] + g.area <= 4 * nom_:
                        best, bl = j, ln
            if best is None:
                return False
            ot_ = [l2["geom"] for j2, l2 in enumerate(lotes) if j2 != best and l2["geom"].distance(g) < 0.3]
            u = lotes[best]["geom"].union(g.buffer(0.06)).buffer(0)
            if ot_:
                u = u.difference(unary_union(ot_))
            u = max(polis(u.difference(vial.buffer(-0.05))), key=lambda q: q.area)
            lotes[best]["geom"] = Polygon(u.exterior) if u.interiors and sum(Polygon(r_).area for r_ in u.interiors) < 2 else u
            lotes[best]["area"] = lotes[best]["geom"].area
            return True

        deuda = 0.0
        for g in am:
            if colocar(g):
                n_integ += 1
            elif g.area < P["residual_min_acd"]:
                acd.append(g); deuda += g.area  # retazo aislado: se queda verde y se compensa en otra parte
            else:
                resid.append(g); n_macro += 1  # zona sin calle que la sirva: falta un tren; no se disfraza de lote ni de cesion
        for _ in range(12):  # compensar: se recorta la misma superficie de cesion que si colinda con lotes
            if deuda <= 0.5:
                break
            ULx = unary_union([l["geom"] for l in lotes]).buffer(0.3)
            cand = sorted([g for g in acd if g.area > deuda + 30 and g.intersects(ULx) and not g.intersects(prot.buffer(-0.5))],
                          key=lambda g: -g.buffer(0.3).intersection(ULx).area)
            hecho = False
            for g in cand[:6]:
                p1, p2 = cortar_area(g, min(deuda, 120.0))
                for x, y in ((p1, p2), (p2, p1)):
                    xs = polis(x)
                    if len(xs) == 1 and abs(xs[0].area - min(deuda, 120.0)) < 5 and colocar(xs[0]):
                        acd.remove(g); acd += polis(y); deuda -= xs[0].area; hecho = True
                        break
                if hecho:
                    break
            if not hecho:
                break
        am = []
    # --- amenidades en comodato: sendero perimetral, cancha y arbolado en las areas verdes mayores
    from shapely.affinity import rotate
    from shapely.geometry import box
    amen = dict(canchas=[], senderos=[], arboles=[], estac=[], ejes=list(ejes_s))
    if not bandas.is_empty:  # estacionamiento dentro de la misma cesion, sobre el frente de calle de cada franja
        vb_ = vial.buffer(P["estac_fondo"])
        UA2 = unary_union(acd) if acd else Polygon()
        for g in polis(bandas.intersection(vb_).intersection(UA2)):
            if g.area > 25:
                amen["estac"].append(g)
    for g in sorted(acd + am, key=lambda q: -q.area)[:6]:
        for q in polis(g.buffer(-5.0))[:1]:
            if q.area > 150:
                amen["senderos"].append(LineString(q.exterior.coords))
        core = g.buffer(-14.0)
        if not core.is_empty:
            c = core.representative_point()
            rc_ = list(g.minimum_rotated_rectangle.exterior.coords)
            e1_, e2_ = np.array(rc_[1]) - rc_[0], np.array(rc_[2]) - rc_[1]
            u_ = e1_ if np.linalg.norm(e1_) >= np.linalg.norm(e2_) else e2_
            an_ = math.atan2(u_[1], u_[0])
            uu = np.array([math.cos(an_), math.sin(an_)])
            for kq in (0, 1, -1, 2, -2):
                cx_, cy_ = c.x + uu[0] * 26 * kq, c.y + uu[1] * 26 * kq
                rect = rotate(box(cx_ - 10, cy_ - 5, cx_ + 10, cy_ + 5), an_, origin=(cx_, cy_), use_radians=True)
                if g.buffer(-3.0).contains(rect) and not any(rect.distance(x) < 8 for x in ptar + inu):
                    amen["canchas"].append(rect)
                if sum(1 for r_ in amen["canchas"] if g.contains(r_.centroid)) >= 3:
                    break
    UC_ = unary_union(amen["canchas"] + ptar + inu + amen["estac"]) if (amen["canchas"] or ptar or inu or amen["estac"]) else Polygon()
    for g in acd + am:
        q = g.buffer(-3.0)
        if q.is_empty:
            continue
        mnx, mny, mxx, mxy = q.bounds
        gx, gy = np.meshgrid(np.arange(mnx, mxx, 13.0), np.arange(mny, mxy, 13.0))
        gx = gx + (np.indices(gx.shape)[0] % 2) * 6.5
        ok = shapely.contains_xy(q, gx, gy)
        amen["arboles"] += [(x_, y_) for x_, y_ in zip(gx[ok], gy[ok]) if UC_.is_empty or not UC_.contains(Point(x_, y_))]
    # puente peatonal donde una calle remata contra la franja del cauce
    puentes = []
    if not zr.is_empty:
        for c in finales:
            if zr.distance(Point(c)) > rr + 6:
                continue
            ev = [v["geom"] for v in vias if T.nk(v["geom"].coords[0]) == T.nk(c) or T.nk(v["geom"].coords[-1]) == T.nk(c)]
            if not ev:
                continue
            e = ev[0]
            ini_ = T.nk(e.coords[0]) == T.nk(c)
            q = np.array(e.interpolate(min(8.0, e.length) if ini_ else max(e.length - 8.0, 0.0)).coords[0])
            d_ = np.array(c) - q
            d_ /= (np.linalg.norm(d_) + 1e-12)
            ray = LineString([tuple(np.array(c) + d_ * rr), tuple(np.array(c) + d_ * 90)])
            sg_ = [g for g in lineas(ray.intersection(zr.buffer(1.0)))]
            if sg_:
                g = min(sg_, key=lambda x: x.distance(Point(c)))
                fin_ = np.array(max(g.coords, key=lambda x: math.dist(x, c))) + d_ * 3
                if site.contains(Point(fin_)):
                    puentes.append(LineString([tuple(np.array(c) + d_ * rr), tuple(fin_)]))

    def fundir(gs):
        return [g for g in polis(unary_union([x.buffer(0.02) for x in gs]).buffer(-0.02))] if gs else []

    if lotes:  # ningun lote encima de otro ni de casa club, comercio o cesion
        tq = STRtree([l["geom"] for l in lotes])
        OT = unary_union(cc + cb + acd + ptar + inu) if (cc or cb or acd or ptar or inu) else Polygon()
        for i, l in enumerate(lotes):
            g = l["geom"]
            for j in tq.query(g):
                j = int(j)
                if j > i and g.intersection(lotes[j]["geom"]).area > 0.01:
                    g = g.difference(lotes[j]["geom"])
            if not OT.is_empty and g.intersection(OT).area > 0.01:
                g = g.difference(OT)
            if g is not l["geom"]:
                g = max(polis(g.buffer(0)), key=lambda q: q.area, default=l["geom"])
                l["geom"], l["area"] = g, g.area
    # --- depuracion final: frente real (cuerda sobre el paramento), lotes bajo el frente minimo, lotes de mas y pedacitos de cesion
    n_fus, n_part, n_cch, n_cch_q, n_reub, n_rec_g = 0, 0, 0, 0, 0, 0

    def unir(g1, g2, r_=0.06):
        u = max(polis(unary_union([g1.buffer(r_), g2.buffer(r_)]).buffer(-r_)) or polis(unary_union([g1, g2]).buffer(0)) or [g1], key=lambda q: q.area)
        return Polygon(u.exterior) if u.interiors and sum(Polygon(x).area for x in u.interiors) < 2 else u

    # ningun uso invade el derecho de via ni sale del predio: las uniones con holgura dejan astillas de centimetros que inflan la superficie del lote
    DOMf = site.difference(vial).difference(zr).buffer(0)  # lotes, comercio y casa club: ni calle ni zona federal ni su franja
    DOMa = unary_union([site.difference(vial).difference(fed), ribera_]).buffer(0)  # la cesion si ocupa la franja de la ribera

    def al_dominio(g):
        if g.is_valid and g.difference(DOMf).area <= 0.005:
            return g
        q = max(polis(g.buffer(0).intersection(DOMf)), key=lambda z: z.area, default=None)
        return q if (q is not None and q.area >= 0.97 * g.area) else g

    for l in lotes:
        l["geom"] = al_dominio(l["geom"])
        l["area"] = l["geom"].area
        l["frente"], l["_fl"] = frente_real(l["geom"], vpar)
    for _ in range(3):  # el lote que no alcanza el frente o la superficie minimos se fusiona con el vecino con el que comparte mas lindero
        bajos = [i for i, l in enumerate(lotes) if l["frente"] < L["frente_min"] - 0.01 or l["area"] < L["area_min"] - 0.01]
        if not bajos:
            break
        fuera_, tq = set(), STRtree([l["geom"] for l in lotes])
        for i in bajos:
            if i in fuera_:
                continue
            gb = lotes[i]["geom"].buffer(0.2)
            vec = sorted(((gb.intersection(lotes[int(j)]["geom"].boundary).length, int(j)) for j in tq.query(gb) if int(j) != i and int(j) not in fuera_), reverse=True)
            for ln, j in vec:
                if ln < 2.0:
                    break
                u = unir(lotes[i]["geom"], lotes[j]["geom"])
                f_, fl_ = frente_real(u, vpar)
                if f_ >= L["frente_min"] - 0.01 and u.area >= lotes[j]["area"] + 0.9 * lotes[i]["area"] and u.area >= L["area_min"]:
                    lotes[j].update(geom=u, area=u.area, frente=f_, _fl=fl_, abanico=bool(lotes[j].get("abanico") and lotes[i].get("abanico")))
                    fuera_.add(i); n_fus += 1
                    break
        if not fuera_:
            break
        lotes = [l for i, l in enumerate(lotes) if i not in fuera_]
    def sacar_lote(a_, lejos):
        """Toma de un parque con frente a calle un lote nuevo de superficie a_, pegado a una hilera de lotes; devuelve (k, lote, resto) o None."""
        ULx = unary_union([l["geom"] for l in lotes]).buffer(0.3)
        prot_ = unary_union([bandas, franja, zr.difference(fed)] + [x.buffer(1.5) for x in franja_lin] + list(ptar) + list(inu)).buffer(0.5)
        for k in sorted(range(len(acd)), key=lambda k: -acd[k].area):
            g = acd[k]
            if g.geom_type != "Polygon" or g.area < a_ + max(P["cesion_min_poligono"], 30.0) or g.distance(lejos) < 1.0:
                continue
            for p_, r_ in (cortar_area(g, a_), cortar_area(g, g.area - a_)[::-1]):
                if p_.geom_type != "Polygon" or r_.geom_type != "Polygon" or p_.area < 0.6 * p_.minimum_rotated_rectangle.area:
                    continue
                f_, fl_ = frente_real(p_, vpar)
                if f_ < L["frente_min"] or p_.buffer(0.3).intersection(ULx.boundary).length < 3.0 or p_.intersects(prot_):
                    continue  # ni sobre senderos, franja de servicio o ribera
                rp = p_.representative_point()
                return k, dict(geom=p_, frente=f_, _fl=fl_, via=-1, abanico=False, area=p_.area, cota=float(campo.z(rp.x, rp.y))), r_
        return None

    for i in [i for i, l in enumerate(lotes) if l["frente"] < L["frente_min"] - 0.01]:
        # sin frente y sin vecino con quien fusionarse: el lote pasa a cesion y la misma superficie sale de un parque como lote nuevo con frente a calle
        if not (L["area_min"] <= lotes[i]["area"] <= amax_l):
            continue
        sl = sacar_lote(lotes[i]["area"], lotes[i]["geom"])
        if sl:
            acd[sl[0]] = sl[2]
            acd.append(lotes[i]["geom"])
            lotes[i] = sl[1]
            n_reub += 1

    def partir_de_mas(lotes):
        """El lote de mas con frente suficiente (completo o su tramo recto, si es de esquina) se parte en lotes validos con frente a la misma calle."""
        nv_, n_ = [], 0
        for l in lotes:
            pz = None
            if l["area"] > amax_l and not l.get("abanico"):
                if l.get("_fl") is None:
                    l["frente"], l["_fl"] = frente_real(l["geom"], vpar)
                pz = partir_lote(l["geom"], l["_fl"], l["frente"], vpar, L, nomL)
            if pz:
                n_ += 1
                for q, f_ in pz:
                    rp = q.representative_point()
                    nv_.append(dict(l, geom=q, area=q.area, frente=f_, _fl=None, abanico=False, cota=float(campo.z(rp.x, rp.y))))
            else:
                nv_.append(l)
        return nv_, n_

    lotes, n_part = partir_de_mas(lotes)
    if P["lote_excedente_a_cesion"]:
        # el lote de mas que no se puede partir cede su fondo excedente a la cesion colindante; la misma superficie sale de un parque como lote nuevo con frente a calle
        for i in sorted(range(len(lotes)), key=lambda i: -lotes[i]["area"]):
            l = lotes[i]
            E_ = l["area"] - amax_l
            if E_ < L["area_min"]:
                break
            g, hecho = l["geom"], False
            for k in range(len(acd)):
                if acd[k].distance(g) > 0.3 or g.buffer(0.3).intersection(acd[k].boundary).length < 3.0:
                    continue
                for p_, r_ in (cortar_area(g, E_), cortar_area(g, g.area - E_)[::-1]):
                    if p_.geom_type != "Polygon" or r_.geom_type != "Polygon" or p_.buffer(0.3).intersection(acd[k].boundary).length < 3.0:
                        continue
                    f_, fl_ = frente_real(r_, vpar)
                    if f_ < min(l["frente"], L["frente"]) - 0.01 or f_ < L["frente_min"]:
                        continue
                    sl = sacar_lote(p_.area, g)
                    if not sl or sl[0] == k:
                        continue
                    acd[sl[0]] = sl[2]
                    acd[k] = unir(acd[k], p_, 0.05)
                    l.update(geom=r_, area=r_.area, frente=f_, _fl=fl_)
                    lotes.append(sl[1])
                    n_rec_g += 1; hecho = True
                    break
                if hecho:
                    break
    n_canje, a_canje, k_canje = 0, 0.0, 0
    if P["sin_servir_a_cesion"] and resid and acd and lotes:
        # canje: la zona sin calle se vuelve area verde y la misma superficie sale de parques con frente a calle, en lotes validos
        for g in sorted(resid, key=lambda q: -q.area):
            k = max(1, int(round(g.area / nomL)))
            while k > 1 and g.area / k < L["area_min"]:
                k -= 1
            while g.area / k > amax_l:
                k += 1
            if not (L["area_min"] <= g.area / k <= amax_l):
                continue
            bak_, nuevos_ = list(acd), []
            for _ in range(k):
                sl = sacar_lote(g.area / k, g)
                if not sl:
                    break
                acd[sl[0]] = sl[2]
                lotes.append(sl[1]); nuevos_.append(sl[1])
            if len(nuevos_) == k:
                acd.append(g)
                resid = [q for q in resid if q is not g]
                n_canje, a_canje, k_canje = n_canje + 1, a_canje + g.area, k_canje + k
                continue
            hecho_ = False
            if nuevos_:  # canje parcial: pasa a cesion solo la superficie que si se pudo reponer con lotes
                a_n = sum(l["area"] for l in nuevos_)
                p1, p2 = cortar_area(g, a_n)
                if p1.geom_type == "Polygon" and abs(p1.area - a_n) < 1.0 and len(polis(p2)) >= 1:
                    acd.append(p1)
                    resid = [q for q in resid if q is not g] + [q for q in polis(p2) if q.area > 2.0]
                    n_canje, a_canje, k_canje, hecho_ = n_canje + 1, a_canje + p1.area, k_canje + len(nuevos_), True
            if not hecho_:
                acd[:] = bak_
                lotes = [l for l in lotes if not any(l is q for q in nuevos_)]
    cmin_ = P["cesion_min_poligono"]
    if cmin_ > 0 and acd:  # los poligonos de cesion que se tocan son uno solo
        A0 = sum(g.area for g in acd)
        acd_b = [g for g in polis(unary_union([x.buffer(0.03) for x in acd]).buffer(-0.03)) if g.area > 0.2]
        if abs(A0 - sum(g.area for g in acd_b)) < 0.00002 * bruta:
            acd = acd_b
    if cmin_ > 0 and acd and lotes and any(g.area < cmin_ for g in acd):
        # pedacitos de cesion aislados: se integran al lote vecino y la misma superficie se repone recortando un lote grande que colinde con un parque
        A0 = sum(g.area for g in acd)
        lot_b, cb_b = [dict(l) for l in lotes], list(cb)
        chicos = [g for g in acd if g.area < cmin_]
        acd_b = [g for g in acd if g.area >= cmin_]
        queda_ = []
        for g in chicos:
            gb, best, bl = g.buffer(0.25), None, 1.0
            for j, l in enumerate(lot_b):
                if l["geom"].distance(g) < 0.25 and l["area"] + g.area <= amax_l:
                    ln = gb.intersection(l["geom"].boundary).length
                    if ln > bl:
                        best, bl = j, ln
            if best is None:
                jc = max(range(len(cb_b)), key=lambda j: gb.intersection(cb_b[j].boundary).length, default=None)
                if jc is not None and gb.intersection(cb_b[jc].boundary).length > 1.0:
                    cb_b[jc] = unir(cb_b[jc], g, 0.13)  # colinda con comercio: se le integra
                else:
                    queda_.append(g)
                continue
            u = unir(lot_b[best]["geom"], g, 0.13)
            lot_b[best].update(geom=u, area=u.area)
        D = A0 - sum(g.area for g in acd_b) - sum(g.area for g in queda_)
        hecho = D <= 0.5
        if not hecho and acd_b:
            tq = STRtree(acd_b)
            for j in sorted(range(len(lot_b)), key=lambda j: -lot_b[j]["area"]):
                l = lot_b[j]
                if l["area"] - D < max(nomL, L["area_min"]):
                    break
                g = l["geom"]
                for k in tq.query(g.buffer(0.3)):
                    k = int(k)
                    if g.buffer(0.3).intersection(acd_b[k].boundary).length < 3.0:
                        continue
                    for p_, r_ in (cortar_area(g, D), cortar_area(g, g.area - D)[::-1]):
                        if p_.geom_type != "Polygon" or r_.geom_type != "Polygon" or p_.buffer(0.3).intersection(acd_b[k].boundary).length < 2.0:
                            continue
                        f_, _ = frente_real(r_, vpar)
                        if f_ < max(L["frente_min"], min(l["frente"], L["frente"])) - 0.01:
                            continue
                        l.update(geom=r_, area=r_.area)
                        acd_b[k] = unir(acd_b[k], p_, 0.05)
                        hecho = True
                        break
                    if hecho:
                        break
                if hecho:
                    break
        if hecho and len(queda_) < len(chicos) and abs(A0 - sum(g.area for g in acd_b) - sum(g.area for g in queda_)) < 0.00005 * bruta:
            n_cch, n_cch_q = len(chicos) - len(queda_), len(queda_)
            acd, lotes, cb = acd_b + queda_, lot_b, cb_b
        else:
            n_cch_q = len(chicos)
    # la casa club que perdio su colindancia con la cesion (el verde vecino se volvio lote al cerrar el porcentaje) se cambia
    # por el lote apto mas cercano que si colinde; el sitio anterior vuelve a ser lote
    n_cc_mov = 0
    if cc and acd and lotes:
        UAv = unary_union([x.buffer(0) for x in acd]).buffer(0.5)
        lmin_cc = P["casa_club_lindero_min"]
        for ic, g in enumerate(cc):
            if g.boundary.intersection(UAv).length >= lmin_cc:
                continue
            f_g, _ = frente_real(g, vpar)
            if f_g < L["frente_min"] - 0.01 or g.area < L["area_min"]:
                continue  # el sitio actual no sirve como lote: se deja y se reporta
            cand = []
            for j, l in enumerate(lotes):
                if l.get("abanico") or not (L["area_min"] <= l["area"] <= 2.0 * nomL) or l["geom"].distance(UAv) > 0.01:
                    continue
                ct_ = l["geom"].boundary.intersection(UAv).length
                f_l, _ = frente_real(l["geom"], vpar)
                if ct_ >= lmin_cc and f_l >= L["frente_min"] - 0.01 and all(l["geom"].distance(o) > 0.5 * P["casa_club_sep"] for k_, o in enumerate(cc) if k_ != ic):
                    cand.append((l["geom"].distance(g) - 2.0 * min(ct_, 25.0), j))
            if not cand:
                continue
            j = min(cand)[1]
            rp = g.representative_point()
            cc[ic] = lotes[j]["geom"]
            lotes[j] = dict(geom=g, frente=f_g, _fl=None, via=-1, abanico=False, area=g.area, cota=float(campo.z(rp.x, rp.y)))
            n_cc_mov += 1
    # segunda pasada: los lotes que crecieron al recibir retazos o que quedaron de mas tras los canjes con la cesion
    for l in lotes:
        if l["area"] != l["geom"].area:
            l["area"], l["_fl"] = l["geom"].area, None
    lotes, n_p2 = partir_de_mas(lotes)
    n_part += n_p2
    # ningun uso invade el derecho de via ni sale del predio (las uniones con holgura dejan astillas de centimetros)
    for l in lotes:
        l["geom"] = al_dominio(l["geom"])
    cc, cb = [al_dominio(g) for g in cc], [al_dominio(g) for g in cb]
    acd = [q for g in acd for q in polis((g if g.is_valid else g.buffer(0)).intersection(DOMa)) if q.area > 0.2]
    # ningun poligono de cesion bajo el minimo: el retazo que corto la planta de tratamiento se le suma (sigue siendo cesion); el aislado queda como isleta verde
    if cmin_ > 0:
        gr_a = [g for g in acd if g.area >= cmin_]
        for g in [g for g in acd if g.area < cmin_]:
            jp = next((j for j, q in enumerate(ptar) if q.distance(g) < 0.3), None)
            jg = next((j for j, q in enumerate(gr_a) if q.distance(g) < 0.3 and q.buffer(0.3).intersection(g.boundary).length > 1.0), None)
            if jg is not None:
                gr_a[jg] = unir(gr_a[jg], g, 0.16)
            elif jp is not None:
                ptar[jp] = unir(ptar[jp], g, 0.05)
            else:
                islas.append(g)
        acd = gr_a
    for l in lotes:
        l["area"] = round(l["geom"].area, 2)  # la superficie del lote se fija aqui a dos decimales: es la misma en todos los cuadros
        l["frente"], fl_ = frente_real(l["geom"], vpar)
        l["fondo"] = fondo_real(l["geom"], fl_)
        l.pop("_fl", None)
    cuerdas = [l["frente"] for l in lotes if l.get("abanico")]

    cb = fundir(cb)
    sr_ = lambda gs: round(sum(round(g.area, 2) for g in gs), 2)  # suma de superficies ya redondeadas, como las suma el cuadro
    a_isl = sr_(islas)
    Z = ZONAS[P["zona"]]
    # manzana = grupo de lotes contiguos limitado por calles o areas verdes; el eje de cada cerrada se prolonga para separar las hileras
    cortes = []
    for c in finales:
        ev = [v["geom"] for v in vias if T.nk(v["geom"].coords[0]) == T.nk(c) or T.nk(v["geom"].coords[-1]) == T.nk(c)]
        if ev:
            e = ev[0]
            q = np.array(e.interpolate(min(6.0, e.length) if T.nk(e.coords[0]) == T.nk(c) else max(e.length - 6.0, 0.0)).coords[0])
            d_ = np.array(c) - q
            d_ /= (np.linalg.norm(d_) + 1e-12)
            cortes.append(LineString([tuple(np.array(c)), tuple(np.array(c) + d_ * 400)]).buffer(0.35))
    UMz = unary_union([l["geom"].buffer(0.2) for l in lotes] + ([bandas.buffer(0.4)] if not bandas.is_empty else [])) if lotes else Polygon()  # la franja verde no parte la manzana
    if cortes:
        UMz = UMz.difference(unary_union(cortes))
    comp = [g for g in polis(UMz) if g.area > 20]
    comp.sort(key=lambda g: (-round(g.centroid.y / 40.0), g.centroid.x))
    tm = STRtree(comp) if comp else None
    for l in lotes:
        rp = l["geom"].representative_point()
        hit = [int(j) for j in tm.query(l["geom"])] if tm is not None else []
        l["mz"] = (max(hit, key=lambda j: comp[j].intersection(l["geom"]).area) + 1) if hit else 0
        l["pend"] = float(np.hypot(*campo.grad(rp.x, rp.y)) * 100)
    cuenta = {}
    for l in lotes:
        cuenta[l["mz"]] = cuenta.get(l["mz"], 0) + 1
    grandes = [m for m, n_ in cuenta.items() if n_ >= P["manzana_min_lotes"] and m > 0]
    if grandes:  # los grupos de pocos lotes (remates, esquinas) se suman a la manzana vecina
        for l in lotes:
            if l["mz"] not in grandes:
                l["mz"] = min(grandes, key=lambda m: comp[m - 1].distance(l["geom"]))
    ren = {m: i + 1 for i, m in enumerate(sorted({l["mz"] for l in lotes}))}
    lotes.sort(key=lambda l: (ren[l["mz"]], round(l["geom"].centroid.y, 0), l["geom"].centroid.x))
    cnt = {}
    for l in lotes:
        l["mz"] = ren[l["mz"]]
        cnt[l["mz"]] = cnt.get(l["mz"], 0) + 1
        l["num"] = "M%02d-L%02d" % (l["mz"], cnt[l["mz"]])
    a_af = unary_union([v["geom"].buffer(v["R"] / 2) for v in vias if v["tipo"] == "A"]).intersection(site).area if afl else 0.0
    a_cun = sr_(islas_v)
    a_pt, a_am = sr_(ptar), sr_(am)
    bruta = round(bruta, 2)
    a_h, a_acd, a_cb = round(sum(l["area"] for l in lotes), 2), round(sr_(acd) + a_pt + a_isl + a_cun, 2), sr_(cb)
    a_r = round(fed.difference(calleS).area + a_af, 2)  # zona federal que no queda bajo un puente declarado
    a_in, a_cc = sr_(inu), sr_(cc)
    a_res = sr_(resid)
    # comprobacion final: nada dentro de la zona federal ni de su franja, salvo el puente declarado
    inv_ = {}
    if not zr.is_empty:
        decl_ = unary_union([q.buffer(Rc / 2 + 0.3, cap_style="flat") for q in cruces_decl]) if cruces_decl else Polygon()
        for nom_, gs_ in (("vialidad y retornos", [calleS.difference(decl_)]), ("lotes", [l["geom"] for l in lotes]), ("comercio", cb), ("casa club", cc),
                          ("infraestructura", inu), ("planta de tratamiento", ptar)):
            a_ = sum(g.intersection(zr).area for g in gs_ if not g.is_empty)
            if a_ > 0.5:
                inv_[nom_] = a_
    a_inv = round(sum(inv_.values()), 2)
    a_pte = round(calleS.intersection(fed).area - inv_.get("vialidad y retornos", 0.0), 2) if (cruces_decl and not fed.is_empty) else 0.0
    UAc = unary_union(acd) if acd else Polygon()
    a_fr = UAc.intersection(bandas).area if not bandas.is_empty else 0.0
    a_rib = UAc.intersection(zr.difference(fed)).difference(bandas).area if not zr.is_empty else 0.0
    a_v = round(bruta - a_h - a_cb - a_acd - a_r - a_in - a_cc - a_am - a_res, 2)  # la vialidad es el complemento: no queda residual
    res = dict(afectacion=a_af, traza=etiqueta, bruta=bruta, restriccion=a_r, habitacional=a_h, vialidad=a_v, comercial=a_cb, cesion=a_acd, infra=a_in, casa_club=a_cc,
               verde_vial=a_isl + a_cun, ces_franjas=a_fr, ces_ribera=a_rib, ces_parques=a_acd - a_pt - a_isl - a_cun - a_fr - a_rib, comun=a_am, ptar=a_pt, residual=a_res, lotes=len(lotes),
               long_vial=sum(v["long"] for v in vias), retornos=len(finales), sec_colectora=Rc, sec_local=Rl,
               invade_restriccion=a_inv, puentes_vehiculares=len(cruces_decl), puente_m2=max(a_pte, 0.0))
    # observaciones
    obs = []
    for nom, V, R in (("Colectora", VC, Rc), ("Local", VL, Rl)):
        J = JERARQ[V["jerarquia"]]
        if R < J["dv"] - 0.01:
            obs.append("%s: seccion de %.2f m menor al derecho de via minimo de %.2f m para vialidad %s (Reglamento Estatal de Zonificacion de Jalisco, cuadro 46)." % (nom, R, J["dv"], V["jerarquia"]))
        if V["banqueta"] < 2.5 or V["lados_banqueta"] < 2:
            obs.append("%s: banqueta de %.2f m en %d lado(s); la NOM-004-SEDATU-2023 pide 2.50 m minimo en via terciaria (3.30 m en secundaria). Confirmar con el municipio o el regimen de condominio." % (nom, V["banqueta"], V["lados_banqueta"]))
    if L["frente"] < Z["frente"] or L["frente"] * L["fondo"] < Z["sup"]:
        obs.append("Lote tipo de %.2f x %.2f m no cumple %s (frente minimo %.2f m, superficie minima %.2f m2)." % (L["frente"], L["fondo"], rotulo_zona(P), Z["frente"], Z["sup"]))
    for v in vias:
        J = JERARQ[v["jer"]]
        if v["radio"] < J["radio"] - 0.5:
            obs.append("%s (%s): radio minimo %.0f m menor a %.0f m." % (v["id"], v["jer"], v["radio"], J["radio"]))
    if not zr.is_empty:
        cr = [v["id"] for v in vias if any(v["geom"].intersects(r) for r in restr)]
        obs.append("Franja de restriccion de %.1f m por lado: %d lotes recortados o eliminados; ninguna calle ni retorno se traza dentro de la zona federal ni de su franja.%s" % (
            P["franja_restriccion"], n_rec,
            (" Cruce declarado: %d puente(s) vehicular(es) en %s, porque el cauce parte el predio; ocupan %.2f m2 de zona federal y requieren proyecto hidraulico y permiso de la autoridad del agua."
             % (len(cruces_decl), ", ".join(cr) or "la avenida", a_pte)) if cruces_decl else ""))
        if inv_:
            obs.append("ATENCION, zona federal y franja de %.0f m: quedan %.2f m2 ocupados (%s). No se admite: corregir el trazo o mover la marca de SALIDA; esta traza se castiga en el puntaje." % (
                P["franja_restriccion"], a_inv, "; ".join("%s %.2f m2" % kv for kv in inv_.items())))
    fr_ = [l["frente"] for l in lotes]
    if fr_:
        bj_ = [l["num"] for l in lotes if l["frente"] < L["frente_min"] - 0.01]
        obs.append("Frentes: lote tipo %.2f m (minimo %s %.2f m); frente menor del plano %.2f m, medido como cuerda sobre el paramento; %d lotes bajo el minimo%s." % (
            L["frente"], rotulo_zona(P), Z["frente"], min(fr_), len(bj_), (": " + ", ".join(bj_[:12]) + (" y otros" if len(bj_) > 12 else "")) if bj_ else ""))
    ch_ = [l["num"] for l in lotes if l["area"] < L["area_min"] - 0.01]
    if ch_:
        obs.append("Superficie: %d lotes bajo el minimo de %.0f m2 de %s: %s%s." % (len(ch_), L["area_min"], rotulo_zona(P), ", ".join(ch_[:12]), " y otros" if len(ch_) > 12 else ""))
    if n_fus or n_part or n_reub:
        obs.append("Depuracion de lotes: %d lotes sin frente o superficie minimos se fusionaron con su vecino, %d sin frente ni vecino se reubicaron con frente a calle (su sitio paso a cesion) y %d lotes mayores a %.0f m2 se partieron en lotes con frente propio." % (n_fus, n_reub, n_part, amax_l))
    if n_rec_g:
        obs.append("Lotes de mas sin frente para partirse: a %d se les recorto el fondo excedente, que paso a la cesion colindante; la misma superficie salio de un parque con frente a calle como %d lotes nuevos (la cesion no cambia)." % (n_rec_g, n_rec_g))
    gr_ = sorted([l for l in lotes if l["area"] > amax_l + 1.0], key=lambda l: -l["area"])
    if gr_:
        obs.append("Lotes mayores a %.0f m2 (%.2f veces el lote tipo): %d; el mayor es %s con %.2f m2. Su frente no alcanza para partirlos en dos lotes de %.2f m (esquinas del remate de retorno o lotes irregulares): %s%s." % (
            amax_l, P["lote_area_max_factor"], len(gr_), gr_[0]["num"], gr_[0]["area"], L["frente_min"], ", ".join(l["num"] for l in gr_[:12]), " y otros" if len(gr_) > 12 else ""))
    fo_ = sorted([l for l in lotes if l.get("fondo", 0) > P["lote_fondo_max"]], key=lambda l: -l["fondo"])
    if fo_:
        obs.append("Lotes con fondo mayor a %.0f m: %d; el mayor es %s con %.2f m." % (P["lote_fondo_max"], len(fo_), fo_[0]["num"], fo_[0]["fondo"]))
    if n_cch or n_cch_q:
        obs.append("Cesion: %d poligonos menores a %.0f m2 se integraron al lote o comercio vecino y su superficie se repuso junto a un parque (la cesion no cambia); %d no tenian vecino y quedaron como isleta verde o sumados a la planta de tratamiento (siguen contando)." % (n_cch, cmin_, n_cch_q))
    if cuerdas:
        obs.append("Lotes en retorno: %d, cuerda de acceso vehicular minima %.2f m y media %.2f m (se pide al menos el frente minimo de %.2f m)." % (
            len(cuerdas), min(cuerdas), float(np.mean(cuerdas)), Z["frente"]))
    if acd:
        from shapely.ops import nearest_points
        vb_c = vial.buffer(0.6)
        UAj = polis(unary_union([x.buffer(0.3) for x in acd]))  # poligonos de cesion contiguos cuentan como uno
        sf_c = [g for g in UAj if g.area >= max(cmin_, 60.0) and g.boundary.intersection(vb_c.buffer(0.3)).length < P["cesion_frente_min"]]
        if not zr.is_empty:  # la franja de proteccion al otro lado del cauce no es parque: no pide acceso
            sf_c = [g for g in sf_c if g.intersection(zr).area < 0.9 * g.area]
        priv_ = unary_union([l["geom"] for l in lotes] + cb + cc + inu + ptar) if (lotes or cb or cc) else Polygon()
        con_p, con_s, sin_a = [], [], []
        for g in sf_c:
            if any(g.distance(Point(q.coords[-1])) < 4.0 or g.distance(Point(q.coords[0])) < 4.0 for q in puentes):
                con_p.append(g); continue  # ya llega un puente peatonal
            a_, b_ = nearest_points(g.buffer(-0.5) if not g.buffer(-0.5).is_empty else g, calleS)
            paso = LineString([a_.coords[0], b_.coords[0]])
            if paso.length <= P["franja_alcance"] and (priv_.is_empty or paso.intersection(priv_).length < 0.3):
                if not fed.is_empty and paso.intersects(fed):
                    puentes.append(paso); con_p.append(g)  # puente peatonal declarado sobre el cauce
                else:
                    amen["ejes"].append(paso); con_s.append(g)  # sendero peatonal por area verde
            else:
                sin_a.append(g)
        if con_p or con_s:
            obs.append("Cesion sin frente a calle pero con acceso peatonal declarado: %d poligono(s), %.2f m2 (%d por puente peatonal sobre el cauce, %d por sendero en area verde). "
                       "No tienen acceso vehicular; el puente es obra en zona federal y requiere permiso de la autoridad del agua. Confirmar con el municipio que la acepta como cesion." % (
                           len(con_p) + len(con_s), sum(g.area for g in con_p + con_s), len(con_p), len(con_s)))
        if sin_a:
            obs.append("Cesion sin frente a calle y sin acceso: %d poligono(s) con %.2f m2 quedan detras de lotes o del lindero, con menos de %.0f m de frente a la vialidad y sin paso libre para un sendero; "
                       "el municipio suele pedir acceso por via publica: prever un andador o canjear su posicion." % (len(sin_a), sum(g.area for g in sin_a), P["cesion_frente_min"]))
    if str((P.get("_norma") or {}).get("estado") or P.get("estado") or "jalisco").lower() == "jalisco" and a_acd > 0:
        # informativo: Pablo fija que todo lo verde cuenta en la cesion; aqui solo se avisa lo que un municipio podria no computar segun normas/jalisco.json
        um_ = P["cesion_umbral_no_computa"]
        ch_c = [g for g in polis(unary_union([x.buffer(0.05) for x in acd]).buffer(-0.05)) if g.area < um_] if acd else []
        a_ch = sum(g.area for g in ch_c) + a_isl + a_cun
        a_rb = UAc.intersection(zr).area if not zr.is_empty else 0.0
        a_ch -= sum(g.intersection(zr).area for g in ch_c) if not zr.is_empty else 0.0
        no_c = a_ch + a_rb + a_pt
        if no_c > 1.0:
            obs.append("Informativo (Jalisco, normas/jalisco.json, lista 'no_computa_cesion'): el programa cuenta todo lo verde en la cesion (%.2f m2, %.2f %%). Un municipio podria no computar %.2f m2: "
                       "poligonos e isletas menores de %.0f m2, %.2f m2; franja de proteccion del cauce, %.2f m2; planta de tratamiento, %.2f m2. Sin ellos la cesion quedaria en %.2f m2 (%.2f %% del area bruta). "
                       "Confirmarlo con el municipio antes del tramite; el calculo no se modifica." % (
                           a_acd, 100 * a_acd / bruta, no_c, um_, a_ch, a_rb, a_pt, a_acd - no_c, 100 * (a_acd - no_c) / bruta))
    if cc:
        UAo = unary_union(acd + list(islas)).buffer(0.5) if (acd or islas) else Polygon()
        sin_v = sum(1 for g in cc if UAo.is_empty or g.boundary.intersection(UAo).length < 2.0)
        if n_cc_mov:
            obs.append("Casa club: %d se reubicaron en un lote que colinda con la cesion (su sitio original perdio el area verde vecina al cerrar el porcentaje de cesion)." % n_cc_mov)
        if sin_v:
            obs.append("Casa club: %d de %d no colindan con area de cesion (ningun lote apto la toca en su zona); reubicar a mano junto a un parque o franja verde." % (sin_v, len(cc)))
    if n_canje:
        obs.append("Zonas sin calle: %d zona(s) con %.2f m2 no pudieron servirse con calle; pasaron a cesion (area verde al fondo) y la misma superficie salio de parques con frente a calle como %d lotes nuevos. "
                   "La cesion no cambia, pero pierde frente a calle. Para dejarlas como zona sin servir: sin_servir_a_cesion = false." % (n_canje, a_canje, k_canje))
    if n_integ or resid:
        obs.append("Para no rebasar la cesion, %d retazos verdes se integraron al lote vecino y %d zonas quedaron sin calle que las sirva (%.2f m2): requieren un tren adicional." % (n_integ, len(resid), a_res))
    if campo.plano:
        obs.append("El DXF no trae curvas ni cotas con elevacion: se trazo como terreno plano.")
    dens = len(lotes) / (bruta / 1e4)
    if dens > Z["dens"]:
        obs.append("Densidad de %.1f viviendas/ha rebasa el maximo de %d para %s." % (dens, Z["dens"], rotulo_zona(P)))
    if not zr.is_empty:
        vial = vial.difference(zr.difference(calleS)).buffer(0)
    return dict(puentes_viales=cruces_decl, site=site, campo=campo, vias=vias, vial=vial, arroyo=arroyo, manzanas=manzanas, lotes=lotes, acd=acd, cb=cb, inu=inu, ptar=ptar, cc=cc,
                am=am, amen=amen, fed=fed, exc=exc0, a_bandas=a_bandas if not bandas.is_empty else 0.0, banda_min=banda_min, n_bandas=n_bandas, franja_lin=franja_lin,
                glorieta=red.get("glorieta"), islas=list(islas) + list(islas_v), puentes=puentes, resid=resid, zr=zr, finales=finales, acceso=acceso, obs=obs, res=res, P=P)


# Parametros de rasantes y terracerias (se declaran junto a su funcion). kv_* en None: el K minimo de curva vertical sale de la tabla de la SCT
# segun la velocidad de proyecto (planos.KV_SCT); si se captura un numero, manda lo capturado. Lo marcado "supuesto" lo confirma el proyectista.
DEF.update({"kv_cresta": None, "kv_columpio": None, "kv_cresta_avenida": None, "kv_columpio_avenida": None,
            "vel_local": 30.0, "vel_avenida": 40.0,  # supuesto: velocidad de proyecto (km/h) por tipo de calle
            "despalme": 0.20, "abundamiento": 1.25, "compactacion": 0.90,  # supuestos: despalme (m), m3 sueltos por m3 en banco, m3 compactos por m3 en banco
            "quiebre_tol": 0.5, "meseta_largo": 6.0,  # supuestos: quiebre en cruce que no pide curva (%) y meseta antes de la avenida (m)
            # pavimento con el que se mide la caja de las terracerias del resumen: empedrado, adoquin, asfalto, concreto o hibrido, y geocelda
            # "base", "subbase" o "no". En None se usa el de planos.DEF; conviene poner aqui el mismo que en los parametros de planos.
            "pavimento": None, "geocelda": None,
            "bombeo": None})  # bombeo de la avenida (%) con el que la calle local empata a su guarnicion; en None, el de planos.DEF


def rasantes(S):
    """Rasante de toda la red con pendiente maxima por jerarquia, equilibrando corte y relleno:
    promedio de las envolventes superior e inferior de pendiente limitada sobre el terreno natural.
    Dentro de cada tramo: una o dos pendientes, sin bordos ni columpios, pendiente minima obligada (pend_min) y curva vertical
    con el K minimo en el quiebre. La pendiente minima se obliga en TODOS los tramos levantando cruces (terraplen), nunca bajandolos. Las terracerias salen de planos.terracerias (a subrasante), la misma funcion de planos y memorias."""
    import planos as PLN
    campo, P, ds = S["campo"], S["P"], 5.0
    idx, X, lk, tr = {}, [], [], []
    for v in S["vias"]:
        e = v["geom"]
        n = max(1, int(round(e.length / ds)))
        g = JERARQ[v["jer"]]["pend"] / 100
        ids = []
        for i in range(n + 1):
            c = e.interpolate(i * e.length / n).coords[0]
            k = T.nk(c) if i in (0, n) else (id(v), i)
            if k not in idx:
                idx[k] = len(X); X.append(c)
            ids.append(idx[k])
        for a, b in zip(ids, ids[1:]):
            lk.append((a, b, g * e.length / n))
        tr.append((ids, e.length / n))
    zt = np.array([campo.z(*c) for c in X])
    # --- rasante por tangentes: cada tramo es una pendiente uniforme (o dos) entre sus extremos; sin bordos ni columpios
    import heapq
    nod = {}
    for v, (ids, d) in zip(S["vias"], tr):
        nod.setdefault(ids[0], []).append((ids[-1], v)); nod.setdefault(ids[-1], []).append((ids[0], v))
    zn = {i: float(zt[i]) for i in nod}
    arcos = [(ids[0], ids[-1], JERARQ[v["jer"]]["pend"] / 100 * v["geom"].length) for v, (ids, d) in zip(S["vias"], tr)]

    def limitar():
        U = dict(zn); Lw = dict(zn)
        for _ in range(400):
            ch = False
            for a_, b_, m in arcos:
                if U[a_] > U[b_] + m + 1e-9: U[a_] = U[b_] + m; ch = True
                if U[b_] > U[a_] + m + 1e-9: U[b_] = U[a_] + m; ch = True
                if Lw[a_] < Lw[b_] - m - 1e-9: Lw[a_] = Lw[b_] - m; ch = True
                if Lw[b_] < Lw[a_] - m - 1e-9: Lw[b_] = Lw[a_] - m; ch = True
            if not ch:
                break
        for i in zn:
            zn[i] = (U[i] + Lw[i]) / 2

    limitar()
    # Empate de las calles locales con la avenida. Del eje de la avenida a su guarnicion manda el bombeo de la avenida. La calle que BAJA desde
    # la avenida sigue esa superficie hasta la guarnicion y de ahi sale con una sola curva vertical dentro de la calle (PCV en la guarnicion),
    # siempre bajando: no queda punto bajo. La calle que SUBE desde la avenida no se empata a la guarnicion porque eso haria un punto bajo:
    # conserva su tangente desde el eje y el quiebre contra el bombeo se reporta con su valor.
    b_ = float(P["bombeo"] if P.get("bombeo") is not None else PLN.DEF["bombeo"]) / 100
    lmin_l = PLN.kv_vial(P, False)[2]
    arr_av = {}
    for v, (ids, d) in zip(S["vias"], tr):
        if v["tipo"] == "C":
            for i in (ids[0], ids[-1]):
                arr_av[i] = max(arr_av.get(i, 0.0), min(v.get("arroyo", v["R"]), v["R"]) / 2)
    ext_v = {id(v): (ids[0], ids[-1], len(ids) - 1, d) for v, (ids, d) in zip(S["vias"], tr)}

    def emp_geo(v_, nodo):
        """(media seccion de arroyo de la avenida, muestras hasta la guarnicion, muestras de media curva, paso) del empate del tramo v_ en ese cruce;
        None si el tramo es de la avenida, el cruce no esta sobre ella o el tramo es demasiado corto para empatar."""
        a_, b2_, n_, d_ = ext_v[id(v_)]
        if v_["tipo"] == "C" or nodo not in arr_av or nodo not in (a_, b2_) or a_ == b2_:
            return None
        kg = max(1, int(round(arr_av[nodo] / d_)))
        hk = max(1, int(math.ceil(lmin_l / 2 / d_ - 1e-9)))
        if n_ < kg + 2 * hk + 3:
            return None
        return arr_av[nodo], kg, hk, d_
    # cadenas de nodos de paso (grado 2): la calle sube o baja en un solo sentido entre sus extremos
    vistos = set()
    for i0 in [i for i in nod if len(nod[i]) != 2]:
        for j, _v in nod[i0]:
            cad, ant, act = [i0], i0, j
            while len(nod[act]) == 2 and act not in cad:
                cad.append(act)
                sig = [w for w, _ in nod[act] if w != ant]
                if not sig:
                    break
                ant, act = act, sig[0]
            cad.append(act)
            key = (min(cad[0], cad[-1]), max(cad[0], cad[-1]), len(cad))
            if key in vistos or len(cad) < 3:
                continue
            vistos.add(key)
            z = np.array([zn[i] for i in cad])
            z = np.clip(z, min(z[0], z[-1]), max(z[0], z[-1]))
            z = np.maximum.accumulate(z) if z[0] <= z[-1] else np.minimum.accumulate(z)
            for i, zz_ in zip(cad[1:-1], z[1:-1]):
                zn[i] = float(zz_)
    # puntos bajos sin salida: se rellenan hasta donde escurren hacia la avenida o hacia un retorno con franja de servicio
    sal = {i for v, (ids, d) in zip(S["vias"], tr) if v["tipo"] == "C" for i in (ids[0], ids[-1])}
    for g_ in (S.get("franja_lin") or []):
        k = T.nk(g_.coords[0])
        if k in idx and idx[k] in nod:
            sal.add(idx[k])
    if sal and P["rasante_sin_columpios"]:
        # Pendiente minima OBLIGADA en todos los tramos: los cruces se fijan de abajo hacia arriba desde las salidas; cada cruce queda arriba de TODOS
        # sus vecinos ya fijados por lo menos la pendiente minima por la longitud del tramo (no solo del vecino por el que le llego el agua).
        # Nunca se baja un cruce: lo que falta de desnivel se da con terraplen, que se acepta y se reporta.
        pmn_ = P["pend_min"] / 100

        def pide(i, j, v_):
            """Desnivel minimo para que el cruce j quede arriba del cruce i con la pendiente minima en el tramo v_. Si j esta sobre la avenida y el
            tramo es una calle local, la calle baja desde la guarnicion de la avenida con su curva de empate: el desnivel se mide desde el PIV."""
            L_ = v_["geom"].length
            e_ = emp_geo(v_, j)
            if e_ is None:
                return pmn_ * L_ + 1e-6
            sj = e_[3] * (e_[1] + e_[2])  # distancia del eje de la avenida al PIV del empate
            return pmn_ * (L_ - sj) + b_ * sj + 1e-6
        cand = {i: float("inf") for i in nod}
        for i in sal:
            cand[i] = zn[i]
        pq = [(cand[i], i) for i in sal]
        heapq.heapify(pq)
        fijo = {}
        while pq:
            zz_, i = heapq.heappop(pq)
            if i in fijo or zz_ < cand[i] - 1e-12:
                continue
            fijo[i] = zz_
            for j, _v in nod[i]:
                if j in fijo:
                    continue
                nz = max(zn[j], zz_ + pide(i, j, _v))
                if cand[j] == float("inf") or nz > cand[j]:
                    cand[j] = nz; heapq.heappush(pq, (nz, j))
        sube = max([fijo[i] - zn[i] for i in fijo] or [0.0])
        if sube > P["rasante_nivelacion_max"]:
            S["obs"].append("Rasantes: para dar la pendiente minima de %.1f %% un cruce se levanta %.1f m sobre la rasante equilibrada; revisar si conviene otra salida pluvial o mover la traza." % (P["pend_min"], sube))
        for i, zz_ in fijo.items():
            zn[i] = zz_
    zr = zt.copy()
    pmn = P["pend_min"] / 100

    def disena(sx, ztv, za, zb, gmx, kc_, ks_, lmin_, m0, m1):
        """Rasante entre dos puntos fijos: una tangente, o dos con su curva vertical cuando eso ahorra terracerias. m0 y m1 son las longitudes ya
        ocupadas en cada extremo por la curva de empate con la avenida. Devuelve (cotas, PIV o None, curva o None, pendiente minima posible)."""
        n_ = len(sx) - 1
        Lg = float(sx[-1])
        recta = za + (zb - za) * sx / max(Lg, 1e-9)
        mejor, cmej, piv = recta, float(np.abs(recta - ztv).sum()), None
        sg_ = 1.0 if zb >= za else -1.0
        pok = bool(abs(zb - za) >= pmn * Lg - 1e-9)  # el desnivel alcanza para dar la pendiente minima sin columpio ni bordo
        if Lg >= P["rasante_piv_min"] and n_ >= 6:  # un punto de inflexion (dos pendientes) cuando ahorra terracerias
            for k in range(3, n_ - 2):
                s_ = sx[k]
                lo_, hi_ = min(za, zb), max(za, zb)
                if pok:  # pendiente minima obligada en las dos tangentes, en el sentido del tramo
                    q1, q2 = za + sg_ * pmn * s_, zb - sg_ * pmn * (Lg - s_)
                    lo_, hi_ = min(q1, q2), max(q1, q2)
                zp = float(np.clip(ztv[k], lo_, hi_))
                zp = float(np.clip(zp, max(za - gmx * s_, zb - gmx * (Lg - s_)), min(za + gmx * s_, zb + gmx * (Lg - s_))))
                Aq = abs((zb - zp) / (Lg - s_) - (zp - za) / s_) * 100
                if Aq > 0.3 and max(lmin_, (kc_ if (zb - zp) / (Lg - s_) < (zp - za) / s_ else ks_) * Aq) > 2 * min(s_ - m0, Lg - s_ - m1) + 1e-6:
                    continue  # la curva vertical con el K minimo no cabe en el tramo: ese quiebre no se usa
                cand = np.where(sx <= s_, za + (zp - za) * sx / s_, zp + (zb - zp) * (sx - s_) / (Lg - s_))
                c_ = float(np.abs(cand - ztv).sum())
                if c_ < 0.85 * cmej:
                    mejor, cmej, piv = cand, c_, (float(s_), zp)
        cv = None
        if piv is not None:  # curva vertical parabolica en el cambio de pendiente (un auto bajo no debe pegar en el quiebre)
            sp_, zp = piv
            g1, g2 = (zp - za) / sp_, (zb - zp) / (Lg - sp_)
            A_ = abs(g2 - g1) * 100
            if A_ > 0.3:
                K_ = kc_ if g2 < g1 else ks_
                Lcv = min(max(lmin_, K_ * A_), 2 * min(sp_ - m0, Lg - sp_ - m1))
                s0_ = sp_ - Lcv / 2
                m_ = (sx >= s0_) & (sx <= sp_ + Lcv / 2)
                mejor = mejor.copy()
                mejor[m_] = (zp - g1 * Lcv / 2) + g1 * (sx[m_] - s0_) + (g2 - g1) / (2 * Lcv) * (sx[m_] - s0_) ** 2
                cv = dict(s=sp_, z=zp, g1=g1 * 100, g2=g2 * 100, L=Lcv, K=Lcv / A_, tipo="cresta" if g2 < g1 else "columpio", K_min=K_, L_min=lmin_,
                          ok=bool(Lcv / A_ >= K_ - 1e-6))
        return np.array(mejor, float), piv, cv, pok

    for v, (ids, d) in zip(S["vias"], tr):
        ii = np.array(ids)
        n_ = len(ids) - 1
        sx = np.arange(n_ + 1) * d
        za, zb, Lg = zn[ids[0]], zn[ids[-1]], n_ * d
        gmx = JERARQ[v["jer"]]["pend"] / 100
        kc_, ks_, lmin_, _vel, _fk = PLN.kv_vial(P, v.get("tipo") == "C")  # la avenida se recorre mas rapido: pide curva mas larga
        ztv = zt[ii]
        # empates con la avenida: se resuelven con el tramo recorrido desde el cruce de la avenida (u = distancia a ese cruce)
        k0, k1, z0e, z1e, m0, m1 = 0, n_, za, zb, 0.0, 0.0
        v["emp"], pend = [], []
        for fin in (False, True):
            e_ = emp_geo(v, ids[-1] if fin else ids[0])
            zc, zo = (zb, za) if fin else (za, zb)  # cota en el eje de la avenida y en el otro cruce
            if (ids[-1] if fin else ids[0]) not in arr_av or v["tipo"] == "C":
                continue
            g_sal = (zo - zc) / max(Lg, 1e-9)  # pendiente con la que la tangente del tramo sale del cruce
            base_ = dict(fin=fin, A=abs(g_sal + b_) * 100, arroyo=arr_av[ids[-1] if fin else ids[0]], bombeo=b_ * 100)
            if zo >= zc:
                v["emp"].append(dict(base_, tipo="sube"))  # empatar a la guarnicion haria un punto bajo: se deja la tangente y se reporta el quiebre
                continue
            if e_ is None:
                v["emp"].append(dict(base_, tipo="corto"))
                continue
            _ar, kg, hk, _d = e_
            zg = zc - b_ * kg * d
            ge = (zo - zg) / (Lg - kg * d)  # pendiente estimada de salida, para la longitud de la curva
            Ae = abs(ge + b_) * 100
            hk = max(hk, int(math.ceil(max(lmin_, (ks_ if ge > -b_ else kc_) * Ae) / 2 / d - 1e-9)))
            zpv = zc - b_ * (kg + hk) * d  # PIV sobre la prolongacion del bombeo
            if hk and (kg + 2 * hk > n_ - 3 or (zpv - zo) < pmn * (Lg - (kg + hk) * d) - 1e-9):
                hk, zpv = 0, zg  # la curva no cabe o dejaria la calle bajo la pendiente minima: quiebre en la guarnicion, sin curva
            if (zpv - zo) < pmn * (Lg - (kg + hk) * d) - 1e-9 and P["rasante_sin_columpios"]:
                v["emp"].append(dict(base_, tipo="plano"))  # ni saliendo de la guarnicion alcanza la pendiente minima: se deja la tangente
                continue
            if fin:
                k1, z1e, m1 = n_ - kg - hk, zpv, hk * d
            else:
                k0, z0e, m0 = kg + hk, zpv, hk * d
            pend.append((fin, kg, hk, zc, zg, zpv, base_))
        if k1 - k0 < 2:  # no deberia pasar (emp_geo ya pide largo): sin empates
            k0, k1, z0e, z1e, m0, m1, pend = 0, n_, za, zb, 0.0, 0.0, []
            v["emp"] = [dict(e_, tipo="corto") if e_["tipo"] not in ("sube",) else e_ for e_ in v["emp"]]
        sub, piv, cv, pok = disena(sx[k0:k1 + 1] - sx[k0], ztv[k0:k1 + 1], z0e, z1e, gmx, kc_, ks_, lmin_, m0, m1)
        v["pmin_ok"] = pok
        mejor = np.empty(n_ + 1)
        mejor[k0:k1 + 1] = sub
        v["cv"] = None
        if cv:
            v["cv"] = dict(cv, s=cv["s"] + sx[k0], vel=_vel, fuente=_fk)
        Ls = sx[k1] - sx[k0]
        g_ini = ((piv[1] - z0e) / piv[0]) if piv else (z1e - z0e) / max(Ls, 1e-9)  # primera y ultima tangente del tramo, en el sentido de s
        g_fin = ((z1e - piv[1]) / (Ls - piv[0])) if piv else g_ini
        for fin, kg, hk, zc, zg, zpv, base_ in pend:
            u = (Lg - sx) if fin else sx  # distancia al eje de la avenida
            kk = np.arange(n_ + 1)
            du = (n_ - kk) if fin else kk
            cor = du <= kg + 2 * hk
            go = -g_fin if fin else g_ini  # pendiente de salida vista desde la avenida (negativa: la calle baja)
            Lc = 2 * hk * d
            x = u - kg * d
            mejor[cor] = np.where(du[cor] <= kg, zc - b_ * u[cor], zg - b_ * x[cor] + ((go + b_) / (2 * Lc) * x[cor] ** 2 if hk else 0.0))
            A_ = abs(go + b_) * 100
            sg_abs, sp_abs = (Lg - kg * d, Lg - (kg + hk) * d) if fin else (kg * d, (kg + hk) * d)
            if hk:
                tipo_ = "columpio" if go > -b_ else "cresta"
                K_ = ks_ if tipo_ == "columpio" else kc_
                g1, g2 = ((-go) * 100, b_ * 100) if fin else (-b_ * 100, go * 100)  # en el sentido de s
                v["emp"].append(dict(base_, tipo="curva", sg=sg_abs, zg=zg, s=sp_abs, z=zpv, L=Lc, A=A_, g1=g1, g2=g2, K=Lc / max(A_, 1e-9), K_min=K_, cv=tipo_,
                                     ok=bool(Lc / max(A_, 1e-9) >= K_ - 1e-6)))
            else:
                v["emp"].append(dict(base_, tipo="quiebre", sg=sg_abs, zg=zg, A=A_))
        v["k_calle"] = (max([q[1] for q in pend if not q[0]] or [0]), n_ - max([q[1] for q in pend if q[0]] or [0]))
        zr[ii] = mejor
    for v, (ids, d) in zip(S["vias"], tr):
        h = zr[ids] - zt[ids]
        gr = np.abs(np.diff(zr[ids])) / d * 100 if len(ids) > 1 else np.zeros(1)
        gt = np.abs(np.diff(zt[ids])) / d * 100 if len(ids) > 1 else np.zeros(1)
        ka_, kb_ = v.pop("k_calle", (0, len(ids) - 1))  # las pendientes del tramo se miden fuera del arroyo de la avenida, donde manda su bombeo
        gc = gr[ka_:kb_] if kb_ > ka_ else gr
        v["ras_max"], v["ras_min"], v["tn_max"] = float(gc.max()), float(gc.min()), float(gt.max())
        v["h_corte"], v["h_relleno"] = float(max(0.0, -h.min())), float(max(0.0, h.max()))
        v["perfil"] = [(X[i], float(zt[i]), float(zr[i])) for i in ids]
    # terracerias a subrasante con el pavimento elegido en los parametros (pavimento, geocelda); si no se eligio, con el de planos.DEF.
    # Mismas estaciones que los planos: los cadenamientos cerrados a cada 20 m de cada calle (por eso aqui se nombran y cadenan las calles).
    Qp = dict(PLN.DEF, talud=P["talud"])
    Qp.update({k: P[k] for k in ("pavimento", "geocelda", "geocelda_factor", "esal", "cbr") if P.get(k) is not None})
    if Qp["pavimento"] not in PLN.PAVIMENTOS:
        sys.exit("ERROR: el pavimento '%s' no existe. Opciones: %s." % (Qp["pavimento"], ", ".join(PLN.PAVIMENTOS)))
    PLN.nombrar(S); PLN.cadenar(S)
    TE = PLN.terracerias(S["vias"], P, Qp)
    pv_, TE = TE["pav"], TE["tot"]
    S["res"]["corte"], S["res"]["relleno"] = TE["corte"], TE["terraplen"]
    S["res"]["despalme"], S["res"]["balance_terracerias"], S["res"]["prestamo"], S["res"]["sobrante_suelto"] = TE["despalme"], TE["balance"], TE["prestamo"], TE["sobrante"]
    S["res"]["terracerias_pavimento"] = Qp["pavimento"]
    S["res"]["terracerias_nota"] = ("Volumenes de vialidad a subrasante con pavimento de %s (caja de %.2f m en la avenida y %.2f m en calles locales). "
                                    "Los planos y memorias los recalculan con el pavimento de sus parametros: si es otro, cambian con la caja." % (
                                        Qp["pavimento"], pv_["avenida"]["esp"], pv_["local"]["esp"]))
    for v in S["vias"]:
        cv = v.get("cv")
        if cv and not cv["ok"]:
            S["obs"].append("ALERTA %s: la curva vertical en %s se recorto a %.1f m por falta de espacio y queda con K = %.1f, menor al minimo de %.1f; alargar el tramo o suavizar el quiebre." % (
                v["id"], cv["tipo"], cv["L"], cv["K"], cv["K_min"]))
    for v in S["vias"]:
        for e_ in v.get("emp") or []:
            if e_["tipo"] == "curva" and not e_["ok"]:
                S["obs"].append("ALERTA %s: la curva de empate con la avenida queda con K = %.1f, menor al minimo de %.1f; revisar ese cruce." % (v["id"], e_["K"], e_["K_min"]))
    TR = [q for q in PLN.transiciones(S["vias"], P) if not q["resuelto"]]
    if TR:
        S["obs"].append("Cruces: quedan %d quiebres de pendiente mayores a %.1f %% sin curva vertical, por resolver en el proyecto ejecutivo (la rasante calculada no se altera): %s." % (
            len(TR), P["quiebre_tol"], "; ".join("%s con %s %.2f %% (%s)" % (q["a"], q["b"], q["A"], q["caso"]) for q in TR)))
    for v in S["vias"]:
        hmx = max(v["h_corte"], v["h_relleno"])
        if hmx > P["altura_max_talud"]:
            S["obs"].append("%s (%s): %s de hasta %.1f m; con talud %.1f:1 ocupa %.1f m por lado o requiere muro." % (
                v["id"], v["jer"], "corte" if v["h_corte"] >= v["h_relleno"] else "terraplen", hmx, P["talud"], hmx * P["talud"]))
        if v["long"] > 10 and v["ras_min"] < P["pend_min"] - 0.005:
            dz_ = abs(v["perfil"][-1][2] - v["perfil"][0][2])
            S["obs"].append("%s: la rasante queda con pendiente menor a la minima de %.1f %% (desnivel de %.2f m en %.0f m entre sus cruces%s); revisar el escurrimiento pluvial o mover la cota de los cruces." % (
                v["id"], P["pend_min"], dz_, v["long"], ", no alcanza sin hacer columpio o bordo" if not v.get("pmin_ok", True) else ""))


def frente_real(g, vb):
    """Frente real de un lote: cuerda (recta entre extremos) del tramo continuo mas largo de su lindero sobre el paramento de la calle.
    vb es la vialidad engrosada unos centimetros. Devuelve (cuerda, tramo)."""
    ls = [q for q in lineas(g.boundary.intersection(vb)) if q.length > 0.05]
    if not ls:
        return 0.0, None
    if len(ls) > 1:
        ls = lineas(linemerge(ls))

    def cu(q):
        c = np.array(q.coords)
        return float(np.linalg.norm(c - c[0], axis=1).max())
    fl = max(ls, key=cu)
    return cu(fl), fl


def tramo_recto(fl, giro=25.0):
    """Tramo casi recto mas largo del frente de un lote (el de esquina da vuelta sobre dos calles): se parte donde el paramento gira mas de `giro` grados."""
    c = np.array(fl.simplify(0.25).coords)
    if len(c) < 3:
        return fl
    d = np.diff(c, axis=0)
    an = np.degrees(np.arctan2(d[:, 1], d[:, 0]))
    tramos, i0 = [], 0
    for i in range(1, len(d)):
        if abs((an[i] - an[i0] + 180) % 360 - 180) > giro:
            tramos.append(c[i0:i + 1]); i0 = i
    tramos.append(c[i0:])
    return LineString(max(tramos, key=lambda t: np.linalg.norm(t[-1] - t[0])))


def partir_lote(g, fl, f, vb, L, nom):
    """Parte un lote de mas en lotes validos con frente propio; prueba su frente completo y, si da vuelta en esquina, su tramo recto mas largo."""
    if fl is None:
        return None
    cands = [(fl, f)] if fl.length <= 1.15 * f else []
    tr = tramo_recto(fl)
    ft = float(np.linalg.norm(np.array(tr.coords[-1]) - np.array(tr.coords[0])))
    if tr is not fl and ft >= 2 * L["frente_min"]:
        cands.append((tr, ft))
    for fl_, f_ in cands:
        for k in range(min(int(f_ // L["frente_min"]), int(g.area // L["area_min"]), max(2, int(round(g.area / nom)))), 1, -1):
            pz = partir_por_frente(g, fl_, k, vb, L)
            if pz:
                return pz
    return None


def fondo_real(g, fl):
    """Fondo del lote: distancia mayor de sus vertices a la recta de su frente."""
    if fl is None:
        return 0.0
    c = np.array(fl.coords)
    j = int(np.linalg.norm(c - c[0], axis=1).argmax())
    u = c[j] - c[0]
    u = u / (np.linalg.norm(u) + 1e-12)
    d = np.array(g.exterior.coords) - c[0]
    return float(np.abs(d[:, 0] * u[1] - d[:, 1] * u[0]).max())


def partir_por_frente(g, fl, k, vb, L):
    """Parte un lote en k lotes con cortes perpendiculares a la cuerda de su frente; None si alguno queda sin frente, sin superficie o en cuña."""
    c = np.array(fl.coords)
    j = int(np.linalg.norm(c - c[0], axis=1).argmax())
    a, b = c[0], c[j]
    d = float(np.linalg.norm(b - a))
    u = (b - a) / (d + 1e-12)
    n, W = np.array([-u[1], u[0]]), 4 * max(L["fondo"], 30.0)
    cut = [LineString([a + u * (i * d / k) - n * W, a + u * (i * d / k) + n * W]) for i in range(1, k)]
    pz = [q for q in polygonize(unary_union([g.boundary] + cut)) if g.buffer(0.01).contains(q.representative_point())]
    if len(pz) != k:
        return None
    out = []
    for q in pz:
        f_, _ = frente_real(q, vb)
        if q.area < L["area_min"] or f_ < L["frente_min"] - 0.01 or q.area < L.get("_rect_min", 0.7) * q.minimum_rotated_rectangle.area:
            return None
        out.append((q, f_))
    return out


def registrar_salidas(S, salidas):
    """Salidas marcadas por el usuario en el DXF (SALIDA 1 = ingreso principal). Las demas se registran, se dibujan y se reportan;
    la liga de una salida adicional a la red se intenta antes, en _cerrar_y_ligar, y solo se conserva si no cuesta de mas."""
    site, out = S["site"], []
    calle = unary_union([v["geom"].buffer(v["R"] / 2) for v in S["vias"]]) if S["vias"] else Polygon()
    n1 = min(salidas) if salidas else None
    for n, xy in sorted(salidas.items()):
        p = site.exterior.interpolate(site.exterior.project(Point(xy)))
        if n == n1:
            out.append(dict(numero=n, x=round(S["acceso"][0], 3), y=round(S["acceso"][1], 3), principal=True, dist_vialidad=0.0, via=None,
                            rotulo="SALIDA %d" % n, ligada=True))
            continue
        d = float(calle.distance(p)) if not calle.is_empty else None
        v = min(S["vias"], key=lambda v: v["geom"].distance(p))["id"] if S["vias"] else None
        out.append(dict(numero=n, x=round(p.x, 3), y=round(p.y, 3), principal=False, dist_vialidad=None if d is None else round(d, 2), via=v,
                        rotulo="SALIDA %d" % n, ligada=bool(d is not None and d < 1.0)))
        if Point(xy).distance(p) > 5.0:
            S["obs"].append("SALIDA %d: la marca esta a %.1f m del lindero; se llevo al punto mas cercano del poligono." % (n, Point(xy).distance(p)))
        if d is not None and d < 1.0:
            if n not in (S.get("ligas") or []):
                S["obs"].append("SALIDA %d: marcada en el DXF y registrada; la vialidad %s ya llega al lindero en ese punto. El ingreso principal sigue siendo SALIDA %d." % (n, v, n1))
        elif not any(o.startswith("SALIDA %d: se pro" % n) for o in S["obs"]):
            S["obs"].append("SALIDA %d: marcada en el DXF y registrada (se dibuja en el plano), pero el trazo no la liga sola: queda a %s m de la vialidad mas cercana (%s). "
                            "Hay que definir el tramo de liga y su efecto en lotes y cesion; el ingreso principal y su eje vial unico siguen en SALIDA %d." % (
                                n, "%.1f" % d if d is not None else "?", v, n1))
    S["salidas"] = out
    return out


def cortar_area(poly, a):
    """Separa de un poligono una parte de area a con un corte recto perpendicular a su eje largo."""
    rc = list(poly.minimum_rotated_rectangle.exterior.coords)
    e1, e2 = np.array(rc[1]) - rc[0], np.array(rc[2]) - rc[1]
    u = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
    u = u / (np.linalg.norm(u) + 1e-12)
    n = np.array([-u[1], u[0]])
    pr = np.array(poly.exterior.coords) @ u
    lo, hi, c0 = pr.min(), pr.max(), np.array(poly.centroid.coords[0])
    W = 10 * (hi - lo + 100)

    def parte(c):
        o = c0 + u * (c - c0 @ u)
        q = Polygon([o - n * W, o + n * W, o + n * W - u * W, o - n * W - u * W])
        return poly.intersection(q)

    a_, b_ = lo, hi
    for _ in range(40):
        m = (a_ + b_) / 2
        if parte(m).area < a:
            a_ = m
        else:
            b_ = m
    pt = parte((a_ + b_) / 2)
    return pt, poly.difference(pt)


def rotulo_zona(P):
    """Nombre legible de la zona para planos, cuadros y avisos: en Jalisco la clave (H4-U); en otro estado, el tipo de fraccionamiento y el estado."""
    n = P.get("_norma") or {}
    if n.get("estado") and n["estado"] != "jalisco" and n.get("nombre_tipo"):
        return "%s (%s)" % (n["nombre_tipo"], n.get("nombre_estado") or n["estado"].title())
    return P.get("zona_rotulo") or P["zona"]


def puntaje(S, P):
    r = S["res"]
    b = r["bruta"]
    vend, vial = 100 * (r["habitacional"] + r["comercial"] + r.get("casa_club", 0.0)) / b, 100 * r["vialidad"] / b
    mt = (r.get("corte", 0.0) + r.get("relleno", 0.0)) / b  # m3 de terracerias de vialidad por m2 de predio
    inv = r.get("invade_restriccion", 0.0)  # cualquier ocupacion de zona federal o de su franja cuenta en contra
    return vend - 1.5 * max(0.0, vial - P["meta_vialidad"][1]) - 3.0 * 100 * max(0.0, r["residual"]) / b - 12.0 * mt - (10.0 + 10.0 * 100 * inv / b if inv > 0.5 else 0.0)


def optimizar(site, curvas, acceso, P):
    P["zona_rotulo"] = rotulo_zona(P)  # queda en el estado (E["P"]["zona_rotulo"]) para que planos y memorias rotulen igual
    celda = P["celda"] or float(min(6.0, max(1.5, math.sqrt(site.area) / 160)))
    campo = T.Campo(site, curvas, celda)
    if acceso is None:
        c = list(site.exterior.coords)
        i = max(range(len(c) - 1), key=lambda i: math.dist(c[i], c[i + 1]))
        acceso = ((c[i][0] + c[i + 1][0]) / 2, (c[i][1] + c[i + 1][1]) / 2)
    acceso = site.exterior.interpolate(site.exterior.project(Point(acceso))).coords[0]
    terr = clasificar(site, campo)
    print("  terreno: %s | pendiente media %.1f %% | P90 %.1f %% | desnivel %.1f m" % (terr["clase"], terr["pend"], terr["p90"], terr["desnivel"]), file=sys.stderr)
    modos = ["urbanista"] if P["modo"] == "auto" else (["urbanista", "ordenado", "hibrido", "organico"] if P["modo"] == "todos" else [P["modo"]])
    rc = list(site.minimum_rotated_rectangle.exterior.coords)
    e1, e2 = (np.array(rc[1]) - rc[0]), (np.array(rc[2]) - rc[1])
    eje = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
    a0 = math.atan2(eje[1], eje[0])
    angs = [a0, a0 + math.pi / 2]
    if not campo.plano:
        ins = shapely.contains_xy(site, campo.X, campo.Y)
        gx, gy = campo.GX[ins].mean(), campo.GY[ins].mean()
        if math.hypot(gx, gy) > 0.01:
            angs.append(math.atan2(gx, -gy))  # direccion media de las curvas de nivel
    fases = [i / P["fases"] for i in range(P["fases"])]
    corr, fallas = [], []
    P["_ladera"] = terr["clase"] != "planicie"
    if P["_ladera"]:
        campo.tensor(angs[2] if len(angs) > 2 else a0, 0.0, np.random.default_rng(1))
    for modo in modos + (["ordenado", "hibrido", "organico"] if P["modo"] == "auto" else []):
        hmx = lambda c: max([max(v["h_corte"], v["h_relleno"]) for v in c["vias"]] or [0.0])
        if P["modo"] == "auto" and modo in ("ordenado", "organico") and any(
                c["res"]["habitacional"] / c["res"]["bruta"] >= 0.35 and hmx(c) <= P["terraceria_h_max_aceptable"] for c in corr):
            break  # orden de preferencia: circuito (predio chico), malla o terrazas, y la organica solo como ultimo recurso
        cands = []
        if modo == "urbanista":
            if terr["clase"] == "planicie":
                cands = [("urbanista recto %.0f grados f%d" % (math.degrees(a) % 180, i), lambda a=a, f=f: red_urbanista(site, campo, acceso, P, "ordenado", a, f, f))
                         for a in angs[:2] for i, f in enumerate(fases)]
            else:  # en pendiente las calles interiores siguen la curva de nivel (curvas o rectas), nunca suben de frente
                cands = [("urbanista curvo f%d" % i, lambda f=f: red_urbanista(site, campo, acceso, P, "hibrido", a0, f, f)) for i, f in enumerate(fases)]
                if len(angs) > 2:
                    cands += [("urbanista recto a nivel f%d" % i, lambda f=f: red_urbanista(site, campo, acceso, P, "ordenado", angs[2], f, f)) for i, f in enumerate(fases)]
        elif modo == "ordenado":
            aa = angs if not P["_ladera"] or len(angs) < 3 else [angs[2]]  # en ladera, solo a lo largo de la curva de nivel
            cands = [("%s %.0f grados f%d" % ("terrazas rectas" if P["_ladera"] else "ordenado", math.degrees(a) % 180, i),
                      (lambda a=a, f=f: red_terrazas(site, campo, acceso, P, "ordenado", a, f)) if P["_ladera"] else
                      (lambda a=a, f=f: red_malla(site, campo, acceso, P, "ordenado", a, f, f))) for a in aa for i, f in enumerate(fases)]
        elif modo == "hibrido":
            if campo.plano:
                continue
            cands = [("terrazas curvas f%d" % i, (lambda f=f: red_terrazas(site, campo, acceso, P, "hibrido", a0, f)) if P["_ladera"] else
                      (lambda f=f: red_malla(site, campo, acceso, P, "hibrido", a0, f, f))) for i, f in enumerate(fases)]
        else:
            cands = [("organico s%d" % (P["semilla"] + k), lambda k=k: red_organica(site, campo, acceso, P, P["semilla"] + k)) for k in range(P["variantes_organico"])]
        for et, fn in cands:
            try:
                red = fn()
                if red is None:
                    continue
                S = construir(site, campo, acceso, P, red, et)
                rasantes(S)
            except SystemExit as ex:
                print("  %s: %s" % (et, ex), file=sys.stderr); continue
            except (shapely.errors.ShapelyError, TrazaInviable, ValueError, IndexError, ZeroDivisionError, KeyError, FloatingPointError) as ex:
                # una traza que no cierra geometricamente no debe tumbar la corrida: se descarta y se informa
                fallas.append("%s (%s: %s)" % (et, type(ex).__name__, str(ex)[:90]))
                print("  %-22s descartada: %s: %s" % (et, type(ex).__name__, str(ex)[:160]), file=sys.stderr)
                if os.environ.get("LOTIFICA_DEPURAR"):
                    import traceback
                    traceback.print_exc()
                continue
            S["puntaje"] = puntaje(S, P)
            S["terreno"] = terr
            S["_red"] = red
            r = S["res"]
            print("  %-22s %4d lotes | hab %.1f %% | com %.1f %% | vial %.1f %% | cesion %.2f %% | inu+cc %.1f %% | sin servir %.1f %%" % (
                et, r["lotes"], 100 * r["habitacional"] / r["bruta"], 100 * r["comercial"] / r["bruta"], 100 * r["vialidad"] / r["bruta"],
                100 * r["cesion"] / r["bruta"], 100 * (r["infra"] + r["casa_club"] + r["comun"]) / r["bruta"], 100 * r["residual"] / r["bruta"])
                  + " | corte %s m3 | relleno %s m3 | h max %.1f m" % (format(int(r["corte"]), ","), format(int(r["relleno"]), ","),
                                                                      max([max(v["h_corte"], v["h_relleno"]) for v in S["vias"]] or [0])), file=sys.stderr)
            corr.append(S)
    for S in corr:
        if fallas:
            S["obs"].append("Trazas descartadas por no cerrar geometricamente (%d): %s." % (len(fallas), "; ".join(fallas[:6])))
    P["_fallas"] = fallas
    # la cesion es fija: una traza que no la cierra solo se usa si ninguna otra la cierra, y se avisa
    _cerrar_y_ligar(site, campo, acceso, P, corr, fallas, terr)
    return corr


def liga_salida(site, S, xy, P):
    """Tramos rectos candidatos (del mas corto al mas largo) para ligar una salida marcada en el lindero con la red construida:
    al punto mas cercano de la red y perpendicular al lindero. Lista vacia si quedan largos, salen del predio o pisan la franja de un cauce."""
    from shapely.ops import nearest_points
    ext = site.exterior
    sp = ext.project(Point(xy))
    p = ext.interpolate(sp)
    U = unary_union([v["geom"] for v in S["vias"]])
    segs = []
    if U.is_empty or U.distance(p) < 1.0:
        return segs
    a, b = ext.interpolate(max(sp - 1.0, 0.0)), ext.interpolate(min(sp + 1.0, ext.length))
    t = np.array([b.x - a.x, b.y - a.y])
    t /= (np.linalg.norm(t) + 1e-12)
    P0, Lmax, cands = np.array([p.x, p.y]), P["salida_liga_max"], []
    for n in (np.array([-t[1], t[0]]), np.array([t[1], -t[0]])):
        if not site.contains(Point(P0 + n * 2.0)):
            continue
        h = LineString([P0 + n * 1.0, P0 + n * Lmax]).intersection(U)
        pts = [q for q in getattr(h, "geoms", [h]) if not q.is_empty and q.geom_type == "Point"]
        if pts:
            cands.append(min(pts, key=lambda q: q.distance(p)))
    q = nearest_points(U, p)[0]  # el punto mas cercano de la red suele ser el fondo de una cerrada: prolongarla es la liga mas corta
    if q.distance(p) <= Lmax:
        cands.append(q)
    cands.sort(key=lambda q: q.distance(p))
    zr = zona_restr(site, P, 1.0)
    for q in cands:
        d = np.array([q.x, q.y]) - P0
        ln = float(np.linalg.norm(d))
        if ln < 3.0:
            continue
        fin_ = next((c for v in S["vias"] for c in (v["geom"].coords[0], v["geom"].coords[-1]) if math.dist(c, (q.x, q.y)) < 0.05), None)
        # si llega al extremo de una cerrada, la prolonga hasta el lindero (deja de ser cerrada); si llega a media calle, rebasa 0.6 m el eje para que el nodo quede ligado
        seg = LineString([tuple(P0), tuple(fin_[:2]), tuple(P0 + d * (1 + 0.6 / ln))]) if fin_ is not None else LineString([tuple(P0), tuple(P0 + d * (1 + 0.6 / ln))])
        dentro = LineString([tuple(P0 + d * (0.5 / ln)), tuple(P0 + d)])
        if site.buffer(0.01).contains(dentro) and (zr.is_empty or not seg.intersects(zr)) and not any(abs(seg.length - o.length) < 1.0 for o in segs):
            segs.append(seg)
    return segs


def _cerrar_y_ligar(site, campo, acceso, P, corr, fallas, terr):
    """Cierre de la optimizacion: castiga las trazas que no cierran la cesion, liga las salidas adicionales en la mejor traza
    (si no cuesta de mas) y termina con un mensaje claro si el predio no admite un fraccionamiento."""
    obj, tol = P["cesion_pct"], P["cesion_tol_pct"]
    pc = lambda S: 100 * S["res"]["cesion"] / S["res"]["bruta"]
    vend = lambda S: 100 * (S["res"]["habitacional"] + S["res"]["comercial"]) / S["res"]["bruta"]
    cierran = [S for S in corr if abs(pc(S) - obj) <= tol and S["res"]["lotes"] >= 2]
    for S in corr:
        if abs(pc(S) - obj) > tol:
            S["puntaje"] -= 100.0
            S["obs"].append("ATENCION: esta traza no cierra la cesion: queda en %.2f %% y el objetivo es %.2f %%." % (pc(S), obj))
    sal = P.get("_salidas") or {}
    if corr and len(sal) > 1 and P["salida_liga_max"] > 0:
        S0 = max(corr, key=lambda s: s["puntaje"])
        n1, red, hechas, b = min(sal), S0["_red"], [], S0["res"]["bruta"]
        for n, xy in sorted(sal.items()):
            if n == n1:
                continue
            Sb = hechas[-1][2] if hechas else S0
            r0, motivos = Sb["res"], []
            p_ = site.exterior.interpolate(site.exterior.project(Point(xy)))
            for seg in liga_salida(site, Sb, xy, P):  # del tramo mas corto al mas largo; se queda el primero que no cuesta de mas
                try:
                    red2 = dict(red, may=list(red["may"]) + [seg], ligas=list(red.get("ligas", [])) + [seg])
                    S2 = construir(site, campo, acceso, P, red2, S0["res"]["traza"])
                    rasantes(S2)
                except (SystemExit, shapely.errors.ShapelyError, TrazaInviable, ValueError, IndexError, ZeroDivisionError, KeyError, FloatingPointError) as ex:
                    motivos.append("tramo de %.1f m: la traza no cerro (%s)" % (seg.length - 0.6, str(ex)[:60]))
                    continue
                r2 = S2["res"]
                llega = unary_union([v["geom"] for v in S2["vias"]]).distance(p_) < 1.0
                if (llega and abs(100 * r2["cesion"] / b - P["cesion_pct"]) <= P["cesion_tol_pct"] and r2["lotes"] >= r0["lotes"] - P["salida_liga_lotes_max"]
                        and r2["residual"] <= r0["residual"] + 0.002 * b and r2["retornos"] <= r0["retornos"] + 1):
                    hechas.append((n, seg.length - 0.6, S2, r0["lotes"] - r2["lotes"]))
                    red, motivos = red2, []
                    break
                motivos.append("tramo de %.1f m: %s" % (seg.length - 0.6, "no llego al lindero" if not llega else "lotes %d -> %d, cesion %.2f %%, sin servir %.0f -> %.0f m2" % (
                    r0["lotes"], r2["lotes"], 100 * r2["cesion"] / b, r0["residual"], r2["residual"])))
            if motivos:
                S0["obs"].append("SALIDA %d: se probo ligarla a la red y se descarto (%s); queda registrada y dibujada, sin liga. Se acepta perder hasta %d lotes (salida_liga_lotes_max) y nada de zona sin servir." % (
                    n, "; ".join(motivos), P["salida_liga_lotes_max"]))
        if hechas:
            S2 = hechas[-1][2]
            S2["puntaje"] = S0["puntaje"] + 0.001  # sigue siendo la traza elegida
            S2["terreno"], S2["_red"] = terr, red
            S2["obs"] += [o for o in S0["obs"] if o.startswith("SALIDA") or o.startswith("Trazas descartadas")]
            for n, ln, _, dl in hechas:
                S2["obs"].append("SALIDA %d: ligada a la red vial con un tramo local de %.1f m hasta el lindero (%s); el ingreso principal y su eje unico siguen en SALIDA %d. Para dejarla sin ligar: salida_liga_max = 0." % (
                    n, ln, "sin cambio en el numero de lotes" if dl == 0 else ("se pierden %d lotes" % dl if dl > 0 else "se ganan %d lotes porque la cerrada ya no necesita retorno" % -dl), n1))
            S2["ligas"] = [h[0] for h in hechas]
            corr[corr.index(S0)] = S2
    mejor = max(corr, key=lambda S: (S["res"]["lotes"], S["puntaje"]), default=None)
    if mejor is None or mejor["res"]["lotes"] < 2 or (not cierran and vend(mejor) < P["vendible_min_viable"]):
        L, Z = P["lote"], ZONAS[P["zona"]]
        det = "ninguna traza pudo construirse" if mejor is None else "la mejor traza dio %d lote(s), %.1f %% vendible y cesion de %.2f %% (objetivo %.2f %%)" % (
            mejor["res"]["lotes"], vend(mejor), pc(mejor), obj)
        sys.exit("ERROR: con este predio (%.2f ha) y el lote tipo de %.2f x %.2f m (%s, minimo %.0f m2 y %.2f m de frente) no sale un fraccionamiento: %s. "
                 "El predio es muy chico, muy angosto o esta muy cortado por restricciones para alojar una calle con lotes y la cesion; "
                 "revise el poligono, la zona, el lote tipo o las secciones de calle.%s" % (
                     site.area / 1e4, L["frente"], L["fondo"], rotulo_zona(P), Z["sup"], Z["frente"], det,
                     (" Trazas descartadas: " + "; ".join(fallas[:4]) + ".") if fallas else ""))
    return corr


# ------------------------------------------------------------------ salidas
def escribir_dxf(S, ent, ruta):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    doc = ezdxf.new("R2010", setup=True)
    doc.units = 6
    capas = {"00-ORIGINAL": 8, "POLIGONO": 7, "VIAL-EJE-COLECTORA": 1, "VIAL-EJE-LOCAL": 30, "VIAL-PARAMENTO": 5, "VIAL-GUARNICION": 9,
             "LOTES": 2, "LOTES-TEXTO": 7, "ACD-CESION": 3, "COMERCIAL": 6, "RESTRICCION": 4, "RESIDUAL": 8, "VIAL-TEXTO": 1, "USOS-TEXTO": 7,
             "INFRAESTRUCTURA": 140, "CASA-CLUB": 200}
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
        msp.add_text(s, height=hh, dxfattribs={"layer": capa}).set_placement((x, y), align=TextEntityAlignment.MIDDLE_CENTER)

    r_, b_ = S["res"], S["res"]["bruta"]
    doc.layers.add("CUADRO-AREAS", color=7)
    x0, y1 = S["site"].bounds[2] + 25, S["site"].bounds[3]
    vend = r_["habitacional"] + r_["comercial"] + r_["casa_club"]
    filas = [("CUADRO DE AREAS - %s" % S["P"]["proyecto"], None, None), ("CONCEPTO", "SUPERFICIE (m2)", "% BRUTA"),
             ("Area bruta del predio", b_, 100.0), ("Zona federal (cuerpo de agua) y afectaciones", r_["restriccion"], None),
             ("Habitacional %s (%d lotes)" % (rotulo_zona(S["P"]), r_["lotes"]), r_["habitacional"], None), ("Comercial", r_["comercial"], None),
             ("Casa club (privativa)", r_["casa_club"], None), ("VENDIBLE / PRIVATIVO", vend, None), ("Vialidad", r_["vialidad"], None),
             ("Infraestructura urbana", r_["infra"], None), ("AREA DE CESION (total)", r_["cesion"], None),
             ("   Franjas verdes entre trenes", r_["ces_franjas"], None), ("   Franja de 10 m tras la ribera", r_["ces_ribera"], None),
             ("   Parques y areas verdes", r_["ces_parques"], None), ("   Isletas verdes", r_["verde_vial"], None),
             ("   Planta de tratamiento", r_["ptar"], None), ("Zonas sin calle que las sirva", r_["residual"], None)]
    hf, wc = 7.0, (150.0, 60.0, 40.0)
    for i, (c1, c2, c3) in enumerate(filas):
        yy = y1 - i * hf
        msp.add_lwpolyline([(x0, yy), (x0 + sum(wc), yy), (x0 + sum(wc), yy - hf), (x0, yy - hf)], close=True, dxfattribs={"layer": "CUADRO-AREAS"})
        msp.add_text(c1, height=3.2 if i < 2 else 2.8, dxfattribs={"layer": "CUADRO-AREAS"}).set_placement((x0 + 3, yy - hf / 2), align=TextEntityAlignment.MIDDLE_LEFT)
        if i == 1:
            t2, t3 = c2, c3
        elif c2 is None:
            continue
        else:
            t2, t3 = format(round(c2, 2), ",.2f"), "%.2f" % (100 * c2 / b_)
        msp.add_text(t2, height=2.8, dxfattribs={"layer": "CUADRO-AREAS"}).set_placement((x0 + wc[0] + wc[1] - 3, yy - hf / 2), align=TextEntityAlignment.MIDDLE_RIGHT)
        msp.add_text(t3, height=2.8, dxfattribs={"layer": "CUADRO-AREAS"}).set_placement((x0 + sum(wc) - 3, yy - hf / 2), align=TextEntityAlignment.MIDDLE_RIGHT)
    for xx in (x0 + wc[0], x0 + wc[0] + wc[1]):
        msp.add_line((xx, y1 - hf), (xx, y1 - len(filas) * hf), dxfattribs={"layer": "CUADRO-AREAS"})
    pol(S["site"], "POLIGONO")
    for v in S["vias"]:
        msp.add_lwpolyline(list(v["geom"].coords), dxfattribs={"layer": "VIAL-EJE-COLECTORA" if v["tipo"] == "C" else "VIAL-EJE-LOCAL"})
        m = v["geom"].interpolate(0.5, normalized=True)
        txt("%s %.2f m" % (v["id"], v["R"]), m.x, m.y, 1.0, "VIAL-TEXTO")
    pol(unary_union(S["manzanas"]), "VIAL-PARAMENTO")
    pol(S["arroyo"], "VIAL-GUARNICION")
    hl = max(0.5, min(1.0, S["P"]["lote"]["frente"] / 8))
    for l in S["lotes"]:
        pol(l["geom"], "LOTES")
        c = l["geom"].representative_point()
        txt(l["num"], c.x, c.y + hl, hl, "LOTES-TEXTO")
        txt("%.2f m2" % l["area"], c.x, c.y - hl, hl * 0.8, "LOTES-TEXTO")
    doc.layers.add("ISLETA-VERDE", color=82); doc.layers.add("PUENTE-PEATONAL", color=32)
    doc.layers.add("AREA-COMUN-AMENIDADES", color=62); doc.layers.add("AMENIDADES", color=150); doc.layers.add("ARBOLADO", color=94)
    am_ = S.get("amen") or {}
    doc.layers.add("SENDERO-PEATONAL", color=34); doc.layers.add("ESTACIONAMIENTO-CESION", color=252)
    for ln in am_.get("ejes", []):
        msp.add_lwpolyline(list(ln.coords), dxfattribs={"layer": "SENDERO-PEATONAL"})
    for q in am_.get("estac", []):
        msp.add_lwpolyline(list(q.exterior.coords), close=True, dxfattribs={"layer": "ESTACIONAMIENTO-CESION"})
    for ln in am_.get("senderos", []):
        msp.add_lwpolyline(list(ln.coords), close=True, dxfattribs={"layer": "AMENIDADES"})
    for q in am_.get("canchas", []):
        msp.add_lwpolyline(list(q.exterior.coords), close=True, dxfattribs={"layer": "AMENIDADES"})
    for x_, y_ in am_.get("arboles", []):
        msp.add_circle((x_, y_), 2.0, dxfattribs={"layer": "ARBOLADO"})
    for g in S.get("puentes", []):
        msp.add_lwpolyline(list(g.coords), dxfattribs={"layer": "PUENTE-PEATONAL"})
    if S.get("puentes_viales"):
        doc.layers.add("PUENTE-VEHICULAR", color=1)
        for g in S["puentes_viales"]:
            msp.add_lwpolyline(list(g.coords), dxfattribs={"layer": "PUENTE-VEHICULAR"})
            c_ = g.interpolate(0.5, normalized=True)
            txt("PUENTE VEHICULAR (declarado)", c_.x, c_.y, 2.0, "PUENTE-VEHICULAR")
    for nom, capa, key in (("ACD", "ACD-CESION", "acd"), ("CB", "COMERCIAL", "cb"), ("INU", "INFRAESTRUCTURA", "inu"),
                           ("PTAR", "INFRAESTRUCTURA", "ptar"), ("CC", "CASA-CLUB", "cc"), ("AV", "ACD-CESION-ISLETA", "islas")):
        for i, g in enumerate(S[key]):
            pol(g, capa)
            c = g.representative_point()
            txt("%s-%02d  %.2f m2" % (nom, i + 1, g.area), c.x, c.y, 2.0 if key in ("acd", "cb", "ptar") else 0.8, "USOS-TEXTO")
            if False:
                pass
    doc.layers.add("ZONA-FEDERAL", color=5); doc.layers.add("FRANJA-AMORTIGUAMIENTO-CESION", color=94)
    pol(S["fed"], "ZONA-FEDERAL")
    pol(S["zr"], "FRANJA-AMORTIGUAMIENTO-CESION")
    if S.get("glorieta"):
        doc.layers.add("GLORIETA", color=3)
        c_, rg = S["glorieta"]
        msp.add_circle(c_, rg, dxfattribs={"layer": "GLORIETA"})
        msp.add_circle(c_, max(rg - S["P"]["local"]["arroyo"], 2.0), dxfattribs={"layer": "GLORIETA"})
    for g in S["resid"]:
        pol(g, "RESIDUAL")
    if S.get("salidas"):
        doc.layers.add("SALIDAS", color=1)
        for q in S["salidas"]:
            msp.add_circle((q["x"], q["y"]), 3.0, dxfattribs={"layer": "SALIDAS"})
            msp.add_point((q["x"], q["y"]), dxfattribs={"layer": "SALIDAS"})
            txt("SALIDA %d%s" % (q["numero"], " (INGRESO PRINCIPAL)" if q["principal"] else ""), q["x"], q["y"] + 5.0, 2.0, "SALIDAS")
    doc.saveas(ruta)


def _fill(ax, g, **kw):
    from matplotlib.patches import PathPatch
    from matplotlib.path import Path
    for p in polis(g):
        vs, cs = [], []
        for r in [p.exterior] + list(p.interiors):
            a = np.array(r.coords)
            vs += list(a); cs += [Path.MOVETO] + [Path.LINETO] * (len(a) - 2) + [Path.CLOSEPOLY]
        ax.add_patch(PathPatch(Path(vs, cs), **kw))


def escribir_png(S, ruta, cos=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    site, C, r, P = S["site"], S["campo"], S["res"], S["P"]
    minx, miny, maxx, maxy = site.bounds
    fig, ax = plt.subplots(figsize=(13, 13 * (maxy - miny) / (maxx - minx) + 1.8), dpi=130)
    _fill(ax, site, fc="#eeeeee", ec="none")
    _fill(ax, S["vial"], fc="#d9d9d9", ec="none")
    _fill(ax, S["arroyo"], fc="#8c8f94", ec="none")
    for g in S["resid"]:
        _fill(ax, g, fc="#f7f7f7", ec="#999999", lw=0.3, hatch="///")
    for g in S["acd"]:
        _fill(ax, g, fc="#a9cf8e", ec="#4d7d33", lw=0.8)
    for g in S.get("am", []):
        _fill(ax, g, fc="#d5e8a6", ec="#7a8f3a", lw=0.8)
    if not cos:
        am_ = S.get("amen") or {}
        if am_.get("arboles"):
            ta = np.array(am_["arboles"])
            ax.scatter(ta[:, 0], ta[:, 1], s=16, c="#3f7d3a", alpha=0.75, linewidths=0, zorder=2)
        for q in am_.get("estac", []):
            _fill(ax, q, fc="#c9c9c9", ec="#6e6e6e", lw=0.5, hatch="|||", zorder=3)
        for ln in am_.get("ejes", []):
            a = np.array(ln.coords)
            ax.plot(a[:, 0], a[:, 1], color="#8a5a2b", lw=1.6, ls=(0, (1, 2)), zorder=6)
        for ln in am_.get("senderos", []):
            a = np.array(ln.coords)
            ax.plot(a[:, 0], a[:, 1], color="#b08d57", lw=1.3, ls=(0, (4, 2)), zorder=3)
        for q in am_.get("canchas", []):
            _fill(ax, q, fc="#2e6f57", ec="white", lw=1.2, zorder=3)
    for g in S["cb"]:
        _fill(ax, g, fc="#e9a66b", ec="#9a5a22", lw=0.8)
    for g in S.get("islas", []):
        _fill(ax, g, fc="#a9cf8e", ec="#4d7d33", lw=0.5)
    for g in S["inu"] + S["ptar"]:
        _fill(ax, g, fc="#7d6bb0", ec="#3f3170", lw=0.6)
    for g in S["cc"]:
        _fill(ax, g, fc="#d9534f", ec="#7d1f1c", lw=0.6)
    Zn = ZONAS[P["zona"]]
    for l in S["lotes"]:
        _fill(ax, l["geom"], fc="#f6e3ad" if cos else "#f3d58a", ec="#6b5a2a", lw=0.4)
        if cos:  # huella maxima de desplante segun COS
            lo, hi = 0.0, math.sqrt(l["area"]) / 2
            for _ in range(8):
                md = (lo + hi) / 2
                if l["geom"].buffer(-md).area > Zn["cos"] * l["area"]:
                    lo = md
                else:
                    hi = md
            _fill(ax, l["geom"].buffer(-hi), fc="#b0603a", ec="none")
    if S.get("glorieta"):
        c_, rg = S["glorieta"]
        _fill(ax, Point(c_).buffer(max(rg - P["local"]["arroyo"], 2.0), 32), fc="#a9cf8e", ec="#4d7d33", lw=0.6)
    if not S["fed"].is_empty:
        _fill(ax, S["fed"], fc="#8fc1ea", ec="#2f6ea8", lw=0.9, zorder=4)
        for q in polis(S["zr"]):
            ax.plot(*q.exterior.xy, color="#1f5c2e", lw=1.4, ls=(0, (5, 3)), zorder=5)
    if not C.plano and not cos:
        zmin, zmax = float(C.Z.min()), float(C.Z.max())
        paso = next((p for p in (0.5, 1, 2, 5, 10, 20, 50) if (zmax - zmin) / p <= 28), 100)
        cs = ax.contour(C.X, C.Y, C.Z, levels=np.arange(math.floor(zmin), zmax, paso), colors="#7a5c3c", linewidths=0.5, alpha=0.6)
        ax.clabel(cs, cs.levels[::2], fmt="%g", fontsize=6)
    for v in S["vias"]:
        a = np.array(v["geom"].coords)
        ax.plot(a[:, 0], a[:, 1], color="#b3261e" if v["tipo"] == "C" else "#1f3a93", lw=1.0 if v["tipo"] == "C" else 0.5, ls="-.")
    for g in S.get("puentes", []):
        a = np.array(g.coords)
        ax.plot(a[:, 0], a[:, 1], color="#6b3f1d", lw=3.0, solid_capstyle="butt", zorder=6)
        ax.plot(a[:, 0], a[:, 1], color="#f2e2c4", lw=1.2, ls=(0, (2, 2)), zorder=7)
    for g in S.get("puentes_viales", []):
        a = np.array(g.coords)
        ax.plot(a[:, 0], a[:, 1], color="#111111", lw=5.0, solid_capstyle="butt", zorder=6)
        ax.plot(a[:, 0], a[:, 1], color="#f2c94c", lw=2.0, ls=(0, (3, 2)), zorder=7)
    ax.plot(*site.exterior.xy, color="k", lw=1.6)
    ax.plot(*S["acceso"], marker="^", color="#b3261e", ms=13)
    for q in S.get("salidas") or []:
        if not q["principal"]:
            ax.plot(q["x"], q["y"], marker="^", color="#1f5fa8", ms=12, zorder=9)
        ax.annotate("SALIDA %d" % q["numero"], (q["x"], q["y"]), xytext=(6, 6), textcoords="offset points", fontsize=8, weight="bold",
                    color="#b3261e" if q["principal"] else "#1f5fa8", zorder=9)
    b = r["bruta"]
    t2 = ("COS %.1f: desplante maximo %s m2 | CUS %.1f: construccion maxima %s m2 | area libre en lotes %s m2" % (
        Zn["cos"], format(round(Zn["cos"] * r["habitacional"], 2), ","), Zn["cus"], format(round(Zn["cus"] * r["habitacional"], 2), ","),
        format(round((1 - Zn["cos"]) * r["habitacional"], 2), ","))) if cos else (
        "%d lotes %s | habitacional %.1f %% | comercial %.1f %% | vialidad %.1f %% | cesion %.2f %% | zona federal %.1f %% | casa club (privativa) %.1f %% | vendible %.1f %% | sin servir %.1f %%" % (
            r["lotes"], rotulo_zona(P), 100 * r["habitacional"] / b, 100 * r["comercial"] / b, 100 * r["vialidad"] / b, 100 * r["cesion"] / b,
            100 * r["restriccion"] / b, 100 * r["casa_club"] / b, 100 * (r["habitacional"] + r["comercial"] + r["casa_club"]) / b, 100 * r["residual"] / b))
    tr_ = S.get("terreno") or {}
    ax.set_title("%s - traza %s - %.2f ha - terreno: %s (pendiente media %.1f %%)\n%s" % (
        P["proyecto"], r["traza"], b / 1e4, tr_.get("clase", "s/d"), tr_.get("pend", 0.0), t2), fontsize=11)
    ley = [Patch(fc="#f3d58a", ec="#6b5a2a", label="Habitacional"), Patch(fc="#a9cf8e", ec="#4d7d33", label="Cesion (ACD): franjas, parques, isletas y ribera"),
           Patch(fc="#2e6f57", ec="white", label="Cancha"), Patch(fc="#c9c9c9", ec="#6e6e6e", hatch="|||", label="Estacionamiento (en cesion)"),
           Patch(fc="none", ec="#8a5a2b", ls=":", label="Sendero peatonal continuo"),
           Patch(fc="#e9a66b", ec="#9a5a22", label="Comercial"), Patch(fc="#7d6bb0", label="Infraestructura / PTAR"), Patch(fc="#d9534f", label="Casa club"),
           Patch(fc="#8c8f94", label="Vialidad"),
           Patch(fc="#8fc1ea", ec="#2f6ea8", label="Cuerpo de agua (zona federal)"),
           Patch(fc="none", ec="#1f5c2e", ls="--", label="Franja de %g m tras la ribera (cesion)" % P["franja_restriccion"]), Patch(fc="#6b3f1d", label="Puente peatonal")]
    if S["resid"]:
        ley.append(Patch(fc="#f7f7f7", ec="#999999", hatch="///", label="Zona sin calle que la sirva"))
    if S.get("puentes_viales"):
        ley.append(Patch(fc="#f2c94c", ec="#111111", label="Puente vehicular declarado"))
    am_l = S.get("amen") or {}
    fuera_l = (["Cuerpo de agua", "Franja de"] if S["fed"].is_empty else []) + ([] if S.get("puentes") else ["Puente"]) + \
              ([] if (am_l.get("canchas") and not cos) else ["Cancha"]) + ([] if (am_l.get("estac") and not cos) else ["Estacionamiento"]) + \
              ([] if (am_l.get("ejes") and not cos) else ["Sendero"])
    ley = [h for h in ley if not any(h.get_label().startswith(x) for x in fuera_l)]  # la leyenda solo lista lo que aparece en el dibujo
    if cos:
        ley.insert(1, Patch(fc="#b0603a", label="Desplante maximo (COS)"))
    # la leyenda va debajo del dibujo, fuera del predio, para no tapar lotes
    ax.legend(handles=ley, loc="upper center", bbox_to_anchor=(0.5, -0.005), ncol=4, fontsize=8, frameon=True, borderaxespad=0.0)
    ax.set_aspect("equal"); ax.set_xlim(minx - 10, maxx + 10); ax.set_ylim(miny - 10, maxy + 10); ax.axis("off")
    fig.savefig(ruta, bbox_inches="tight"); plt.close(fig)


def escribir_png_ras(S, ruta):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    site, C, r, P = S["site"], S["campo"], S["res"], S["P"]
    minx, miny, maxx, maxy = site.bounds
    fig, ax = plt.subplots(figsize=(13, 13 * (maxy - miny) / (maxx - minx) + 1.8), dpi=130)
    _fill(ax, site, fc="#f2f2f2", ec="none")
    for l in S["lotes"]:
        _fill(ax, l["geom"], fc="#fbf3d9", ec="#c9bd96", lw=0.3)
    if not C.plano:
        zmin, zmax = float(C.Z.min()), float(C.Z.max())
        paso = next((p for p in (0.5, 1, 2, 5, 10, 20, 50) if (zmax - zmin) / p <= 28), 100)
        cs = ax.contour(C.X, C.Y, C.Z, levels=np.arange(math.floor(zmin), zmax, paso), colors="#7a5c3c", linewidths=0.5, alpha=0.6)
        ax.clabel(cs, cs.levels[::2], fmt="%g", fontsize=6)
    xs, ys, hs = [], [], []
    for v in S["vias"]:
        for c, zt_, zr_ in v.get("perfil") or []:
            xs.append(c[0]); ys.append(c[1]); hs.append(zr_ - zt_)
    lim = max(1.0, float(np.percentile(np.abs(hs), 98))) if hs else 1.0
    sc = ax.scatter(xs, ys, c=hs, cmap="RdBu", vmin=-lim, vmax=lim, s=14, zorder=5)
    cb = fig.colorbar(sc, ax=ax, shrink=0.5, pad=0.01)
    cb.set_label("Rasante menos terreno natural (m): rojo = corte, azul = relleno")
    ax.plot(*site.exterior.xy, color="k", lw=1.6)
    ax.set_title("%s - rasantes y terracerias de vialidad\ncorte %s m3 | relleno %s m3 | altura maxima %.1f m | pendiente maxima de rasante %.1f %%" % (
        P["proyecto"], format(round(r["corte"]), ","), format(round(r["relleno"]), ","),
        max([max(v["h_corte"], v["h_relleno"]) for v in S["vias"]] or [0]), max([v["ras_max"] for v in S["vias"]] or [0])), fontsize=11)
    ax.set_aspect("equal"); ax.set_xlim(minx - 10, maxx + 10); ax.set_ylim(miny - 10, maxy + 10); ax.axis("off")
    fig.savefig(ruta, bbox_inches="tight"); plt.close(fig)


def escribir_xlsx(S, corr, ruta):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    F = "Century Gothic"
    f0, fb, fh = Font(name=F, size=10), Font(name=F, size=10, bold=True), Font(name=F, size=10, bold=True, color="FFFFFF")
    fin = Font(name=F, size=10, color="0000FF")
    hd = PatternFill("solid", fgColor="1F3864")
    NF, bd = '#,##0.00;(#,##0.00)', Border(bottom=Side(style="thin", color="999999"))
    P, R, Zn = S["P"], S["res"], ZONAS[S["P"]["zona"]]
    wb = Workbook()

    def hoja(ws, tit, cols, anchos):
        ws["A1"] = tit; ws["A1"].font = Font(name=F, size=13, bold=True, color="1F3864")
        ws["A2"] = "%s - traza %s" % (P["proyecto"], R["traza"]); ws["A2"].font = f0
        for j, c in enumerate(cols, 1):
            x = ws.cell(4, j, c); x.font = fh; x.fill = hd; x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[x.column_letter].width = anchos[j - 1]
        ws.freeze_panes = "A5"

    def fila(ws, r, vals, fuente=f0, ent=()):
        for j, v in enumerate(vals, 1):
            x = ws.cell(r, j, v); x.font = fuente; x.border = bd
            if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("=")):
                x.number_format = "0" if j in ent else NF

    wr = wb.active; wr.title = "RESUMEN"
    wl, wm, wu, wv, wc, wp, wo = (wb.create_sheet(n) for n in ("LOTES", "MANZANAS", "ACD_CB", "VIALIDADES", "COMPARATIVO", "PARAMETROS", "OBSERVACIONES"))
    hoja(wp, "PARAMETROS (editables en azul; volver a correr el motor para aplicar)", ["Parametro", "Valor"], [46, 18])
    pr = [("Zona", rotulo_zona(P)), ("Superficie minima de lote (m2)", Zn["sup"]), ("Frente minimo de lote (m)", Zn["frente"]), ("COS", Zn["cos"]), ("CUS", Zn["cus"]),
          ("Lote tipo: frente (m)", P["lote"]["frente"]), ("Lote tipo: fondo (m)", P["lote"]["fondo"]),
          ("Meta vendible minima (%)", P["meta_vendible"][0]), ("Meta vendible maxima (%)", P["meta_vendible"][1]),
          ("Meta vialidad minima (%)", P["meta_vialidad"][0]), ("Meta vialidad maxima (%)", P["meta_vialidad"][1]),
          ("Cesion requerida (%)", P["cesion_pct"]), ("Comercial solicitado (%)", P["comercial_pct"]),
          ("Seccion colectora (m)", R["sec_colectora"]), ("Seccion local (m)", R["sec_local"]), ("Largo de manzana (m)", P["manzana_largo"]),
          ("Franja de restriccion por lado (m)", P["franja_restriccion"])]
    for i, (k, v) in enumerate(pr):
        fila(wp, 5 + i, [k, v], fin); wp.cell(5 + i, 1).font = f0
    hoja(wl, "CUADRO DE LOTES", ["Lote", "Manzana", "Superficie (m2)", "Frente (m)", "Fondo medio (m)", "Cota (m)", "Pendiente (%)",
                                 "Desplante max. COS (m2)", "Construccion max. CUS (m2)", "Area libre (m2)", "Frente minimo", "Superficie minima"],
         [13, 10, 14, 11, 13, 11, 12, 15, 16, 13, 12, 13])
    r = 5
    for l in S["lotes"]:
        fila(wl, r, [l["num"], l["mz"], round(l["area"], 2), round(l["frente"], 2), "=ROUND(C%d/D%d,2)" % (r, r), round(l["cota"], 2), round(l["pend"], 2),
                     "=ROUND(C%d*PARAMETROS!$B$8,2)" % r, "=ROUND(C%d*PARAMETROS!$B$9,2)" % r, "=ROUND(C%d-H%d,2)" % (r, r),
                     '=IF(D%d>=PARAMETROS!$B$7,"CUMPLE","REVISAR")' % r, '=IF(C%d>=PARAMETROS!$B$6,"CUMPLE","REVISAR")' % r], ent=(2,))
        r += 1
    ul = max(r - 1, 5)
    fila(wl, r, ["TOTAL", "=COUNTA(A5:A%d)" % ul, "=ROUND(SUM(C5:C%d),2)" % ul, "", "", "", "", "=ROUND(SUM(H5:H%d),2)" % ul,
                 "=ROUND(SUM(I5:I%d),2)" % ul, "=ROUND(SUM(J5:J%d),2)" % ul, '=COUNTIF(K5:K%d,"REVISAR")' % ul, '=COUNTIF(L5:L%d,"REVISAR")' % ul], fb, ent=(2, 11, 12))
    hoja(wm, "TABLA DE MANZANAS", ["Manzana", "Total de lotes", "Superficie (m2)", "Lote promedio (m2)"], [12, 14, 16, 18])
    mzs = sorted({l["mz"] for l in S["lotes"]})
    for i, m in enumerate(mzs):
        rr_ = 5 + i
        fila(wm, rr_, [m, "=COUNTIF(LOTES!B$5:B$%d,A%d)" % (ul, rr_), "=ROUND(SUMIF(LOTES!B$5:B$%d,A%d,LOTES!C$5:C$%d),2)" % (ul, rr_, ul),
                       "=IF(B%d>0,ROUND(C%d/B%d,2),0)" % (rr_, rr_, rr_)], ent=(1, 2))
    um = 4 + max(len(mzs), 1)
    fila(wm, um + 1, ["TOTAL", "=SUM(B5:B%d)" % um, "=ROUND(SUM(C5:C%d),2)" % um], fb, ent=(2,))
    hoja(wu, "AREAS DE CESION Y COMERCIO", ["Clave", "Uso", "Superficie (m2)"], [12, 34, 16])
    r = 5
    for nom, uso, key in (("ACD", "Area de cesion para destinos", "acd"), ("CB", "Comercio barrial", "cb"), ("INU", "Infraestructura urbana", "inu"),
                          ("PTAR", "Planta de tratamiento (dentro de la cesion)", "ptar"), ("CC", "Casa club (area privativa)", "cc"), ("AV", "Isleta verde (parte de la cesion)", "islas"),
                          ("SS", "Zona sin calle que la sirva", "resid")):
        for i, g in enumerate(S[key]):
            fila(wu, r, ["%s-%02d" % (nom, i + 1), uso, round(g.area, 2)]); r += 1
    uu = max(r - 1, 5)
    hoja(wv, "TABLA DE VIALIDAD, RASANTES Y TERRACERIAS", ["Tramo", "Jerarquia", "Longitud (m)", "Seccion (m)", "Pend. terreno max (%)", "Pend. rasante max (%)",
                                   "Pend. norma (%)", "Corte (m3)", "Relleno (m3)", "Altura max corte (m)", "Altura max terraplen (m)", "Radio min (m)", "Radio norma (m)",
                                   "Rasante", "Radio"], [9, 22, 12, 11, 13, 13, 11, 13, 13, 12, 13, 11, 11, 11, 11])
    r = 5
    for v in S["vias"]:
        J = JERARQ[v["jer"]]
        nomj = {"C": "Ingreso: ", "A": "Afectacion: "}.get(v["tipo"], "") + v["jer"]
        fila(wv, r, [v["id"], nomj, round(v["long"], 2), round(v["R"], 2), round(v.get("tn_max", v["pend"]), 2), round(v.get("ras_max", 0.0), 2), J["pend"],
                     round(v.get("corte", 0.0), 2), round(v.get("relleno", 0.0), 2), round(v.get("h_corte", 0.0), 2), round(v.get("h_relleno", 0.0), 2),
                     round(v["radio"], 2) if v["radio"] < 9000 else "recta", J["radio"], '=IF(F%d<=G%d+0.01,"CUMPLE","REVISAR")' % (r, r),
                     '=IF(ISNUMBER(L%d),IF(L%d>=M%d,"CUMPLE","REVISAR"),"CUMPLE")' % (r, r, r)])  # un tramo recto no tiene radio: no se escribe 9999
        r += 1
    uv = max(r - 1, 5)
    fila(wv, r, ["TOTAL", "", "=ROUND(SUM(C5:C%d),2)" % uv, "", "", "", "", "=ROUND(SUM(H5:H%d),2)" % uv, "=ROUND(SUM(I5:I%d),2)" % uv], fb)
    wq = wb.create_sheet("RASANTES")
    hoja(wq, "PERFILES: TERRENO NATURAL Y RASANTE (a cada 5 m)", ["Tramo", "Cadenamiento (m)", "X", "Y", "Terreno natural (m)", "Rasante (m)", "Espesor (m)"],
         [9, 16, 14, 14, 18, 14, 13])
    r = 5
    for v in S["vias"]:
        pf = v.get("perfil") or []
        d = v["long"] / max(len(pf) - 1, 1)
        for i, (c, zt_, zr_) in enumerate(pf):
            fila(wq, r, [v["id"], round(i * d, 2), round(c[0], 2), round(c[1], 2), round(zt_, 2), round(zr_, 2), "=ROUND(F%d-E%d,2)" % (r, r)]); r += 1
    hoja(wr, "CUADRO DE SUPERFICIES", ["Concepto", "Superficie (m2)", "% del area bruta", "Meta minima (%)", "Meta maxima (%)", "Estatus"], [46, 17, 15, 14, 14, 12])
    sm = lambda k: 'SUMIF(ACD_CB!A5:A%d,"%s*",ACD_CB!C5:C%d)' % (uu, k, uu)
    fl = [("Area bruta", round(R["bruta"], 2), None, None),
          ("Zona federal (cuerpo de agua) y afectaciones", round(R["restriccion"], 2), None, None),
          ("Area neta", "=ROUND(B5-B6,2)", None, None),
          ("Habitacional (%s)" % rotulo_zona(P), "=LOTES!C%d" % (ul + 1), None, None),
          ("Comercial (CB)", "=ROUND(%s,2)" % sm("CB"), None, None),
          ("Vendible / privativo (habitacional + comercial + casa club)", "=ROUND(B8+B9+%s,2)" % sm("CC"), "=PARAMETROS!B12", "=PARAMETROS!B13"),
          ("Vialidad (incluye puentes declarados)", "=ROUND(B5-B6-B8-B9-B12-B13-B14-B16,2)", "=PARAMETROS!B14", "=PARAMETROS!B15"),
          ("Cesion para destinos (franjas, parques, ribera, isletas y planta de tratamiento)", "=ROUND(%s+%s+%s,2)" % (sm("ACD"), sm("PTAR"), sm("AV")), "=PARAMETROS!B16", None),
          ("Infraestructura urbana", "=ROUND(%s,2)" % sm("INU"), None, None),
          ("Casa club (privativa, ya sumada en lo vendible)", "=ROUND(%s,2)" % sm("CC"), None, None),
          ("Isletas verdes (ya sumadas en la cesion)", "=ROUND(%s,2)" % sm("AV"), None, None),
          ("Zonas sin calle que las sirva", "=ROUND(%s,2)" % sm("SS"), None, None)]
    for i, (c, v, lo, hi) in enumerate(fl):
        rr_ = 5 + i
        est = ""
        if lo and hi:
            est = '=IF(AND(C%d>=D%d,C%d<=E%d),"CUMPLE","REVISAR")' % (rr_, rr_, rr_, rr_)
        elif lo:
            est = '=IF(ABS(C%d-D%d)<=0.05,"CUMPLE","REVISAR")' % (rr_, rr_)
        fila(wr, rr_, [c, v, "=ROUND(B%d/$B$5*100,2)" % rr_, lo if lo else "", hi if hi else "", est])
    ex = [("Numero de lotes habitacionales", "=LOTES!B%d" % (ul + 1), "lote"), ("Lote promedio", "=IF(B18>0,ROUND(B8/B18,2),0)", "m2"),
          ("Densidad bruta", "=ROUND(B18/(B5/10000),2)", "viv/ha"), ("Longitud de vialidad", "=VIALIDADES!C%d" % (uv + 1), "m"),
          ("Vialidad por lote", "=IF(B18>0,ROUND(B21/B18,2),0)", "m/lote"), ("Retornos", R["retornos"], "pza"),
          ("Desplante maximo (COS)", "=LOTES!H%d" % (ul + 1), "m2"), ("Construccion maxima (CUS)", "=LOTES!I%d" % (ul + 1), "m2"),
          ("Corte en vialidades", "=VIALIDADES!H%d" % (uv + 1), "m3"), ("Relleno en vialidades", "=VIALIDADES!I%d" % (uv + 1), "m3"),
          ("Balance (corte menos relleno)", "=ROUND(B26-B27,2)", "m3"), ("Terracerias por lote", "=IF(B18>0,ROUND((B26+B27)/B18,2),0)", "m3/lote")]
    for i, (c, v, u) in enumerate(ex):
        fila(wr, 18 + i, [c, v, u], ent=(2,) if u in ("lote", "pza") else ())
    hoja(wc, "COMPARATIVO DE TRAZAS", ["Traza", "Lotes", "Habitacional (%)", "Comercial (%)", "Vialidad (%)", "Cesion (%)", "Residual (%)", "Observaciones"],
         [26, 9, 15, 14, 13, 12, 13, 15])
    for i, c in enumerate(sorted(corr, key=lambda s: -s["puntaje"])):
        q = c["res"]; b = q["bruta"]
        fila(wc, 5 + i, [q["traza"], q["lotes"], round(100 * q["habitacional"] / b, 2), round(100 * q["comercial"] / b, 2), round(100 * q["vialidad"] / b, 2),
                         round(100 * q["cesion"] / b, 2), round(100 * q["residual"] / b, 2), len(c["obs"])], ent=(2, 8))
    hoja(wo, "OBSERVACIONES", ["Observacion"], [130])
    for i, o in enumerate(S["obs"] or ["Sin observaciones."]):
        fila(wo, 5 + i, [o])
    wb.save(ruta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dxf"); ap.add_argument("--params"); ap.add_argument("--out", default="salida")
    a = ap.parse_args()
    U = json.load(open(a.params, encoding="utf-8")) if a.params else {}
    P = T.merge(DEF, U)
    # norma del estado (carpeta normas/): parametros "estado" (por omision jalisco) y "tipo_fraccionamiento"
    import normas
    if normas.clave(P.get("estado") or "jalisco") == "jalisco" and (P.get("tipo_fraccionamiento") or P["zona"]) not in ZONAS:
        sys.exit("ERROR: la zona '%s' no existe. Zonas validas: %s." % (P.get("tipo_fraccionamiento") or P["zona"], ", ".join(ZONAS)))
    try:
        NR = normas.aplicar(P, P.get("estado") or "jalisco", P.get("tipo_fraccionamiento"), usuario=U, zonas=ZONAS)
    except ValueError as x:
        sys.exit("ERROR: %s" % x)
    P = NR["P"]
    if NR["estado"] == "jalisco":
        P["zona"] = NR["tipo"]
    else:
        ZONAS[P["zona"]] = NR["zona_motor"]  # la zona del estado se suma a la tabla sin tocar las de Jalisco
        print("  norma: %s, %s | cesion objetivo %.2f %% del area bruta | lote minimo %.2f m2, frente minimo %.2f m" % (
            NR["nombre_estado"], NR["nombre_tipo"], P["cesion_pct"], NR["zona_motor"]["sup"], NR["zona_motor"]["frente"]))
        for x in NR["advertencias"] + (["datos %s: %s" % (normas.SIN_FUENTE, "; ".join(NR["sin_fuente"]))] if NR["sin_fuente"] else []):
            print("  AVISO de norma: %s" % x)
    Z = ZONAS[P["zona"]]
    L = P["lote"]
    L["frente_min"] = max(L["frente_min"] or 0, Z["frente"])
    L["area_min"] = max(L["area_min"] or 0, Z["sup"])
    site, curvas, acc, ent, lim = T.leer_dxf(a.dxf, P)
    os.makedirs(a.out, exist_ok=True)
    corr = optimizar(site, curvas, P["acceso"] or acc, P)
    if not corr:
        sys.exit("ERROR: ninguna traza fue viable con estos parametros.")
    S = max(corr, key=lambda s: s["puntaje"])
    S["obs"] = normas.observaciones(NR, S["res"], S["obs"])
    registrar_salidas(S, P.get("_salidas") or {})
    base = os.path.join(a.out, P["proyecto"].replace(" ", "_"))
    escribir_dxf(S, ent, base + "_lotificacion.dxf")
    escribir_png(S, base + "_lotificacion.png")
    escribir_png(S, base + "_cos.png", cos=True)
    escribir_png_ras(S, base + "_rasantes.png")
    escribir_xlsx(S, corr, base + "_cuadros.xlsx")
    import pickle
    est = {k: S[k] for k in ("site", "vias", "vial", "arroyo", "manzanas", "lotes", "acd", "cb", "inu", "ptar", "cc", "islas", "fed", "zr", "finales", "acceso", "res", "glorieta", "puentes")}
    est["P"] = {k: v for k, v in P.items()}
    est["amen"] = S.get("amen")
    est["salidas"] = S.get("salidas") or []
    est["jerarq"] = JERARQ
    est["franja"] = S.get("franja_lin") or []
    cp_ = S["campo"]
    est["dem"] = None if cp_.plano else (np.array(cp_.X[0, :]), np.array(cp_.Y[:, 0]), np.array(cp_.Z))
    est["norma"] = normas.resumen(NR, S["res"])  # para que planos y memorias citen la norma aplicada y no la de Jalisco
    pickle.dump(est, open(base + "_estado.pkl", "wb"))  # de aqui parten los planos de ingenieria (planos.py)
    r = S["res"]; b = r["bruta"]
    out = dict({k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()},
               pct=dict(habitacional=round(100 * r["habitacional"] / b, 2), comercial=round(100 * r["comercial"] / b, 2), vialidad=round(100 * r["vialidad"] / b, 2),
                        cesion=round(100 * r["cesion"] / b, 2), restriccion=round(100 * r["restriccion"] / b, 2), residual=round(100 * r["residual"] / b, 2)),
               salidas=S.get("salidas") or [], norma=normas.resumen(NR, r), observaciones=S["obs"],
               trazas=[dict(traza=c["res"]["traza"], lotes=c["res"]["lotes"], habitacional=round(100 * c["res"]["habitacional"] / b, 2),
                            vialidad=round(100 * c["res"]["vialidad"] / b, 2), puntaje=round(c["puntaje"], 2)) for c in sorted(corr, key=lambda s: -s["puntaje"])])
    json.dump(out, open(base + "_resumen.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in out.items() if k != "observaciones"}, indent=1, ensure_ascii=False))
    print("observaciones: %d" % len(S["obs"]))


if __name__ == "__main__":
    import entradas  # revisa las entradas y convierte cualquier falla en un mensaje llano, sin traza
    entradas.correr(main, "motor")
