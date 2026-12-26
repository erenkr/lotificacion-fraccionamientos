#!/usr/bin/env python3
"""Planos de ingenieria a partir de la lotificacion del motor (archivo *_estado.pkl).
Uso: python3 planos.py salida/PROYECTO_estado.pkl --out planos [--dxf predio_original.dxf]
Entrega: LOT (manzanero), VTRA (vialidades), N-R (niveles y rasantes con perfiles), AP (agua potable),
DS (drenaje sanitario), RE (red electrica y alumbrado) en DXF + PNG, y la memoria de calculo en Excel."""
import argparse, heapq, math, os, pickle, sys
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, substring, unary_union

PAVIMENTOS = {  # capas de arriba hacia abajo: (nombre, espesor en m, coeficiente estructural AASHTO a_i, drenaje m_i). Espesores de anteproyecto.
    "empedrado": [("Empedrado zampeado: piedra asentada y junteada con mortero", 0.15, 0.20, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
                  ("Subbase compactada al 95 %", 0.15, 0.11, 1.0)],
    "adoquin": [("Adoquin de concreto de 8 cm sobre cama de arena de 4 cm", 0.12, 0.44, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
                ("Subbase compactada al 95 %", 0.15, 0.11, 1.0)],
    "asfalto": [("Carpeta de concreto asfaltico", 0.05, 0.44, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0), ("Subbase compactada al 95 %", 0.20, 0.11, 1.0)],
    "concreto": [("Losa de concreto hidraulico MR-42", 0.15, 0.50, 1.0), ("Base hidraulica compactada al 100 %", 0.15, 0.14, 1.0)],
    "hibrido": [("Huellas de concreto hidraulico con empedrado zampeado", 0.15, 0.30, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
                ("Subbase compactada al 95 %", 0.15, 0.11, 1.0)]}

DEF = dict(pavimento="empedrado", geocelda="base", geocelda_factor=1.3, esal=[200000.0, 50000.0], cbr=5.0, confiabilidad_zr=-0.674, so=0.45, dpsi=2.2, bombeo=2.0, talud=1.5,
           cables_bt=[["Al XLP 1/0 AWG", 0.66, 120.0], ["Al XLP 3/0 AWG", 0.42, 155.0], ["Al XLP 350 kcmil", 0.20, 250.0]],
           hab_viv=5.0, dotacion=300.0, cvd=1.40, cvh=1.55, aportacion=0.80, manning=0.010, q_min=1.5, seguridad=1.5, hw_c=150.0,
           carga_fuente=15.0, contra_tol=2.0, ef_bomba=0.6, d_imp=0.100, c_esc=0.75, i_lluvia=80.0, pres_min=10.0, pres_max=50.0, kva_viv=1.5, kva_trafo=100.0, dv_max=3.0, contra=60.0, carga_trafo=0.80,
           w_lum=60.0, sep_lum=30.0, tramo_max=80.0, colchon=0.90, s_min=0.004, prof_max=5.5,
           diam_ds=[0.25, 0.30, 0.38, 0.45, 0.61], diam_ap=[0.076, 0.102, 0.152, 0.203, 0.254, 0.305], v_ap=1.5)


def polis(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [x for x in getattr(g, "geoms", []) if x.geom_type == "Polygon" and not x.is_empty]


# ------------------------------------------------------------------ lienzo: mismas primitivas a DXF y a PNG
class Plano:
    def __init__(self, clave, titulo, E, ent=None):
        self.clave, self.titulo, self.E, self.ent = clave, titulo, E, ent
        self.capas, self.L, self.T, self.C = {}, [], [], []

    def capa(self, n, color):
        self.capas[n] = color

    def linea(self, pts, capa, cerrar=False):
        self.L.append((list(pts), capa, cerrar))

    def pol(self, g, capa):
        for p in polis(g):
            self.linea(p.exterior.coords, capa, True)
            for r in p.interiors:
                self.linea(r.coords, capa, True)

    def texto(self, s, x, y, h, capa, al="MC", rot=0.0):
        self.T.append((str(s), x, y, h, capa, al, rot))

    def circ(self, x, y, r, capa):
        self.C.append((x, y, r, capa))

    def tabla(self, x0, y1, filas, anchos, capa, hf=7.0, ht=2.8):
        """filas: lista de listas; la primera es el titulo (una celda) y la segunda el encabezado."""
        W = sum(anchos)
        for i, f in enumerate(filas):
            yy = y1 - i * hf
            self.linea([(x0, yy), (x0 + W, yy), (x0 + W, yy - hf), (x0, yy - hf)], capa, True)
            if len(f) == 1:
                self.texto(f[0], x0 + 3, yy - hf / 2, ht * 1.15, capa, "ML")
                continue
            xx = x0
            for j, c in enumerate(f):
                if isinstance(c, (int, float)):
                    self.texto(format(c, ",.2f") if isinstance(c, float) else str(c), xx + anchos[j] - 2.5, yy - hf / 2, ht, capa, "MR")
                else:
                    self.texto(c, xx + 2.5, yy - hf / 2, ht, capa, "ML")
                xx += anchos[j]
        xx = x0
        for a in anchos[:-1]:
            xx += a
            self.linea([(xx, y1 - hf), (xx, y1 - len(filas) * hf)], capa)
        return y1 - len(filas) * hf

    def base(self, lotes_txt=False, tenue=True, cad=False):  # los cadenamientos solo van en el plano de rasantes
        E = self.E
        self.capa("POLIGONO", 7); self.capa("BASE-PARAMENTO", 8); self.capa("BASE-GUARNICION", 9); self.capa("BASE-LOTES", 8 if tenue else 2)
        self.capa("BASE-CESION", 3); self.capa("BASE-AGUA", 5); self.capa("BASE-TEXTO", 8); self.capa("PIE-DE-PLANO", 7)
        self.pol(E["site"], "POLIGONO")
        self.pol(unary_union(E["manzanas"]), "BASE-PARAMENTO")
        self.pol(E["arroyo"], "BASE-GUARNICION")
        for l in E["lotes"]:
            self.pol(l["geom"], "BASE-LOTES")
            if lotes_txt:
                c = l["geom"].representative_point()
                self.texto(l["num"].split("-")[1][1:], c.x, c.y + 0.6, 1.0, "LOT-NUMERO")
                self.texto("%.2f" % l["area"], c.x, c.y - 0.8, 0.6, "LOT-AREA")
        for k in ("acd", "islas", "ptar"):
            for g in E[k]:
                self.pol(g, "BASE-CESION")
        for k in ("cb", "cc", "inu"):
            for g in E[k]:
                self.pol(g, "BASE-PARAMENTO")
        self.pol(E["fed"], "BASE-AGUA")
        if cad:
            cadenamientos(self, E)
        self.capa("VIAL-NOMBRE", 8)
        vistos = set()
        for v in sorted(E["vias"], key=lambda v: -v["long"]):
            if v.get("calle") and v["calle"] not in vistos:
                vistos.add(v["calle"])
                m = v["geom"].interpolate(0.35, normalized=True)
                self.texto(v["calle"], m.x, m.y - 0.2, 2.0, "VIAL-NOMBRE", rot=rot_de(v["geom"]))
        mnx, mny, mxx, mxy = E["site"].bounds
        # pie de plano, norte y escala grafica
        x0, y0 = mnx, mny - 45
        self.linea([(x0, y0), (x0 + 330, y0), (x0 + 330, y0 + 28), (x0, y0 + 28)], "PIE-DE-PLANO", True)
        self.texto(E["P"]["proyecto"], x0 + 5, y0 + 20, 5.0, "PIE-DE-PLANO", "ML")
        self.texto("%s  -  %s" % (self.clave, self.titulo), x0 + 5, y0 + 11, 3.6, "PIE-DE-PLANO", "ML")
        self.texto("Coordenadas UTM, cotas en metros. Anteproyecto para revision; no sustituye el proyecto ejecutivo firmado.", x0 + 5, y0 + 4, 2.2, "PIE-DE-PLANO", "ML")
        xr, campos = x0 + 340, ["FRACCIONAMIENTO:  " + E["P"]["proyecto"], "PROPIETARIO:", "DIRECTOR RESPONSABLE EN PROYECTO DE URBANIZACION / CLAVE:", "DIRECTOR RESPONSABLE EN OBRA DE URBANIZACION / CLAVE:",
                              "FIRMA DE PERITO:", "DISENO:                         DIBUJO:                         REVISO:", "CONTENIDO:  " + self.titulo,
                              "CLAVE:  %s          FECHA:                    ESCALA:  indicada          LAMINA:  1 / 1" % self.clave, "SELLOS DE AUTORIZACION:"]
        for i, c in enumerate(campos):
            self.linea([(xr, y0 + 28 - i * 7), (xr + 250, y0 + 28 - i * 7), (xr + 250, y0 + 21 - i * 7), (xr, y0 + 21 - i * 7)], "PIE-DE-PLANO", True)
            self.texto(c, xr + 3, y0 + 24.5 - i * 7, 2.2, "PIE-DE-PLANO", "ML")
        xe, ye = x0 + 240, y0 + 8
        for i in range(4):
            self.linea([(xe + 20 * i, ye), (xe + 20 * i + 20, ye), (xe + 20 * i + 20, ye + (2 if i % 2 == 0 else 1)), (xe + 20 * i, ye + (2 if i % 2 == 0 else 1))], "PIE-DE-PLANO", True)
        self.texto("0        20       40       60       80 m", xe + 40, ye + 6, 2.2, "PIE-DE-PLANO")
        xn, yn = mxx + 12, mxy + 5
        self.linea([(xn, yn), (xn, yn + 22)], "PIE-DE-PLANO"); self.linea([(xn - 3, yn + 15), (xn, yn + 22), (xn + 3, yn + 15)], "PIE-DE-PLANO")
        self.texto("N", xn, yn + 27, 4.0, "PIE-DE-PLANO")

    def notas(self, x0, y1, titulo, lineas, capa="NOTAS", h=2.3):
        self.capa(capa, 7)
        self.texto(titulo, x0, y1, h * 1.3, capa, "ML")
        for i, t in enumerate(lineas):
            self.texto(t, x0, y1 - (i + 1.3) * h * 2.0, h, capa, "ML")
        return y1 - (len(lineas) + 2) * h * 2.0

    def guardar(self, base):
        import ezdxf
        from ezdxf.enums import TextEntityAlignment as A
        al = {"MC": A.MIDDLE_CENTER, "ML": A.MIDDLE_LEFT, "MR": A.MIDDLE_RIGHT}
        doc = ezdxf.new("R2010", setup=True)
        doc.units = 6
        msp = doc.modelspace()
        doc.layers.add("00-ORIGINAL", color=8)
        for k, c in self.capas.items():
            doc.layers.add(k, color=c)
        if self.ent:  # dibujo original de fondo, tenue
            blk = doc.blocks.new("ORIGINAL")
            for e in self.ent:
                if e["zvar"] < 1e-9:
                    blk.add_lwpolyline([q[:2] for q in e["pts"]], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8, "elevation": e["z"]})
                else:
                    blk.add_polyline3d(e["pts"], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8})
            msp.add_blockref("ORIGINAL", (0, 0), dxfattribs={"layer": "00-ORIGINAL"})
        for pts, capa, cer in self.L:
            if capa not in self.capas:
                doc.layers.add(capa, color=7); self.capas[capa] = 7
            msp.add_lwpolyline([(p[0], p[1]) for p in pts], close=cer, dxfattribs={"layer": capa})
        for x, y, r, capa in self.C:
            msp.add_circle((x, y), r, dxfattribs={"layer": capa})
        for s, x, y, h, capa, a_, rot in self.T:
            if capa not in self.capas:
                doc.layers.add(capa, color=7); self.capas[capa] = 7
            msp.add_text(s, height=h, dxfattribs={"layer": capa, "rotation": rot}).set_placement((x, y), align=al[a_])
        doc.saveas(base + ".dxf")
        self.png(base + ".png")

    def png(self, ruta):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import LineCollection
        aci = {1: "#d62728", 2: "#b8a200", 3: "#3a9a3a", 4: "#17a2b8", 5: "#1f5fd0", 6: "#c0399f", 7: "#111111", 8: "#b5b5b5", 9: "#cfcfcf",
               30: "#ff7f0e", 140: "#4a6fa5", 200: "#7b4fa3", 34: "#8a5a2b"}
        xs = [p[0] for pts, _, _ in self.L for p in pts]; ys = [p[1] for pts, _, _ in self.L for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        fw = 22.0
        fig, ax = plt.subplots(figsize=(fw, max(6.0, fw * h / w)))
        por = {}
        for pts, capa, cer in self.L:
            a = list(pts) + ([pts[0]] if cer else [])
            por.setdefault(capa, []).append(np.array([(p[0], p[1]) for p in a]))
        for capa, segs in por.items():
            c = aci.get(self.capas.get(capa, 7), "#444444")
            base_ = capa.startswith("BASE") or capa == "LOT-AREA"
            ax.add_collection(LineCollection(segs, colors=c, linewidths=0.35 if base_ else (1.6 if capa.startswith(("AP-TUB", "DS-TUB", "RE-MEDIA", "VIAL-EJE", "RAS-RASANTE")) else 0.7), zorder=1 if base_ else 3))
        for x, y, r, capa in self.C:
            ax.add_patch(plt.Circle((x, y), r, fill=False, ec=aci.get(self.capas.get(capa, 7), "#444444"), lw=0.9, zorder=4))
        pt_m = 72 * fw / w  # puntos de fuente por metro de dibujo
        for s, x, y, hh, capa, a_, rot in self.T:
            fs = hh * pt_m * 0.95
            if fs < 0.6:
                continue
            ax.text(x, y, s, fontsize=fs, ha={"MC": "center", "ML": "left", "MR": "right"}[a_], va="center", rotation=rot, rotation_mode="anchor",
                    color=aci.get(self.capas.get(capa, 7), "#222222") if not capa.startswith("BASE") else "#888888", zorder=5)
        ax.set_xlim(min(xs) - 5, max(xs) + 5); ax.set_ylim(min(ys) - 5, max(ys) + 5)
        ax.set_aspect("equal"); ax.axis("off")
        fig.savefig(ruta, dpi=110, bbox_inches="tight", facecolor="white")
        fig.savefig(ruta[:-4] + ".pdf", bbox_inches="tight", facecolor="white")  # el mismo plano en PDF vectorial
        plt.close(fig)


# ------------------------------------------------------------------ red de calles subdividida en tramos
def nk(p):
    return (int(round(p[0] * 2)), int(round(p[1] * 2)))


def nombrar(E):
    V = E["vias"]
    pad = list(range(len(V)))

    def f(i):
        while pad[i] != i:
            pad[i] = pad[pad[i]]; i = pad[i]
        return i

    ext = {}
    for i, v in enumerate(V):
        c = list(v["geom"].coords)
        for k, (p0, p1) in ((nk(c[0]), (c[0], v["geom"].interpolate(min(8, v["long"])).coords[0])), (nk(c[-1]), (c[-1], v["geom"].interpolate(max(v["long"] - 8, 0)).coords[0]))):
            d = np.array(p1) - np.array(p0)
            ext.setdefault(k, []).append((i, d / (np.linalg.norm(d) + 1e-12)))
    for k, lst in ext.items():
        usados = set()
        par = sorted(((float(a[1] @ b[1]), a[0], b[0]) for x, a in enumerate(lst) for b in lst[x + 1:]), key=lambda t: t[0])
        for cs, i, j in par:  # los dos tramos mas opuestos en el nodo son la misma calle
            if cs < -0.9 and i not in usados and j not in usados and (V[i]["tipo"] == "C") == (V[j]["tipo"] == "C"):
                pad[f(i)] = f(j); usados |= {i, j}
    for i, v in enumerate(V):
        if v["tipo"] == "C":
            pad[f(i)] = f(next(j for j, w in enumerate(V) if w["tipo"] == "C"))
    grupos = {}
    for i in range(len(V)):
        grupos.setdefault(f(i), []).append(i)
    orden = sorted(grupos.values(), key=lambda g: (not any(V[i]["tipo"] == "C" for i in g), -max(V[i]["geom"].centroid.y for i in g)))
    n = 0
    for g in orden:
        if any(V[i]["tipo"] == "C" for i in g):
            nom = "AV. PRINCIPAL"
        else:
            n += 1; nom = "CALLE %d" % n
        for i in g:
            V[i]["calle"] = nom
    return len(orden)


def cadenar(E):
    """Cadenamiento continuo por calle: cada tramo guarda su km de inicio y si corre en sentido contrario al de la calle."""
    V = E["vias"]
    por = {}
    for i, v in enumerate(V):
        por.setdefault(v.get("calle", v["id"]), []).append(i)
    for nom, ids in por.items():
        ext = {}
        for i in ids:
            c = list(V[i]["geom"].coords)
            ext.setdefault(nk(c[0]), []).append(i); ext.setdefault(nk(c[-1]), []).append(i)
        puntas = [k for k, l in ext.items() if len(l) == 1] or list(ext)
        acc = nk(E["acceso"])
        ini = min(puntas, key=lambda k: (math.dist((k[0] / 2, k[1] / 2), E["acceso"])))
        dist, cola = {ini: 0.0}, [ini]
        hechos = set()
        while cola:
            k = cola.pop(0)
            for i in ext.get(k, []):
                if i in hechos:
                    continue
                hechos.add(i)
                c = list(V[i]["geom"].coords)
                a_, b_ = nk(c[0]), nk(c[-1])
                V[i]["cad0"], V[i]["cad_inv"] = dist[k], (a_ != k)
                o = b_ if a_ == k else a_
                if o not in dist:
                    dist[o] = dist[k] + V[i]["long"]; cola.append(o)
        for i in ids:
            V[i].setdefault("cad0", 0.0); V[i].setdefault("cad_inv", False)


def cadenamientos(pl, E, h=2.4, capa="VIAL-CADENAMIENTO"):
    """Eje de cada vialidad con su linea de estacion y su cadenamiento a cada 20 m, continuo por calle."""
    pl.capa(capa, 30); pl.capa("VIAL-EJE-BASE", 1)
    for v in E["vias"]:
        g = v["geom"]
        if g.length < 5 or "cad0" not in v:
            continue
        pl.linea(g.coords, "VIAL-EJE-BASE")
        c0 = v["cad0"]
        for kk in range(math.ceil(c0 / 20.0 - 1e-6), int((c0 + g.length) // 20) + 1):
            cad = kk * 20.0
            s_ = (cad - c0) if not v["cad_inv"] else (g.length - (cad - c0))
            if s_ < -0.01 or s_ > g.length + 0.01:
                continue
            s_ = min(max(s_, 0.0), g.length)
            p = g.interpolate(s_); q = g.interpolate(min(s_ + 0.5, g.length)); p0 = g.interpolate(max(s_ - 0.5, 0))
            t = np.array([q.x - p0.x, q.y - p0.y]); t /= (np.linalg.norm(t) + 1e-12)
            n = np.array([-t[1], t[0]])
            hw = v["R"] / 2 + 0.6
            pl.linea([(p.x - n[0] * hw, p.y - n[1] * hw), (p.x + n[0] * hw, p.y + n[1] * hw)], capa)
            rn = math.degrees(math.atan2(n[1], n[0]))
            rn = rn - 180 if rn > 90 else (rn + 180 if rn < -90 else rn)
            # el cadenamiento se rotula fuera del paramento, sobre la prolongacion de la linea de estacion
            pl.texto("%d+%03d" % (int(cad) // 1000, int(cad) % 1000), p.x + n[0] * (hw + 4.5), p.y + n[1] * (hw + 4.5), h, capa, rot=rn)


def cad_de(v, s_):
    return v["cad0"] + (v["long"] - s_ if v["cad_inv"] else s_)


def red(E, Q):
    nombrar(E)
    if Q.get("nombres"):  # nombres de calle elegidos por el usuario, en el orden CALLE 1, CALLE 2, ...
        mapa = {}
        for v in E["vias"]:
            c = v["calle"]
            if c.startswith("CALLE ") and c not in mapa:
                n = int(c.split()[1]) - 1
                mapa[c] = Q["nombres"][n] if n < len(Q["nombres"]) else c
        if Q.get("nombre_avenida"):
            mapa["AV. PRINCIPAL"] = Q["nombre_avenida"]
        for v in E["vias"]:
            v["calle"] = mapa.get(v["calle"], v["calle"])
    cadenar(E)
    nodos, segs = {}, []
    for iv, v in enumerate(E["vias"]):
        g, Lg = v["geom"], v["geom"].length
        pf = v.get("perfil") or []
        if len(pf) < 2:
            continue
        sp = np.linspace(0, Lg, len(pf))
        zt, zr = np.array([p[1] for p in pf]), np.array([p[2] for p in pf])
        n = max(1, math.ceil(Lg / Q["tramo_max"]))
        v["nseg"] = n
        for j in range(n):
            s0, s1 = j * Lg / n, (j + 1) * Lg / n
            ks = []
            for s_ in (s0, s1):
                p = g.interpolate(s_).coords[0]
                k = nk(p)
                if k not in nodos:
                    nodos[k] = dict(xy=p, zr=float(np.interp(s_, sp, zr)), zt=float(np.interp(s_, sp, zt)))
                ks.append(k)
            if s1 - s0 < 0.5:
                continue
            segs.append(dict(id="%s-%d" % (v["id"], j + 1), via=iv, a=ks[0], b=ks[1], geom=substring(g, s0, s1), long=s1 - s0, viv=0.0, tipo=v["tipo"]))
    # viviendas por tramo (lote al frente de su calle); comercio y casa club como viviendas equivalentes
    nom = E["P"]["lote"]["frente"] * E["P"]["lote"]["fondo"]
    geos = [v["geom"] for v in E["vias"]]
    idx = {}
    for i, s in enumerate(segs):
        idx.setdefault(s["via"], []).append(i)

    def asigna(g, w):
        c = g.representative_point()
        iv = min((i for i in idx), key=lambda i: geos[i].distance(g))
        ss = idx[iv]
        j = min(int(geos[iv].project(c) / (geos[iv].length / len(ss))), len(ss) - 1)
        segs[ss[j]]["viv"] += w
        return ss[j]

    for l in E["lotes"]:
        l["seg"] = asigna(l["geom"], 1.0)
    for g in E["cb"]:
        asigna(g, round(g.area / nom, 1))
    for g in E["cc"]:
        asigna(g, 1.0)
    ady = {}
    for i, s in enumerate(segs):
        ady.setdefault(s["a"], []).append((s["b"], i)); ady.setdefault(s["b"], []).append((s["a"], i))
    for i, k in enumerate(sorted(nodos, key=lambda k: (-nodos[k]["xy"][1], nodos[k]["xy"][0]))):
        nodos[k]["num"] = i + 1
    return nodos, segs, ady


def arbol(nodos, segs, ady, raiz, contra=0.0):
    """Camino mas corto de cada nodo a la raiz: padre[n] = (nodo padre, tramo).
    contra > 0 castiga los tramos donde el flujo hacia la raiz iria cuesta arriba (drenaje por gravedad)."""
    dist, padre, pq = {raiz: 0.0}, {raiz: None}, [(0.0, raiz)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e18):
            continue
        for w, i in ady.get(u, []):
            nd = d + segs[i]["long"] * ((6.0 if segs[i]["id"].startswith("EM") else 2.0) if segs[i]["via"] < 0 else 1.0) + contra * max(0.0, nodos[u]["zr"] - nodos[w]["zr"])
            if nd < dist.get(w, 1e18):
                dist[w], padre[w] = nd, (u, i)
                heapq.heappush(pq, (nd, w))
    return dist, padre


def cerca(nodos, p):
    return min(nodos, key=lambda k: math.dist(nodos[k]["xy"], p))


def lado(g, d):
    """Paralela al eje (la tuberia no va al centro del arroyo)."""
    try:
        o = g.parallel_offset(abs(d), "left" if d > 0 else "right", join_style=2)
        o = max(getattr(o, "geoms", [o]), key=lambda q: q.length)
        return o if o.length > 0.5 * g.length else g
    except Exception:
        return g


def rot_de(g):
    a, b = g.interpolate(0.45, normalized=True), g.interpolate(0.55, normalized=True)
    r = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
    return r - 180 if r > 90 else (r + 180 if r < -90 else r)


# ------------------------------------------------------------------ planos
def plano_lot(E, ent, base):
    pl = Plano("LOT-01", "PLANO MANZANERO Y DE LOTIFICACION", E, ent)
    pl.capa("LOT-NUMERO", 2); pl.capa("LOT-AREA", 8); pl.capa("MZ-NUMERO", 1); pl.capa("USO-TEXTO", 3); pl.capa("CUADRO", 7)
    pl.base(lotes_txt=True, tenue=False)
    mz = {}
    for l in E["lotes"]:
        mz.setdefault(l["mz"], []).append(l)
    filas = [["CUADRO DE MANZANAS"], ["MANZANA", "LOTES", "SUPERFICIE (m2)", "LOTE PROM. (m2)"]]
    for m in sorted(mz):
        U = unary_union([l["geom"] for l in mz[m]])
        c = max(polis(U), key=lambda q: q.area).representative_point()
        pl.texto("MZ-%02d" % m, c.x, c.y, 5.0, "MZ-NUMERO")
        a = sum(l["area"] for l in mz[m])
        filas.append(["MZ-%02d" % m, len(mz[m]), float(a), float(a / len(mz[m]))])
    filas.append(["TOTAL", len(E["lotes"]), float(sum(l["area"] for l in E["lotes"])), float(sum(l["area"] for l in E["lotes"]) / max(len(E["lotes"]), 1))])
    for nom, k in (("ACD", "acd"), ("CB", "cb"), ("CC", "cc"), ("INU", "inu"), ("PTAR", "ptar")):
        for i, g in enumerate(E[k]):
            if g.area > 60:
                c = g.representative_point()
                pl.texto("%s-%02d" % (nom, i + 1), c.x, c.y + 1.5, 2.2, "USO-TEXTO"); pl.texto("%.2f m2" % g.area, c.x, c.y - 1.5, 1.6, "USO-TEXTO")
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], filas, [40, 30, 50, 50], "CUADRO")
    r, b = E["res"], E["res"]["bruta"]
    f2 = [["CUADRO DE AREAS"], ["CONCEPTO", "SUPERFICIE (m2)", "% BRUTA"]]
    for nom, val in (("Area bruta", b), ("Zona federal", r["restriccion"]), ("Habitacional", r["habitacional"]), ("Comercial", r["comercial"]),
                     ("Casa club (privativa)", r["casa_club"]), ("Vialidad", r["vialidad"]), ("Infraestructura", r["infra"]), ("Area de cesion", r["cesion"])):
        f2.append([nom, float(val), float(100 * val / b)])
    pl.tabla(x0, y - 15, f2, [80, 50, 40], "CUADRO")
    pl.guardar(base + "_LOT-01_manzanero")
    return len(mz)


def plano_vtra(E, ent, base):
    pl = Plano("VTRA-01", "PLANO DE VIALIDADES: TRAZO, CADENAMIENTOS Y SECCIONES", E, ent)
    for n, c in (("VIAL-EJE", 1), ("VIAL-CADENAMIENTO", 30), ("VIAL-TEXTO", 1), ("VIAL-RADIO", 6), ("VIAL-SECCION", 7), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    P = E["P"]
    filas = [["CUADRO DE VIALIDADES"], ["TRAMO", "CALLE / JERARQUIA", "LONG. (m)", "SECCION (m)", "ARROYO (m)", "PEND. MAX (%)", "RADIO MIN (m)"]]
    for v in E["vias"]:
        g = v["geom"]
        pl.linea(g.coords, "VIAL-EJE")
        m = g.interpolate(0.5, normalized=True)
        pl.texto("%s  %s  cad. %d+%03d a %d+%03d  seccion %.2f m" % (v["id"], v["jer"], int(v["cad0"]) // 1000, int(v["cad0"]) % 1000, int(v["cad0"] + v["long"]) // 1000,
                                                                       int(v["cad0"] + v["long"]) % 1000, v["R"]), m.x, m.y + 2.6, 1.3, "VIAL-TEXTO", rot=rot_de(g))
        rmin = v["radio"] if v["radio"] < 9000 else 0.0
        filas.append([v["id"], "%s (%s)" % (v.get("calle", ""), v["jer"]), float(v["long"]), float(v["R"]), float(v["arroyo"]), float(v.get("ras_max", 0.0)),
                      float(rmin) if rmin else "recta"])
    for c in E["finales"]:
        pl.circ(c[0], c[1], P["radio_retorno"], "VIAL-RADIO"); pl.texto("R=%.1f" % P["radio_retorno"], c[0], c[1], 1.4, "VIAL-RADIO")
    if E.get("glorieta"):
        (gx, gy), gr = E["glorieta"]
        pl.circ(gx, gy, gr, "VIAL-RADIO"); pl.texto("GLORIETA R=%.1f" % gr, gx, gy + gr + 3, 1.8, "VIAL-RADIO")
    filas.append(["TOTAL", "", float(sum(v["long"] for v in E["vias"])), "", "", "", ""])
    x0, y1 = E["site"].bounds[2] + 30, E["site"].bounds[3]
    y = pl.tabla(x0, y1, filas, [22, 70, 30, 30, 30, 34, 34], "CUADRO")
    # secciones tipo
    y -= 25
    for nom, V in (("SECCION TIPO - VIALIDAD DE INGRESO (%s)" % P["colectora"]["jerarquia"], P["colectora"]), ("SECCION TIPO - CALLE LOCAL (%s)" % P["local"]["jerarquia"], P["local"])):
        k = 6.0  # escala del croquis
        bq, ar, nl = V["banqueta"], V["arroyo"], V["lados_banqueta"]
        xs = [0.0] + ([bq] if nl >= 1 else [0.0]) + [(bq if nl >= 1 else 0.0) + ar] + [(bq if nl >= 1 else 0.0) + ar + (bq if nl >= 2 else 0.0)]
        pl.texto(nom, x0, y, 3.0, "VIAL-SECCION", "ML")
        yb = y - 22
        pts = [(x0, yb + 0.15 * k), (x0 + xs[1] * k, yb + 0.15 * k), (x0 + xs[1] * k, yb), (x0 + (xs[1] + ar / 2) * k, yb + 0.02 * ar / 2 * k),
               (x0 + xs[2] * k, yb), (x0 + xs[2] * k, yb + 0.15 * k), (x0 + xs[3] * k, yb + 0.15 * k)]
        pl.linea(pts, "VIAL-SECCION")
        pl.texto("banqueta %.2f" % bq if nl >= 1 else "", x0 + xs[1] * k / 2, yb + 5, 1.8, "VIAL-SECCION")
        pl.texto("arroyo %.2f  (bombeo 2 %%)" % ar, x0 + (xs[1] + ar / 2) * k, yb + 5, 2.0, "VIAL-SECCION")
        if nl >= 2:
            pl.texto("banqueta %.2f" % bq, x0 + (xs[2] + bq / 2) * k, yb + 5, 1.8, "VIAL-SECCION")
        pl.linea([(x0, yb - 4), (x0 + xs[3] * k, yb - 4)], "VIAL-SECCION")
        pl.texto("seccion total %.2f m" % xs[3], x0 + xs[3] * k / 2, yb - 7, 2.2, "VIAL-SECCION")
        y = yb - 22
    pl.guardar(base + "_VTRA-01_vialidades")


def plano_ras(E, ent, base, nodos):
    pl = Plano("N-R-01", "NIVELES Y RASANTES: PLANTA Y PERFILES LONGITUDINALES", E, ent)
    for n, c in (("RAS-EJE", 1), ("RAS-COTA", 5), ("RAS-PENDIENTE", 6), ("RAS-TERRENO", 34), ("RAS-RASANTE", 1), ("RAS-RETICULA", 9), ("RAS-TEXTO", 7), ("RAS-CURVA-VERTICAL", 6), ("RAS-CORTE", 1), ("RAS-TERRAPLEN", 5), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base(cad=True)
    for v in E["vias"]:
        g = v["geom"]
        if g.length < 5:
            continue
        pl.linea(g.coords, "RAS-EJE")
        pf = v["perfil"]
        sp = np.linspace(0, g.length, len(pf))
        zr = np.array([p[2] for p in pf])
        for s_ in np.arange(0, g.length + 0.01, 40.0):
            p = g.interpolate(s_)
            pl.circ(p.x, p.y, 0.5, "RAS-COTA"); pl.texto("%.2f" % np.interp(s_, sp, zr), p.x, p.y + 2.0, 1.2, "RAS-COTA", rot=rot_de(g))
        m = g.interpolate(0.5, normalized=True)
        pm = 100 * (zr[-1] - zr[0]) / max(g.length, 1e-6)
        pl.texto("%s  S=%.2f %%  %s" % (v["id"], abs(pm), "sube" if pm > 0 else "baja"), m.x, m.y - 2.2, 1.4, "RAS-PENDIENTE", rot=rot_de(g))
    # perfiles
    ev = 5.0
    x0, y = E["site"].bounds[2] + 30, E["site"].bounds[3]
    pl.texto("PERFILES LONGITUDINALES  (escala vertical exagerada %d veces)" % ev, x0, y + 8, 4.0, "RAS-TEXTO", "ML")
    col_w = 0.0
    for v in E["vias"]:
        pf = v["perfil"]
        Lg = v["geom"].length
        sp = np.linspace(0, Lg, len(pf))
        zt, zr = np.array([p[1] for p in pf]), np.array([p[2] for p in pf])
        z0 = math.floor(min(zt.min(), zr.min())) - 1.0
        H = (max(zt.max(), zr.max()) - z0) * ev + 6
        if y - H - 40 < E["site"].bounds[1] - 40:
            x0 += col_w + 45; y = E["site"].bounds[3]; col_w = 0.0
        col_w = max(col_w, Lg + 20)
        yb = y - H - 6
        pl.texto("%s  %s  (%s)   L = %.2f m   pendiente max. rasante %.2f %%   corte %.0f m3   relleno %.0f m3" % (
            v.get("calle", ""), v["id"], v["jer"], Lg, v.get("ras_max", 0.0), v.get("corte", 0.0), v.get("relleno", 0.0)), x0, y - 2, 2.4, "RAS-TEXTO", "ML")
        pl.linea([(x0, yb), (x0 + Lg, yb)], "RAS-RETICULA")
        for s_ in np.arange(0, Lg + 0.01, 20.0):
            a, b = float(np.interp(s_, sp, zt)), float(np.interp(s_, sp, zr))
            pl.linea([(x0 + s_, yb), (x0 + s_, yb + (max(a, b) - z0) * ev)], "RAS-RETICULA")
            cd_ = cad_de(v, s_)
            pl.texto("%d+%03d" % (int(round(cd_)) // 1000, int(round(cd_)) % 1000), x0 + s_, yb - 3, 1.3, "RAS-TEXTO", rot=90)
            pl.texto("%.2f" % a, x0 + s_, yb - 11, 1.3, "RAS-TERRENO", rot=90)
            pl.texto("%.2f" % b, x0 + s_, yb - 19, 1.3, "RAS-RASANTE", rot=90)
            pl.texto("%s %.2f" % ("C" if b < a else "T", abs(b - a)), x0 + s_, yb - 27, 1.3, "RAS-CORTE" if b < a else "RAS-TERRAPLEN", rot=90)
        pl.texto("CAD.", x0 - 4, yb - 3, 1.3, "RAS-TEXTO", "MR"); pl.texto("T.N.", x0 - 4, yb - 11, 1.3, "RAS-TERRENO", "MR"); pl.texto("RAS.", x0 - 4, yb - 19, 1.3, "RAS-RASANTE", "MR")
        pl.texto("C / T", x0 - 4, yb - 27, 1.3, "RAS-TEXTO", "MR")
        cv = v.get("cv")
        if cv:  # curva vertical: PCV, PIV y PTV con su longitud y su K
            for nom_, sq in (("PCV", cv["s"] - cv["L"] / 2), ("PIV", cv["s"]), ("PTV", cv["s"] + cv["L"] / 2)):
                zq = float(np.interp(sq, sp, zr)) if nom_ != "PIV" else cv["z"]
                pl.circ(x0 + sq, yb + (zq - z0) * ev, 0.8, "RAS-CURVA-VERTICAL")
                pl.texto(nom_, x0 + sq, yb + (zq - z0) * ev + 6.5, 1.4, "RAS-CURVA-VERTICAL")
            pl.texto("CV en %s  L = %.1f m  K = %.1f  (%.1f %% a %.1f %%)" % (cv["tipo"], cv["L"], cv["K"], cv["g1"], cv["g2"]), x0 + cv["s"], yb + (cv["z"] - z0) * ev + 10.5, 1.5, "RAS-CURVA-VERTICAL")
        est = np.arange(0, Lg + 0.01, 20.0)
        for s_a, s_b in zip(est[:-1], est[1:]):  # pendiente de la rasante propuesta en cada tramo de 20 m
            za, zb = float(np.interp(s_a, sp, zr)), float(np.interp(s_b, sp, zr))
            pl.texto("%+.1f%%" % (100 * (zb - za) / (s_b - s_a)), x0 + (s_a + s_b) / 2, yb + (max(za, zb) - z0) * ev + 2.5, 1.2, "RAS-PENDIENTE")
        pl.linea([(x0 + s_, yb + (z - z0) * ev) for s_, z in zip(sp, zt)], "RAS-TERRENO")
        pl.linea([(x0 + s_, yb + (z - z0) * ev) for s_, z in zip(sp, zr)], "RAS-RASANTE")
        y = yb - 40
    J = E.get("jerarq") or {}
    filas = [["CUADRO DE RASANTES PROPUESTAS Y TERRACERIAS"], ["TRAMO", "CALLE", "LONG. (m)", "COTA INICIO", "COTA FIN", "PEND. MAX (%)", "PERMITIDA (%)", "CORTE MAX (m)", "TERRAPLEN MAX (m)", "ESTATUS", "CORTE (m3)", "TERRAPLEN (m3)", "CURVA VERTICAL"]]
    mal = 0
    for v in E["vias"]:
        pm = float(J.get(v["jer"], {}).get("pend", 10.0))
        ok = v.get("ras_max", 0.0) <= pm + 0.05
        mal += not ok
        filas.append([v["id"], v.get("calle", ""), float(v["long"]), float(v["perfil"][0][2]), float(v["perfil"][-1][2]), float(v.get("ras_max", 0.0)), pm,
                      float(v.get("h_corte", 0.0)), float(v.get("h_relleno", 0.0)), "CUMPLE" if ok else "REVISAR", float(v.get("corte", 0.0)), float(v.get("relleno", 0.0)),
                      ("%s L=%.0f K=%.1f" % (v["cv"]["tipo"], v["cv"]["L"], v["cv"]["K"])) if v.get("cv") else "tangente unica"])
    filas.append(["TOTAL", "", float(sum(v["long"] for v in E["vias"])), "", "", "", "", "", "", "", float(sum(v.get("corte", 0.0) for v in E["vias"])), float(sum(v.get("relleno", 0.0) for v in E["vias"])), ""])
    pl.tabla(E["site"].bounds[0], E["site"].bounds[1] - 60, filas, [18, 34, 24, 28, 28, 28, 28, 28, 34, 24, 30, 32, 46], "CUADRO", hf=5.5, ht=2.2)
    pl.guardar(base + "_N-R-01_rasantes")
    return mal


def zdem(E, x, y):
    if not E.get("dem"):
        return None
    X, Y, Z = E["dem"]
    j = min(max(int(np.searchsorted(X, x)), 1), len(X) - 1); i = min(max(int(np.searchsorted(Y, y)), 1), len(Y) - 1)
    fx, fy = min(max((x - X[j - 1]) / (X[j] - X[j - 1]), 0), 1), min(max((y - Y[i - 1]) / (Y[i] - Y[i - 1]), 0), 1)
    return float(Z[i - 1, j - 1] * (1 - fx) * (1 - fy) + Z[i - 1, j] * fx * (1 - fy) + Z[i, j - 1] * (1 - fx) * fy + Z[i, j] * fx * fy)


def flecha(pl, g, capa, d=-1.6, k=2.0):
    m = g.interpolate(0.5, normalized=True)
    a, b = g.interpolate(0.45, normalized=True), g.interpolate(0.55, normalized=True)
    t = np.array([b.x - a.x, b.y - a.y]); t /= (np.linalg.norm(t) + 1e-9)
    n = np.array([-t[1], t[0]])
    c = np.array([m.x, m.y]) + n * d
    pl.linea([tuple(c - t * k + n * 0.4 * k), tuple(c + t * k), tuple(c - t * k - n * 0.4 * k)], capa)


def red_ds(E, Q, nodos, segs, ady):
    """Copia de la red de calles mas el colector por la franja de servicio (area de cesion pegada al lindero)."""
    from shapely.ops import linemerge
    nodos = {k: dict(v) for k, v in nodos.items()}
    segs = [dict(x) for x in segs]
    ady = {k: list(v) for k, v in ady.items()}
    fr = E.get("franja") or []
    if not fr:
        return nodos, segs, ady
    U = unary_union(fr)
    lin = linemerge(U) if U.geom_type != "LineString" else U
    num = max(n["num"] for n in nodos.values())
    cont = 0
    for g in (getattr(lin, "geoms", [lin])):
        if g.length < 2:
            continue
        n = max(1, math.ceil(g.length / Q["tramo_max"]))
        for j in range(n):
            a_, b_ = g.interpolate(j * g.length / n).coords[0], g.interpolate((j + 1) * g.length / n).coords[0]
            ks = []
            for p_ in (a_, b_):
                k = nk(p_)
                if k not in nodos:
                    cer_ = min(nodos, key=lambda q: math.dist(nodos[q]["xy"], p_))
                    if math.dist(nodos[cer_]["xy"], p_) < 1.5:
                        k = cer_
                    else:
                        num += 1
                        zz = zdem(E, *p_)
                        nodos[k] = dict(xy=p_, zr=zz, zt=zz, num=num, franja=True)
                ks.append(k)
            if ks[0] == ks[1]:
                continue
            cont += 1
            segs.append(dict(id="FS-%02d" % cont, via=-1, a=ks[0], b=ks[1], geom=substring(g, j * g.length / n, (j + 1) * g.length / n), long=g.length / n, viv=0.0, tipo="F"))
            ady.setdefault(ks[0], []).append((ks[1], len(segs) - 1)); ady.setdefault(ks[1], []).append((ks[0], len(segs) - 1))
    return nodos, segs, ady


# ------------------------------------------------------------------ drenaje sanitario: solo por vialidades
def calc_ds(E, Q, nodos, segs, ady):
    """Toda la tuberia corre por las calles. Cada tramo escurre hacia su extremo bajo; donde una calle termina mas baja
    que su salida se coloca un carcamo de bombeo con linea a presion por la misma calle hasta donde vuelve la gravedad."""
    z = lambda k: nodos[k]["zr"]
    UL = unary_union([l["geom"] for l in E["lotes"]]).buffer(-0.3)
    if E["ptar"]:
        pt = E["ptar"][0].centroid.coords[0]
        cer = sorted(nodos, key=lambda k: math.dist(nodos[k]["xy"], pt))
        o = next((k for k in cer[:8] if not LineString([nodos[k]["xy"], pt]).intersects(UL)), cer[0])
        zp = zdem(E, *pt)
    else:
        o = min(nodos, key=z); pt, zp = nodos[o]["xy"], None
    dist, padre = arbol(nodos, segs, ady, o, contra=Q["contra"])
    nxt = {}
    for k in nodos:
        if k == o:
            continue
        pa = padre.get(k)
        hacia = [(w, i) for w, i in ady.get(k, []) if dist.get(w, 1e18) < dist.get(k, 1e18) and z(w) <= z(k) + Q["contra_tol"]]
        if hacia:  # cualquier vecino que acerque a la salida sin subir mas de lo que absorbe la profundidad del tubo
            nxt[k] = min(hacia, key=lambda t: dist[t[0]])
        else:
            low = [(w, i) for w, i in ady.get(k, []) if z(w) < z(k) - 0.05]
            nxt[k] = min(low, key=lambda t: z(t[0])) if low else None
    cuenca = {}

    def raiz(k):
        cam = []
        while True:
            if k == o or k in cuenca or nxt.get(k) is None:
                r = o if k == o else cuenca.get(k, k)
                break
            if k in cam:
                nxt[k] = None; r = k
                break
            cam.append(k); k = nxt[k][0]
        for q in cam:
            cuenca[q] = r
        return r

    for k in list(nodos):
        raiz(k)
    sumid = [k for k in nodos if k != o and nxt.get(k) is None]
    rows = []
    for i, sg in enumerate(segs):
        a, b = sg["a"], sg["b"]
        if nxt.get(a) and nxt[a][1] == i:
            up, dn, pr = a, b, True
        elif nxt.get(b) and nxt[b][1] == i:
            up, dn, pr = b, a, True
        else:
            (up, dn), pr = ((a, b) if z(a) >= z(b) else (b, a)), False
        rows.append(dict(seg=i, up=up, dn=dn, pr=pr, viv=sg["viv"]))
    entra = {}
    for r in rows:
        entra.setdefault(r["dn"], []).append(r)
    # carcamos: linea a presion por la calle hasta el primer pozo que ya no escurre hacia el mismo carcamo
    carc, bombeo_a = [], {}
    for n_, s in enumerate(sorted(sumid, key=lambda k: nodos[k]["num"])):
        k, cam = s, []
        while padre.get(k):
            u, i = padre[k]
            cam.append(i); k = u
            if k == o or raiz(k) != s:
                break
        carc.append(dict(id="CB-%02d" % (n_ + 1), nodo=s, dest=k, cam=cam, long=sum(segs[i]["long"] for i in cam)))
        bombeo_a.setdefault(k, []).append(s)
    memo = {}

    def qn(k, pila=()):
        if k in memo:
            return memo[k]
        if k in pila:
            return 0.0
        t = sum(r["viv"] + (qn(r["up"], pila + (k,)) if r["pr"] else 0.0) for r in entra.get(k, []))
        t += sum(qn(s, pila + (k,)) for s in bombeo_a.get(k, []))
        memo[k] = t
        return t

    qmed = lambda viv: viv * Q["hab_viv"] * Q["dotacion"] * Q["aportacion"] / 86400.0

    def qext(viv):
        p = viv * Q["hab_viv"]
        M = 3.8 if p < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(p / 1000)))
        return qmed(viv) * M * Q["seguridad"]

    mi = {}

    def plantilla(k, pila=()):  # plantilla mas baja que llega por gravedad al pozo
        if k in mi:
            return mi[k]
        v = 1e9
        if k not in pila:
            for r in entra.get(k, []):
                calc(r, pila + (k,))
                if r.get("acum", 0.0) > 0:  # un tramo sin aportacion no obliga a profundizar aguas abajo
                    v = min(v, r["idn"])
        mi[k] = v
        return v

    def calc(r, pila=()):
        if "idn" in r:
            return
        sg = segs[r["seg"]]
        r["acum"] = r["viv"] + (qn(r["up"]) if r["pr"] else 0.0)
        zu, zd = z(r["up"]), z(r["dn"])
        for d in Q["diam_ds"]:
            iu = min(zu - Q["colchon"] - d, plantilla(r["up"], pila) if r["pr"] else 1e9)
            idn = min(zd - Q["colchon"] - d, iu - Q["s_min"] * sg["long"])
            qll = 0.312 / Q["manning"] * d ** (8 / 3) * math.sqrt(max((iu - idn) / sg["long"], 1e-6)) * 1000
            if qll >= qext(r["acum"]):
                break
        r.update(d=d, iu=iu, idn=idn, zu=zu, zd=zd)

    for r in rows:
        calc(r)
    for k in nodos:
        plantilla(k)
    for r in rows:
        r["desc"] = "EM-01" if r["dn"] == o else (next(c["id"] for c in carc if c["nodo"] == r["dn"]) if nxt.get(r["dn"]) is None else segs[nxt[r["dn"]][1]]["id"])
    for c in carc:
        c["viv"] = qn(c["nodo"])
    usados = {x["desc"] for x in rows} | {x["nodo"] for x in carc if any(q in bombeo_a.get(x["nodo"], []) for q in sumid)}
    carc = [c for c in carc if c["viv"] > 0.01]  # un punto bajo sin descargas no necesita carcamo
    for c in carc:
        c["desc"] = "EM-01" if c["dest"] == o else (segs[nxt[c["dest"]][1]]["id"] if nxt.get(c["dest"]) else next(x["id"] for x in carc if x["nodo"] == c["dest"]))
        c["fondo"] = min(mi.get(c["nodo"], 1e9), z(c["nodo"]) - Q["colchon"] - 0.2) - 1.5
        c["desnivel"] = z(c["dest"]) - c["fondo"]
    # emisor del ultimo pozo a la planta (por area verde, sin cruzar lotes)
    le = max(math.dist(nodos[o]["xy"], pt), 1.0)
    zf = zp if zp is not None else z(o) - 1.0
    for d in Q["diam_ds"]:  # el emisor lleva todo el gasto: se sube el diametro hasta que trabaje abajo de tubo lleno
        iu = min(z(o) - Q["colchon"] - d, mi.get(o, 1e9))
        idn = min(zf - Q["colchon"] - d, iu - Q["s_min"] * le)
        if 0.312 / Q["manning"] * d ** (8 / 3) * math.sqrt(max((iu - idn) / le, 1e-6)) * 1000 >= 1.1 * qext(qn(o)):
            break
    em = dict(long=le, viv=0.0, acum=qn(o), d=d, iu=iu, idn=idn, zu=z(o), zd=zf, cruza=LineString([nodos[o]["xy"], pt]).intersects(UL))
    mi[o] = min(mi.get(o, 1e9), iu)
    return dict(rows=sorted(rows, key=lambda r: segs[r["seg"]]["id"]), salida=o, ptar=pt, inv=mi, carc=carc, em=em, total=sum(s["viv"] for s in segs))


def plano_ds(E, ent, base, Q, nodos, segs, D):
    pl = Plano("DS-01", "RED DE DRENAJE SANITARIO", E, ent)
    for n, c in (("DS-TUBERIA", 30), ("DS-POZO", 1), ("DS-TEXTO", 30), ("DS-FLECHA", 1), ("DS-EMISOR", 6), ("DS-IMPULSION", 6), ("DS-COLECTOR-FRANJA", 3), ("DS-CARCAMO", 5), ("DS-DESCARGA", 9), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    for r in D["rows"]:
        s = segs[r["seg"]]
        g = s["geom"] if nk(s["geom"].coords[0]) == r["up"] else LineString(list(s["geom"].coords)[::-1])
        pl.linea(g.coords, "DS-TUBERIA" if s["via"] >= 0 else "DS-COLECTOR-FRANJA")
        m = g.interpolate(0.5, normalized=True)
        pl.texto("%s  %d cm  L=%.1f  S=%.1f" % (s["id"], round(r["d"] * 100), s["long"], 1000 * (r["iu"] - r["idn"]) / s["long"]), m.x, m.y + 1.6, 1.1, "DS-TEXTO", rot=rot_de(g))
        flecha(pl, g, "DS-FLECHA")
    for l in E["lotes"]:
        c = l["geom"].representative_point()
        q = segs[l["seg"]]["geom"].interpolate(segs[l["seg"]]["geom"].project(c))
        v = np.array([c.x - q.x, c.y - q.y]); v /= (np.linalg.norm(v) + 1e-9)
        pl.linea([(q.x, q.y), (q.x + v[0] * 7.0, q.y + v[1] * 7.0)], "DS-DESCARGA")  # descarga domiciliaria hasta el paramento
    cn = {c["nodo"]: c for c in D["carc"]}
    filas = [["CUADRO DE POZOS DE VISITA"], ["POZO", "X", "Y", "RASANTE (m)", "PLANTILLA (m)", "PROF. (m)", "TIPO"]]
    pmax, hond = 0.0, 0
    for k in sorted(nodos, key=lambda k: nodos[k]["num"]):
        x, y = nodos[k]["xy"]
        iv = D["inv"].get(k, 1e9)
        if iv > 1e8:
            iv = nodos[k]["zr"] - Q["colchon"] - 0.2
        h = nodos[k]["zr"] - iv
        pmax = max(pmax, h); hond += h > Q["prof_max"]
        pl.circ(x, y, 1.2, "DS-POZO")
        pl.texto("PV-%02d" % nodos[k]["num"], x + 2.2, y + 2.6, 1.2, "DS-POZO", "ML")
        pl.texto("T %.2f / P %.2f" % (nodos[k]["zr"], iv), x + 2.2, y + 1.0, 0.9, "DS-POZO", "ML")
        caida = any(r["dn"] == k and r["idn"] - iv > 0.6 for r in D["rows"])
        tipo = "carcamo de bombeo" if k in cn else ("con caida" if caida else ("especial (prof. > %.1f)" % Q["prof_max"] if h > Q["prof_max"] else "comun"))
        filas.append(["PV-%02d" % nodos[k]["num"], float(x), float(y), float(nodos[k]["zr"]), float(iv), float(h), tipo])
    for c in D["carc"]:
        x, y = nodos[c["nodo"]]["xy"]
        pl.linea([(x - 3, y - 3), (x + 3, y - 3), (x + 3, y + 3), (x - 3, y + 3)], "DS-CARCAMO", True)
        pl.texto("%s  carcamo de bombeo" % c["id"], x, y - 5, 1.6, "DS-CARCAMO")
        for i in c["cam"]:
            pl.linea(lado(segs[i]["geom"], 1.6).coords, "DS-IMPULSION")
        xd, yd = nodos[c["dest"]]["xy"]
        pl.texto("llega %s" % c["id"], xd - 2.5, yd - 2.5, 1.0, "DS-IMPULSION", "MR")
    xs, ys = nodos[D["salida"]]["xy"]
    pl.linea([(xs, ys), D["ptar"]], "DS-EMISOR")
    pl.texto("EM-01 emisor a planta de tratamiento", (xs + D["ptar"][0]) / 2, (ys + D["ptar"][1]) / 2 + 2.5, 1.5, "DS-EMISOR")
    Lt = sum(segs[r["seg"]]["long"] for r in D["rows"])
    f = [["RESUMEN DE LA RED SANITARIA"], ["CONCEPTO", "VALOR"], ["Viviendas servidas (incluye equivalentes)", float(D["total"])],
         ["Poblacion de proyecto (hab)", float(D["total"] * Q["hab_viv"])], ["Atarjeas y colectores por vialidad (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] >= 0))],
         ["Colector por franja de servicio en area de cesion (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] < 0))], ["Emisor a la planta (m)", float(D["em"]["long"])],
         ["Pozos de visita", len(nodos)], ["Descargas domiciliarias", len(E["lotes"])], ["Carcamos de bombeo", len(D["carc"])],
         ["Lineas a presion (m)", float(sum(c["long"] for c in D["carc"]))], ["Profundidad maxima de pozo (m)", float(pmax)], ["Pozos con mas de %.1f m" % Q["prof_max"], int(hond)]]
    for d in sorted({r["d"] for r in D["rows"]}):
        f.append(["Tuberia de %d cm (m)" % round(d * 100), float(sum(segs[r["seg"]]["long"] for r in D["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    pob = D["total"] * Q["hab_viv"]
    qm = pob * Q["dotacion"] * Q["aportacion"] / 86400.0
    M = 3.8 if pob < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(pob / 1000)))
    vll = [(0.397 / Q["manning"]) * r["d"] ** (2 / 3) * math.sqrt(max((r["iu"] - r["idn"]) / segs[r["seg"]]["long"], 1e-6)) for r in D["rows"]]
    dp = [["DATOS DE PROYECTO"], ["CONCEPTO", "VALOR"], ["No. de viviendas (viv)", float(D["total"])], ["Densidad de poblacion (hab/viv)", float(Q["hab_viv"])], ["Poblacion (hab)", float(pob)],
          ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Aportacion, %d %% de la dotacion (l/hab/dia)" % round(100 * Q["aportacion"]), float(Q["dotacion"] * Q["aportacion"])],
          ["Sistema", "Separado"], ["Formulas", "Harmon y Manning"], ["Coeficiente de variacion (Harmon)", float(M)], ["Coeficiente de seguridad", float(Q["seguridad"])],
          ["Velocidad maxima a tubo lleno (m/s)", float(min(max(vll), 4.5))], ["Velocidad minima a tubo lleno (m/s)", float(min(vll))], ["Gasto medio (l/s)", float(qm)],
          ["Gasto minimo (l/s)", float(max(Q["q_min"], 0.5 * qm))], ["Gasto maximo instantaneo (l/s)", float(qm * M)], ["Gasto maximo extraordinario (l/s)", float(qm * M * Q["seguridad"])],
          ["Material", "PVC serie 20 metrico"], ["Coeficiente de rugosidad (Manning)", float(Q["manning"])], ["Longitud de la red (m)", float(Lt)], ["Sistema de conduccion", "Gravedad" if not D["carc"] else "Gravedad con %d carcamos" % len(D["carc"])],
          ["Sitio de vertido", "Planta de tratamiento"]]
    y = pl.tabla(x0, y - 12, dp, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Atarjeas de PVC serie 20 metrico de 25 cm de diametro minimo; etiqueta de tramo: longitud (m) - pendiente (milesimas) - diametro (cm).",
        "2. Descargas domiciliarias de PVC serie 20 de 15 cm con silleta y codo de 45 grados de 15 x 25 cm.",
        "3. Pozos de visita tipo comun hasta 5.50 m; con caida libre o adosada donde la llegada queda mas de 0.60 m arriba de la plantilla.",
        "4. Colchon minimo de 0.90 m sobre el lomo del tubo. Plantilla de material de banco y acostillado compactado al 90 %.",
        "5. Toda la red corre por vialidad o por la franja de servicio en area de cesion; ninguna linea cruza lotes."])
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 30, 30, 24, 52], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_DS-01_drenaje_sanitario")
    return dict(pozos=len(nodos), long=Lt, pmax=pmax, hondos=int(hond), carcamos=len(D["carc"]), impulsion=sum(c["long"] for c in D["carc"]), emisor_cruza_lotes=bool(D["em"]["cruza"]))


# ------------------------------------------------------------------ agua potable
def calc_ap(E, Q, nodos, segs, ady):
    """Red abierta por las calles, alimentada por gravedad desde un tanque en el punto mas alto."""
    fu = max(nodos, key=lambda k: nodos[k]["zr"])
    dist, padre = arbol(nodos, segs, ady, fu)
    rows = {}
    for k, pa in padre.items():
        if pa is not None:
            rows[pa[1]] = dict(seg=pa[1], up=pa[0], dn=k)
    for i, sg in enumerate(segs):
        if i not in rows:
            u, w = (sg["a"], sg["b"]) if dist[sg["a"]] <= dist[sg["b"]] else (sg["b"], sg["a"])
            rows[i] = dict(seg=i, up=u, dn=w, cierre=True)
    for r in rows.values():
        pa = padre[r["up"]]
        r["alim"] = pa[1] if pa else None
    clave = lambda r: dist[r["up"]] + segs[r["seg"]]["long"]
    acum = {i: segs[i]["viv"] for i in rows}
    for r in sorted(rows.values(), key=lambda r: -clave(r)):
        if r["alim"] is not None:
            acum[r["alim"]] += acum[r["seg"]]
    piez = {fu: nodos[fu]["zr"] + Q["carga_fuente"]}
    for r in sorted(rows.values(), key=clave):
        q = acum[r["seg"]] * Q["hab_viv"] * Q["dotacion"] * Q["cvd"] * Q["cvh"] / 86400.0 / 1000.0
        d = next((x for x in Q["diam_ap"] if q / (math.pi * x * x / 4) <= Q["v_ap"]), Q["diam_ap"][-1])
        hf = 10.674 * q ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * segs[r["seg"]]["long"]
        if not r.get("cierre"):
            piez[r["dn"]] = piez[r["up"]] - hf
        r.update(d=d, q=q * 1000, hf=hf, acum=acum[r["seg"]], viv=segs[r["seg"]]["viv"], pres=piez[r["up"]] - hf - nodos[r["dn"]]["zr"])
    return dict(rows=sorted(rows.values(), key=clave), fuente=fu, piez=piez, total=sum(s["viv"] for s in segs))


def plano_ap(E, ent, base, Q, nodos, segs, A):
    pl = Plano("AP-01", "RED DE AGUA POTABLE", E, ent)
    for n, c in (("AP-TUBERIA", 5), ("AP-TEXTO", 5), ("AP-CRUCERO", 4), ("AP-TANQUE", 1), ("AP-PRESION-ALTA", 1), ("AP-TOMA", 9), ("AP-VALVULA", 6), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    for r in A["rows"]:
        s = segs[r["seg"]]
        g = lado(s["geom"], 2.0)
        pl.linea(g.coords, "AP-TUBERIA")
        m = g.interpolate(0.5, normalized=True)
        pl.texto('%s  %d mm  L=%.1f  Q=%.2f l/s' % (s["id"], round(r["d"] * 1000), s["long"], r["q"]), m.x, m.y + 1.5, 1.1, "AP-TEXTO", rot=rot_de(g))
        # valvula reductora donde la presion cruza el maximo
        pu, pd = A["piez"][r["up"]] - nodos[r["up"]]["zr"], r["pres"]
        if pu <= Q["pres_max"] < pd:
            pl.linea([(m.x - 1.5, m.y - 1.0), (m.x + 1.5, m.y + 1.0), (m.x + 1.5, m.y - 1.0), (m.x - 1.5, m.y + 1.0)], "AP-VALVULA", True)
            pl.texto("VRP", m.x, m.y - 3, 1.5, "AP-VALVULA")
    for l in E["lotes"]:
        c = l["geom"].representative_point()
        gs = segs[l["seg"]]["geom"]
        q = gs.interpolate(gs.project(c))
        v = np.array([c.x - q.x, c.y - q.y]); v /= (np.linalg.norm(v) + 1e-9)
        pl.linea([(q.x, q.y), (q.x + v[0] * 6.0, q.y + v[1] * 6.0)], "AP-TOMA")
    filas = [["CUADRO DE CRUCEROS"], ["CRUCERO", "X", "Y", "COTA (m)", "PIEZOMETRICA (m)", "PRESION (mca)", "PIEZAS / NOTA"]]
    fuera, pr = 0, []
    for k in sorted(nodos, key=lambda k: nodos[k]["num"]):
        x, y = nodos[k]["xy"]
        p = A["piez"].get(k, 0.0) - nodos[k]["zr"]
        pr.append(p)
        mal = p > Q["pres_max"] or p < Q["pres_min"]
        fuera += mal
        pl.circ(x, y, 0.8, "AP-CRUCERO")
        pl.texto("C-%02d  %.1f mca" % (nodos[k]["num"], p), x - 2.0, y - 2.2, 1.0, "AP-PRESION-ALTA" if mal else "AP-CRUCERO", "MR")
        g = len(set(i for _, i in [(w, i) for w, i in []]))
        nota = "tanque" if k == A["fuente"] else ("zona con reductora" if p > Q["pres_max"] else ("presion baja" if p < Q["pres_min"] else ""))
        filas.append(["C-%02d" % nodos[k]["num"], float(x), float(y), float(nodos[k]["zr"]), float(A["piez"].get(k, 0.0)), float(p), nota])
    x, y = nodos[A["fuente"]]["xy"]
    pl.linea([(x - 5, y - 5), (x + 5, y - 5), (x + 5, y + 5), (x - 5, y + 5)], "AP-TANQUE", True)
    pl.texto("TANQUE DE REGULACION  cota piezometrica %.2f" % A["piez"][A["fuente"]], x, y + 8, 2.0, "AP-TANQUE")
    qmed = A["total"] * Q["hab_viv"] * Q["dotacion"] / 86400.0
    Lt = sum(segs[r["seg"]]["long"] for r in A["rows"])
    f = [["RESUMEN DE LA RED DE AGUA POTABLE"], ["CONCEPTO", "VALOR"], ["Viviendas servidas (incluye equivalentes)", float(A["total"])],
         ["Poblacion de proyecto (hab)", float(A["total"] * Q["hab_viv"])], ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Gasto medio diario (l/s)", float(qmed)],
         ["Gasto maximo diario (l/s)", float(qmed * Q["cvd"])], ["Gasto maximo horario (l/s)", float(qmed * Q["cvd"] * Q["cvh"])],
         ["Volumen de regulacion estimado (m3)", float(qmed * Q["cvd"] * 86.4 * 0.30)], ["Longitud de red (m)", float(Lt)], ["Tomas domiciliarias", len(E["lotes"])],
         ["Presion minima / maxima (mca)", "%.1f / %.1f" % (min(pr), max(pr))], ["Cruceros fuera de %d-%d mca" % (Q["pres_min"], Q["pres_max"]), int(fuera)]]
    for d in sorted({r["d"] for r in A["rows"]}):
        f.append(["Tuberia de %d mm (m)" % round(d * 1000), float(sum(segs[r["seg"]]["long"] for r in A["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Tuberia de agua potable de 102 mm (4 pulg) en lineas principales y 76 mm (3 pulg) en ramales; valvulas de seccionamiento en cada derivacion.",
        "2. Cada crucero se identifica con su numero, cota piezometrica y carga disponible en mca.",
        "3. Piezas especiales de fierro fundido (cruz, tee, codo, reduccion, extremidad, junta Gibault) con atraque de concreto; cajas de valvulas tipo 1 y 2.",
        "4. La red corre por la parte baja de la banqueta; tomas domiciliarias a cada lote.",
        "5. VRP = valvula reductora de presion donde la carga rebasa la maxima admisible."])
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 26, 34, 30, 46], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_AP-01_agua_potable")
    return dict(long=Lt, pmin=min(pr), pmax=max(pr), fuera=int(fuera), qmh=qmed * Q["cvd"] * Q["cvh"])


# ------------------------------------------------------------------ electrico: media tension, baja tension y alumbrado
NOM_AMP = "NOM-001-SEDE-2012, tabla 310-15(b)(16), aluminio a 75 C (DOF 29/11/2012): https://sidof.segob.gob.mx/notas/docFuente/5280609"
DEF_RE = dict(  # parametros electricos propios (editables desde --params); en el Excel van en azul en la hoja ELECTRICO
    kvas_trafo=[25.0, 37.5, 50.0, 75.0, 100.0],  # capacidades de transformador pedestal monofasico; se elige la menor que cumple
    coinc=[[0, 1.0], [5, 1.0], [10, 1.0], [20, 1.0], [30, 1.0], [40, 1.0]],  # [viviendas desde, factor de coincidencia]; 1.0 = sin reduccion
    coinc_fuente="Sin fuente verificada: capturar la tabla de la factibilidad o de las bases de diseno de CFE",
    fp=0.90, x_bt=0.14, v_bt=240.0, max_acom_reg=4, long_acom_max=15.0,
    v_al=240.0, dv_al_max=3.0, cables_al=[["Al XLP 6 AWG", 2.16, 50.0], ["Al XLP 4 AWG", 1.36, 65.0], ["Al XLP 2 AWG", 0.85, 90.0]],
    kv_mt=23.0, r_mt=0.69, x_mt=0.17)


def _qre(Q):
    return {**DEF_RE, **Q}


def _fc(Q, n):
    """Factor de coincidencia para n viviendas (tabla por escalones, igual que BUSCAR en el Excel)."""
    f = 1.0
    for n0, v in sorted(Q["coinc"]):
        if n >= n0:
            f = float(v)
    return f


def _zef(Q, r, x=None):
    """Impedancia efectiva R cos(fi) + X sen(fi) en ohm/km."""
    return r * Q["fp"] + (Q["x_bt"] if x is None else x) * math.sqrt(max(0.0, 1 - Q["fp"] ** 2))


def _dij(segs, ady, src):
    """Camino mas corto por la red de calles desde varios nodos de partida (src: nodo -> costo inicial)."""
    dist, padre, pq = dict(src), {k: None for k in src}, [(c, k) for k, c in src.items()]
    heapq.heapify(pq)
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e18):
            continue
        for w, i in ady.get(u, []):
            nd = d + segs[i]["long"]
            if nd < dist.get(w, 1e18):
                dist[w], padre[w] = nd, (u, i)
                heapq.heappush(pq, (nd, w))
    return dist, padre


def _punta(g, p):
    """Extremo de la linea g mas cercano al punto p."""
    a, b = g.coords[0], g.coords[-1]
    return a if math.dist(a, p) <= math.dist(b, p) else b


def _une(g1, g2, pn, UL):
    """Liga entre los extremos de dos tramos que llegan al mismo crucero; si la recta tocara un lote se pasa por el centro del crucero."""
    a, b = _punta(g1, pn), _punta(g2, pn)
    if math.dist(a, b) < 0.3:
        return None
    ln = LineString([a, b])
    return LineString([a, pn, b]) if ln.intersects(UL) else ln


def calc_re(E, Q, nodos, segs, ady):
    """Todo corre por vialidad. Los lotes se agrupan por calle y cadenamiento; cada grupo tiene su transformador en la banqueta
    de esa misma calle (en el lindero entre dos lotes) y sus circuitos de baja tension salen por los dos paramentos.
    La demanda lleva factor de coincidencia por numero de viviendas y la capacidad del transformador es la menor que cumple."""
    Q = _qre(Q)
    V, LT = E["vias"], E["lotes"]
    tot = sum(s["viv"] for s in segs)
    kmax = float(Q["kva_trafo"])  # PARAMETROS!B18 queda como la capacidad maxima admitida
    kvas = sorted(k for k in Q["kvas_trafo"] if k <= kmax + 1e-9) or [kmax]
    lim = kmax * Q["carga_trafo"]
    cap = max([n for n in range(1, 400) if n * Q["kva_viv"] * _fc(Q, n) <= lim + 1e-9] or [1])  # viviendas por transformador
    fr = E["P"]["lote"]["frente"]
    info = []
    for i, l in enumerate(LT):
        iv = segs[l["seg"]]["via"]
        g = V[iv]["geom"]
        c = l["geom"].centroid
        s_ = g.project(c)
        a, b = g.interpolate(max(s_ - 0.5, 0)), g.interpolate(min(s_ + 0.5, g.length))
        sd = 1 if (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) > 0 else -1
        info.append(dict(i=i, iv=iv, s=s_, sd=sd, calle=V[iv].get("calle", V[iv]["id"]), cad=cad_de(V[iv], s_)))
    por, vec = {}, {}
    for d in info:
        por.setdefault(d["calle"], []).append(d)
        vec.setdefault((d["iv"], d["sd"]), []).append(d)
    for ls in vec.values():
        ls.sort(key=lambda d: d["s"])

    def lind(a_, b_):
        """Posicion (sobre el eje de la calle) del lindero comun de dos lotes vecinos; None si no colindan."""
        ga, gb = LT[a_["i"]]["geom"], LT[b_["i"]]["geom"]
        if ga.distance(gb) > 0.3:
            return None
        it = ga.buffer(0.2).intersection(gb.buffer(0.2))
        if it.is_empty:
            return None
        gg = V[a_["iv"]]["geom"]
        s = gg.project(nearest_points(it, gg)[0])  # la punta del lindero que da a la calle
        lo, hi = min(a_["s"], b_["s"]), max(a_["s"], b_["s"])
        return s if lo - 0.5 <= s <= hi + 0.5 else (lo + hi) / 2

    def lind_de(d):
        """Lindero de un lote con su vecino del mismo paramento (el siguiente o, si no hay, el anterior)."""
        ls = vec[(d["iv"], d["sd"])]
        k = ls.index(d)
        for o in ([ls[k + 1]] if k + 1 < len(ls) else []) + ([ls[k - 1]] if k > 0 else []):
            s = lind(d, o)
            if s is not None:
                return s
        return d["s"] + fr / 2

    linds = {}  # (via, lado) -> posiciones de todos los linderos de ese paramento
    for key, ls in vec.items():
        arr = [ls[0]["s"] - fr / 2, ls[-1]["s"] + fr / 2]
        for a_, b_ in zip(ls, ls[1:]):
            s = lind(a_, b_)
            arr += [s] if s is not None else [a_["s"] + fr / 2, b_["s"] - fr / 2]
        linds[key] = sorted(arr)
    verde = unary_union(E["acd"] + E["islas"]) if (E["acd"] or E["islas"]) else Polygon()
    tr, bt, reg, de, acom = [], [], [], {}, []
    ULi = unary_union([l["geom"] for l in LT] + E["cb"] + E["cc"]).buffer(-0.4)
    ULl = unary_union([l["geom"] for l in LT]).buffer(-0.4)
    vbt = Q["v_bt"]
    for calle, ds in por.items():
        ds.sort(key=lambda d: d["cad"])
        m = max(1, math.ceil(len(ds) / cap))
        for j in range(m):
            grp = ds[round(j * len(ds) / m):round((j + 1) * len(ds) / m)]
            if not grp:
                continue
            med = grp[len(grp) // 2]
            v = V[med["iv"]]
            g = v["geom"]
            # el transformador va en la banqueta, en el lindero real entre el lote central y su vecino
            st = min(max(lind_de(med), 1.0), g.length - 1.0)
            pt_ = lado(g, med["sd"] * (v["R"] / 2 - 0.8)).interpolate(st / g.length, normalized=True)
            jt = len(tr)
            cadt = cad_de(v, st)
            tr.append(dict(xy=(pt_.x, pt_.y), viv=float(len(grp)), verde=(not verde.is_empty and verde.distance(pt_) < 3.0), nodo=cerca(nodos, (pt_.x, pt_.y)), calle=calle, cad=cadt))
            for d in grp:
                de[d["i"]] = jt
            # cruce de calle frente al transformador (en vialidad) para alimentar el paramento opuesto
            po = lado(g, -med["sd"] * (v["R"] / 2 - 0.8)).interpolate(st / g.length, normalized=True)
            bt.append(dict(tr=jt, geom=LineString([(pt_.x, pt_.y), (po.x, po.y)]), lotes=0, liga=True))
            sub = {}
            for d in grp:
                sub.setdefault((d["iv"], d["sd"]), []).append(d)
            for (iv, sd), dd in sub.items():
                vv, gg = V[iv], V[iv]["geom"]
                dd.sort(key=lambda x: x["s"])
                s0, s1 = max(dd[0]["s"] - fr / 2, 0.0), min(dd[-1]["s"] + fr / 2, gg.length)
                if iv == med["iv"]:
                    s0, s1 = min(s0, st), max(s1, st)  # el circuito llega hasta el transformador o su cruce
                if s1 - s0 < 2:
                    continue
                for off in (0.8, 1.5, 2.2, 3.0):  # siempre dentro de la banqueta o el arroyo: nunca sobre un lote
                    ln = lado(substring(gg, s0, s1), sd * (vv["R"] / 2 - off))
                    if not ln.intersects(ULi):
                        break
                # registros en el lindero entre dos lotes: uno por cada grupo de hasta max_acom_reg acometidas
                corr = [[dd[0]]]  # corridas de lotes contiguos: un hueco (area verde, crucero) abre otra corrida
                for a_, b_ in zip(dd, dd[1:]):
                    if b_["s"] - a_["s"] > 1.6 * fr and lind(a_, b_) is None:
                        corr.append([])
                    corr[-1].append(b_)
                grupos = []
                for co in corr:
                    nch = max(1, math.ceil(len(co) / max(1, int(Q["max_acom_reg"]))))
                    grupos += [co[round(c_ * len(co) / nch):round((c_ + 1) * len(co) / nch)] for c_ in range(nch)]
                for ch in grupos:
                    if not ch:
                        continue
                    sr = lind(ch[len(ch) // 2 - 1], ch[len(ch) // 2]) if len(ch) > 1 else lind_de(ch[0])
                    if sr is None:
                        sr = (ch[len(ch) // 2 - 1]["s"] + ch[len(ch) // 2]["s"]) / 2
                    q = ln.interpolate(ln.project(gg.interpolate(min(max(sr, 0.0), gg.length))))
                    reg.append((q.x, q.y))
                    for d in ch:
                        acom.append(dict(lote=d["i"], reg=len(reg) - 1))
                # dos ramales desde el transformador: uno hacia cada lado; rige el mas largo, con carga repartida
                cads = [x["cad"] for x in dd]
                n_ad, n_at = sum(1 for c_ in cads if c_ >= cadt), sum(1 for c_ in cads if c_ < cadt)
                L_ad, L_at = max([c_ - cadt for c_ in cads if c_ >= cadt] or [0]), max([cadt - c_ for c_ in cads if c_ < cadt] or [0])
                cruce = (vv["R"] - 1.6) if sd != med["sd"] else 0.0
                peor = max(((n_ad, L_ad), (n_at, L_at)), key=lambda t: t[0] * t[1])
                # la corriente de cada tramo lleva el factor de coincidencia de las viviendas que alimenta
                amp = peor[0] * Q["kva_viv"] * _fc(Q, peor[0]) * 1000 / vbt
                amp_tot = (n_ad + n_at) * Q["kva_viv"] * _fc(Q, n_ad + n_at) * 1000 / vbt
                # el cruce de calle lleva la corriente de los dos ramales: se pondera en la longitud equivalente
                leq = cruce * (amp_tot / amp if amp > 0 else 1.0) + peor[1] / 2 + fr / 2
                nmax = (n_ad + n_at) if cruce > 0 else peor[0]
                imax = amp_tot if cruce > 0 else amp
                capc = lambda c: c[2] if len(c) > 2 else 1e9
                dvc = lambda c: 100 * 2 * amp * _zef(Q, c[1]) * leq / 1000 / vbt  # caida con R cos(fi) + X sen(fi)
                cal = next((c for c in Q["cables_bt"] if dvc(c) <= Q["dv_max"] and imax <= capc(c)), Q["cables_bt"][-1])
                bt.append(dict(tr=jt, geom=ln, lotes=len(dd), nram=peor[0], nmax=nmax, leq=leq, amp=amp, imax=imax, cap=capc(cal), cable=cal[0], r=cal[1], z=_zef(Q, cal[1]), calle=calle, dv=dvc(cal)))
    # acometidas: del registro de su grupo al frente del lote; si la recta tocara un lote se toma el registro vecino que no lo haga
    RG = np.array(reg) if reg else np.zeros((0, 2))
    for a_ in acom:
        l = LT[a_["lote"]]
        sg = segs[l["seg"]]["geom"]
        f_ = l["geom"].exterior.interpolate(l["geom"].exterior.project(sg.interpolate(sg.project(l["geom"].centroid))))  # punto del frente del lote
        a_["f"], a_["cruza"] = (f_.x, f_.y), False
        if LineString([reg[a_["reg"]], a_["f"]]).intersects(ULl):
            orden = np.argsort(np.linalg.norm(RG - np.array(a_["f"]), axis=1))[:8]
            k = next((int(k) for k in orden if not LineString([tuple(RG[k]), a_["f"]]).intersects(ULl)), None)
            if k is None:
                a_["cruza"] = True
            else:
                a_["reg"] = k
        a_["long"] = math.dist(reg[a_["reg"]], a_["f"])
        if a_["long"] > Q["long_acom_max"] or a_["cruza"]:  # lote irregular lejos de su registro: registro propio en su lindero
            d = info[a_["lote"]]
            vv, gg = V[d["iv"]], V[d["iv"]]["geom"]
            lb = lado(gg, d["sd"] * (vv["R"] / 2 - 0.8))
            q = lb.interpolate(lb.project(gg.interpolate(min(max(lind_de(d), 0.0), gg.length))))
            if math.dist((q.x, q.y), a_["f"]) < a_["long"] and not LineString([(q.x, q.y), a_["f"]]).intersects(ULl) and not ULi.contains(q):
                reg.append((q.x, q.y))
                a_["reg"], a_["long"], a_["cruza"] = len(reg) - 1, math.dist((q.x, q.y), a_["f"]), False
    nom = E["P"]["lote"]["frente"] * E["P"]["lote"]["fondo"]
    for g in E["cb"]:  # el comercio lleva sus propios transformadores, en su frente de calle (sin factor de coincidencia)
        eq = round(g.area / nom, 1)
        m = max(1, math.ceil(eq * Q["kva_viv"] / lim))
        cand = [q for q in g.exterior.coords if E["vial"].distance(Point(q)) < 1.5] or [g.representative_point().coords[0]]
        for j in range(m):
            p = cand[(j * max(1, len(cand) // m)) % len(cand)]
            tr.append(dict(xy=p, viv=eq / m, verde=False, com=True, nodo=cerca(nodos, p), calle="", cad=0.0))
    for g in E["cc"]:
        min(tr, key=lambda t: math.dist(t["xy"], g.centroid.coords[0]))["viv"] += 1.0
    # --- alumbrado: todas las calles, del inicio al final; el poste se lleva al lindero entre dos lotes mas cercano
    lum, cir, lum_calle, pos = [], [], {}, []
    sep_real = 0.0
    for iv, v in enumerate(V):
        g = v["geom"]
        if g.length < 5:
            continue
        n0 = max(2 if g.length > 20 else 1, int(math.ceil(g.length / Q["sep_lum"])) + 1)
        for n in range(n0, n0 + max(3, n0 // 4) + 1):  # si al mover postes al lindero se abre un claro mayor al maximo, se agrega un poste
            ps = []
            for j in range(n):
                s_ = j * g.length / max(n - 1, 1) if n > 1 else g.length / 2
                sd = 1 if (j % 2 == 0 or v["tipo"] != "C") else -1
                s_ = min(max(s_, 0.02 * g.length), 0.98 * g.length)
                c_ = [x for x in linds.get((iv, sd), []) if abs(x - s_) <= 0.6 * fr and 0.02 * g.length <= x <= 0.98 * g.length]
                ps.append((min(c_, key=lambda x: abs(x - s_)) if c_ else s_, sd))
            claro = max([b_[0] - a_[0] for a_, b_ in zip(ps, ps[1:])] or [0.0])
            if claro <= Q["sep_lum"] + 0.05:
                break
        sep_real = max(sep_real, claro)
        lados = {}
        cl = v.get("calle", v["id"])
        for s_, sd in ps:
            if sd not in lados:
                lados[sd] = lado(g, sd * (v["arroyo"] / 2 + 0.4))
            q = lados[sd].interpolate(lados[sd].project(g.interpolate(s_)))
            lum.append((q.x, q.y)); pos.append(dict(calle=cl, cad=cad_de(v, s_)))
            lum_calle[cl] = lum_calle.get(cl, 0) + 1
        cir += list(lados.values())
    for c in E["finales"]:  # remate de retorno: se suma al circuito de la calle a la que pertenece
        lum.append((c[0], c[1] + 0.01))
        iv = min(range(len(V)), key=lambda i: V[i]["geom"].distance(Point(c[0], c[1])))
        pos.append(dict(calle=V[iv].get("calle", V[iv]["id"]), cad=cad_de(V[iv], V[iv]["geom"].project(Point(c[0], c[1])))))
    if E["finales"]:
        lum_calle["Remates de retorno"] = len(E["finales"])
    # --- punto de la red de calles frente a cada transformador (tramo mas cercano y posicion sobre el)
    for t in tr:
        p = Point(t["xy"])
        i = min(range(len(segs)), key=lambda i: segs[i]["geom"].distance(p))
        t["seg"], t["ss"] = i, segs[i]["geom"].project(p)
    # --- circuitos de alumbrado: uno por calle, alimentado desde el transformador habitacional mas cercano por vialidad
    il = Q["w_lum"] / Q["fp"] / Q["v_al"]  # corriente por luminaria
    kal = Q["w_lum"] / Q["fp"] / 1000.0  # kVA por luminaria
    cadn = {}  # calle -> {nodo: cadenamiento}
    for s in segs:
        v = V[s["via"]]
        for k in (s["a"], s["b"]):
            cadn.setdefault(v.get("calle", v["id"]), {})[k] = cad_de(v, v["geom"].project(Point(nodos[k]["xy"])))
    hab = [j for j, t in enumerate(tr) if not t.get("com")] or list(range(len(tr)))
    rutas = {}
    for j in hab:
        s = segs[tr[j]["seg"]]
        rutas[j] = _dij(segs, ady, {s["a"]: tr[j]["ss"], s["b"]: s["long"] - tr[j]["ss"]})
    al, al_geo = [], []
    dem0 = lambda t: t["viv"] * Q["kva_viv"] * (1.0 if t.get("com") else _fc(Q, t["viv"])) + t.get("kva_al", 0.0)
    for cl in sorted({p["calle"] for p in pos}, key=lambda c_: -sum(1 for p in pos if p["calle"] == c_)):
        pp = [p for p in pos if p["calle"] == cl]
        mios = [j for j in hab if tr[j]["calle"] == cl]
        cmed = sorted(p["cad"] for p in pp)[len(pp) // 2]
        ops = [(abs(tr[j]["cad"] - cmed) * 1e-3, j, None) for j in mios]  # primero un transformador de la misma calle
        for j in hab:
            if j not in mios and cadn.get(cl):
                e = min(cadn[cl], key=lambda k: rutas[j][0].get(k, 1e18))
                ops.append((1e3 + rutas[j][0].get(e, 1e18), j, e))
        ops.sort(key=lambda o: o[0])
        # el circuito se carga al transformador mas cercano que conserve su cargabilidad
        _, j, e = next((o for o in ops if dem0(tr[o[1]]) + len(pp) * kal <= lim + 1e-9), ops[0])
        t = tr[j]
        geo = []
        if e is None:  # murete junto al transformador de la propia calle; se liga al circuito cruzando la banqueta o el arroyo
            c0 = t["cad"]
            lv = [g_ for g_ in cir if g_.distance(Point(t["xy"])) < V[segs[t["seg"]]["via"]]["R"]]
            if lv:
                q = nearest_points(min(lv, key=lambda g_: g_.distance(Point(t["xy"]))), Point(t["xy"]))[0]
                if math.dist((q.x, q.y), t["xy"]) > 0.3:
                    geo.append(LineString([t["xy"], (q.x, q.y)]))
        else:  # la calle no tiene transformador: el alimentador llega por vialidad hasta el crucero mas cercano de esa calle
            c0 = cadn[cl][e]
            k, pz = e, []
            while rutas[j][1].get(k):
                u, i = rutas[j][1][k]
                pz.append((i, k)); k = u
            s = segs[t["seg"]]
            off = lambda i: V[segs[i]["via"]]["arroyo"] / 2 + 0.4
            g0 = substring(s["geom"], 0.0, t["ss"]) if k == s["a"] else substring(s["geom"], t["ss"], s["long"])
            ant, pn = (lado(g0, off(t["seg"])) if g0.length > 0.5 else None), nodos[k]["xy"]
            if ant is not None:
                geo.append(ant)
                q = nearest_points(ant, Point(t["xy"]))[0]
                geo.append(LineString([t["xy"], (q.x, q.y)]))
            for i, kk in reversed(pz):
                gi = lado(segs[i]["geom"], off(i))
                if ant is not None:
                    u_ = _une(ant, gi, pn, ULi)
                    if u_ is not None:
                        geo.append(u_)
                geo.append(gi); ant, pn = gi, nodos[kk]["xy"]
        l0 = sum(g_.length for g_ in geo)
        ad, at = [p["cad"] - c0 for p in pp if p["cad"] >= c0], [c0 - p["cad"] for p in pp if p["cad"] < c0]
        mom = max(sum(ad), sum(at))  # momento del ramal mas cargado: suma de distancias (luminaria x m)
        amp = len(pp) * il
        dva = lambda c: 100 * 2 * il * _zef(Q, c[1]) * (len(pp) * l0 + mom) / 1000 / Q["v_al"]
        cal = next((c for c in Q["cables_al"] if dva(c) <= Q["dv_al_max"] and amp <= c[2]), Q["cables_al"][-1])
        t["kva_al"] = t.get("kva_al", 0.0) + len(pp) * kal
        al.append(dict(calle=cl, tr=j, n=len(pp), l0=l0, mom=mom, amp=amp, cable=cal[0], r=cal[1], cap=cal[2], dv=dva(cal)))
        al_geo += geo
    al.sort(key=lambda a_: (a_["tr"], a_["calle"]))
    # --- demanda con coincidencia, capacidad (la menor que cumple la cargabilidad) y fase de cada transformador
    for t in tr:
        t["fc"] = 1.0 if t.get("com") else _fc(Q, t["viv"])
        t["dem"] = t["viv"] * Q["kva_viv"] * t["fc"] + t.get("kva_al", 0.0)
        t["kva"] = next((k for k in kvas if t["dem"] <= k * Q["carga_trafo"] + 1e-9), kvas[-1])
    fases = {"A": 0.0, "B": 0.0, "C": 0.0}
    for t in sorted(tr, key=lambda t: -t["dem"]):  # el de mayor demanda primero, siempre a la fase menos cargada
        f = min(fases, key=lambda k: (fases[k], k))
        t["fase"] = f; fases[f] += t["dem"]
    prom = sum(fases.values()) / 3.0
    desb = 100 * (max(fases.values()) - min(fases.values())) / prom if prom > 0 else 0.0
    # --- media tension: del acceso a cada transformador, por la banqueta
    acc = cerca(nodos, E["acceso"])
    dist, padre = arbol(nodos, segs, ady, acc)
    mt, cub, ligas, votos = set(), {}, set(), {}
    for t in tr:
        s = segs[t["seg"]]
        k = s["a"] if dist.get(s["a"], 1e18) + t["ss"] <= dist.get(s["b"], 1e18) + s["long"] - t["ss"] else s["b"]
        cub.setdefault(t["seg"], []).append((0.0, t["ss"]) if k == s["a"] else (t["ss"], s["long"]))
        t["nodo"] = k
        ant = t["seg"]
        while padre.get(k):
            u, i = padre[k]
            if i != ant:
                ligas.add((ant, i, k))
            mt.add(i); cub.setdefault(i, []).append((0.0, segs[i]["long"]))
            ant, k = i, u
        a, b = s["geom"].interpolate(max(t["ss"] - 0.5, 0)), s["geom"].interpolate(min(t["ss"] + 0.5, s["long"]))
        sd = 1 if (b.x - a.x) * (t["xy"][1] - a.y) - (b.y - a.y) * (t["xy"][0] - a.x) > 0 else -1
        votos[s["via"]] = votos.get(s["via"], 0.0) + sd * max(t["dem"], 0.1)
    pzs = {}  # tramo -> lineas de media tension en la banqueta del lado donde quedan mas transformadores
    for i, ints in cub.items():
        v = V[segs[i]["via"]]
        sd = 1 if votos.get(segs[i]["via"], -1.0) > 0 else -1
        ints.sort()
        un = [list(ints[0])]
        for lo, hi in ints[1:]:
            if lo <= un[-1][1] + 0.5:
                un[-1][1] = max(un[-1][1], hi)
            else:
                un.append([lo, hi])
        for lo, hi in un:
            if hi - lo < 0.5:
                continue
            gs = substring(segs[i]["geom"], lo, hi)
            for off in (v["arroyo"] / 2 + 0.75 * (v["R"] - v["arroyo"]) / 2, v["arroyo"] / 2 + 0.4, v["arroyo"] / 2 - 1.0, 0.0):
                ln = lado(gs, sd * off) if off > 0 else gs
                if not ln.intersects(ULi):
                    break
            pzs.setdefault(i, []).append(ln)
    mt_geo = [g_ for ls in pzs.values() for g_ in ls]
    mt_lig, mt_der = [], []
    cerca_de = lambda i, p: min(pzs[i], key=lambda g_: g_.distance(Point(p)))
    for i, j, k in sorted(ligas):
        if i in pzs and j in pzs:
            u_ = _une(cerca_de(i, nodos[k]["xy"]), cerca_de(j, nodos[k]["xy"]), nodos[k]["xy"], ULi)
            if u_ is not None:
                mt_lig.append(u_)
    sin = 0
    for t in tr:  # derivacion de la linea al transformador
        ls = pzs.get(t["seg"]) or mt_geo
        if not ls:
            sin += 1
            continue
        q = nearest_points(min(ls, key=lambda g_: g_.distance(Point(t["xy"]))), Point(t["xy"]))[0]
        if math.dist((q.x, q.y), t["xy"]) > 0.05:
            mt_der.append(LineString([(q.x, q.y), t["xy"]]))
        t["mt"] = (q.x, q.y)
    lmt = sum(g_.length for g_ in mt_geo + mt_lig + mt_der)
    regmt = {(round(q[0]), round(q[1])): q for g_ in mt_geo for q in (g_.coords[0], g_.coords[-1])}
    regmt.update({(round(t["mt"][0]), round(t["mt"][1])): t["mt"] for t in tr if t.get("mt")})
    # --- comprobacion: nada de la red pasa por propiedad privada
    cruzan = sum(1 for a_ in acom if a_["cruza"]) + sum(1 for b in bt if b["geom"].intersects(ULl))
    cruzan += sum(1 for g_ in mt_geo + mt_lig + mt_der + al_geo + cir if g_.intersects(ULi))
    por_reg = {}
    for a_ in acom:
        por_reg[a_["reg"]] = por_reg.get(a_["reg"], 0) + 1
    return dict(tr=tr, mt=sorted(mt), mt_geo=mt_geo, mt_lig=mt_lig, mt_der=mt_der, lmt=lmt, regmt=list(regmt.values()), mt_sin=sin, fases=fases, desb=desb,
                lum=lum, lum_calle=lum_calle, cir=cir, al=al, al_geo=al_geo, sep_real=sep_real, acc=acc, total=tot, dem=sum(t["dem"] for t in tr), bt=bt, reg=reg, de=de,
                acom=acom, acom_reg_max=max(por_reg.values() or [0]), acom_long_max=max([a_["long"] for a_ in acom] or [0.0]),
                acom_fuera=sum(1 for n in por_reg.values() if n > Q["max_acom_reg"]) + sum(1 for a_ in acom if a_["long"] > Q["long_acom_max"]), cruzan=int(cruzan))


def _ubic(t):
    return "banqueta junto a area verde" if t["verde"] else ("frente de lote comercial" if t.get("com") else "banqueta, lindero entre dos lotes")


def _trafos(pl, E, Q, nodos, R, capa="RE-TRANSFORMADOR"):
    Q = _qre(Q)
    filas = [["CUADRO DE TRANSFORMADORES (demanda con factor de coincidencia; incluye el alumbrado que alimenta)"],
             ["TRANSF.", "VIVIENDAS", "F. COINC.", "ALUMB. (kVA)", "DEMANDA (kVA)", "CAPAC. (kVA)", "CARGA (%)", "FASE", "UBICACION"]]
    for j, t in enumerate(R["tr"]):
        x, y = t["xy"]
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y - 1.5), (x + 1.5, y + 1.5), (x - 1.5, y + 1.5)], capa, True)
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y + 1.5)], capa)
        pl.texto("T-%02d  %s kVA  F-%s" % (j + 1, format(t["kva"], "g"), t["fase"]), x, y + 3.4, 1.6, capa)
        filas.append(["T-%02d" % (j + 1), float(t["viv"]), float(t["fc"]), float(t.get("kva_al", 0.0)), float(t["dem"]), float(t["kva"]), float(100 * t["dem"] / t["kva"]), t["fase"], _ubic(t)])
    return filas


def planos_re(E, ent, base, Q, nodos, segs, R):
    Q = _qre(Q)
    x0 = E["site"].bounds[2] + 30
    # --- media tension
    pl = Plano("MT-01", "RED DE MEDIA TENSION Y TRANSFORMADORES", E, ent)
    for n, c in (("RE-MEDIA-TENSION", 1), ("RE-TRANSFORMADOR", 6), ("RE-REGISTRO-MT", 4), ("RE-ACOMETIDA", 1), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    for g in R["mt_geo"] + R["mt_lig"] + R["mt_der"]:  # tronco por banqueta, cruces de calle y derivacion a cada transformador
        pl.linea(g.coords, "RE-MEDIA-TENSION")
    for qx, qy in R["regmt"]:  # un registro por punto, aunque lo compartan dos tramos
        pl.linea([(qx - 0.8, qy - 0.8), (qx + 0.8, qy - 0.8), (qx + 0.8, qy + 0.8), (qx - 0.8, qy + 0.8)], "RE-REGISTRO-MT", True)
    lmt = R["lmt"]  # misma longitud que la memoria: la linea dibujada, con cruces y derivaciones
    filas = _trafos(pl, E, Q, nodos, R)
    xa, ya = nodos[R["acc"]]["xy"]
    pl.texto("ACOMETIDA EN MEDIA TENSION (punto de conexion por confirmar con CFE)", xa, ya - 6, 1.8, "RE-ACOMETIDA")
    y = pl.tabla(x0, E["site"].bounds[3], filas, [20, 24, 22, 28, 30, 28, 24, 14, 62], "CUADRO", hf=5.5, ht=2.3)
    caps = {}
    for t in R["tr"]:
        caps[t["kva"]] = caps.get(t["kva"], 0) + 1
    fr_ = [["RESUMEN DE MEDIA TENSION Y BALANCE DE FASES"], ["CONCEPTO", "VALOR"], ["Demanda total coincidente (kVA)", float(R["dem"])], ["Capacidad instalada (kVA)", float(sum(t["kva"] for t in R["tr"]))]]
    fr_ += [["Transformadores de %s kVA" % format(k, "g"), n] for k, n in sorted(caps.items())]
    fr_ += [["Fase %s: carga (kVA) en %d transformadores" % (f, sum(1 for t in R["tr"] if t["fase"] == f)), float(R["fases"][f])] for f in "ABC"]
    fr_ += [["Desbalance entre fases, (max - min) / promedio (%)", float(R["desb"])], ["Linea subterranea de media tension (m)", float(lmt)], ["Registros de media tension", len(R["regmt"])],
            ["Transformadores sin conexion a la linea", int(R["mt_sin"])]]
    y = pl.tabla(x0, y - 12, fr_, [110, 45], "CUADRO")
    pl.notas(x0, y - 14, "NOTAS (a cotejar con la factibilidad de CFE)", [
        "1. Media tension subterranea 200 A, %s kV: conductor de aluminio XLP calibre 1/0 para 25 kV (NRF-024) en tubo PAD RD-19 de 51 mm." % format(Q["kv_mt"], "g"),
        "2. Neutro: cable de acero recubierto de cobre (ACS) No. 9, 7 alambres, norma CFE E0000-33, enterrado en la zanja.",
        "3. Transformador tipo pedestal monofasico, operacion en anillo, clase 25 kV, frente muerto, boquillas tipo pozo de 200 A con indicador de falla (CFE K0000-04),",
        "   sobre base con registro de media tension tipo 3 en banqueta (CFE-BTMRMTB3).",
        "4. Registros de media tension en banqueta tipo 3 (1.16 x 1.16 x 0.90 m) y tipo 4 (1.50 x 1.50 x 1.50 m).",
        "5. Sistema de tierras con varillas Copperweld de 16 x 3000 mm; resistencia maxima de 10 ohms en estiaje y 5 ohms en lluvias.",
        "6. La red es radial por la avenida con derivaciones a cada cerrada; el cierre en anillo requiere un segundo punto de alimentacion de CFE.",
        "7. La linea corre por la banqueta y solo cruza el arroyo en los cruceros y frente a los transformadores del paramento opuesto; nunca pasa sobre un lote.",
        "8. Cada transformador monofasico se conecta a la fase indicada (F-A, F-B, F-C); el reparto equilibra la carga entre las tres fases.",
        "9. Capacidad de cada transformador: la menor de la serie que no rebasa el %d %% de carga con la demanda coincidente." % round(100 * Q["carga_trafo"])])
    pl.guardar(base + "_MT-01_media_tension")
    # --- baja tension y obra civil
    pl = Plano("BT-01", "RED DE BAJA TENSION, REGISTROS Y ACOMETIDAS", E, ent)
    for n, c in (("RE-BAJA-TENSION", 30), ("RE-TRANSFORMADOR", 6), ("RE-REGISTRO-BT", 3), ("RE-ACOMETIDA-BT", 9), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    _trafos(pl, E, Q, nodos, R)
    lbt = 0.0
    for b in R["bt"]:
        pl.linea(b["geom"].coords, "RE-BAJA-TENSION"); lbt += b["geom"].length
    for x, y in R["reg"]:
        pl.linea([(x - 0.6, y - 0.6), (x + 0.6, y - 0.6), (x + 0.6, y + 0.6), (x - 0.6, y + 0.6)], "RE-REGISTRO-BT", True)
    for a_ in R["acom"]:
        pl.linea([R["reg"][a_["reg"]], a_["f"]], "RE-ACOMETIDA-BT")
    cir = [b for b in R["bt"] if not b.get("liga")]
    ok = lambda b: b["dv"] <= Q["dv_max"] and b.get("imax", 0) <= b.get("cap", 1e9)
    fc = [["CIRCUITOS DE BAJA TENSION 240/120 V"], ["CIRC.", "TRANSF.", "CALLE", "LOTES", "LONG. EQUIV. (m)", "CORRIENTE (A)", "CONDUCTOR", "CAIDA (%)", "ESTATUS"]]
    for i, b in enumerate(cir):
        fc.append(["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"][:16], int(b["lotes"]), float(b["leq"]), float(b["amp"]), b["cable"], float(b["dv"]), "CUMPLE" if ok(b) else "REVISAR"])
    fb = [["RESUMEN DE BAJA TENSION"], ["CONCEPTO", "VALOR"], ["Circuitos de baja tension (m)", float(lbt)], ["Caida de tension maxima (%)", float(max([b["dv"] for b in cir] or [0]))],
          ["Circuitos que rebasan %.1f %%" % Q["dv_max"], sum(1 for b in cir if b["dv"] > Q["dv_max"])], ["Registros de baja tension (cajas)", len(R["reg"])],
          ["Acometidas a lote", len(R["acom"])], ["Acometidas por registro: maximo real / permitido", "%d / %d" % (R["acom_reg_max"], Q["max_acom_reg"])],
          ["Acometida mas larga (m); maximo permitido %s m" % format(Q["long_acom_max"], "g"), float(R["acom_long_max"])], ["Registros o acometidas fuera de limite", int(R["acom_fuera"])]]
    y = pl.tabla(x0, E["site"].bounds[3], fb, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con la factibilidad de CFE)", [
        "1. Baja tension subterranea 240/120 V en tubo PAD RD-19 de 51 o 76 mm (normas CFE S1A a S4B segun el numero de ductos).",
        "2. Registros de baja tension tipo 1 (0.50 x 0.80 x 0.65 m, CFE-TN-RBTB-1) y tipo 2 (0.66 x 1.00 x 0.65 m, CFE-TN-RBTB-2) en banqueta, en el lindero entre dos lotes.",
        "3. Preparacion para acometida a cada lote con tubo de polietileno de alta densidad de 38 mm (1 1/2 pulg).",
        "4. Banco de ductos con cinta de advertencia a 300 mm y relleno compactado al 90 % (95 % bajo arroyo).",
        "5. Caida de tension = 100 x 2 x I x (R cos fi + X sen fi) x Leq / V, con factor de potencia %.2f y reactancia de %.2f ohm/km." % (Q["fp"], Q["x_bt"]),
        "6. Capacidad de conduccion de los conductores: NOM-001-SEDE-2012, tabla 310-15(b)(16), aluminio a 75 C."])
    pl.tabla(x0, y - 6, fc, [18, 20, 34, 16, 32, 30, 40, 22, 24], "CUADRO", hf=4.6, ht=2.0)
    pl.guardar(base + "_BT-01_baja_tension")
    # --- alumbrado
    pl = Plano("AL-01", "ALUMBRADO PUBLICO", E, ent)
    for n, c in (("AL-LUMINARIA", 2), ("AL-CIRCUITO", 30), ("AL-MEDICION", 6), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    lal = 0.0
    for g in R["cir"] + R["al_geo"]:
        pl.linea(g.coords, "AL-CIRCUITO"); lal += g.length
    for i, (x, y) in enumerate(R["lum"]):
        pl.circ(x, y, 0.9, "AL-LUMINARIA"); pl.linea([(x - 0.9, y), (x + 0.9, y)], "AL-LUMINARIA"); pl.linea([(x, y - 0.9), (x, y + 0.9)], "AL-LUMINARIA")
    for j in sorted({a_["tr"] for a_ in R["al"]}):  # murete de control y medicion junto al transformador que alimenta el alumbrado
        x, y = R["tr"][j]["xy"]
        pl.linea([(x - 1.2, y - 1.2), (x + 1.2, y - 1.2), (x + 1.2, y + 1.2), (x - 1.2, y + 1.2)], "AL-MEDICION", True)
        pl.linea([(x - 1.2, y - 1.2), (x + 1.2, y + 1.2)], "AL-MEDICION"); pl.linea([(x - 1.2, y + 1.2), (x + 1.2, y - 1.2)], "AL-MEDICION")
        pl.texto("MEDICION AL (T-%02d)" % (j + 1), x, y + 3.2, 1.6, "AL-MEDICION")
    nl = len(R["lum"])
    fa = [["RESUMEN DE ALUMBRADO PUBLICO"], ["CONCEPTO", "VALOR"], ["Luminarias LED de %d W en poste" % Q["w_lum"], nl], ["Separacion maxima de proyecto (m)", float(Q["sep_lum"])],
          ["Separacion maxima real, con el poste en lindero (m)", float(R["sep_real"])], ["Circuitos de alumbrado y alimentadores (m)", float(lal)],
          ["Carga de alumbrado (kW)", float(nl * Q["w_lum"] / 1000)], ["Circuitos de alumbrado", len(R["al"])], ["Puntos de control y medicion", len({a_["tr"] for a_ in R["al"]})],
          ["Caida de tension maxima (%)", float(max([a_["dv"] for a_ in R["al"]] or [0]))]]
    per = R.get("lum_calle", {})  # el desglose por calle sale del mismo conteo que el total
    y = pl.tabla(x0, E["site"].bounds[3], fa, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el municipio)", [
        "1. Luminaria LED de %d W, %d V (2 fases), en brazo metalico de 1.50 m sobre poste metalico conico circular de 7 m, con dado de concreto de 40 x 40 x 80 cm." % (Q["w_lum"], Q["v_al"]),
        "2. Linea de alumbrado subterranea con conductor de aluminio XLP 2F+1N en tubo PAD RD-19; registros de alumbrado de 40 x 40 x 60 cm con tapa galvanizada.",
        "3. Control y medicion en murete junto al transformador que alimenta cada circuito: base para medidor, interruptor termomagnetico, contactor y fotocelda en gabinete NEMA 3R.",
        "4. Los postes van en el lindero entre dos lotes, nunca frente a un lote; donde no hay lotes (area verde o costado de lote) se conserva el espaciamiento.",
        "5. La carga de cada circuito esta sumada a la demanda de su transformador (ver cuadro de transformadores en MT-01)."]) + 6
    fl = [["CIRCUITOS DE ALUMBRADO %d V" % Q["v_al"]], ["CIRC.", "CALLE", "TRANSF.", "LUMIN.", "ALIMENT. (m)", "CORRIENTE (A)", "CONDUCTOR", "CAIDA (%)", "ESTATUS"]]
    for i, a_ in enumerate(R["al"]):
        fl.append(["AL-%02d" % (i + 1), a_["calle"][:16], "T-%02d" % (a_["tr"] + 1), int(a_["n"]), float(a_["l0"]), float(a_["amp"]), a_["cable"], float(a_["dv"]),
                   "CUMPLE" if a_["dv"] <= Q["dv_al_max"] and a_["amp"] <= a_["cap"] else "REVISAR"])
    y = pl.tabla(x0, y - 12, fl, [18, 34, 20, 18, 28, 30, 36, 22, 24], "CUADRO", hf=4.6, ht=2.0)
    pl.tabla(x0, y - 12, [["LUMINARIAS POR CALLE"], ["CALLE", "LUMINARIAS"]] + [[k, int(n)] for k, n in per.items()], [80, 40], "CUADRO", hf=5.5, ht=2.3)
    pl.guardar(base + "_AL-01_alumbrado")
    return dict(trafos=len(R["tr"]), kva_instalados=sum(t["kva"] for t in R["tr"]), demanda_kva=R["dem"], lum=nl, mt=lmt, mt_sin_conectar=int(R["mt_sin"]),
                fases={k: round(v, 2) for k, v in R["fases"].items()}, desbalance=R["desb"], bt=lbt, registros=len(R["reg"]), acom_reg_max=R["acom_reg_max"],
                acom_long_max=R["acom_long_max"], acom_fuera=int(R["acom_fuera"]), cruzan_lotes=int(R["cruzan"]), dv_max=max([b["dv"] for b in cir] or [0]),
                dv_fuera=sum(1 for b in cir if not ok(b)), al_circuitos=len(R["al"]), al_dv_max=max([a_["dv"] for a_ in R["al"]] or [0]),
                al_fuera=sum(1 for a_ in R["al"] if a_["dv"] > Q["dv_al_max"] or a_["amp"] > a_["cap"]), en_banqueta=sum(1 for t in R["tr"] if not t["verde"] and not t.get("com")))


# ------------------------------------------------------------------ escurrimientos y areas de cesion
def plano_esc(E, ent, base, Q, nodos, segs, ady):
    pl = Plano("ESC-01", "ESCURRIMIENTOS PLUVIALES", E, ent)
    for n, c in (("ESC-CALLE", 5), ("ESC-TERRENO", 4), ("ESC-PUNTO-BAJO", 1), ("ESC-TEXTO", 5), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    for s in segs:
        za, zb = nodos[s["a"]]["zr"], nodos[s["b"]]["zr"]
        g = s["geom"] if nk(s["geom"].coords[0]) == (s["a"] if za >= zb else s["b"]) else LineString(list(s["geom"].coords)[::-1])
        flecha(pl, g, "ESC-CALLE", d=0.0, k=3.0)
        m = g.interpolate(0.5, normalized=True)
        pl.texto("%.1f %%" % (100 * abs(za - zb) / s["long"]), m.x, m.y + 2.4, 1.2, "ESC-TEXTO", rot=rot_de(g))
    bajos = [k for k in nodos if all(nodos[w]["zr"] >= nodos[k]["zr"] - 0.05 for w, _ in ady.get(k, []))]
    for k in bajos:
        x, y = nodos[k]["xy"]
        pl.circ(x, y, 2.5, "ESC-PUNTO-BAJO"); pl.texto("PUNTO BAJO  boca de tormenta", x, y - 4.5, 1.5, "ESC-PUNTO-BAJO")
    if E.get("dem"):
        mnx, mny, mxx, mxy = E["site"].bounds
        for x in np.arange(mnx + 12, mxx, 28.0):
            for y in np.arange(mny + 12, mxy, 28.0):
                if not E["site"].contains(Point(x, y)):
                    continue
                gx = (zdem(E, x + 2, y) - zdem(E, x - 2, y)) / 4; gy = (zdem(E, x, y + 2) - zdem(E, x, y - 2)) / 4
                m = math.hypot(gx, gy)
                if m < 0.005:
                    continue
                u = np.array([-gx, -gy]) / m
                p0, p1 = np.array([x, y]) - u * 5, np.array([x, y]) + u * 5
                n = np.array([-u[1], u[0]])
                pl.linea([tuple(p0), tuple(p1)], "ESC-TERRENO"); pl.linea([tuple(p1 - u * 2 + n), tuple(p1), tuple(p1 - u * 2 - n)], "ESC-TERRENO")
    A = E["res"]["bruta"] / 1e4
    qp = 2.778 * Q["c_esc"] * Q["i_lluvia"] * A
    f = [["GASTO PLUVIAL (metodo racional)"], ["CONCEPTO", "VALOR"], ["Area del predio (ha)", float(A)], ["Coeficiente de escurrimiento", float(Q["c_esc"])],
         ["Intensidad de lluvia de diseno (mm/h)", float(Q["i_lluvia"])], ["Gasto pluvial total (l/s)", float(qp)], ["Puntos bajos con boca de tormenta", len(bajos)]]
    pl.tabla(E["site"].bounds[2] + 30, E["site"].bounds[3], f, [110, 45], "CUADRO")
    pl.guardar(base + "_ESC-01_escurrimientos")
    return dict(bajos=len(bajos), q=qp)


def plano_acd(E, ent, base):
    pl = Plano("ACD-01", "AREAS DE CESION PARA DESTINOS", E, ent)
    pl.capa("ACD-LIMITE", 3); pl.capa("ACD-TEXTO", 3); pl.capa("CUADRO", 7)
    pl.base()
    filas = [["CUADRO DE AREAS DE CESION"], ["CLAVE", "TIPO", "SUPERFICIE (m2)"]]
    tot = 0.0
    for nom, k, tipo in (("ACD", "acd", "Area verde / espacio abierto"), ("AV", "islas", "Isleta verde"), ("PTAR", "ptar", "Planta de tratamiento")):
        for i, g in enumerate(E[k]):
            pl.pol(g, "ACD-LIMITE")
            c = g.representative_point()
            if g.area > 40:
                pl.texto("%s-%02d" % (nom, i + 1), c.x, c.y + 1.6, 2.4, "ACD-TEXTO"); pl.texto("%.2f m2" % g.area, c.x, c.y - 1.6, 1.7, "ACD-TEXTO")
            filas.append(["%s-%02d" % (nom, i + 1), tipo, float(g.area)]); tot += g.area
    b = E["res"]["bruta"]
    filas += [["TOTAL", "", float(tot)], ["% del area bruta", "", float(100 * tot / b)], ["Requerido (16 % del area bruta)", "", float(E["P"]["cesion_pct"] / 100 * b)]]
    pl.tabla(E["site"].bounds[2] + 30, E["site"].bounds[3], filas, [50, 70, 45], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_ACD-01_areas_de_cesion")
    return tot


def plano_pav(E, ent, base, Q):
    """Secciones tipo en corte y en terraplen con el bombeo, la estructura del pavimento y los niveles de rasante y subrasante."""
    pl = Plano("PAV-01", "SECCIONES TIPO DE VIALIDAD Y ESTRUCTURA DE PAVIMENTO", E, ent)
    for n, c in (("PAV-SECCION", 7), ("PAV-CAPA", 30), ("PAV-GEOCELDA", 3), ("PAV-TERRENO", 34), ("PAV-TEXTO", 7), ("PAV-COTA", 5), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    capas = PAVIMENTOS[Q["pavimento"]]
    P = E["P"]
    kh, kv = 6.0, 30.0  # escala horizontal y vertical del croquis (vertical exagerada 5 veces)
    x0, y = E["site"].bounds[2] + 30, E["site"].bounds[3]
    pl.texto("SECCIONES TIPO  (escala vertical exagerada 5 veces)", x0, y + 8, 4.0, "PAV-TEXTO", "ML")
    esp = sum(c[1] for c in capas)
    for nom, V in (("AV. DE INGRESO (%s)" % P["colectora"]["jerarquia"], P["colectora"]), ("CALLE LOCAL (%s)" % P["local"]["jerarquia"], P["local"])):
        for modo in ("corte", "terraplen"):
            bq, ar, nl = V["banqueta"], V["arroyo"], V["lados_banqueta"]
            W = ar + bq * nl
            xa = x0 + (bq if nl >= 1 else 0) * kh  # inicio del arroyo
            yr = y - 40  # nivel de rasante en el eje
            b_ = Q["bombeo"] / 100
            sup = lambda x: yr - abs(x - ar / 2) * b_ * kv  # superficie con bombeo desde el eje
            pl.texto("%s  -  SECCION EN %s" % (nom, modo.upper()), x0, y - 6, 3.0, "PAV-TEXTO", "ML")
            pts = [(xa + xx * kh, sup(xx)) for xx in np.linspace(0, ar, 21)]
            pl.linea(pts, "PAV-SECCION")
            ac = 0.0
            for i, (cn, ce, _a, _m) in enumerate(capas):  # capas paralelas a la superficie
                ac += ce
                pl.linea([(px, py - ac * kv) for px, py in pts], "PAV-CAPA")
                ym = sup(ar * 0.8) - (ac - ce / 2) * kv
                pl.linea([(xa + ar * 0.8 * kh, ym), (xa + (ar + bq + 6) * kh, ym)], "PAV-COTA")
                pl.texto("%s, %d cm" % (cn, round(ce * 100)), xa + (ar + bq + 6.5) * kh, ym, 1.9, "PAV-TEXTO", "ML")
                if Q["geocelda"] and ((Q["geocelda"] == "base" and i == 1) or (Q["geocelda"] == "subbase" and i == len(capas) - 1)):
                    for xx in np.arange(0.15, ar, 0.30):  # geocelda: celdas verticales dentro de la capa
                        pl.linea([(xa + xx * kh, sup(xx) - (ac - ce) * kv - 0.3), (xa + xx * kh, sup(xx) - ac * kv + 0.3)], "PAV-GEOCELDA")
                    pl.texto("Geocelda de confinamiento rellena de base, sobre geotextil", xa + (ar + bq + 6.5) * kh, ym - 3.2, 1.7, "PAV-GEOCELDA", "ML")
            ysr = sup(0) - esp * kv
            pl.texto("Subrasante compactada al 95 %, 30 cm", xa + (ar + bq + 6.5) * kh, ysr - 4, 1.9, "PAV-TEXTO", "ML")
            # guarniciones y banquetas
            for lado_, xg in ((-1, 0.0), (1, ar)):
                if (lado_ == -1 and nl >= 1) or (lado_ == 1 and nl >= 2):
                    xb0, xb1 = xa + xg * kh, xa + (xg + lado_ * bq) * kh
                    yg = sup(xg) + 0.15 * kv
                    pl.linea([(xb0, sup(xg)), (xb0, yg), (xb1, yg + 0.02 * bq * kv), (xb1, yg + 0.02 * bq * kv - 0.10 * kv), (xb0, yg - 0.10 * kv)], "PAV-SECCION")
                    pl.texto("banqueta %.2f" % bq, (xb0 + xb1) / 2, yg + 4, 1.7, "PAV-TEXTO")
            # terreno natural y taludes
            h_ = 1.6 if modo == "corte" else -1.6
            xl, xr_ = xa - (bq if nl >= 1 else 0.3) * kh, xa + (ar + (bq if nl >= 2 else 0.3)) * kh
            yt = yr + h_ * kv
            t_ = Q["talud"] * abs(h_) * kh
            if modo == "corte":
                pl.linea([(xl - t_ - 15, yt + 2), (xl - t_, yt), (xl, ysr)], "PAV-TERRENO"); pl.linea([(xr_, ysr), (xr_ + t_, yt), (xr_ + t_ + 15, yt - 2)], "PAV-TERRENO")
                pl.linea([(xl - t_, yt), (xr_ + t_, yt)], "PAV-COTA")
                pl.texto("terreno natural (se corta)", (xl + xr_) / 2, yt + 2.5, 1.8, "PAV-TERRENO")
                pl.texto("talud de corte %.1f:1" % Q["talud"], xl - t_ / 2 - 4, (yt + ysr) / 2, 1.7, "PAV-TERRENO", "MR")
            else:
                pl.linea([(xl - t_ - 15, yt + 1), (xl - t_, yt), (xl, ysr)], "PAV-TERRENO"); pl.linea([(xr_, ysr), (xr_ + t_, yt), (xr_ + t_ + 15, yt - 1)], "PAV-TERRENO")
                pl.linea([(xl - t_, yt), (xr_ + t_, yt)], "PAV-TERRENO")
                pl.texto("terraplen compactado al 95 % en capas de 20 cm", (xl + xr_) / 2, (yt + ysr) / 2, 1.8, "PAV-TERRENO")
                pl.texto("talud de terraplen %.1f:1" % Q["talud"], xl - t_ / 2 - 4, (yt + ysr) / 2, 1.7, "PAV-TERRENO", "MR")
            xe = xa + ar / 2 * kh
            pl.linea([(xe, yr + 14), (xe, ysr - 6)], "PAV-COTA")
            pl.texto("EJE", xe, yr + 16, 1.8, "PAV-COTA")
            pl.texto("N. rasante = nivel de pavimento terminado", xe + 2, yr + 9, 1.8, "PAV-COTA", "ML")
            pl.texto("N. subrasante = rasante - %.2f m" % esp, xe + 2, ysr - 8, 1.8, "PAV-COTA", "ML")
            pl.texto("bombeo %.1f %%" % Q["bombeo"], xa + ar * 0.25 * kh, sup(ar * 0.25) + 3, 1.7, "PAV-TEXTO"); pl.texto("bombeo %.1f %%" % Q["bombeo"], xa + ar * 0.75 * kh, sup(ar * 0.75) + 3, 1.7, "PAV-TEXTO")
            pl.linea([(xa, ysr - 14), (xa + ar * kh, ysr - 14)], "PAV-COTA"); pl.texto("arroyo %.2f m" % ar, xa + ar / 2 * kh, ysr - 17, 2.0, "PAV-COTA")
            pl.texto("seccion total %.2f m" % W, xa + ar / 2 * kh, ysr - 22, 2.0, "PAV-COTA")
            y -= 105
    sn = sum(c[1] / 0.0254 * c[2] * c[3] * (Q["geocelda_factor"] if (Q["geocelda"] == "base" and i == 1) or (Q["geocelda"] == "subbase" and i == len(capas) - 1) else 1.0) for i, c in enumerate(capas))
    f = [["ESTRUCTURA DE PAVIMENTO PROPUESTA (%s)" % Q["pavimento"]], ["CAPA", "ESPESOR (cm)"]] + [[c[0], float(c[1] * 100)] for c in capas] + [["Espesor total sobre subrasante", float(esp * 100)], ["Numero estructural SN (AASHTO 93)", float(sn)]]
    yy = pl.tabla(x0 + 420, E["site"].bounds[3], f, [150, 36], "CUADRO")
    pl.notas(x0 + 420, yy - 14, "NOTAS", [
        "1. Espesores de anteproyecto: se confirman con el estudio de mecanica de suelos (CBR de la subrasante) y el transito de diseno.",
        "2. Revision estructural por el metodo AASHTO 93 en la hoja PAVIMENTO de la memoria de calculo.",
        "3. Geocelda de confinamiento en la capa de base, sobre geotextil separador: se recomienda ahi porque confina el material granular",
        "   justo bajo la superficie, donde la pendiente y los terraplenes tienden a desplazarlo.",
        "4. Bombeo de %.1f %% del eje hacia las guarniciones. Taludes %.1f:1; con alturas mayores de 3 m se requiere muro o estudio de estabilidad." % (Q["bombeo"], Q["talud"]),
        "5. El nivel de rasante es el del pavimento terminado en el eje; la subrasante queda abajo el espesor total de la estructura."])
    pl.guardar(base + "_PAV-01_secciones_y_pavimento")
    return dict(tipo=Q["pavimento"], espesor=esp, sn=sn)


# ------------------------------------------------------------------ memoria de calculo (todo formulado)
def memoria(E, Q, nodosA, segsA, D, A, R, ruta, nodos=None, segs=None):
    nodos, segs = nodos or nodosA, segs or segsA  # red sanitaria (con franja); nodosA / segsA es la red de calles
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    wb = Workbook()
    f0, fb, fa = Font(name="Century Gothic", size=10), Font(name="Century Gothic", size=10, bold=True), Font(name="Century Gothic", size=10, color="0000FF")
    ft = Font(name="Century Gothic", size=13, bold=True)
    fe = Font(name="Century Gothic", size=10, bold=True, color="FFFFFF")
    rell = PatternFill("solid", fgColor="1F3864")
    bd = Border(*(Side(style="thin", color="BFBFBF"),) * 4)
    num = '#,##0.00;(#,##0.00)'

    def hoja(ws, tit, cols, anchos, fila_enc=4):
        ws["A1"] = E["P"]["proyecto"]; ws["A1"].font = ft
        ws["A2"] = tit; ws["A2"].font = fb
        for j, (c, a) in enumerate(zip(cols, anchos)):
            x = ws.cell(fila_enc, j + 1, c); x.font, x.fill, x.border = fe, rell, bd
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[x.column_letter].width = a
        ws.row_dimensions[fila_enc].height = 44
        ws.freeze_panes = ws.cell(fila_enc + 1, 1)

    def fila(ws, r, vals, azul=(), negr=False):
        for j, v in enumerate(vals):
            x = ws.cell(r, j + 1, v)
            x.font = fa if j in azul else (fb if negr else f0)
            x.border = bd
            if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("=")):
                x.number_format = num

    nr = len(D["rows"]) + 1  # tramos mas el emisor
    u = 4 + nr
    nc = max(len(D["carc"]), 1); uc = 4 + nc
    wp = wb.active; wp.title = "PARAMETROS"
    hoja(wp, "PARAMETROS DE DISENO (en azul lo que se puede cambiar)", ["Concepto", "Valor", "Unidad", "Criterio"], [56, 14, 14, 74])
    pr = [("Viviendas del proyecto (lotes + equivalentes de comercio y casa club)", "=ROUND(SUM(SANITARIO!F5:F%d),2)" % u, "viv", "Sale de la lotificacion", False),
          ("Habitantes por vivienda", Q["hab_viv"], "hab/viv", "5 hab/viv", True),
          ("Dotacion de agua potable", Q["dotacion"], "l/hab/dia", "300 l/hab/dia", True),
          ("Coeficiente de variacion diaria", Q["cvd"], "", "MAPAS CONAGUA", True),
          ("Coeficiente de variacion horaria", Q["cvh"], "", "MAPAS CONAGUA", True),
          ("Aportacion de aguas residuales", Q["aportacion"], "fraccion", "80 % de la dotacion", True),
          ("Rugosidad de Manning (tuberia sanitaria)", Q["manning"], "", "PVC serie 20 metrico, n = 0.010", True),
          ("Coeficiente de seguridad sanitario", Q["seguridad"], "", "MAPAS CONAGUA", True),
          ("Coeficiente de Hazen-Williams", Q["hw_c"], "", "PVC hidraulico", True),
          ("Cota piezometrica en el tanque", round(A["piez"][A["fuente"]], 2), "m", "Punto mas alto de la red mas la carga del tanque", True),
          ("Presion minima admisible", Q["pres_min"], "mca", "MAPAS CONAGUA", True),
          ("Presion maxima admisible", Q["pres_max"], "mca", "MAPAS CONAGUA", True),
          ("Demanda electrica por vivienda", Q["kva_viv"], "kVA", "Supuesto: no viene en los planos de referencia; confirmar con CFE", True),
          ("Capacidad del transformador", Q["kva_trafo"], "kVA", "Pedestal monofasico 100 kVA, clase 25 kV, CFE K0000-04", True),
          ("Carga maxima del transformador", Q["carga_trafo"], "fraccion", "", True),
          ("Potencia por luminaria", Q["w_lum"], "W", "LED 60 W 220 V en poste conico de 7 m", True),
          ("Colchon minimo sobre la tuberia sanitaria", Q["colchon"], "m", "", True),
          ("Poblacion de proyecto", "=ROUND(B5*B6,2)", "hab", "", False),
          ("Gasto medio de agua potable", "=ROUND(B22*B7/86400,2)", "l/s", "Qmed = P x D / 86400", False),
          ("Gasto maximo diario", "=ROUND(B23*B8,2)", "l/s", "QMD = Qmed x CVd", False),
          ("Gasto maximo horario", "=ROUND(B24*B9,2)", "l/s", "QMH = QMD x CVh", False),
          ("Gasto medio sanitario", "=ROUND(B23*B10,2)", "l/s", "", False),
          ("Volumen de regulacion estimado", "=ROUND(B24*86.4*0.3,2)", "m3", "30 % del volumen del dia de maxima demanda (afinar con la ley de demandas)", False),
          ("Eficiencia del equipo de bombeo", Q["ef_bomba"], "fraccion", "", True),
          ("Diametro de la linea a presion", Q["d_imp"] * 1000, "mm", "", True),
          ("Coeficiente de escurrimiento pluvial", Q["c_esc"], "", "Zona habitacional densa", True),
          ("Intensidad de lluvia de diseno", Q["i_lluvia"], "mm/h", "Confirmar con isoyetas del organismo operador", True),
          ("Area del predio", round(E["res"]["bruta"] / 1e4, 2), "ha", "", False),
          ("Gasto pluvial total (metodo racional)", "=ROUND(2.778*B30*B31*B32,2)", "l/s", "Q = 2.778 C i A", False)]
    for i, (c, v, un, cr, az) in enumerate(pr):
        fila(wp, 5 + i, [c, v, un, cr], azul=(1,) if az else ())
    # --- sanitario
    ws = wb.create_sheet("SANITARIO")
    hoja(ws, "RED DE DRENAJE SANITARIO POR VIALIDAD: GASTOS Y FUNCIONAMIENTO HIDRAULICO POR TRAMO",
         ["Tramo", "Pozo inicio", "Pozo fin", "Descarga a", "Longitud (m)", "Viviendas propias", "Viviendas acumuladas", "Poblacion (hab)", "Q medio (l/s)", "Harmon",
          "Q minimo (l/s)", "Q max. instantaneo (l/s)", "Q max. extraordinario (l/s)", "Rasante inicio (m)", "Rasante fin (m)", "Plantilla inicio (m)", "Plantilla fin (m)",
          "Pendiente del tubo (milesimas)", "Diametro (cm)", "Q tubo lleno (l/s)", "V tubo lleno (m/s)", "Q ext / Q lleno", "Profundidad inicio (m)", "Profundidad fin (m)", "Estatus",
          "Caida en pozos (m)", "Calle"],
         [10, 9, 9, 11, 11, 11, 12, 11, 10, 9, 10, 12, 13, 12, 12, 12, 12, 11, 10, 11, 10, 10, 12, 12, 12, 11, 18])
    filas_s = [(segs[r["seg"]]["id"], "PV-%02d" % nodos[r["up"]]["num"], "PV-%02d" % nodos[r["dn"]]["num"], r["desc"], segs[r["seg"]]["long"], r,
                E["vias"][segs[r["seg"]]["via"]].get("calle", "") if segs[r["seg"]]["via"] >= 0 else "franja de servicio") for r in D["rows"]]
    filas_s.append(("EM-01", "PV-%02d" % nodos[D["salida"]]["num"], "PLANTA", "PLANTA", D["em"]["long"], D["em"], "emisor"))
    for i, (tid, pi, pf, desc, lg, r, calle) in enumerate(filas_s):
        k = 5 + i
        fila(ws, k, [tid, pi, pf, desc, round(lg, 2), round(r["viv"], 2),
                     "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d)+SUMIF(CARCAMOS!$E$5:$E$%d,A%d,CARCAMOS!$C$5:$C$%d),2)" % (k, u, k, u, uc, k, uc),
                     "=ROUND(G%d*PARAMETROS!$B$6,2)" % k, "=ROUND(H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % k,
                     "=ROUND(IF(H%d<1000,3.8,MAX(2.17,1+14/(4+SQRT(H%d/1000)))),2)" % (k, k), "=ROUND(MAX(%s,0.5*I%d),2)" % (Q["q_min"], k), "=ROUND(I%d*J%d,2)" % (k, k),
                     "=ROUND(L%d*PARAMETROS!$B$12,2)" % k, round(r["zu"], 2), round(r["zd"], 2), round(r["iu"], 2), round(r["idn"], 2),
                     "=ROUND(MIN((P%d-Q%d)/E%d*1000,(4.5*PARAMETROS!$B$11/((S%d/100/4)^(2/3)))^2*1000),2)" % (k, k, k, k), round(r["d"] * 100, 2),
                     "=ROUND(0.312/PARAMETROS!$B$11*(S%d/100)^(8/3)*SQRT(R%d/1000)*1000,2)" % (k, k), "=ROUND(T%d/1000/(PI()*(S%d/100)^2/4),2)" % (k, k),
                     "=ROUND(M%d/T%d,2)" % (k, k), "=ROUND(N%d-P%d,2)" % (k, k), "=ROUND(O%d-Q%d,2)" % (k, k),
                     '=IF(AND(V%d<=1,U%d>=0.6,U%d<=5,W%d<=%s,X%d<=%s),"CUMPLE","REVISAR")' % (k, k, k, k, Q["prof_max"], k, Q["prof_max"]),
                     "=ROUND(MAX(0,(P%d-Q%d)-R%d/1000*E%d),2)" % (k, k, k, k), calle], azul=(18,))
    fila(ws, u + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % u, "=ROUND(SUM(F5:F%d),2)" % u], negr=True)
    # --- carcamos
    wc = wb.create_sheet("CARCAMOS")
    hoja(wc, "CARCAMOS DE BOMBEO Y LINEAS A PRESION (por vialidad)",
         ["Carcamo", "Pozo", "Viviendas que recibe", "Llega al pozo", "Descarga a tramo", "Q medio (l/s)", "Q max. instantaneo (l/s)", "Longitud a presion (m)", "Desnivel (m)",
          "Diametro (mm)", "Velocidad (m/s)", "Perdida hf (m)", "Carga dinamica total (m)", "Potencia (HP)"], [11, 9, 12, 11, 12, 10, 12, 12, 10, 10, 10, 10, 12, 10])
    for i, c in enumerate(D["carc"]):
        k = 5 + i
        fila(wc, k, [c["id"], "PV-%02d" % nodos[c["nodo"]]["num"], "=ROUND(SUMIF(SANITARIO!$D$5:$D$%d,A%d,SANITARIO!$G$5:$G$%d)+SUMIF($E$5:$E$%d,A%d,$C$5:$C$%d),2)" % (u, k, u, uc, k, uc),
                     "PV-%02d" % nodos[c["dest"]]["num"], c["desc"], "=ROUND(C%d*PARAMETROS!$B$6*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % k,
                     "=ROUND(F%d*IF(C%d*PARAMETROS!$B$6<1000,3.8,MAX(2.17,1+14/(4+SQRT(C%d*PARAMETROS!$B$6/1000)))),2)" % (k, k, k), round(c["long"], 2), round(c["desnivel"], 2),
                     "=PARAMETROS!$B$29", "=ROUND(G%d/1000/(PI()*(J%d/1000)^2/4),2)" % (k, k),
                     "=ROUND(10.674*(G%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(J%d/1000)^4.871)*H%d,2)" % (k, k, k), "=ROUND(I%d+L%d,2)" % (k, k),
                     "=ROUND(G%d*M%d/(76*PARAMETROS!$B$28),2)" % (k, k)])
    if not D["carc"]:
        fila(wc, 5, ["sin carcamos"])
    # --- pozos
    wz = wb.create_sheet("POZOS")
    hoja(wz, "CUADRO DE POZOS DE VISITA", ["Pozo", "X", "Y", "Rasante (m)", "Plantilla (m)", "Profundidad (m)", "Tipo"], [10, 14, 14, 13, 13, 13, 26])
    cn = {c["nodo"] for c in D["carc"]}
    for i, kk in enumerate(sorted(nodos, key=lambda q: nodos[q]["num"])):
        iv = D["inv"].get(kk, 1e9)
        iv = nodos[kk]["zr"] - Q["colchon"] - 0.2 if iv > 1e8 else iv
        fila(wz, 5 + i, ["PV-%02d" % nodos[kk]["num"], round(nodos[kk]["xy"][0], 2), round(nodos[kk]["xy"][1], 2), round(nodos[kk]["zr"], 2), round(iv, 2), "=ROUND(D%d-E%d,2)" % (5 + i, 5 + i),
                         "carcamo de bombeo" if kk in cn else "comun"])
    # --- agua potable
    wa = wb.create_sheet("AGUA_POTABLE")
    hoja(wa, "RED DE AGUA POTABLE: GASTOS, PERDIDAS Y PRESIONES POR TRAMO",
         ["Tramo", "Crucero inicio", "Crucero fin", "Alimentado por", "Longitud (m)", "Viviendas propias", "Viviendas acumuladas", "Q max. horario (l/s)", "Diametro (mm)",
          "Velocidad (m/s)", "Perdida hf (m)", "Piezometrica inicio (m)", "Piezometrica fin (m)", "Cota terreno fin (m)", "Presion disponible (mca)", "Estatus", "Calle"],
         [10, 10, 10, 12, 11, 11, 12, 12, 10, 10, 10, 13, 13, 12, 12, 12, 18])
    ua = 4 + len(A["rows"])
    for i, r in enumerate(A["rows"]):
        k = 5 + i
        s = segsA[r["seg"]]
        fila(wa, k, [s["id"], "C-%02d" % nodosA[r["up"]]["num"], "C-%02d" % nodosA[r["dn"]]["num"], segsA[r["alim"]]["id"] if r["alim"] is not None else "TANQUE",
                     round(s["long"], 2), round(r["viv"], 2), "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d),2)" % (k, ua, k, ua),
                     "=ROUND(G%d*PARAMETROS!$B$6*PARAMETROS!$B$7*PARAMETROS!$B$8*PARAMETROS!$B$9/86400,2)" % k, round(r["d"] * 1000, 2),
                     "=ROUND(H%d/1000/(PI()*(I%d/1000)^2/4),2)" % (k, k),
                     "=ROUND(10.674*(H%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(I%d/1000)^4.871)*E%d,2)" % (k, k, k),
                     '=ROUND(IF(D%d="TANQUE",PARAMETROS!$B$14,INDEX($M$5:$M$%d,MATCH(D%d,$A$5:$A$%d,0))),2)' % (k, ua, k, ua), "=ROUND(L%d-K%d,2)" % (k, k),
                     round(nodosA[r["dn"]]["zr"], 2), "=ROUND(M%d-N%d,2)" % (k, k),
                     '=IF(AND(O%d>=PARAMETROS!$B$15,O%d<=PARAMETROS!$B$16),"CUMPLE",IF(O%d>PARAMETROS!$B$16,"REDUCTORA","BAJA"))' % (k, k, k), E["vias"][s["via"]].get("calle", "")], azul=(8,))
    fila(wa, ua + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % ua, "=ROUND(SUM(F5:F%d),2)" % ua], negr=True)
    # --- electrico (los parametros electricos van en azul a la derecha de esta hoja, columnas N a Q)
    QE = _qre(Q)
    we = wb.create_sheet("ELECTRICO")
    hoja(we, "CUADRO DE CARGAS POR TRANSFORMADOR, BALANCE DE FASES Y ALUMBRADO (parametros electricos editables en azul, columnas N a Q)",
         ["Transformador", "Viviendas", "Factor de coincidencia", "Alumbrado que alimenta (kVA)", "Demanda coincidente (kVA)", "Capacidad (kVA)", "Carga (%)", "Fase", "Calle", "Ubicacion", "Estatus",
          "Corriente en media tension (A)", "", "Parametro electrico", "Valor", "Unidad", "Criterio / fuente"], [16, 16, 13, 14, 14, 13, 12, 18, 16, 28, 12, 14, 3, 46, 12, 12, 96])

    def pon(ws, r, c0, vals, azul=(), negr=False):
        for j, v in enumerate(vals):
            x = ws.cell(r, c0 + j, v)
            x.font = fa if j in azul else (fb if negr else f0)
            x.border = bd
            if isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("=")):
                x.number_format = num

    def enc(ws, r, cols):
        for j, c in enumerate(cols):
            x = ws.cell(r, j + 1, c); x.font, x.fill, x.border = fe, rell, bd
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[r].height = 44

    pe = [("Factor de potencia", QE["fp"], "", "Supuesto de proyecto; confirmar con las bases de diseno de CFE"),
          ("Reactancia de los conductores de baja tension", QE["x_bt"], "ohm/km", "Valor tipico de cable en ducto no metalico; sin fuente verificada, confirmar con la ficha del fabricante"),
          ("Tension de baja tension entre fases", QE["v_bt"], "V", "Sistema monofasico 240/120 V, 3 hilos"),
          ("Acometidas maximas por registro", QE["max_acom_reg"], "pieza", "Supuesto de proyecto; confirmar con CFE"),
          ("Longitud maxima de acometida", QE["long_acom_max"], "m", "Supuesto de proyecto; confirmar con CFE"),
          ("Tension de alumbrado", QE["v_al"], "V", "Dos fases del secundario 240/120 V; servicio medido en murete junto al transformador"),
          ("Caida de tension maxima en alumbrado", QE["dv_al_max"], "%", "Supuesto de proyecto; confirmar con el municipio"),
          ("Tension de media tension entre fases", QE["kv_mt"], "kV", "A confirmar con la factibilidad de CFE"),
          ("Resistencia del conductor de media tension", QE["r_mt"], "ohm/km", "Aluminio XLP 1/0; valor tipico, confirmar con la ficha del fabricante"),
          ("Reactancia del conductor de media tension", QE["x_mt"], "ohm/km", "Valor tipico, confirmar con la ficha del fabricante")]
    for i, f_ in enumerate(pe):
        pon(we, 5 + i, 14, f_, azul=(1,))
    FP, XB, VB, MAXA, LACO, VAL, DVAL, KVMT = ("ELECTRICO!$O$%d" % r for r in range(5, 13))
    SEN = "SQRT(1-%s^2)" % FP
    caps = sorted(QE["kvas_trafo"])
    rk = 5 + len(pe) + 1
    pon(we, rk, 14, ["Capacidades de transformador (de menor a mayor)", "kVA", "", "Se elige la menor que cumple la carga maxima (PARAMETROS!B19); PARAMETROS!B18 es la capacidad maxima admitida"], negr=True)
    for i, k_ in enumerate(caps):
        pon(we, rk + 1 + i, 14, ["Capacidad %d" % (i + 1), k_, "kVA", "Transformador pedestal monofasico, CFE K0000-04 (hasta 100 kVA)"], azul=(1,))
    rc = rk + len(caps) + 2
    pon(we, rc, 14, ["Factor de coincidencia: viviendas desde", "Factor", "", QE["coinc_fuente"]], negr=True)
    co = sorted(QE["coinc"])
    for i, (n0, f_) in enumerate(co):
        pon(we, rc + 1 + i, 14, [n0, f_, "", "1.00 = sin reduccion. Demanda = viviendas x kVA por vivienda x factor"], azul=(0, 1))
    CN, CF = "ELECTRICO!$N$%d:$N$%d" % (rc + 1, rc + len(co)), "ELECTRICO!$O$%d:$O$%d" % (rc + 1, rc + len(co))
    rf = rc + len(co) + 2
    pon(we, rf, 14, ["Fuentes"], negr=True)
    for i, s_ in enumerate(["Capacidad de conduccion de los conductores: " + NOM_AMP,
                            "Factor de coincidencia y demanda por vivienda: no se encontro fuente publica verificable; se dejan editables para capturar los de la factibilidad de CFE.",
                            "Resistencias y reactancias: valores tipicos sin fuente verificada; confirmar con la ficha del fabricante."]):
        pon(we, rf + 1 + i, 14, [s_])
    ntr = len(R["tr"])
    ue = 4 + ntr
    rb = ue + 3  # balance de fases
    rs = rb + 7  # resumen
    ra = rs + 12  # circuitos de alumbrado
    a1, a2 = ra + 1, ra + max(len(R["al"]), 1)
    capf = "%.10g" % caps[-1]
    for k_ in reversed(range(len(caps) - 1)):
        capf = "IF(E{r}<=$O$%d*PARAMETROS!$B$19,$O$%d,%s)" % (rk + 1 + k_, rk + 1 + k_, capf)
    for j, t in enumerate(R["tr"]):
        k = 5 + j
        fila(we, k, ["T-%02d" % (j + 1), round(t["viv"], 2), 1 if t.get("com") else "=LOOKUP(B%d,%s,%s)" % (k, CN, CF),
                     "=ROUND(SUMIF($C$%d:$C$%d,A%d,$D$%d:$D$%d)*PARAMETROS!$B$20/1000/%s,2)" % (a1, a2, k, a1, a2, FP), "=ROUND(B%d*PARAMETROS!$B$17*C%d+D%d,2)" % (k, k, k),
                     "=MIN(%s,PARAMETROS!$B$18)" % capf.replace("{r}", str(k)), "=ROUND(E%d/F%d*100,2)" % (k, k), t["fase"], t.get("calle") or "comercio",
                     "area verde" if t["verde"] else ("lote comercial" if t.get("com") else "banqueta, entre dos lotes"), '=IF(G%d<=PARAMETROS!$B$19*100,"CUMPLE","REVISAR")' % k,
                     "=ROUND(E%d/(%s/SQRT(3)),2)" % (k, KVMT)], azul=(7,))
    fila(we, ue + 1, ["TOTAL", "=ROUND(SUM(B5:B%d),2)" % ue, "", "=ROUND(SUM(D5:D%d),2)" % ue, "=ROUND(SUM(E5:E%d),2)" % ue, "=ROUND(SUM(F5:F%d),2)" % ue, "=ROUND(E%d/F%d*100,2)" % (ue + 1, ue + 1)], negr=True)
    enc(we, rb, ["Fase", "Transformadores", "Carga (kVA)", "Corriente en media tension (A)", "Respecto al promedio (%)"])
    for i, f_ in enumerate("ABC"):
        k = rb + 1 + i
        fila(we, k, [f_, '=COUNTIF($H$5:$H$%d,A%d)' % (ue, k), '=ROUND(SUMIF($H$5:$H$%d,A%d,$E$5:$E$%d),2)' % (ue, k, ue), "=ROUND(C%d/(%s/SQRT(3)),2)" % (k, KVMT),
                     "=ROUND(C%d/AVERAGE($C$%d:$C$%d)*100,2)" % (k, rb + 1, rb + 3)])
    fila(we, rb + 4, ["Desbalance entre fases, (max - min) / promedio", "", "=ROUND((MAX(C%d:C%d)-MIN(C%d:C%d))/AVERAGE(C%d:C%d)*100,2)" % ((rb + 1, rb + 3) * 3), "%"], negr=True)
    fila(we, rs, ["RESUMEN", "Valor", "Unidad", "Limite", "Estatus"], negr=True)
    fila(we, rs + 1, ["Luminarias", len(R["lum"]), "pieza"]); fila(we, rs + 2, ["Carga de alumbrado", "=ROUND(B%d*PARAMETROS!$B$20/1000,2)" % (rs + 1), "kW"])
    fila(we, rs + 3, ["Demanda de alumbrado", "=ROUND(B%d/%s,2)" % (rs + 2, FP), "kVA"])
    fila(we, rs + 4, ["Linea de media tension", round(R["lmt"], 2), "m"])
    fila(we, rs + 5, ["Circuitos de baja tension", round(sum(b["geom"].length for b in R["bt"]), 2), "m"]); fila(we, rs + 6, ["Registros de baja tension", len(R["reg"]), "pieza"])
    fila(we, rs + 7, ["Acometidas a lote", len(R["acom"]), "pieza"])
    fila(we, rs + 8, ["Acometidas en el registro mas cargado", int(R["acom_reg_max"]), "pieza", "=%s" % MAXA, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 8, rs + 8)])
    fila(we, rs + 9, ["Acometida mas larga", round(R["acom_long_max"], 2), "m", "=%s" % LACO, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 9, rs + 9)])
    fila(we, rs + 10, ["Transformadores sin conexion a la linea de media tension", int(R["mt_sin"]), "pieza", 0, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 10, rs + 10)])
    enc(we, ra, ["Circuito de alumbrado", "Calle", "Transformador que lo alimenta", "Luminarias", "Alimentador hasta el circuito (m)", "Momento del ramal mas cargado (luminaria x m)",
                 "Corriente (A)", "Conductor", "Resistencia (ohm/km)", "Capacidad del conductor (A)", "Caida de tension (%)", "Estatus"])
    for i, c_ in enumerate(R["al"]):
        k = a1 + i
        fila(we, k, ["AL-%02d" % (i + 1), c_["calle"], "T-%02d" % (c_["tr"] + 1), int(c_["n"]), round(c_["l0"], 2), round(c_["mom"], 2), "=ROUND(D%d*PARAMETROS!$B$20/%s/%s,2)" % (k, FP, VAL),
                     c_["cable"], c_["r"], c_["cap"], "=ROUND(100*2*PARAMETROS!$B$20/%s/%s*(I%d*%s+%s*%s)*(D%d*E%d+F%d)/1000/%s,2)" % (FP, VAL, k, FP, XB, SEN, k, k, k, VAL),
                     '=IF(AND(K%d<=%s,G%d<=J%d),"CUMPLE","REVISAR")' % (k, DVAL, k, k)], azul=(8, 9))
    fila(we, a2 + 2, ["Caida de alumbrado = 100 x 2 x i x (R cos fi + X sen fi) x (luminarias x alimentador + momento) / 1000 / V, con i = W / (fp x V) por luminaria."])
    fila(we, a2 + 3, ["Capacidad de conduccion: " + NOM_AMP])
    wt = wb.create_sheet("BAJA_TENSION")
    hoja(wt, "CAIDA DE TENSION EN CIRCUITOS DE BAJA TENSION 240/120 V (carga repartida): caida = 100 x 2 x I x (R cos fi + X sen fi) x Leq / 1000 / V",
         ["Circuito", "Transformador", "Calle", "Lotes", "Lotes del ramal mas cargado", "Factor de coincidencia del ramal", "Longitud equivalente (m)", "Corriente (A)", "Conductor", "Resistencia (ohm/km)",
          "Caida de tension (%)", "Limite (%)", "Estatus", "Lotes en el tramo de corriente maxima", "Corriente maxima del circuito (A)", "Capacidad del conductor (A)"],
         [10, 13, 18, 9, 12, 12, 13, 12, 20, 12, 12, 10, 12, 14, 14, 14])
    cirs = [b for b in R["bt"] if not b.get("liga")]
    for i, b in enumerate(cirs):
        k = 5 + i
        fila(wt, k, ["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"], b["lotes"], b.get("nram", b["lotes"]), "=LOOKUP(E%d,%s,%s)" % (k, CN, CF), round(b["leq"], 2),
                     "=ROUND(E%d*PARAMETROS!$B$17*F%d*1000/%s,2)" % (k, k, VB), b["cable"], b["r"], "=ROUND(100*2*H%d*(J%d*%s+%s*%s)*G%d/1000/%s,2)" % (k, k, FP, XB, SEN, k, VB), Q["dv_max"],
                     '=IF(AND(K%d<=L%d,O%d<=P%d),"CUMPLE","REVISAR")' % (k, k, k, k), b.get("nmax", b["lotes"]),
                     "=ROUND(N%d*PARAMETROS!$B$17*LOOKUP(N%d,%s,%s)*1000/%s,2)" % (k, k, CN, CF, VB), b.get("cap", 0.0) if b.get("cap", 1e9) < 1e8 else ""], azul=(9, 11, 15))
    ub = 5 + len(cirs)
    fila(wt, ub + 1, ["Factor de potencia, reactancia, tension y tabla de coincidencia: hoja ELECTRICO, columnas N a Q (en azul)."])
    fila(wt, ub + 2, ["Capacidad de conduccion: " + NOM_AMP])
    # --- terracerias por estacion a cada 20 m (hasta la subrasante, con taludes)
    capas = PAVIMENTOS[Q["pavimento"]]
    wx = wb.create_sheet("TERRACERIAS")
    hoja(wx, "TERRACERIAS POR CADENAMIENTO (areas con talud, volumen por promedio de areas extremas)",
         ["Calle", "Tramo", "Cadenamiento (m)", "Terreno natural (m)", "Rasante (m)", "Subrasante (m)", "Corte (m)", "Terraplen (m)", "Ancho de corona (m)", "Area de corte (m2)",
          "Area de terraplen (m2)", "Distancia (m)", "Volumen de corte (m3)", "Volumen de terraplen (m3)"], [18, 9, 13, 13, 12, 12, 10, 10, 11, 12, 12, 10, 13, 13])
    k = 5
    prim = k
    for v in E["vias"]:
        pf = v.get("perfil") or []
        if v["long"] < 5 or len(pf) < 2:
            continue
        sp_ = np.linspace(0, v["long"], len(pf))
        zt_, zr_ = np.array([q[1] for q in pf]), np.array([q[2] for q in pf])
        est = list(np.arange(0, v["long"], 20.0)) + [v["long"]]
        for j, s_ in enumerate(est):
            cd = cad_de(v, s_)
            fila(wx, k, [v.get("calle", ""), v["id"], round(cd, 2), round(float(np.interp(s_, sp_, zt_)), 2), round(float(np.interp(s_, sp_, zr_)), 2), "=ROUND(E%d-PAVIMENTO!$B$14,2)" % k,
                         "=ROUND(MAX(0,D%d-F%d),2)" % (k, k), "=ROUND(MAX(0,F%d-D%d),2)" % (k, k), round(v["R"], 2),
                         "=ROUND(G%d*(I%d+PARAMETROS!$B$34*G%d),2)" % (k, k, k), "=ROUND(H%d*(I%d+PARAMETROS!$B$34*H%d),2)" % (k, k, k),
                         0 if j == 0 else round(s_ - est[j - 1], 2), 0 if j == 0 else "=ROUND((J%d+J%d)/2*L%d,2)" % (k - 1, k, k), 0 if j == 0 else "=ROUND((K%d+K%d)/2*L%d,2)" % (k - 1, k, k)])
            k += 1
    fila(wx, k, ["TOTAL", "", "", "", "", "", "", "", "", "", "", "", "=ROUND(SUM(M%d:M%d),2)" % (prim, k - 1), "=ROUND(SUM(N%d:N%d),2)" % (prim, k - 1)], negr=True)
    fila(wp, 5 + len(pr), ["Talud de corte y terraplen (horizontal : 1 vertical)", Q["talud"], "", "Confirmar con mecanica de suelos", ], azul=(1,))
    # --- pavimento: revision AASHTO 93 (pavimento flexible / articulado)
    wv = wb.create_sheet("PAVIMENTO")
    hoja(wv, "ESTRUCTURA DE PAVIMENTO Y REVISION AASHTO 93 (%s)" % Q["pavimento"], ["Capa", "Espesor (m)", "Espesor (pulg)", "Coeficiente a", "Drenaje m", "Factor geocelda", "Aporte a SN"], [62, 12, 13, 13, 11, 14, 13])
    for i in range(8):
        r_ = 5 + i
        if i < len(capas):
            c = capas[i]
            geo = Q["geocelda_factor"] if (Q["geocelda"] == "base" and i == 1) or (Q["geocelda"] == "subbase" and i == len(capas) - 1) else 1.0
            fila(wv, r_, [c[0], c[1], "=ROUND(B%d/0.0254,2)" % r_, c[2], c[3], geo, "=ROUND(C%d*D%d*E%d*F%d,2)" % (r_, r_, r_, r_)], azul=(1, 3, 4, 5))
        else:
            fila(wv, r_, ["", 0, "=ROUND(B%d/0.0254,2)" % r_, 0, 1, 1, "=ROUND(C%d*D%d*E%d*F%d,2)" % (r_, r_, r_, r_)], azul=(1, 3, 4, 5))
    fila(wv, 14, ["Espesor total sobre subrasante (m)", "=ROUND(SUM(B5:B12),2)"], negr=True)
    fila(wv, 15, ["Numero estructural SN", "=ROUND(SUM(G5:G12),2)"], negr=True)
    fila(wv, 17, ["CBR de la subrasante (%)", Q["cbr"], "", "Supuesto: confirmar con mecanica de suelos"], azul=(1,))
    fila(wv, 18, ["Modulo resiliente Mr (psi)", "=ROUND(1500*B17,2)", "", "Mr = 1500 x CBR"])
    fila(wv, 19, ["Desviacion normal ZR", Q["confiabilidad_zr"], "", "Confiabilidad de 75 % para calle local"], azul=(1,))
    fila(wv, 20, ["Error estandar So", Q["so"]], azul=(1,))
    fila(wv, 21, ["Perdida de serviciabilidad", Q["dpsi"]], azul=(1,))
    fila(wv, 22, ["Ejes equivalentes que resiste la estructura (W18)",
                  "=ROUND(10^(B19*B20+9.36*LOG10(B15+1)-0.2+LOG10(B21/(4.2-1.5))/(0.4+1094/(B15+1)^5.19)+2.32*LOG10(B18)-8.07),2)", "", "Ecuacion AASHTO 93 para pavimento flexible"])
    fila(wv, 23, ["Ejes equivalentes de diseno, avenida de ingreso", Q["esal"][0], "", "Supuesto: confirmar con el transito de diseno"], azul=(1,))
    fila(wv, 24, ["Ejes equivalentes de diseno, calle local", Q["esal"][1], "", "Supuesto: confirmar con el transito de diseno"], azul=(1,))
    fila(wv, 25, ["Estatus avenida", '=IF(B22>=B23,"CUMPLE","REVISAR")']); fila(wv, 26, ["Estatus calle local", '=IF(B22>=B24,"CUMPLE","REVISAR")'])
    fila(wv, 28, ["Nota: el empedrado y el adoquin no tienen coeficiente propio en AASHTO 93; el valor de a es un supuesto equivalente y se debe validar."])
    wb.save(ruta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("estado"); ap.add_argument("--out", default="planos"); ap.add_argument("--dxf"); ap.add_argument("--params")
    a = ap.parse_args()
    E = pickle.load(open(a.estado, "rb"))
    Q = dict(DEF)
    if a.params:
        import json
        Q.update(json.load(open(a.params, encoding="utf-8")))
    ent = None
    if a.dxf:  # dibujo original como fondo tenue
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import trazo_organico as T
        ent = T.leer_dxf(a.dxf, dict(E["P"]))[3]
    os.makedirs(a.out, exist_ok=True)
    base = os.path.join(a.out, E["P"]["proyecto"].replace(" ", "_"))
    nodos, segs, ady = red(E, Q)
    nm = plano_lot(E, ent, base)
    plano_vtra(E, ent, base)
    mal = plano_ras(E, ent, base, nodos)
    acd = plano_acd(E, ent, base)
    nS, sS, aS = red_ds(E, Q, nodos, segs, ady)
    D = calc_ds(E, Q, nS, sS, aS); rd = plano_ds(E, ent, base, Q, nS, sS, D)
    A = calc_ap(E, Q, nodos, segs, ady); ra = plano_ap(E, ent, base, Q, nodos, segs, A)
    R = calc_re(E, Q, nodos, segs, ady); rr = planos_re(E, ent, base, Q, nodos, segs, R)
    re_ = plano_esc(E, ent, base, Q, nodos, segs, ady)
    rp_ = plano_pav(E, ent, base, Q)
    memoria(E, Q, nodos, segs, D, A, R, base + "_memoria_calculo.xlsx", nS, sS)
    import json
    print(json.dumps(dict(manzanas=nm, calles=len({v.get("calle") for v in E["vias"]}), tramos=len(segs), nodos=len(nodos), rasantes_fuera=mal, cesion=acd,
                          sanitario=rd, agua=ra, electrico=rr, pluvial=re_, pavimento=rp_), indent=1, default=float))


if __name__ == "__main__":
    main()
