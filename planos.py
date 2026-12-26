#!/usr/bin/env python3
"""Planos de ingenieria a partir de la lotificacion del motor (archivo *_estado.pkl).
Uso: python3 planos.py salida/PROYECTO_estado.pkl --out planos [--dxf predio_original.dxf]
Entrega: LOT (manzanero), VTRA (vialidades), N-R (niveles y rasantes con perfiles), AP (agua potable),
DS (drenaje sanitario), RE (red electrica y alumbrado) en DXF + PNG, y la memoria de calculo en Excel."""
import argparse, heapq, math, os, pickle, sys
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring, unary_union

PAVIMENTOS = {  # capas de arriba hacia abajo: (nombre, espesor MINIMO en m, coeficiente estructural AASHTO a_i, drenaje m_i). La funcion pavimento() engrosa lo necesario por tipo de calle.
    # Empedrado a = 0.12: valor conservador de anteproyecto (supuesto, AASHTO 93 no lo tabula); confirmar con mecanica de suelos. En concreto e hibrido rige la ecuacion de pavimento rigido (a no se usa).
    "empedrado": [("Empedrado zampeado: piedra asentada y junteada con mortero", 0.15, 0.12, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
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


# ------------------------------------------------------------------ vialidad: curvas verticales, terracerias y pavimento
# Una sola fuente de calculo para el motor (resumen.json), los planos N-R-01 y PAV-01, el Excel y la memoria en Word.
DEF_VIAL = dict(  # parametros propios de rasantes, terracerias y pavimento; lo marcado "supuesto" se confirma con mecanica de suelos o con el proyectista
    despalme=0.20, abundamiento=1.25, compactacion=0.90,  # supuestos: espesor de despalme (m), m3 sueltos por m3 en banco, m3 compactos por m3 en banco
    geocelda_altura=0.15, base_max=0.30, subbase_max=0.40, paso_capa=0.05,  # supuestos: altura de la celda y topes al engrosar las capas granulares
    mr_concreto=42.0, fc_concreto=300.0, k_subrasante=140.0, j_transferencia=3.8, cd_drenaje=1.0, so_rigido=0.35, po_rigido=4.5, pt=2.0, losa_min=0.15,
    vel_local=30.0, vel_avenida=40.0, cv_min=20.0, quiebre_tol=0.5, meseta_largo=6.0)  # supuestos: velocidad de proyecto por tipo de calle y meseta antes del cruce
KV_SCT = {30: (2.0, 6.0), 40: (4.0, 9.0), 50: (7.0, 13.0), 60: (11.0, 18.0)}  # km/h: (K cresta, K columpio), valores de diseno
FUENTES_VIAL = dict(
    kv="Manual de Proyecto Geometrico de Carreteras, SCT 2018, tablas III.9 (cresta) y III.11 (columpio); longitud minima 0.6 x velocidad. https://santiagogonzalez.mx/wp-content/uploads/2021/08/Manual-2018.pdf",
    flexible="Ecuacion AASHTO 1993 de pavimento flexible. https://pavementinteractive.org/reference-desk/design/structural-design/1993-aashto-flexible-pavement-structural-design/",
    rigido="Ecuacion AASHTO 1993 de pavimento rigido; J = 3.8 sin pasajuntas sobre base granular; Ec = 57,000 x raiz(f'c). https://pavementinteractive.org/reference-desk/design/structural-design/1993-aashto-rigid-pavement-structural-design/",
    empedrado="AASHTO 93 no trae coeficiente para empedrado (N. Figueredo Kamm, Diseno de pavimentos sobre caminos empedrados, adopta un modulo de 250 MPa para la capa). https://apcarreteras.org.py/wp-content/uploads/2024/10/04_Nelson-Figueredo-Kamm_.pdf")


def _r2(x):
    """Redondeo a 2 decimales igual al de la hoja de calculo (la mitad se aleja de cero)."""
    return math.copysign(math.floor(abs(float(x)) * 100 + 0.5 + 1e-9) / 100, x)


def pvial(k, Q=None, P=None):
    for d in (Q, P):
        if d and d.get(k) is not None:
            return d[k]
    return DEF_VIAL[k]


def kv_vial(P, avenida, Q=None):
    """K minimo de curva vertical (cresta, columpio), longitud minima y velocidad de proyecto del tipo de calle.
    Sale de la tabla de la SCT segun la velocidad; si el usuario captura kv_cresta / kv_columpio, manda lo capturado."""
    suf = "_avenida" if avenida else ""
    V = float(pvial("vel_avenida" if avenida else "vel_local", Q, P))
    kc, ks = KV_SCT[min([k for k in KV_SCT if k >= V - 1e-6] or [max(KV_SCT)])]
    cap = [(P or {}).get("kv_cresta" + suf), (P or {}).get("kv_columpio" + suf)]
    return (float(cap[0]) if cap[0] is not None else kc, float(cap[1]) if cap[1] is not None else ks, max(float(pvial("cv_min", Q, P)), 0.6 * V), V,
            "capturado" if cap[0] is not None or cap[1] is not None else "SCT 2018")


def _logw_flex(sn, zr, so, dpsi, mr):
    return zr * so + 9.36 * math.log10(sn + 1) - 0.20 + math.log10(dpsi / (4.2 - 1.5)) / (0.40 + 1094 / (sn + 1) ** 5.19) + 2.32 * math.log10(mr) - 8.07


def _logw_rig(D, zr, so, dpsi, pt, sc, cd, J, ec, k):
    return (zr * so + 7.35 * math.log10(D + 1) - 0.06 + math.log10(dpsi / (4.5 - 1.5)) / (1 + 1.624e7 / (D + 1) ** 8.46)
            + (4.22 - 0.32 * pt) * math.log10(sc * cd * (D ** 0.75 - 1.132) / (215.63 * J * (D ** 0.75 - 18.42 / (ec / k) ** 0.25))))


BIS_N, BIS_SN, BIS_D = 30, (0.5, 15.0), (3.0, 30.0)  # biseccion: mismas iteraciones e intervalo que en la hoja PAVIMENTO


def _bisec(f, lo, hi):
    for _ in range(BIS_N):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def pavimento(Q):
    """Estructura de pavimento por tipo de calle (avenida y local), cada una con sus ejes de diseno.
    Flexible / articulado: SN requerido (AASHTO 93) contra SN provisto; se engrosan base y subbase hasta cumplir.
    Concreto e hibrido: espesor de losa requerido con la ecuacion AASHTO 93 de pavimento rigido."""
    tipo = Q["pavimento"]
    rig = tipo in ("concreto", "hibrido")
    base0 = PAVIMENTOS[tipo]
    gi = (1 if Q.get("geocelda") == "base" else len(base0) - 1) if Q.get("geocelda") in ("base", "subbase") else None
    hg, fg, paso = float(pvial("geocelda_altura", Q)), float(Q["geocelda_factor"]), float(pvial("paso_capa", Q))
    mr = _r2(1500 * Q["cbr"])
    R = dict(sc=_r2(pvial("mr_concreto", Q) * 14.2233), ec=_r2(57000 * math.sqrt(_r2(pvial("fc_concreto", Q) * 14.2233))), k=float(pvial("k_subrasante", Q)),
             J=float(pvial("j_transferencia", Q)), cd=float(pvial("cd_drenaje", Q)), so=float(pvial("so_rigido", Q)), pt=float(pvial("pt", Q)),
             dpsi=_r2(pvial("po_rigido", Q) - pvial("pt", Q)))
    out = dict(tipo=tipo, rigido=rig, gi=gi, mr=mr, rig=R)
    for i, (cl, nom) in enumerate((("avenida", "AV. DE INGRESO"), ("local", "CALLE LOCAL"))):
        esal = float(Q["esal"][i])
        capas = [dict(nombre=c[0], esp=float(c[1]), a=float(c[2]), m=float(c[3]), hgeo=0.0, fgeo=1.0) for c in base0]
        d = dict(nombre=nom, esal=esal, capas=capas, rigido=rig, nota="")

        def sn_de():
            for j, c in enumerate(capas):
                c["hgeo"], c["fgeo"] = (min(hg, c["esp"]), fg) if j == gi else (0.0, 1.0)
                c["aporte"] = _r2(((c["esp"] - c["hgeo"]) * c["a"] * c["m"] + c["hgeo"] * c["a"] * c["m"] * c["fgeo"]) / 0.0254)
            return _r2(sum(c["aporte"] for c in capas))

        sn = sn_de()
        if rig:
            f = lambda D: _logw_rig(D, Q["confiabilidad_zr"], R["so"], R["dpsi"], R["pt"], R["sc"], R["cd"], R["J"], R["ec"], R["k"])
            d["d_req"] = _r2(_bisec(lambda D: f(D) - math.log10(esal), *BIS_D) * 2.54)  # cm
            capas[0]["esp"] = max(capas[0]["esp"], float(pvial("losa_min", Q)), math.ceil(d["d_req"] - 1e-9) / 100.0)
            sn_de()
            d["w18"] = 10 ** f(capas[0]["esp"] / 0.0254)
            d["ok"] = capas[0]["esp"] * 100 >= d["d_req"] - 1e-9
            d["sn"], d["sn_req"] = None, None
        else:
            f = lambda s: _logw_flex(s, Q["confiabilidad_zr"], Q["so"], Q["dpsi"], mr)
            d["sn_req"] = _r2(_bisec(lambda s: f(s) - math.log10(esal), *BIS_SN))
            for j, tope in ((1, float(pvial("base_max", Q))), (2, float(pvial("subbase_max", Q)))):  # se engrosa primero la base y despues la subbase
                while j < len(capas) and sn < d["sn_req"] - 1e-9 and capas[j]["esp"] + paso <= tope + 1e-9:
                    capas[j]["esp"] = round(capas[j]["esp"] + paso, 3); sn = sn_de()
            d["sn"], d["w18"], d["ok"] = sn, 10 ** f(sn), sn >= d["sn_req"] - 1e-9
            if not d["ok"]:
                d["nota"] = "no alcanza el SN requerido con los topes de base y subbase: mejorar la subrasante o cambiar el tipo de pavimento"
        d["esp"] = _r2(sum(c["esp"] for c in capas))
        out[cl] = d
    return out


def estaciones_20(L):
    return [float(s) for s in np.arange(0, L - 1e-6, 20.0)] + [float(L)]


def terracerias(vias, P, Q, pav=None):
    """UNICA funcion de terracerias: volumenes a subrasante por promedio de areas extremas a cada 20 m, con taludes.
    La caja del pavimento se cobra solo bajo el arroyo; bajo banquetas la terraceria llega al nivel de rasante.
    Incluye despalme, abundamiento, compactacion y el balance corte - terraplen. Escribe v["corte"], v["relleno"] y v["despalme"]
    y devuelve las filas por estacion, con el mismo redondeo que las formulas de la hoja TERRACERIAS."""
    pav = pav or pavimento(Q)
    t = float(Q["talud"] if Q.get("talud") is not None else P.get("talud", 1.5))
    dsp, fab, fco = float(pvial("despalme", Q, P)), float(pvial("abundamiento", Q, P)), float(pvial("compactacion", Q, P))
    filas, T = [], dict(corte=0.0, terraplen=0.0, despalme=0.0)
    for v in vias:
        pf = v.get("perfil") or []
        v["corte"] = v["relleno"] = v["despalme"] = 0.0
        if len(pf) < 2 or v["long"] <= 0:
            continue
        caja = pav["avenida" if v.get("tipo") == "C" else "local"]["esp"]
        sp = np.linspace(0, v["long"], len(pf))
        zt, zr = np.array([q[1] for q in pf]), np.array([q[2] for q in pf])
        R_, ar = _r2(v["R"]), _r2(min(v.get("arroyo", v["R"]), v["R"]))
        ant = None
        for s_ in estaciones_20(v["long"]):
            f = dict(via=v, s=s_, tn=_r2(np.interp(s_, sp, zt)), ras=_r2(np.interp(s_, sp, zr)), R=R_, arroyo=ar, caja=caja)
            f["sub"] = _r2(f["ras"] - caja)
            f["hb"] = _r2(f["ras"] - (f["tn"] - dsp))  # nivel de rasante sobre el terreno despalmado (bajo banquetas)
            f["hs"] = _r2(f["sub"] - (f["tn"] - dsp))  # subrasante sobre el terreno despalmado (bajo el arroyo)
            f["ac"] = _r2(ar * max(0.0, -f["hs"]) + (R_ - ar) * max(0.0, -f["hb"]) + t * max(0.0, -f["hb"]) ** 2)
            f["at"] = _r2(ar * max(0.0, f["hs"]) + (R_ - ar) * max(0.0, f["hb"]) + t * max(0.0, f["hb"]) ** 2)
            f["wd"] = _r2(R_ + 2 * t * abs(f["hb"]))
            f["d"] = 0.0 if ant is None else _r2(s_ - ant["s"])
            f["vc"] = 0.0 if ant is None else _r2((ant["ac"] + f["ac"]) / 2 * f["d"])
            f["vt"] = 0.0 if ant is None else _r2((ant["at"] + f["at"]) / 2 * f["d"])
            f["vd"] = 0.0 if ant is None else _r2((ant["wd"] + f["wd"]) / 2 * f["d"] * dsp)
            v["corte"] += f["vc"]; v["relleno"] += f["vt"]; v["despalme"] += f["vd"]
            filas.append(f); ant = f
        v["corte"], v["relleno"], v["despalme"] = _r2(v["corte"]), _r2(v["relleno"]), _r2(v["despalme"])
        T["corte"] += v["corte"]; T["terraplen"] += v["relleno"]; T["despalme"] += v["despalme"]
    T = {k: _r2(x) for k, x in T.items()}
    T["suelto"] = _r2(T["corte"] * fab)  # corte abundado para acarreo
    T["formado"] = _r2(T["corte"] * fco)  # terraplen compacto que se forma con el corte
    T["balance"] = _r2(T["formado"] - T["terraplen"])  # positivo sobra, negativo falta
    T["prestamo"] = _r2(max(0.0, -T["balance"]) / fco)  # medido en banco
    T["sobrante"] = _r2(max(0.0, T["balance"]) / fco * fab)  # suelto, a tiro
    T["despalme_suelto"] = _r2(T["despalme"] * fab)
    return dict(filas=filas, tot=T, talud=t, despalme=dsp, abundamiento=fab, compactacion=fco, pav=pav)


def transiciones(vias, P, Q=None):
    """Verificacion declarada de los quiebres de pendiente en los cruces (la rasante de cada tramo no lleva curva en sus extremos):
    entre dos tramos que continuan la misma calle, y donde una calle local desemboca en la avenida (contra el bombeo de la avenida).
    Para cada quiebre mayor a la tolerancia da la curva vertical que hace falta (L = K x A) y si cabe antes de la curva del tramo."""
    bombeo = float((Q or {}).get("bombeo", DEF["bombeo"]))
    tol, mes = float(pvial("quiebre_tol", Q, P)), float(pvial("meseta_largo", Q, P))
    ext = {}
    for i, v in enumerate(vias):
        pf = v.get("perfil") or []
        if len(pf) < 2 or v["long"] < 5:
            continue
        L = v["long"]
        sp = np.linspace(0, L, len(pf)); zr = np.array([q[2] for q in pf])
        dd = min(10.0, L / 2)
        cv = v.get("cv")
        for fin in (False, True):
            c0 = v["geom"].coords[-1 if fin else 0]
            c1 = v["geom"].interpolate(L - min(8.0, L) if fin else min(8.0, L)).coords[0]
            u = np.array(c1[:2]) - np.array(c0[:2]); u = u / (np.linalg.norm(u) + 1e-12)
            g = 100 * ((np.interp(L - dd, sp, zr) - zr[-1]) if fin else (np.interp(dd, sp, zr) - zr[0])) / dd  # pendiente saliendo del cruce (%)
            libre = L / 2 if not cv else ((L - cv["s"] - cv["L"] / 2) if fin else (cv["s"] - cv["L"] / 2))  # tangente libre desde el cruce
            ext.setdefault(nk(c0), []).append(dict(i=i, u=u, g=float(g), libre=float(max(0.0, libre)), av=v.get("tipo") == "C"))
    out = []
    for k, lst in ext.items():
        usados = set()
        pares = sorted(((float(a["u"] @ b["u"]), x, y) for x, a in enumerate(lst) for y, b in enumerate(lst) if y > x), key=lambda q: q[0])
        for cs, x, y in pares:  # tramos opuestos en el nodo: la calle continua
            if cs > -0.9 or x in usados or y in usados:
                continue
            usados |= {x, y}
            a, b = lst[x], lst[y]
            A = abs(a["g"] + b["g"])
            kc, ks, lmin, V, _f = kv_vial(P, a["av"] or b["av"], Q)
            tipo = "cresta" if a["g"] + b["g"] < 0 else "columpio"
            Lr = max(lmin, (kc if tipo == "cresta" else ks) * A) if A > tol else 0.0
            out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=vias[a["i"]]["id"], b=vias[b["i"]]["id"], caso="continua", A=A, tipo=tipo, L=Lr,
                            libre=2 * min(a["libre"], b["libre"]), ok=Lr <= 2 * min(a["libre"], b["libre"]) + 1e-6))
        if any(q["av"] for q in lst):
            sec = max(vias[q["i"]]["R"] for q in lst if q["av"]) / 2
            for x, a in enumerate(lst):
                if x in usados or a["av"]:
                    continue  # calle local que llega a la avenida: sale de la seccion de la avenida, que cae con el bombeo hacia la guarnicion
                A = abs(a["g"] + bombeo)
                kc, ks, lmin, V, _f = kv_vial(P, False, Q)
                tipo = "cresta" if a["g"] < -bombeo else "columpio"
                Lr = max(lmin, (kc if tipo == "cresta" else ks) * A) if A > tol else 0.0
                libre = max(0.0, a["libre"] - sec - mes)
                out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=vias[a["i"]]["id"], b="avenida", caso="desemboca", A=A, tipo=tipo, L=Lr, libre=libre,
                                ok=Lr <= libre + 1e-6))
    return out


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


