#!/usr/bin/env python3
"""Planos de ingenieria a partir de la lotificacion del motor (archivo *_estado.pkl).
Uso: python3 planos.py salida/PROYECTO_estado.pkl --out planos [--dxf predio_original.dxf]
Entrega: LOT (manzanero), VTRA (vialidades), N-R (niveles y rasantes con perfiles), AP (agua potable),
DS (drenaje sanitario), RE (red electrica y alumbrado) en DXF + PNG, y la memoria de calculo en Excel."""
import argparse, heapq, math, os, pickle, sys
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, substring, unary_union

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
MARGEN_LAMINA = 12.0  # del contenido al marco de la lamina (m de dibujo)
SEP_PIE = 8.0  # separacion minima entre el pie de plano y cualquier cosa dibujada
ANCHO_CAR = 0.62  # ancho medio de un caracter en veces la altura del texto (estimacion para cajas)


def caja_texto(s, x, y, h, al="MC", rot=0.0):
    """Caja (x0, y0, x1, y1) que ocupa un texto, con el ancho estimado por numero de caracteres."""
    w = max(len(str(s)), 1) * h * ANCHO_CAR
    xi = {"ML": 0.0, "MC": -w / 2, "MR": -w}[al]
    c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    px = [(x + u * c - v * s_, y + u * s_ + v * c) for u, v in ((xi, -h / 2), (xi + w, -h / 2), (xi + w, h / 2), (xi, h / 2))]
    return (min(p[0] for p in px), min(p[1] for p in px), max(p[0] for p in px), max(p[1] for p in px))


def traslape(a, b, tol=0.05):
    """True si dos cajas (x0, y0, x1, y1) se enciman; tocarse por la orilla no cuenta."""
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def crecer(c, d):
    """La caja c agrandada d metros por cada lado (d negativo la encoge)."""
    return (c[0] - d, c[1] - d, c[2] + d, c[3] + d)


class Plano:
    def __init__(self, clave, titulo, E, ent=None):
        self.clave, self.titulo, self.E, self.ent = clave, titulo, E, ent
        self.capas, self.L, self.T, self.C = {}, [], [], []
        self.cajas = []  # registro de lo ocupado: dict(tipo, nombre, box, L=(i0, i1), T=(j0, j1)); tipo: dibujo, tabla, notas, pie, marco
        self.marco = None
        self._pie, self._compuesto = False, False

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

    # ---------------------------------------------------------------- registro de cajas ocupadas
    def _registrar(self, tipo, nombre, box, i0, j0):
        c = dict(tipo=tipo, nombre=str(nombre), box=tuple(float(v) for v in box), L=(i0, len(self.L)), T=(j0, len(self.T)))
        self.cajas.append(c)
        return c

    def _bajar(self, x0, y1, w, h, sep=6.0):
        """Si la caja pedida se encima con un cuadro o unas notas ya puestos, la baja hasta que quede libre. Devuelve la y de arriba."""
        for _ in range(100):
            ch = [c for c in self.cajas if c["tipo"] in ("tabla", "notas") and traslape((x0, y1 - h, x0 + w, y1), c["box"])]
            if not ch:
                break
            y1 = min(c["box"][1] for c in ch) - sep
        return y1

    def tabla(self, x0, y1, filas, anchos, capa, hf=7.0, ht=2.8):
        """filas: lista de listas; la primera es el titulo (una celda) y la segunda el encabezado.
        Devuelve la y de abajo del cuadro. El cuadro queda registrado en self.cajas; si se encima con otro ya puesto, se baja."""
        W = sum(anchos)
        y1 = self._bajar(x0, y1, W, len(filas) * hf)
        i0, j0 = len(self.L), len(self.T)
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
        self._registrar("tabla", filas[0][0] if filas and filas[0] else "cuadro", (x0, y1 - len(filas) * hf, x0 + W, y1), i0, j0)
        return y1 - len(filas) * hf

    def base(self, lotes_txt=False, tenue=True, cad=False):  # los cadenamientos solo van en el plano de rasantes
        E = self.E
        self.capa("POLIGONO", 7); self.capa("BASE-PARAMENTO", 8); self.capa("BASE-GUARNICION", 9); self.capa("BASE-LOTES", 8 if tenue else 2)
        self.capa("BASE-CESION", 3); self.capa("BASE-AGUA", 5); self.capa("BASE-TEXTO", 8); self.capa("PIE-DE-PLANO", 7); self.capa("MARCO", 7)
        i0, j0 = len(self.L), len(self.T)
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
        self._registrar("dibujo", "planta", (mnx, mny, mxx, mxy), i0, j0)
        # norte; el pie de plano (rotulo, escala grafica y cuadro de datos) y el marco se colocan al guardar, cuando ya se sabe que ocupa cada cosa
        xn, yn = mxx + 12, mxy + 5
        self.linea([(xn, yn), (xn, yn + 22)], "PIE-DE-PLANO"); self.linea([(xn - 3, yn + 15), (xn, yn + 22), (xn + 3, yn + 15)], "PIE-DE-PLANO")
        self.texto("N", xn, yn + 27, 4.0, "PIE-DE-PLANO")
        self._pie = True

    def notas(self, x0, y1, titulo, lineas, capa="NOTAS", h=2.3):
        self.capa(capa, 7)
        w = max(caja_texto(t, 0, 0, h * (1.3 if i == 0 else 1.0), "ML")[2] for i, t in enumerate([titulo] + list(lineas)))
        alto = (len(lineas) + 0.55) * h * 2.0 + h * 0.65
        y1 = self._bajar(x0, y1 + h * 0.65, w, alto) - h * 0.65
        i0, j0 = len(self.L), len(self.T)
        self.texto(titulo, x0, y1, h * 1.3, capa, "ML")
        for i, t in enumerate(lineas):
            self.texto(t, x0, y1 - (i + 1.3) * h * 2.0, h, capa, "ML")
        self._registrar("notas", titulo, (x0, y1 + h * 0.65 - alto, x0 + w, y1 + h * 0.65), i0, j0)
        return y1 - (len(lineas) + 2) * h * 2.0

    # ---------------------------------------------------------------- composicion de la lamina
    def _ocupado(self, fondo=True):
        """Todo lo dibujado (menos el marco) como lista de (caja, geometria o None, indice de linea o None, indice de texto o None).
        Las lineas llevan su geometria para probar el cruce exacto; textos y circulos, solo su caja.
        Con fondo=True entra tambien el dibujo original, que en el DXF va de fondo."""
        oc = []
        for i, (pts, capa, cer) in enumerate(self.L):
            if not pts or capa == "MARCO":
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            q = [(p[0], p[1]) for p in pts] + ([(pts[0][0], pts[0][1])] if cer else [])
            oc.append(((min(xs), min(ys), max(xs), max(ys)), LineString(q) if len(q) > 1 else None, i, None))
        for j, (s, x, y, h, _capa, al, rot) in enumerate(self.T):
            oc.append((caja_texto(s, x, y, h, al, rot), None, None, j))
        for x, y, r, _capa in self.C:
            oc.append(((x - r, y - r, x + r, y + r), None, None, None))
        if fondo and self.ent:
            for e in self.ent:
                if e["pts"]:
                    xs, ys = [p[0] for p in e["pts"]], [p[1] for p in e["pts"]]
                    q = [(p[0], p[1]) for p in e["pts"]] + ([tuple(e["pts"][0][:2])] if e["cerrada"] else [])
                    oc.append(((min(xs), min(ys), max(xs), max(ys)), LineString(q) if len(q) > 1 else None, None, None))
        return oc

    @staticmethod
    def _toca(box, o):
        """True si lo ocupado 'o' entra en la caja (cruce exacto para lineas)."""
        if not traslape(box, o[0]):
            return False
        if o[1] is None:
            return True
        from shapely.geometry import box as caja_g
        return o[1].intersects(caja_g(box[0] + 0.05, box[1] + 0.05, box[2] - 0.05, box[3] - 0.05))

    def extension(self, fondo=True):
        """Caja que envuelve todo lo dibujado (con fondo=True, tambien el dibujo original)."""
        oc = [o[0] for o in self._ocupado(fondo)]
        return (min(o[0] for o in oc), min(o[1] for o in oc), max(o[2] for o in oc), max(o[3] for o in oc))

    def _dibuja_pie(self, x0, yt, apilado):
        """Rotulo (330 x 28) con escala grafica y cuadro de datos (250 x 63). yt es la y de arriba. apilado: el cuadro de datos va debajo del rotulo."""
        E, capa = self.E, "PIE-DE-PLANO"
        self.capas.setdefault(capa, 7)
        i0, j0 = len(self.L), len(self.T)
        y0 = yt - 28
        self.linea([(x0, y0), (x0 + 330, y0), (x0 + 330, y0 + 28), (x0, y0 + 28)], capa, True)
        self.texto(E["P"]["proyecto"], x0 + 5, y0 + 20, 5.0, capa, "ML")
        self.texto("%s  -  %s" % (self.clave, self.titulo), x0 + 5, y0 + 11, 3.6, capa, "ML")
        self.texto("Coordenadas UTM, cotas en metros. Anteproyecto para revision; no sustituye el proyecto ejecutivo firmado.", x0 + 5, y0 + 4, 2.2, capa, "ML")
        xe, ye = x0 + 240, y0 + 8
        for i in range(4):
            self.linea([(xe + 20 * i, ye), (xe + 20 * i + 20, ye), (xe + 20 * i + 20, ye + (2 if i % 2 == 0 else 1)), (xe + 20 * i, ye + (2 if i % 2 == 0 else 1))], capa, True)
        self.texto("0        20       40       60       80 m", xe + 40, ye + 6, 2.2, capa)
        self._registrar("pie", "rotulo", (x0, y0, x0 + 330, yt), i0, j0)
        i0, j0 = len(self.L), len(self.T)
        xr, ya = (x0, y0 - 6) if apilado else (x0 + 340, yt)
        campos = ["FRACCIONAMIENTO:  " + E["P"]["proyecto"], "PROPIETARIO:", "DIRECTOR RESPONSABLE EN PROYECTO DE URBANIZACION / CLAVE:", "DIRECTOR RESPONSABLE EN OBRA DE URBANIZACION / CLAVE:",
                  "FIRMA DE PERITO:", "DISENO:                         DIBUJO:                         REVISO:", "CONTENIDO:  " + self.titulo,
                  "CLAVE:  %s          FECHA:                    ESCALA:  indicada          LAMINA:  1 / 1" % self.clave, "SELLOS DE AUTORIZACION:"]
        for i, c in enumerate(campos):
            self.linea([(xr, ya - i * 7), (xr + 250, ya - i * 7), (xr + 250, ya - 7 - i * 7), (xr, ya - 7 - i * 7)], capa, True)
            self.texto(c, xr + 3, ya - 3.5 - i * 7, 2.2, capa, "ML")
        self._registrar("pie", "cuadro de datos", (xr, ya - 7 * len(campos), xr + 250, ya), i0, j0)

    def componer(self):
        """Coloca el pie de plano donde no se encima con nada (debajo de la planta si hay hueco; si no, debajo de todo) y cierra la lamina con su marco.
        Se llama sola al guardar; solo actua una vez."""
        if self._compuesto:
            return
        self._compuesto = True
        if not (self.L or self.T):
            return
        oc = self._ocupado()
        ex0, ey0, ex1, ey1 = self.extension()
        if self._pie:
            dib = [c["box"] for c in self.cajas if c["tipo"] == "dibujo"]
            ya = (min(b[1] for b in dib) if dib else ey0) - SEP_PIE
            mejor = None
            for apilado, (w, h) in ((False, (590.0, 63.0)), (True, (330.0, 97.0))):
                yt = ya
                while yt > ey0 - SEP_PIE:
                    cj = crecer((ex0, yt - h, ex0 + w, yt), SEP_PIE - 0.5)
                    if not any(self._toca(cj, o) for o in oc):
                        break
                    yt -= 4.0
                else:
                    yt = ey0 - SEP_PIE  # debajo de todo siempre hay lugar
                # se prefiere la variante que menos agranda la lamina; en empate, la horizontal
                costo = (max(0.0, ey0 - (yt - h)) + max(0.0, ex0 + w - ex1), apilado)
                if mejor is None or costo < mejor[0]:
                    mejor = (costo, yt, apilado)
            self._dibuja_pie(ex0, mejor[1], mejor[2])
            ex0, ey0, ex1, ey1 = self.extension()
        m = MARGEN_LAMINA
        self.marco = (ex0 - m, ey0 - m, ex1 + m, ey1 + m)
        i0, j0 = len(self.L), len(self.T)
        self.capas.setdefault("MARCO", 7)
        self.linea([(self.marco[0], self.marco[1]), (self.marco[2], self.marco[1]), (self.marco[2], self.marco[3]), (self.marco[0], self.marco[3])], "MARCO", True)
        self._registrar("marco", "marco", self.marco, i0, j0)

    def traslapes(self, fondo=False):
        """Comprobacion de la lamina ya compuesta: lista de textos, uno por cada encimado de un cuadro, unas notas o el pie
        con otra caja o con cualquier linea o texto ajeno; tambien avisa si algo se sale del marco. Lista vacia = lamina limpia.
        fondo=True cuenta ademas el dibujo original que pasa por detras de los cuadros (en el DXF va tapado con una mascara)."""
        self.componer()
        mal = []
        rev = [c for c in self.cajas if c["tipo"] in ("tabla", "notas", "pie")]
        for i, a in enumerate(rev):
            for b in rev[i + 1:]:
                if traslape(a["box"], b["box"]):
                    mal.append("%s: '%s' se encima con '%s'" % (self.clave, a["nombre"], b["nombre"]))
        oc = self._ocupado(fondo)
        for a in rev:
            n = 0
            for o in oc:
                if o[2] is not None and a["L"][0] <= o[2] < a["L"][1]:
                    continue
                if o[3] is not None and a["T"][0] <= o[3] < a["T"][1]:
                    continue
                if o[2] is not None and any(b is not a and b["L"][0] <= o[2] < b["L"][1] for b in rev):
                    continue  # ya contado como caja contra caja
                if o[3] is not None and any(b is not a and b["T"][0] <= o[3] < b["T"][1] for b in rev):
                    continue
                if self._toca(a["box"], o):
                    n += 1
            if n:
                mal.append("%s: '%s' tiene %d elementos ajenos encima" % (self.clave, a["nombre"], n))
        if self.marco:
            ex = self.extension()
            d = crecer(self.marco, -MARGEN_LAMINA + 0.02)
            if ex[0] < d[0] or ex[1] < d[1] or ex[2] > d[2] or ex[3] > d[3]:
                mal.append("%s: hay contenido fuera del margen del marco" % self.clave)
        return mal

    def guardar(self, base):
        import ezdxf
        from ezdxf.enums import TextEntityAlignment as A
        self.componer()
        for t in self.traslapes():
            print("AVISO de composicion -", t, file=sys.stderr)
        al = {"MC": A.MIDDLE_CENTER, "ML": A.MIDDLE_LEFT, "MR": A.MIDDLE_RIGHT}
        doc = ezdxf.new("R2010", setup=True)
        doc.units = 6
        msp = doc.modelspace()
        doc.layers.add("00-ORIGINAL", color=8)
        for k, c in self.capas.items():
            doc.layers.add(k, color=c)
        if "MARCO" in self.capas:
            doc.layers.get("MARCO").dxf.lineweight = 70
        if self.ent:  # dibujo original de fondo, tenue
            blk = doc.blocks.new("ORIGINAL")
            for e in self.ent:
                if e["zvar"] < 1e-9:
                    blk.add_lwpolyline([q[:2] for q in e["pts"]], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8, "elevation": e["z"]})
                else:
                    blk.add_polyline3d(e["pts"], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "color": 8})
            msp.add_blockref("ORIGINAL", (0, 0), dxfattribs={"layer": "00-ORIGINAL"})
            fondo = [o for o in self._ocupado() if o[2] is None and o[3] is None and o[1] is not None]
            for c in self.cajas:  # mascara bajo cada cuadro por donde pasa el dibujo original, para que el fondo no lo raye
                if c["tipo"] in ("tabla", "notas", "pie") and any(self._toca(c["box"], o) for o in fondo):
                    b = crecer(c["box"], 1.5)
                    msp.add_wipeout([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], dxfattribs={"layer": "00-ORIGINAL"})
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
        self.componer()
        aci = {1: "#d62728", 2: "#b8a200", 3: "#3a9a3a", 4: "#17a2b8", 5: "#1f5fd0", 6: "#c0399f", 7: "#111111", 8: "#b5b5b5", 9: "#cfcfcf",
               30: "#ff7f0e", 140: "#4a6fa5", 200: "#7b4fa3", 34: "#8a5a2b"}
        # la hoja es el marco mas una orilla blanca pareja: el dibujo queda centrado y completo en PNG y en PDF
        x0, y0, x1, y1 = crecer(self.marco if self.marco else self.extension(False), MARGEN_LAMINA / 2)
        w, h = x1 - x0, y1 - y0
        fw = 22.0
        fig = plt.figure(figsize=(fw, fw * h / w))
        ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
        por = {}
        for pts, capa, cer in self.L:
            a = list(pts) + ([pts[0]] if cer else [])
            por.setdefault(capa, []).append(np.array([(p[0], p[1]) for p in a]))
        for capa, segs in por.items():
            c = aci.get(self.capas.get(capa, 7), "#444444")
            base_ = capa.startswith("BASE") or capa == "LOT-AREA"
            ax.add_collection(LineCollection(segs, colors=c, linewidths=0.35 if base_ else (1.6 if capa.startswith(("AP-TUB", "DS-TUB", "RE-MEDIA", "VIAL-EJE", "RAS-RASANTE", "MARCO")) else 0.7), zorder=1 if base_ else 3))
        for x, y, r, capa in self.C:
            ax.add_patch(plt.Circle((x, y), r, fill=False, ec=aci.get(self.capas.get(capa, 7), "#444444"), lw=0.9, zorder=4))
        pt_m = 72 * fw / w  # puntos de fuente por metro de dibujo
        for s, x, y, hh, capa, a_, rot in self.T:
            fs = hh * pt_m * 0.95
            if fs < 0.6:
                continue
            ax.text(x, y, s, fontsize=fs, ha={"MC": "center", "ML": "left", "MR": "right"}[a_], va="center", rotation=rot, rotation_mode="anchor",
                    color=aci.get(self.capas.get(capa, 7), "#222222") if not capa.startswith("BASE") else "#888888", zorder=5)
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
        ax.set_aspect("equal"); ax.axis("off")
        fig.savefig(ruta, dpi=110, facecolor="white")
        fig.savefig(ruta[:-4] + ".pdf", facecolor="white")  # el mismo plano en PDF vectorial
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
# parametros hidraulicos adicionales (editables en el json de parametros). Los que son de norma van como supuesto a confirmar con el organismo operador.
DEF.update(llenado_max=0.80, v_min_ds=0.30, v_max_ds=5.0, vrp_salida=20.0, v_imp_min=0.6, v_imp_max=1.5, diam_imp=[0.100, 0.150, 0.200, 0.250, 0.300],
           arranques_max=6.0, celeridad=400.0, pres_trabajo_imp=100.0, tr_pluvial=10.0, dur_lluvia=10.0)