def plano_ras(E, ent, base, nodos, Q=None):
    Q = Q or DEF
    TE = terracerias(E["vias"], E["P"], Q)  # misma funcion que el Excel y la memoria: corte y terraplen a subrasante
    TR = transiciones(E["vias"], E["P"], Q)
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
        pl.texto("%s  %s  (%s)   L = %.2f m   pendiente max. rasante %.2f %%   a subrasante: corte %.0f m3   terraplen %.0f m3" % (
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
            pl.texto("CV en %s  L = %.1f m  K = %.1f  (%.1f %% a %.1f %%)%s" % (cv["tipo"], cv["L"], cv["K"], cv["g1"], cv["g2"], "" if cv["K"] >= cv.get("K_min", 0) - 1e-6 else "  ALERTA: K MENOR AL MINIMO DE %.1f" % cv["K_min"]),
                     x0 + cv["s"], yb + (cv["z"] - z0) * ev + 10.5, 1.5, "RAS-CURVA-VERTICAL")
        est = np.arange(0, Lg + 0.01, 20.0)
        for s_a, s_b in zip(est[:-1], est[1:]):  # pendiente de la rasante propuesta en cada tramo de 20 m
            za, zb = float(np.interp(s_a, sp, zr)), float(np.interp(s_b, sp, zr))
            pl.texto("%+.1f%%" % (100 * (zb - za) / (s_b - s_a)), x0 + (s_a + s_b) / 2, yb + (max(za, zb) - z0) * ev + 2.5, 1.2, "RAS-PENDIENTE")
        pl.linea([(x0 + s_, yb + (z - z0) * ev) for s_, z in zip(sp, zt)], "RAS-TERRENO")
        pl.linea([(x0 + s_, yb + (z - z0) * ev) for s_, z in zip(sp, zr)], "RAS-RASANTE")
        y = yb - 40
    J = E.get("jerarq") or {}
    pmn = float(E["P"].get("pend_min", 0.5))
    filas = [["CUADRO DE RASANTES PROPUESTAS Y TERRACERIAS (volumenes a subrasante, con taludes %.1f:1 y caja de pavimento solo bajo el arroyo)" % TE["talud"]],
             ["TRAMO", "CALLE", "LONG. (m)", "COTA INICIO", "COTA FIN", "PEND. MAX (%)", "PERMITIDA (%)", "PEND. MIN (%)", "CORTE MAX (m)", "TERRAPLEN MAX (m)", "ESTATUS", "CORTE (m3)", "TERRAPLEN (m3)", "CURVA VERTICAL"]]
    mal = 0
    for v in E["vias"]:
        pm = float(J.get(v["jer"], {}).get("pend", 10.0))
        ok = v.get("ras_max", 0.0) <= pm + 0.05
        mal += not ok
        cv = v.get("cv")
        kmal = bool(cv) and cv["K"] < cv.get("K_min", 0) - 1e-6
        plana = v["long"] > 10 and v.get("ras_min", pmn) < pmn - 0.005
        filas.append([v["id"], v.get("calle", ""), float(v["long"]), float(v["perfil"][0][2]), float(v["perfil"][-1][2]), float(v.get("ras_max", 0.0)), pm, float(v.get("ras_min", 0.0)),
                      float(v.get("h_corte", 0.0)), float(v.get("h_relleno", 0.0)), "REVISAR" if not ok or kmal else ("PEND. MINIMA" if plana else "CUMPLE"), float(v.get("corte", 0.0)), float(v.get("relleno", 0.0)),
                      ("%s L=%.0f K=%.1f (min %.0f)%s" % (cv["tipo"], cv["L"], cv["K"], cv.get("K_min", 0), " ALERTA" if kmal else "")) if cv else "tangente unica"])
    T_ = TE["tot"]
    filas.append(["TOTAL", "", float(sum(v["long"] for v in E["vias"])), "", "", "", "", "", "", "", "", float(T_["corte"]), float(T_["terraplen"]), ""])
    yq = pl.tabla(E["site"].bounds[0], E["site"].bounds[1] - 60, filas, [16, 30, 20, 24, 24, 23, 23, 23, 24, 31, 26, 26, 28, 64], "CUADRO", hf=5.5, ht=2.2)
    bal = [["BALANCE DE TERRACERIAS (misma cuenta que la hoja TERRACERIAS de la memoria)"], ["CONCEPTO", "VOLUMEN (m3)", "CRITERIO"],
           ["Despalme", float(T_["despalme"]), "espesor de %.2f m en el ancho de la terraceria (supuesto)" % TE["despalme"]],
           ["Corte a subrasante (medido en banco)", float(T_["corte"]), "promedio de areas extremas a cada 20 m"],
           ["Terraplen a subrasante (compacto)", float(T_["terraplen"]), "promedio de areas extremas a cada 20 m"],
           ["Terraplen que se forma con el corte", float(T_["formado"]), "factor de compactacion %.2f (supuesto)" % TE["compactacion"]],
           ["Balance: sobra (+) o falta (-), compacto", float(T_["balance"]), "terraplen formado menos terraplen requerido"],
           ["Material de prestamo de banco", float(T_["prestamo"]), "medido en banco"],
           ["Sobrante a tiro (suelto)", float(T_["sobrante"]), "factor de abundamiento %.2f (supuesto)" % TE["abundamiento"]]]
    yq = pl.tabla(E["site"].bounds[0], yq - 12, bal, [110, 40, 130], "CUADRO", hf=5.5, ht=2.2)
    trq = [q for q in TR if q["L"] > 0]
    kl, kav = kv_vial(E["P"], False, Q), kv_vial(E["P"], True, Q)
    tf_ = [["VERIFICACION DE TRANSICIONES EN CRUCES (quiebres de pendiente mayores a %.1f %%; curva vertical o meseta por proyectar en el ejecutivo)" % pvial("quiebre_tol", Q, E["P"])],
           ["TRAMO", "CONTRA", "CASO", "QUIEBRE A (%)", "TRANSICION REQUERIDA", "TANGENTE LIBRE (m)", "ESTATUS"]]
    for q in trq:
        tf_.append([q["a"], q["b"], "la calle continua" if q["caso"] == "continua" else "desemboca en la avenida (bombeo, meseta de %.0f m)" % pvial("meseta_largo", Q, E["P"]),
                    float(q["A"]), "curva en %s L = %.0f m" % (q["tipo"], q["L"]), float(q["libre"]), "CABE" if q["ok"] else "NO CABE: REVISAR"])
    if not trq:
        tf_.append(["-", "-", "sin quiebres mayores a la tolerancia", "", "", "", "CUMPLE"])
    yq = pl.tabla(E["site"].bounds[0], yq - 12, tf_, [18, 22, 92, 26, 56, 34, 36], "CUADRO", hf=5.5, ht=2.2)
    pl.notas(E["site"].bounds[0], yq - 12, "NOTAS DE RASANTES", [
        "1. Cada tramo lleva una o dos pendientes, sin bordos ni columpios, con pendiente minima de %.1f %% para que el agua escurra; donde el desnivel entre cruces no alcanza se marca PEND. MINIMA." % pmn,
        "2. Curvas verticales: K minimo %.0f en cresta y %.0f en columpio en calles locales (%.0f km/h), %.0f y %.0f en la avenida (%.0f km/h); longitud minima %.0f m. Fuente: %s" % (
            kl[0], kl[1], kl[3], kav[0], kav[1], kav[3], kl[2], "tablas III.9 y III.11 del Manual de Proyecto Geometrico de Carreteras, SCT 2018." if kl[4] == "SCT 2018" else "valores capturados por el usuario."),
        "3. Las velocidades de proyecto por tipo de calle son un supuesto editable (vel_local, vel_avenida)."], h=2.0)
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
def calc_re(E, Q, nodos, segs, ady):
    """Todo corre por vialidad. Los lotes se agrupan por calle y cadenamiento; cada grupo tiene su transformador en la banqueta
    de esa misma calle (en el lindero entre dos lotes) y sus circuitos de baja tension salen por los dos paramentos."""
    V = E["vias"]
    tot = sum(s["viv"] for s in segs)
    cap = Q["kva_trafo"] * Q["carga_trafo"] / Q["kva_viv"]
    fr = E["P"]["lote"]["frente"]
    info = []
    for i, l in enumerate(E["lotes"]):
        iv = segs[l["seg"]]["via"]
        g = V[iv]["geom"]
        c = l["geom"].centroid
        s_ = g.project(c)
        a, b = g.interpolate(max(s_ - 0.5, 0)), g.interpolate(min(s_ + 0.5, g.length))
        sd = 1 if (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) > 0 else -1
        info.append(dict(i=i, iv=iv, s=s_, sd=sd, calle=V[iv].get("calle", V[iv]["id"]), cad=cad_de(V[iv], s_)))
    por = {}
    for d in info:
        por.setdefault(d["calle"], []).append(d)
    verde = unary_union(E["acd"] + E["islas"]) if (E["acd"] or E["islas"]) else Polygon()
    tr, bt, reg, de = [], [], [], {}
    ULi = unary_union([l["geom"] for l in E["lotes"]] + E["cb"] + E["cc"]).buffer(-0.4)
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
            # el transformador va en la banqueta, en el lindero entre dos lotes (medio frente adelante del lote central)
            st = min(max(med["s"] + fr / 2, 1.0), g.length - 1.0)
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
                s0, s1 = max(min(x["s"] for x in dd) - fr / 2, 0.0), min(max(x["s"] for x in dd) + fr / 2, gg.length)
                if iv == med["iv"]:
                    s0, s1 = min(s0, st), max(s1, st)  # el circuito llega hasta el transformador o su cruce
                if s1 - s0 < 2:
                    continue
                for off in (0.8, 1.5, 2.2, 3.0):  # siempre dentro de la banqueta o el arroyo: nunca sobre un lote
                    ln = lado(substring(gg, s0, s1), sd * (vv["R"] / 2 - off))
                    if not ln.intersects(ULi):
                        break
                n = max(1, int(round(ln.length / (4 * fr))))
                reg += [ln.interpolate((k + 0.5) / n, normalized=True).coords[0] for k in range(n)]
                # dos ramales desde el transformador: uno hacia cada lado; rige el mas largo, con carga repartida
                cads = [x["cad"] for x in dd]
                n_ad, n_at = sum(1 for c_ in cads if c_ >= cadt), sum(1 for c_ in cads if c_ < cadt)
                L_ad, L_at = max([c_ - cadt for c_ in cads if c_ >= cadt] or [0]), max([cadt - c_ for c_ in cads if c_ < cadt] or [0])
                cruce = (vv["R"] - 1.6) if sd != med["sd"] else 0.0
                peor = max(((n_ad, L_ad), (n_at, L_at)), key=lambda t: t[0] * t[1])
                amp = peor[0] * Q["kva_viv"] * 1000 / 240.0
                amp_tot = (n_ad + n_at) * Q["kva_viv"] * 1000 / 240.0
                # el cruce de calle lleva la corriente de los dos ramales: se pondera en la longitud equivalente
                leq = cruce * (amp_tot / amp if amp > 0 else 1.0) + peor[1] / 2 + fr / 2
                imax = amp_tot if cruce > 0 else amp
                capc = lambda c: c[2] if len(c) > 2 else 1e9
                cal = next((c for c in Q["cables_bt"] if 100 * 2 * amp * c[1] * leq / 1000 / 240 <= Q["dv_max"] and imax <= capc(c)), Q["cables_bt"][-1])
                bt.append(dict(tr=jt, geom=ln, lotes=len(dd), nram=peor[0], leq=leq, amp=amp, imax=imax, cap=capc(cal), cable=cal[0], r=cal[1], calle=calle, dv=100 * 2 * amp * cal[1] * leq / 1000 / 240))
    nom = E["P"]["lote"]["frente"] * E["P"]["lote"]["fondo"]
    for g in E["cb"]:  # el comercio lleva sus propios transformadores, en su frente de calle
        eq = round(g.area / nom, 1)
        m = max(1, math.ceil(eq / cap))
        cand = [q for q in g.exterior.coords if E["vial"].distance(Point(q)) < 1.5] or [g.representative_point().coords[0]]
        for j in range(m):
            p = cand[(j * max(1, len(cand) // m)) % len(cand)]
            tr.append(dict(xy=p, viv=eq / m, verde=False, com=True, nodo=cerca(nodos, p), calle="", cad=0.0))
    for g in E["cc"]:
        min(tr, key=lambda t: math.dist(t["xy"], g.centroid.coords[0]))["viv"] += 1.0
    acc = cerca(nodos, E["acceso"])
    dist, padre = arbol(nodos, segs, ady, acc)
    mt = set()
    for t in tr:
        k = t["nodo"]
        while padre.get(k):
            u, i = padre[k]
            mt.add(i); k = u
    lum, cir, lum_calle = [], [], {}
    for v in V:  # alumbrado: todas las calles, del inicio al final
        g = v["geom"]
        if g.length < 5:
            continue
        n = max(2 if g.length > 20 else 1, int(math.ceil(g.length / Q["sep_lum"])) + 1)
        lados = {}
        for j in range(n):
            s_ = j * g.length / max(n - 1, 1) if n > 1 else g.length / 2
            sd = 1 if (j % 2 == 0 or v["tipo"] != "C") else -1
            if sd not in lados:
                lados[sd] = lado(g, sd * (v["arroyo"] / 2 + 0.4))
            lum.append(lados[sd].interpolate(min(max(s_ / g.length, 0.02), 0.98), normalized=True).coords[0])
            lum_calle[v.get("calle", v["id"])] = lum_calle.get(v.get("calle", v["id"]), 0) + 1
        cir += list(lados.values())
    for c in E["finales"]:
        lum.append((c[0], c[1] + 0.01))
    if E["finales"]:
        lum_calle["Remates de retorno"] = len(E["finales"])
    return dict(tr=tr, mt=sorted(mt), lum=lum, lum_calle=lum_calle, cir=cir, acc=acc, total=tot, bt=bt, reg=reg, de=de)


def _trafos(pl, E, Q, nodos, R, capa="RE-TRANSFORMADOR"):
    filas = [["CUADRO DE TRANSFORMADORES"], ["TRANSF.", "VIVIENDAS", "DEMANDA (kVA)", "CAPACIDAD (kVA)", "CARGA (%)", "UBICACION"]]
    for j, t in enumerate(R["tr"]):
        x, y = t["xy"]
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y - 1.5), (x + 1.5, y + 1.5), (x - 1.5, y + 1.5)], capa, True)
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y + 1.5)], capa)
        pl.texto("T-%02d  %d kVA" % (j + 1, Q["kva_trafo"]), x, y + 3.4, 1.6, capa)
        dem = t["viv"] * Q["kva_viv"]
        filas.append(["T-%02d" % (j + 1), float(t["viv"]), float(dem), float(Q["kva_trafo"]), float(100 * dem / Q["kva_trafo"]),
                      "banqueta junto a area verde" if t["verde"] else ("frente de lote comercial" if t.get("com") else "banqueta, lindero entre dos lotes")])
    return filas