N_LL = 94  # la tabla de relaciones hidraulicas llega a y/D = 0.94 (gasto maximo de la seccion circular)


def harmon(p):
    return 3.8 if p < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(p / 1000)))


def q_rel(y):
    """Q / Q tubo lleno de un tubo circular con tirante relativo y/D (Manning, n constante)."""
    if y <= 0:
        return 0.0
    th = 2 * math.acos(1 - 2 * min(y, 1.0))
    return round((th - math.sin(th)) ** (5 / 3) / (2 * math.pi * th ** (2 / 3)), 5)


def v_rel(y):
    """V / V tubo lleno con tirante relativo y/D."""
    if y <= 0:
        return 0.0
    th = 2 * math.acos(1 - 2 * min(y, 1.0))
    return ((th - math.sin(th)) / th) ** (2 / 3)


def llenado(x):
    """Tirante relativo y/D para x = Q / Q tubo lleno, interpolando en la misma tabla de paso 0.01 que lleva la hoja
    REL_HIDRAULICAS de la memoria; 1.0 significa que el tubo ya trabaja lleno o a presion."""
    if x >= q_rel(N_LL / 100.0):
        return 1.0
    i = max(j for j in range(N_LL) if q_rel(j / 100.0) <= x)
    q0, q1 = q_rel(i / 100.0), q_rel((i + 1) / 100.0)
    return i / 100.0 + (x - q0) / (q1 - q0) * 0.01


def hid_ds(Q, r, L):
    """Funcionamiento de un tramo: tubo lleno y tubo parcialmente lleno a gasto minimo y a gasto maximo extraordinario.
    No recorta pendiente ni velocidad: lo que rebasa un limite se reporta en r["obs"] y el estatus queda en REVISAR."""
    p = r["acum"] * Q["hab_viv"]
    qmed = p * Q["dotacion"] * Q["aportacion"] / 86400.0
    qmin, qext = max(Q["q_min"], 0.5 * qmed), qmed * harmon(p) * Q["seguridad"]
    s = max((r["iu"] - r["idn"]) / L, 1e-6)
    qll = 0.312 / Q["manning"] * r["d"] ** (8 / 3) * math.sqrt(s) * 1000
    vll = qll / 1000 / (math.pi * r["d"] ** 2 / 4)
    ymin, yext = round(llenado(qmin / qll), 2), round(llenado(qext / qll), 2)
    vmin, vext = vll * v_rel(ymin), vll * v_rel(yext)
    obs = []
    if yext > Q["llenado_max"] + 1e-9:
        obs.append("llenado")
    if round(vmin, 2) < Q["v_min_ds"]:
        obs.append("velocidad minima")
    if round(vext, 2) > Q["v_max_ds"]:
        obs.append("velocidad maxima")
    if round(max(r["zu"] - r["iu"], r["zd"] - r["idn"]), 2) > Q["prof_max"]:
        obs.append("profundidad")
    r.update(s=s, qmed=qmed, qmin=qmin, qext=qext, qll=qll, vll=vll, ymin=ymin, yext=yext, vmin=vmin, vext=vext, obs=obs)
    return r


def hid_carcamo(Q, c):
    """Carcamo: gasto de bombeo, diametro de impulsion por velocidad, volumen util, arranques por hora y golpe de ariete
    (Joukowsky, cierre instantaneo: estimacion preliminar)."""
    p = c["viv"] * Q["hab_viv"]
    qmed = p * Q["dotacion"] * Q["aportacion"] / 86400.0
    qmi = qmed * harmon(p)
    area = lambda d: math.pi * d * d / 4
    qb = max(qmi, Q["v_imp_min"] * area(Q["d_imp"]) * 1000)  # la bomba da al menos el gasto que mantiene la velocidad minima en el diametro minimo
    cand = [d for d in Q["diam_imp"] if d >= Q["d_imp"] - 1e-9] or [Q["d_imp"]]
    d = next((x for x in cand if qb / 1000 / area(x) <= Q["v_imp_max"]), cand[-1])
    v = qb / 1000 / area(d)
    hf = 10.674 * (qb / 1000) ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * c["long"]
    cdt = c["desnivel"] + hf
    vol = 3600.0 / Q["arranques_max"] * qb / 4 / 1000  # m3: volumen minimo para no rebasar los arranques por hora
    tc = (vol * 1000 / qmed + vol * 1000 / (qb - qmed)) / 60 if 0 < qmed < qb else 0.0
    dh = Q["celeridad"] * v / 9.81
    obs = []
    if not (Q["v_imp_min"] - 0.005 <= v <= Q["v_imp_max"] + 0.005):
        obs.append("velocidad")
    if tc and 60 / tc > Q["arranques_max"] + 0.005:
        obs.append("arranques")
    if cdt + dh > Q["pres_trabajo_imp"]:
        obs.append("golpe de ariete")
    c.update(qmed=qmed, qmi=qmi, qb=qb, d=d, v=v, hf=hf, cdt=cdt, hp=qb * cdt / (76 * Q["ef_bomba"]), vol=vol, tc=tc, arr=60 / tc if tc else 0.0, dh=dh, pmax=cdt + dh, obs=obs)
    return c