def planos_re(E, ent, base, Q, nodos, segs, R):
    x0 = E["site"].bounds[2] + 30
    # --- media tension
    pl = Plano("MT-01", "RED DE MEDIA TENSION Y TRANSFORMADORES", E, ent)
    for n, c in (("RE-MEDIA-TENSION", 1), ("RE-TRANSFORMADOR", 6), ("RE-REGISTRO-MT", 4), ("RE-ACOMETIDA", 1), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    lmt, regmt = 0.0, set()
    for i in R["mt"]:
        g = lado(segs[i]["geom"], -2.5)
        pl.linea(g.coords, "RE-MEDIA-TENSION"); lmt += segs[i].get("long", g.length)  # misma longitud que la memoria: por el eje del tramo
        for q in (g.interpolate(0.0), g.interpolate(1.0, normalized=True)):
            regmt.add((round(q.x), round(q.y)))  # un registro por punto, aunque lo compartan dos tramos
            pl.linea([(q.x - 0.8, q.y - 0.8), (q.x + 0.8, q.y - 0.8), (q.x + 0.8, q.y + 0.8), (q.x - 0.8, q.y + 0.8)], "RE-REGISTRO-MT", True)
    filas = _trafos(pl, E, Q, nodos, R)
    for t in R["tr"]:
        gq = min((segs[i]["geom"] for _, i in [(0, i) for i in range(len(segs))] if segs[i]["via"] >= 0), key=lambda g_: g_.distance(Point(t["xy"])))
        pq = gq.interpolate(gq.project(Point(t["xy"])))
        pl.linea([t["xy"], (pq.x, pq.y)], "RE-MEDIA-TENSION")  # derivacion perpendicular desde el eje de la calle
    xa, ya = nodos[R["acc"]]["xy"]
    pl.texto("ACOMETIDA EN MEDIA TENSION (punto de conexion por confirmar con CFE)", xa, ya - 6, 1.8, "RE-ACOMETIDA")
    y = pl.tabla(x0, E["site"].bounds[3], filas, [24, 30, 38, 40, 30, 60], "CUADRO", hf=5.5, ht=2.3)
    pl.tabla(x0, y - 12, [["RESUMEN DE MEDIA TENSION"], ["CONCEPTO", "VALOR"], ["Demanda total (kVA)", float(R["total"] * Q["kva_viv"])], ["Transformadores de %d kVA" % Q["kva_trafo"], len(R["tr"])],
                          ["Linea subterranea de media tension (m)", float(lmt)], ["Registros de media tension", len(regmt)]], [110, 45], "CUADRO")
    pl.notas(x0, y - 75, "NOTAS (a cotejar con la factibilidad de CFE)", [
        "1. Media tension subterranea 200 A, 23 kV: conductor de aluminio XLP calibre 1/0 para 25 kV (NRF-024) en tubo PAD RD-19 de 51 mm.",
        "2. Neutro: cable de acero recubierto de cobre (ACS) No. 9, 7 alambres, norma CFE E0000-33, enterrado en la zanja.",
        "3. Transformador tipo pedestal monofasico, operacion en anillo, clase 25 kV, frente muerto, boquillas tipo pozo de 200 A con indicador de falla (CFE K0000-04),",
        "   sobre base con registro de media tension tipo 3 en banqueta (CFE-BTMRMTB3).",
        "4. Registros de media tension en banqueta tipo 3 (1.16 x 1.16 x 0.90 m) y tipo 4 (1.50 x 1.50 x 1.50 m).",
        "5. Sistema de tierras con varillas Copperweld de 16 x 3000 mm; resistencia maxima de 10 ohms en estiaje y 5 ohms en lluvias.",
        "6. La red es radial por la avenida con derivaciones a cada cerrada; el cierre en anillo requiere un segundo punto de alimentacion de CFE."])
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
    RG = np.array(R["reg"]) if R["reg"] else np.zeros((0, 2))
    UL_ = unary_union([l["geom"] for l in E["lotes"]]).buffer(-0.4)
    cruzan = 0
    for l in E["lotes"]:
        if len(RG):
            fq = segs[l["seg"]]["geom"].interpolate(segs[l["seg"]]["geom"].project(l["geom"].centroid))
            f_ = l["geom"].exterior.interpolate(l["geom"].exterior.project(fq))  # punto del frente del lote
            orden = np.argsort(np.linalg.norm(RG - np.array([f_.x, f_.y]), axis=1))[:6]
            q = next((RG[k] for k in orden if not LineString([tuple(RG[k]), (f_.x, f_.y)]).intersects(UL_)), None)
            if q is None:
                q = RG[orden[0]]; cruzan += 1
            pl.linea([tuple(q), (f_.x, f_.y)], "RE-ACOMETIDA-BT")
    # comprobacion: ningun circuito ni liga de baja tension pasa por propiedad privada
    cruzan += sum(1 for b in R["bt"] if b["geom"].intersects(UL_))
    cir = [b for b in R["bt"] if not b.get("liga")]
    fc = [["CIRCUITOS DE BAJA TENSION 240/120 V"], ["CIRC.", "TRANSF.", "CALLE", "LOTES", "LONG. EQUIV. (m)", "CORRIENTE (A)", "CONDUCTOR", "CAIDA (%)", "ESTATUS"]]
    for i, b in enumerate(cir):
        fc.append(["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"][:16], int(b["lotes"]), float(b["leq"]), float(b["amp"]), b["cable"], float(b["dv"]), "CUMPLE" if b["dv"] <= Q["dv_max"] and b.get("imax", 0) <= b.get("cap", 1e9) else "REVISAR"])
    fb = [["RESUMEN DE BAJA TENSION"], ["CONCEPTO", "VALOR"], ["Circuitos de baja tension (m)", float(lbt)], ["Caida de tension maxima (%)", float(max([b["dv"] for b in cir] or [0]))],
          ["Circuitos que rebasan %.1f %%" % Q["dv_max"], sum(1 for b in cir if b["dv"] > Q["dv_max"])], ["Registros de baja tension (cajas)", len(R["reg"])],
          ["Acometidas a lote", len(E["lotes"])], ["Lotes por registro (promedio)", float(len(E["lotes"]) / max(len(R["reg"]), 1))]]
    y = pl.tabla(x0, E["site"].bounds[3], fb, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con la factibilidad de CFE)", [
        "1. Baja tension subterranea 240/120 V en tubo PAD RD-19 de 51 o 76 mm (normas CFE S1A a S4B segun el numero de ductos).",
        "2. Registros de baja tension tipo 1 (0.50 x 0.80 x 0.65 m, CFE-TN-RBTB-1) y tipo 2 (0.66 x 1.00 x 0.65 m, CFE-TN-RBTB-2) en banqueta, en el lindero entre dos lotes.",
        "3. Preparacion para acometida a cada lote con tubo de polietileno de alta densidad de 38 mm (1 1/2 pulg).",
        "4. Banco de ductos con cinta de advertencia a 300 mm y relleno compactado al 90 % (95 % bajo arroyo)."])
    pl.tabla(x0, y - 6, fc, [18, 20, 34, 16, 32, 30, 40, 22, 24], "CUADRO", hf=4.6, ht=2.0)
    pl.guardar(base + "_BT-01_baja_tension")
    # --- alumbrado
    pl = Plano("AL-01", "ALUMBRADO PUBLICO", E, ent)
    for n, c in (("AL-LUMINARIA", 2), ("AL-CIRCUITO", 30), ("RE-TRANSFORMADOR", 6), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    lal = 0.0
    for g in R["cir"]:
        pl.linea(g.coords, "AL-CIRCUITO"); lal += g.length
    for i, (x, y) in enumerate(R["lum"]):
        pl.circ(x, y, 0.9, "AL-LUMINARIA"); pl.linea([(x - 0.9, y), (x + 0.9, y)], "AL-LUMINARIA"); pl.linea([(x, y - 0.9), (x, y + 0.9)], "AL-LUMINARIA")
    nl = len(R["lum"])
    fa = [["RESUMEN DE ALUMBRADO PUBLICO"], ["CONCEPTO", "VALOR"], ["Luminarias LED de %d W en poste" % Q["w_lum"], nl], ["Separacion maxima (m)", float(Q["sep_lum"])],
          ["Circuitos de alumbrado (m)", float(lal)], ["Carga de alumbrado (kW)", float(nl * Q["w_lum"] / 1000)]]
    per = R.get("lum_calle", {})  # el desglose por calle sale del mismo conteo que el total
    y = pl.tabla(x0, E["site"].bounds[3], fa, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el municipio)", [
        "1. Luminaria LED de 60 W, 220 V, en brazo metalico de 1.50 m sobre poste metalico conico circular de 7 m, con dado de concreto de 40 x 40 x 80 cm.",
        "2. Linea de alumbrado subterranea con conductor de aluminio XLP 2F+1N en tubo PAD RD-19; registros de alumbrado de 40 x 40 x 60 cm con tapa galvanizada.",
        "3. Control y medicion en murete: base para medidor, interruptor termomagnetico, contactor y fotocelda en gabinete NEMA 3R.",
        "4. Los postes van en el lindero entre dos lotes, nunca frente a un lote."]) + 6
    pl.tabla(x0, y - 12, [["LUMINARIAS POR CALLE"], ["CALLE", "LUMINARIAS"]] + [[k, int(n)] for k, n in per.items()], [80, 40], "CUADRO", hf=5.5, ht=2.3)
    pl.guardar(base + "_AL-01_alumbrado")
    return dict(trafos=len(R["tr"]), lum=nl, mt=lmt, bt=lbt, registros=len(R["reg"]), cruzan_lotes=int(cruzan), dv_max=max([b["dv"] for b in cir] or [0]), dv_fuera=sum(1 for b in cir if b["dv"] > Q["dv_max"]), en_banqueta=sum(1 for t in R["tr"] if not t["verde"] and not t.get("com")))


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
    pav = pavimento(Q)  # una estructura por tipo de calle, cada una con sus ejes de diseno
    P = E["P"]
    kh, kv = 6.0, 30.0  # escala horizontal y vertical del croquis (vertical exagerada 5 veces)
    xi, yi = E["site"].bounds[2] + 30, E["site"].bounds[3]
    pl.texto("SECCIONES TIPO  (escala vertical exagerada 5 veces)", xi, yi + 20, 4.0, "PAV-TEXTO", "ML")
    col_w = 0.0
    for ic, (cl, nom, V) in enumerate((("avenida", "AV. DE INGRESO (%s)" % P["colectora"]["jerarquia"], P["colectora"]), ("local", "CALLE LOCAL (%s)" % P["local"]["jerarquia"], P["local"]))):
        capas = [(c["nombre"], c["esp"], c["hgeo"]) for c in pav[cl]["capas"]]
        esp = pav[cl]["esp"]
        x0, y = xi + col_w + Q["talud"] * 1.6 * kh + 40, yi  # la avenida en una columna y la calle local en la siguiente
        col_w += (V["arroyo"] + 2 * V["banqueta"] + 2 * Q["talud"] * 1.6) * kh + 260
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
            for i, (cn, ce, hg_) in enumerate(capas):  # capas paralelas a la superficie
                ac += ce
                pl.linea([(px, py - ac * kv) for px, py in pts], "PAV-CAPA")
                ym = sup(ar * 0.8) - (ac - ce / 2) * kv
                pl.linea([(xa + ar * 0.8 * kh, ym), (xa + (ar + bq + 6) * kh, ym)], "PAV-COTA")
                pl.texto("%s, %d cm" % (cn, round(ce * 100)), xa + (ar + bq + 6.5) * kh, ym, 1.9, "PAV-TEXTO", "ML")
                if hg_ > 0:  # geocelda: solo la altura de la celda, asentada en el fondo de la capa sobre el geotextil; arriba queda el resto de la capa
                    pl.linea([(px, py - (ac - hg_) * kv) for px, py in pts], "PAV-GEOCELDA")
                    for xx in np.arange(0.15, ar, 0.30):
                        pl.linea([(xa + xx * kh, sup(xx) - (ac - hg_) * kv), (xa + xx * kh, sup(xx) - ac * kv + 0.3)], "PAV-GEOCELDA")
                    pl.texto("Geocelda de %d cm de altura en el fondo de la capa, sobre geotextil" % round(hg_ * 100), xa + (ar + bq + 6.5) * kh, ym - 3.2, 1.7, "PAV-GEOCELDA", "ML")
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
    rig = pav["rigido"]
    f = [["PAVIMENTO POR TIPO DE CALLE (%s) - AASHTO 93 %s" % (Q["pavimento"], "RIGIDO" if rig else "FLEXIBLE")],
         ["CONCEPTO", "AV. DE INGRESO", "CALLE LOCAL"]]
    A_, L_ = pav["avenida"], pav["local"]
    for i in range(len(A_["capas"])):
        f.append([A_["capas"][i]["nombre"] + " (cm)", float(A_["capas"][i]["esp"] * 100), float(L_["capas"][i]["esp"] * 100)])
    f.append(["Espesor total sobre subrasante (cm)", float(A_["esp"] * 100), float(L_["esp"] * 100)])
    f.append(["Ejes equivalentes de diseno W18", format(A_["esal"], ",.0f"), format(L_["esal"], ",.0f")])
    if rig:
        f.append(["Espesor de losa requerido (cm)", float(A_["d_req"]), float(L_["d_req"])])
        f.append(["Espesor de losa provisto (cm)", float(A_["capas"][0]["esp"] * 100), float(L_["capas"][0]["esp"] * 100)])
    else:
        f.append(["Numero estructural SN requerido", float(A_["sn_req"]), float(L_["sn_req"])])
        f.append(["Numero estructural SN provisto", float(A_["sn"]), float(L_["sn"])])
    f.append(["Ejes equivalentes que resiste W18", format(A_["w18"], ",.0f"), format(L_["w18"], ",.0f")])
    f.append(["Estatus", "CUMPLE" if A_["ok"] else "REVISAR", "CUMPLE" if L_["ok"] else "REVISAR"])
    xt = xi + col_w
    yy = pl.tabla(xt, E["site"].bounds[3], f, [130, 40, 40], "CUADRO")
    notas = [["Espesores de anteproyecto: se confirman con el estudio de mecanica de suelos (CBR de la subrasante de %.0f %% supuesto) y el transito de diseno." % Q["cbr"]],
             ["Cada tipo de calle se dimensiona con sus ejes equivalentes; el calculo esta en la hoja PAVIMENTO de la memoria."]]
    if rig:
        notas.append(["Losa por la ecuacion AASHTO 93 de pavimento rigido: MR = %.0f kg/cm2, k = %.0f pci, J = %.1f, Cd = %.1f (supuestos por confirmar)." % (
            pvial("mr_concreto", Q), pvial("k_subrasante", Q), pvial("j_transferencia", Q), pvial("cd_drenaje", Q))])
        if Q["pavimento"] == "hibrido":
            notas[-1].append("Hibrido: las huellas de concreto toman la rodada y se revisan como losa; el empedrado entre huellas no se cuenta como estructura.")
    else:
        notas.append(["SN requerido por la ecuacion AASHTO 93 de pavimento flexible; base y subbase se engrosan de %d en %d cm hasta cumplir." % (round(pvial("paso_capa", Q) * 100), round(pvial("paso_capa", Q) * 100))])
        if Q["pavimento"] == "empedrado":
            notas[-1].append("Empedrado: coeficiente a = %.2f, valor conservador de anteproyecto (AASHTO 93 no lo tabula); confirmar con mecanica de suelos." % A_["capas"][0]["a"])
        elif Q["pavimento"] == "adoquin":
            notas[-1].append("Adoquin: coeficiente a = %.2f para adoquin y cama de arena, supuesto por validar con el fabricante y mecanica de suelos." % A_["capas"][0]["a"])
    if pav["gi"] is not None:
        notas.append(["Geocelda de %d cm de altura en el fondo de la capa de %s, sobre geotextil separador%s." % (
            round(A_["capas"][pav["gi"]]["hgeo"] * 100), Q["geocelda"],
            "; no se cuenta en el calculo de la losa" if rig else "; el factor de mejora de %.2f se aplica solo a esa altura, no a toda la capa" % Q["geocelda_factor"])])
    notas += [["Bombeo de %.1f %% del eje hacia las guarniciones. Taludes %.1f:1; con alturas mayores de 3 m se requiere muro o estudio de estabilidad." % (Q["bombeo"], Q["talud"])],
              ["El nivel de rasante es el del pavimento terminado en el eje; la subrasante queda abajo el espesor total de la estructura de cada calle."],
              ["La caja del pavimento se excava solo bajo el arroyo; bajo las banquetas la terraceria llega al nivel de rasante."]]
    notas = [("%d. " % (i + 1) if j == 0 else "   ") + t for i, g in enumerate(notas) for j, t in enumerate(g)]
    pl.notas(xt, yy - 14, "NOTAS", notas)
    pl.guardar(base + "_PAV-01_secciones_y_pavimento")
    res = lambda d: dict(espesor=d["esp"], esal=d["esal"], sn_requerido=d["sn_req"], sn=d["sn"], losa_requerida_cm=d.get("d_req"), w18=d["w18"], cumple=bool(d["ok"]), capas_cm=[round(c["esp"] * 100, 1) for c in d["capas"]])
    T = terracerias(E["vias"], P, Q, pav)["tot"]
    return dict(tipo=Q["pavimento"], metodo="AASHTO 93 rigido" if rig else "AASHTO 93 flexible", espesor=A_["esp"], sn=A_["sn"], avenida=res(A_), local=res(L_), terracerias=T)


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
    # --- electrico
    we = wb.create_sheet("ELECTRICO")
    hoja(we, "CUADRO DE CARGAS POR TRANSFORMADOR, BAJA TENSION Y ALUMBRADO", ["Transformador", "Viviendas", "Demanda (kVA)", "Capacidad (kVA)", "Carga (%)", "Ubicacion", "Estatus"], [22, 12, 14, 14, 12, 26, 12])
    for j, t in enumerate(R["tr"]):
        k = 5 + j
        fila(we, k, ["T-%02d" % (j + 1), round(t["viv"], 2), "=ROUND(B%d*PARAMETROS!$B$17,2)" % k, "=PARAMETROS!$B$18", "=ROUND(C%d/D%d*100,2)" % (k, k),
                     "area verde" if t["verde"] else ("lote comercial" if t.get("com") else "banqueta, entre dos lotes"), '=IF(E%d<=PARAMETROS!$B$19*100,"CUMPLE","REVISAR")' % k])
    ue = 4 + len(R["tr"])
    fila(we, ue + 1, ["TOTAL", "=ROUND(SUM(B5:B%d),2)" % ue, "=ROUND(SUM(C5:C%d),2)" % ue, "=ROUND(SUM(D5:D%d),2)" % ue, "=ROUND(C%d/D%d*100,2)" % (ue + 1, ue + 1)], negr=True)
    fila(we, ue + 3, ["Luminarias", len(R["lum"]), "pieza"]); fila(we, ue + 4, ["Carga de alumbrado", "=ROUND(B%d*PARAMETROS!$B$20/1000,2)" % (ue + 3), "kW"])
    fila(we, ue + 5, ["Linea de media tension", round(sum(segsA[i]["long"] for i in R["mt"]), 2), "m"])
    fila(we, ue + 6, ["Circuitos de baja tension", round(sum(b["geom"].length for b in R["bt"]), 2), "m"]); fila(we, ue + 7, ["Registros de baja tension", len(R["reg"]), "pieza"])
    wt = wb.create_sheet("BAJA_TENSION")
    hoja(wt, "CAIDA DE TENSION EN CIRCUITOS DE BAJA TENSION 240/120 V (carga repartida)",
         ["Circuito", "Transformador", "Calle", "Lotes", "Lotes del ramal mas cargado", "Longitud equivalente (m)", "Corriente (A)", "Conductor", "Resistencia (ohm/km)", "Caida de tension (%)", "Limite (%)", "Estatus", "Corriente maxima del circuito (A)", "Capacidad del conductor (A)"],
         [10, 13, 18, 9, 12, 13, 12, 20, 12, 12, 10, 12, 14, 14])
    cirs = [b for b in R["bt"] if not b.get("liga")]
    for i, b in enumerate(cirs):
        k = 5 + i
        fila(wt, k, ["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"], b["lotes"], b.get("nram", b["lotes"]), round(b["leq"], 2), "=ROUND(E%d*PARAMETROS!$B$17*1000/240,2)" % k,
                     b["cable"], b["r"], "=ROUND(100*2*G%d*I%d*F%d/1000/240,2)" % (k, k, k), Q["dv_max"], '=IF(AND(J%d<=K%d,M%d<=N%d),"CUMPLE","REVISAR")' % (k, k, k, k), round(b.get("imax", b["amp"]), 2), b.get("cap", 0.0) if b.get("cap", 1e9) < 1e8 else ""], azul=(8, 10, 13))
    # --- terracerias por estacion a cada 20 m: mismas cuentas que la funcion terracerias() (plano N-R-01 y memoria en Word)
    TE = terracerias(E["vias"], E["P"], Q)
    pav = TE["pav"]
    rt = 5 + len(pr)  # fila del talud en PARAMETROS
    tal = "PARAMETROS!$B$%d" % rt
    RA, RL = 5, 15  # filas donde empieza la estructura de la avenida y de la calle local en la hoja PAVIMENTO
    wx = wb.create_sheet("TERRACERIAS")
    hoja(wx, "TERRACERIAS A SUBRASANTE POR CADENAMIENTO (areas con talud, caja de pavimento solo bajo el arroyo, volumen por promedio de areas extremas)",
         ["Calle", "Tramo", "Cadenamiento (m)", "Terreno natural (m)", "Rasante (m)", "Caja de pavimento (m)", "Subrasante (m)", "Ancho de corona (m)", "Ancho de arroyo (m)",
          "Rasante sobre terreno despalmado (m)", "Subrasante sobre terreno despalmado (m)", "Area de corte (m2)", "Area de terraplen (m2)", "Ancho de despalme (m)", "Distancia (m)",
          "Volumen de corte (m3)", "Volumen de terraplen (m3)", "Volumen de despalme (m3)"], [18, 9, 13, 13, 12, 11, 12, 11, 11, 13, 13, 12, 12, 12, 10, 13, 13, 13])
    k = 5
    prim = k
    for j, f in enumerate(TE["filas"]):
        v = f["via"]
        ini = j == 0 or TE["filas"][j - 1]["via"] is not v
        fila(wx, k, [v.get("calle", ""), v["id"], round(cad_de(v, f["s"]), 2), f["tn"], f["ras"], "=PAVIMENTO!$B$%d" % ((RA if v.get("tipo") == "C" else RL) + 6),
                     "=ROUND(E%d-F%d,2)" % (k, k), f["R"], f["arroyo"], "=ROUND(E%d-(D%d-$U$5),2)" % (k, k), "=ROUND(G%d-(D%d-$U$5),2)" % (k, k),
                     "=ROUND(I%d*MAX(0,-K%d)+(H%d-I%d)*MAX(0,-J%d)+%s*MAX(0,-J%d)^2,2)" % (k, k, k, k, k, tal, k),
                     "=ROUND(I%d*MAX(0,K%d)+(H%d-I%d)*MAX(0,J%d)+%s*MAX(0,J%d)^2,2)" % (k, k, k, k, k, tal, k),
                     "=ROUND(H%d+2*%s*ABS(J%d),2)" % (k, tal, k), 0 if ini else f["d"],
                     0 if ini else "=ROUND((L%d+L%d)/2*O%d,2)" % (k - 1, k, k), 0 if ini else "=ROUND((M%d+M%d)/2*O%d,2)" % (k - 1, k, k),
                     0 if ini else "=ROUND((N%d+N%d)/2*O%d*$U$5,2)" % (k - 1, k, k)])
        k += 1
    fila(wx, k, ["TOTAL"] + [""] * 14 + ["=ROUND(SUM(P%d:P%d),2)" % (prim, k - 1), "=ROUND(SUM(Q%d:Q%d),2)" % (prim, k - 1), "=ROUND(SUM(R%d:R%d),2)" % (prim, k - 1)], negr=True)
    for j, (c, a_) in enumerate((("BALANCE DE TERRACERIAS", 46), ("Valor", 14), ("Criterio", 70))):
        x = wx.cell(4, 20 + j, c); x.font, x.fill, x.border = fe, rell, bd
        wx.column_dimensions[x.column_letter].width = a_
    bal = [("Espesor de despalme (m)", TE["despalme"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Factor de abundamiento (m3 sueltos por m3 en banco)", TE["abundamiento"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Factor de compactacion (m3 compactos por m3 en banco)", TE["compactacion"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Corte a subrasante, medido en banco (m3)", "=P%d" % k, "Suma de la tabla", False),
           ("Terraplen a subrasante, compacto (m3)", "=Q%d" % k, "Suma de la tabla", False),
           ("Despalme (m3)", "=R%d" % k, "Suma de la tabla; se retira aparte y no se usa en terraplen", False),
           ("Corte abundado para acarreo (m3 sueltos)", "=ROUND(U8*U6,2)", "Corte por factor de abundamiento", False),
           ("Terraplen que se forma con el corte (m3 compactos)", "=ROUND(U8*U7,2)", "Corte por factor de compactacion; supone que todo el corte sirve para terraplen", False),
           ("Balance: sobra (+) o falta (-) (m3 compactos)", "=ROUND(U12-U9,2)", "Terraplen formado menos terraplen requerido", False),
           ("Material de prestamo de banco (m3 en banco)", "=ROUND(MAX(0,-U13)/U7,2)", "Solo si el balance es negativo", False),
           ("Sobrante a tiro (m3 sueltos)", "=ROUND(MAX(0,U13)/U7*U6,2)", "Solo si el balance es positivo", False),
           ("Despalme a tiro (m3 sueltos)", "=ROUND(U10*U6,2)", "Despalme por factor de abundamiento", False)]
    for i, (c, val, nota, az) in enumerate(bal):
        for j, q in enumerate((c, val, nota)):
            x = wx.cell(5 + i, 20 + j, q); x.border = bd
            x.font = fa if (az and j == 1) else (fb if i in (8,) and j < 2 else f0)
            if j == 1:
                x.number_format = num
    fila(wp, rt, ["Talud de corte y terraplen (horizontal : 1 vertical)", Q["talud"], "", "Confirmar con mecanica de suelos", ], azul=(1,))
    # --- pavimento por tipo de calle: AASHTO 93 flexible (SN requerido contra SN provisto) o rigido (espesor de losa)
    rig = pav["rigido"]
    wv = wb.create_sheet("PAVIMENTO")
    hoja(wv, "ESTRUCTURA DE PAVIMENTO POR TIPO DE CALLE Y REVISION AASHTO 93 %s (%s)" % ("PAVIMENTO RIGIDO" if rig else "PAVIMENTO FLEXIBLE / ARTICULADO", Q["pavimento"]),
         ["Capa", "Espesor (m)", "Espesor (pulg)", "Coeficiente a", "Drenaje m", "Altura con geocelda (m)", "Factor geocelda", "Aporte a SN"], [66, 16, 16, 16, 14, 14, 14, 14])
    wv.column_dimensions["I"].width = 14
    for r0, cl in ((RA, "avenida"), (RL, "local")):
        d = pav[cl]
        fila(wv, r0, ["%s: ejes de diseno propios, capas de arriba hacia abajo" % d["nombre"]], negr=True)
        for i in range(5):
            r_ = r0 + 1 + i
            c = d["capas"][i] if i < len(d["capas"]) else dict(nombre="", esp=0, a=0, m=1, hgeo=0, fgeo=1)
            fila(wv, r_, [c["nombre"], c["esp"], "=ROUND(B%d/0.0254,2)" % r_, c["a"], c["m"], c["hgeo"], c["fgeo"],
                          "=ROUND(((B%d-F%d)*D%d*E%d+F%d*D%d*E%d*G%d)/0.0254,2)" % ((r_,) * 8)], azul=(1, 3, 4, 5, 6))
        fila(wv, r0 + 6, ["Espesor total sobre subrasante (m): es la caja que se excava bajo el arroyo", "=ROUND(SUM(B%d:B%d),2)" % (r0 + 1, r0 + 5)], negr=True)
        fila(wv, r0 + 7, ["Numero estructural SN provisto" + (" (referencia; en pavimento rigido rige el espesor de losa)" if rig else ""), "=ROUND(SUM(H%d:H%d),2)" % (r0 + 1, r0 + 5)], negr=True)
    sup_ = "Supuesto: confirmar con mecanica de suelos"
    fila(wv, 25, ["CBR de la subrasante (%)", Q["cbr"], "", sup_], azul=(1,))
    fila(wv, 26, ["Modulo resiliente Mr (psi)", "=ROUND(1500*B25,2)", "", "Mr = 1500 x CBR (correlacion usual para CBR de hasta 10 %; supuesto)"])
    fila(wv, 27, ["Desviacion normal ZR", Q["confiabilidad_zr"], "", "Confiabilidad de 75 % (supuesto para calle urbana)"], azul=(1,))
    fila(wv, 28, ["Error estandar So, pavimento flexible", Q["so"], "", "Supuesto"], azul=(1,))
    fila(wv, 29, ["Perdida de serviciabilidad, pavimento flexible", Q["dpsi"], "", "Supuesto: po 4.2, pt 2.0"], azul=(1,))
    fila(wv, 30, ["Ejes equivalentes de diseno, avenida de ingreso", Q["esal"][0], "", "Supuesto: confirmar con el transito de diseno"], azul=(1,))
    fila(wv, 31, ["Ejes equivalentes de diseno, calle local", Q["esal"][1], "", "Supuesto: confirmar con el transito de diseno"], azul=(1,))
    fila(wv, 32, ["Modulo de ruptura del concreto MR (kg/cm2)", pvial("mr_concreto", Q), "", "Pavimento rigido. Supuesto: concreto MR-42"], azul=(1,))
    fila(wv, 33, ["Modulo de ruptura S'c (psi)", "=ROUND(B32*14.2233,2)", "", "1 kg/cm2 = 14.2233 psi"])
    fila(wv, 34, ["Resistencia del concreto f'c (kg/cm2)", pvial("fc_concreto", Q), "", "Pavimento rigido. Supuesto"], azul=(1,))
    fila(wv, 35, ["Modulo de elasticidad del concreto Ec (psi)", "=ROUND(57000*SQRT(ROUND(B34*14.2233,2)),2)", "", "Ec = 57,000 x raiz(f'c en psi)"])
    fila(wv, 36, ["Modulo de reaccion k de la subrasante (pci)", pvial("k_subrasante", Q), "", "Pavimento rigido. " + sup_], azul=(1,))
    fila(wv, 37, ["Coeficiente de transferencia de carga J", pvial("j_transferencia", Q), "", "3.8 sin pasajuntas sobre base granular; 3.2 con pasajuntas"], azul=(1,))
    fila(wv, 38, ["Coeficiente de drenaje Cd", pvial("cd_drenaje", Q), "", "Supuesto"], azul=(1,))
    fila(wv, 39, ["Error estandar So, pavimento rigido", pvial("so_rigido", Q), "", "Usual de 0.30 a 0.40 en pavimento rigido"], azul=(1,))
    fila(wv, 40, ["Serviciabilidad inicial po, pavimento rigido", pvial("po_rigido", Q), "", "Supuesto"], azul=(1,))
    fila(wv, 41, ["Serviciabilidad final pt", pvial("pt", Q), "", "Supuesto"], azul=(1,))
    fila(wv, 42, ["Perdida de serviciabilidad, pavimento rigido", "=ROUND(B40-B41,2)", "", "po - pt"])
    b0 = 60  # tabla de biseccion: resuelve la ecuacion AASHTO 93 para el SN (o el espesor de losa) que resiste los ejes de diseno
    if rig:
        ecu = lambda x: ("$B$27*$B$39+7.35*LOG10(%s+1)-0.06+LOG10($B$42/(4.5-1.5))/(1+16240000/(%s+1)^8.46)+(4.22-0.32*$B$41)*LOG10($B$33*$B$38*(%s^0.75-1.132)/(215.63*$B$37*(%s^0.75-18.42/($B$35/$B$36)^0.25)))" % ((x,) * 4))
        lo0, hi0 = BIS_D
    else:
        ecu = lambda x: ("$B$27*$B$28+9.36*LOG10(%s+1)-0.2+LOG10($B$29/(4.2-1.5))/(0.4+1094/(%s+1)^5.19)+2.32*LOG10($B$26)-8.07" % ((x,) * 2))
        lo0, hi0 = BIS_SN
    fila(wv, 44, ["REVISION POR TIPO DE CALLE", "Av. de ingreso", "Calle local", "Criterio"], negr=True)
    fila(wv, 45, ["Ejes equivalentes de diseno W18", "=B30", "=B31", "De los parametros"])
    if rig:
        fila(wv, 46, ["Espesor de losa requerido (cm)", "=ROUND(D%d*2.54,2)" % (b0 + BIS_N), "=ROUND(H%d*2.54,2)" % (b0 + BIS_N), "Ecuacion AASHTO 93 de pavimento rigido, resuelta por biseccion (tabla de abajo)"], negr=True)
        fila(wv, 47, ["Espesor de losa provisto (cm)", "=ROUND(B%d*100,2)" % (RA + 1), "=ROUND(B%d*100,2)" % (RL + 1), "Primera capa de cada estructura"], negr=True)
        fila(wv, 48, ["Ejes equivalentes que resiste la losa provista (W18)", "=ROUND(10^(%s),2)" % ecu("(B%d/0.0254)" % (RA + 1)), "=ROUND(10^(%s),2)" % ecu("(B%d/0.0254)" % (RL + 1)), "Ecuacion AASHTO 93 de pavimento rigido"])
    else:
        fila(wv, 46, ["Numero estructural SN requerido", "=ROUND(D%d,2)" % (b0 + BIS_N), "=ROUND(H%d,2)" % (b0 + BIS_N), "Ecuacion AASHTO 93 de pavimento flexible, resuelta por biseccion (tabla de abajo)"], negr=True)
        fila(wv, 47, ["Numero estructural SN provisto", "=B%d" % (RA + 7), "=B%d" % (RL + 7), "Suma de aportes de las capas de cada estructura"], negr=True)
        fila(wv, 48, ["Ejes equivalentes que resiste la estructura (W18)", "=ROUND(10^(%s),2)" % ecu("B47"), "=ROUND(10^(%s),2)" % ecu("C47"), "Ecuacion AASHTO 93 de pavimento flexible"])
    fila(wv, 49, ["Estatus", '=IF(B47>=B46,"CUMPLE","REVISAR")', '=IF(C47>=C46,"CUMPLE","REVISAR")', "Provisto mayor o igual al requerido"], negr=True)
    notas_ = ["Fuente de la ecuacion: " + FUENTES_VIAL["rigido" if rig else "flexible"],
              "Empedrado: " + FUENTES_VIAL["empedrado"] + " El coeficiente a = 0.12 es un valor conservador de anteproyecto (supuesto) por confirmar con mecanica de suelos." if Q["pavimento"] == "empedrado" else
              ("Adoquin: el coeficiente a de la capa de adoquin y arena es un supuesto equivalente; validar con el fabricante y mecanica de suelos." if Q["pavimento"] == "adoquin" else
               ("Hibrido: las huellas de concreto toman la rodada y se revisan como losa; el empedrado entre huellas no se cuenta como estructura (supuesto)." if Q["pavimento"] == "hibrido" else
                "Los coeficientes a de las capas son valores usuales de anteproyecto (supuesto); confirmar con mecanica de suelos.")),
              "Geocelda: el factor de mejora (supuesto de anteproyecto; lo define el fabricante) se aplica solo a la altura de la celda, columna F, no a toda la capa." + (" En pavimento rigido no entra al calculo de la losa." if rig else ""),
              "Si se cambian parametros y el estatus pasa a REVISAR, ajustar los espesores en azul; los planos y la memoria en Word se actualizan al volver a correr el programa con esos parametros."]
    for i, t in enumerate(notas_):
        x = wv.cell(51 + i, 1, t); x.font = f0
    fmt6 = '0.000000'
    for j, c in enumerate(["Iteracion", "Av.: limite inferior", "Av.: limite superior", "Av.: valor medio", "Av.: diferencia", "Local: limite inferior", "Local: limite superior", "Local: valor medio", "Local: diferencia"]):
        x = wv.cell(b0 - 1, j + 1, c); x.font, x.fill, x.border = fe, rell, bd
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wv.cell(b0 - 2, 1, "BISECCION: busca el %s con el que la ecuacion AASHTO 93 da los ejes de diseno (diferencia = log W18 que resiste - log W18 de diseno)" % ("espesor de losa en pulgadas" if rig else "numero estructural SN")).font = fb
    for i in range(BIS_N + 1):
        r_ = b0 + i
        vals = [i + 1]
        for c0, esal_ in ((2, "$B$30"), (6, "$B$31")):
            L0, L1, L2, L3 = (wv.cell(r_, c0 + q).column_letter for q in range(4))
            if i == 0:
                vals += [lo0, hi0]
            else:
                vals += ["=IF(%s%d<0,%s%d,%s%d)" % (L3, r_ - 1, L2, r_ - 1, L0, r_ - 1), "=IF(%s%d<0,%s%d,%s%d)" % (L3, r_ - 1, L1, r_ - 1, L2, r_ - 1)]
            vals += ["=(%s%d+%s%d)/2" % (L0, r_, L1, r_), "=%s-LOG10(%s)" % (ecu("%s%d" % (L2, r_)), esal_)]
        for j, q in enumerate(vals):
            x = wv.cell(r_, j + 1, q); x.border = bd
            x.font = fa if (i == 0 and j in (1, 2, 5, 6)) else f0
            x.number_format = '0' if j == 0 else fmt6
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
    mal = plano_ras(E, ent, base, nodos, Q)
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