def calc_ds(E, Q, nodos, segs, ady):
    """Toda la tuberia corre por las calles. Cada tramo escurre hacia su extremo bajo; donde una calle termina mas baja
    que su salida se coloca un carcamo de bombeo con linea a presion por la misma calle hasta donde vuelve la gravedad.
    La contrapendiente se controla acumulada: si la profundidad que resulta en un pozo rebasa prof_max, el tramo que la
    provoca se desvia a un vecino mas bajo o, si no lo hay, la cuenca se corta ahi con un carcamo. Los tramos sin
    viviendas acumuladas no se construyen, y un tramo que no es la salida de su pozo alto arranca en su propia cabeza
    de atarjea (ningun pozo queda con dos salidas)."""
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
        hacia = [(w, i) for w, i in ady.get(k, []) if dist.get(w, 1e18) < dist.get(k, 1e18) and z(w) <= z(k) + Q["contra_tol"]]
        if hacia:  # cualquier vecino que acerque a la salida sin subir mas de lo que absorbe la profundidad del tubo
            nxt[k] = min(hacia, key=lambda t: dist[t[0]])
        else:
            low = [(w, i) for w, i in ady.get(k, []) if z(w) < z(k) - 0.05]
            nxt[k] = min(low, key=lambda t: z(t[0])) if low else None
    qmed = lambda viv: viv * Q["hab_viv"] * Q["dotacion"] * Q["aportacion"] / 86400.0
    qext = lambda viv: qmed(viv) * harmon(viv * Q["hab_viv"]) * Q["seguridad"]
    kq = q_rel(min(Q["llenado_max"], N_LL / 100.0))  # fraccion del gasto a tubo lleno que cabe con el llenado maximo
    le = max(math.dist(nodos[o]["xy"], pt), 1.0)
    zf = zp if zp is not None else z(o) - 1.0

    def resolver(final):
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

        for r in rows:
            r["acum"] = r["viv"] + (qn(r["up"]) if r["pr"] else 0.0)
        if final:
            rows = [r for r in rows if r["acum"] > 1e-6]  # un tramo sin viviendas acumuladas no conduce nada: no se construye
            entra = {}
            for r in rows:
                entra.setdefault(r["dn"], []).append(r)
            num = max(n["num"] for n in nodos.values())
            for r in rows:  # tramo que no es la salida de su pozo alto: arranca en su propia cabeza de atarjea, pasando el cruce
                if r["pr"]:
                    continue
                sg = segs[r["seg"]]
                g, L = sg["geom"], sg["geom"].length
                off = min((E["vias"][sg["via"]].get("R", 10.0) / 2 + 1.0) if sg["via"] >= 0 else 3.0, 0.3 * L)
                ini = nk(g.coords[0]) == r["up"]
                g2 = substring(g, off, L) if ini else substring(g, 0, L - off)
                p = g2.coords[0] if ini else g2.coords[-1]
                k2 = nk(p)
                if k2 in nodos:
                    continue
                num += 1
                zc = lambda c: nodos[r["up"]][c] + (nodos[r["dn"]][c] - nodos[r["up"]][c]) * off / L
                nodos[k2] = dict(xy=(p[0], p[1]), zr=zc("zr"), zt=zc("zt"), num=num, cabeza=True)
                sg["a" if sg["a"] == r["up"] else "b"] = k2
                sg["geom"], sg["long"] = g2, sg["long"] * (L - off) / L
                r["up"] = k2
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
            zu, zd = z(r["up"]), z(r["dn"])
            for d in Q["diam_ds"]:
                iu = min(zu - Q["colchon"] - d, plantilla(r["up"], pila) if r["pr"] else 1e9)
                idn = min(zd - Q["colchon"] - d, iu - Q["s_min"] * sg["long"])
                qll = 0.312 / Q["manning"] * d ** (8 / 3) * math.sqrt(max((iu - idn) / sg["long"], 1e-6)) * 1000
                if qll * kq >= qext(r["acum"]):
                    break
            r.update(d=d, iu=iu, idn=idn, zu=zu, zd=zd)

        for r in rows:
            calc(r)
        for k in list(nodos):
            plantilla(k)
        carc = [c for c in carc if qn(c["nodo"]) > 0.01]  # un punto bajo sin descargas no necesita carcamo
        for n_, c in enumerate(carc):
            c["id"] = "CB-%02d" % (n_ + 1)
        # emisor del ultimo pozo a la planta (por area verde, sin cruzar lotes)
        for d in Q["diam_ds"]:  # el emisor lleva todo el gasto: se sube el diametro hasta que trabaje abajo del llenado maximo
            iu = min(z(o) - Q["colchon"] - d, mi.get(o, 1e9))
            idn = min(zf - Q["colchon"] - d, iu - Q["s_min"] * le)
            if 0.312 / Q["manning"] * d ** (8 / 3) * math.sqrt(max((iu - idn) / le, 1e-6)) * 1000 * min(kq, 1 / 1.1) >= qext(qn(o)):
                break
        em = dict(long=le, viv=0.0, acum=qn(o), d=d, iu=iu, idn=idn, zu=z(o), zd=zf, cruza=LineString([nodos[o]["xy"], pt]).intersects(UL))
        mi[o] = min(mi.get(o, 1e9), iu)
        return rows, carc, mi, em, qn

    # control acumulado de la contrapendiente: mientras algun pozo rebase la profundidad maxima se corrige el tramo que la provoca
    vetado, cortes = set(), []
    for _ in range(80):
        rows, carc, mi, em, qn = resolver(False)
        prof = lambda k: z(k) - mi[k] if mi.get(k, 1e9) < 1e8 else 0.0
        hondos = [k for k in nodos if prof(k) > Q["prof_max"] + 1e-6]
        if not hondos:
            break

        def pasos(k):
            n = 0
            while k != o and nxt.get(k) and n < len(nodos):
                k = nxt[k][0]; n += 1
            return n

        k = max(hondos, key=pasos)  # el mas alejado aguas arriba: ningun pozo que le descarga rebasa el limite
        culp = [r for r in rows if r["dn"] == k and r["pr"] and r["acum"] > 0 and r["idn"] <= mi[k] + 1e-6]
        if not culp:
            break
        u = culp[0]["up"]
        vetado.add((u, culp[0]["seg"]))
        low = [(w, i) for w, i in ady.get(u, []) if z(w) < z(u) - 0.05 and (u, i) not in vetado]
        nxt[u] = min(low, key=lambda t: z(t[0])) if low else None
        cortes.append(nodos[u]["num"])
    rows, carc, mi, em, qn = resolver(True)
    cid = {c["nodo"]: c["id"] for c in carc}
    for r in rows:
        r["desc"] = "EM-01" if r["dn"] == o else (cid.get(r["dn"], "") if nxt.get(r["dn"]) is None else segs[nxt[r["dn"]][1]]["id"])
        mi[r["up"]] = min(mi.get(r["up"], 1e9), r["iu"])
        hid_ds(Q, r, segs[r["seg"]]["long"])
    hid_ds(Q, em, em["long"])
    for c in carc:
        c["viv"] = qn(c["nodo"])
        c["desc"] = "EM-01" if c["dest"] == o else (segs[nxt[c["dest"]][1]]["id"] if nxt.get(c["dest"]) else cid.get(c["dest"], ""))
        c["fondo"] = min(mi.get(c["nodo"], 1e9), z(c["nodo"]) - Q["colchon"] - 0.2) - 1.5
        c["desnivel"] = z(c["dest"]) - c["fondo"]
        hid_carcamo(Q, c)
    act = {o} | {r["up"] for r in rows} | {r["dn"] for r in rows} | {c["nodo"] for c in carc} | {c["dest"] for c in carc}
    pozos = sorted(act, key=lambda k: nodos[k]["num"])  # solo los pozos que tienen tuberia
    sal = {}
    for r in rows:
        sal[r["up"]] = sal.get(r["up"], 0) + 1
    return dict(rows=sorted(rows, key=lambda r: segs[r["seg"]]["id"]), salida=o, ptar=pt, inv=mi, carc=carc, em=em, total=sum(s["viv"] for s in segs), pozos=pozos,
                cortes=cortes, dos_salidas=sum(1 for v in sal.values() if v > 1))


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
        pl.texto("%s  %d cm  L=%.1f  S=%.1f%s" % (s["id"], round(r["d"] * 100), s["long"], 1000 * r["s"], "  REVISAR" if r["obs"] else ""), m.x, m.y + 1.6, 1.1, "DS-TEXTO", rot=rot_de(g))
        flecha(pl, g, "DS-FLECHA")
    for l in E["lotes"]:
        c = l["geom"].representative_point()
        q = segs[l["seg"]]["geom"].interpolate(segs[l["seg"]]["geom"].project(c))
        v = np.array([c.x - q.x, c.y - q.y]); v /= (np.linalg.norm(v) + 1e-9)
        pl.linea([(q.x, q.y), (q.x + v[0] * 7.0, q.y + v[1] * 7.0)], "DS-DESCARGA")  # descarga domiciliaria hasta el paramento
    cn = {c["nodo"]: c for c in D["carc"]}
    filas = [["CUADRO DE POZOS DE VISITA"], ["POZO", "X", "Y", "RASANTE (m)", "PLANTILLA (m)", "PROF. (m)", "TIPO"]]
    pmax, hond = 0.0, 0
    for k in D["pozos"]:  # solo los pozos que tienen tuberia
        x, y = nodos[k]["xy"]
        iv = D["inv"].get(k, 1e9)
        if iv > 1e8:
            iv = nodos[k]["zr"] - Q["colchon"] - Q["diam_ds"][0]
        h = nodos[k]["zr"] - iv
        pmax = max(pmax, h); hond += h > Q["prof_max"]
        pl.circ(x, y, 1.2, "DS-POZO")
        pl.texto("PV-%02d" % nodos[k]["num"], x + 2.2, y + 2.6, 1.2, "DS-POZO", "ML")
        pl.texto("T %.2f / P %.2f" % (nodos[k]["zr"], iv), x + 2.2, y + 1.0, 0.9, "DS-POZO", "ML")
        caida = any(r["dn"] == k and r["idn"] - iv > 0.6 for r in D["rows"])
        tipo = "carcamo de bombeo" if k in cn else ("especial (prof. > %.1f)" % Q["prof_max"] if h > Q["prof_max"] else ("con caida" if caida else ("cabeza de atarjea" if nodos[k].get("cabeza") else "comun")))
        filas.append(["PV-%02d" % nodos[k]["num"], float(x), float(y), float(nodos[k]["zr"]), float(iv), float(h), tipo])
    for c in D["carc"]:
        x, y = nodos[c["nodo"]]["xy"]
        pl.linea([(x - 3, y - 3), (x + 3, y - 3), (x + 3, y + 3), (x - 3, y + 3)], "DS-CARCAMO", True)
        pl.texto("%s  carcamo de bombeo  Qb=%.2f l/s  impulsion %d mm" % (c["id"], c["qb"], round(c["d"] * 1000)), x, y - 5, 1.6, "DS-CARCAMO")
        for i in c["cam"]:
            pl.linea(lado(segs[i]["geom"], 1.6).coords, "DS-IMPULSION")
        xd, yd = nodos[c["dest"]]["xy"]
        pl.texto("llega %s" % c["id"], xd - 2.5, yd - 2.5, 1.0, "DS-IMPULSION", "MR")
    xs, ys = nodos[D["salida"]]["xy"]
    pl.linea([(xs, ys), D["ptar"]], "DS-EMISOR")
    pl.texto("EM-01 emisor a planta de tratamiento", (xs + D["ptar"][0]) / 2, (ys + D["ptar"][1]) / 2 + 2.5, 1.5, "DS-EMISOR")
    Lt = sum(segs[r["seg"]]["long"] for r in D["rows"])
    rev = [r for r in D["rows"] + [D["em"]] if r["obs"]]
    f = [["RESUMEN DE LA RED SANITARIA"], ["CONCEPTO", "VALOR"], ["Viviendas servidas (incluye equivalentes)", float(D["total"])],
         ["Poblacion de proyecto (hab)", float(D["total"] * Q["hab_viv"])], ["Atarjeas y colectores por vialidad (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] >= 0))],
         ["Colector por franja de servicio en area de cesion (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] < 0))], ["Emisor a la planta (m)", float(D["em"]["long"])],
         ["Pozos de visita", len(D["pozos"])], ["Descargas domiciliarias", len(E["lotes"])], ["Carcamos de bombeo", len(D["carc"])],
         ["Lineas a presion (m)", float(sum(c["long"] for c in D["carc"]))], ["Profundidad maxima de pozo (m)", float(pmax)], ["Pozos con mas de %.1f m" % Q["prof_max"], int(hond)],
         ["Tramos por REVISAR (llenado, velocidad o profundidad)", len(rev)], ["Pozos con dos salidas", int(D["dos_salidas"])]]
    for d in sorted({r["d"] for r in D["rows"]}):
        f.append(["Tuberia de %d cm (m)" % round(d * 100), float(sum(segs[r["seg"]]["long"] for r in D["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    pob = D["total"] * Q["hab_viv"]
    qm = pob * Q["dotacion"] * Q["aportacion"] / 86400.0
    M = 3.8 if pob < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(pob / 1000)))
    dp = [["DATOS DE PROYECTO"], ["CONCEPTO", "VALOR"], ["No. de viviendas (viv)", float(D["total"])], ["Densidad de poblacion (hab/viv)", float(Q["hab_viv"])], ["Poblacion (hab)", float(pob)],
          ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Aportacion, %d %% de la dotacion (l/hab/dia)" % round(100 * Q["aportacion"]), float(Q["dotacion"] * Q["aportacion"])],
          ["Sistema", "Separado"], ["Formulas", "Harmon y Manning"], ["Coeficiente de variacion (Harmon)", float(M)], ["Coeficiente de seguridad", float(Q["seguridad"])],
          ["Velocidad maxima a gasto maximo extraordinario (m/s)", float(max(r["vext"] for r in D["rows"]))], ["Velocidad minima a gasto minimo (m/s)", float(min(r["vmin"] for r in D["rows"]))],
          ["Llenado maximo y/D a gasto maximo extraordinario", float(max(r["yext"] for r in D["rows"]))],
          ["Limites: y/D <= %.2f, V >= %.2f y V <= %.2f m/s" % (Q["llenado_max"], Q["v_min_ds"], Q["v_max_ds"]), "supuesto"], ["Gasto medio (l/s)", float(qm)],
          ["Gasto minimo (l/s)", float(max(Q["q_min"], 0.5 * qm))], ["Gasto maximo instantaneo (l/s)", float(qm * M)], ["Gasto maximo extraordinario (l/s)", float(qm * M * Q["seguridad"])],
          ["Material", "PVC serie 20 metrico"], ["Coeficiente de rugosidad (Manning)", float(Q["manning"])], ["Longitud de la red (m)", float(Lt)], ["Sistema de conduccion", "Gravedad" if not D["carc"] else "Gravedad con %d carcamos" % len(D["carc"])],
          ["Sitio de vertido", "Planta de tratamiento"]]
    y = pl.tabla(x0, y - 12, dp, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Atarjeas de PVC serie 20 metrico de %d cm de diametro minimo; etiqueta de tramo: diametro (cm) - longitud (m) - pendiente (milesimas)." % round(Q["diam_ds"][0] * 100),
        "2. Descargas domiciliarias de PVC serie 20 de 15 cm con silleta y codo de 45 grados de 15 x 25 cm.",
        "3. Pozos de visita tipo comun hasta %.2f m; con caida libre o adosada donde la llegada queda mas de 0.60 m arriba de la plantilla." % Q["prof_max"],
        "4. Colchon minimo de %.2f m sobre el lomo del tubo. Plantilla de material de banco y acostillado compactado al 90 %%." % Q["colchon"],
        "5. Toda la red corre por vialidad o por la franja de servicio en area de cesion; ninguna linea cruza lotes.",
        "6. Solo se dibujan los tramos que conducen gasto. Cada pozo tiene una sola salida; el tramo que nace en un cruce arranca en su cabeza de atarjea.",
        "7. Los tramos marcados REVISAR rebasan un limite de llenado, velocidad o profundidad (ver memoria); los limites son supuestos a confirmar con el organismo operador."])
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 30, 30, 24, 52], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_DS-01_drenaje_sanitario")
    return dict(pozos=len(D["pozos"]), tramos=len(D["rows"]), revisar=len(rev), dos_salidas=int(D["dos_salidas"]), cortes_por_profundidad=len(D["cortes"]), long=Lt, pmax=pmax, hondos=int(hond), carcamos=len(D["carc"]), impulsion=sum(c["long"] for c in D["carc"]), emisor_cruza_lotes=bool(D["em"]["cruza"]))


# ------------------------------------------------------------------ agua potable
def calc_ap(E, Q, nodos, segs, ady):
    """Red abierta por las calles, alimentada por gravedad desde un tanque en el punto mas alto.
    Se revisan dos condiciones: dinamica (gasto maximo horario, gobierna la presion minima) y estatica (sin gasto, toda la
    zona a la cota del tanque o de la reductora, gobierna la presion maxima). Donde la presion estatica rebasaria la maxima
    se coloca una valvula reductora de presion (VRP) al inicio del tramo, y de ahi hacia abajo la piezometrica parte de la
    presion de salida de la valvula."""
    z = lambda k: nodos[k]["zr"]
    fu = max(nodos, key=z)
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
    h0 = z(fu) + Q["carga_fuente"]
    piez, est, zona, nz = {fu: h0}, {fu: h0}, {fu: 1}, 1
    for r in sorted(rows.values(), key=clave):
        q = acum[r["seg"]] * Q["hab_viv"] * Q["dotacion"] * Q["cvd"] * Q["cvh"] / 86400.0 / 1000.0
        d = next((x for x in Q["diam_ap"] if q / (math.pi * x * x / 4) <= Q["v_ap"]), Q["diam_ap"][-1])
        hf = 10.674 * q ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * segs[r["seg"]]["long"]
        he, hd, zn = est[r["up"]], piez[r["up"]], zona[r["up"]]
        vrp = he - z(r["dn"]) > Q["pres_max"] and z(r["up"]) + Q["vrp_salida"] < he
        if vrp:  # la valvula fija la piezometrica aguas abajo, con gasto y sin gasto
            he = z(r["up"]) + Q["vrp_salida"]
            hd = min(hd, he)
            nz += 1; zn = nz
        if not r.get("cierre"):
            piez[r["dn"]], est[r["dn"]], zona[r["dn"]] = hd - hf, he, zn
        r.update(d=d, q=q * 1000, hf=hf, acum=acum[r["seg"]], viv=segs[r["seg"]]["viv"], vrp=vrp, zona=zn, he=he, hd=hd,
                 pres=hd - hf - z(r["dn"]), pest=he - z(r["dn"]))
    for r in rows.values():  # un tramo de cierre no puede unir dos zonas de presion: su extremo lleva tapa ciega o valvula cerrada
        r["limite"] = bool(r.get("cierre")) and zona.get(r["dn"]) != r["zona"]
    return dict(rows=sorted(rows.values(), key=clave), fuente=fu, piez=piez, est=est, zona=zona, vrp=sum(1 for r in rows.values() if r["vrp"]),
                total=sum(s["viv"] for s in segs))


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
        if r["vrp"]:  # al inicio del tramo, aguas abajo del crucero
            v_ = g if math.dist(g.coords[0], nodos[r["up"]]["xy"]) <= math.dist(g.coords[-1], nodos[r["up"]]["xy"]) else LineString(list(g.coords)[::-1])
            m = v_.interpolate(min(8.0, 0.3 * v_.length))
            pl.linea([(m.x - 1.5, m.y - 1.0), (m.x + 1.5, m.y + 1.0), (m.x + 1.5, m.y - 1.0), (m.x - 1.5, m.y + 1.0)], "AP-VALVULA", True)
            pl.texto("VRP  sale a %.0f mca" % Q["vrp_salida"], m.x, m.y - 3, 1.5, "AP-VALVULA")
        if r["limite"]:
            e_ = nodos[r["dn"]]["xy"]
            pl.texto("tapa ciega (limite de zona de presion)", e_[0], e_[1] + 3, 1.2, "AP-VALVULA")
    for l in E["lotes"]:
        c = l["geom"].representative_point()
        gs = segs[l["seg"]]["geom"]
        q = gs.interpolate(gs.project(c))
        v = np.array([c.x - q.x, c.y - q.y]); v /= (np.linalg.norm(v) + 1e-9)
        pl.linea([(q.x, q.y), (q.x + v[0] * 6.0, q.y + v[1] * 6.0)], "AP-TOMA")
    filas = [["CUADRO DE CRUCEROS"], ["CRUCERO", "X", "Y", "COTA (m)", "PIEZOMETRICA (m)", "PRESION (mca)", "P. ESTATICA (mca)", "PIEZAS / NOTA"]]
    fuera, pr, pe = 0, [], []
    for k in sorted(nodos, key=lambda k: nodos[k]["num"]):
        x, y = nodos[k]["xy"]
        p = A["piez"].get(k, 0.0) - nodos[k]["zr"]
        ps = A["est"].get(k, 0.0) - nodos[k]["zr"]  # sin gasto: gobierna la presion maxima
        pr.append(p); pe.append(ps)
        mal = ps > Q["pres_max"] or p < Q["pres_min"]
        fuera += mal
        pl.circ(x, y, 0.8, "AP-CRUCERO")
        pl.texto("C-%02d  %.1f mca" % (nodos[k]["num"], p), x - 2.0, y - 2.2, 1.0, "AP-PRESION-ALTA" if mal else "AP-CRUCERO", "MR")
        nota = "tanque" if k == A["fuente"] else ("presion estatica alta: REVISAR" if ps > Q["pres_max"] else ("presion baja: REVISAR" if p < Q["pres_min"] else ("zona %d, aguas abajo de VRP" % A["zona"][k] if A["zona"].get(k, 1) > 1 else "")))
        filas.append(["C-%02d" % nodos[k]["num"], float(x), float(y), float(nodos[k]["zr"]), float(A["piez"].get(k, 0.0)), float(p), float(ps), nota])
    x, y = nodos[A["fuente"]]["xy"]
    pl.linea([(x - 5, y - 5), (x + 5, y - 5), (x + 5, y + 5), (x - 5, y + 5)], "AP-TANQUE", True)
    pl.texto("TANQUE DE REGULACION  cota piezometrica %.2f" % A["piez"][A["fuente"]], x, y + 8, 2.0, "AP-TANQUE")
    qmed = A["total"] * Q["hab_viv"] * Q["dotacion"] / 86400.0
    Lt = sum(segs[r["seg"]]["long"] for r in A["rows"])
    f = [["RESUMEN DE LA RED DE AGUA POTABLE"], ["CONCEPTO", "VALOR"], ["Viviendas servidas (incluye equivalentes)", float(A["total"])],
         ["Poblacion de proyecto (hab)", float(A["total"] * Q["hab_viv"])], ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Gasto medio diario (l/s)", float(qmed)],
         ["Gasto maximo diario (l/s)", float(qmed * Q["cvd"])], ["Gasto maximo horario (l/s)", float(qmed * Q["cvd"] * Q["cvh"])],
         ["Volumen de regulacion estimado (m3)", float(qmed * Q["cvd"] * 86.4 * 0.30)], ["Longitud de red (m)", float(Lt)], ["Tomas domiciliarias", len(E["lotes"])],
         ["Presion dinamica minima / maxima (mca)", "%.1f / %.1f" % (min(pr), max(pr))], ["Presion estatica maxima, sin gasto (mca)", float(max(pe))],
         ["Valvulas reductoras de presion (VRP)", int(A["vrp"])], ["Zonas de presion", len(set(A["zona"].values()))],
         ["Cruceros fuera de %d-%d mca" % (Q["pres_min"], Q["pres_max"]), int(fuera)]]
    for d in sorted({r["d"] for r in A["rows"]}):
        f.append(["Tuberia de %d mm (m)" % round(d * 1000), float(sum(segs[r["seg"]]["long"] for r in A["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Tuberia de agua potable de 102 mm (4 pulg) en lineas principales y 76 mm (3 pulg) en ramales; valvulas de seccionamiento en cada derivacion.",
        "2. Cada crucero se identifica con su numero, cota piezometrica y carga disponible en mca.",
        "3. Piezas especiales de fierro fundido (cruz, tee, codo, reduccion, extremidad, junta Gibault) con atraque de concreto; cajas de valvulas tipo 1 y 2.",
        "4. La red corre por la parte baja de la banqueta; tomas domiciliarias a cada lote.",
        "5. VRP = valvula reductora de presion: se coloca donde la presion estatica (sin gasto) rebasaria la maxima; sale a %.0f mca (supuesto a confirmar)." % Q["vrp_salida"],
        "6. La presion maxima se revisa en condicion estatica y la minima en condicion dinamica con el gasto maximo horario."])
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 26, 34, 30, 34, 56], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_AP-01_agua_potable")
    return dict(long=Lt, pmin=min(pr), pmax=max(pr), pest_max=max(pe), vrp=int(A["vrp"]), fuera=int(fuera), qmh=qmed * Q["cvd"] * Q["cvh"])


# ------------------------------------------------------------------ electrico: media tension, baja tension y alumbrado
NOM_AMP = "NOM-001-SEDE-2012, tabla 310-15(b)(16), aluminio a 75 C (DOF 29/11/2012): https://sidof.segob.gob.mx/notas/docFuente/5280609"
DEF_RE = dict(  # parametros electricos propios (editables desde --params); en el Excel van en azul en la hoja ELECTRICO
    kvas_trafo=[25.0, 37.5, 50.0, 75.0, 100.0],  # capacidades de transformador pedestal monofasico; se elige la menor que cumple
    coinc=[[0, 1.0], [5, 1.0], [10, 1.0], [20, 1.0], [30, 1.0], [40, 1.0]],  # [viviendas desde, factor de coincidencia]; 1.0 = sin reduccion
    coinc_fuente="Sin fuente verificada: capturar la tabla de la factibilidad o de las bases de diseno de CFE",
    fp=0.90, x_bt=0.14, v_bt=240.0, max_acom_reg=4, long_acom_max=15.0,
    v_al=240.0, dv_al_max=3.0, cables_al=[["Al XLP 6 AWG", 2.16, 50.0], ["Al XLP 4 AWG", 1.36, 65.0], ["Al XLP 2 AWG", 0.85, 90.0]],
    kv_mt=23.0, r_mt=0.69, x_mt=0.17,
    # comercio: "monofasico" (misma serie que la vivienda) o "trifasico" (serie propia); se declara en plano y memoria
    com_sistema="monofasico", kvas_trafo_3f=[30.0, 45.0, 75.0, 112.5, 150.0, 225.0, 300.0],
    com_kva_bt=10.0,  # supuesto: el comercio con demanda hasta este valor se alimenta en baja tension del transformador vecino; 0 = siempre transformador propio
    viv_min_trafo=10)  # supuesto: una calle con menos viviendas que estas no lleva transformador propio; se cuelga del vecino si cumple caida y cargabilidad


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


def _sale(g, p):
    """Extremo de la linea g mas cercano a p y direccion (unitaria) con que la linea sale por ese extremo."""
    c = list(g.coords)
    a, o = (c[0], c[1]) if math.dist(c[0], p) <= math.dist(c[-1], p) else (c[-1], c[-2])
    d = math.dist(a, o) or 1.0
    return a, ((a[0] - o[0]) / d, (a[1] - o[1]) / d)


def _alarga(g, p, d):
    """La linea g prolongada en recta una distancia d por el extremo mas cercano a p."""
    a, u = _sale(g, p)
    c = list(g.coords)
    q = (a[0] + d * u[0], a[1] + d * u[1])
    return LineString([q] + c) if a == c[0] else LineString(c + [q])


def _une(g1, g2, pn, UL):
    """Liga entre los extremos de dos tramos que llegan al mismo crucero, sin diagonales: cada tramo se prolonga en su direccion hasta
    encontrarse (escuadra); si son paralelos, el cruce se hace perpendicular a la calle. Si tocara un lote se pasa por el centro del crucero."""
    (a, u), (b, w) = _sale(g1, pn), _sale(g2, pn)
    if math.dist(a, b) < 0.3:
        return None
    den = u[0] * w[1] - u[1] * w[0]
    d0 = math.dist(a, b)
    xs = []
    if abs(den) > 0.25:
        t = ((b[0] - a[0]) * w[1] - (b[1] - a[1]) * w[0]) / den
        xs.append((a[0] + t * u[0], a[1] + t * u[1]))
    t = (a[0] - b[0]) * w[0] + (a[1] - b[1]) * w[1]  # pie de la perpendicular desde a sobre la recta del otro tramo
    xs.append((b[0] + t * w[0], b[1] + t * w[1]))
    ops = []
    for x in xs:
        if math.dist(x, a) + math.dist(x, b) <= 1.6 * d0 + 1.0:
            ops.append(LineString([a] + ([x] if min(math.dist(x, a), math.dist(x, b)) > 0.05 else []) + [b]))
    ops += [LineString([a, pn, b]), LineString([a, b])]
    return next((o for o in ops if not o.intersects(UL)), ops[0])


def _a_banqueta(BQ, AR, q):
    """El punto q si ya esta fuera del arroyo de la calle; si no, el punto mas cercano de la banqueta."""
    p = Point(q)
    if BQ.is_empty or not AR.contains(p):
        return (p.x, p.y)
    r = nearest_points(BQ, p)[0]
    return (r.x, r.y)


def _lado(g, d):
    """Paralela al eje para la red electrica: antes se quitan los quiebres de centimetros del eje, que al desplazarlo dan picos fuera de la calle."""
    return lado(g.simplify(0.3), d)


def calc_re(E, Q, nodos, segs, ady):
    """Todo corre por vialidad. Los lotes se agrupan por calle y cadenamiento; cada grupo tiene su transformador en la banqueta
    de esa misma calle (en el lindero entre dos lotes) y sus circuitos de baja tension salen por los dos paramentos.
    La demanda lleva factor de coincidencia por numero de viviendas y la capacidad del transformador es la menor que cumple.
    Una calle con muy pocas viviendas y el comercio chico no llevan transformador propio: se cuelgan en baja tension del vecino."""
    Q = _qre(Q)
    V, LT = E["vias"], E["lotes"]
    tot = sum(s["viv"] for s in segs)
    kmax = float(Q["kva_trafo"])  # PARAMETROS!B18 queda como la capacidad maxima admitida
    kvas = sorted(k for k in Q["kvas_trafo"] if k <= kmax + 1e-9) or [kmax]
    lim = kmax * Q["carga_trafo"]
    cap = max([n for n in range(1, 400) if n * Q["kva_viv"] * _fc(Q, n) <= lim + 1e-9] or [1])  # viviendas por transformador
    fr = E["P"]["lote"]["frente"]
    calle_de = lambda iv: V[iv].get("calle", V[iv]["id"])
    info = []
    for i, l in enumerate(LT):
        iv = segs[l["seg"]]["via"]
        g = V[iv]["geom"]
        c = l["geom"].centroid
        s_ = g.project(c)
        a, b = g.interpolate(max(s_ - 0.5, 0)), g.interpolate(min(s_ + 0.5, g.length))
        sd = 1 if (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x) > 0 else -1
        fs = [g.project(Point(q)) for q in l["geom"].exterior.coords if g.distance(Point(q)) < V[iv]["R"] / 2 + 1.0]  # frente real del lote sobre el eje
        f0, f1 = (min(fs), max(fs)) if fs and max(fs) - min(fs) > 2.0 else (s_ - fr / 2, s_ + fr / 2)
        info.append(dict(i=i, iv=iv, s=s_, sd=sd, calle=calle_de(iv), cad=cad_de(V[iv], s_), f0=f0, f1=f1))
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
        arr = [x for d in ls for x in (d["f0"], d["f1"])]
        for a_, b_ in zip(ls, ls[1:]):
            s = lind(a_, b_)
            arr += [s] if s is not None else []
        linds[key] = sorted(arr)
    verde = unary_union(E["acd"] + E["islas"]) if (E["acd"] or E["islas"]) else Polygon()
    tr, bt, reg, de, acom = [], [], [], {}, []
    ULi = unary_union([l["geom"] for l in LT] + E["cb"] + E["cc"]).buffer(-0.4)
    ULl = unary_union([l["geom"] for l in LT]).buffer(-0.4)
    ULc = unary_union([l["geom"] for l in LT] + E["cb"] + E["cc"]).buffer(-0.05)  # propiedad privada, al pano
    AR = E["arroyo"].buffer(-0.05)  # arroyo de las calles: ahi no va ningun registro, poste ni transformador
    BQ = E["vial"].difference(E["arroyo"])
    BQm = BQ.buffer(-0.55) if not BQ.buffer(-0.55).is_empty else BQ  # media banqueta
    BQ = BQ.buffer(-0.3) if not BQ.buffer(-0.3).is_empty else BQ  # franja de banqueta
    vbt = Q["v_bt"]
    capc = lambda c: c[2] if len(c) > 2 else 1e9
    off_bt = lambda i: V[segs[i]["via"]]["R"] / 2 - 0.8
    off_al = lambda i: V[segs[i]["via"]]["arroyo"] / 2 + 0.4

    def ancla(t):
        """Punto de la red de calles frente al transformador (tramo mas cercano y posicion sobre el)."""
        p = Point(t["xy"])
        i = min(range(len(segs)), key=lambda i: segs[i]["geom"].distance(p))
        t["seg"], t["ss"] = i, segs[i]["geom"].project(p)

    _rt = {}

    def ruta(j):
        """Camino mas corto por la red de calles desde el transformador j."""
        if j not in _rt:
            s = segs[tr[j]["seg"]]
            _rt[j] = _dij(segs, ady, {s["a"]: tr[j]["ss"], s["b"]: s["long"] - tr[j]["ss"]})
        return _rt[j]

    def camino(j, off, e=None, dest=None):
        """Lineas por la banqueta, del transformador j al crucero e o al punto dest = (tramo, posicion, xy). Los quiebres van en escuadra.
        Devuelve (lineas, ultima linea sobre calle)."""
        t, (dist, padre) = tr[j], ruta(j)
        s = segs[t["seg"]]
        piezas = []
        if dest is not None and dest[0] == t["seg"]:
            lo, hi = sorted((t["ss"], dest[1]))
            if hi - lo > 0.5:
                piezas.append((substring(s["geom"], lo, hi), t["seg"], None))
        else:
            if dest is not None:
                sg = segs[dest[0]]
                e = sg["a"] if dist.get(sg["a"], 1e18) + dest[1] <= dist.get(sg["b"], 1e18) + sg["long"] - dest[1] else sg["b"]
            k, pz = e, []
            while padre.get(k):
                u, i = padre[k]
                pz.append((i, k)); k = u
            g0 = substring(s["geom"], 0.0, t["ss"]) if k == s["a"] else substring(s["geom"], t["ss"], s["long"])
            if g0.length > 0.5:
                piezas.append((g0, t["seg"], nodos[k]["xy"]))
            piezas += [(segs[i]["geom"], i, nodos[kk]["xy"]) for i, kk in reversed(pz)]
            if dest is not None:
                gl = substring(sg["geom"], 0.0, dest[1]) if e == sg["a"] else substring(sg["geom"], dest[1], sg["long"])
                if gl.length > 0.5:
                    piezas.append((gl, dest[0], None))
        geo, ant, pn = [], None, None
        for g_, i, sig in piezas:
            # se sigue por la banqueta del lado donde ya viene la linea (o donde esta el transformador): menos cruces de arroyo
            gi = min((_lado(g_, off(i)), _lado(g_, -off(i))), key=lambda o: o.distance(Point(t["xy"])) if ant is None else math.dist(_punta(ant, pn), _punta(o, pn)))
            if ant is None:
                q = nearest_points(gi, Point(t["xy"]))[0]
                if math.dist((q.x, q.y), t["xy"]) > 0.3:
                    geo.append(LineString([t["xy"], (q.x, q.y)]))
            else:
                u_ = _une(ant, gi, pn, ULi)
                if u_ is not None:
                    geo.append(u_)
            geo.append(gi); ant, pn = gi, sig
        if dest is not None:
            if ant is None:
                geo.append(LineString([t["xy"], dest[2]]))
            else:
                q = nearest_points(ant, Point(dest[2]))[0]
                if math.dist((q.x, q.y), dest[2]) > 0.3:
                    geo.append(LineString([(q.x, q.y), dest[2]]))
        return geo, ant

    def registros(dd, ln, gg):
        """Registros en el lindero entre dos lotes: uno por cada grupo de hasta max_acom_reg acometidas, siempre en banqueta."""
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
            qb = _a_banqueta(BQ, AR, (q.x, q.y))
            if math.dist(qb, (q.x, q.y)) > 0.3:  # el circuito pasa por el arroyo (retorno, crucero): el registro se saca a la banqueta
                if LineString([(q.x, q.y), qb]).intersects(ULi):
                    qb = (q.x, q.y)
                else:
                    bt.append(dict(tr=len(tr) - 1, geom=LineString([(q.x, q.y), qb]), lotes=0, liga=True))
            reg.append(qb)
            for d in ch:
                acom.append(dict(lote=d["i"], reg=len(reg) - 1))

    def linea_bt(gg, vv, s0, s1, sd):
        for off in (0.8, 1.1, 1.5, 2.2, 3.0):  # siempre dentro de la banqueta o el arroyo: nunca sobre un lote
            ln = _lado(substring(gg, s0, s1), sd * (vv["R"] / 2 - off))
            if not ln.intersects(ULc):
                break
        return ln

    def sitio(med):
        """Banqueta, en el lindero real entre el lote y su vecino."""
        v = V[med["iv"]]
        g = v["geom"]
        st = min(max(lind_de(med), 1.0), g.length - 1.0)
        return st, _lado(g, med["sd"] * (v["R"] / 2 - 0.8)).interpolate(st / g.length, normalized=True)

    def grupo(calle, grp):
        """Un transformador para el grupo de lotes (misma calle, cadenamientos consecutivos) y sus circuitos de baja tension."""
        centro = sorted(grp, key=lambda d: abs(grp.index(d) - len(grp) // 2))
        # el transformador va en el lindero del lote central; si ese punto cae en el arroyo (retorno, crucero) se toma el lote siguiente
        med = next((d for d in centro if not AR.contains(sitio(d)[1]) and not ULi.contains(sitio(d)[1])), centro[0])
        st, pt_ = sitio(med)
        v = V[med["iv"]]
        g = v["geom"]
        jt = len(tr)
        cadt = cad_de(v, st)
        tr.append(dict(xy=(pt_.x, pt_.y), viv=float(len(grp)), verde=(not verde.is_empty and verde.distance(pt_) < 3.0), nodo=cerca(nodos, (pt_.x, pt_.y)), calle=calle, cad=cadt))
        ancla(tr[-1])
        for d in grp:
            de[d["i"]] = jt
        # cruce de calle frente al transformador (perpendicular al eje) para alimentar el paramento opuesto
        po = _lado(g, -med["sd"] * (v["R"] / 2 - 0.8)).interpolate(st / g.length, normalized=True)
        sub = {}
        for d in grp:
            sub.setdefault((d["iv"], d["sd"]), []).append(d)
        if any(k == (med["iv"], -med["sd"]) for k in sub):
            bt.append(dict(tr=jt, geom=LineString([(pt_.x, pt_.y), (po.x, po.y)]), lotes=0, liga=True))
        for (iv, sd), dd in sub.items():
            vv, gg = V[iv], V[iv]["geom"]
            dd.sort(key=lambda x: x["s"])
            s0, s1 = max(dd[0]["s"] - fr / 2, 0.0), min(dd[-1]["s"] + fr / 2, gg.length)
            if iv == med["iv"]:
                s0, s1 = min(s0, st), max(s1, st)  # el circuito llega hasta el transformador o su cruce
            if s1 - s0 < 2:
                s0, s1 = max(s0 - 1.0, 0.0), min(s1 + 1.0, gg.length)
            ln = linea_bt(gg, vv, s0, s1, sd)
            registros(dd, ln, gg)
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
            dvc = lambda c: 100 * 2 * amp * _zef(Q, c[1]) * leq / 1000 / vbt  # caida con R cos(fi) + X sen(fi)
            cal = next((c for c in Q["cables_bt"] if dvc(c) <= Q["dv_max"] and imax <= capc(c)), Q["cables_bt"][-1])
            bt.append(dict(tr=jt, geom=ln, lotes=len(dd), nram=peor[0], nmax=nmax, leq=leq, amp=amp, imax=imax, cap=capc(cal), cable=cal[0], r=cal[1], z=_zef(Q, cal[1]), calle=calle, dv=dvc(cal)))

    def cuelga(j, calle, ds, probar):
        """Calle con muy pocas viviendas: se alimenta en baja tension desde el transformador j por la banqueta. Devuelve False si no cumple."""
        dist = ruta(j)[0]
        n = len(ds)
        amp_tot = n * Q["kva_viv"] * _fc(Q, n) * 1000 / vbt
        sub, plan = {}, []
        for d in ds:
            sub.setdefault((d["iv"], d["sd"]), []).append(d)
        for (iv, sd), dd in sub.items():
            vv, gg = V[iv], V[iv]["geom"]
            dd.sort(key=lambda x: x["s"])
            e = min({k for s in segs if s["via"] == iv for k in (s["a"], s["b"])}, key=lambda k: dist.get(k, 1e18))
            if dist.get(e, 1e18) > 1e17:
                return False
            se = gg.project(Point(nodos[e]["xy"]))
            s0, s1 = max(min(se, dd[0]["s"] - fr / 2), 0.0), min(max(se, dd[-1]["s"] + fr / 2), gg.length)
            amp = amp_tot  # del lado seguro: todo el circuito se revisa con la corriente de la calle completa
            # alimentador completo desde el transformador mas la mitad del paramento (carga repartida)
            leq = dist[e] + max(abs(x["s"] - se) for x in dd) / 2 + fr / 2
            dvc = lambda c: 100 * 2 * amp * _zef(Q, c[1]) * leq / 1000 / vbt
            cal = next((c for c in Q["cables_bt"] if dvc(c) <= Q["dv_max"] and amp_tot <= capc(c)), None)
            if cal is None:
                return False
            plan.append((e, iv, sd, dd, s0, s1, dict(tr=j, lotes=len(dd), nram=n, nmax=n, leq=leq, amp=amp, imax=amp_tot, cap=capc(cal), cable=cal[0], r=cal[1], z=_zef(Q, cal[1]), calle=calle, dv=dvc(cal), colgado=True)))
        if probar:
            return True
        hechos = {}
        for e, iv, sd, dd, s0, s1, c_ in plan:
            if e not in hechos:
                geo, ult = camino(j, off_bt, e=e)
                hechos[e] = ult
                bt.extend(dict(tr=j, geom=g_, lotes=0, liga=True) for g_ in geo)
            ln = linea_bt(V[iv]["geom"], V[iv], s0, s1, sd)
            u_ = _une(hechos[e], ln, nodos[e]["xy"], ULi) if hechos[e] is not None else LineString([tr[j]["xy"], _punta(ln, tr[j]["xy"])])
            if u_ is not None:
                bt.append(dict(tr=j, geom=u_, lotes=0, liga=True))
            n_bt = len(bt)
            registros(dd, ln, V[iv]["geom"])
            for b_ in bt[n_bt:]:  # las derivaciones a registro recien creadas son de este transformador
                b_["tr"] = j
            bt.append(dict(c_, geom=ln))
        for d in ds:
            de[d["i"]] = j
        tr[j]["viv"] += float(n)
        tr[j]["colgadas"] = tr[j].get("colgadas", 0) + n
        return True

    nmin = max(1, int(Q["viv_min_trafo"]))
    chicas = {c_: ds for c_, ds in por.items() if len(ds) < nmin}
    if len(chicas) == len(por):
        chicas = {}
    sueltos = {}  # los lotes de una calle chica se reparten por tramo de calle: cada tramo se cuelga de su transformador mas cercano
    for c_, ds in chicas.items():
        for d in ds:
            sueltos.setdefault((c_, d["iv"]), []).append(d)
    for calle, ds in por.items():
        if calle in chicas:
            continue
        ds.sort(key=lambda d: d["cad"])
        m = max(1, math.ceil(len(ds) / cap))
        for j in range(m):
            grp = ds[round(j * len(ds) / m):round((j + 1) * len(ds) / m)]
            if grp:
                grupo(calle, grp)
    sin_vecino = 0
    for (calle, _), ds in sueltos.items():  # se cuelga del transformador mas cercano por la calle que conserve cargabilidad y caida de tension
        ds.sort(key=lambda d: d["cad"])
        nod = {k for d in ds for s in segs if s["via"] == d["iv"] for k in (s["a"], s["b"])}
        ops = sorted((min(ruta(j)[0].get(k, 1e18) for k in nod), j) for j in range(len(tr)))
        j = next((j for dj, j in ops if dj < 1e17 and (tr[j]["viv"] + len(ds)) * Q["kva_viv"] * _fc(Q, tr[j]["viv"] + len(ds)) <= lim + 1e-9 and cuelga(j, calle, ds, True)), None)
        if j is None:
            sin_vecino += 1
            grupo(calle, ds)
        else:
            cuelga(j, calle, ds, False)
    # acometidas: del registro de su grupo al frente del lote; si la recta tocara un lote se toma el registro vecino que no lo haga
    ULa = unary_union([l["geom"] for l in LT]).buffer(-0.05)
    RG = np.array(reg) if reg else np.zeros((0, 2))
    nreg = {}
    for a_ in acom:
        nreg[a_["reg"]] = nreg.get(a_["reg"], 0) + 1
    for a_ in acom:
        l = LT[a_["lote"]]
        sg = segs[l["seg"]]["geom"]
        f_ = l["geom"].exterior.interpolate(l["geom"].exterior.project(sg.interpolate(sg.project(l["geom"].centroid))))  # punto del frente del lote
        a_["f"], a_["cruza"] = (f_.x, f_.y), False
        if LineString([reg[a_["reg"]], a_["f"]]).intersects(ULa):
            orden = np.argsort(np.linalg.norm(RG - np.array(a_["f"]), axis=1))[:8]
            k = next((int(k) for k in orden if nreg.get(int(k), 0) < Q["max_acom_reg"] and not LineString([tuple(RG[k]), a_["f"]]).intersects(ULa)), None)
            if k is None:
                a_["cruza"] = True
            else:
                nreg[a_["reg"]] -= 1; nreg[k] = nreg.get(k, 0) + 1
                a_["reg"] = k
        a_["long"] = math.dist(reg[a_["reg"]], a_["f"])
        if a_["long"] > Q["long_acom_max"] or a_["cruza"]:  # lote irregular lejos de su registro: registro propio frente al lote, en banqueta
            d = info[a_["lote"]]
            vv, gg = V[d["iv"]], V[d["iv"]]["geom"]
            lb = _lado(gg, d["sd"] * (vv["R"] / 2 - 0.8))
            ops = [lb.interpolate(lb.project(gg.interpolate(min(max(lind_de(d), 0.0), gg.length)))), nearest_points(BQ, f_)[0] if not BQ.is_empty else f_]
            ops = [Point(_a_banqueta(BQ, AR, (q.x, q.y))) for q in ops]
            ops = [q for q in ops if not LineString([(q.x, q.y), a_["f"]]).intersects(ULa) and not ULi.contains(q)]
            q = next((q for q in ops if math.dist((q.x, q.y), a_["f"]) <= Q["long_acom_max"]), None)  # de preferencia en el lindero; si no alcanza, frente al lote
            if q is not None and (a_["cruza"] or math.dist((q.x, q.y), a_["f"]) < a_["long"]):
                reg.append((q.x, q.y))
                nreg[a_["reg"]] -= 1; nreg[len(reg) - 1] = 1
                a_["reg"], a_["long"], a_["cruza"] = len(reg) - 1, math.dist((q.x, q.y), a_["f"]), False
    # --- comercio: el chico se alimenta en baja tension del transformador vecino; el resto lleva transformador propio (sin factor de coincidencia)
    nom = E["P"]["lote"]["frente"] * E["P"]["lote"]["fondo"]
    tri = str(Q["com_sistema"]).strip().lower().startswith("tri")
    kcom = sorted(float(k) for k in Q["kvas_trafo_3f"]) if tri else kvas
    limc = kcom[-1] * Q["carga_trafo"]
    com_bt = []
    for ig, g in enumerate(E["cb"]):
        eq = round(g.area / nom, 1)
        kva_c = eq * Q["kva_viv"]
        otros = unary_union([l["geom"] for l in LT] + [o for k, o in enumerate(E["cb"]) if k != ig] + E["cc"] + E["acd"])
        cand = [q for q in list(g.exterior.coords)[:-1] if E["vial"].distance(Point(q)) < 1.5] or [g.representative_point().coords[0]]
        cand.sort(key=lambda q: otros.distance(Point(q)) > 0.3)  # de preferencia en el lindero con otro predio
        banq = lambda q: (lambda r: (r.x, r.y))(nearest_points(BQm, Point(q))[0]) if not BQm.is_empty and BQm.distance(Point(q)) < 2.5 else q
        hecho = False
        if tr and 0 < kva_c <= Q["com_kva_bt"] + 1e-9:
            p = banq(cand[0])
            i2 = min(range(len(segs)), key=lambda i: segs[i]["geom"].distance(Point(p)))
            s2 = segs[i2]["geom"].project(Point(p))
            amp = kva_c * 1000 / vbt
            ops = []
            for j, t in enumerate(tr):
                if t.get("com"):
                    continue
                dist = ruta(j)[0]
                lf = abs(t["ss"] - s2) if t["seg"] == i2 else min(dist.get(segs[i2]["a"], 1e18) + s2, dist.get(segs[i2]["b"], 1e18) + segs[i2]["long"] - s2)
                ops.append((lf, j))
            for lf, j in sorted(ops):
                leq = lf + V[segs[i2]["via"]]["R"]  # carga concentrada en la punta; se suma un cruce de calle
                dvc = lambda c: 100 * 2 * amp * _zef(Q, c[1]) * leq / 1000 / vbt
                cal = next((c for c in Q["cables_bt"] if dvc(c) <= Q["dv_max"] and amp <= capc(c)), None)
                if lf > 1e17 or cal is None or (tr[j]["viv"] + eq) * Q["kva_viv"] * _fc(Q, tr[j]["viv"] + eq) > lim + 1e-9:
                    continue
                geo, _ = camino(j, off_bt, dest=(i2, s2, p))
                if not geo or any(g_.intersects(ULi) for g_ in geo):
                    continue
                bt.extend(dict(tr=j, geom=g_, lotes=0, liga=True) for g_ in geo[:-1])
                bt.append(dict(tr=j, geom=geo[-1], lotes=eq, nram=eq, nmax=eq, leq=leq, amp=amp, imax=amp, cap=capc(cal), cable=cal[0], r=cal[1], z=_zef(Q, cal[1]), calle="COMERCIO (viv. equiv.)", dv=dvc(cal), com=True))
                tr[j]["viv"] += eq
                tr[j]["com_bt"] = tr[j].get("com_bt", 0.0) + eq
                com_bt.append(p)
                hecho = True
                break
        if not hecho:
            m = max(1, math.ceil(kva_c / limc))
            for j in range(m):
                p = banq(cand[(j * max(1, len(cand) // m)) % len(cand)])
                tr.append(dict(xy=p, viv=eq / m, verde=False, com=True, tri=tri, nodo=cerca(nodos, p), calle="", cad=0.0))
                ancla(tr[-1])
    for g in E["cc"]:
        min(tr, key=lambda t: math.dist(t["xy"], g.centroid.coords[0]))["viv"] += 1.0
    # --- alumbrado: todas las calles. El poste va en banqueta, en el lindero entre dos lotes mas cercano; nunca dentro del arroyo de un crucero
    # ni de un retorno. La separacion maxima se revisa con la distancia real entre postes consecutivos.
    lum, cir, lum_calle, pos, cir_calle = [], [], {}, [], {}
    sep_real, sep = 0.0, float(Q["sep_lum"])
    punta_de = lambda g_: (g_.coords[0], g_.coords[-1])
    VI = E["vial"].buffer(0.2)
    for iv in sorted(range(len(V)), key=lambda i: (V[i]["tipo"] != "C", -V[i]["geom"].length, i)):
        v = V[iv]
        g = v["geom"]
        if g.length < 5:
            continue
        cl = calle_de(iv)
        lados = {sd: _lado(g, sd * (v["arroyo"] / 2 + 0.4)) for sd in (1, -1)}
        pt = lambda s_, sd: (lambda q: (q.x, q.y))(lados[sd].interpolate(lados[sd].project(g.interpolate(s_))))
        est = [k * 0.5 for k in range(int(g.length / 0.5) + 1)]
        val = {sd: [s_ for s_ in est if not AR.contains(Point(pt(s_, sd))) and VI.contains(Point(pt(s_, sd)))] for sd in (1, -1)}
        if not val[1] and not val[-1]:
            continue
        val = {sd: val[sd] or val[-sd] for sd in (1, -1)}
        sA, sB = min(val[1][0], val[-1][0]), max(val[1][-1], val[-1][-1])
        lds = {sd: [x for x in linds.get((iv, sd), []) if sA <= x <= sB and not AR.contains(Point(pt(x, sd)))] for sd in (1, -1)}
        frente = {sd: [(d["f0"], d["f1"]) for d in vec.get((iv, sd), [])] for sd in (1, -1)}

        def pon(s_, sd):
            """Estacion del poste: el lindero mas cercano; donde no hay lotes de frente, la estacion pedida (fuera del arroyo)."""
            c_ = [x for x in lds[sd] if abs(x - s_) <= 0.6 * fr]
            if c_:
                return min(c_, key=lambda x: abs(x - s_))
            s2 = min(val[sd], key=lambda x: abs(x - s_))
            if any(lo + 0.8 < s2 < hi - 0.8 for lo, hi in frente[sd]) and lds[sd]:  # caeria a media fachada: se lleva al lindero aunque quede mas lejos
                return min(lds[sd], key=lambda x: abs(x - s_))
            return s2

        n0 = max(2 if sB - sA > 20 else 1, int(math.ceil((sB - sA) / sep)) + 1)
        for n in range(n0, n0 + 16):  # si al mover postes al lindero se abre un claro mayor al maximo, se agrega un poste
            ps = []
            for j in range(n):
                s_ = sA + j * (sB - sA) / (n - 1) if n > 1 else (sA + sB) / 2
                sd = 1 if (j % 2 == 0 or v["tipo"] != "C") else -1
                s2 = pon(s_, sd)
                q = pt(s2, sd)
                ya = next((e_ for e_ in lum if math.dist(e_, q) < 6.0), None)  # poste de otra calle a menos de 6 m: se aprovecha, no se duplica
                if ps and math.dist(ps[-1][2], ya or q) < 5.0:
                    continue
                ps.append((s2, sd, ya or q, ya is None))
            claro = max([math.dist(a_[2], b_[2]) for a_, b_ in zip(ps, ps[1:])] or [0.0])
            if claro <= sep + 1e-6:
                break
        sep_real = max(sep_real, claro)
        for s2, sd, q, nuevo in ps:
            if nuevo:
                lum.append(q); pos.append(dict(calle=cl, cad=cad_de(v, s2), iv=iv, sd=sd))
                lum_calle[cl] = lum_calle.get(cl, 0) + 1
        # circuito por la banqueta entre el primer y el ultimo poste; se prolonga hasta el crucero donde la calle continua en otro tramo
        s_min, s_max = min(p_[0] for p_ in ps), max(p_[0] for p_ in ps)
        for s_e, pe in ((0.0, g.coords[0]), (g.length, g.coords[-1])):
            if any(k != iv and calle_de(k) == cl and min(math.dist(pe, V[k]["geom"].coords[0]), math.dist(pe, V[k]["geom"].coords[-1])) < 1.5 for k in range(len(V))):
                s_min, s_max = min(s_min, s_e), max(s_max, s_e)
        if s_max - s_min < 1.0:
            s_min, s_max = max(s_min - 1.0, 0.0), min(s_max + 1.0, g.length)
        usados = sorted({p_[1] for p_ in ps})
        nuevas = [_lado(substring(g, s_min, s_max), sd * (v["arroyo"] / 2 + 0.4)) for sd in usados]
        if len(nuevas) == 2:  # avenida con postes en los dos paramentos: un cruce perpendicular liga los dos lados
            a_, b_ = nuevas[0].interpolate(0.5, normalized=True), None
            b_ = nearest_points(nuevas[1], a_)[0]
            nuevas.append(LineString([(a_.x, a_.y), (b_.x, b_.y)]))
        for s2, sd, q, nuevo in ps:  # poste aprovechado de otra calle o fuera de la linea: derivacion corta
            q0 = nearest_points(nuevas[usados.index(sd)], Point(q))[0]
            if nuevo and math.dist((q0.x, q0.y), q) > 0.5:
                nuevas.append(LineString([(q0.x, q0.y), q]))
        prev = [o for o in cir_calle.get(cl, []) if o["iv"] != iv]
        for g_ in nuevas[:len(usados)] if prev else []:  # continuidad con los otros tramos de la misma calle: si las puntas no coinciden, cruce en escuadra
            for pe in punta_de(g_):
                pn = min((g.coords[0], g.coords[-1]), key=lambda x: math.dist(x, pe))
                if math.dist(pn, pe) > v["R"]:
                    continue
                dmin = lambda o: min(math.dist(pe, x) for x in punta_de(o["g"]))
                o = min(prev, key=dmin)
                if 0.5 < dmin(o) < v["R"] + 3.0 and min(math.dist(pn, x) for x in punta_de(V[o["iv"]]["geom"])) < 1.5:
                    u_ = _une(g_, o["g"], pn, ULi)
                    if u_ is not None:
                        nuevas.append(u_)
        cir_calle.setdefault(cl, []).extend(dict(iv=iv, g=g_) for g_ in nuevas[:len(usados)])
        cir += nuevas
    esq2 = {}  # vertices de lote compartidos por dos lotes (linderos) para rematar los retornos
    for l in LT:
        for q in list(l["geom"].exterior.coords)[:-1]:
            esq2.setdefault((round(q[0], 1), round(q[1], 1)), []).append(q)
    esq2 = [qs[0] for qs in esq2.values() if len(qs) > 1 and E["vial"].distance(Point(qs[0])) < 0.3]
    nfin = 0
    for c in E["finales"]:  # remate de retorno: en la banqueta del fondo, en un lindero; se suma al circuito de la calle a la que pertenece
        iv = min(range(len(V)), key=lambda i: V[i]["geom"].distance(Point(c[0], c[1])))
        g = V[iv]["geom"]
        s_ = g.project(Point(c[0], c[1]))
        o = g.interpolate(s_ - 3.0 if s_ > g.length / 2 else s_ + 3.0)
        dn = math.dist((o.x, o.y), c[:2]) or 1.0
        u = ((c[0] - o.x) / dn, (c[1] - o.y) / dn)
        rb = E["arroyo"].exterior.distance(Point(c[0], c[1])) + 3.0
        cs = [q for q in esq2 if math.dist(q, c[:2]) < rb and (q[0] - c[0]) * u[0] + (q[1] - c[1]) * u[1] > 0]
        q = None
        if cs:
            b = max(cs, key=lambda q_: (q_[0] - c[0]) * u[0] + (q_[1] - c[1]) * u[1])
            db = math.dist(b, c[:2])
            q = (b[0] + 0.6 * (c[0] - b[0]) / db, b[1] + 0.6 * (c[1] - b[1]) / db)
        if q is None or AR.contains(Point(q)) or ULi.contains(Point(q)):
            q = _a_banqueta(BQ, AR, (c[0] + u[0] * (rb - 3.0), c[1] + u[1] * (rb - 3.0)))
        if any(math.dist(q, e_) < 5.0 for e_ in lum):
            continue
        cl = calle_de(iv)
        lum.append(q); pos.append(dict(calle=cl, cad=cad_de(V[iv], s_), iv=iv, sd=0))
        nfin += 1
        lc = [o_["g"] for o_ in cir_calle.get(cl, []) if o_["iv"] == iv]
        if not lc:  # tramo corto sin postes propios (solo el retorno): su circuito corre por la banqueta y se liga al resto de la calle
            gn = _lado(g, V[iv]["arroyo"] / 2 + 0.4)
            prev = [o_ for o_ in cir_calle.get(cl, []) if o_["iv"] != iv]
            pn = g.coords[0] if s_ > g.length / 2 else g.coords[-1]
            if prev:
                o_ = min(prev, key=lambda o_: o_["g"].distance(Point(pn)))
                u_ = _une(gn, o_["g"], pn, ULi) if min(math.dist(_punta(o_["g"], pn), pn), o_["g"].distance(Point(pn))) < V[iv]["R"] + 3.0 else None
                if u_ is not None and min(math.dist(_punta(o_["g"], pn), pn), 99.0) < V[iv]["R"] + 3.0:
                    cir.append(u_)
            cir.append(gn); cir_calle.setdefault(cl, []).append(dict(iv=iv, g=gn))
            lc = [gn]
        if lc:
            q0 = nearest_points(min(lc, key=lambda g_: g_.distance(Point(q))), Point(q))[0]
            if math.dist((q0.x, q0.y), q) > 0.5:
                cir.append(LineString([(q0.x, q0.y), q]))
    if nfin:
        lum_calle["Remates de retorno"] = nfin
    # --- circuitos de alumbrado: uno por calle, alimentado desde el transformador habitacional mas cercano por vialidad
    il = Q["w_lum"] / Q["fp"] / Q["v_al"]  # corriente por luminaria
    kal = Q["w_lum"] / Q["fp"] / 1000.0  # kVA por luminaria
    cadn = {}  # calle -> {nodo: cadenamiento}
    for s in segs:
        v = V[s["via"]]
        for k in (s["a"], s["b"]):
            cadn.setdefault(v.get("calle", v["id"]), {})[k] = cad_de(v, v["geom"].project(Point(nodos[k]["xy"])))
    hab = [j for j, t in enumerate(tr) if not t.get("com")] or list(range(len(tr)))
    al, al_geo = [], []
    dem0 = lambda t: t["viv"] * Q["kva_viv"] * (1.0 if t.get("com") else _fc(Q, t["viv"])) + t.get("kva_al", 0.0)
    for cl in sorted({p["calle"] for p in pos}, key=lambda c_: -sum(1 for p in pos if p["calle"] == c_)):
        pp = [p for p in pos if p["calle"] == cl]
        mios = [j for j in hab if tr[j]["calle"] == cl]
        cmed = sorted(p["cad"] for p in pp)[len(pp) // 2]
        ops = [(abs(tr[j]["cad"] - cmed) * 1e-3, j, None) for j in mios]  # primero un transformador de la misma calle
        for j in hab:
            if j not in mios and cadn.get(cl):
                e = min(cadn[cl], key=lambda k: ruta(j)[0].get(k, 1e18))
                ops.append((1e3 + ruta(j)[0].get(e, 1e18), j, e))
        ops.sort(key=lambda o: o[0])
        # el circuito se carga al transformador mas cercano que conserve su cargabilidad
        _, j, e = next((o for o in ops if dem0(tr[o[1]]) + len(pp) * kal <= lim + 1e-9), ops[0])
        t = tr[j]
        geo = []
        lc = [o_["g"] for o_ in cir_calle.get(cl, [])]
        if e is None:  # murete junto al transformador de la propia calle; se liga al circuito cruzando la banqueta o el arroyo en perpendicular
            c0 = t["cad"]
            if lc:
                q = nearest_points(min(lc, key=lambda g_: g_.distance(Point(t["xy"]))), Point(t["xy"]))[0]
                if math.dist((q.x, q.y), t["xy"]) > 0.3:
                    geo.append(LineString([t["xy"], (q.x, q.y)]))
        else:  # la calle no tiene transformador: el alimentador llega por la banqueta hasta el crucero mas cercano de esa calle
            c0 = cadn[cl][e]
            geo, ult = camino(j, off_al, e=e)
            if lc:
                gc = min(lc, key=lambda g_: g_.distance(Point(nodos[e]["xy"])))
                u_ = _une(ult, gc, nodos[e]["xy"], ULi) if ult is not None else LineString([t["xy"], _punta(gc, t["xy"])])
                if u_ is not None:
                    geo.append(u_)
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
        serie = kcom if t.get("com") else kvas
        t["kva"] = next((k for k in serie if t["dem"] <= k * Q["carga_trafo"] + 1e-9), serie[-1])
    fases = {"A": 0.0, "B": 0.0, "C": 0.0}
    for t in tr:  # el transformador trifasico reparte su carga por igual en las tres fases
        if t.get("tri"):
            t["fase"] = "ABC"
            for f in fases:
                fases[f] += t["dem"] / 3.0
    for t in sorted((t for t in tr if not t.get("tri")), key=lambda t: -t["dem"]):  # el monofasico de mayor demanda primero, siempre a la fase menos cargada
        f = min(fases, key=lambda k: (fases[k], k))
        t["fase"] = f; fases[f] += t["dem"]
    mono = [t for t in tr if not t.get("tri")]
    for _ in range(200):  # afinado: se cambia de fase un transformador, o se intercambian dos, mientras baje la diferencia entre fases
        dif = max(fases.values()) - min(fases.values())
        mejor = None
        for t in mono:
            for f in "ABC":
                if f != t["fase"]:
                    n_ = dict(fases); n_[t["fase"]] -= t["dem"]; n_[f] += t["dem"]
                    d_ = max(n_.values()) - min(n_.values())
                    if d_ < dif - 1e-9 and (mejor is None or d_ < mejor[0]):
                        mejor = (d_, [(t, f)])
        for a_ in range(len(mono)):
            for b_ in range(a_ + 1, len(mono)):
                t1, t2 = mono[a_], mono[b_]
                if t1["fase"] != t2["fase"]:
                    n_ = dict(fases); n_[t1["fase"]] += t2["dem"] - t1["dem"]; n_[t2["fase"]] += t1["dem"] - t2["dem"]
                    d_ = max(n_.values()) - min(n_.values())
                    if d_ < dif - 1e-9 and (mejor is None or d_ < mejor[0]):
                        mejor = (d_, [(t1, t2["fase"]), (t2, t1["fase"])])
        if mejor is None:
            break
        for t, f in mejor[1]:
            fases[t["fase"]] -= t["dem"]; fases[f] += t["dem"]; t["fase"] = f
    prom = sum(fases.values()) / 3.0
    desb = 100 * (max(fases.values()) - min(fases.values())) / prom if prom > 0 else 0.0
    # --- media tension: del acceso a cada transformador, por la banqueta; una linea continua por calle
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
            if segs[i]["via"] != segs[ant]["via"]:
                ligas.add((segs[ant]["via"], segs[i]["via"], k))
            mt.add(i); cub.setdefault(i, []).append((0.0, segs[i]["long"]))
            ant, k = i, u
        a, b = s["geom"].interpolate(max(t["ss"] - 0.5, 0)), s["geom"].interpolate(min(t["ss"] + 0.5, s["long"]))
        sd = 1 if (b.x - a.x) * (t["xy"][1] - a.y) - (b.y - a.y) * (t["xy"][0] - a.x) > 0 else -1
        votos[s["via"]] = votos.get(s["via"], 0.0) + sd * max(t["dem"], 0.1)
    cubv = {}  # via -> intervalos cubiertos, medidos sobre el eje de la via
    for i, ints in cub.items():
        gv = V[segs[i]["via"]]["geom"]
        for lo, hi in ints:
            a_, b_ = gv.project(segs[i]["geom"].interpolate(lo)), gv.project(segs[i]["geom"].interpolate(hi))
            cubv.setdefault(segs[i]["via"], []).append((min(a_, b_), max(a_, b_)))
    pzs = {}  # via -> lineas de media tension en la banqueta del lado donde quedan mas transformadores
    for iv, ints in cubv.items():
        v = V[iv]
        sd = 1 if votos.get(iv, -1.0) > 0 else -1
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
            gs = substring(v["geom"], lo, hi)
            for off in (v["arroyo"] / 2 + 0.75 * (v["R"] - v["arroyo"]) / 2, v["arroyo"] / 2 + 0.4, v["arroyo"] / 2 - 1.0, 0.0):
                ln = _lado(gs, sd * off) if off > 0 else gs
                if not ln.intersects(ULi):
                    break
            pzs.setdefault(iv, []).append(ln)
    mt_lig, mt_der, cruces = [], [], []
    for ia, ib, k in sorted(ligas):  # en cada crucero las dos lineas se recortan o prolongan en recta hasta encontrarse: cruce perpendicular, sin diagonal
        if ia not in pzs or ib not in pzs:
            continue
        pn = nodos[k]["xy"]
        ja, jb = (min(range(len(pzs[x])), key=lambda n_: pzs[x][n_].distance(Point(pn))) for x in (ia, ib))
        ga, gb = pzs[ia][ja], pzs[ib][jb]
        en_punta = lambda g_: math.dist(_punta(g_, pn), pn) < 12.0
        ea, eb = (_alarga(g_, pn, 25.0) if en_punta(g_) else g_ for g_ in (ga, gb))
        ptsx = []
        if en_punta(ga):  # primero contra las lineas ya tendidas de las otras calles (la avenida puede venir en varios tramos)
            for y, ls in pzs.items():
                for n_, o in enumerate(ls):
                    if y != ia and o.distance(Point(pn)) < 12.0:
                        it = ea.intersection(o)
                        for q in (getattr(it, "geoms", [it]) if not it.is_empty else []):
                            if q.geom_type == "Point":
                                ptsx.append(q); jb, gb, eb = (jb, gb, eb) if y == ib and n_ == jb else (jb, gb, gb)
        if ptsx:
            eb = gb  # el tronco no se toca: la derivacion llega a el
        else:
            it = ea.intersection(eb)
            ptsx = [q for q in getattr(it, "geoms", [it]) if q.geom_type == "Point"] if not it.is_empty else []
        if not ptsx:
            u_ = _une(ga, gb, pn, ULi)
            if u_ is not None:
                mt_lig.append(u_)
            continue
        X = min(ptsx, key=lambda q: q.distance(Point(pn)))
        nuevo = {}
        for x, jx, g_, e_ in ((ia, ja, ga, ea), (ib, jb, gb, eb)):
            if not en_punta(g_) or (x == ib and e_ is g_):
                continue
            sx, sp = e_.project(X), e_.project(Point(_punta(g_, pn)))
            lejos = 0.0 if sp > e_.length / 2 else e_.length  # se conserva de la punta lejana al punto de encuentro
            corta = substring(e_, min(sx, lejos), max(sx, lejos))
            cola = substring(e_, min(sx, sp), max(sx, sp))  # el pedazo que se quita o se agrega junto al crucero
            if abs(sx - sp) < 0.05 or corta.length < 0.5:
                continue
            otras = [o for y, ls in pzs.items() for n_, o in enumerate(ls) if (y, n_) not in ((ia, ja), (ib, jb))]
            if cola.length > 0.05 and any(o.distance(cola) < 0.05 and o.distance(X) > 0.05 for o in otras):
                continue  # otra linea se apoya en ese pedazo (la calle continua): no se toca
            if corta.intersects(ULi):
                continue
            nuevo[(x, jx)] = corta
        for (x, jx), g_ in nuevo.items():
            pzs[x][jx] = g_
        if min(o.distance(pzs[ia][ja]) for y, ls in pzs.items() for o in ls if y != ia) > 0.05:
            u_ = _une(pzs[ia][ja], pzs[ib][jb], pn, ULi)
            if u_ is not None:
                mt_lig.append(u_)
        cruces.append(((X.x, X.y), (ia, ja), (ib, jb)))
    mt_geo = [g_ for ls in pzs.values() for g_ in ls]
    sin = 0
    for t in tr:  # derivacion de la linea al transformador, perpendicular a la calle
        ls = pzs.get(segs[t["seg"]]["via"]) or mt_geo
        if not ls:
            sin += 1
            continue
        q = nearest_points(min(ls, key=lambda g_: g_.distance(Point(t["xy"]))), Point(t["xy"]))[0]
        if math.dist((q.x, q.y), t["xy"]) > 0.05:
            mt_der.append(LineString([(q.x, q.y), t["xy"]]))
        t["mt"] = (q.x, q.y)
    lmt = sum(g_.length for g_ in mt_geo + mt_lig + mt_der)
    if mt_geo:  # continuidad: toda la red debe quedar en una sola pieza
        red_mt = unary_union([g_.buffer(0.15) for g_ in mt_geo + mt_lig + mt_der])
        partes = list(getattr(red_mt, "geoms", [red_mt]))
        if len(partes) > 1:
            pa = min(partes, key=lambda p_: p_.distance(Point(nodos[acc]["xy"])))
            sin += sum(1 for t in tr if t.get("mt") and not pa.buffer(0.3).contains(Point(t["xy"])))
    AR2 = E["arroyo"].buffer(0.15)

    def reg_en(g_, q):
        """Punto de la linea g_ mas cercano a q (a lo largo de la linea) que queda en banqueta."""
        s0 = g_.project(Point(q))
        for k in range(0, 41):
            for s_ in ((s0 + 0.5 * k, s0 - 0.5 * k) if k else (s0,)):
                if 0.0 <= s_ <= g_.length:
                    r = g_.interpolate(s_)
                    if not AR2.contains(r):
                        return (r.x, r.y)
        return None

    regmt = []
    for X, (ia, ja), (ib, jb) in cruces:  # un registro en banqueta a cada lado del cruce
        regmt += [reg_en(pzs[ia][ja], X), reg_en(pzs[ib][jb], X)]
    for g_ in mt_geo:  # puntas de linea
        regmt += [reg_en(g_, g_.coords[0]), reg_en(g_, g_.coords[-1])]
    regmt += [t["mt"] for t in tr if t.get("mt") and not AR2.contains(Point(t["mt"]))]
    unicos = []
    for q in regmt:
        if q is not None and all(math.dist(q, o) > 2.0 for o in unicos):
            unicos.append(q)
    # --- comprobacion: nada de la red pasa por propiedad privada (lotes, comercio y casa club)
    cruzan = sum(1 for a_ in acom if a_["cruza"] or LineString([reg[a_["reg"]], a_["f"]]).intersects(ULa)) + sum(1 for b in bt if b["geom"].intersects(ULc))
    cruzan += sum(1 for g_ in mt_geo + mt_lig + mt_der + al_geo + cir if g_.intersects(ULc))
    cruzan += sum(1 for q in reg + unicos + lum + [t["xy"] for t in tr] if ULc.contains(Point(q)))
    en_arroyo = sum(1 for q in reg + unicos + lum + [t["xy"] for t in tr] if AR.contains(Point(q)))
    por_reg = {}
    for a_ in acom:
        por_reg[a_["reg"]] = por_reg.get(a_["reg"], 0) + 1
    return dict(tr=tr, mt=sorted(mt), mt_geo=mt_geo, mt_lig=mt_lig, mt_der=mt_der, lmt=lmt, regmt=unicos, mt_sin=sin, fases=fases, desb=desb, tri=tri, com_bt=com_bt, sin_vecino=sin_vecino,
                lum=lum, lum_calle=lum_calle, cir=cir, al=al, al_geo=al_geo, sep_real=sep_real, pos=pos, acc=acc, total=tot, dem=sum(t["dem"] for t in tr), bt=bt, reg=reg, de=de,
                acom=acom, acom_reg_max=max(por_reg.values() or [0]), acom_long_max=max([a_["long"] for a_ in acom] or [0.0]), en_arroyo=int(en_arroyo),
                acom_fuera=sum(1 for n in por_reg.values() if n > Q["max_acom_reg"]) + sum(1 for a_ in acom if a_["long"] > Q["long_acom_max"]), cruzan=int(cruzan))


def _ubic(t):
    return "banqueta junto a area verde" if t["verde"] else ("banqueta, lindero del lote comercial" if t.get("com") else "banqueta, lindero entre dos lotes")


def _com_txt(Q, R):
    """Como se alimenta el comercio, para declararlo igual en planos, Excel y memoria."""
    n_tr, n_bt = sum(1 for t in R["tr"] if t.get("com")), len(R.get("com_bt", []))
    sis = "trifasico (3 fases, 4 hilos)" if R.get("tri") else "monofasico (1 fase, 3 hilos, 240/120 V)"
    return "Comercio: sistema %s, parametro com_sistema. %d lote(s) con transformador propio y %d alimentado(s) en baja tension del transformador vecino (demanda de hasta %s kVA)." % (
        sis, n_tr, n_bt, format(Q["com_kva_bt"], "g"))


def _trafos(pl, E, Q, nodos, R, capa="RE-TRANSFORMADOR", segs=None):
    Q = _qre(Q)
    filas = [["CUADRO DE TRANSFORMADORES (demanda = viviendas x kVA por vivienda x factor de coincidencia + alumbrado que alimenta)"],
             ["TRANSF.", "VIVIENDAS O EQUIV.", "F. COINC.", "ALUMB. (kVA)", "DEMANDA (kVA)", "CAPAC. (kVA)", "CARGA (%)", "FASE", "CALLE Y UBICACION"]]
    for j, t in enumerate(R["tr"]):
        x, y = t["xy"]
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y - 1.5), (x + 1.5, y + 1.5), (x - 1.5, y + 1.5)], capa, True)
        pl.linea([(x - 1.5, y - 1.5), (x + 1.5, y + 1.5)], capa)
        g = segs[t["seg"]]["geom"] if segs is not None and "seg" in t else None  # la etiqueta va del lado del lote, fuera de la calle, para no encimarse con las lineas
        dx, dy = 0.0, 1.0
        if g is not None:
            q = g.interpolate(g.project(Point(x, y)))
            d = math.dist((q.x, q.y), (x, y)) or 1.0
            dx, dy = (x - q.x) / d, (y - q.y) / d
        pl.texto("T-%02d  %s kVA  F-%s" % (j + 1, format(t["kva"], "g"), t["fase"]), x + 5.0 * dx, y + 5.0 * dy, 2.0, capa, rot=rot_de(g) if g is not None else 0.0)
        filas.append(["T-%02d" % (j + 1), float(t["viv"]), float(t["fc"]), float(t.get("kva_al", 0.0)), float(t["dem"]), float(t["kva"]), float(100 * t["dem"] / t["kva"]), t["fase"],
                      ((t.get("calle") or "COMERCIO") + ": " + _ubic(t))[:60]])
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
    filas = _trafos(pl, E, Q, nodos, R, segs=segs)
    xa, ya = nodos[R["acc"]]["xy"]
    pl.texto("ACOMETIDA EN MEDIA TENSION (punto de conexion por confirmar con CFE)", xa, ya - 6, 1.8, "RE-ACOMETIDA")
    y = pl.tabla(x0, E["site"].bounds[3], filas, [18, 30, 20, 26, 28, 26, 22, 14, 96], "CUADRO", hf=5.5, ht=2.3)
    caps = {}
    for t in R["tr"]:
        caps[t["kva"]] = caps.get(t["kva"], 0) + 1
    fr_ = [["RESUMEN DE MEDIA TENSION Y BALANCE DE FASES"], ["CONCEPTO", "VALOR"], ["Demanda total coincidente (kVA)", float(R["dem"])], ["Capacidad instalada (kVA)", float(sum(t["kva"] for t in R["tr"]))]]
    fr_ += [["Transformadores de %s kVA" % format(k, "g"), n] for k, n in sorted(caps.items())]
    vln = Q["kv_mt"] / math.sqrt(3)
    fr_ += [["Fase %s: carga (kVA) en %d transformadores monofasicos" % (f, sum(1 for t in R["tr"] if t["fase"] == f)), float(R["fases"][f])] for f in "ABC"]
    fr_ += [["Fase %s: corriente (A) = carga / (%s kV / 1.732)" % (f, format(Q["kv_mt"], "g")), float(R["fases"][f] / vln)] for f in "ABC"]
    fr_ += [["Desbalance entre fases, (max - min) / promedio (%)", float(R["desb"])], ["Linea subterranea de media tension (m)", float(lmt)], ["Registros de media tension", len(R["regmt"])],
            ["Transformadores sin conexion a la linea", int(R["mt_sin"])], ["Lineas o equipos sobre propiedad privada", int(R["cruzan"])],
            ["Registros, postes o transformadores dentro del arroyo", int(R.get("en_arroyo", 0))]]
    y = pl.tabla(x0, y - 12, fr_, [110, 45], "CUADRO")
    y = pl.tabla(x0, y - 12, [["SIMBOLOGIA"], ["TRAZO", "SIGNIFICADO"], ["Linea roja", "Linea subterranea de media tension (tronco, cruces y derivaciones)"],
                              ["Cuadro con diagonal y etiqueta T-00", "Transformador pedestal: numero, capacidad y fase (F-A, F-B, F-C)"],
                              ["Cuadro chico cian", "Registro de media tension en banqueta"], ["Texto rojo en el acceso", "Punto de acometida en media tension"]], [50, 105], "CUADRO", hf=5.5, ht=2.3)
    pl.notas(x0, y - 14, "NOTAS (criterios de anteproyecto, a cotejar con la factibilidad y las normas de CFE)", [
        "1. Sistema de media tension subterraneo de 200 A, 3 fases 4 hilos, %s kV entre fases (%s kV de fase a neutro); conductor de aluminio XLP calibre 1/0 en tubo PAD." % (format(Q["kv_mt"], "g"), format(Q["kv_mt"] / math.sqrt(3), ".1f")),
        "2. Neutro corrido a lo largo de toda la red y aterrizado en cada transformador y en cada registro; calibre y material segun la norma de CFE (no se calcula en este anteproyecto).",
        "3. Transformador de vivienda tipo pedestal monofasico, conectado entre una fase y el neutro, frente muerto, para operacion en anillo, sobre base con registro en banqueta.",
        "4. " + _com_txt(Q, R),
        "5. Puesta a tierra con electrodos en cada transformador; el valor de resistencia y el numero de electrodos se fijan con la medicion de resistividad del terreno (pendiente).",
        "6. La red es radial por la avenida con derivaciones a cada cerrada; el cierre en anillo requiere un segundo punto de alimentacion de CFE.",
        "7. La linea corre por la banqueta; cruza el arroyo solo en los cruceros, perpendicular a la calle y de registro a registro, y frente a los transformadores del paramento opuesto.",
        "   Nunca pasa sobre un lote. Los registros van en banqueta, nunca en el arroyo.",
        "8. Balance de fases: cada transformador monofasico se asigna a la fase menos cargada, del mayor al menor, y despues se intercambian mientras baje la diferencia entre fases.",
        "9. Capacidad de cada transformador: la menor de la serie que no rebasa el %d %% de carga con la demanda coincidente." % round(100 * Q["carga_trafo"]),
        "10. No incluye corto circuito, coordinacion de protecciones ni calculo del sistema de tierras: requieren los datos de la factibilidad de CFE."])
    pl.guardar(base + "_MT-01_media_tension")
    # --- baja tension y obra civil
    pl = Plano("BT-01", "RED DE BAJA TENSION, REGISTROS Y ACOMETIDAS", E, ent)
    for n, c in (("RE-BAJA-TENSION", 30), ("RE-TRANSFORMADOR", 6), ("RE-REGISTRO-BT", 3), ("RE-ACOMETIDA-BT", 9), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    _trafos(pl, E, Q, nodos, R, segs=segs)
    lbt = 0.0
    for b in R["bt"]:
        pl.linea(b["geom"].coords, "RE-BAJA-TENSION"); lbt += b["geom"].length
    for x, y in R["reg"]:
        pl.linea([(x - 0.6, y - 0.6), (x + 0.6, y - 0.6), (x + 0.6, y + 0.6), (x - 0.6, y + 0.6)], "RE-REGISTRO-BT", True)
    for a_ in R["acom"]:
        pl.linea([R["reg"][a_["reg"]], a_["f"]], "RE-ACOMETIDA-BT")
    cir = [b for b in R["bt"] if not b.get("liga")]
    ok = lambda b: b["dv"] <= Q["dv_max"] and b.get("imax", 0) <= b.get("cap", 1e9)
    fc = [["CIRCUITOS DE BAJA TENSION 240/120 V (caida de tension y capacidad de conduccion)"], ["CIRC.", "TRANSF.", "CALLE", "LOTES", "LONG. EQUIV. (m)", "CORRIENTE (A)", "CONDUCTOR", "CAIDA (%)", "ESTATUS"]]
    for i, b in enumerate(cir):
        fc.append(["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"][:24], float(b["lotes"]) if b.get("com") else int(b["lotes"]), float(b["leq"]), float(b["amp"]), b["cable"], float(b["dv"]), "CUMPLE" if ok(b) else "REVISAR"])
    fb = [["RESUMEN DE BAJA TENSION"], ["CONCEPTO", "VALOR"], ["Circuitos de baja tension (m)", float(lbt)], ["Caida de tension maxima (%)", float(max([b["dv"] for b in cir] or [0]))],
          ["Circuitos que rebasan %.1f %%" % Q["dv_max"], sum(1 for b in cir if b["dv"] > Q["dv_max"])], ["Registros de baja tension (cajas)", len(R["reg"])],
          ["Acometidas a lote", len(R["acom"])], ["Acometidas por registro: maximo real / permitido", "%d / %d" % (R["acom_reg_max"], Q["max_acom_reg"])],
          ["Acometida mas larga (m); maximo permitido %s m" % format(Q["long_acom_max"], "g"), float(R["acom_long_max"])], ["Registros o acometidas fuera de limite", int(R["acom_fuera"])],
          ["Lineas o equipos sobre propiedad privada", int(R["cruzan"])], ["Registros o transformadores dentro del arroyo", int(R.get("en_arroyo", 0))]]
    y = pl.tabla(x0, E["site"].bounds[3], fb, [110, 45], "CUADRO")
    y = pl.tabla(x0, y - 12, [["SIMBOLOGIA"], ["TRAZO", "SIGNIFICADO"], ["Linea naranja", "Circuito de baja tension por banqueta, alimentador o cruce de calle"],
                              ["Linea gris delgada", "Acometida del registro al frente del lote"], ["Cuadro chico verde", "Registro de baja tension en banqueta"],
                              ["Cuadro con diagonal y etiqueta T-00", "Transformador pedestal: numero, capacidad y fase"]], [50, 105], "CUADRO", hf=5.5, ht=2.3)
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con la factibilidad de CFE)", [
        "1. Baja tension subterranea 240/120 V en tubo PAD RD-19 de 51 o 76 mm (normas CFE S1A a S4B segun el numero de ductos).",
        "2. Registros de baja tension tipo 1 (0.50 x 0.80 x 0.65 m, CFE-TN-RBTB-1) y tipo 2 (0.66 x 1.00 x 0.65 m, CFE-TN-RBTB-2) en banqueta, en el lindero entre dos lotes.",
        "3. Preparacion para acometida a cada lote con tubo de polietileno de alta densidad de 38 mm (1 1/2 pulg).",
        "4. Banco de ductos con cinta de advertencia a 300 mm y relleno compactado al 90 % (95 % bajo arroyo).",
        "5. Caida de tension (%%) = 100 x 2 x I x (R cos fi + X sen fi) x Leq / 1000 / V, con factor de potencia %.2f y reactancia de %.2f ohm/km." % (Q["fp"], Q["x_bt"]),
        "6. Capacidad de conduccion de los conductores: NOM-001-SEDE-2012, tabla 310-15(b)(16), aluminio a 75 C.",
        "7. En el cuadro: LOTES = lotes del circuito; CORRIENTE = la del ramal mas cargado, con la que se calcula la caida; LONG. EQUIV. = la mitad del ramal mas el cruce de calle.",
        "8. Una calle con menos de %d viviendas no lleva transformador propio: se alimenta del transformador vecino por la banqueta (alimentador completo mas media calle)." % int(Q["viv_min_trafo"]),
        "9. " + _com_txt(Q, R),
        "10. Neutro corrido en todos los circuitos, aterrizado en el transformador y en los registros de fin de circuito; el sistema de tierras no se calcula en este anteproyecto."])
    pl.tabla(x0, y - 6, fc, [18, 20, 40, 16, 32, 30, 40, 22, 24], "CUADRO", hf=4.6, ht=2.0)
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
        g = segs[R["tr"][j]["seg"]]["geom"]
        q = g.interpolate(g.project(Point(x, y)))
        d = math.dist((q.x, q.y), (x, y)) or 1.0
        pl.texto("MEDICION AL (T-%02d)" % (j + 1), x + 5.0 * (x - q.x) / d, y + 5.0 * (y - q.y) / d, 2.0, "AL-MEDICION", rot=rot_de(g))
    nl = len(R["lum"])
    fa = [["RESUMEN DE ALUMBRADO PUBLICO"], ["CONCEPTO", "VALOR"], ["Luminarias LED de %d W en poste" % Q["w_lum"], nl], ["Separacion maxima de proyecto (m)", float(Q["sep_lum"])],
          ["Distancia real maxima entre postes consecutivos (m)", float(R["sep_real"])], ["Circuitos de alumbrado y alimentadores (m)", float(lal)],
          ["Carga de alumbrado (kW)", float(nl * Q["w_lum"] / 1000)], ["Circuitos de alumbrado", len(R["al"])], ["Puntos de control y medicion", len({a_["tr"] for a_ in R["al"]})],
          ["Caida de tension maxima (%)", float(max([a_["dv"] for a_ in R["al"]] or [0]))],
          ["Postes dentro del arroyo de la calle", sum(1 for q in R["lum"] if E["arroyo"].buffer(-0.05).contains(Point(q)))]]
    per = R.get("lum_calle", {})  # el desglose por calle sale del mismo conteo que el total
    y = pl.tabla(x0, E["site"].bounds[3], fa, [110, 45], "CUADRO")
    y = pl.tabla(x0, y - 12, [["SIMBOLOGIA"], ["TRAZO", "SIGNIFICADO"], ["Circulo con cruz", "Poste con luminaria LED"], ["Linea naranja", "Circuito de alumbrado por banqueta, alimentador o cruce de calle"],
                              ["Cuadro con cruz y texto MEDICION AL", "Murete de control y medicion junto al transformador que alimenta el circuito"]], [50, 105], "CUADRO", hf=5.5, ht=2.3)
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el municipio)", [
        "1. Luminaria LED de %d W, %d V (2 fases), en brazo metalico de 1.50 m sobre poste metalico conico circular de 7 m, con dado de concreto de 40 x 40 x 80 cm." % (Q["w_lum"], Q["v_al"]),
        "2. Linea de alumbrado subterranea con conductor de aluminio XLP 2F+1N en tubo PAD RD-19; registros de alumbrado de 40 x 40 x 60 cm con tapa galvanizada.",
        "3. Control y medicion en murete junto al transformador que alimenta cada circuito: base para medidor, interruptor termomagnetico, contactor y fotocelda en gabinete NEMA 3R.",
        "4. Los postes van en banqueta, en el lindero entre dos lotes, nunca frente a un lote ni dentro del arroyo; donde no hay lotes (area verde o costado de lote) se conserva el espaciamiento.",
        "5. La distancia real entre postes consecutivos no pasa de %s m; un poste de esquina sirve a las dos calles y no se duplica. El retorno lleva su poste en la banqueta del fondo." % format(Q["sep_lum"], "g"),
        "6. La carga de cada circuito esta sumada a la demanda de su transformador (ver cuadro de transformadores en MT-01).",
        "7. El estudio fotometrico (niveles de iluminacion y uniformidad) no se incluye: la separacion de postes es un criterio de proyecto."]) + 6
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
                al_fuera=sum(1 for a_ in R["al"] if a_["dv"] > Q["dv_al_max"] or a_["amp"] > a_["cap"]), en_banqueta=sum(1 for t in R["tr"] if not t["verde"] and not t.get("com")),
                sep_real=R["sep_real"], en_arroyo=int(R.get("en_arroyo", 0)), comercio="trifasico" if R.get("tri") else "monofasico", comercio_en_bt=len(R.get("com_bt", [])),
                viviendas_colgadas=int(sum(t.get("colgadas", 0) for t in R["tr"])), trafo_carga_min=min([100 * t["dem"] / t["kva"] for t in R["tr"]] or [0]))


# ------------------------------------------------------------------ escurrimientos y areas de cesion
def calc_esc(E, Q, nodos, segs, ady):
    """Gasto pluvial por punto bajo (metodo racional). Cada tramo de calle, con los lotes que le dan frente, escurre a su
    extremo bajo y de ahi por la calle mas baja hasta un punto bajo. La intensidad es un dato: debe leerse de la curva
    intensidad-duracion-periodo de retorno oficial para el periodo de retorno y la duracion declarados."""
    z = lambda k: nodos[k]["zr"]
    bajos = [k for k in nodos if all(z(w) >= z(k) - 0.05 for w, _ in ady.get(k, []))]
    bs = set(bajos)

    def destino(k):
        for _ in range(len(nodos)):
            if k in bs:
                break
            k = min(ady[k], key=lambda t: z(t[0]))[0]
        return k

    area = [s["long"] * E["vias"][s["via"]].get("R", 0.0) if s["via"] >= 0 else 0.0 for s in segs]
    for l in E["lotes"]:
        if l.get("seg") is not None and l["seg"] < len(segs):
            area[l["seg"]] += l["geom"].area
    for g in list(E.get("cb") or []) + list(E.get("cc") or []):
        area[min(range(len(segs)), key=lambda i: segs[i]["geom"].distance(g))] += g.area
    trib = {k: 0.0 for k in bajos}
    for s, a_ in zip(segs, area):
        k = destino(s["a"] if z(s["a"]) <= z(s["b"]) else s["b"])
        trib[k] = trib.get(k, 0.0) + a_
    A = E["res"]["bruta"] / 1e4
    f = 2.778 * Q["c_esc"] * Q["i_lluvia"]
    pts = [dict(nodo=k, id="PB-%02d" % (i + 1), area=trib[k] / 1e4, q=f * trib[k] / 1e4) for i, k in enumerate(sorted(bajos, key=lambda k: nodos[k]["num"]))]
    return dict(bajos=pts, area=A, resto=max(0.0, A - sum(p["area"] for p in pts)), q=f * A)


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
    P = calc_esc(E, Q, nodos, segs, ady)
    bajos = P["bajos"]
    for b in bajos:
        x, y = nodos[b["nodo"]]["xy"]
        pl.circ(x, y, 2.5, "ESC-PUNTO-BAJO"); pl.texto("%s  PUNTO BAJO  boca de tormenta  Q = %.0f l/s" % (b["id"], b["q"]), x, y - 4.5, 1.5, "ESC-PUNTO-BAJO")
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
    A, qp = P["area"], P["q"]
    f = [["GASTO PLUVIAL (metodo racional)"], ["CONCEPTO", "VALOR"], ["Area del predio (ha)", float(A)], ["Coeficiente de escurrimiento", float(Q["c_esc"])],
         ["Intensidad de lluvia de diseno (mm/h)", float(Q["i_lluvia"])], ["Periodo de retorno declarado (anos)", float(Q["tr_pluvial"])], ["Duracion de la tormenta declarada (min)", float(Q["dur_lluvia"])],
         ["Gasto pluvial total (l/s)", float(qp)], ["Puntos bajos con boca de tormenta", len(bajos)]]
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    g = [["GASTO POR PUNTO BAJO"], ["PUNTO BAJO", "CRUCERO", "AREA TRIBUTARIA (ha)", "GASTO (l/s)"]]
    g += [[b["id"], "C-%02d" % nodos[b["nodo"]]["num"], float(b["area"]), float(b["q"])] for b in bajos]
    g.append(["Fuera de vialidad", "", float(P["resto"]), float(2.778 * Q["c_esc"] * Q["i_lluvia"] * P["resto"])])
    y = pl.tabla(x0, y - 12, g, [40, 30, 45, 40], "CUADRO")
    pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Metodo racional Q = 2.778 C i A. El area tributaria de cada punto bajo son las calles y los lotes que escurren hacia el.",
        "2. La intensidad, el periodo de retorno y la duracion son supuestos: la intensidad se lee de la curva oficial para ese periodo y esa duracion.",
        "3. Fuera de vialidad = areas verdes, cesion y franjas que no escurren a una calle; su gasto no llega a las bocas de tormenta."])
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
          ("Capacidad del transformador", Q["kva_trafo"], "kVA", "Capacidad maxima de la serie de transformadores monofasicos (la serie esta en la hoja ELECTRICO, columna O); se elige la menor que cumple", True),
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
          ("Diametro minimo de la linea a presion", Q["d_imp"] * 1000, "mm", "El diametro de cada linea sale por velocidad en la hoja CARCAMOS", True),
          ("Coeficiente de escurrimiento pluvial", Q["c_esc"], "", "Zona habitacional densa", True),
          ("Intensidad de lluvia de diseno", Q["i_lluvia"], "mm/h", "Confirmar con isoyetas del organismo operador", True),
          ("Area del predio", round(E["res"]["bruta"] / 1e4, 2), "ha", "", False),
          ("Gasto pluvial total (metodo racional)", "=ROUND(2.778*B30*B31*B32,2)", "l/s", "Q = 2.778 C i A", False)]
    for i, (c, v, un, cr, az) in enumerate(pr):
        fila(wp, 5 + i, [c, v, un, cr], azul=(1,) if az else ())
    # --- parametros hidraulicos adicionales: al final de PARAMETROS, despues de la fila del talud (5 + len(pr)), sin renumerar las filas existentes
    r0h = 5 + len(pr) + 1
    sup = "Supuesto: confirmar con el organismo operador"
    ph = [("llen", "Llenado maximo del tubo sanitario (y/D) a gasto maximo extraordinario", Q["llenado_max"], "", sup),
          ("vmin", "Velocidad minima a gasto minimo (sanitario)", Q["v_min_ds"], "m/s", sup),
          ("vmax", "Velocidad maxima a gasto maximo extraordinario (sanitario)", Q["v_max_ds"], "m/s", sup),
          ("qmin", "Gasto minimo por tramo sanitario", Q["q_min"], "l/s", sup + " (descarga de un inodoro)"),
          ("pmax", "Profundidad maxima de pozo de visita comun", Q["prof_max"], "m", "Criterio de proyecto"),
          ("vrp", "Presion de salida de la valvula reductora de presion", Q["vrp_salida"], "mca", sup),
          ("vimin", "Velocidad minima en la linea a presion", Q["v_imp_min"], "m/s", sup),
          ("vimax", "Velocidad maxima en la linea a presion", Q["v_imp_max"], "m/s", sup),
          ("narr", "Arranques por hora maximos del equipo de bombeo", Q["arranques_max"], "1/h", "Supuesto: confirmar con el fabricante del equipo"),
          ("cel", "Celeridad de la onda de presion en la linea a presion", Q["celeridad"], "m/s", "Supuesto: confirmar con el fabricante de la tuberia"),
          ("ptrab", "Presion de trabajo de la tuberia a presion", Q["pres_trabajo_imp"], "mca", "Supuesto: confirmar con la clase de tuberia que se especifique"),
          ("tr", "Periodo de retorno de la lluvia de diseno", Q["tr_pluvial"], "anos", sup),
          ("dur", "Duracion de la tormenta de diseno", Q["dur_lluvia"], "min", sup + "; la intensidad se lee de la curva oficial para este periodo y esta duracion")]
    PH = {}
    for i, (cl, c, v, un, cr) in enumerate(ph):
        PH[cl] = "PARAMETROS!$B$%d" % (r0h + i)
        fila(wp, r0h + i, [c, v, un, cr], azul=(1,))
    # --- relaciones hidraulicas del tubo circular parcialmente lleno (tabla de consulta de la hoja SANITARIO)
    RA, RB = "REL_HIDRAULICAS!$A$5:$A$%d" % (5 + N_LL), "REL_HIDRAULICAS!$B$5:$B$%d" % (5 + N_LL)

    def f_yd(x):  # y/D para la relacion x = Q / Q tubo lleno, interpolando en la tabla
        m = "MATCH(%s,%s,1)" % (x, RB)
        return "=ROUND(IF(%s>=REL_HIDRAULICAS!$B$%d,1,INDEX(%s,%s)+(%s-INDEX(%s,%s))/(INDEX(%s,%s+1)-INDEX(%s,%s))*0.01),2)" % (x, 5 + N_LL, RA, m, x, RB, m, RB, m, RB, m)

    def f_v(y, v):  # velocidad real con tirante relativo y
        th = "2*ACOS(1-2*%s)" % y
        return "=ROUND(IF(%s<=0,0,%s*((%s-SIN(%s))/(%s))^(2/3)),2)" % (y, v, th, th, th)

    # --- sanitario
    ws = wb.create_sheet("SANITARIO")
    hoja(ws, "RED DE DRENAJE SANITARIO POR VIALIDAD: GASTOS Y FUNCIONAMIENTO HIDRAULICO POR TRAMO (tubo lleno y parcialmente lleno)",
         ["Tramo", "Pozo inicio", "Pozo fin", "Descarga a", "Longitud (m)", "Viviendas propias", "Viviendas acumuladas", "Poblacion (hab)", "Q medio (l/s)", "Harmon",
          "Q minimo (l/s)", "Q max. instantaneo (l/s)", "Q max. extraordinario (l/s)", "Rasante inicio (m)", "Rasante fin (m)", "Plantilla inicio (m)", "Plantilla fin (m)",
          "Pendiente del tubo (milesimas)", "Diametro (cm)", "Q tubo lleno (l/s)", "V tubo lleno (m/s)", "Q ext / Q lleno", "Profundidad inicio (m)", "Profundidad fin (m)",
          "y/D a Q minimo", "V real a Q minimo (m/s)", "y/D a Q max. extraordinario", "V real a Q max. extraordinario (m/s)", "Estatus", "Motivo de la revision",
          "Caida en el pozo de llegada (m)", "Calle"],
         [10, 9, 9, 11, 11, 11, 12, 11, 10, 9, 10, 12, 13, 12, 12, 12, 12, 11, 10, 11, 10, 10, 12, 12, 10, 11, 12, 13, 12, 26, 11, 18])
    filas_s = [(segs[r["seg"]]["id"], "PV-%02d" % nodos[r["up"]]["num"], "PV-%02d" % nodos[r["dn"]]["num"], r["desc"], segs[r["seg"]]["long"], r,
                E["vias"][segs[r["seg"]]["via"]].get("calle", "") if segs[r["seg"]]["via"] >= 0 else "franja de servicio") for r in D["rows"]]
    filas_s.append(("EM-01", "PV-%02d" % nodos[D["salida"]]["num"], "PLANTA", "PLANTA", D["em"]["long"], D["em"], "emisor"))
    pzs = D.get("pozos") or sorted(nodos, key=lambda q: nodos[q]["num"])
    uz = 4 + len(pzs)
    for i, (tid, pi, pf, desc, lg, r, calle) in enumerate(filas_s):
        k = 5 + i
        fila(ws, k, [tid, pi, pf, desc, round(lg, 2), round(r["viv"], 2),
                     "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d)+SUMIF(CARCAMOS!$E$5:$E$%d,A%d,CARCAMOS!$C$5:$C$%d),2)" % (k, u, k, u, uc, k, uc),
                     "=ROUND(G%d*PARAMETROS!$B$6,2)" % k, "=ROUND(H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % k,
                     "=ROUND(IF(H%d<1000,3.8,MAX(2.17,1+14/(4+SQRT(H%d/1000)))),2)" % (k, k), "=ROUND(MAX(%s,0.5*I%d),2)" % (PH["qmin"], k), "=ROUND(I%d*J%d,2)" % (k, k),
                     "=ROUND(L%d*PARAMETROS!$B$12,2)" % k, round(r["zu"], 2), round(r["zd"], 2), round(r["iu"], 2), round(r["idn"], 2),
                     "=ROUND((P%d-Q%d)/E%d*1000,2)" % (k, k, k), round(r["d"] * 100, 2),
                     "=ROUND(0.312/PARAMETROS!$B$11*(S%d/100)^(8/3)*SQRT(R%d/1000)*1000,2)" % (k, k), "=ROUND(T%d/1000/(PI()*(S%d/100)^2/4),2)" % (k, k),
                     "=ROUND(M%d/T%d,2)" % (k, k), "=ROUND(N%d-P%d,2)" % (k, k), "=ROUND(O%d-Q%d,2)" % (k, k),
                     f_yd("(K%d/T%d)" % (k, k)), f_v("Y%d" % k, "U%d" % k), f_yd("(M%d/T%d)" % (k, k)), f_v("AA%d" % k, "U%d" % k),
                     '=IF(AND(AA%d<=%s,Z%d>=%s,AB%d<=%s,W%d<=%s,X%d<=%s),"CUMPLE","REVISAR")' % (k, PH["llen"], k, PH["vmin"], k, PH["vmax"], k, PH["pmax"], k, PH["pmax"]),
                     '=TRIM(IF(AA%d>%s,"llenado ","")&IF(Z%d<%s,"velocidad minima ","")&IF(AB%d>%s,"velocidad maxima ","")&IF(MAX(W%d,X%d)>%s,"profundidad",""))' % (k, PH["llen"], k, PH["vmin"], k, PH["vmax"], k, k, PH["pmax"]),
                     "=IFERROR(ROUND(Q%d-INDEX(POZOS!$E$5:$E$%d,MATCH(C%d,POZOS!$A$5:$A$%d,0)),2),0)" % (k, uz, k, uz), calle], azul=(18,))
    fila(ws, u + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % u, "=ROUND(SUM(F5:F%d),2)" % u], negr=True)
    fila(ws, u + 2, ["Tramos por revisar", "", "", "", '=COUNTIF(AC5:AC%d,"REVISAR")' % u])
    fila(ws, u + 4, ["Nota: solo se listan los tramos que conducen gasto. El tirante y la velocidad reales salen de Manning en seccion circular parcialmente llena (hoja REL_HIDRAULICAS). "
                     "No se recorta pendiente ni velocidad: lo que rebasa un limite de PARAMETROS queda en REVISAR."])
    wr = wb.create_sheet("REL_HIDRAULICAS")
    hoja(wr, "RELACIONES HIDRAULICAS DEL TUBO CIRCULAR PARCIALMENTE LLENO (Manning, n constante; tabla de consulta a 5 decimales)", ["y/D", "Q / Q tubo lleno", "V / V tubo lleno"], [12, 18, 18])
    for i in range(N_LL + 1):
        k = 5 + i
        th = "2*ACOS(1-2*A%d)" % k
        fila(wr, k, [i / 100.0, 0 if i == 0 else "=ROUND((%s-SIN(%s))^(5/3)/(2*PI()*(%s)^(2/3)),5)" % (th, th, th), 0 if i == 0 else "=ROUND(((%s-SIN(%s))/(%s))^(2/3),5)" % (th, th, th)])
        wr.cell(k, 2).number_format = wr.cell(k, 3).number_format = "0.00000"
    # --- carcamos
    wc = wb.create_sheet("CARCAMOS")
    hoja(wc, "CARCAMOS DE BOMBEO Y LINEAS A PRESION (por vialidad). El golpe de ariete es una estimacion PRELIMINAR con Joukowsky (cierre instantaneo)",
         ["Carcamo", "Pozo", "Viviendas que recibe", "Llega al pozo", "Descarga a tramo", "Q medio (l/s)", "Q max. instantaneo (l/s)", "Longitud a presion (m)", "Desnivel (m)",
          "Q de bombeo (l/s)", "Diametro teorico por velocidad maxima (mm)", "Diametro adoptado (mm)", "Velocidad (m/s)", "Perdida hf (m)", "Carga dinamica total (m)", "Potencia (HP)",
          "Volumen util minimo (m3)", "Ciclo a Q medio (min)", "Arranques por hora a Q medio", "Sobrepresion Joukowsky (m)", "Presion maxima estimada (mca)", "Estatus"],
         [11, 9, 12, 11, 12, 10, 12, 12, 10, 11, 13, 11, 10, 10, 12, 10, 11, 11, 11, 12, 12, 12])
    for i, c in enumerate(D["carc"]):
        k = 5 + i
        fila(wc, k, [c["id"], "PV-%02d" % nodos[c["nodo"]]["num"], "=ROUND(SUMIF(SANITARIO!$D$5:$D$%d,A%d,SANITARIO!$G$5:$G$%d)+SUMIF($E$5:$E$%d,A%d,$C$5:$C$%d),2)" % (u, k, u, uc, k, uc),
                     "PV-%02d" % nodos[c["dest"]]["num"], c["desc"], "=ROUND(C%d*PARAMETROS!$B$6*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % k,
                     "=ROUND(F%d*IF(C%d*PARAMETROS!$B$6<1000,3.8,MAX(2.17,1+14/(4+SQRT(C%d*PARAMETROS!$B$6/1000)))),2)" % (k, k, k), round(c["long"], 2), round(c["desnivel"], 2),
                     "=ROUND(MAX(G%d,%s*PI()*(PARAMETROS!$B$29/1000)^2/4*1000),2)" % (k, PH["vimin"]),
                     "=ROUND(SQRT(4*J%d/1000/(PI()*%s))*1000,2)" % (k, PH["vimax"]), round(c["d"] * 1000, 2),
                     "=ROUND(J%d/1000/(PI()*(L%d/1000)^2/4),2)" % (k, k),
                     "=ROUND(10.674*(J%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(L%d/1000)^4.871)*H%d,2)" % (k, k, k), "=ROUND(I%d+N%d,2)" % (k, k),
                     "=ROUND(J%d*O%d/(76*PARAMETROS!$B$28),2)" % (k, k),
                     "=ROUND(3600/%s*J%d/4/1000,2)" % (PH["narr"], k),
                     "=ROUND(IF(AND(F%d>0,J%d>F%d),(Q%d*1000/F%d+Q%d*1000/(J%d-F%d))/60,0),2)" % (k, k, k, k, k, k, k, k),
                     "=ROUND(IF(R%d>0,60/R%d,0),2)" % (k, k), "=ROUND(%s*M%d/9.81,2)" % (PH["cel"], k), "=ROUND(O%d+T%d,2)" % (k, k),
                     '=IF(AND(L%d>=K%d,M%d>=%s,M%d<=%s,S%d<=%s,U%d<=%s),"CUMPLE","REVISAR")' % (k, k, k, PH["vimin"], k, PH["vimax"], k, PH["narr"], k, PH["ptrab"])], azul=(11,))
    if not D["carc"]:
        fila(wc, 5, ["sin carcamos"])
    fila(wc, uc + 2, ["Q de bombeo: el mayor entre el gasto maximo instantaneo y el que mantiene la velocidad minima en el diametro minimo de PARAMETROS. Volumen util minimo = (3600 / arranques por hora) x Q de bombeo / 4."])
    fila(wc, uc + 3, ["Golpe de ariete: sobrepresion = celeridad x velocidad / 9.81 (Joukowsky). Es una estimacion preliminar; el proyecto ejecutivo requiere el analisis de transitorios y la curva del equipo."])
    # --- pozos
    wz = wb.create_sheet("POZOS")
    hoja(wz, "CUADRO DE POZOS DE VISITA (solo los que tienen tuberia)", ["Pozo", "X", "Y", "Rasante (m)", "Plantilla (m)", "Profundidad (m)", "Tipo", "Estatus"], [10, 14, 14, 13, 13, 13, 26, 12])
    cn = {c["nodo"] for c in D["carc"]}
    for i, kk in enumerate(pzs):
        iv = D["inv"].get(kk, 1e9)
        iv = nodos[kk]["zr"] - Q["colchon"] - Q["diam_ds"][0] if iv > 1e8 else iv
        fila(wz, 5 + i, ["PV-%02d" % nodos[kk]["num"], round(nodos[kk]["xy"][0], 2), round(nodos[kk]["xy"][1], 2), round(nodos[kk]["zr"], 2), round(iv, 2), "=ROUND(D%d-E%d,2)" % (5 + i, 5 + i),
                         "carcamo de bombeo" if kk in cn else ("cabeza de atarjea" if nodos[kk].get("cabeza") else "comun"), '=IF(F%d<=%s,"CUMPLE","REVISAR")' % (5 + i, PH["pmax"])])
    # --- agua potable
    wa = wb.create_sheet("AGUA_POTABLE")
    hoja(wa, "RED DE AGUA POTABLE: GASTOS, PERDIDAS Y PRESIONES POR TRAMO (dinamica con gasto maximo horario y estatica sin gasto)",
         ["Tramo", "Crucero inicio", "Crucero fin", "Alimentado por", "Longitud (m)", "Viviendas propias", "Viviendas acumuladas", "Q max. horario (l/s)", "Diametro (mm)",
          "Velocidad (m/s)", "Perdida hf (m)", "Valvula reductora al inicio (VRP)", "Cota terreno inicio (m)", "Cota terreno fin (m)", "Piezometrica estatica (m)",
          "Piezometrica dinamica inicio (m)", "Piezometrica dinamica fin (m)", "Presion estatica fin (mca)", "Presion dinamica fin (mca)", "Estatus", "Calle"],
         [10, 10, 10, 12, 11, 11, 12, 12, 10, 10, 10, 12, 12, 12, 13, 13, 13, 12, 12, 16, 18])
    ua = 4 + len(A["rows"])
    for i, r in enumerate(A["rows"]):
        k = 5 + i
        s = segsA[r["seg"]]
        al = "MATCH(D%d,$A$5:$A$%d,0)" % (k, ua)
        fila(wa, k, [s["id"], "C-%02d" % nodosA[r["up"]]["num"], "C-%02d" % nodosA[r["dn"]]["num"], segsA[r["alim"]]["id"] if r["alim"] is not None else "TANQUE",
                     round(s["long"], 2), round(r["viv"], 2), "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d),2)" % (k, ua, k, ua),
                     "=ROUND(G%d*PARAMETROS!$B$6*PARAMETROS!$B$7*PARAMETROS!$B$8*PARAMETROS!$B$9/86400,2)" % k, round(r["d"] * 1000, 2),
                     "=ROUND(H%d/1000/(PI()*(I%d/1000)^2/4),2)" % (k, k),
                     "=ROUND(10.674*(H%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(I%d/1000)^4.871)*E%d,2)" % (k, k, k),
                     "VRP" if r.get("vrp") else "", round(nodosA[r["up"]]["zr"], 2), round(nodosA[r["dn"]]["zr"], 2),
                     '=ROUND(IF(L%d="VRP",MIN(M%d+%s,IF(D%d="TANQUE",PARAMETROS!$B$14,INDEX($O$5:$O$%d,%s))),IF(D%d="TANQUE",PARAMETROS!$B$14,INDEX($O$5:$O$%d,%s))),2)' % (k, k, PH["vrp"], k, ua, al, k, ua, al),
                     '=ROUND(MIN(O%d,IF(D%d="TANQUE",PARAMETROS!$B$14,INDEX($Q$5:$Q$%d,%s))),2)' % (k, k, ua, al), "=ROUND(P%d-K%d,2)" % (k, k),
                     "=ROUND(O%d-N%d,2)" % (k, k), "=ROUND(Q%d-N%d,2)" % (k, k),
                     '=IF(R%d>PARAMETROS!$B$16,"ALTA: REVISAR",IF(S%d<PARAMETROS!$B$15,"BAJA: REVISAR","CUMPLE"))' % (k, k), E["vias"][s["via"]].get("calle", "")], azul=(8, 11))
    fila(wa, ua + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % ua, "=ROUND(SUM(F5:F%d),2)" % ua], negr=True)
    fila(wa, ua + 2, ["Valvulas reductoras", "", "", "", '=COUNTIF(L5:L%d,"VRP")' % ua])
    fila(wa, ua + 3, ["Presion estatica maxima (mca)", "", "", "", "=ROUND(MAX(R5:R%d),2)" % ua]); fila(wa, ua + 4, ["Presion dinamica minima (mca)", "", "", "", "=ROUND(MIN(S5:S%d),2)" % ua])
    fila(wa, ua + 5, ["Tramos por revisar", "", "", "", '=COUNTIF(T5:T%d,"*REVISAR")' % ua])
    fila(wa, ua + 7, ["Nota: la presion maxima se revisa sin gasto (estatica) y la minima con el gasto maximo horario (dinamica). Escribir VRP en la columna L coloca una valvula reductora al inicio del tramo: "
                      "de ahi hacia abajo la piezometrica parte de la cota del crucero mas la presion de salida de PARAMETROS."])
    # --- pluvial: gasto por punto bajo
    adyA = {}
    for i, s in enumerate(segsA):
        adyA.setdefault(s["a"], []).append((s["b"], i)); adyA.setdefault(s["b"], []).append((s["a"], i))
    PE = calc_esc(E, Q, nodosA, segsA, adyA)
    wl = wb.create_sheet("PLUVIAL")
    hoja(wl, "GASTO PLUVIAL POR PUNTO BAJO (metodo racional, Q = 2.778 C i A)", ["Punto bajo", "Crucero", "X", "Y", "Area tributaria (ha)", "Gasto (l/s)"], [22, 12, 14, 14, 14, 14])
    ul = 4 + max(len(PE["bajos"]), 1)
    for i, b in enumerate(PE["bajos"]):
        k = 5 + i
        fila(wl, k, [b["id"], "C-%02d" % nodosA[b["nodo"]]["num"], round(nodosA[b["nodo"]]["xy"][0], 2), round(nodosA[b["nodo"]]["xy"][1], 2), round(b["area"], 2),
                     "=ROUND(2.778*PARAMETROS!$B$30*PARAMETROS!$B$31*E%d,2)" % k])
    fila(wl, ul + 1, ["TOTAL A BOCAS DE TORMENTA", "", "", "", "=ROUND(SUM(E5:E%d),2)" % ul, "=ROUND(SUM(F5:F%d),2)" % ul], negr=True)
    fila(wl, ul + 2, ["Fuera de vialidad (areas verdes y cesion)", "", "", "", "=ROUND(PARAMETROS!$B$32-E%d,2)" % (ul + 1), "=ROUND(2.778*PARAMETROS!$B$30*PARAMETROS!$B$31*E%d,2)" % (ul + 2)])
    fila(wl, ul + 3, ["TOTAL DEL PREDIO", "", "", "", "=ROUND(E%d+E%d,2)" % (ul + 1, ul + 2), "=ROUND(F%d+F%d,2)" % (ul + 1, ul + 2)], negr=True)
    fila(wl, ul + 5, ["Periodo de retorno declarado (anos)", "", "", "", "=%s" % PH["tr"]]); fila(wl, ul + 6, ["Duracion declarada (min)", "", "", "", "=%s" % PH["dur"]])
    fila(wl, ul + 7, ["Intensidad de diseno (mm/h)", "", "", "", "=PARAMETROS!$B$31"])
    fila(wl, ul + 9, ["Nota: la intensidad es un dato de entrada; debe leerse de la curva intensidad-duracion-periodo de retorno oficial para el periodo y la duracion declarados. Los tres valores son supuestos a confirmar con el organismo operador."])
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
          ("Reactancia del conductor de media tension", QE["x_mt"], "ohm/km", "Valor tipico, confirmar con la ficha del fabricante"),
          ("Sistema del comercio (monofasico o trifasico)", "trifasico" if R.get("tri") else "monofasico", "", "Parametro com_sistema; se cambia en el archivo de parametros y se vuelve a correr. " + _com_txt(QE, R)),
          ("Comercio alimentado en baja tension hasta", QE["com_kva_bt"], "kVA", "Supuesto de proyecto (com_kva_bt): con mas demanda lleva transformador propio; confirmar con CFE"),
          ("Viviendas minimas para transformador propio en una calle", QE["viv_min_trafo"], "viv", "Supuesto de proyecto (viv_min_trafo): con menos, la calle se alimenta del transformador vecino si cumple caida y cargabilidad"),
          ("Distancia maxima entre postes de alumbrado", QE["sep_lum"], "m", "Regla del proyecto (sep_lum): distancia real entre postes consecutivos; se respeta aunque salgan mas luminarias")]
    for i, f_ in enumerate(pe):
        pon(we, 5 + i, 14, f_, azul=(1,))
    FP, XB, VB, MAXA, LACO, VAL, DVAL, KVMT = ("ELECTRICO!$O$%d" % r for r in range(5, 13))
    SEN = "SQRT(1-%s^2)" % FP
    caps = sorted(QE["kvas_trafo"])
    rk = 5 + len(pe) + 1
    pon(we, rk, 14, ["Capacidades de transformador (de menor a mayor)", "kVA", "", "Se elige la menor que cumple la carga maxima (PARAMETROS!B19); PARAMETROS!B18 es la capacidad maxima admitida"], negr=True)
    for i, k_ in enumerate(caps):
        pon(we, rk + 1 + i, 14, ["Capacidad %d" % (i + 1), k_, "kVA", "Serie de transformador pedestal monofasico; supuesto a cotejar con la especificacion CFE K0000-04"], azul=(1,))
    caps3 = sorted(float(k_) for k_ in QE["kvas_trafo_3f"])
    r3 = rk + len(caps) + 2
    pon(we, r3, 14, ["Capacidades de transformador trifasico para comercio (de menor a mayor)", "kVA", "", "Solo se usa si el sistema del comercio es trifasico"], negr=True)
    for i, k_ in enumerate(caps3):
        pon(we, r3 + 1 + i, 14, ["Capacidad trifasica %d" % (i + 1), k_, "kVA", "Serie de transformador pedestal trifasico; supuesto sin fuente verificada, cotejar con la especificacion de CFE"], azul=(1,))
    rc = r3 + len(caps3) + 2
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
    ra = rs + 15  # circuitos de alumbrado
    a1, a2 = ra + 1, ra + max(len(R["al"]), 1)
    capf = "%.10g" % caps[-1]
    for k_ in reversed(range(len(caps) - 1)):
        capf = "IF(E{r}<=$O$%d*PARAMETROS!$B$19,$O$%d,%s)" % (rk + 1 + k_, rk + 1 + k_, capf)
    capf3 = "$O$%d" % (r3 + len(caps3))
    for k_ in reversed(range(len(caps3) - 1)):
        capf3 = "IF(E{r}<=$O$%d*PARAMETROS!$B$19,$O$%d,%s)" % (r3 + 1 + k_, r3 + 1 + k_, capf3)
    for j, t in enumerate(R["tr"]):
        k = 5 + j
        fila(we, k, ["T-%02d" % (j + 1), round(t["viv"], 2), 1 if t.get("com") else "=LOOKUP(B%d,%s,%s)" % (k, CN, CF),
                     "=ROUND(SUMIF($C$%d:$C$%d,A%d,$D$%d:$D$%d)*PARAMETROS!$B$20/1000/%s,2)" % (a1, a2, k, a1, a2, FP), "=ROUND(B%d*PARAMETROS!$B$17*C%d+D%d,2)" % (k, k, k),
                     ("=" + capf3.replace("{r}", str(k))) if t.get("tri") else "=MIN(%s,PARAMETROS!$B$18)" % capf.replace("{r}", str(k)), "=ROUND(E%d/F%d*100,2)" % (k, k), t["fase"], t.get("calle") or "comercio",
                     "banqueta junto a area verde" if t["verde"] else ("banqueta, lindero del lote comercial" if t.get("com") else "banqueta, entre dos lotes"), '=IF(G%d<=PARAMETROS!$B$19*100,"CUMPLE","REVISAR")' % k,
                     '=ROUND(IF(H%d="ABC",E%d/(SQRT(3)*%s),E%d/(%s/SQRT(3))),2)' % (k, k, KVMT, k, KVMT)], azul=(7,))
    fila(we, ue + 1, ["TOTAL", "=ROUND(SUM(B5:B%d),2)" % ue, "", "=ROUND(SUM(D5:D%d),2)" % ue, "=ROUND(SUM(E5:E%d),2)" % ue, "=ROUND(SUM(F5:F%d),2)" % ue, "=ROUND(E%d/F%d*100,2)" % (ue + 1, ue + 1)], negr=True)
    enc(we, rb, ["Fase", "Transformadores monofasicos", "Carga (kVA)", "Corriente en media tension (A) = carga / (kV / 1.732)", "Respecto al promedio (%)"])
    for i, f_ in enumerate("ABC"):
        k = rb + 1 + i
        fila(we, k, [f_, '=COUNTIF($H$5:$H$%d,A%d)' % (ue, k), '=ROUND(SUMIF($H$5:$H$%d,A%d,$E$5:$E$%d)+SUMIF($H$5:$H$%d,"ABC",$E$5:$E$%d)/3,2)' % (ue, k, ue, ue, ue), "=ROUND(C%d/(%s/SQRT(3)),2)" % (k, KVMT),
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
    fila(we, rs + 11, ["Lineas o equipos sobre propiedad privada", int(R["cruzan"]), "pieza", 0, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 11, rs + 11)])
    fila(we, rs + 12, ["Registros, postes o transformadores dentro del arroyo", int(R.get("en_arroyo", 0)), "pieza", 0, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 12, rs + 12)])
    fila(we, rs + 13, ["Distancia real maxima entre postes consecutivos", round(R["sep_real"], 2), "m", "=$O$%d" % (4 + len(pe)), '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 13, rs + 13)])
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
        fila(wt, k, ["BT-%02d" % (i + 1), "T-%02d" % (b["tr"] + 1), b["calle"], b["lotes"], b.get("nram", b["lotes"]), 1 if b.get("com") else "=LOOKUP(E%d,%s,%s)" % (k, CN, CF), round(b["leq"], 2),
                     "=ROUND(E%d*PARAMETROS!$B$17*F%d*1000/%s,2)" % (k, k, VB), b["cable"], b["r"], "=ROUND(100*2*H%d*(J%d*%s+%s*%s)*G%d/1000/%s,2)" % (k, k, FP, XB, SEN, k, VB), Q["dv_max"],
                     '=IF(AND(K%d<=L%d,O%d<=P%d),"CUMPLE","REVISAR")' % (k, k, k, k), b.get("nmax", b["lotes"]),
                     ("=ROUND(N%d*PARAMETROS!$B$17*1000/%s,2)" % (k, VB)) if b.get("com") else "=ROUND(N%d*PARAMETROS!$B$17*LOOKUP(N%d,%s,%s)*1000/%s,2)" % (k, k, CN, CF, VB), b.get("cap", 0.0) if b.get("cap", 1e9) < 1e8 else ""], azul=(9, 11, 15))
    ub = 5 + len(cirs)
    fila(wt, ub + 1, ["Factor de potencia, reactancia, tension y tabla de coincidencia: hoja ELECTRICO, columnas N a Q (en azul)."])
    fila(wt, ub + 2, ["Capacidad de conduccion: " + NOM_AMP])
    fila(wt, ub + 3, ["Columna E: lotes (o viviendas equivalentes de comercio) con cuya corriente se calcula la caida. En una calle alimentada desde el transformador vecino se toma la calle completa y la longitud incluye el alimentador."])
    fila(wt, ub + 4, [_com_txt(QE, R)])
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
