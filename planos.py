#!/usr/bin/env python3
"""Planos de ingenieria a partir de la lotificacion del motor (archivo *_estado.pkl).
Uso: python3 planos.py salida/PROYECTO_estado.pkl --out planos [--dxf predio_original.dxf]
Entrega: LOT (manzanero), VTRA (vialidades), N-R (niveles y rasantes con perfiles), AP (agua potable),
DS (drenaje sanitario), RE (red electrica y alumbrado) en DXF + PNG, y la memoria de calculo en Excel."""
import argparse, copy, heapq, math, os, pickle, sys
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points, substring, unary_union

PAVIMENTOS = {  # capas de arriba hacia abajo: (nombre, espesor MINIMO en m, coeficiente estructural AASHTO a_i, drenaje m_i). La funcion pavimento() engrosa lo necesario por tipo de calle.
    # Empedrado a = 0.12: valor conservador de anteproyecto (supuesto, AASHTO 93 no lo tabula); confirmar con mecanica de suelos. En concreto e hibrido rige la ecuacion de pavimento rigido (a no se usa).
    "empedrado": [("Empedrado zampeado: piedra asentada y junteada con mortero", 0.15, 0.12, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
                  ("Subbase compactada al 95 %", 0.15, 0.11, 1.0)],
    # Adoquin: ICPI Tech Spec 4 da 0.44 por pulgada al conjunto de adoquin de 80 mm y cama de arena de 25 mm (SN = 4.125 x 0.44 = 1.82).
    # Aqui la cama es de 3 cm y a = 0.42 sobre los 11 cm da ese mismo SN de 1.82: el excedente de arena no se acredita.
    "adoquin": [("Adoquin de concreto de 8 cm sobre cama de arena de 3 cm", 0.11, 0.42, 1.0), ("Base hidraulica compactada al 100 %", 0.20, 0.14, 1.0),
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
    adoquin="ICPI Tech Spec 4, Structural Design of Interlocking Concrete Pavement: coeficiente de 0.44 por pulgada para adoquin de 80 mm con cama de arena de 25 mm (SN = 1.82). https://icpi.org/s/Tech-Spec-4-Structural-Design.pdf",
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


def estaciones(v):
    """Estaciones de un tramo (distancia desde su inicio): sus dos extremos y los cadenamientos cerrados a cada 20 m de su calle, que son los
    que se rotulan en la planta y en los perfiles de N-R-01. Si el tramo aun no tiene cadenamiento, a cada 20 m desde su inicio."""
    L = float(v["long"])
    if "cad0" not in v:
        return estaciones_20(L)
    c0, out = float(v["cad0"]), {0.0, L}
    for kk in range(int(math.ceil(c0 / 20.0 - 1e-9)), int(math.floor((c0 + L) / 20.0 + 1e-9)) + 1):
        s_ = kk * 20.0 - c0
        s_ = L - s_ if v.get("cad_inv") else s_
        if 3.0 < s_ < L - 3.0:  # un cadenamiento cerrado a menos de 3 m del cruce se toma en el cruce
            out.add(round(s_, 4))
    return sorted(out)


def cad_txt(c):
    """Cadenamiento como texto: 0+120 si es cerrado al metro, 0+052.58 si no."""
    c = round(float(c), 2)
    k, r = int(c // 1000), c - 1000 * (c // 1000)
    return "%d+%03d" % (k, round(r)) if abs(r - round(r)) < 0.005 else "%d+%06.2f" % (k, r)


def terracerias(vias, P, Q, pav=None):
    """UNICA funcion de terracerias: volumenes a subrasante por promedio de areas extremas entre estaciones (los cruces y los cadenamientos
    cerrados a cada 20 m), con taludes. La seccion se toma con el terreno a nivel en el sentido transversal (cota del eje).
    La caja del pavimento se cobra solo bajo el arroyo; bajo banquetas la terraceria llega al nivel de rasante.
    Primero se retira el despalme en todo el ancho que ocupa la terraceria; corte y terraplen se miden desde el terreno ya despalmado.
    Incluye abundamiento, compactacion, el balance corte - terraplen y la ordenada de curva masa acumulada en cada tramo
    (corte x compactacion - terraplen, en m3 compactos). Escribe v["corte"], v["relleno"] y v["despalme"]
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
        for s_ in estaciones(v):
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
            f["h"] = _r2(f["ras"] - f["tn"])  # rasante menos terreno natural en el eje: positivo terraplen, negativo corte
            f["om"] = _r2((0.0 if ant is None else ant["om"]) + f["vc"] * fco - f["vt"])  # ordenada de curva masa del tramo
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
    """Cruces: lo que la rasante calculada (v["perfil"]) resuelve y lo que deja como quiebre de pendiente, con su valor. No propone otra rasante.
    - calle local que BAJA desde la avenida: motor.rasantes ya la empato a la guarnicion de la avenida con su curva vertical (v["emp"]); resuelto.
    - calle local que SUBE desde la avenida: empatarla a la guarnicion haria un punto bajo, asi que conserva su tangente desde el eje; queda el
      quiebre contra el bombeo de la avenida y el desnivel en la guarnicion, que se reportan.
    - dos tramos que continuan la misma calle (o la avenida): queda el quiebre entre sus pendientes si pasa de la tolerancia.
    Devuelve dict(a, b, caso, A en %, esc = desnivel en la guarnicion en m, resuelto, detalle)."""
    bombeo = float((Q or {}).get("bombeo", DEF["bombeo"]))
    tol = float(pvial("quiebre_tol", Q, P))
    ext, out = {}, []
    for i, v in enumerate(vias):
        pf = v.get("perfil") or []
        if len(pf) < 2 or v["long"] < 5:
            continue
        L = v["long"]
        sp = np.linspace(0, L, len(pf)); zr = np.array([q[2] for q in pf])
        dd = min(10.0, L / 2)
        for fin in (False, True):
            c0 = v["geom"].coords[-1 if fin else 0]
            c1 = v["geom"].interpolate(L - min(8.0, L) if fin else min(8.0, L)).coords[0]
            u = np.array(c1[:2]) - np.array(c0[:2]); u = u / (np.linalg.norm(u) + 1e-12)
            g = 100 * ((np.interp(L - dd, sp, zr) - zr[-1]) if fin else (np.interp(dd, sp, zr) - zr[0])) / dd  # pendiente saliendo del cruce (%)
            ext.setdefault(nk(c0), []).append(dict(i=i, fin=fin, u=u, g=float(g), av=v.get("tipo") == "C"))
    nombres = dict(curva="baja desde la avenida: empatada a su guarnicion con curva vertical", quiebre="baja desde la avenida: empatada a su guarnicion, sin curva",
                   sube="sube desde la avenida: quiebre contra su bombeo", corto="tramo corto junto a la avenida: quiebre contra su bombeo",
                   plano="sale de la avenida casi a nivel: quiebre contra su bombeo")
    for k, lst in ext.items():
        usados = set()
        hay_av = any(q["av"] for q in lst)
        pares = sorted(((float(a["u"] @ b["u"]), x, y) for x, a in enumerate(lst) for y, b in enumerate(lst) if y > x), key=lambda q: q[0])
        for cs, x, y in pares:  # tramos opuestos en el nodo: la calle continua (en un cruce con la avenida solo continua la avenida)
            if cs > -0.9 or x in usados or y in usados or (hay_av and not (lst[x]["av"] and lst[y]["av"])):
                continue
            usados |= {x, y}
            a, b = lst[x], lst[y]
            A = abs(a["g"] + b["g"])
            if A > tol:
                out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=vias[a["i"]]["id"], b=vias[b["i"]]["id"], caso="quiebre entre dos tramos de la misma calle", A=A, esc=0.0, resuelto=False,
                                detalle="en %s" % ("cresta" if a["g"] + b["g"] < 0 else "columpio")))
        if not hay_av:
            continue
        av_ = max((vias[q["i"]] for q in lst if q["av"]), key=lambda w: w["R"])
        arr = min(av_.get("arroyo", av_["R"]), av_["R"]) / 2
        for a in lst:
            if a["av"]:
                continue
            v = vias[a["i"]]
            e = next((e_ for e_ in v.get("emp") or [] if bool(e_["fin"]) == a["fin"]), None)
            if e is None:  # estado anterior a esta version: sin empate calculado
                e = dict(tipo="sube" if a["g"] >= 0 else "corto", A=abs(a["g"] + bombeo))
            if e["tipo"] == "curva":
                out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=v["id"], b="avenida", caso=nombres["curva"], A=float(e["A"]), esc=0.0, resuelto=bool(e["ok"]),
                                detalle="curva en %s L = %.0f m, K = %.1f (minimo %.0f)" % (e["cv"], e["L"], e["K"], e["K_min"])))
            elif e["tipo"] == "quiebre":
                if e["A"] > tol:
                    out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=v["id"], b="avenida", caso=nombres["quiebre"], A=float(e["A"]), esc=0.0, resuelto=False, detalle="la curva no cabe"))
            elif e["A"] > tol:
                out.append(dict(nodo=(k[0] / 2, k[1] / 2), a=v["id"], b="avenida", caso=nombres[e["tipo"]], A=float(e["A"]), esc=float(e["A"]) / 100 * arr, resuelto=False,
                                detalle="la rasante sigue su tangente desde el eje de la avenida"))
    return out


def cv_elementos(v):
    """Elementos de la curva vertical del tramo en el sentido del cadenamiento: [(PCV|PIV|PTV, distancia s en el tramo, cota)], pendiente de
    entrada y de salida (%), A (%) y ordenada E (m). Las mismas cifras van al perfil de N-R-01 y a la memoria."""
    cv, inv = v["cv"], bool(v.get("cad_inv"))
    el = [(cv["s"] - cv["L"] / 2, cv["z"] - cv["g1"] / 100 * cv["L"] / 2), (cv["s"], cv["z"]), (cv["s"] + cv["L"] / 2, cv["z"] + cv["g2"] / 100 * cv["L"] / 2)]
    el = [(n_, s_, z_) for n_, (s_, z_) in zip(("PCV", "PIV", "PTV"), el[::-1] if inv else el)]
    ga, gb = (-cv["g2"], -cv["g1"]) if inv else (cv["g1"], cv["g2"])
    A = abs(cv["g2"] - cv["g1"])
    return el, ga, gb, A, A * cv["L"] / 800


def emp_elementos(v, e):
    """Elementos de la curva de empate con la avenida (e, de v["emp"]) en el sentido del cadenamiento, igual que cv_elementos."""
    inv = bool(v.get("cad_inv"))
    s0, s1 = (e["s"] - e["L"] / 2, e["s"] + e["L"] / 2)
    el = [(s0, e["z"] - e["g1"] / 100 * e["L"] / 2), (e["s"], e["z"]), (s1, e["z"] + e["g2"] / 100 * e["L"] / 2)]
    el = [(n_, s_, z_) for n_, (s_, z_) in zip(("PCV", "PIV", "PTV"), el[::-1] if inv else el)]
    ga, gb = (-e["g2"], -e["g1"]) if inv else (e["g1"], e["g2"])
    return el, ga, gb, e["A"], e["A"] * e["L"] / 800


def cota_ras(v, s_):
    """Cota de rasante del tramo a la distancia s_ de su inicio: SIEMPRE del perfil calculado. Es la que se dibuja, la de terracerias y la de las redes."""
    pf = v["perfil"]
    return float(np.interp(s_, np.linspace(0, v["long"], len(pf)), [q[2] for q in pf]))


def polis(g):
    if g is None or g.is_empty:
        return []
    if g.geom_type == "Polygon":
        return [g]
    return [x for x in getattr(g, "geoms", []) if x.geom_type == "Polygon" and not x.is_empty]


# ------------------------------------------------------------------ lienzo: mismas primitivas a DXF, PNG y PDF
# La planta se dibuja en metros reales (coordenadas del predio). Cuadros, notas, detalles y pie de plano se dibujan
# como en papel (milimetros a 1:1000) y al componer la lamina se llevan a la escala elegida, de modo que impresos
# miden siempre lo mismo sea cual sea la escala de la planta.
FORMATOS = [(900.0, 600.0), (1200.0, 900.0), (1500.0, 900.0), (1800.0, 900.0)]  # hojas apaisadas, mm; si nada cabe se alarga el rollo de 90
ESCALAS = [500, 750, 1000, 1250, 1500, 2000]  # escalas normalizadas de la planta
ESCALAS_EXTRA = [2500, 3000, 4000, 5000]  # solo para predios que no caben a 1:2000 en la hoja mas grande
ESCALAS_DETALLE = [1000, 750, 500]  # perfiles y secciones tipo (lo dibujado fuera de la planta)
MARGEN_LAMINA = 10.0  # mm de papel de la orilla de la hoja al marco (el doble a la izquierda, para encuadernar)
FRANJA = 180.0  # mm de ancho de la columna derecha: croquis, norte, simbologia, cuadros y pie de plano
ORILLA = 3.0  # mm libres por dentro de la columna derecha
SEP = 6.0  # mm entre bloques
ORILLA_PLANTA = 5.0  # mm alrededor de la planta; hasta ahi llega el dibujo original de fondo
TEXTO_MIN = 2.0  # mm: altura minima de texto impreso
TOL_TEXTO = 0.80  # un texto que queda entre 80 % y 100 % del minimo se sube al minimo; mas chico se avisa
ANCHO_CAR = 0.62  # ancho medio de un caracter en veces la altura del texto (Arial con factor de ancho 0.85)
ESTILO_TEXTO, FUENTE_DXF, FACTOR_ANCHO = "ROTULO", "arial.ttf", 0.85
ALIAS_CAPA = {"MARCO": "LAM-MARCO", "PIE-DE-PLANO": "LAM-PIE", "CUADRO": "LAM-CUADRO", "NOTAS": "LAM-NOTAS"}  # nombre con el que la capa sale al DXF
ORDEN_JUEGO = ["LOT-01", "ACD-01", "VTRA-01", "N-R-01", "N-R-02", "PAV-01", "AP-01", "DS-01", "ESC-01", "MT-01", "BT-01", "AL-01"]
SIMBOLOS = {  # capa: descripcion para la simbologia (solo capas con lineas o circulos en la planta)
    "POLIGONO": "Limite del predio", "BASE-PARAMENTO": "Paramento (limite de manzana)", "BASE-GUARNICION": "Guarnicion", "BASE-LOTES": "Lindero de lote",
    "BASE-CESION": "Area de cesion", "BASE-AGUA": "Zona federal", "00-ORIGINAL": "Dibujo original (fondo)",
    "LOT-VERTICE": "Vertice del poligono", "ACD-LIMITE": "Area de cesion para destinos",
    "VIAL-EJE": "Eje de vialidad", "VIAL-EJE-BASE": "Eje de vialidad", "VIAL-RADIO": "Radio de retorno o glorieta", "VIAL-CADENAMIENTO": "Cadenamiento a cada 20 m",
    "RAS-EJE": "Eje con rasante propuesta", "RAS-COTA": "Cota de rasante",
    "DS-TUBERIA": "Atarjea o colector", "DS-POZO": "Pozo de visita", "DS-FLECHA": "Sentido del flujo", "DS-EMISOR": "Emisor", "DS-IMPULSION": "Linea a presion",
    "DS-COLECTOR-FRANJA": "Colector por franja de servicio", "DS-CARCAMO": "Carcamo de bombeo", "DS-DESCARGA": "Descarga domiciliaria",
    "AP-TUBERIA": "Tuberia de agua potable", "AP-CRUCERO": "Crucero", "AP-TANQUE": "Tanque de regulacion", "AP-TOMA": "Toma domiciliaria", "AP-VALVULA": "Valvula",
    "RE-MEDIA-TENSION": "Linea de media tension", "RE-TRANSFORMADOR": "Transformador", "RE-REGISTRO-MT": "Registro de media tension",
    "RE-BAJA-TENSION": "Circuito de baja tension", "RE-REGISTRO-BT": "Registro de baja tension", "RE-ACOMETIDA-BT": "Acometida a lote",
    "AL-LUMINARIA": "Luminaria", "AL-CIRCUITO": "Circuito de alumbrado", "AL-MEDICION": "Medicion de alumbrado",
    "ESC-CALLE": "Escurrimiento por la calle", "ESC-TERRENO": "Escurrimiento por el terreno", "ESC-PUNTO-BAJO": "Punto bajo (boca de tormenta)"}
ACI_RGB = {1: "#d62728", 2: "#b8a200", 3: "#3a9a3a", 4: "#17a2b8", 5: "#1f5fd0", 6: "#c0399f", 7: "#111111", 8: "#8c8c8c", 9: "#c4c4c4",
           30: "#ff7f0e", 140: "#4a6fa5", 200: "#7b4fa3", 34: "#8a5a2b"}


def caja_texto(s, x, y, h, al="MC", rot=0.0):
    """Caja (x0, y0, x1, y1) que ocupa un texto, con el ancho estimado por numero de caracteres."""
    w = max(len(str(s)), 1) * h * ANCHO_CAR
    xi = {"ML": 0.0, "MC": -w / 2, "MR": -w}[al]
    c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    px = [(x + u * c - v * s_, y + u * s_ + v * c) for u, v in ((xi, -h / 2), (xi + w, -h / 2), (xi + w, h / 2), (xi, h / 2))]
    return (min(p[0] for p in px), min(p[1] for p in px), max(p[0] for p in px), max(p[1] for p in px))


def rect_texto(s, x, y, h, al="MC", rot=0.0, holgura=0.0):
    """Rectangulo girado (Polygon) que ocupa un texto; sirve para probar si dos rotulos se enciman o si uno cabe en un lote."""
    w = max(len(str(s)), 1) * h * ANCHO_CAR
    xi = {"ML": 0.0, "MC": -w / 2, "MR": -w}[al]
    c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    d = holgura
    return Polygon([(x + u * c - v * s_, y + u * s_ + v * c) for u, v in ((xi - d, -h / 2 - d), (xi + w + d, -h / 2 - d), (xi + w + d, h / 2 + d), (xi - d, h / 2 + d))])


def traslape(a, b, tol=0.05):
    """True si dos cajas (x0, y0, x1, y1) se enciman; tocarse por la orilla no cuenta."""
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def crecer(c, d):
    """La caja c agrandada d por cada lado (d negativo la encoge)."""
    return (c[0] - d, c[1] - d, c[2] + d, c[3] + d)


def _envolvente(cajas):
    return (min(c[0] for c in cajas), min(c[1] for c in cajas), max(c[2] for c in cajas), max(c[3] for c in cajas))


def tipo_linea(capa):
    """Tipo de linea de una capa: los ejes van con linea de centro; lo demas, continua."""
    return "CENTER" if capa.endswith(("-EJE", "-EJE-BASE")) else "CONTINUOUS"


def grosor_linea(capa):
    """Grosor de impresion de la capa en centesimas de milimetro."""
    if capa == "MARCO":
        return 70
    if capa == "POLIGONO" or capa.startswith(("AP-TUB", "DS-TUB", "RE-MEDIA", "RE-BAJA", "AL-CIRC", "VIAL-EJE", "RAS-RASANTE", "RAS-EJE", "ACD-LIMITE", "DS-EMISOR", "DS-IMPULSION", "DS-COLECTOR")):
        return 50
    if capa == "00-ORIGINAL":
        return 9
    if capa.startswith("BASE") or capa in ("RAS-RETICULA", "HOJA"):
        return 13
    if capa in ("CUADRO", "NOTAS"):
        return 18
    return 25


def _acomodar(W, H, pw, ph, h_fijo, h_pie, bl, modo):
    """Acomodo de una lamina en milimetros de papel, con el origen en la esquina de arriba a la izquierda del marco.
    W, H: marco. pw, ph: planta. h_fijo: alto de lo que encabeza la columna derecha. h_pie: alto del pie de plano.
    bl: [(ancho, alto)] de cuadros, notas y detalles, en su orden. modo 'col': lo que no cabe en la columna derecha va en
    columnas a la derecha de la planta y luego en filas debajo de ella; modo 'fila': al reves.
    Devuelve (posicion de la planta, {indice: (x, y)}) o None si no cabe."""
    A = W - FRANJA
    P = ORILLA_PLANTA
    if pw + 2 * P > A or ph + 2 * P > H:
        return None
    pos, resto = {}, []
    yf, y_lim = ORILLA + h_fijo, H - ORILLA - h_pie - SEP
    for i, (w, h) in enumerate(bl):
        if w <= FRANJA - 2 * ORILLA + 1e-6 and yf + h <= y_lim + 1e-6:
            pos[i] = (A + ORILLA, yf); yf += h + SEP
        else:
            resto.append(i)
    xd, yd = P + pw + SEP, P + ph + SEP  # donde empieza lo que va a la derecha y lo que va debajo de la planta
    if modo == "col":
        regs = [["col", xd, P, A - P, H - P, []], ["fila", P, yd, P + pw, H - P, []]]
    else:
        regs = [["fila", P, yd, A - P, H - P, []], ["col", xd, P, A - P, P + ph, []]]
    for i in resto:
        w, h = bl[i]
        puesto = False
        for tipo, x0, y0, x1, y1, pistas in regs:  # pista: [inicio, grueso, avance] de una columna o una fila
            a, b = (w, h) if tipo == "col" else (h, w)  # a: a lo ancho de la pista; b: a lo largo
            ini, fin, lo, hi = (x0, x1, y0, y1) if tipo == "col" else (y0, y1, x0, x1)
            for k, t in enumerate(pistas):
                cabe = a <= t[1] + 1e-6 or (k == len(pistas) - 1 and t[0] + a <= fin + 1e-6)
                if cabe and t[2] + b <= hi + 1e-6:
                    t[1] = max(t[1], a)
                    pos[i] = (t[0], t[2]) if tipo == "col" else (t[2], t[0])
                    t[2] += b + SEP; puesto = True
                    break
            if not puesto:
                n0 = pistas[-1][0] + pistas[-1][1] + SEP if pistas else ini
                if n0 + a <= fin + 1e-6 and lo + b <= hi + 1e-6:
                    pistas.append([n0, a, lo + b + SEP])
                    pos[i] = (n0, lo) if tipo == "col" else (lo, n0)
                    puesto = True
            if puesto:
                break
        if not puesto:
            return None
    # la planta se centra en el hueco que le queda
    cols = [r for r in regs if r[0] == "col"][0][5]
    filas = [r for r in regs if r[0] == "fila"][0][5]
    px = P if cols else (A - pw) / 2
    py = P if filas else (H - ph) / 2
    if modo == "col" and cols and filas:
        py = P
    return (px, py), pos


class Plano:
    juego = None  # si hay un Juego abierto, guardar() solo apunta la lamina y el juego la emite al final con su numero "n de N"

    def __init__(self, clave, titulo, E, ent=None):
        self.clave, self.titulo, self.E, self.ent = clave, titulo, E, ent
        self.capas, self.L, self.T, self.C = {}, [], [], []
        self.cajas = []  # registro de bloques: dict(tipo, nombre, box, iL, iT, iC, s); tipo: dibujo, tabla, notas, detalle, lamina, pie, marco
        self.simb = {}  # descripcion propia de una capa para la simbologia: {capa: texto}; "" la quita
        self.marco = self.hoja = None  # cajas del marco y de la orilla de la hoja, en metros de dibujo
        self.formato = self.escala = self.escala_detalle = None  # (ancho, alto) en mm, denominador de la planta y de los detalles
        self.lamina = (1, 1)  # numero de lamina y total del juego
        self.indice = None  # filas del indice de planos (solo en la primera lamina del juego)
        self.avisos = []
        self._fondo = []  # dibujo original recortado a la ventana de la planta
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

    # ---------------------------------------------------------------- registro de bloques
    def _registrar(self, tipo, nombre, box, i0, j0, k0=None):
        k0 = len(self.C) if k0 is None else k0
        c = dict(tipo=tipo, nombre=str(nombre), box=tuple(float(v) for v in box), L=(i0, len(self.L)), T=(j0, len(self.T)),
                 iL=set(range(i0, len(self.L))), iT=set(range(j0, len(self.T))), iC=set(range(k0, len(self.C))), s=1.0)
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
        """filas: lista de listas; la primera es el titulo (una celda) y la segunda el encabezado. Medidas como en papel: milimetros.
        Devuelve la y de abajo del cuadro. El cuadro queda registrado y al componer la lamina se acomoda en la columna derecha
        o junto a la planta; la posicion pedida solo da el orden."""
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
                elif str(c):
                    self.texto(c, xx + 2.5, yy - hf / 2, ht, capa, "ML")
                xx += anchos[j]
        xx = x0
        for a in anchos[:-1]:
            xx += a
            self.linea([(xx, y1 - hf), (xx, y1 - len(filas) * hf)], capa)
        self._registrar("tabla", filas[0][0] if filas and filas[0] else "cuadro", (x0, y1 - len(filas) * hf, x0 + W, y1), i0, j0)
        return y1 - len(filas) * hf

    def base(self, lotes_txt=False, tenue=True, cad=False):  # los cadenamientos solo van en el plano de rasantes
        """Planta base del fraccionamiento. lotes_txt se conserva por compatibilidad: los rotulos de lote los pone plano_lot."""
        E = self.E
        self.capa("POLIGONO", 7); self.capa("BASE-PARAMENTO", 8); self.capa("BASE-GUARNICION", 9); self.capa("BASE-LOTES", 8 if tenue else 2)
        self.capa("BASE-CESION", 3); self.capa("BASE-AGUA", 5); self.capa("BASE-TEXTO", 8); self.capa("PIE-DE-PLANO", 7); self.capa("MARCO", 7)
        i0, j0, k0 = len(self.L), len(self.T), len(self.C)
        self.pol(E["site"], "POLIGONO")
        self.pol(unary_union(E["manzanas"]), "BASE-PARAMENTO")
        self.pol(E["arroyo"], "BASE-GUARNICION")
        for l in E["lotes"]:
            self.pol(l["geom"], "BASE-LOTES")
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
        self.capa("SALIDAS", 1)  # accesos marcados por el usuario en el DXF: se rotulan en todas las laminas
        c0 = E["site"].centroid
        for d_ in (E.get("salidas") or []):
            if not isinstance(d_, dict) or d_.get("x") is None:
                continue
            x_, y_ = float(d_["x"]), float(d_["y"])
            ux, uy = x_ - c0.x, y_ - c0.y
            n_ = math.hypot(ux, uy) or 1.0
            ux, uy = ux / n_, uy / n_
            self.linea([(x_ + ux * 1.0 - uy * 2.0, y_ + uy * 1.0 + ux * 2.0), (x_ + ux * 1.0 + uy * 2.0, y_ + uy * 1.0 - ux * 2.0), (x_ + ux * 5.0, y_ + uy * 5.0)], "SALIDAS", True)
            self.texto(str(d_.get("rotulo") or "SALIDA %s" % d_.get("numero", "")), x_ + ux * 9.0, y_ + uy * 9.0, 2.2, "SALIDAS")
        self._registrar("dibujo", "planta", E["site"].bounds, i0, j0, k0)
        self._pie = True  # el norte, el croquis, la simbologia, el pie de plano y el marco se colocan al componer la lamina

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

    # ---------------------------------------------------------------- cajas de lo dibujado
    def _caja_L(self, i):
        pts = self.L[i][0]
        if not pts:
            return None
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def _caja_T(self, j):
        s, x, y, h, _capa, al, rot = self.T[j]
        return caja_texto(s, x, y, h, al, rot) if s.strip() else None

    def _caja_C(self, k):
        x, y, r, _capa = self.C[k]
        return (x - r, y - r, x + r, y + r)

    def _elementos(self, fondo=True):
        """Todo lo dibujado como lista de (caja, geometria o None, ('L' | 'T' | 'C' | 'F', indice)).
        Las lineas llevan su geometria para probar el cruce exacto; textos y circulos, solo su caja. 'F' es el dibujo original de fondo."""
        el = []
        for i, (pts, _capa, cer) in enumerate(self.L):
            b = self._caja_L(i)
            if b is None:
                continue
            q = [(p[0], p[1]) for p in pts] + ([(pts[0][0], pts[0][1])] if cer else [])
            el.append((b, LineString(q) if len(q) > 1 else None, ("L", i)))
        for j in range(len(self.T)):
            b = self._caja_T(j)
            if b is not None:
                el.append((b, None, ("T", j)))
        for k in range(len(self.C)):
            el.append((self._caja_C(k), None, ("C", k)))
        if fondo:
            for n, f in enumerate(self._fondo):
                xs, ys = [p[0] for p in f["pts"]], [p[1] for p in f["pts"]]
                el.append(((min(xs), min(ys), max(xs), max(ys)), LineString([p[:2] for p in f["pts"]]) if len(f["pts"]) > 1 else None, ("F", n)))
        return el

    @staticmethod
    def _toca(box, o):
        """True si el elemento 'o' entra en la caja (cruce exacto para lineas)."""
        if not traslape(box, o[0]):
            return False
        if o[1] is None:
            return True
        from shapely.geometry import box as caja_g
        return o[1].intersects(caja_g(box[0] + 0.05, box[1] + 0.05, box[2] - 0.05, box[3] - 0.05))

    def extension(self, fondo=True):
        """Caja que envuelve todo lo dibujado (con fondo=True, tambien el dibujo original ya recortado)."""
        return _envolvente([o[0] for o in self._elementos(fondo)])

    # ---------------------------------------------------------------- composicion de la lamina
    def _bloques(self):
        """Separa lo dibujado: la planta (se queda en su lugar, en metros reales) y los detalles sueltos fuera de ella
        (perfiles, secciones tipo), que se agrupan por cercania y se registran como bloques 'detalle' para poder acomodarlos."""
        dueno_L, dueno_T, dueno_C = set(), set(), set()
        for c in self.cajas:
            if c["tipo"] != "dibujo":
                dueno_L |= c["iL"]; dueno_T |= c["iT"]; dueno_C |= c["iC"]
        dib = [c for c in self.cajas if c["tipo"] == "dibujo"]
        sueltos = [(t, i, b) for t, n, f, d in (("L", len(self.L), self._caja_L, dueno_L), ("T", len(self.T), self._caja_T, dueno_T), ("C", len(self.C), self._caja_C, dueno_C))
                   for i in range(n) if i not in d for b in [f(i)] if b is not None]
        if not sueltos:
            return (dib[0]["box"] if dib else None), []
        if not dib:
            return _envolvente([s[2] for s in sueltos]), []
        G = crecer(dib[0]["box"], 15.0)
        planta = [s for s in sueltos if traslape(s[2], G)]
        libres = [s for s in sueltos if not traslape(s[2], G)]
        salen = [s[2] for s in planta if s[2][0] < G[0] or s[2][1] < G[1] or s[2][2] > G[2] or s[2][3] > G[3]]  # cosas de la planta que salen del predio
        # grupos por cercania (menos de 10 m entre cajas)
        pad = list(range(len(libres)))

        def raiz(a):
            while pad[a] != a:
                pad[a] = pad[pad[a]]; a = pad[a]
            return a
        cj = [crecer(s[2], 5.0) for s in libres]
        orden = sorted(range(len(libres)), key=lambda a: cj[a][0])
        for n, a in enumerate(orden):
            for b in orden[n + 1:]:
                if cj[b][0] >= cj[a][2]:
                    break
                if traslape(cj[a], cj[b], 0.0):
                    pad[raiz(a)] = raiz(b)
        grupos = {}
        for a in range(len(libres)):
            grupos.setdefault(raiz(a), []).append(libres[a])
        # un grupo de puro texto (el titulo de una seccion o de un perfil) se pega al dibujo que tiene debajo, o al mas cercano, a menos de 30 m
        cuerpos = {k: _envolvente([s[2] for s in g]) for k, g in grupos.items() if any(s[0] != "T" for s in g)}
        for k in sorted([k for k in grupos if k not in cuerpos], key=lambda k: -max(s[2][3] for s in grupos[k])):
            b = _envolvente([s[2] for s in grupos[k]])
            mejor = None
            for k2, b2 in cuerpos.items():
                dx, dy = max(b2[0] - b[2], b[0] - b2[2], 0.0), max(b2[1] - b[3], b[1] - b2[3], 0.0)
                d = math.hypot(dx, dy)
                if d <= 30.0:
                    debajo = dx == 0.0 and b2[3] <= b[1] + 1.0
                    if mejor is None or (not debajo, d) < mejor[0]:
                        mejor = ((not debajo, d), k2)
            if mejor:
                grupos[mejor[1]] += grupos.pop(k)
                cuerpos[mejor[1]] = _envolvente([cuerpos[mejor[1]], b])
        det = []
        for g in grupos.values():
            box = _envolvente([s[2] for s in g])
            if any(traslape(crecer(box, 5.0), b) for b in salen):  # pegado a algo que sale de la planta: es parte de ella
                planta += g
                continue
            det.append(dict(tipo="detalle", nombre="detalle", box=box, L=(0, 0), T=(0, 0), s=1.0,
                            iL={s[1] for s in g if s[0] == "L"}, iT={s[1] for s in g if s[0] == "T"}, iC={s[1] for s in g if s[0] == "C"}))
        det.sort(key=lambda c: (round(c["box"][0] / 20.0), -c["box"][3]))  # orden de lectura del acomodo original: por columnas, de arriba abajo
        for n, c in enumerate(det):
            c["nombre"] = "detalle %d" % (n + 1)
            t = [self.T[j][0] for j in sorted(c["iT"])]
            if t:
                c["nombre"] += " (%s)" % t[0][:28]
        return _envolvente([s[2] for s in planta] + [dib[0]["box"]]), det

    def _mover(self, c, X0, Y1, s):
        """Lleva el bloque c a que su esquina de arriba a la izquierda quede en (X0, Y1), a escala s respecto de como esta."""
        bx, by = c["box"][0], c["box"][3]
        fx, fy = (lambda x: X0 + (x - bx) * s), (lambda y: Y1 + (y - by) * s)
        for i in c["iL"]:
            pts, capa, cer = self.L[i]
            self.L[i] = ([(fx(p[0]), fy(p[1])) for p in pts], capa, cer)
        for j in c["iT"]:
            t, x, y, h, capa, al, rot = self.T[j]
            self.T[j] = (t, fx(x), fy(y), h * s, capa, al, rot)
        for k in c["iC"]:
            x, y, r, capa = self.C[k]
            self.C[k] = (fx(x), fy(y), r * s, capa)
        c["box"] = (X0, Y1 - (c["box"][3] - c["box"][1]) * s, X0 + (c["box"][2] - c["box"][0]) * s, Y1)
        c["s"] = c.get("s", 1.0) * s

    def _simbolos(self, planta):
        """[(capa, descripcion, 'L' o 'C')] de las capas con lineas o circulos dentro de la planta, en el orden en que se dibujaron."""
        reg = [c for c in self.cajas if c["tipo"] != "dibujo"]
        dL = set().union(*[c["iL"] for c in reg]) if reg else set()
        dC = set().union(*[c["iC"] for c in reg]) if reg else set()
        out, vistos = [], set()
        for i, (pts, capa, _c) in enumerate(self.L):
            if i not in dL and pts and capa not in vistos and capa not in ("PIE-DE-PLANO", "MARCO"):
                vistos.add(capa); out.append((capa, "L"))
        for k, c in enumerate(self.C):
            if k not in dC and c[3] not in vistos:
                vistos.add(c[3]); out.append((c[3], "C"))
        if self.ent:
            out.append(("00-ORIGINAL", "L"))
        res = []
        for capa, t in out:
            d = self.simb.get(capa, SIMBOLOS.get(capa, capa.split("-", 1)[-1].replace("-", " ").capitalize()))
            if d and d not in [r[1] for r in res]:
                res.append((capa, d, t))
        return res

    def _dibuja_encabezado(self, simb):
        """Croquis de localizacion, norte y simbologia, en milimetros con el origen arriba a la izquierda. Devuelve el bloque."""
        capa = "PIE-DE-PLANO"
        self.capas.setdefault(capa, 7)
        i0, j0, k0 = len(self.L), len(self.T), len(self.C)
        W = FRANJA - 2 * ORILLA
        wc, hc = 118.0, 62.0
        self.linea([(0, 0), (wc, 0), (wc, -hc), (0, -hc)], capa, True)
        self.linea([(0, -7), (wc, -7)], capa)
        self.texto("CROQUIS DE LOCALIZACION", 3, -3.5, 2.6, capa, "ML")
        ub = str(self.E["P"].get("ubicacion") or "")
        self.texto(ub if ub else "(sin dato: pegar aqui el croquis de localizacion)", wc / 2, -hc / 2 - 3.5, 2.0, capa)
        # norte: flecha media rellena a la vista, con la N arriba
        xn, yn, r = wc + (W - wc) / 2, -34.0, 17.0
        self.circ(xn, yn, r, capa)
        self.linea([(xn, yn - r), (xn - 5.5, yn - r + 6), (xn, yn + r), (xn + 5.5, yn - r + 6)], capa, True)
        self.linea([(xn, yn - r), (xn, yn + r)], capa)
        self.texto("N", xn, yn + r + 5.5, 5.0, capa)
        self.texto("NORTE", xn, yn - r - 5, 2.2, capa)
        y = -hc - SEP
        if simb:
            n2 = (len(simb) + 1) // 2
            hs = 7.0 + n2 * 5.0 + 2.0
            self.linea([(0, y), (W, y), (W, y - hs), (0, y - hs)], capa, True)
            self.linea([(0, y - 7), (W, y - 7)], capa)
            self.texto("SIMBOLOGIA", 3, y - 3.5, 2.6, capa, "ML")
            for n, (cp, d, t) in enumerate(simb):
                xs, ys = 3 + (n // n2) * W / 2, y - 7 - 3.5 - (n % n2) * 5.0
                self.capas.setdefault(cp, 9 if cp == "00-ORIGINAL" else 7)
                if t == "C":
                    self.circ(xs + 6, ys, 1.5, cp)
                else:
                    self.linea([(xs, ys), (xs + 12, ys)], cp)
                self.texto(d, xs + 15, ys, 2.0, capa, "ML")
            y -= hs
        return self._registrar("lamina", "croquis, norte y simbologia", (0, y, W, 0), i0, j0, k0)

    ALTO_PIE = 150.0

    def _dibuja_pie(self):
        """Pie de plano (cuadro de referencia) de 174 x 150 mm, con el origen arriba a la izquierda. Los campos de firma quedan en blanco."""
        E, capa = self.E, "PIE-DE-PLANO"
        P = E["P"]
        self.capas.setdefault(capa, 7)
        i0, j0, k0 = len(self.L), len(self.T), len(self.C)
        W = FRANJA - 2 * ORILLA
        u = self.escala / 1000.0  # metros de dibujo por milimetro de papel
        y = [0.0]

        def fila(h, celdas):
            """celdas: [(ancho, rotulo, valor, altura del valor)]"""
            x = 0.0
            self.linea([(0, y[0]), (W, y[0]), (W, y[0] - h), (0, y[0] - h)], capa, True)
            for n, (w, rot_, val, hv) in enumerate(celdas):
                if n:
                    self.linea([(x, y[0]), (x, y[0] - h)], capa)
                if rot_:
                    self.texto(rot_, x + 2, y[0] - 2.6, 2.0, capa, "ML")
                if val:
                    self.texto(val, x + 2, y[0] - (h + 4.2) / 2 if rot_ else y[0] - h / 2, hv, capa, "ML")
                x += w
            y[0] -= h
        hoy = __import__("datetime").date.today()
        fecha = str(P.get("fecha") or "%02d/%02d/%04d" % (hoy.day, hoy.month, hoy.year))
        esc = "1:%s" % format(self.escala, ",d")
        fila(7, [(W, "", "Coordenadas del DXF de origen, en metros. Anteproyecto para revision; no sustituye el proyecto ejecutivo firmado.", 2.0)])
        fila(26, [(W, "SELLOS DE AUTORIZACION:", "", 2.0)])
        fila(14, [(W * 0.62, "DIRECTOR RESPONSABLE EN PROYECTO DE URBANIZACION / REGISTRO:", "", 2.0), (W * 0.38, "FIRMA:", "", 2.0)])
        fila(14, [(W * 0.62, "DIRECTOR RESPONSABLE EN OBRA DE URBANIZACION / REGISTRO:", "", 2.0), (W * 0.38, "FIRMA:", "", 2.0)])
        fila(9, [(W / 3, "PROYECTO:", "", 2.0), (W / 3, "DIBUJO:", "", 2.0), (W / 3, "REVISO:", "", 2.0)])
        fila(10, [(W, "PROPIETARIO:", str(P.get("propietario") or ""), 2.6)])
        fila(10, [(W, "UBICACION:", str(P.get("ubicacion") or ""), 2.6)])
        fila(15, [(W, "FRACCIONAMIENTO:", str(P["proyecto"]), 5.0)])
        tit = self.titulo
        if len(tit) * 3.0 * ANCHO_CAR > W - 6:  # titulo largo: en dos renglones
            k = tit.rfind(" ", 0, len(tit) // 2 + 8)
            fila(17, [(W, "CONTENIDO:", "", 3.0)])
            self.texto(tit[:k], 2, y[0] + 17 - 7.5, 3.0, capa, "ML"); self.texto(tit[k + 1:], 2, y[0] + 17 - 12.8, 3.0, capa, "ML")
        else:
            fila(17, [(W, "CONTENIDO:", tit, 3.0)])
        # acotaciones y escala grafica
        seg = max([m for m in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500) if 4 * m / u <= 96.0] or [1])  # cuatro tramos redondos que quepan en su celda
        det = ""
        if self.escala_detalle and self.escala_detalle != self.escala:
            det = "PERFILES Y DETALLES: 1:%s" % format(self.escala_detalle, ",d")
        fila(15, [(W * 0.30, "ACOTACIONES:", "EN METROS", 2.6), (W * 0.70, "ESCALA GRAFICA:" + ("          " + det if det else ""), "", 2.0)])
        xe, ye, ls = W * 0.30 + 8, y[0] + 15 - 9.5, seg / u
        for n in range(4):
            a = 1.6 if n % 2 == 0 else 0.8
            self.linea([(xe + ls * n, ye), (xe + ls * (n + 1), ye), (xe + ls * (n + 1), ye + a), (xe + ls * n, ye + a)], capa, True)
        for n in range(5):
            self.texto("%d%s" % (seg * n, " m" if n == 4 else ""), xe + ls * n, ye - 2.4, 2.0, capa, "MC")
        fila(13, [(W * 0.22, "CLAVE:", self.clave, 3.6), (W * 0.22, "ESCALA:", esc, 3.2), (W * 0.24, "FECHA:", fecha, 2.8),
                  (W * 0.32, "LAMINA:", "%d DE %d" % self.lamina, 3.6)])
        return self._registrar("pie", "pie de plano", (0, y[0], W, 0), i0, j0, k0)

    def _recorta_fondo(self, v):
        """Dibujo original recortado a la ventana v de la planta: asi sale de fondo, tenue, sin pasar por debajo de cuadros ni del pie."""
        from shapely.geometry import box as caja_g
        self._fondo = []
        if not self.ent:
            return
        win = caja_g(*v)
        for e in self.ent:
            pts = [tuple(p) for p in e["pts"]]
            if len(pts) < 2:
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            if min(xs) >= v[0] and min(ys) >= v[1] and max(xs) <= v[2] and max(ys) <= v[3]:
                self._fondo.append(dict(pts=pts, cerrada=bool(e["cerrada"]), z=e["z"], zvar=e["zvar"]))
                continue
            g = LineString([p[:2] for p in pts] + ([pts[0][:2]] if e["cerrada"] else [])).intersection(win)
            for q in ([g] if g.geom_type == "LineString" else list(getattr(g, "geoms", []))):
                if q.geom_type == "LineString" and q.length > 1e-6:
                    self._fondo.append(dict(pts=[(x, y, e["z"]) for x, y in q.coords], cerrada=False, z=e["z"], zvar=0.0))  # el tramo recortado conserva la elevacion media

    def _elige(self, planta, mov, h_fijo, hp, hd):
        """Formato de hoja, escala de la planta y escala de los detalles. Se prueban las hojas normalizadas con cada escala de detalle y, en cada una,
        la mayor escala de planta en la que todo cabe. Gana la combinacion que deja mas grande el texto mas chico impreso (hasta TEXTO_MIN: mas
        alla ya no cuenta); en empate, la hoja mas chica y luego la planta a mayor escala. hp, hd: altura (m) del texto mas chico de planta y de detalles.
        Devuelve (formato, escala, escala de detalle, posicion de la planta, posiciones de los bloques)."""
        pw_m, ph_m = planta[2] - planta[0], planta[3] - planta[1]
        dets = ESCALAS_DETALLE if hd else [None]
        mejor = None
        for nf, (Wh, Hh) in enumerate(list(FORMATOS) + [(2100.0 + 300.0 * n, 900.0) for n in range(8)]):
            if nf >= len(FORMATOS) and mejor:
                break  # el rollo solo se alarga si no cupo en ninguna hoja normalizada
            W, H = Wh - 3 * MARGEN_LAMINA, Hh - 2 * MARGEN_LAMINA
            for dd in dets:
                k = 1000.0 / dd if dd else 1.0
                bl = [((c["box"][2] - c["box"][0]) * (k if c["tipo"] == "detalle" else 1.0), (c["box"][3] - c["box"][1]) * (k if c["tipo"] == "detalle" else 1.0)) for c in mov]
                for esc in ESCALAS + (ESCALAS_EXTRA if nf >= len(FORMATOS) - 1 else []):
                    u = esc / 1000.0
                    r = next((r for r in (_acomodar(W, H, pw_m / u, ph_m / u, h_fijo, self.ALTO_PIE, bl, modo) for modo in ("col", "fila")) if r), None)
                    if not r:
                        continue
                    chico = min(([hp * 1000.0 / esc] if hp else []) + ([hd * 1000.0 / dd] if hd else []) + [TEXTO_MIN])
                    nota = (-round(min(chico + 1e-6, TEXTO_MIN * TOL_TEXTO), 3), Wh * Hh, esc, -(dd or 0))
                    if mejor is None or nota < mejor[0]:
                        mejor = (nota, ((Wh, Hh), esc, dd, r[0], r[1]))
                    break  # en esta hoja y con esta escala de detalle, escalas mas chicas de planta ya no mejoran
        return mejor[1] if mejor else None

    def componer(self):
        """Arma la lamina: elige formato y escala, deja la planta a la izquierda, lleva cuadros, notas y detalles a su lugar (columna derecha,
        o junto a la planta lo que no cabe ahi), pone croquis, norte, simbologia y pie de plano, recorta el fondo y cierra con el marco.
        Se llama sola al guardar; solo actua una vez."""
        if self._compuesto:
            return
        self._compuesto = True
        if not (self.L or self.T or self.C):
            return
        planta, det = self._bloques()
        if planta is None:
            return
        self.cajas += det
        mov = [c for c in self.cajas if c["tipo"] in ("tabla", "notas", "detalle")]
        hd = [self.T[j][3] for c in det for j in c["iT"] if self.T[j][0].strip()]
        dueno_T = set().union(*[c["iT"] for c in self.cajas if c["tipo"] != "dibujo"])
        hp = [self.T[j][3] for j in range(len(self.T)) if j not in dueno_T and self.T[j][0].strip()]
        simb = self._simbolos(planta) if self._pie else []
        enc = self._dibuja_encabezado(simb) if self._pie else None
        h_fijo = (enc["box"][3] - enc["box"][1] + SEP) if enc else 0.0
        sel = self._elige(planta, mov, h_fijo, min(hp) if hp else None, min(hd) if hd else None)
        if not sel:  # no deberia pasar: la hoja se alarga hasta 4.2 m
            raise ValueError("%s: el plano no cabe en ningun formato de hoja" % self.clave)
        (Wh, Hh), esc, self.escala_detalle, (px, py), pos = sel
        self.formato, self.escala = (Wh, Hh), esc
        u = esc / 1000.0
        W, H = Wh - 3 * MARGEN_LAMINA, Hh - 2 * MARGEN_LAMINA
        Xf, Yf = planta[0] - px * u, planta[3] + py * u  # esquina de arriba a la izquierda del marco, en metros de dibujo
        for n, c in enumerate(mov):
            self._mover(c, Xf + pos[n][0] * u, Yf - pos[n][1] * u, esc / float(self.escala_detalle) if c["tipo"] == "detalle" else u)
        A = W - FRANJA
        if enc:
            self._mover(enc, Xf + (A + ORILLA) * u, Yf - ORILLA * u, u)
            pie = self._dibuja_pie()
            self._mover(pie, Xf + (A + ORILLA) * u, Yf - (H - ORILLA - self.ALTO_PIE) * u, u)
            self.linea([(Xf + A * u, Yf), (Xf + A * u, Yf - H * u)], "PIE-DE-PLANO")
        v = crecer(planta, (ORILLA_PLANTA - 0.5) * u)
        for c in self.cajas:
            if c["tipo"] == "dibujo":
                c["box"] = v
        self._recorta_fondo(v)
        # textos: lo que queda apenas abajo del minimo se sube al minimo; lo que queda mas chico se avisa
        chicos = []
        for j, (t, x, y, h, capa, al, rot) in enumerate(self.T):
            mm = h / u
            if not t.strip() or mm >= TEXTO_MIN - 1e-6:
                continue
            if mm >= TEXTO_MIN * TOL_TEXTO - 1e-6:
                self.T[j] = (t, x, y, TEXTO_MIN * u, capa, al, rot)
            else:
                chicos.append(mm)
        if chicos:
            self.avisos.append("%s: %d textos quedan de menos de %.1f mm impresos (el mas chico, %.1f mm) a escala 1:%d" % (self.clave, len(chicos), TEXTO_MIN, min(chicos), esc))
        self.marco = (Xf, Yf - H * u, Xf + W * u, Yf)
        self.hoja = (Xf - 2 * MARGEN_LAMINA * u, Yf - (H + MARGEN_LAMINA) * u, Xf + (W + MARGEN_LAMINA) * u, Yf + MARGEN_LAMINA * u)
        i0, j0, k0 = len(self.L), len(self.T), len(self.C)
        self.capas.setdefault("MARCO", 7)
        self.linea([(self.marco[0], self.marco[1]), (self.marco[2], self.marco[1]), (self.marco[2], self.marco[3]), (self.marco[0], self.marco[3])], "MARCO", True)
        self._registrar("marco", "marco", self.marco, i0, j0, k0)

    def texto_minimo(self):
        """Altura en milimetros de papel del texto mas chico de la lamina ya compuesta."""
        self.componer()
        hs = [t[3] for t in self.T if t[0].strip()]
        return min(hs) * 1000.0 / self.escala if hs and self.escala else 0.0

    def traslapes(self, fondo=True):
        """Comprobacion de la lamina ya compuesta: lista de textos, uno por cada encimado entre bloques (planta, cuadros, notas, detalles,
        croquis y simbologia, pie) o de un bloque con cualquier linea, texto o circulo ajeno; tambien avisa si algo se sale del marco o de la hoja
        y si el fondo se sale de la ventana de la planta. Lista vacia = lamina limpia. fondo=True cuenta ademas el dibujo original."""
        self.componer()
        mal = []
        rev = [c for c in self.cajas if c["tipo"] in ("tabla", "notas", "detalle", "lamina", "pie")]
        blo = rev + [c for c in self.cajas if c["tipo"] == "dibujo"]
        for i, a in enumerate(blo):
            for b in blo[i + 1:]:
                if traslape(a["box"], b["box"]):
                    mal.append("%s: '%s' se encima con '%s'" % (self.clave, a["nombre"], b["nombre"]))
        el = self._elementos(fondo)
        dueno = {}
        for n, c in enumerate(self.cajas):
            if c["tipo"] != "dibujo":
                for t, s in (("L", c["iL"]), ("T", c["iT"]), ("C", c["iC"])):
                    for i in s:
                        dueno[(t, i)] = n
        for n, a in enumerate(self.cajas):
            if a["tipo"] not in ("tabla", "notas", "detalle", "lamina", "pie"):
                continue
            k = 0
            for o in el:
                d = dueno.get(o[2])
                if d is not None:
                    continue  # propio, o de otro bloque (eso ya se conto como caja contra caja), o el marco
                if self._toca(a["box"], o):
                    k += 1  # algo de la planta, o del fondo, metido en el bloque
            if k:
                mal.append("%s: '%s' tiene %d elementos ajenos encima" % (self.clave, a["nombre"], k))
        if self.marco:
            ex = _envolvente([o[0] for o in el])
            m = self.marco
            if ex[0] < m[0] - 1e-6 or ex[1] < m[1] - 1e-6 or ex[2] > m[2] + 1e-6 or ex[3] > m[3] + 1e-6:
                mal.append("%s: hay contenido fuera del marco" % self.clave)
            v = [c["box"] for c in self.cajas if c["tipo"] == "dibujo"]
            if v and any(o[2][0] == "F" and (o[0][0] < v[0][0] - 1e-6 or o[0][1] < v[0][1] - 1e-6 or o[0][2] > v[0][2] + 1e-6 or o[0][3] > v[0][3] + 1e-6) for o in el):
                mal.append("%s: el dibujo original de fondo se sale de la ventana de la planta" % self.clave)
        return mal

    # ---------------------------------------------------------------- salida
    def guardar(self, base):
        """Escribe base.dxf, base.png y base.pdf. Con un Juego abierto solo apunta la lamina: el juego la emite al final, ya numerada."""
        if Plano.juego is not None:
            Plano.juego.agregar(self, base)
            return
        self.emitir(base)

    def _limpio(self):
        """Lineas y textos sin basura: fuera lineas de menos de dos puntos o de longitud cero, vertices repetidos seguidos, textos vacios
        y geometria duplicada (misma polilinea dibujada dos veces, aunque sea en otra capa: se queda la ultima, la de la especialidad)."""
        L, vistos = [], {}
        for n, (pts, capa, cer) in enumerate(self.L):
            q = []
            for p in pts:
                p2 = (round(float(p[0]), 4), round(float(p[1]), 4))
                if not q or p2 != q[-1]:
                    q.append(p2)
            if cer and len(q) > 1 and q[0] == q[-1]:
                q.pop()
            if len(q) < 2:
                continue
            a = tuple(q)
            if cer:  # la misma poligonal cerrada puede venir empezando en otro vertice o en sentido contrario
                k = min(range(len(q)), key=lambda i: q[i])
                r1 = tuple(q[k:] + q[:k]); qi = q[::-1]; k2 = min(range(len(qi)), key=lambda i: qi[i]); r2 = tuple(qi[k2:] + qi[:k2])
                llave = (True, min(r1, r2))
            else:
                llave = (False, min(a, a[::-1]))
            if llave in vistos:
                L[vistos[llave]] = None
            vistos[llave] = len(L)
            L.append((q, capa, cer))
        T, vt = [], set()
        for t in self.T:
            llave = (t[0], round(t[1], 3), round(t[2], 3), round(t[3], 3), t[5], round(t[6], 2))
            if t[0].strip() and llave not in vt:
                vt.add(llave); T.append(t)
        C, vc = [], set()
        for c in self.C:
            llave = (round(c[0], 3), round(c[1], 3), round(c[2], 3))
            if c[2] > 1e-6 and llave not in vc:
                vc.add(llave); C.append(c)
        return [l for l in L if l is not None], T, C

    def emitir(self, base):
        import ezdxf
        from ezdxf.enums import TextEntityAlignment as A
        self.componer()
        for t in self.traslapes() + self.avisos:
            print("AVISO de composicion -", t, file=sys.stderr)
        L, T, C = self._limpio()
        al = {"MC": A.MIDDLE_CENTER, "ML": A.MIDDLE_LEFT, "MR": A.MIDDLE_RIGHT}
        doc = ezdxf.new("R2010", setup=["linetypes"])  # solo los tipos de linea: un unico estilo de texto, sin estilos de relleno
        doc.units = 6  # metros
        u = (self.escala or 1000) / 1000.0
        doc.header["$MEASUREMENT"] = 1; doc.header["$LUNITS"] = 2; doc.header["$LUPREC"] = 2; doc.header["$AUNITS"] = 0
        doc.header["$LTSCALE"] = 4.0 * u; doc.header["$PSLTSCALE"] = 0; doc.header["$LWDISPLAY"] = 1
        doc.header["$TEXTSTYLE"] = ESTILO_TEXTO
        est = doc.styles.add(ESTILO_TEXTO, font=FUENTE_DXF)
        est.dxf.width = FACTOR_ANCHO
        msp = doc.modelspace()
        usadas = [c for c in dict.fromkeys([l[1] for l in L] + [t[4] for t in T] + [c[3] for c in C])]

        def nom(capa):
            return ALIAS_CAPA.get(capa, capa)
        for k in usadas:
            doc.layers.add(nom(k), color=self.capas.get(k, 7), linetype=tipo_linea(k), lineweight=grosor_linea(k))
        if self._fondo:  # dibujo original de fondo, tenue y recortado a la ventana de la planta, en un bloque
            if "00-ORIGINAL" not in doc.layers:
                doc.layers.add("00-ORIGINAL", color=9, lineweight=grosor_linea("00-ORIGINAL"))
            blk = doc.blocks.new("ORIGINAL")
            for e in self._fondo:
                if e["zvar"] < 1e-9:
                    blk.add_lwpolyline([q[:2] for q in e["pts"]], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL", "elevation": e["z"]})
                else:
                    blk.add_polyline3d(e["pts"], close=e["cerrada"], dxfattribs={"layer": "00-ORIGINAL"})
            msp.add_blockref("ORIGINAL", (0, 0), dxfattribs={"layer": "00-ORIGINAL"})  # se dibuja primero: queda detras de todo
        for pts, capa, cer in L:
            msp.add_lwpolyline(pts, close=cer, dxfattribs={"layer": nom(capa)})
        for x, y, r, capa in C:
            msp.add_circle((x, y), r, dxfattribs={"layer": nom(capa)})
        for s, x, y, h, capa, a_, rot in T:
            msp.add_text(s, height=h, dxfattribs={"layer": nom(capa), "rotation": rot, "style": ESTILO_TEXTO, "width": FACTOR_ANCHO}).set_placement((x, y), align=al[a_])
        if self.hoja:
            hj = self.hoja
            doc.layers.add("LAM-HOJA", color=9, lineweight=13)
            msp.add_lwpolyline([(hj[0], hj[1]), (hj[2], hj[1]), (hj[2], hj[3]), (hj[0], hj[3])], close=True, dxfattribs={"layer": "LAM-HOJA"})  # orilla de la hoja (linea de corte)
            doc.header["$EXTMIN"] = (hj[0], hj[1], 0.0); doc.header["$EXTMAX"] = (hj[2], hj[3], 0.0)
            doc.header["$LIMMIN"] = (hj[0], hj[1]); doc.header["$LIMMAX"] = (hj[2], hj[3])
            cx, cy, hh = (hj[0] + hj[2]) / 2, (hj[1] + hj[3]) / 2, hj[3] - hj[1]
            doc.set_modelspace_vport(hh * 1.05, center=(cx, cy))
            # presentacion en espacio papel: la hoja en milimetros con una ventana a la escala del plano, lista para imprimir
            lay = doc.layouts.get("Layout1")
            doc.layouts.rename("Layout1", self.clave)
            Wh, Hh = self.formato
            lay.page_setup(size=(Wh, Hh), margins=(0, 0, 0, 0), units="mm")
            lay.add_viewport(center=(Wh / 2, Hh / 2), size=(Wh, Hh), view_center_point=(cx, cy), view_height=hh)
        doc.saveas(base + ".dxf")
        self.png(base + ".png")

    def png(self, ruta):
        """La lamina en PNG y, con el mismo nombre, en PDF vectorial al tamano real de la hoja (imprime a escala)."""
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import LineCollection
        from matplotlib import font_manager
        self.componer()
        L, T, C = self._limpio()
        if self.hoja:
            x0, y0, x1, y1 = self.hoja
            u = self.escala / 1000.0
        else:  # sin componer (plano vacio de pruebas): hoja a la medida
            x0, y0, x1, y1 = crecer(_envolvente([o[0] for o in self._elementos()]), 5.0)
            u = (x1 - x0) / 880.0
        w_mm, h_mm = (x1 - x0) / u, (y1 - y0) / u
        fig = plt.figure(figsize=(w_mm / 25.4, h_mm / 25.4))
        ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
        pt = 72.0 / 25.4  # puntos por milimetro
        if self._fondo:  # dibujo original: tenue y detras de todo
            segs = [np.array([p[:2] for p in f["pts"]] + ([f["pts"][0][:2]] if f["cerrada"] else [])) for f in self._fondo]
            ax.add_collection(LineCollection(segs, colors="#c9c9c9", linewidths=0.12 * pt, zorder=0))
        por = {}
        for pts, capa, cer in L:
            por.setdefault(capa, []).append(np.array(list(pts) + ([pts[0]] if cer else [])))
        for capa, segs in por.items():
            c = "#c9c9c9" if capa == "00-ORIGINAL" else ACI_RGB.get(self.capas.get(capa, 7), "#444444")
            base_ = capa.startswith("BASE")
            ax.add_collection(LineCollection(segs, colors=c, linewidths=max(grosor_linea(capa) / 100.0, 0.13) * pt, zorder=1 if base_ else 3,
                                             linestyles=[(0, (14, 3, 3, 3))] if tipo_linea(capa) == "CENTER" else "solid"))
        for x, y, r, capa in C:
            ax.add_patch(plt.Circle((x, y), r, fill=False, ec=ACI_RGB.get(self.capas.get(capa, 7), "#444444"), lw=0.3 * pt, zorder=4))
        # fuente angosta con altura de mayuscula igual a la altura del texto, como en el DXF; si no hay, la de matplotlib reducida para que no se salga de sus celdas
        fam, k_alt = "DejaVu Sans", 0.62 / 0.743 / 0.729
        for f_, cap in (("Liberation Sans Narrow", 0.688), ("Arial Narrow", 0.716)):
            try:
                font_manager.findfont(f_, fallback_to_default=False)
                fam, k_alt = f_, 1.0 / cap
                break
            except Exception:
                pass
        for s, x, y, hh, capa, a_, rot in T:
            fs = hh / u * pt * k_alt
            ax.text(x, y, s, fontsize=fs, family=fam, ha={"MC": "center", "ML": "left", "MR": "right"}[a_], va="center_baseline", rotation=rot, rotation_mode="anchor",
                    color=ACI_RGB.get(self.capas.get(capa, 7), "#222222") if not capa.startswith("BASE") else "#888888", zorder=5)
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
        ax.set_aspect("equal"); ax.axis("off")
        fig.savefig(ruta, dpi=100, facecolor="white")
        fig.savefig(ruta[:-4] + ".pdf", facecolor="white")
        if Plano.juego is not None and Plano.juego.pdf is not None:
            Plano.juego.pdf.savefig(fig, facecolor="white")
        plt.close(fig)


class Juego:
    """Juego de planos: junta las laminas conforme se guardan y al final las emite en orden, numeradas "n de N", con el indice de planos
    en la primera, un PDF unico con todas (PROYECTO_planos.pdf) y el indice en texto (PROYECTO_indice_planos.csv)."""

    def __init__(self, base):
        self.base, self.planos, self.pdf = base, [], None
        Plano.juego = self

    def agregar(self, pl, base):
        self.planos.append((pl, base))

    def emitir(self):
        Plano.juego = None
        orden = {k: n for n, k in enumerate(ORDEN_JUEGO)}
        self.planos = [p for _n, p in sorted(enumerate(self.planos), key=lambda t: (orden.get(t[1][0].clave, len(orden)), t[0]))]
        N = len(self.planos)
        if not N:
            return []
        for n, (pl, _b) in enumerate(self.planos):
            pl.lamina = (n + 1, N)
        for pl, _b in self.planos[1:]:
            pl.componer()
        p1 = self.planos[0][0]
        anchos = [10, 22, 96, 20, 26]

        def filas():
            f = [["INDICE DE PLANOS"], ["No.", "CLAVE", "CONTENIDO", "ESCALA", "HOJA (cm)"]]
            for n, (pl, _b) in enumerate(self.planos):
                f.append(["%d" % (n + 1), pl.clave, pl.titulo if len(pl.titulo) <= 62 else pl.titulo[:60] + "...", "1:%s" % format(pl.escala, ",d") if pl.escala else "",
                          "%d x %d" % (pl.formato[0] / 10, pl.formato[1] / 10) if pl.formato else ""])
            return f
        # la primera lamina lleva el indice; su propia escala se sabe hasta componerla, asi que se compone una copia de prueba con el cuadro del mismo tamano
        import copy
        prueba = copy.copy(p1)
        prueba.L, prueba.T, prueba.C, prueba.cajas, prueba.capas, prueba.avisos = list(p1.L), list(p1.T), list(p1.C), [dict(c) for c in p1.cajas], dict(p1.capas), []
        prueba.capa("CUADRO", 7)
        prueba.tabla(0.0, -1e6, filas(), anchos, "CUADRO", hf=5.0, ht=2.0)
        prueba.componer()
        p1.escala, p1.formato = prueba.escala, prueba.formato
        p1.capa("CUADRO", 7)
        p1.tabla(0.0, -1e6, filas(), anchos, "CUADRO", hf=5.0, ht=2.0)
        p1.escala = p1.formato = None
        p1.componer()
        try:
            from matplotlib.backends.backend_pdf import PdfPages
            self.pdf = PdfPages(self.base + "_planos.pdf")
        except Exception:
            self.pdf = None
        Plano.juego = self  # para que cada lamina se agregue tambien al PDF unico
        try:
            for pl, b in self.planos:
                pl.emitir(b)
        finally:
            Plano.juego = None
            if self.pdf is not None:
                self.pdf.close()
        with open(self.base + "_indice_planos.csv", "w", encoding="utf-8") as fh:
            fh.write("lamina,clave,contenido,escala,hoja_cm,texto_minimo_mm,archivo\n")
            for n, (pl, b) in enumerate(self.planos):
                fh.write('%d de %d,%s,"%s",1:%d,%d x %d,%.2f,%s\n' % (n + 1, N, pl.clave, pl.titulo, pl.escala, pl.formato[0] / 10, pl.formato[1] / 10, pl.texto_minimo(), os.path.basename(b)))
        return self.planos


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


def eje_partido(E, v):
    """Eje del tramo como lista de trozos: se interrumpe donde la planta base rotula el nombre de la calle sobre el eje (a 35 % del tramo mas
    largo de cada calle), para que la linea del eje no pase por encima del nombre."""
    g = v["geom"]
    vistos = set()
    for w in sorted(E["vias"], key=lambda w: -w["long"]):  # mismo orden con que Plano.base elige el tramo que lleva el nombre
        if w.get("calle") and w["calle"] not in vistos:
            vistos.add(w["calle"])
            if w is v:
                m = caja_texto(v["calle"], 0, 0, 2.0, "ML")[2] / 2 + 1.5
                a_, b_ = 0.35 * g.length - m, 0.35 * g.length + m
                return [list(substring(g, 0, a_).coords)] * (a_ > 0.5) + [list(substring(g, b_, g.length).coords)] * (b_ < g.length - 0.5)
    return [list(g.coords)]


def cadenamientos(pl, E, h=2.4, capa="VIAL-CADENAMIENTO"):
    """Eje de cada vialidad con su linea de estacion y su cadenamiento a cada 20 m, continuo por calle."""
    pl.capa(capa, 30); pl.capa("VIAL-EJE-BASE", 1)
    grado = {}
    for v in E["vias"]:
        for j in (0, -1):
            grado[nk(v["geom"].coords[j])] = grado.get(nk(v["geom"].coords[j]), 0) + 1
    rmax = max([v["R"] for v in E["vias"]] or [0.0])
    for v in E["vias"]:
        g = v["geom"]
        if g.length < 5 or "cad0" not in v:
            continue
        cruce = [grado[nk(g.coords[j])] >= 3 for j in (0, -1)]
        for tr_ in eje_partido(E, v):
            pl.linea(tr_, "VIAL-EJE-BASE")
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
            if (cruce[0] and s_ < rmax / 2 + 9.0) or (cruce[1] and s_ > g.length - rmax / 2 - 9.0):
                continue  # junto a un cruce queda la raya de estacion sin rotulo: ahi se encimarian los cadenamientos de las dos calles
            pl.texto("%d+%03d" % (int(cad) // 1000, int(cad) % 1000), p.x + n[0] * (hw + 4.5), p.y + n[1] * (hw + 4.5), h, capa, rot=rn)


def _cita_cesion(E):
    """Texto corto con la norma que fija la cesion (estado y articulo), si la lotificacion la guardo."""
    n = E.get("norma") or {}
    c = n.get("cesion") or {}
    if not n:
        return ""
    t = "; norma de %s" % n.get("estado", "")
    if c.get("articulo"):
        t += ", art. %s" % c["articulo"]
    if c.get("pct_norma") and c.get("base") and c.get("base") != "bruta":
        t += ": %s %% del area %s" % (format(c["pct_norma"], "g"), str(c["base"]).replace("_", " "))
    return t


def cad_de(v, s_):
    return v["cad0"] + (v["long"] - s_ if v["cad_inv"] else s_)


def red(E, Q):
    nombrar(E)
    if Q.get("nombres") or Q.get("nombre_avenida"):  # nombres elegidos por el usuario, en el orden CALLE 1, CALLE 2, ...
        mapa = {}
        for v in E["vias"]:
            c = v["calle"]
            if Q.get("nombres") and c.startswith("CALLE ") and c not in mapa:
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
def _eje_lote(g, via=None):
    """Centro, direccion unitaria del fondo hacia el frente, fondo y ancho del rectangulo minimo que envuelve al lote.
    El frente es el extremo mas cercano al eje de su calle; sin calle, se toma el lado largo."""
    r = list(g.minimum_rotated_rectangle.exterior.coords)
    if len(r) < 4:
        c = g.representative_point()
        return (c.x, c.y), (0.0, 1.0), 0.0, 0.0
    c = ((r[0][0] + r[2][0]) / 2, (r[0][1] + r[2][1]) / 2)
    ejes = []
    for p, q in ((r[0], r[1]), (r[1], r[2])):
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        ejes.append(((q[0] - p[0]) / max(d, 1e-9), (q[1] - p[1]) / max(d, 1e-9), d))
    (ax, ay, la), (bx, by, lb) = ejes
    if via is not None:
        def dif(ux, uy, ln):
            return via.distance(Point(c[0] - ux * ln * 0.4, c[1] - uy * ln * 0.4)) - via.distance(Point(c[0] + ux * ln * 0.4, c[1] + uy * ln * 0.4))
        da, db = dif(ax, ay, la), dif(bx, by, lb)
        if abs(db) > abs(da):
            ax, ay, la, lb, da = bx, by, lb, la, db
        if da < 0:
            ax, ay = -ax, -ay
    elif lb > la:
        ax, ay, la, lb = bx, by, lb, la
    return c, (ax, ay), la, lb


def _giro(ux, uy):
    """Angulo de lectura (entre -90 y 90 grados) de un texto escrito a lo largo de la direccion (ux, uy)."""
    r = math.degrees(math.atan2(uy, ux))
    return r - 180 if r > 90 else (r + 180 if r <= -90 else r)


def _rotular_lote(pl, l, vias, hn=1.6, ha=1.5):
    """Numero y superficie del lote dentro de su lindero, sin encimarse: el numero hacia el frente y la superficie escrita a lo largo del fondo.
    Devuelve los rectangulos ocupados y True si cupieron completos dentro del lote."""
    g = l["geom"]
    num, sup = l["num"].split("-")[1][1:], "%.2f" % l["area"]
    via = None
    try:
        via = vias[l["via"]]["geom"]
    except Exception:
        pass
    c, (ux, uy), D, W = _eje_lote(g, via)
    ra, rp = _giro(ux, uy), _giro(-uy, ux)
    den = g.buffer(0.10)
    pt = lambda k: (c[0] + ux * D * k, c[1] + uy * D * k)
    ops = [(pt(0.26), 0.0, pt(-0.10), ra), (pt(0.30), ra, pt(-0.10), ra), (pt(0.22), 0.0, pt(-0.16), ra), (pt(0.18), rp, pt(-0.18), rp), (pt(0.20), 0.0, pt(-0.20), rp),
           (pt(0.20), 0.0, pt(-0.20), 0.0)]
    for (pn, rn, pa_, ra_) in ops:
        r1, r2 = rect_texto(num, pn[0], pn[1], hn, "MC", rn, 0.15), rect_texto(sup, pa_[0], pa_[1], ha, "MC", ra_, 0.15)
        if den.contains(r1) and den.contains(r2) and not r1.intersects(r2):
            pl.texto(num, pn[0], pn[1], hn, "LOT-NUMERO", rot=rn); pl.texto(sup, pa_[0], pa_[1], ha, "LOT-AREA", rot=ra_)
            return [r1, r2], True
    # lote irregular (el centro de su rectangulo cae fuera, o tiene forma de L): se busca lugar dentro del lindero, primero al numero y luego a la superficie
    x, y, rn, ok1 = _lugar_libre(g, num, hn, [], paso=1.0, giros=(0.0, ra, rp), holgura=0.15)
    r1 = rect_texto(num, x, y, hn, "MC", rn, 0.15)
    pl.texto(num, x, y, hn, "LOT-NUMERO", rot=rn)
    x, y, ra_, ok2 = _lugar_libre(g, sup, ha, [r1], paso=1.0, giros=(ra, rp, 0.0), holgura=0.15)
    pl.texto(sup, x, y, ha, "LOT-AREA", rot=ra_)
    return [r1, rect_texto(sup, x, y, ha, "MC", ra_, 0.15)], ok1 and ok2


def _lugar_libre(g, s, h, ocupados, paso=2.0, giros=(0.0,), holgura=0.5):
    """Punto y giro dentro de g donde el texto s de altura h cabe sin encimarse con los rectangulos ocupados; el mas cercano al centro.
    Devuelve (x, y, giro, limpio); si no hay lugar limpio, el que menos se encima."""
    from shapely.strtree import STRtree
    arbol = STRtree(ocupados) if ocupados else None
    c = g.centroid
    mnx, mny, mxx, mxy = g.bounds
    pts = [(x, y) for x in np.arange(mnx, mxx + paso, paso) for y in np.arange(mny, mxy + paso, paso)]
    pts.sort(key=lambda p: (p[0] - c.x) ** 2 + (p[1] - c.y) ** 2)
    mejor = None
    for x, y in pts[:4000]:
        for rot in giros:
            r = rect_texto(s, x, y, h, "MC", rot, holgura)
            if not g.contains(r):
                continue
            enc = sum(r.intersection(ocupados[int(i)]).area for i in arbol.query(r)) if arbol is not None else 0.0
            if enc <= 1e-9:
                return x, y, rot, True
            if mejor is None or enc < mejor[0]:
                mejor = (enc, x, y, rot)
    if mejor:
        return mejor[1], mejor[2], mejor[3], False
    p = g.representative_point()
    return p.x, p.y, giros[0], False


def _rotular_area(pl, g, clave, capa, ocupados, hc=2.2, hs=1.8, con_sup=True):
    """Clave y superficie de un area (cesion, comercial, infraestructura) dentro de su poligono; si no cabe en horizontal se escribe a lo largo
    del poligono; si no cabe con superficie, solo la clave. Devuelve 2 si puso clave y superficie, 1 si solo la clave y 0 si no cupo nada."""
    c, (ux, uy), _D, _W = _eje_lote(g)
    giros = (0.0, _giro(ux, uy))
    sup = "%s m2" % format(g.area, ",.2f")
    if con_sup:
        ancho = clave + " = " + sup  # en un renglon: se busca lugar para el renglon completo
        x, y, rot, ok = _lugar_libre(g, ancho, hs, ocupados, paso=1.5, giros=giros)
        if ok:
            pl.texto(ancho, x, y, hs, capa, rot=rot)
            ocupados.append(rect_texto(ancho, x, y, hs, "MC", rot, 0.3))
            return 2
    x, y, rot, ok = _lugar_libre(g, clave, hc, ocupados, paso=1.0, giros=giros)
    if ok:
        pl.texto(clave, x, y, hc, capa, rot=rot)
        ocupados.append(rect_texto(clave, x, y, hc, "MC", rot, 0.3))
        return 1
    return 0


def _rumbo(dx, dy):
    """Rumbo de un lado (N 45°30'15\" E) a partir de sus proyecciones."""
    az = math.degrees(math.atan2(dx, dy)) % 360.0
    ns, ew = ("N" if az <= 90 or az >= 270 else "S"), ("E" if az <= 180 else "W")
    a = az if az <= 90 else (180 - az if az <= 180 else (az - 180 if az <= 270 else 360 - az))
    seg = int(round(a * 3600))
    return "%s %02d°%02d'%02d\" %s" % (ns, seg // 3600, seg % 3600 // 60, seg % 60, ew)


def cuadro_construccion(pl, E, capa="LOT-VERTICE", max_vertices=40):
    """Numera los vertices del poligono del predio en la planta y devuelve las filas del cuadro de construccion (lado, rumbo, distancia,
    coordenadas y colindancia). Las colindancias salen de P['colindancias'] (una por lado, en el orden del cuadro); sin dato queda 'por indicar'.
    Devuelve None si el poligono tiene mas vertices que max_vertices (lindero curvo: el cuadro no cabria en la lamina)."""
    site = max(polis(E["site"]), key=lambda q: q.area)
    v = list(site.exterior.simplify(0.01).coords)[:-1]
    if len(v) > max_vertices or len(v) < 3:
        return None
    if site.exterior.is_ccw:
        v = v[::-1]  # sentido de las manecillas
    k = max(range(len(v)), key=lambda i: (v[i][1], -v[i][0]))  # el vertice 1 es el de mas al norte
    v = v[k:] + v[:k]
    pl.capa(capa, 7)
    col = list(E["P"].get("colindancias") or [])
    cx, cy = site.centroid.x, site.centroid.y
    filas = [["CUADRO DE CONSTRUCCION DEL POLIGONO"], ["LADO", "RUMBO", "DIST. (m)", "V", "X", "Y", "COLINDANCIA"]]
    for i, p in enumerate(v):
        q = v[(i + 1) % len(v)]
        d = math.hypot(p[0] - cx, p[1] - cy)
        ox, oy = (p[0] - cx) / max(d, 1e-9), (p[1] - cy) / max(d, 1e-9)
        pl.circ(p[0], p[1], 1.0, capa)
        pl.texto(str(i + 1), p[0] + ox * 4.0, p[1] + oy * 4.0, 2.6, capa)
        c_ = str(col[i]) if i < len(col) and col[i] else "por indicar"
        filas.append(["%d - %d" % (i + 1, (i + 1) % len(v) + 1), _rumbo(q[0] - p[0], q[1] - p[1]), float(math.hypot(q[0] - p[0], q[1] - p[1])), "%d" % ((i + 1) % len(v) + 1),
                      float(q[0]), float(q[1]), c_ if len(c_) <= 22 else c_[:20] + ".."])
        if i < len(col) and col[i]:  # colindancia rotulada por fuera del lado
            mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            ux, uy = (q[0] - p[0]), (q[1] - p[1])
            ln = math.hypot(ux, uy)
            nx, ny = uy / max(ln, 1e-9), -ux / max(ln, 1e-9)
            if (mx + nx - cx) ** 2 + (my + ny - cy) ** 2 < (mx - cx) ** 2 + (my - cy) ** 2:
                nx, ny = -nx, -ny
            pl.texto("COLINDA CON %s" % str(col[i]).upper(), mx + nx * 4.0, my + ny * 4.0, 2.2, capa, rot=_giro(ux, uy))
    filas.append(["SUPERFICIE", "", float(site.area), "", "", "", "m2"])
    return filas


def plano_lot(E, ent, base):
    pl = Plano("LOT-01", "PLANO MANZANERO Y DE LOTIFICACION", E, ent)
    pl.capa("LOT-NUMERO", 7); pl.capa("LOT-AREA", 8); pl.capa("LOT-MANZANA", 1); pl.capa("LOT-USO", 3); pl.capa("CUADRO", 7)
    pl.base(tenue=False)
    mz = {}
    for l in E["lotes"]:
        mz.setdefault(l["mz"], []).append(l)
    filas = [["CUADRO DE MANZANAS"], ["MANZANA", "LOTES", "SUPERFICIE (m2)", "LOTE PROM. (m2)"]]
    ocupados, apretados, mz_enc = [], 0, 0
    for m in sorted(mz):
        rect = []
        for l in mz[m]:
            r, ok = _rotular_lote(pl, l, E["vias"])
            rect += r; apretados += not ok
        U = max(polis(unary_union([l["geom"] for l in mz[m]]).buffer(0.05)), key=lambda q: q.area)
        _c, (ux, uy), _D, _W = _eje_lote(U)
        for hm in (4.0, 3.2, 2.6):  # el numero de manzana va donde no tapa ningun rotulo de lote: horizontal o a lo largo de la manzana; si no hay hueco, mas chico
            x, y, rm, ok = _lugar_libre(U, "MZ-%02d" % m, hm, rect, paso=1.5, giros=(0.0, _giro(ux, uy)), holgura=0.3)
            if ok:
                break
        mz_enc += not ok
        pl.texto("MZ-%02d" % m, x, y, hm, "LOT-MANZANA", rot=rm)
        ocupados += rect + [rect_texto("MZ-%02d" % m, x, y, hm, "MC", rm, 0.3)]
        a = sum(l["area"] for l in mz[m])
        filas.append(["MZ-%02d" % m, len(mz[m]), float(a), float(a / len(mz[m]))])
    filas.append(["TOTAL", len(E["lotes"]), float(sum(l["area"] for l in E["lotes"])), float(sum(l["area"] for l in E["lotes"]) / max(len(E["lotes"]), 1))])
    sin = []
    for nom, k in (("ACD", "acd"), ("CB", "cb"), ("CC", "cc"), ("INU", "inu"), ("PTAR", "ptar")):
        for i, g in enumerate(E[k]):
            if not _rotular_area(pl, g, "%s-%02d" % (nom, i + 1), "LOT-USO", ocupados):
                sin.append("%s-%02d" % (nom, i + 1))
    pl.rotulos = dict(lotes_apretados=apretados, manzanas_encimadas=mz_enc, areas_sin_rotulo=sin)
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], filas, [40, 30, 50, 50], "CUADRO", hf=5.5, ht=2.3)
    r, b = E["res"], E["res"]["bruta"]
    f2 = [["CUADRO DE AREAS"], ["CONCEPTO", "SUPERFICIE (m2)", "% BRUTA"]]
    for nom, val in (("Area bruta", b), ("Zona federal", r["restriccion"]), ("Habitacional", r["habitacional"]), ("Comercial", r["comercial"]),
                     ("Casa club (privativa)", r["casa_club"]), ("Vialidad", r["vialidad"]), ("Infraestructura", r["infra"]), ("Area de cesion", r["cesion"])):
        f2.append([nom, float(val), float(100 * val / b)])
    y = pl.tabla(x0, y - 15, f2, [80, 50, 40], "CUADRO", hf=5.5, ht=2.3)
    fc = cuadro_construccion(pl, E)
    if fc:
        y = pl.tabla(x0, y - 15, fc, [18, 32, 24, 10, 30, 32, 28], "CUADRO", hf=5.0, ht=2.0)
    pl.notas(x0, y - 14, "NOTAS", [
        "1. Dentro de cada lote: numero de lote y superficie en m2. Claves: MZ manzana, ACD area de cesion para destinos,",
        "   CB y CC comercial y de servicios, INU infraestructura, PTAR planta de tratamiento.",
        "2. Las areas sin rotulo en la planta por su tamano estan en el cuadro del plano ACD-01." if sin else "2. Las areas de cesion se detallan en el plano ACD-01.",
        "3. Colindancias por indicar por el propietario conforme a su escritura."], h=2.0)
    pl.guardar(base + "_LOT-01_manzanero")
    return len(mz)


def seccion_tipo(pl, x0, yr, V, k, kv, bombeo, capa, capa_cota, h=1.8):
    """Dibuja la superficie de una seccion tipo (banqueta, guarnicion, arroyo con bombeo) y la acota abajo. yr es el nivel de rasante en el eje;
    k y kv son las escalas horizontal y vertical. Devuelve (x del inicio del arroyo, funcion de la superficie del arroyo, x de los bordes de la seccion)."""
    bq, ar, nl = float(V["banqueta"]), float(V["arroyo"]), int(V["lados_banqueta"])
    bi, bd_ = (bq if nl >= 1 else 0.0), (bq if nl >= 2 else 0.0)
    xa = x0 + bi * k
    b_ = bombeo / 100
    sup = lambda x: yr - abs(x - ar / 2) * b_ * kv  # x en metros desde el inicio del arroyo
    pg = 0.15  # peralte de la guarnicion sobre el arroyo, solo para el croquis
    pl.linea([(xa + xx * k, sup(xx)) for xx in np.linspace(0, ar, 21)], capa)
    for lado_, xg, bw in ((-1, 0.0, bi), (1, ar, bd_)):
        xb0 = xa + xg * k
        if bw <= 0:  # sin banqueta de ese lado: solo la guarnicion
            pl.linea([(xb0, sup(xg)), (xb0, sup(xg) + pg * kv), (xb0 + lado_ * 0.15 * k, sup(xg) + pg * kv)], capa)
            continue
        xb1, yg = xa + (xg + lado_ * bw) * k, sup(xg) + pg * kv
        pl.linea([(xb0, sup(xg)), (xb0, yg), (xb1, yg + b_ * bw * kv)], capa)  # la banqueta sube hacia el paramento con la misma pendiente transversal
    xe = xa + ar / 2 * k
    pl.linea([(xe, yr + 5), (xe, yr - 3)], capa_cota); pl.texto("EJE", xe, yr + 7, h, capa_cota)
    for xx in (0.25, 0.75):  # flecha del bombeo, del eje hacia la guarnicion
        xm, sg = xa + ar * xx * k, (-1 if xx < 0.5 else 1)
        ym = sup(ar * xx) + 2.2
        pl.linea([(xm - sg * 5, ym + 5 * b_ * kv / k), (xm + sg * 5, ym - 5 * b_ * kv / k)], capa_cota)
        pl.linea([(xm + sg * 3.6, ym - 3.6 * b_ * kv / k + 0.8), (xm + sg * 5, ym - 5 * b_ * kv / k), (xm + sg * 3.6, ym - 3.6 * b_ * kv / k - 0.5)], capa_cota)
        pl.texto("bombeo %.1f %%" % bombeo, xm, ym + 3.0, h * 0.9, capa_cota)
    return xa, sup, (x0, xa + (ar + bd_) * k)


def cotas_seccion(pl, x0, yc, V, k, capa, h=1.8):
    """Linea de cotas de la seccion: banqueta, arroyo, banqueta, y abajo la seccion total."""
    bq, ar, nl = float(V["banqueta"]), float(V["arroyo"]), int(V["lados_banqueta"])
    xs_ = [0.0] + ([bq] if nl >= 1 else []) + [(bq if nl >= 1 else 0.0) + ar] + ([(bq if nl >= 1 else 0.0) + ar + bq] if nl >= 2 else [])
    nom = (["banqueta"] if nl >= 1 else []) + ["arroyo"] + (["banqueta"] if nl >= 2 else [])
    pl.linea([(x0, yc), (x0 + xs_[-1] * k, yc)], capa)
    for xx in xs_:
        pl.linea([(x0 + xx * k, yc - 1.2), (x0 + xx * k, yc + 1.2)], capa)
    for j, (xa_, xb_, n_) in enumerate(zip(xs_, xs_[1:], nom)):
        ancho = (xb_ - xa_) * k
        if n_ == "arroyo" or ancho > 9 * h:
            pl.texto("%s %.2f m" % (n_, xb_ - xa_), x0 + (xa_ + xb_) / 2 * k, yc + 2.4, h, capa)
        else:  # la banqueta es angosta: su texto se saca hacia afuera de la seccion
            pl.texto("%s %.2f m" % (n_, xb_ - xa_), x0 + (xb_ if j == 0 else xa_) * k + (-1 if j == 0 else 1), yc + 2.4, h, capa, "MR" if j == 0 else "ML")
    pl.linea([(x0, yc - 7), (x0 + xs_[-1] * k, yc - 7)], capa)
    for xx in (0.0, xs_[-1]):
        pl.linea([(x0 + xx * k, yc - 8.2), (x0 + xx * k, yc - 5.8)], capa)
    pl.texto("seccion total %.2f m" % xs_[-1], x0 + xs_[-1] / 2 * k, yc - 9.8, h * 1.1, capa)


def plano_vtra(E, ent, base, Q=None):
    Q = Q or DEF
    pl = Plano("VTRA-01", "PLANO DE VIALIDADES: TRAZO Y SECCIONES", E, ent)
    for n, c in (("VIAL-EJE", 1), ("VIAL-TEXTO", 1), ("VIAL-RADIO", 6), ("VIAL-SECCION", 7), ("VIAL-COTA", 5), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.base()
    P = E["P"]
    filas = [["CUADRO DE VIALIDADES"], ["TRAMO", "CALLE / JERARQUIA", "LONG. (m)", "SECCION (m)", "ARROYO (m)", "PEND. MAX (%)", "RADIO MIN (m)"]]
    for v in E["vias"]:
        g = v["geom"]
        for tr_ in eje_partido(E, v):
            pl.linea(tr_, "VIAL-EJE")
        if g.length >= 12:  # solo la clave del tramo, del lado contrario al nombre de la calle y lejos de el; sus datos estan en el cuadro
            p_, n_ = _normal(g, 0.72 * g.length)
            pl.texto(v["id"], p_.x - n_[0] * 3.0, p_.y - n_[1] * 3.0, 2.0, "VIAL-TEXTO", rot=rot_de(g))
        rmin = v["radio"] if v["radio"] < 9000 else 0.0
        filas.append([v["id"], "%s (%s)" % (v.get("calle", ""), v["jer"]), float(v["long"]), float(v["R"]), float(v["arroyo"]), float(v.get("ras_max", 0.0)),
                      float(rmin) if rmin else "recta"])
    for c in E["finales"]:
        pl.circ(c[0], c[1], P["radio_retorno"], "VIAL-RADIO"); pl.texto("R=%.1f" % P["radio_retorno"], c[0], c[1] - P["radio_retorno"] / 2, 2.0, "VIAL-RADIO")
    if E.get("glorieta"):
        (gx, gy), gr = E["glorieta"]
        pl.circ(gx, gy, gr, "VIAL-RADIO"); pl.texto("GLORIETA R=%.1f" % gr, gx + gr * 0.75 + 1.5, gy + gr * 0.75 + 1.5, 2.0, "VIAL-RADIO", "ML")
    filas.append(["TOTAL", "", float(sum(v["long"] for v in E["vias"])), "", "", "", ""])
    x0, y1 = E["site"].bounds[2] + 30, E["site"].bounds[3]
    y = pl.tabla(x0, y1, filas, [22, 70, 30, 30, 30, 34, 34], "CUADRO")
    # secciones tipo, acotadas: banquetas, guarniciones y arroyo con bombeo del eje hacia las guarniciones
    y -= 25
    k, kv = 6.0, 30.0  # escala del croquis; la vertical va exagerada 5 veces para que se vea el bombeo
    for nom, V in (("SECCION TIPO - VIALIDAD DE INGRESO (%s)" % P["colectora"]["jerarquia"], P["colectora"]), ("SECCION TIPO - CALLE LOCAL (%s)" % P["local"]["jerarquia"], P["local"])):
        pl.texto(nom + "   (vertical exagerada 5 veces)", x0, y, 3.0, "VIAL-SECCION", "ML")
        yr = y - 24
        seccion_tipo(pl, x0, yr, V, k, kv, float(Q["bombeo"]), "VIAL-SECCION", "VIAL-COTA")
        cotas_seccion(pl, x0, yr - 12, V, k, "VIAL-COTA")
        y = yr - 40
    pl.notas(x0, y + 6, "NOTAS DE SECCION", ["1. Bombeo de %.1f %% del eje hacia las guarniciones; la banqueta escurre hacia el arroyo." % Q["bombeo"],
                                            "2. Guarnicion y banqueta segun el detalle que autorice el municipio. La estructura del pavimento esta en el plano PAV-01."], h=2.0)
    pl.guardar(base + "_VTRA-01_vialidades")


def puntos_bajos(E):
    """Cruces o puntas de calle mas bajos que todos sus tramos: ahi se junta el agua y hace falta una salida."""
    nd = {}
    for v in E["vias"]:
        pf = v.get("perfil") or []
        if len(pf) < 2:
            continue
        for fin in (False, True):
            c = v["geom"].coords[-1 if fin else 0]
            nd.setdefault(nk(c), []).append((pf[-1][2] if fin else pf[0][2], pf[0][2] if fin else pf[-1][2], v, c))
    fr = {nk(g.coords[0]) for g in (E.get("franja") or [])}
    out = []
    for k, l in nd.items():
        if all(zo > z + 1e-4 for z, zo, _v, _c in l):
            c = l[0][3]
            if E.get("acceso") and math.dist(c[:2], E["acceso"][:2]) < 1.5:
                sal = "escurre al acceso (vialidad existente)"
            elif k in fr:
                sal = "sale por la franja de servicio"
            else:
                sal = "SIN SALIDA: prever boca de tormenta o descarga"
            out.append(dict(xy=(c[0], c[1]), z=float(l[0][0]), tramos=", ".join(sorted(q[2]["id"] for q in l)), salida=sal, av=any(q[2].get("tipo") == "C" for q in l)))
    return sorted(out, key=lambda q: q["z"])


def _normal(g, s_):
    """Punto del eje a la distancia s_ y su normal unitaria (a la izquierda del sentido del tramo)."""
    p = g.interpolate(s_); q = g.interpolate(min(s_ + 0.5, g.length)); p0 = g.interpolate(max(s_ - 0.5, 0))
    t = np.array([q.x - p0.x, q.y - p0.y]); t /= (np.linalg.norm(t) + 1e-12)
    n = np.array([-t[1], t[0]])
    return p, (n if n[1] > 0 or (abs(n[1]) < 1e-9 and n[0] < 0) else -n)  # la normal que apunta hacia arriba del papel


def plano_ras(E, ent, base, nodos, Q=None):
    """Rasantes en dos laminas: N-R-01 con la planta (cadenamientos, cotas de rasante, puntos bajos) y los cuadros, y N-R-02 con los perfiles.
    Todo lo que se dibuja o se rotula sale del perfil calculado (cota_ras): no hay otra rasante."""
    Q = Q or DEF
    P = E["P"]
    TE = terracerias(E["vias"], P, Q)  # misma funcion que el Excel y la memoria: corte y terraplen a subrasante
    TR = transiciones(E["vias"], P, Q)
    hlim = float(P.get("altura_max_talud", 3.0))
    HT = 2.0  # altura de texto de planta y de perfiles: 2 mm impresos a 1:1000
    pl = Plano("N-R-01", "NIVELES Y RASANTES: PLANTA CON CADENAMIENTOS Y CUADROS", E, ent)
    for n, c in (("RAS-COTA", 5), ("RAS-PENDIENTE", 6), ("RAS-PUNTO-BAJO", 4), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.simb["RAS-PUNTO-BAJO"] = "Punto bajo de rasante (P.B.)"
    pl.base(cad=True)
    grado = {}
    for v in E["vias"]:
        for j in (0, -1):
            grado[nk(v["geom"].coords[j])] = grado.get(nk(v["geom"].coords[j]), 0) + 1
    PB = puntos_bajos(E)
    pbk = {nk(q["xy"]) for q in PB}
    hechos = set()
    for v in E["vias"]:
        g = v["geom"]
        if g.length < 5:
            continue
        L = g.length
        for fin in (False, True):  # cota en cada cruce o punta de calle, una sola vez aunque lleguen varios tramos
            c = g.coords[-1 if fin else 0]
            if nk(c) in hechos:
                continue
            hechos.add(nk(c))
            hw = max(w["R"] for w in E["vias"] if nk(w["geom"].coords[0]) == nk(c) or nk(w["geom"].coords[-1]) == nk(c)) / 2
            pl.circ(c[0], c[1], 0.6, "RAS-COTA")
            if grado[nk(c)] >= 3:  # en un cruce la cota va en la esquina, fuera de los dos arroyos
                pl.texto("%.2f" % cota_ras(v, L if fin else 0.0), c[0] + hw + 1.5, c[1] + hw + 2.0, HT, "RAS-COTA", "ML")
            else:
                dl = min(10.0 if nk(c) in pbk else 8.0, L / 2)  # el rotulo se corre hacia adentro del tramo para no caer sobre la raya de estacion de la punta
                p, n = _normal(g, L - dl if fin else dl)
                pl.texto("%s%.2f" % ("P.B. " if nk(c) in pbk else "", cota_ras(v, L if fin else 0.0)), p.x + n[0] * 3.0, p.y + n[1] * 3.0, HT, "RAS-COTA" if nk(c) not in pbk else "RAS-PUNTO-BAJO", rot=rot_de(g))
        c0 = v.get("cad0", 0.0)
        for kk in range(int(math.ceil((c0 - 10.0) / 40.0 - 1e-9)), int(math.floor((c0 + L - 10.0) / 40.0 + 1e-9)) + 1):
            s_ = kk * 40.0 + 10.0 - c0  # cotas intermedias a cada 40 m, a media distancia entre dos rayas de estacion para no encimarse con ellas
            s_ = L - s_ if v.get("cad_inv") else s_
            if s_ < 16.0 or s_ > L - 16.0:
                continue
            p, n = _normal(g, s_)
            pl.circ(p.x, p.y, 0.5, "RAS-COTA"); pl.texto("%.2f" % cota_ras(v, s_), p.x + n[0] * 2.8, p.y + n[1] * 2.8, HT, "RAS-COTA", rot=rot_de(g))
        if L >= 30:  # clave del tramo y sentido en que baja, del lado contrario a las cotas
            p, n = _normal(g, 0.70 * L)
            pl.texto(v["id"], p.x - n[0] * 2.8, p.y - n[1] * 2.8, HT, "RAS-PENDIENTE", rot=rot_de(g))
            gd = g if cota_ras(v, L) < cota_ras(v, 0.0) else LineString(list(g.coords)[::-1])  # la flecha apunta hacia donde baja la rasante
            a_, b_ = gd.interpolate(0.45, normalized=True), gd.interpolate(0.55, normalized=True)
            flecha(pl, gd, "RAS-PENDIENTE", d=-2.8 if (-(b_.y - a_.y) * n[0] + (b_.x - a_.x) * n[1]) > 0 else 2.8)
    for q in PB:  # puntos bajos: donde se junta el agua
        pl.circ(q["xy"][0], q["xy"][1], 2.4, "RAS-PUNTO-BAJO")
        if grado.get(nk(q["xy"]), 0) >= 3:
            pl.texto("P.B.", q["xy"][0] - 3.4, q["xy"][1] - 3.6, HT, "RAS-PUNTO-BAJO", "MR")
    J = E.get("jerarq") or {}
    pmn = float(P.get("pend_min", 0.5))
    bx = E["site"].bounds[0]
    filas = [["CUADRO DE RASANTES Y TERRACERIAS (volumenes a subrasante, con taludes %.1f:1 y caja de pavimento solo bajo el arroyo)" % TE["talud"]],
             ["TRAMO", "CALLE", "LONG. (m)", "COTA INICIO", "COTA FIN", "PEND. MAX (%)", "PERMITIDA (%)", "PEND. MIN (%)", "CORTE MAX (m)", "TERRAPLEN MAX (m)", "ESTATUS", "CORTE (m3)", "TERRAPLEN (m3)", "CURVAS VERTICALES"]]
    mal = 0
    for v in E["vias"]:
        pm = float(J.get(v["jer"], {}).get("pend", 10.0))
        ok = v.get("ras_max", 0.0) <= pm + 0.05
        mal += not ok
        cv = v.get("cv")
        ce = [e for e in v.get("emp") or [] if e["tipo"] == "curva"]
        kmal = (bool(cv) and cv["K"] < cv.get("K_min", 0) - 1e-6) or any(not e["ok"] for e in ce)
        plana = v["long"] > 10 and v.get("ras_min", pmn) < pmn - 0.005
        alta = max(v.get("h_corte", 0.0), v.get("h_relleno", 0.0)) > hlim
        c0_, c1_ = (cota_ras(v, v["long"]), cota_ras(v, 0.0)) if v.get("cad_inv") else (cota_ras(v, 0.0), cota_ras(v, v["long"]))
        cur = ([("%s L=%.0f K=%.1f (min %.0f)" % (cv["tipo"], cv["L"], cv["K"], cv.get("K_min", 0))) if cv else ""]
               + ["empate %s L=%.0f K=%.1f (min %.0f)" % (e["cv"], e["L"], e["K"], e["K_min"]) for e in ce])
        filas.append([v["id"], v.get("calle", ""), float(v["long"]), float(c0_), float(c1_), float(v.get("ras_max", 0.0)), pm, float(v.get("ras_min", 0.0)),
                      float(v.get("h_corte", 0.0)), float(v.get("h_relleno", 0.0)),
                      "REVISAR" if not ok or kmal else ("MENOR A LA MINIMA" if plana else ("ALTURA > %.1f m" % hlim if alta else "CUMPLE")), float(v.get("corte", 0.0)), float(v.get("relleno", 0.0)),
                      "; ".join(t for t in cur if t) or "sin curva"])
    T_ = TE["tot"]
    filas.append(["TOTAL", "", float(sum(v["long"] for v in E["vias"])), "", "", "", "", "", "", "", "", float(T_["corte"]), float(T_["terraplen"]), ""])
    yq = pl.tabla(bx, E["site"].bounds[1] - 60, filas, [16, 34, 20, 24, 24, 23, 23, 23, 24, 31, 34, 26, 28, 96], "CUADRO", hf=5.5, ht=2.2)
    bal = [["BALANCE DE TERRACERIAS (misma cuenta que la hoja TERRACERIAS de la memoria)"], ["CONCEPTO", "VOLUMEN (m3)", "CRITERIO"],
           ["Despalme", float(T_["despalme"]), "espesor de %.2f m en el ancho de la terraceria (supuesto)" % TE["despalme"]],
           ["Corte a subrasante (medido en banco)", float(T_["corte"]), "promedio de areas extremas entre estaciones a cada 20 m"],
           ["Terraplen a subrasante (compacto)", float(T_["terraplen"]), "promedio de areas extremas entre estaciones a cada 20 m"],
           ["Terraplen que se forma con el corte", float(T_["formado"]), "factor de compactacion %.2f (supuesto)" % TE["compactacion"]],
           ["Balance: sobra (+) o falta (-), compacto", float(T_["balance"]), "terraplen formado menos terraplen requerido"],
           ["Material de prestamo de banco", float(T_["prestamo"]), "medido en banco"],
           ["Sobrante a tiro (suelto)", float(T_["sobrante"]), "factor de abundamiento %.2f (supuesto)" % TE["abundamiento"]]]
    yq = pl.tabla(bx, yq - 12, bal, [110, 40, 130], "CUADRO", hf=5.5, ht=2.2)
    tf_ = [["CRUCES: EMPATES CON LA AVENIDA YA INCLUIDOS EN LA RASANTE Y QUIEBRES QUE QUEDAN (mayores a %.1f %%)" % pvial("quiebre_tol", Q, P)],
           ["TRAMO", "CONTRA", "CASO", "QUIEBRE A (%)", "DESNIVEL EN GUARNICION (m)", "ESTATUS", "DETALLE"]]
    for q in TR:
        tf_.append([q["a"], q["b"], q["caso"], float(q["A"]), float(q["esc"]) if q["esc"] else "-", "RESUELTO" if q["resuelto"] else "QUIEBRE POR RESOLVER", q["detalle"]])
    if not TR:
        tf_.append(["-", "-", "sin quiebres mayores a la tolerancia", "", "", "CUMPLE", ""])
    yq = pl.tabla(bx, yq - 12, tf_, [18, 22, 122, 28, 50, 46, 110], "CUADRO", hf=5.5, ht=2.2)
    pb_ = [["PUNTOS BAJOS DE RASANTE (P.B. en la planta): ahi se junta el agua de las calles"], ["COTA (m)", "TRAMOS QUE LLEGAN", "SALIDA DEL AGUA"]]
    for q in PB:
        pb_.append([float(q["z"]), q["tramos"], q["salida"]])
    if not PB:
        pb_.append(["-", "-", "sin puntos bajos"])
    yq = pl.tabla(bx, yq - 12, pb_, [26, 60, 110], "CUADRO", hf=5.5, ht=2.2)
    kl, kav = kv_vial(P, False, Q), kv_vial(P, True, Q)
    nq = sum(1 for q in TR if not q["resuelto"])
    pl.notas(bx, yq - 12, "NOTAS DE RASANTES", [
        "1. Cada tramo lleva una o dos pendientes, sin bordos ni columpios, con pendiente minima obligada de %.1f %% para que el agua escurra; el terraplen que eso pide se acepta y esta en el cuadro." % pmn,
        "2. Curvas verticales: K minimo %.0f en cresta y %.0f en columpio en calles locales (%.0f km/h), %.0f y %.0f en la avenida (%.0f km/h); longitud minima %.0f m. Fuente: %s" % (
            kl[0], kl[1], kl[3], kav[0], kav[1], kav[3], kl[2], "tablas III.9 y III.11 del Manual de Proyecto Geometrico de Carreteras, SCT 2018." if kl[4] == "SCT 2018" else "valores capturados por el usuario."),
        "3. Las velocidades de proyecto por tipo de calle son un supuesto editable (vel_local, vel_avenida). Un quiebre menor a 0.3 % no lleva curva vertical.",
        "4. La calle local que baja desde la avenida sigue el bombeo de la avenida hasta su guarnicion y de ahi sale con una curva vertical, siempre bajando: ya esta en la rasante, en los volumenes y en las redes.",
        "5. La calle que sube desde la avenida no se empata a la guarnicion porque quedaria un punto bajo cerrado: conserva su tangente y el quiebre contra el bombeo queda anotado (%d quiebres por resolver en el ejecutivo)." % nq,
        "6. Los perfiles longitudinales estan en el plano N-R-02. La rasante dibujada es la calculada: la misma de terracerias, drenaje y agua potable."], h=2.0)
    pl.guardar(base + "_N-R-01_rasantes")

    # ---------------------------------------------------------------- N-R-02: perfiles longitudinales
    ev = 5.0
    p2 = Plano("N-R-02", "RASANTES: PERFILES LONGITUDINALES", E, ent)
    for n, c in (("RAS-EJE", 1), ("RAS-PENDIENTE", 6), ("RAS-TERRENO", 34), ("RAS-RASANTE", 1), ("RAS-RETICULA", 9), ("RAS-TEXTO", 7), ("RAS-CURVA-VERTICAL", 6), ("RAS-CORTE", 1), ("RAS-TERRAPLEN", 5)):
        p2.capa(n, c)
    p2.base()
    for v in E["vias"]:  # planta llave: eje y clave de cada tramo
        g = v["geom"]
        if g.length < 5:
            continue
        for tr_ in eje_partido(E, v):
            p2.linea(tr_, "RAS-EJE")
        p, n = _normal(g, 0.70 * g.length)
        p2.texto(v["id"], p.x + n[0] * 2.8, p.y + n[1] * 2.8, HT, "RAS-PENDIENTE", rot=rot_de(g))
    x0, y = E["site"].bounds[2] + 60, E["site"].bounds[3]
    for v in E["vias"]:
        Lg = v["geom"].length
        if Lg < 5:
            continue
        pf = v["perfil"]
        inv = bool(v.get("cad_inv"))
        sp = np.linspace(0, Lg, len(pf))
        zt, zr = np.array([p[1] for p in pf]), np.array([p[2] for p in pf])
        cv = v.get("cv")
        dir_ = -1.0 if inv else 1.0
        cad = lambda s_: cad_txt(cad_de(v, s_))
        hd, marcas = [], []  # renglones del encabezado y puntos de curva por marcar
        curvas = ([("CURVA VERTICAL EN %s" % cv["tipo"].upper(), cv, cv_elementos(v))] if cv else []) + [
            ("EMPATE CON LA AVENIDA, CURVA EN %s" % e["cv"].upper(), e, emp_elementos(v, e)) for e in v.get("emp") or [] if e["tipo"] == "curva"]
        for nom_, c_, (el, ga, gb, A_, E_) in curvas:
            hd.append(("%s:  L = %.2f m   A = %.2f %%   K = %.1f (minimo %.1f)   ordenada E = %.3f m   pendientes %+.2f %% y %+.2f %%%s" % (
                nom_, c_["L"], A_, c_["K"], c_.get("K_min", 0), E_, ga, gb, "" if c_["K"] >= c_.get("K_min", 0) - 1e-6 else "   ALERTA: K MENOR AL MINIMO"), "RAS-CURVA-VERTICAL"))
            hd.append(("      " + "    ".join("%s %s elev. %.2f" % (n_, cad(s_), z_) for n_, s_, z_ in el), "RAS-CURVA-VERTICAL"))
            marcas += [(n_, s_, z_, 3.2 if nom_.startswith("EMPATE") else -3.2) for n_, s_, z_ in el]
        for q in TR:
            if not q["resuelto"] and q["a"] == v["id"] and q["b"] == "avenida":
                hd.append(("QUIEBRE SIN CURVA EN EL CRUCE CON LA AVENIDA (%s): %.2f %%%s; por resolver en el proyecto ejecutivo" % (
                    q["caso"].split(":")[0], q["A"], (", desnivel en la guarnicion %.2f m" % q["esc"]) if q["esc"] else ""), "RAS-PENDIENTE"))
        hmx = max(v.get("h_corte", 0.0), v.get("h_relleno", 0.0))
        if hmx > hlim:
            hd.append(("ALTURA DE %s DE %.2f m EN EL EJE, MAYOR AL LIMITE DE %.1f m: REQUIERE MURO O ESTUDIO DE ESTABILIDAD DE TALUDES" % (
                "CORTE" if v.get("h_corte", 0.0) >= v.get("h_relleno", 0.0) else "TERRAPLEN", hmx, hlim), "RAS-CORTE"))
        z0 = math.floor(min(zt.min(), zr.min())) - 1.0
        ztop = max(zt.max(), zr.max())
        head = 9.0 + 4.4 * len(hd) + 7.0  # titulo, renglones de datos y aire para los rotulos sobre el perfil
        yb = y - head - (ztop - z0) * ev
        xs = lambda s_: x0 + (Lg - s_ if inv else s_)
        yz = lambda z_: yb + (z_ - z0) * ev
        p2.texto("%s  %s  (%s)   %s a %s   L = %.2f m   pendiente max. %.2f %%   a subrasante: corte %s m3   terraplen %s m3" % (
            v.get("calle", ""), v["id"], v["jer"], cad_txt(v.get("cad0", 0.0)), cad_txt(v.get("cad0", 0.0) + Lg), Lg, v.get("ras_max", 0.0),
            format(v.get("corte", 0.0), ",.0f"), format(v.get("relleno", 0.0), ",.0f")), x0 - 12, y - 2, 2.6, "RAS-TEXTO", "ML")
        for j, (t_, capa_) in enumerate(hd):
            p2.texto(t_, x0 - 12, y - 7.6 - 4.4 * j, HT, capa_, "ML")
        p2.linea([(x0, yb), (x0 + Lg, yb)], "RAS-RETICULA")
        p2.linea([(x0, yb), (x0, yz(ztop) + 2)], "RAS-RETICULA")
        dz = next(d_ for d_ in (1.0, 2.0, 5.0, 10.0, 20.0, 50.0) if (ztop - z0) / d_ <= 8)
        for zz in np.arange(z0, ztop + 1e-6, dz):  # escala de elevaciones
            p2.linea([(x0 - 1.2, yz(zz)), (x0, yz(zz))], "RAS-RETICULA")
            p2.texto("%.0f" % zz, x0 - 2.2, yz(zz), HT, "RAS-TEXTO", "MR")
        for s_ in estaciones(v):  # los cruces y los cadenamientos cerrados a cada 20 m, los mismos de la planta
            a, b = float(np.interp(s_, sp, zt)), cota_ras(v, s_)
            p2.linea([(xs(s_), yb), (xs(s_), yz(max(a, b)))], "RAS-RETICULA")
            p2.texto(cad(s_), xs(s_), yb - 7.0, HT, "RAS-TEXTO", rot=90)
            p2.texto("%.2f" % a, xs(s_), yb - 18.5, HT, "RAS-TERRENO", rot=90)
            p2.texto("%.2f" % b, xs(s_), yb - 28.5, HT, "RAS-RASANTE", rot=90)
            p2.texto("%s %.2f%s" % ("C" if b < a else "T", abs(b - a), " !" if abs(b - a) > hlim else ""), xs(s_), yb - 38.5, HT, "RAS-CORTE" if b < a else "RAS-TERRAPLEN", rot=90)
        for t_, dy_, capa_ in (("CAD.", 7.0, "RAS-TEXTO"), ("T.N.", 18.5, "RAS-TERRENO"), ("RAS.", 28.5, "RAS-RASANTE"), ("C / T", 38.5, "RAS-TEXTO")):
            p2.texto(t_, x0 - 5.5, yb - dy_, HT, capa_, "MR")
        for n_, s_, z_, dy_ in marcas:  # PCV, PIV y PTV de cada curva
            p2.circ(xs(s_), yz(z_), 0.8, "RAS-CURVA-VERTICAL")
            p2.texto(n_, xs(s_), yz(z_) + dy_, HT, "RAS-CURVA-VERTICAL")
        marcas = [q_[:3] for q_ in marcas]
        cortes = sorted({0.0, Lg} | {s_ for n_, s_, z_ in marcas if n_ != "PIV"})
        if not cv and len(pf) > 2:  # dos tangentes con quiebre menor a 0.3 %, sin curva: se rotulan las dos
            k_ = int(np.argmax(np.abs(np.diff(zr, 2)))) + 1
            if abs(np.diff(zr, 2)[k_ - 1]) / (sp[1] - sp[0]) > 2e-4 and not any(abs(sp[k_] - s_) < 12 for n_, s_, z_ in marcas):
                cortes = sorted(set(cortes) | {float(sp[k_])})
        ult = None
        for s_a, s_b in zip(cortes[:-1], cortes[1:]):  # pendiente de cada tangente, con signo en el sentido del cadenamiento
            if s_b - s_a < 14 or any(n_ == "PIV" and s_a < s_ < s_b for n_, s_, z_ in marcas):
                continue
            sm = (s_a + s_b) / 2
            gq = 100 * (cota_ras(v, sm + 1.5) - cota_ras(v, sm - 1.5)) / 3.0 * dir_
            if ult is not None and abs(gq - ult) < 0.005:
                continue
            ult = gq
            p2.texto("S = %+.2f %%" % gq, xs(sm), yz(max(cota_ras(v, sm), float(np.interp(sm, sp, zt)))) + 3.2, HT, "RAS-PENDIENTE")
        p2.linea([(xs(s_), yz(z)) for s_, z in zip(sp, zt)], "RAS-TERRENO")
        p2.linea([(xs(s_), yz(z)) for s_, z in zip(sp, zr)], "RAS-RASANTE")  # la rasante dibujada es el perfil calculado, punto por punto
        y = yb - 44 - 22
    p2.notas(x0 - 12, y - 6, "NOTAS DE PERFILES", [
        "1. Escala vertical = %d veces la horizontal. Cadenamientos crecientes de izquierda a derecha; las estaciones son los cruces y los cadenamientos cerrados a cada 20 m de la planta del plano N-R-01." % ev,
        "2. T.N. = terreno natural; RAS. = rasante (pavimento terminado en el eje); C = corte y T = terraplen en el eje, de rasante a terreno natural; el signo ! marca alturas mayores a %.1f m." % hlim,
        "3. La linea de rasante es la calculada, punto por punto a cada 5 m: es la misma que usan las terracerias, el drenaje y el agua potable.",
        "4. Del eje de la avenida a su guarnicion la calle que baja sigue el bombeo de la avenida; su curva de empate arranca en la guarnicion."], h=2.0)
    p2.guardar(base + "_N-R-02_perfiles")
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


def ap_red(E, Q, nodos, segs):
    """Trazo de la red de agua potable. La tuberia va en el arroyo, paralela a la guarnicion y a ap_dist_guarnicion de ella,
    siempre del lado izquierdo del eje de cada calle; el drenaje va al eje, asi que la separacion horizontal entre los dos es
    medio arroyo menos esa distancia. En cada crucero las tuberias de las calles que llegan se unen en un solo punto.
    Devuelve (G, C, OFF): linea de cada tramo (del nodo a al nodo b), punto de cada crucero y separacion al eje de cada tramo."""
    if E.get("_ap_red") and E["_ap_red"][3] == len(segs):
        return E["_ap_red"][:3]
    OFF, P, DIR, L0 = {}, {}, {}, {}
    for s_ in segs:
        if s_["via"] < 0:
            continue
        v = E["vias"][s_["via"]]
        arr = v.get("arroyo") or E["P"]["colectora" if v.get("tipo") == "C" else "local"]["arroyo"]
        off = max(arr / 2.0 - Q["ap_dist_guarnicion"], 0.5)
        g = lado(s_["geom"], off)
        if g is s_["geom"]:
            off = 0.0
        if math.dist(g.coords[0], nodos[s_["a"]]["xy"]) > math.dist(g.coords[-1], nodos[s_["a"]]["xy"]):
            g = LineString(list(g.coords)[::-1])
        OFF[s_["id"]], L0[s_["id"]] = off, g
        for k, c0, c1 in ((s_["a"], g.coords[0], g.coords[1]), (s_["b"], g.coords[-1], g.coords[-2])):
            d = np.array([c0[0] - c1[0], c0[1] - c1[1]]); d /= (np.linalg.norm(d) + 1e-9)
            P.setdefault(k, []).append(np.array(c0[:2])); DIR.setdefault(k, []).append(d)
    C = {}
    for k in P:
        c = None
        for j in range(1, len(P[k])):  # union de las dos primeras tuberias que no son paralelas
            d0, d1 = DIR[k][0], DIR[k][j]
            den = d0[0] * d1[1] - d0[1] * d1[0]
            if abs(den) > 0.35:
                w = P[k][j] - P[k][0]
                t = (w[0] * d1[1] - w[1] * d1[0]) / den
                c = P[k][0] + d0 * t
                break
        if c is None or math.dist(c, nodos[k]["xy"]) > 12.0:
            c = sum(P[k]) / len(P[k])
        C[k] = (float(c[0]), float(c[1]))
    for k in nodos:
        C.setdefault(k, tuple(nodos[k]["xy"][:2]))
    G = {}
    for s_ in segs:
        if s_["via"] < 0:
            continue
        g = L0[s_["id"]]
        sa, sb = g.project(Point(C[s_["a"]])), g.project(Point(C[s_["b"]]))
        m = substring(g, min(sa, sb - 0.5), max(sb, sa + 0.5)) if sb - sa > 1.0 else g
        cs = [C[s_["a"]]] + [c[:2] for c in m.coords] + [C[s_["b"]]]
        cs = [c for i, c in enumerate(cs) if i == 0 or math.dist(c, cs[i - 1]) > 1e-6]
        G[s_["id"]] = LineString(cs)
    E["_ap_red"] = (G, C, OFF, len(segs))
    return G, C, OFF


def _rectos(E, Q, nodos, segs):
    """Entre dos pozos la tuberia sanitaria es recta. Donde el eje de la calle se separa de esa recta mas de flecha_max_ds se
    intercala un pozo en el quiebre (el tramo se parte en a y b y reparte sus viviendas por longitud); lo demas se rectifica."""
    num = max(n["num"] for n in nodos.values())
    i = 0
    while i < len(segs):
        s_ = segs[i]
        g = s_["geom"]
        s_.setdefault("geom_calle", g)  # eje completo de la calle: las descargas domiciliarias se siguen ubicando con el
        pa, pb = nodos[s_["a"]]["xy"], nodos[s_["b"]]["xy"]
        ini = math.dist(g.coords[0], pa) <= math.dist(g.coords[0], pb)
        cu = LineString([pa, pb])
        c = max(g.coords, key=lambda q: cu.distance(Point(q)))
        if cu.distance(Point(c)) > Q["flecha_max_ds"] and g.length > 16.0 and len(s_["id"]) < 12:
            sc = min(max(g.project(Point(c)), 6.0), g.length - 6.0)
            p_ = g.interpolate(sc).coords[0][:2]
            k = nk(p_)
            if k not in nodos:
                f = sc / g.length if ini else 1 - sc / g.length
                if s_["via"] >= 0 and len(E["vias"][s_["via"]].get("perfil") or []) >= 2:
                    v = E["vias"][s_["via"]]
                    sp = np.linspace(0, v["geom"].length, len(v["perfil"]))
                    st = v["geom"].project(Point(p_))
                    zr, zt = float(np.interp(st, sp, [q[2] for q in v["perfil"]])), float(np.interp(st, sp, [q[1] for q in v["perfil"]]))
                else:
                    zr = zt = zdem(E, *p_) if E.get("dem") else nodos[s_["a"]]["zr"] + (nodos[s_["b"]]["zr"] - nodos[s_["a"]]["zr"]) * f
                num += 1
                nodos[k] = dict(xy=p_, zr=zr, zt=zt, num=num, quiebre=True)
                g1, g2 = substring(g, 0, sc), substring(g, sc, g.length)
                ga, gb = (g1, g2) if ini else (g2, g1)
                va = round(s_["viv"] * f, 1)
                nuevo = dict(s_); nuevo.pop("geom_calle", None)
                nuevo.update(id=s_["id"] + "b", a=k, geom=gb, long=s_["long"] * (1 - f), viv=round(s_["viv"] - va, 1))
                s_.update(id=s_["id"] + "a", b=k, geom=ga, long=s_["long"] * f, viv=va)
                segs.append(nuevo)
                continue  # se vuelve a revisar la primera mitad
        s_["geom"] = cu if ini else LineString([pb, pa])
        s_["long"] = cu.length
        i += 1
    ady = {}
    for i, s_ in enumerate(segs):
        ady.setdefault(s_["a"], []).append((s_["b"], i)); ady.setdefault(s_["b"], []).append((s_["a"], i))
    return ady


def red_ds(E, Q, nodos, segs, ady):
    """Copia de la red de calles mas el colector por la franja de servicio (area de cesion pegada al lindero)."""
    nodos, segs, ady = _red_ds0(E, Q, nodos, segs, ady)
    return nodos, segs, _rectos(E, Q, nodos, segs)


def _red_ds0(E, Q, nodos, segs, ady):
    from shapely.ops import linemerge
    ap_red(E, Q, nodos, segs)  # el trazo de agua potable se fija con la red de calles original, antes de rectificar el drenaje
    E["_ap_diam"] = {segs[r["seg"]]["id"]: r["d"] for r in calc_ap(E, Q, nodos, segs, ady)["rows"]}  # el drenaje necesita el diametro del agua en cada cruce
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
           arranques_max=6.0, celeridad=400.0, pres_trabajo_imp=100.0, tr_pluvial=10.0, dur_lluvia=10.0,
           caida_pozo=0.60, sep_pozos_max=125.0, hidrante_sep=200.0, hidrante_diam=0.102,  # supuestos a confirmar con el organismo operador
           ap_dist_guarnicion=1.0, colchon_ap=0.90, sep_h_ap_ds=1.0, sep_v_ap_ds=0.30,  # supuestos: posicion de la tuberia de agua y separaciones agua - drenaje
           cruce_baja_drenaje=True,  # el drenaje baja lo necesario en los tramos que cruzan la tuberia de agua para dejar la separacion vertical
           flecha_max_ds=1.0)  # criterio de proyecto: desvio maximo del eje de la calle respecto de la recta entre dos pozos
N_LL = 94  # la tabla de relaciones hidraulicas llega a y/D = 0.94 (gasto maximo de la seccion circular)


def _cm(x):
    """Cota de plantilla al centimetro, hacia abajo: el plano, el Excel y la memoria llevan la misma cota y la pendiente
    que resulta de las cotas publicadas nunca queda abajo de la minima."""
    return math.floor(x * 100.0 + 1e-6) / 100.0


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


def _pob(Q, viv):
    """Habitantes que corresponden a un numero de viviendas equivalentes: siempre enteros, hacia arriba (igual que ROUNDUP en el Excel)."""
    return float(math.ceil(round(viv * Q["hab_viv"], 6) - 1e-9))


def hid_ds(Q, r, L):
    """Funcionamiento de un tramo: tubo lleno y tubo parcialmente lleno a gasto minimo y a gasto maximo extraordinario.
    No recorta pendiente ni velocidad: lo que rebasa un limite se reporta en r["obs"] y el estatus queda en REVISAR."""
    p = _pob(Q, r["acum"])
    qmed = p * Q["dotacion"] * Q["aportacion"] / 86400.0
    qmin, qext = _r2(max(Q["q_min"], 0.5 * qmed)), _r2(qmed * harmon(p) * Q["seguridad"])
    qmed = _r2(qmed)
    # de aqui en adelante cada paso se redondea igual que la hoja SANITARIO del Excel: plano, memoria y Excel dan la misma cifra
    s = max(round((r["iu"] - r["idn"]) / max(round(L, 2), 0.01) * 1000, 2) / 1000, 1e-6)
    qll = max(_r2(0.312 / Q["manning"] * r["d"] ** (8 / 3) * math.sqrt(s) * 1000), 0.01)
    vll = _r2(qll / 1000 / (math.pi * r["d"] ** 2 / 4))
    ymin, yext = _r2(llenado(qmin / qll)), _r2(llenado(qext / qll))
    vmin, vext = _r2(vll * v_rel(ymin)), _r2(vll * v_rel(yext))
    obs = []
    if yext > Q["llenado_max"] + 1e-9:
        obs.append("llenado")
    if round(vmin, 2) < Q["v_min_ds"]:
        obs.append("velocidad minima")
    if round(vext, 2) > Q["v_max_ds"]:
        obs.append("velocidad maxima")
    if max(round(round(r["zu"], 2) - r["iu"], 2), round(round(r["zd"], 2) - r["idn"], 2)) > Q["prof_max"]:
        obs.append("profundidad")
    if round(L, 2) > Q["sep_pozos_max"]:
        obs.append("separacion entre pozos")
    r.update(s=s, qmed=qmed, qmin=qmin, qext=qext, qll=qll, vll=vll, ymin=ymin, yext=yext, vmin=vmin, vext=vext, obs=obs)
    return r


def hid_carcamo(Q, c):
    """Carcamo: gasto de bombeo, diametro de impulsion por velocidad, volumen util, arranques por hora y golpe de ariete
    (Joukowsky, cierre instantaneo: estimacion preliminar)."""
    # cada paso se redondea igual que la hoja CARCAMOS del Excel
    p = _pob(Q, _r2(c["viv"]))
    qmed = _r2(p * Q["dotacion"] * Q["aportacion"] / 86400.0)
    qmi = _r2(qmed * harmon(p))
    area = lambda d: math.pi * d * d / 4
    qb = _r2(max(qmi, Q["v_imp_min"] * area(Q["d_imp"]) * 1000))  # la bomba da al menos el gasto que mantiene la velocidad minima en el diametro minimo
    cand = [d for d in Q["diam_imp"] if d >= Q["d_imp"] - 1e-9] or [Q["d_imp"]]
    d = next((x for x in cand if qb / 1000 / area(x) <= Q["v_imp_max"]), cand[-1])
    dteo = _r2(math.sqrt(4 * qb / 1000 / (math.pi * Q["v_imp_max"])) * 1000)
    v = _r2(qb / 1000 / area(d))
    hf = _r2(10.674 * (qb / 1000) ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * _r2(c["long"]))
    cdt = _r2(_r2(c["desnivel"]) + hf)
    vol = _r2(3600.0 / Q["arranques_max"] * qb / 4 / 1000)  # m3: volumen minimo para no rebasar los arranques por hora
    tc = _r2((vol * 1000 / qmed + vol * 1000 / (qb - qmed)) / 60) if 0 < qmed < qb else 0.0
    arr = _r2(60 / tc) if tc > 0 else 0.0
    dh = _r2(Q["celeridad"] * v / 9.81)
    pmax = _r2(cdt + dh)
    obs = []
    if _r2(d * 1000) < dteo:
        obs.append("diametro")
    if not (Q["v_imp_min"] <= v <= Q["v_imp_max"]):
        obs.append("velocidad")
    if arr > Q["arranques_max"]:
        obs.append("arranques")
    if pmax > Q["pres_trabajo_imp"]:
        obs.append("golpe de ariete")
    c.update(qmed=qmed, qmi=qmi, qb=qb, d=d, v=v, hf=hf, cdt=cdt, hp=_r2(qb * cdt / (76 * Q["ef_bomba"])), vol=vol, tc=tc, arr=arr, dh=dh, pmax=pmax, obs=obs)
    return c


def pvn(nodos, k):
    """Nombre del pozo: numeracion corrida de los pozos con tuberia (la pone calc_ds); sin ella, el numero del crucero."""
    return "PV-%02d" % nodos[k].get("pv", nodos[k]["num"])


def tipo_pozo(Q, carcamo, prof, caida, cabeza):
    """Clasificacion del pozo; la misma regla la lleva en formula la hoja POZOS del Excel."""
    if carcamo:
        return "carcamo de bombeo"
    if round(prof, 2) > Q["prof_max"]:
        return "especial por profundidad"
    if round(caida, 2) > Q["caida_pozo"]:
        return "con caida"
    return "cabeza de atarjea" if cabeza else "comun"


def _en_federal(E, g):
    """Metros de la linea g que quedan dentro de la zona federal del cauce (0.0 si el predio no tiene)."""
    f = E.get("fed")
    if f is None or f.is_empty:
        return 0.0
    return float(g.intersection(f).length)


def calc_ds(E, Q, nodos, segs, ady):
    """Toda la tuberia corre por las calles. Cada tramo escurre hacia su extremo bajo; donde una calle termina mas baja
    que su salida se coloca un carcamo de bombeo con linea a presion por la misma calle hasta donde vuelve la gravedad.
    La contrapendiente se controla acumulada: si la profundidad que resulta en un pozo rebasa prof_max, el tramo que la
    provoca se desvia a un vecino mas bajo o, si no lo hay, la cuenca se corta ahi con un carcamo. Los tramos sin
    viviendas acumuladas no se construyen, y un tramo que no es la salida de su pozo alto arranca en su propia cabeza
    de atarjea (ningun pozo queda con dos salidas)."""
    z = lambda k: nodos[k]["zr"]
    UL = unary_union([l["geom"] for l in E["lotes"]]).buffer(-0.3)
    apl = sorted(E["_ap_red"][0].items()) if E.get("_ap_red") else []  # tuberias de agua potable (tramo, linea), con la red de calles original
    if E["ptar"]:
        pt = E["ptar"][0].centroid.coords[0]
        cer = sorted(nodos, key=lambda k: math.dist(nodos[k]["xy"], pt))
        libres = [k for k in cer[:8] if not LineString([nodos[k]["xy"], pt]).intersects(UL)]
        o = next((k for k in libres if not _en_federal(E, LineString([nodos[k]["xy"], pt]))), libres[0] if libres else cer[0])
        zp = zdem(E, *pt)
    else:  # sin planta: la red entrega en su pozo mas bajo que no este dentro de zona federal (punto por definir con el organismo operador)
        fuera = [k for k in nodos if _en_federal(E, Point(nodos[k]["xy"]).buffer(3.0).exterior) == 0.0 and not nodos[k].get("franja")]
        o = min(fuera or nodos, key=z); pt, zp = nodos[o]["xy"], None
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
    qmed = lambda viv: _pob(Q, viv) * Q["dotacion"] * Q["aportacion"] / 86400.0
    qext = lambda viv: qmed(viv) * harmon(_pob(Q, viv)) * Q["seguridad"]
    kq = q_rel(min(Q["llenado_max"], N_LL / 100.0))  # fraccion del gasto a tubo lleno que cabe con el llenado maximo
    dap = E.get("_ap_diam") or {}
    memo_c = {}

    def colchon_de(i):
        """Colchon del tramo i: el minimo, o el que deja la separacion vertical bajo la tuberia de agua que lo cruza."""
        g = segs[i]["geom"]
        key = (i, round(g.length, 2))
        if key not in memo_c:
            c_ = Q["colchon"]
            if Q.get("cruce_baja_drenaje") and segs[i]["via"] >= 0:
                for aid, ga in apl:
                    if aid in dap and g.intersects(ga) and g.intersection(ga).geom_type in ("Point", "MultiPoint"):
                        c_ = max(c_, Q["colchon_ap"] + dap[aid] + Q["sep_v_ap_ds"])
            memo_c[key] = c_
        return memo_c[key]
    le = max(math.dist(nodos[o]["xy"], pt), 1.0)
    zf = zp if zp is not None else z(o)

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
            pu = plantilla(r["up"], pila) if r["pr"] else 1e9
            # ningun tubo es de menor diametro que los que le descargan
            dmin = max([x["d"] for x in entra.get(r["up"], []) if x.get("acum", 0.0) > 0 and "d" in x] or [0.0]) if r["pr"] else 0.0
            col = colchon_de(r["seg"])
            for d in [x for x in Q["diam_ds"] if x >= dmin - 1e-9] or Q["diam_ds"][-1:]:
                iu = _cm(min(zu - col - d, pu))
                idn = _cm(min(zd - col - d, iu - Q["s_min"] * sg["long"]))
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
        dmin = max([x["d"] for x in entra.get(o, []) if x.get("acum", 0.0) > 0] or [0.0])
        for d in [x for x in Q["diam_ds"] if x >= dmin - 1e-9] or Q["diam_ds"][-1:]:  # el emisor lleva todo el gasto: se sube el diametro hasta que trabaje abajo del llenado maximo
            iu = _cm(min(z(o) - Q["colchon"] - d, mi.get(o, 1e9)))
            idn = _cm(min(zf - Q["colchon"] - d, iu - Q["s_min"] * le))
            if 0.312 / Q["manning"] * d ** (8 / 3) * math.sqrt(max((iu - idn) / le, 1e-6)) * 1000 * min(kq, 1 / 1.1) >= qext(qn(o)):
                break
        em = dict(long=le, viv=0.0, acum=qn(o), d=d, iu=iu, idn=idn, zu=z(o), zd=zf, cruza=LineString([nodos[o]["xy"], pt]).intersects(UL),
                  fed=_en_federal(E, LineString([nodos[o]["xy"], pt])) if E["ptar"] else 0.0, entrega=not E["ptar"])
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
    em["obs"] = [x for x in em["obs"] if x != "separacion entre pozos"]  # el emisor largo lleva pozos de paso (abajo), no se parte
    # cruces de la red sanitaria con la de agua potable (cada uno con la profundidad del lomo del tubo sanitario)
    cruces = []
    lineas = [(segs[r["seg"]]["id"], segs[r["seg"]]["geom"], r, nk(segs[r["seg"]]["geom"].coords[0]) == r["up"]) for r in rows]
    if E["ptar"]:
        lineas.append(("EM-01", LineString([nodos[o]["xy"], pt]), em, True))
    for tid, g, r, ini in lineas:
        r["fed"] = r.get("fed", _en_federal(E, g))
        for aid, ga in apl:
            if (dap and aid not in dap) or not g.intersects(ga):  # solo las tuberias de agua que si se construyen
                continue
            it = g.intersection(ga)
            for q in [x for x in (getattr(it, "geoms", [it])) if x.geom_type == "Point"]:
                if any(math.dist(c["xy"], (q.x, q.y)) < 0.6 for c in cruces):
                    continue
                f = g.project(q) / max(g.length, 1e-6)
                f = f if ini else 1 - f
                lomo = r["iu"] + (r["idn"] - r["iu"]) * f + r["d"]
                cruces.append(dict(xy=(q.x, q.y), ds=tid, ap=aid, lomo=lomo, prof=_r2(r["zu"] + (r["zd"] - r["zu"]) * f - lomo)))
    for i, c in enumerate(sorted(cruces, key=lambda c: (-c["xy"][1], c["xy"][0]))):
        c["id"] = "X-%02d" % (i + 1)
    cruces.sort(key=lambda c: c["id"])
    E["_cruces_ap_ds"] = cruces  # el plano y la memoria de agua potable los leen de aqui
    E["_ds_diam"] = {segs[r["seg"]]["id"]: r["d"] for r in rows if segs[r["seg"]]["via"] >= 0}
    for c in carc:
        c["viv"] = qn(c["nodo"])
        c["desc"] = "EM-01" if c["dest"] == o else (segs[nxt[c["dest"]][1]]["id"] if nxt.get(c["dest"]) else cid.get(c["dest"], ""))
        c["fondo"] = min(mi.get(c["nodo"], 1e9), z(c["nodo"]) - Q["colchon"] - 0.2) - 1.5
        c["desnivel"] = z(c["dest"]) - c["fondo"]
        hid_carcamo(Q, c)
    act = {o} | {r["up"] for r in rows} | {r["dn"] for r in rows} | {c["nodo"] for c in carc} | {c["dest"] for c in carc}
    pozos = sorted(act, key=lambda k: (-round(nodos[k]["xy"][1], 1), nodos[k]["xy"][0]))  # solo los pozos que tienen tuberia
    for i, k in enumerate(pozos):  # numeracion corrida de los pozos que existen, de norte a sur (PV-01, PV-02, ...)
        nodos[k]["pv"] = i + 1
    # pozos de paso del emisor: a cada sep_pozos_max como maximo, con la rasante del terreno natural y la plantilla del emisor
    npz = max(0, math.ceil(em["long"] / Q["sep_pozos_max"]) - 1) if E["ptar"] else 0
    xo, yo = nodos[o]["xy"][:2]
    em["pozos"], em["pozos_int"] = [], npz
    terr = lambda f: (zdem(E, xo + (pt[0] - xo) * f, yo + (pt[1] - yo) * f) if E.get("dem") else None) or (z(o) + (zf - z(o)) * f)
    fed_ = E.get("fed")
    lib = [g_ for g_ in np.linspace(0.02, 0.98, 97) if fed_ is None or fed_.is_empty or not fed_.buffer(2.0).contains(Point(xo + (pt[0] - xo) * g_, yo + (pt[1] - yo) * g_))]
    fuera_ = lambda f: float(min(lib, key=lambda g_: abs(g_ - f))) if lib else f  # el pozo de paso no se construye dentro de la zona federal: se corre al borde
    ff = sorted({fuera_((j + 1) / (npz + 1)) for j in range(npz)})
    for _ in range(6):  # si al correrlos queda un claro mayor que la separacion maxima, se agrega otro pozo
        fs = [0.0] + ff + [1.0]
        j = max(range(len(fs) - 1), key=lambda i: fs[i + 1] - fs[i])
        nf = fuera_((fs[j] + fs[j + 1]) / 2)
        if not npz or (fs[j + 1] - fs[j]) * em["long"] <= Q["sep_pozos_max"] + 1e-6 or any(abs(nf - x) < 0.03 for x in fs):
            break
        ff = sorted(ff + [nf])
    em["pozos_int"] = len(ff)
    for j, f in enumerate(ff):
        em["pozos"].append(dict(pv=len(pozos) + j + 1, xy=(xo + (pt[0] - xo) * f, yo + (pt[1] - yo) * f), zr=terr(f), inv=_cm(em["iu"] + (em["idn"] - em["iu"]) * f)))
    fs = [0.0] + [math.dist(z_["xy"], (xo, yo)) / max(em["long"], 1e-6) for z_ in em["pozos"]] + [1.0]
    em["tramo_max"] = max(b_ - a_ for a_, b_ in zip(fs, fs[1:])) * em["long"] if E["ptar"] else 0.0  # mayor distancia entre pozos a lo largo del emisor
    em["colchon_min"] = min(terr(f) - (em["iu"] + (em["idn"] - em["iu"]) * f) - em["d"] for f in np.linspace(0, 1, max(2, int(em["long"] / 5) + 1))) if E["ptar"] else Q["colchon"]
    sal = {}
    for r in rows:
        sal[r["up"]] = sal.get(r["up"], 0) + 1
    return dict(rows=sorted(rows, key=lambda r: segs[r["seg"]]["id"]), salida=o, ptar=pt, inv=mi, carc=carc, em=em, total=sum(s["viv"] for s in segs), pozos=pozos,
                cortes=cortes, dos_salidas=sum(1 for v in sal.values() if v > 1), cruces=cruces, fed=sum(r.get("fed", 0.0) for r in rows) + em["fed"])


def _rotulo(pl, g, txt, h, capa, d=3.2, capa_flecha=None, k=2.0, f=0.5):
    """Etiqueta de un tramo a un lado de la linea (separada en perpendicular, nunca encima del tubo) y, si se pide,
    flecha del sentido del flujo (el de g) del otro lado."""
    m = g.interpolate(f, normalized=True)
    a, b = g.interpolate(f - 0.05, normalized=True), g.interpolate(f + 0.05, normalized=True)
    t = np.array([b.x - a.x, b.y - a.y]); t /= (np.linalg.norm(t) + 1e-9)
    rot = math.degrees(math.atan2(t[1], t[0]))
    rot = rot - 180 if rot > 90 else (rot + 180 if rot < -90 else rot)
    n = np.array([-math.sin(math.radians(rot)), math.cos(math.radians(rot))])  # hacia arriba del renglon de texto
    pl.texto(txt, m.x + n[0] * d, m.y + n[1] * d, h, capa, rot=rot)
    if capa_flecha:
        c = np.array([m.x, m.y]) - n * (d * 0.75)
        q = np.array([-t[1], t[0]])
        pl.linea([tuple(c - t * k + q * 0.4 * k), tuple(c + t * k), tuple(c - t * k - q * 0.4 * k)], capa_flecha)
        pl.linea([tuple(c - t * k * 1.8), tuple(c + t * k)], capa_flecha)


def _junto(x, y, w, h, obst, r=2.2, ocup=None):
    """Donde poner la etiqueta de un punto (ancho w, alto h): de las cuatro esquinas, la que queda mas lejos de las lineas obst.
    Devuelve (x, y, alineacion) del centro del renglon."""
    from shapely.geometry import box
    mejor = None
    for rr in (r, 2.0 * r, 3.2 * r):  # primero cerca; si ahi estorba una linea, mas lejos
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1), (1, 0), (-1, 0)):
            cx, cy = x + sx * rr, y + sy * (rr * 0.6 + h / 2 if sy else 0.0)
            b = box(min(cx, cx + sx * w), cy - h / 2, max(cx, cx + sx * w), cy + h / 2)
            dd = obst.distance(b) if obst is not None and not obst.is_empty else 9.0
            if ocup:  # etiquetas ya puestas: tampoco se enciman entre si
                dd = min([dd] + [o_.distance(b) for o_ in ocup])
            val = min(dd, 1.2) - 0.03 * rr
            if mejor is None or val > mejor[0] + 1e-6:
                mejor = (val, cx, cy, "ML" if sx > 0 else "MR", b)
    if ocup is not None:
        ocup.append(mejor[4])
    return mejor[1:4]


def _adentro(E, x, y, dx=5.0, dy=6.5):
    """Donde anclar un letrero largo junto a (x, y) para que crezca hacia el interior del predio: (x, y, alineacion)."""
    c = E["site"].centroid
    return (x - dx, "MR") if x > c.x else (x + dx, "ML"), (y - dy if y > c.y else y + dy)


def _marca_cruce(pl, x, y, capa, r=1.1):
    pl.linea([(x - r, y), (x, y + r), (x + r, y), (x, y - r)], capa, True)


def ver_cruces(E, Q, segs, A):
    """Cruces agua potable - drenaje con su verificacion vertical: el agua va arriba y la separacion libre entre la plantilla del
    tubo de agua (colchon_ap + diametro) y el lomo del tubo sanitario debe ser al menos sep_v_ap_ds. Mismo redondeo que el Excel."""
    da = {segs[r["seg"]]["id"]: r["d"] for r in A["rows"]}
    out = []
    for c in E.get("_cruces_ap_ds") or []:
        d = da.get(c["ap"], Q["diam_ap"][0])
        pa = _r2(Q["colchon_ap"] + d)
        sv = _r2(c["prof"] - pa)
        out.append(dict(c, d_ap=d, prof_ap=pa, sep=sv, ok=sv >= Q["sep_v_ap_ds"]))
    return out


def sep_horizontal(E, Q, segs, A):
    """Por tramo de agua: distancia entre ejes al drenaje de su calle, diametro de ese drenaje y separacion libre entre paños."""
    dd = E.get("_ds_diam") or {}
    out = {}
    for r in A["rows"]:
        sid = segs[r["seg"]]["id"]
        dds = max([d for k, d in dd.items() if k == sid or (k.startswith(sid) and set(k[len(sid):]) <= {"a", "b"})] or [0.0])
        eje = _r2(A["OFF"][sid])
        out[sid] = dict(eje=eje, dds=dds, libre=_r2(eje - r["d"] / 2 - dds / 2) if dds else None)
    return out


def plano_ds(E, ent, base, Q, nodos, segs, D):
    pl = Plano("DS-01", "RED DE DRENAJE SANITARIO", E, ent)
    for n, c in (("DS-TUBERIA", 30), ("DS-POZO", 1), ("DS-TEXTO", 30), ("DS-FLECHA", 1), ("DS-EMISOR", 6), ("DS-IMPULSION", 6), ("DS-COLECTOR-FRANJA", 3), ("DS-CARCAMO", 5), ("DS-DESCARGA", 9), ("DS-CRUCE-AP", 5), ("DS-ZONA-FEDERAL", 1), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.simb.update({"DS-CRUCE-AP": "Cruce con la red de agua potable", "DS-ZONA-FEDERAL": "Tuberia dentro de zona federal", "DS-TEXTO": ""})
    pl.base()
    xs, ys = nodos[D["salida"]]["xy"][:2]
    em = D["em"]
    gem = LineString([(xs, ys), D["ptar"]]) if not em.get("entrega") else None
    red_g = unary_union([segs[r["seg"]]["geom"] for r in D["rows"]] + ([gem] if gem is not None else []))
    ocup = []
    for r in D["rows"]:
        s = segs[r["seg"]]
        g = s["geom"] if nk(s["geom"].coords[0]) == r["up"] else LineString(list(s["geom"].coords)[::-1])
        pl.linea(g.coords, "DS-TUBERIA" if s["via"] >= 0 else "DS-COLECTOR-FRANJA")
        _rotulo(pl, g, "%s  %d cm  L=%.1f  S=%.1f%s" % (s["id"], round(r["d"] * 100), s["long"], 1000 * r["s"], "  REVISAR" if r["obs"] else ""), 1.4, "DS-TEXTO", capa_flecha="DS-FLECHA")
    for l in E["lotes"]:
        c = l["geom"].representative_point()
        gc = segs[l["seg"]].get("geom_calle", segs[l["seg"]]["geom"])  # eje de la calle del lote
        q0 = gc.interpolate(gc.project(c))
        q = nearest_points(red_g, q0)[0] if red_g.distance(q0) < 4.0 else q0  # la descarga llega al tubo, que es recto entre pozos
        e_ = nearest_points(l["geom"], q)[0]
        v = np.array([e_.x - q.x, e_.y - q.y]); n_ = np.linalg.norm(v) + 1e-9
        pl.linea([(q.x, q.y), (q.x + v[0] * (n_ + 0.6) / n_, q.y + v[1] * (n_ + 0.6) / n_)], "DS-DESCARGA")  # descarga domiciliaria hasta el paramento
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
        cota = "T %.2f / P %.2f" % (nodos[k]["zr"], iv)
        tx, ty, al = _junto(x, y, caja_texto(cota, 0, 0, 1.1, "ML")[2], 3.4, red_g, ocup=ocup)
        pl.texto(pvn(nodos, k), tx, ty + 0.95, 1.4, "DS-POZO", al)
        pl.texto(cota, tx, ty - 0.95, 1.1, "DS-POZO", al)
        tipo = tipo_pozo(Q, k in cn, h, max([r["idn"] - iv for r in D["rows"] if r["dn"] == k] or [0.0]), nodos[k].get("cabeza"))
        filas.append([pvn(nodos, k), float(x), float(y), float(nodos[k]["zr"]), float(iv), float(h), tipo])
    for z_ in em.get("pozos", []):  # pozos de paso del emisor
        x, y = z_["xy"]
        h = z_["zr"] - z_["inv"]
        pmax = max(pmax, h); hond += h > Q["prof_max"]
        pl.circ(x, y, 1.2, "DS-POZO")
        cota = "T %.2f / P %.2f" % (z_["zr"], z_["inv"])
        tx, ty, al = _junto(x, y, caja_texto(cota, 0, 0, 1.1, "ML")[2], 3.4, red_g, ocup=ocup)
        pl.texto("PV-%02d" % z_["pv"], tx, ty + 0.95, 1.4, "DS-POZO", al)
        pl.texto(cota, tx, ty - 0.95, 1.1, "DS-POZO", al)
        filas.append(["PV-%02d" % z_["pv"], float(x), float(y), float(z_["zr"]), float(z_["inv"]), float(h), "de paso en el emisor" if h <= Q["prof_max"] else "especial por profundidad"])
    for c in D["carc"]:
        x, y = nodos[c["nodo"]]["xy"]
        pl.linea([(x - 3, y - 3), (x + 3, y - 3), (x + 3, y + 3), (x - 3, y + 3)], "DS-CARCAMO", True)
        pl.texto("%s  carcamo de bombeo  Qb=%.2f l/s  impulsion %d mm" % (c["id"], c["qb"], round(c["d"] * 1000)), x, y - 5, 1.6, "DS-CARCAMO")
        for i in c["cam"]:
            pl.linea(lado(segs[i]["geom"], 1.6).coords, "DS-IMPULSION")
        xd, yd = nodos[c["dest"]]["xy"]
        pl.texto("llega %s" % c["id"], xd - 2.5, yd - 2.5, 1.0, "DS-IMPULSION", "MR")
    if gem is not None:
        pl.linea([(xs, ys), D["ptar"]], "DS-EMISOR")
        _rotulo(pl, gem, "EM-01 emisor  %d cm  L=%.1f  S=%.1f%s" % (round(em["d"] * 100), em["long"], 1000 * em["s"], "  REVISAR" if em["obs"] else ""), 1.5, "DS-EMISOR", d=3.4, capa_flecha="DS-EMISOR",
                f=0.5 if em["long"] < 60 else 0.25)
        pl.texto("llega a planta: T %.2f / P %.2f" % (em["zd"], em["idn"]), D["ptar"][0], D["ptar"][1] - 3.0, 1.1, "DS-EMISOR")
    else:  # sin planta: el ultimo pozo es el punto de entrega
        pl.linea([(xs - 3.2, ys - 3.2), (xs + 3.2, ys - 3.2), (xs + 3.2, ys + 3.2), (xs - 3.2, ys + 3.2)], "DS-EMISOR", True)
        et = "PUNTO DE ENTREGA %s: Q max. ext. %.2f l/s, plantilla %.2f" % (pvn(nodos, D["salida"]), em["qext"], em["iu"])
        (tx, al), ty = _adentro(E, xs, ys, 5.0, 7.0)
        from shapely.geometry import box as _box
        w_ = caja_texto(et, 0, 0, 1.4, "ML")[2]
        ocup.append(_box(min(tx, tx + (w_ if al == "ML" else -w_)), ty - 2.2, max(tx, tx + (w_ if al == "ML" else -w_)), ty + 2.0))
        pl.texto(et, tx, ty + 1.0, 1.4, "DS-EMISOR", al)
        pl.texto("colector municipal por definir con el organismo operador", tx, ty - 1.2, 1.2, "DS-EMISOR", al)
    fed = E.get("fed")
    if D.get("fed", 0.0) > 0.05 and fed is not None and not fed.is_empty:  # nunca sobre zona federal sin declararlo
        for tid, g in [(segs[r["seg"]]["id"], segs[r["seg"]]["geom"]) for r in D["rows"] if r.get("fed", 0.0) > 0.05] + ([("EM-01", gem)] if em["fed"] > 0.05 and gem is not None else []):
            c = g.intersection(fed).centroid
            pl.circ(c.x, c.y, 4.0, "DS-ZONA-FEDERAL")
            pl.texto("%s CRUZA ZONA FEDERAL (%.1f m): requiere permiso de CONAGUA" % (tid, g.intersection(fed).length), c.x + 6.0, c.y, 1.5, "DS-ZONA-FEDERAL", "ML")
    for c in D.get("cruces", []):
        _marca_cruce(pl, c["xy"][0], c["xy"][1], "DS-CRUCE-AP")
    Lt = sum(segs[r["seg"]]["long"] for r in D["rows"])
    rev = [r for r in D["rows"] + [D["em"]] if r["obs"]]
    f = [["RESUMEN DE LA RED SANITARIA"], ["CONCEPTO", "VALOR"], ["Viviendas equivalentes (lotes + comercio y casa club convertidos)", float(D["total"])],
         ["Poblacion de proyecto (hab)", int(_pob(Q, D["total"]))], ["Atarjeas y colectores por vialidad (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] >= 0))],
         ["Colector por franja de servicio en area de cesion (m)", float(sum(segs[r["seg"]]["long"] for r in D["rows"] if segs[r["seg"]]["via"] < 0))], ["Emisor a la planta (m)", float(D["em"]["long"])] if gem is not None else ["Punto de entrega al colector municipal (por definir)", pvn(nodos, D["salida"])],
         ["Pozos de visita", len(D["pozos"]) + len(em.get("pozos", []))], ["Descargas domiciliarias", len(E["lotes"])], ["Carcamos de bombeo", len(D["carc"])],
         ["Lineas a presion (m)", float(sum(c["long"] for c in D["carc"]))], ["Profundidad maxima de pozo (m)", float(pmax)], ["Pozos con mas de %.1f m" % Q["prof_max"], int(hond)],
         ["Tramos por REVISAR (llenado, velocidad, profundidad o separacion)", len(rev)], ["Pozos con dos salidas", int(D["dos_salidas"])],
         ["Separacion maxima entre pozos (m), limite %.0f" % Q["sep_pozos_max"], float(max(segs[r["seg"]]["long"] for r in D["rows"]))],
         ["Pozos de paso en el emisor (incluidos en el cuadro)", int(em["pozos_int"])],
         ["Colchon minimo del emisor bajo el terreno natural (m)", float(em["colchon_min"])] if gem is not None else ["Viviendas entregadas al colector municipal", float(em["acum"])],
         ["Cruces con la red de agua potable", len(D.get("cruces", []))],
         ["Profundidad minima del lomo sanitario en los cruces (m)", float(min([c["prof"] for c in D.get("cruces", [])] or [0.0]))],
         ["Red dentro de zona federal (m)", float(D.get("fed", 0.0))]]
    for d in sorted({r["d"] for r in D["rows"]}):
        f.append(["Tuberia de %d cm (m)" % round(d * 100), float(sum(segs[r["seg"]]["long"] for r in D["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    pob = _pob(Q, D["total"])
    qm = pob * Q["dotacion"] * Q["aportacion"] / 86400.0
    M = 3.8 if pob < 1000 else max(2.17, 1 + 14 / (4 + math.sqrt(pob / 1000)))
    dp = [["DATOS DE PROYECTO"], ["CONCEPTO", "VALOR"], ["Viviendas equivalentes (viv)", float(D["total"])], ["Densidad de poblacion (hab/viv)", float(Q["hab_viv"])], ["Poblacion (hab)", int(pob)],
          ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Aportacion, %d %% de la dotacion (l/hab/dia)" % round(100 * Q["aportacion"]), float(Q["dotacion"] * Q["aportacion"])],
          ["Sistema", "Separado"], ["Formulas", "Harmon y Manning"], ["Coeficiente de variacion (Harmon)", float(M)], ["Coeficiente de seguridad", float(Q["seguridad"])],
          ["Velocidad maxima a gasto maximo extraordinario (m/s)", float(max(r["vext"] for r in D["rows"]))], ["Velocidad minima a gasto minimo (m/s)", float(min(r["vmin"] for r in D["rows"]))],
          ["Llenado maximo y/D a gasto maximo extraordinario", float(max(r["yext"] for r in D["rows"]))],
          ["Limites: y/D <= %.2f, V >= %.2f y V <= %.2f m/s" % (Q["llenado_max"], Q["v_min_ds"], Q["v_max_ds"]), "supuesto"], ["Gasto medio (l/s)", float(qm)],
          ["Gasto minimo (l/s)", float(max(Q["q_min"], 0.5 * qm))], ["Gasto maximo instantaneo (l/s)", float(qm * M)], ["Gasto maximo extraordinario (l/s)", float(qm * M * Q["seguridad"])],
          ["Material", "PVC serie 20 metrico"], ["Coeficiente de rugosidad (Manning)", float(Q["manning"])], ["Longitud de la red (m)", float(Lt)], ["Sistema de conduccion", "Gravedad" if not D["carc"] else "Gravedad con %d carcamos" % len(D["carc"])],
          ["Sitio de vertido", "Planta de tratamiento"] if E.get("ptar") else ["Sitio de vertido (punto por definir con el organismo operador)", "Colector municipal"]]
    y = pl.tabla(x0, y - 12, dp, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Atarjeas de PVC serie 20 metrico de %d cm de diametro minimo; etiqueta de tramo: diametro (cm) - longitud (m) - pendiente (milesimas)." % round(Q["diam_ds"][0] * 100),
        "2. Descargas domiciliarias de PVC serie 20 de 15 cm con silleta y codo de 45 grados de 15 x 25 cm.",
        "3. Pozos de visita tipo comun hasta %.2f m; con caida donde la llegada queda mas de %.2f m arriba de la plantilla (supuesto a confirmar)." % (Q["prof_max"], Q["caida_pozo"]),
        "4. Colchon minimo de %.2f m sobre el lomo del tubo. Plantilla de material de banco y acostillado compactado al 90 %%." % Q["colchon"],
        "5. Toda la red corre por vialidad o por la franja de servicio en area de cesion; ninguna linea cruza lotes." if not em["cruza"] else
        "5. La red corre por vialidad o por area de cesion, PERO EL EMISOR CRUZA LOTES: debe reubicarse la planta o el trazo del emisor.",
        "6. Solo se dibujan los tramos que conducen gasto. Cada pozo tiene una sola salida; el tramo que nace en un cruce arranca en su cabeza de atarjea.",
        "    La tuberia es recta entre pozos: en calle curva se intercala un pozo donde el eje se separa mas de %.2f m de la recta (tramos a y b)." % Q["flecha_max_ds"],
        "7. Los tramos marcados REVISAR rebasan un limite de llenado, velocidad, profundidad o separacion entre pozos (ver memoria); los limites son supuestos a confirmar.",
        "8. Rombo = cruce con la red de agua potable (%d): el agua pasa por arriba; la separacion vertical de cada cruce se revisa en el plano AP-01 y en la memoria." % len(D.get("cruces", [])),
        "9. Separacion maxima entre pozos de %.0f m (supuesto a confirmar)%s." % (Q["sep_pozos_max"], "; el emisor mide %.1f m y lleva %d pozo(s) de paso fuera de la zona federal, dibujados y en el cuadro (claro mayor %.1f m)" % (em["long"], em["pozos_int"], em["tramo_max"]) if em["pozos_int"] else ""),
        ("10. EL EMISOR CRUZA %.1f m DE ZONA FEDERAL DEL CAUCE: requiere permiso de CONAGUA y proyecto del cruce (encamisado o sifon)." % em["fed"]) if em["fed"] > 0.05 else
        "10. Ninguna tuberia sanitaria queda dentro de zona federal." if D.get("fed", 0.0) <= 0.05 else "10. Hay %.1f m de red dentro de zona federal: requiere permiso de CONAGUA." % D["fed"],
        ("11. SIN PLANTA DE TRATAMIENTO: la red entrega en %s, su pozo mas bajo fuera de zona federal. El colector municipal y su punto de conexion estan por definir" % pvn(nodos, D["salida"])) if gem is None else
        ("11. Colchon minimo del emisor bajo el terreno natural: %.2f m%s." % (em["colchon_min"], " (MENOR AL MINIMO: proteger el tubo o profundizarlo)" if em["colchon_min"] < Q["colchon"] - 0.005 else "")),
        "    con el organismo operador; sin esa factibilidad la red no tiene sitio de vertido." if gem is None else "    Junto a cada pozo: T = rasante, P = plantilla. Etiqueta de tramo: diametro (cm), longitud (m), pendiente (milesimas)."])
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 30, 30, 24, 52], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_DS-01_drenaje_sanitario")
    return dict(pozos=len(D["pozos"]) + len(em.get("pozos", [])), sitio_de_vertido="planta de tratamiento" if gem is not None else "colector municipal por definir (entrega en %s)" % pvn(nodos, D["salida"]),
                emisor_colchon_min=float(em["colchon_min"]), tramos=len(D["rows"]), revisar=len(rev), dos_salidas=int(D["dos_salidas"]), cortes_por_profundidad=len(D["cortes"]), long=Lt, pmax=pmax, hondos=int(hond), carcamos=len(D["carc"]), impulsion=sum(c["long"] for c in D["carc"]), emisor_cruza_lotes=bool(D["em"]["cruza"]),
                en_zona_federal=float(D.get("fed", 0.0)), cruces_agua=len(D.get("cruces", [])), pozos_intermedios_emisor=int(em["pozos_int"]))


# ------------------------------------------------------------------ agua potable
def calc_ap(E, Q, nodos, segs, ady):
    """Red abierta por las calles, alimentada por gravedad desde un tanque junto al punto mas alto (o, si no hay donde ponerlo
    fuera de lotes y vialidad, desde un punto de conexion a la red municipal en ese crucero).
    Se revisan dos condiciones: dinamica (gasto maximo horario, gobierna la presion minima) y estatica (sin gasto, toda la
    zona a la cota de la fuente o de la reductora, gobierna la presion maxima). Donde la presion estatica rebasaria la maxima
    se coloca una valvula reductora de presion (VRP) al inicio del tramo, y de ahi hacia abajo la piezometrica parte de la
    presion de salida de la valvula. Los tramos que llevan agua de la fuente a un hidrante son al menos de hidrante_diam."""
    G, C, OFF = ap_red(E, Q, nodos, segs)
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

    # hidrantes contra incendio (verificacion declarada): ningun crucero queda a mas de media separacion, medida sobre la red, de un hidrante
    def alcance(src):
        dd, pq = {src: 0.0}, [(0.0, src)]
        while pq:
            d_, u_ = heapq.heappop(pq)
            if d_ > dd.get(u_, 1e18) or d_ > Q["hidrante_sep"] / 2:
                continue
            for w, i in ady.get(u_, []):
                if d_ + segs[i]["long"] < dd.get(w, 1e18):
                    dd[w] = d_ + segs[i]["long"]; heapq.heappush(pq, (dd[w], w))
        return {k for k, v in dd.items() if v <= Q["hidrante_sep"] / 2 + 1e-6}

    rows = {i: r for i, r in rows.items() if acum[i] > 1e-9}  # un tramo sin viviendas aguas abajo no conduce nada: no se construye
    activos = {fu} | {r["up"] for r in rows.values()} | {r["dn"] for r in rows.values()}
    lleg = {r["dn"]: r for r in rows.values() if not r.get("cierre")}
    sale = {}
    for r in sorted(rows.values(), key=lambda r: -acum[r["seg"]]):
        sale.setdefault(r["up"], r)
    cub, hid, dmin = set(), [], {}
    for k in sorted(activos, key=lambda k: -dist[k]):
        if k in cub or not (lleg.get(k) or sale.get(k)):
            continue
        h, rec = k, 0.0
        while padre.get(h) and rec + segs[padre[h][1]]["long"] <= Q["hidrante_sep"] / 2:
            rec += segs[padre[h][1]]["long"]; h = padre[h][0]
        cub |= alcance(h) | {k}
        ra = lleg.get(h) or sale.get(h)
        hid.append(dict(nodo=h, alim=ra["seg"], tanque=h not in lleg))
        dmin[ra["seg"]] = Q["hidrante_diam"]
        w = h
        while padre.get(w):  # de la fuente al hidrante, toda la ruta lleva el diametro minimo de hidrante
            dmin[padre[w][1]] = Q["hidrante_diam"]; w = padre[w][0]
    zc = lambda k: _r2(nodos[k]["zr"])  # cotas, gastos y perdidas al centesimo, como en la hoja AGUA_POTABLE del Excel
    h0 = _r2(zc(fu) + Q["carga_fuente"])
    piez, est, zona, nz = {fu: h0}, {fu: h0}, {fu: 1}, 1
    for r in sorted(rows.values(), key=clave):
        q = _pob(Q, acum[r["seg"]]) * Q["dotacion"] * Q["cvd"] * Q["cvh"] / 86400.0 / 1000.0
        cand = [x for x in Q["diam_ap"] if x >= dmin.get(r["seg"], 0.0) - 1e-9] or Q["diam_ap"][-1:]
        d = next((x for x in cand if q / (math.pi * x * x / 4) <= Q["v_ap"]), cand[-1])
        q = _r2(q * 1000) / 1000
        hf = _r2(10.674 * q ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * _r2(segs[r["seg"]]["long"]))
        he, hd, zn = est[r["up"]], piez[r["up"]], zona[r["up"]]
        vrp = he - zc(r["dn"]) > Q["pres_max"] and zc(r["up"]) + Q["vrp_salida"] < he
        if vrp:  # la valvula fija la piezometrica aguas abajo, con gasto y sin gasto
            he = zc(r["up"]) + Q["vrp_salida"]
            hd = min(hd, he)
            nz += 1; zn = nz
        if not r.get("cierre"):
            piez[r["dn"]], est[r["dn"]], zona[r["dn"]] = _r2(hd - hf), he, zn
        r.update(d=d, q=q * 1000, hf=hf, acum=acum[r["seg"]], viv=segs[r["seg"]]["viv"], vrp=vrp, zona=zn, he=he, hd=hd, hidr=r["seg"] in dmin,
                 pres=_r2(hd - hf - zc(r["dn"])), pest=_r2(he - zc(r["dn"])))
    for r in rows.values():  # un tramo de cierre no puede unir dos zonas de presion: su extremo lleva tapa ciega o valvula cerrada
        r["limite"] = bool(r.get("cierre")) and zona.get(r["dn"]) != r["zona"]
    # hidrante: en la banqueta del lado de la tuberia, a unos metros del crucero (no cae sobre el crucero ni sobre el pozo de visita del eje)
    for h in hid:
        ra = rows[h["alim"]]
        sg = segs[ra["seg"]]
        g = G[sg["id"]]
        if (sg["b"] == h["nodo"]):
            g = LineString(list(g.coords)[::-1])  # g arranca en el crucero del hidrante
        v = E["vias"][sg["via"]]
        banq = E["P"]["colectora" if v.get("tipo") == "C" else "local"].get("banqueta", 1.2)
        q_ = g.interpolate(min(9.0, 0.35 * g.length))
        e_ = sg["geom"].interpolate(sg["geom"].project(q_))
        u = np.array([q_.x - e_.x, q_.y - e_.y]); u /= (np.linalg.norm(u) + 1e-9)
        dl = max(v.get("R", 10.0) / 2.0 - banq / 2.0, OFF[sg["id"]] + 0.8)
        h.update(xy=(e_.x + u[0] * dl, e_.y + u[1] * dl), toma=(q_.x, q_.y), d=ra["d"], pres=_r2(piez[h["nodo"]] - zc(h["nodo"])),
                 obs=["diametro"] if ra["d"] < Q["hidrante_diam"] - 1e-9 else [])
    hid.sort(key=lambda h: (-round(h["xy"][1], 1), h["xy"][0]))
    for i, h in enumerate(hid):
        h["id"] = "H-%02d" % (i + 1)
    # fuente: tanque en area de cesion o de infraestructura junto al punto alto, con su linea de alimentacion; si no hay donde, punto de conexion
    UL = unary_union([l["geom"] for l in E["lotes"]]).buffer(-0.3)
    total = sum(s_["viv"] for s_ in segs)
    qt = _r2(_pob(Q, total) * Q["dotacion"] * Q["cvd"] * Q["cvh"] / 86400.0)
    tq, cf = None, Point(C[fu])
    fed = E.get("fed")
    for tipo, g in [("area de infraestructura", x) for x in (E.get("inu") or [])] + [("area de cesion", x) for x in (E.get("acd") or [])]:
        if g.is_empty or g.area < 80.0 or (fed is not None and not fed.is_empty and g.intersects(fed)):
            continue
        dentro = g.buffer(-4.5)
        if dentro.is_empty:
            continue
        p_ = nearest_points(dentro, cf)[0]
        ln = LineString([(p_.x, p_.y), C[fu]])
        if ln.length > 120.0 or ln.intersects(UL):
            continue
        if tq is None or ln.length < tq["long"] - 1e-6:
            tq = dict(xy=(p_.x, p_.y), tipo=tipo, long=ln.length, geom=ln)
    if tq:
        cand = [x for x in Q["diam_ap"] if x >= (Q["hidrante_diam"] if hid else 0.0) - 1e-9] or Q["diam_ap"][-1:]
        d = next((x for x in cand if qt / 1000 / (math.pi * x * x / 4) <= Q["v_ap"]), cand[-1])
        hf = _r2(10.674 * (qt / 1000) ** 1.852 / (Q["hw_c"] ** 1.852 * d ** 4.871) * _r2(tq["long"]))
        zt = zdem(E, *tq["xy"]) if E.get("dem") else None
        tq.update(d=d, q=qt, hf=hf, v=_r2(qt / 1000 / (math.pi * d * d / 4)), zt=_r2(zt if zt is not None else zc(fu)), nivel=_r2(h0 + hf))
    return dict(rows=sorted(rows.values(), key=clave), fuente=fu, piez=piez, est=est, zona=zona, vrp=sum(1 for r in rows.values() if r["vrp"]),
                total=total, hid=hid, tanque=tq, qt=qt, G=G, C=C, OFF=OFF, activos=activos)


def plano_ap(E, ent, base, Q, nodos, segs, A):
    pl = Plano("AP-01", "RED DE AGUA POTABLE", E, ent)
    for n, c in (("AP-TUBERIA", 5), ("AP-TEXTO", 5), ("AP-CRUCERO", 4), ("AP-TANQUE", 1), ("AP-PRESION-ALTA", 1), ("AP-TOMA", 9), ("AP-VALVULA", 6), ("AP-HIDRANTE", 1), ("AP-CRUCE-DS", 30), ("AP-FLECHA", 4),
                 ("AP-ALIMENTACION", 6), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.simb.update({"AP-HIDRANTE": "Hidrante contra incendio (en banqueta)", "AP-CRUCE-DS": "Cruce con el drenaje sanitario", "AP-FLECHA": "Sentido del flujo", "AP-VALVULA": "Valvula reductora de presion (VRP)",
                    "AP-ALIMENTACION": "Linea de alimentacion del tanque a la red", "AP-TANQUE": "Tanque elevado" if A.get("tanque") else "Punto de conexion a la red municipal", "AP-PRESION-ALTA": "", "AP-TEXTO": ""})
    pl.base()
    G, C = A["G"], A["C"]
    red_g = unary_union([G[segs[r["seg"]]["id"]] for r in A["rows"]])
    tq = A.get("tanque")
    sh = sep_horizontal(E, Q, segs, A)
    for r in A["rows"]:
        s = segs[r["seg"]]
        g = G[s["id"]]
        pl.linea(g.coords, "AP-TUBERIA")
        if s["a"] != r["up"]:
            g = LineString(list(g.coords)[::-1])  # del crucero que alimenta al alimentado
        _rotulo(pl, g, '%s  %d mm  L=%.1f  Q=%.2f l/s' % (s["id"], round(r["d"] * 1000), s["long"], r["q"]), 1.4, "AP-TEXTO", capa_flecha="AP-FLECHA" if r["q"] > 0 else None, k=1.5)
        if r["vrp"]:  # valvula reductora al inicio del tramo, aguas abajo del crucero
            m = g.interpolate(min(8.0, 0.3 * g.length))
            pl.linea([(m.x - 1.5, m.y - 1.0), (m.x + 1.5, m.y + 1.0), (m.x + 1.5, m.y - 1.0), (m.x - 1.5, m.y + 1.0)], "AP-VALVULA", True)
            pl.texto("VRP  sale a %.0f mca" % Q["vrp_salida"], m.x, m.y - 3, 1.5, "AP-VALVULA")
        if r["limite"]:
            e_ = C[r["dn"]]
            pl.texto("tapa ciega (limite de zona de presion)", e_[0], e_[1] + 3, 1.2, "AP-VALVULA")
        if _en_federal(E, g) > 0.05:
            c_ = g.intersection(E["fed"]).centroid
            pl.texto("%s CRUZA ZONA FEDERAL: requiere permiso de CONAGUA" % s["id"], c_.x, c_.y - 4, 1.5, "AP-PRESION-ALTA")
    for l in E["lotes"]:  # toma: de la tuberia al paramento del lote
        ga = G[segs[l["seg"]]["id"]]
        c = l["geom"].representative_point()
        q = ga.interpolate(ga.project(c))
        e_ = nearest_points(l["geom"], q)[0]
        v = np.array([e_.x - q.x, e_.y - q.y]); n_ = np.linalg.norm(v) + 1e-9
        pl.linea([(q.x, q.y), (q.x + v[0] * (n_ + 0.6) / n_, q.y + v[1] * (n_ + 0.6) / n_)], "AP-TOMA")
    filas = [["CUADRO DE CRUCEROS"], ["CRUCERO", "X", "Y", "COTA (m)", "PIEZOMETRICA (m)", "PRESION (mca)", "P. ESTATICA (mca)", "PIEZAS / NOTA"]]
    fuera, pr, pe, ocup = 0, [], [], []
    hid = A.get("hid", [])
    for h in hid:  # hidrante en banqueta, con su derivacion desde la tuberia
        x, y = h["xy"]
        pl.linea([h["toma"], h["xy"]], "AP-HIDRANTE")
        pl.circ(x, y, 0.9, "AP-HIDRANTE"); pl.circ(x, y, 1.4, "AP-HIDRANTE")
        et = h["id"] + (" REVISAR" if h["obs"] else "")
        tx, ty, al = _junto(x, y, caja_texto(et, 0, 0, 1.3, "ML")[2], 1.6, red_g, r=2.2, ocup=ocup)
        pl.texto(et, tx, ty, 1.3, "AP-HIDRANTE", al)
    nota_f = "tanque elevado" if tq else "punto de conexion (fuente por definir)"
    for k in sorted(A["activos"], key=lambda k: nodos[k]["num"]):  # solo los cruceros con tuberia
        x, y = C[k]
        p = A["piez"].get(k, 0.0) - _r2(nodos[k]["zr"])
        ps = A["est"].get(k, 0.0) - _r2(nodos[k]["zr"])  # sin gasto: gobierna la presion maxima
        if k != A["fuente"] or len(nodos) == 1:  # la fuente no es un punto de servicio: su carga es un dato, no una presion de la red
            pr.append(p); pe.append(ps)
        mal = ps > Q["pres_max"] or p < Q["pres_min"]
        fuera += mal
        pl.circ(x, y, 0.8, "AP-CRUCERO")
        et = "C-%02d  %.1f mca" % (nodos[k]["num"], p)
        tx, ty, al = _junto(x, y, caja_texto(et, 0, 0, 1.3, "ML")[2], 1.6, red_g, r=2.6, ocup=ocup)
        pl.texto(et, tx, ty, 1.3, "AP-PRESION-ALTA" if mal else "AP-CRUCERO", al)
        nota = "conexion de la fuente: " + nota_f if k == A["fuente"] else ("presion estatica alta: REVISAR" if ps > Q["pres_max"] else ("presion baja: REVISAR" if p < Q["pres_min"] else ("zona %d, aguas abajo de VRP" % A["zona"][k] if A["zona"].get(k, 1) > 1 else "")))
        filas.append(["C-%02d" % nodos[k]["num"], float(x), float(y), float(nodos[k]["zr"]), float(A["piez"].get(k, 0.0)), float(p), float(ps), nota])
    bajas = [r for r in A["rows"] if r.get("cierre") and r["pres"] < Q["pres_min"]]  # el extremo de un tramo de cierre tambien se revisa
    fuera += len(bajas)
    cruces = ver_cruces(E, Q, segs, A)
    for c in cruces:
        _marca_cruce(pl, c["xy"][0], c["xy"][1], "AP-CRUCE-DS")
    crev = sum(1 for c in cruces if not c["ok"])
    fedap = sum(_en_federal(E, G[segs[r["seg"]]["id"]]) for r in A["rows"])
    dms = sorted({r["d"] for r in A["rows"]})
    hrev = sum(1 for h in hid if h["obs"])
    libres = [v["libre"] for v in sh.values() if v["libre"] is not None]
    x, y = C[A["fuente"]]
    h0 = A["piez"][A["fuente"]]
    if tq:  # tanque elevado en area de cesion o de infraestructura, fuera del arroyo, con su linea de alimentacion
        tx, ty = tq["xy"]
        pl.linea([(tx - 4, ty - 4), (tx + 4, ty - 4), (tx + 4, ty + 4), (tx - 4, ty + 4)], "AP-TANQUE", True)
        pl.linea([(tx - 4, ty - 4), (tx + 4, ty + 4)], "AP-TANQUE"); pl.linea([(tx - 4, ty + 4), (tx + 4, ty - 4)], "AP-TANQUE")
        pl.linea(tq["geom"].coords, "AP-ALIMENTACION")
        (ax, al), ay = _adentro(E, tx, ty, 5.5, 7.5)
        pl.texto("TANQUE ELEVADO en %s" % tq["tipo"], ax, ay + 1.3, 1.8, "AP-TANQUE", al)
        pl.texto("nivel minimo del agua %.2f  (terreno %.2f)" % (tq["nivel"], tq["zt"]), ax, ay - 1.3, 1.3, "AP-TANQUE", al)
        _rotulo(pl, tq["geom"], "LA-01  %d mm  L=%.1f  Q=%.2f l/s" % (round(tq["d"] * 1000), tq["long"], tq["q"]), 1.3, "AP-ALIMENTACION", d=2.4) if tq["long"] > 30 else None
    else:
        pl.linea([(x - 3.5, y - 3.0), (x + 3.5, y - 3.0), (x, y + 3.5)], "AP-TANQUE", True)
        (tx, al), ty = _adentro(E, x, y)
        pl.texto("CONEXION A LA RED MUNICIPAL (por definir)", tx, ty + 1.3, 1.8, "AP-TANQUE", al)
        pl.texto("carga piezometrica requerida %.2f" % h0, tx, ty - 1.3, 1.3, "AP-TANQUE", al)
    pob = _pob(Q, A["total"])
    qmed = pob * Q["dotacion"] / 86400.0
    Lt = sum(segs[r["seg"]]["long"] for r in A["rows"])
    f = [["RESUMEN DE LA RED DE AGUA POTABLE"], ["CONCEPTO", "VALOR"], ["Viviendas equivalentes (lotes + comercio y casa club convertidos)", float(A["total"])],
         ["Poblacion de proyecto (hab)", int(pob)], ["Dotacion (l/hab/dia)", float(Q["dotacion"])], ["Gasto medio diario (l/s)", float(qmed)],
         ["Gasto maximo diario (l/s)", float(qmed * Q["cvd"])], ["Gasto maximo horario (l/s)", float(qmed * Q["cvd"] * Q["cvh"])],
         ["Volumen de regulacion estimado (m3)", float(qmed * Q["cvd"] * 86.4 * 0.30)], ["Longitud de red (m)", float(Lt)], ["Tomas domiciliarias", len(E["lotes"])],
         ["Fuente (tanque en %s)" % tq["tipo"], "Tanque elevado"] if tq else ["Fuente (punto de conexion por definir)", "Red municipal"],
         ["Carga piezometrica en el crucero de conexion (m)", float(h0)]]
    if tq:
        f += [["Linea de alimentacion LA-01: longitud (m)", float(tq["long"])], ["Linea de alimentacion LA-01: diametro (mm)", int(round(tq["d"] * 1000))],
              ["Linea de alimentacion LA-01: perdida (m)", float(tq["hf"])], ["Nivel minimo del agua en el tanque (m)", float(tq["nivel"])],
              ["Altura del nivel minimo sobre el terreno del tanque (m)", float(_r2(tq["nivel"] - tq["zt"]))]]
    f += [["Presion dinamica minima / maxima (mca)", "%.1f / %.1f" % (min(pr), max(pr))], ["Presion estatica maxima, sin gasto (mca)", float(max(pe))],
          ["Valvulas reductoras de presion (VRP)", int(A["vrp"])], ["Zonas de presion", len(set(A["zona"].values()))],
          ["Cruceros fuera de %d-%d mca" % (Q["pres_min"], Q["pres_max"]), int(fuera)],
          ["Hidrantes contra incendio (separacion maxima %.0f m)" % Q["hidrante_sep"], len(hid)],
          ["Hidrantes por REVISAR (tuberia menor de %d mm)" % round(Q["hidrante_diam"] * 1000), int(hrev)],
          ["Distancia de la tuberia a la guarnicion (m)", float(Q["ap_dist_guarnicion"])],
          ["Separacion horizontal libre minima al drenaje (m), limite %.2f" % Q["sep_h_ap_ds"], float(min(libres)) if libres else "sin drenaje paralelo"],
          ["Cruces con la red de drenaje sanitario", len(cruces)],
          ["Cruces por REVISAR (separacion vertical menor de %.2f m)" % Q["sep_v_ap_ds"], int(crev)],
          ["Red dentro de zona federal (m)", float(fedap)]]
    for d in sorted({r["d"] for r in A["rows"]}):
        f.append(["Tuberia de %d mm (m)" % round(d * 1000), float(sum(segs[r["seg"]]["long"] for r in A["rows"] if r["d"] == d))])
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    y = pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Tuberia de agua potable de %s mm, elegida por tramo para no pasar de %.1f m/s; valvulas de seccionamiento en cada derivacion." % (", ".join("%d" % round(d * 1000) for d in dms), Q["v_ap"]),
        "2. Cada crucero se identifica con su numero y su carga disponible en mca; la cota piezometrica esta en el cuadro de cruceros. Solo se construyen los tramos con gasto.",
        "3. Piezas especiales de fierro fundido (cruz, tee, codo, reduccion, extremidad, junta Gibault) con atraque de concreto; cajas de valvulas tipo 1 y 2.",
        "4. La tuberia va en el arroyo, a %.2f m de la guarnicion, siempre del lado izquierdo del eje de la calle; el drenaje va al eje. Colchon de %.2f m (supuestos a confirmar)." % (Q["ap_dist_guarnicion"], Q["colchon_ap"]),
        "    Separacion horizontal libre minima agua - drenaje de %.2f m (supuesto); la menor del proyecto es de %s. Tomas domiciliarias de la tuberia a cada lote." % (Q["sep_h_ap_ds"], ("%.2f m" % min(libres)) if libres else "no aplica"),
        "5. VRP = valvula reductora de presion: se coloca donde la presion estatica (sin gasto) rebasaria la maxima; sale a %.0f mca (supuesto a confirmar)." % Q["vrp_salida"],
        "6. La presion maxima se revisa en condicion estatica y la minima en condicion dinamica con el gasto maximo horario.",
        "7. Hidrantes contra incendio (H) en banqueta: ningun crucero queda a mas de %.0f m de uno, medido sobre la red. Toda la tuberia de la fuente a cada hidrante es de %d mm" % (Q["hidrante_sep"] / 2, round(Q["hidrante_diam"] * 1000)),
        "    o mayor. La separacion y el diametro minimo son supuestos a confirmar con el organismo operador y Proteccion Civil. NO se reviso la red con gasto de incendio.",
        "8. Rombo = cruce con el drenaje sanitario (%d): el agua potable pasa por arriba y debe quedar %.2f m libres entre su plantilla y el lomo del drenaje (supuesto)." % (len(cruces), Q["sep_v_ap_ds"]),
        ("    %d cruces NO lo cumplen con el colchon de %.2f m: ahi el drenaje debe bajar o el agua protegerse (ver cuadro de cruces)." % (crev, Q["colchon_ap"])) if crev else "    Todos los cruces lo cumplen.",
        ("9. HAY %.1f m DE RED DENTRO DE ZONA FEDERAL: requiere permiso de CONAGUA." % fedap) if fedap > 0.05 else "9. Ninguna tuberia de agua potable queda dentro de zona federal.",
        ("10. Fuente supuesta: tanque elevado en %s junto al punto alto, con %.0f m de carga en el crucero de conexion. Falta la factibilidad del organismo operador." % (tq["tipo"], Q["carga_fuente"])) if tq else
        "10. No hay area de cesion o de infraestructura junto al punto alto para un tanque: la fuente es un punto de conexion a la red municipal que debe dar %.0f m de carga." % Q["carga_fuente"]])
    fh = [["HIDRANTES CONTRA INCENDIO (verificacion declarada)"], ["HIDRANTE", "CRUCERO", "TRAMO QUE LO ALIMENTA", "DIAMETRO (mm)", "PRESION (mca)", "ESTATUS"]]
    fh += [[h["id"], "C-%02d" % nodos[h["nodo"]]["num"], segs[h["alim"]]["id"], float(h["d"] * 1000), float(h["pres"]), "REVISAR: diametro" if h["obs"] else "CUMPLE"] for h in hid]
    y = pl.tabla(x0, y - 6, fh, [26, 26, 46, 34, 34, 44], "CUADRO", hf=5.0, ht=2.1)
    fc = [["CRUCES AGUA POTABLE - DRENAJE (verificacion declarada)"], ["CRUCE", "TRAMO AGUA", "TRAMO DRENAJE", "LOMO DRENAJE (m)", "PLANTILLA AGUA (m)", "SEP. VERTICAL (m)", "ESTATUS"]]
    fc += [[c["id"], c["ap"], c["ds"], float(c["prof"]), float(c["prof_ap"]), float(c["sep"]), "CUMPLE" if c["ok"] else "REVISAR"] for c in cruces]
    y = pl.tabla(x0, y - 6, fc, [20, 30, 34, 36, 38, 36, 30], "CUADRO", hf=5.0, ht=2.1)
    pl.tabla(x0, y - 6, filas, [20, 34, 36, 26, 34, 30, 34, 66], "CUADRO", hf=5.0, ht=2.1)
    pl.guardar(base + "_AP-01_agua_potable")
    return dict(long=Lt, pmin=min(pr), pmax=max(pr), pest_max=max(pe), vrp=int(A["vrp"]), fuera=int(fuera), qmh=qmed * Q["cvd"] * Q["cvh"],
                hidrantes=len(hid), hidrantes_revisar=int(hrev), cruces_drenaje=len(cruces), cruces_revisar=int(crev), en_zona_federal=float(fedap),
                fuente="tanque" if tq else "conexion municipal", sep_horizontal_min=float(min(libres)) if libres else None)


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
    sep_min_equipos=2.0,  # supuesto: separacion minima entre postes, registros y transformadores, y de ellos a pozos de visita, cruceros de agua e hidrantes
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


def _arco(C, p1, p2, UL=None, lmax=80.0, snap=2.5):
    """Camino por la banqueta (anillo C, paralelo a la guarnicion) entre los puntos p1 y p2, por el lado corto. None si no hay o si tocara un lote."""
    an = [r for r in getattr(C, "geoms", [C]) if r.length > 1.0]
    if not an:
        return None
    r = min(an, key=lambda g: g.distance(Point(p1)) + g.distance(Point(p2)))
    if r.distance(Point(p1)) > snap or r.distance(Point(p2)) > 2.5:
        return None
    a, b = r.project(Point(p1)), r.project(Point(p2))
    lo, hi = min(a, b), max(a, b)
    if hi - lo < 0.3:
        return None
    if hi - lo <= r.length / 2 or not r.is_ring:
        g = substring(r, lo, hi)
    else:
        g = LineString(list(substring(r, hi, r.length).coords) + list(substring(r, 0.0, lo).coords)[1:])
    c = list(g.coords)
    if math.dist(c[0], p1) > math.dist(c[-1], p1):
        c = c[::-1]
    g = LineString(c)
    if g.length > lmax or (UL is not None and g.intersects(UL)):
        return None
    return g


def _lado(g, d):
    """Paralela al eje para la red electrica: antes se quitan los quiebres de centimetros del eje, que al desplazarlo dan picos fuera de la calle."""
    return lado(g.simplify(0.3), d)


def _choques(R, sep, otras=()):
    """Pares de equipos (poste, registro de baja o media tension, transformador) a menos de sep entre si, y equipos a menos de sep
    de un punto de otra red (pozo de visita, crucero de agua, hidrante). Devuelve (lista de pares, equipos sobre otras redes)."""
    el = [("poste", q) for q in R["lum"]] + [("registro BT", q) for q in R["reg"]] + [("registro MT", q) for q in R["regmt"]] + [("transformador", t["xy"]) for t in R["tr"]]
    pares = []
    for i in range(len(el)):
        for j in range(i + 1, len(el)):
            if abs(el[i][1][0] - el[j][1][0]) < sep and math.dist(el[i][1], el[j][1]) < sep - 1e-6:
                pares.append((el[i][0], el[j][0], round(math.dist(el[i][1], el[j][1]), 2)))
    sobre = sum(1 for _, q in el if any(abs(q[0] - o[0]) < sep and math.dist(q, o) < sep - 1e-6 for o in otras))
    return pares, sobre


def calc_re(E, Q, nodos, segs, ady, otras=None):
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
        # solo vale si cae en la orilla del frente de los dos lotes (en una curva o esquina la proyeccion puede caer a media fachada)
        return s if all(min(abs(s - d["f0"]), abs(s - d["f1"])) <= 1.0 for d in (a_, b_)) else None

    def lind_de(d):
        """Lindero de un lote con su vecino del mismo paramento (el siguiente o, si no hay, el anterior)."""
        ls = vec[(d["iv"], d["sd"])]
        k = ls.index(d)
        for o in ([ls[k + 1]] if k + 1 < len(ls) else []) + ([ls[k - 1]] if k > 0 else []):
            s = lind(d, o)
            if s is not None:
                return s
        return d["f1"]  # sin vecino: la orilla real de su frente, nunca a media fachada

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
    sep_eq = float(Q["sep_min_equipos"])
    if otras is None:  # puntos de las otras redes: cruceros de agua e hidrantes (nodos de la red de calles) y pozos de visita (nodos de la red sanitaria)
        otras = [n_["xy"] for n_ in nodos.values()]
        try:
            otras += [n_["xy"] for n_ in red_ds(E, Q, nodos, segs, ady)[0].values()]
        except Exception:
            pass
    ocup = [tuple(o) for o in otras]  # todo lo ya colocado: nada nuevo se pone a menos de sep_min_equipos
    libre = lambda q, d_=None: all(abs(q[0] - o[0]) >= (d_ or sep_eq) or math.dist(q, o) >= (d_ or sep_eq) - 1e-6 for o in ocup)
    ANI = E["arroyo"].buffer(0.4).boundary  # anillo de banqueta, a 0.40 m de la guarnicion: por ahi se rodean los retornos
    BUL = [Point(c[0], c[1]).buffer(E["arroyo"].exterior.distance(Point(c[0], c[1])) + 1.5) for c in E["finales"]]  # zona de cada retorno
    BUL = unary_union(BUL) if BUL else Polygon()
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

    def registros(dd, ln, gg, jt):
        """Registros en el lindero entre dos lotes: uno por cada grupo de hasta max_acom_reg acometidas, siempre en banqueta.
        Devuelve la linea del circuito: donde entra a un retorno deja la recta y rodea por la banqueta hasta el ultimo registro."""
        fuera = []  # (punto sobre la recta, registro ya en banqueta)
        mios = []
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
                sr = ch[len(ch) // 2 - 1]["f1"]
            # si ese lindero ya esta ocupado (transformador, otro registro, otra red) se toma el lindero libre mas cercano del mismo grupo
            ops_s = [sr] + sorted({x for d in ch for x in (d["f0"], d["f1"])}, key=lambda x: abs(x - sr))
            q = qb = None
            for s_ in ops_s:
                q = ln.interpolate(ln.project(gg.interpolate(min(max(s_, 0.0), gg.length))))
                qb = _a_banqueta(BQ, AR, (q.x, q.y))
                if libre(qb) and not ULi.contains(Point(qb)):
                    break
            else:
                q = ln.interpolate(ln.project(gg.interpolate(min(max(sr, 0.0), gg.length))))
                qb = _a_banqueta(BQ, AR, (q.x, q.y))
            if math.dist(qb, (q.x, q.y)) > 0.3:  # el circuito pasa por el arroyo (retorno, crucero): el registro se saca a la banqueta
                if LineString([(q.x, q.y), qb]).intersects(ULi):
                    qb = (q.x, q.y)
                else:
                    fuera.append(((q.x, q.y), qb))
            reg.append(qb); ocup.append(qb); mios.append(qb)
            for d in ch:
                acom.append(dict(lote=d["i"], reg=len(reg) - 1))
        if not BUL.is_empty and ln.intersects(BUL):  # retorno: la linea se corta donde entra al arroyo del retorno y sigue por el anillo de banqueta
            c = list(ln.coords)
            dentro_de = lambda g_: [k_ * 0.5 for k_ in range(int(g_.length / 0.5) + 1) if AR.contains(g_.interpolate(k_ * 0.5)) and BUL.contains(g_.interpolate(k_ * 0.5))]
            for _ in range(2):  # un retorno en cada punta, si los hay
                lo_ = LineString(c)
                dentro = dentro_de(lo_)
                if not dentro or not BUL.contains(Point(c[-1])) or not AR.contains(Point(c[-1])):
                    c = c[::-1]
                    continue
                s_c = max(min(dentro) - 0.5, 0.0)
                p1 = lo_.interpolate(s_c)
                zona = Point(lo_.coords[-1]).buffer(25.0)
                mios_b = [r_ for r_ in mios if BUL.contains(Point(r_)) and zona.contains(Point(r_)) and lo_.project(Point(r_)) > s_c - 0.5]
                # si la linea ya viene por el arroyo (retorno pegado al crucero), primero sale a la banqueta y de ahi rodea
                arcos = [(_arco(ANI, (p1.x, p1.y), r_, ULc, snap=12.0), r_) for r_ in mios_b]
                c2 = (list(substring(lo_, 0.0, s_c).coords) if s_c > 0.3 else [c[0]]) + (list(max((a_ for a_, _ in arcos), key=lambda a_: a_.length).coords) if arcos and all(a_ is not None for a_, _ in arcos) else [])
                if any(a_ is None for a_, _ in arcos) or len(c2) < 2 or LineString(c2).intersects(ULc):
                    c = c[::-1]
                    continue
                c = c2
                lo_ = LineString(c)
                for a_, r_ in arcos:  # registro que no quedo sobre la linea: derivacion corta
                    q0 = nearest_points(lo_, Point(r_))[0]
                    if math.dist((q0.x, q0.y), r_) > 0.6 and not LineString([(q0.x, q0.y), r_]).intersects(ULc):
                        bt.append(dict(tr=jt, geom=LineString([(q0.x, q0.y), r_]), lotes=0, liga=True))
                fuera = [f_ for f_ in fuera if f_[1] not in mios_b]
                c = c[::-1]
            ln = LineString(c)
        for q_, qb in fuera:
            bt.append(dict(tr=jt, geom=LineString([q_, qb]), lotes=0, liga=True))
        return ln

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
        ol = _lado(g, med["sd"] * (v["R"] / 2 - 0.8))
        return st, ol.interpolate(ol.project(g.interpolate(st)))  # el punto de la paralela frente a esa estacion (en curva las longitudes no coinciden)

    def grupo(calle, grp):
        """Un transformador para el grupo de lotes (misma calle, cadenamientos consecutivos) y sus circuitos de baja tension."""
        centro = sorted(grp, key=lambda d: abs(grp.index(d) - len(grp) // 2))
        # el transformador va en el lindero del lote central; si ese punto cae en el arroyo (retorno, crucero) se toma el lote siguiente
        bien = lambda d: (lambda q: not AR.contains(q) and not ULi.contains(q) and libre((q.x, q.y)))(sitio(d)[1])
        med = next((d for d in centro if bien(d)), centro[0])
        st, pt_ = sitio(med)
        ocup.append((pt_.x, pt_.y))
        v = V[med["iv"]]
        g = v["geom"]
        jt = len(tr)
        cadt = cad_de(v, st)
        tr.append(dict(xy=(pt_.x, pt_.y), viv=float(len(grp)), verde=(not verde.is_empty and verde.distance(pt_) < 3.0), nodo=cerca(nodos, (pt_.x, pt_.y)), calle=calle, cad=cadt))
        ancla(tr[-1])
        for d in grp:
            de[d["i"]] = jt
        # cruce de calle frente al transformador (perpendicular al eje) para alimentar el paramento opuesto
        po = _lado(g, -med["sd"] * (v["R"] / 2 - 0.8))
        po = po.interpolate(po.project(g.interpolate(st)))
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
            ln = registros(dd, linea_bt(gg, vv, s0, s1, sd), gg, jt)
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
            ln = registros(dd, ln, V[iv]["geom"], j)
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
            ops = [q for q in ops if not LineString([(q.x, q.y), a_["f"]]).intersects(ULa) and not ULi.contains(q) and libre((q.x, q.y))]
            q = next((q for q in ops if math.dist((q.x, q.y), a_["f"]) <= Q["long_acom_max"]), None)  # de preferencia en el lindero; si no alcanza, frente al lote
            if q is not None and (a_["cruza"] or math.dist((q.x, q.y), a_["f"]) < a_["long"]):
                reg.append((q.x, q.y)); ocup.append((q.x, q.y))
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
        banq0 = lambda q: (lambda r: (r.x, r.y))(nearest_points(BQm, Point(q))[0]) if not BQm.is_empty and BQm.distance(Point(q)) < 2.5 else q
        banq = lambda q: banq0(q)
        cand.sort(key=lambda q: (not libre(banq0(q)), otros.distance(Point(q)) > 0.3))  # sitio libre y, de preferencia, en el lindero con otro predio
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
                ancla(tr[-1]); ocup.append(tuple(p))
    for g in E["cc"]:
        min(tr, key=lambda t: math.dist(t["xy"], g.centroid.coords[0]))["viv"] += 1.0
    # --- alumbrado: todas las calles. El poste va en banqueta, en el lindero entre dos lotes mas cercano; nunca dentro del arroyo de un crucero
    # ni de un retorno. La separacion maxima se revisa con la distancia real entre postes consecutivos.
    lum, cir, lum_calle, pos, cir_calle = [], [], {}, [], {}
    libre_p = lambda q: all(abs(q[0] - o[0]) >= sep_eq or math.dist(q, o) >= sep_eq - 1e-6 for o in ocup if o not in regset)
    regset = set(reg)

    def corre_registro(k, q):
        """El poste q tomo el lindero donde estaba el registro k: el registro se recorre sobre su linea lo justo para guardar la separacion minima,
        sin que sus acometidas rebasen el largo permitido ni pasen sobre un lote. Devuelve False si no se pudo."""
        r0 = reg[k]
        ls = [b_["geom"] for b_ in bt if b_["geom"].distance(Point(r0)) < 1.6 and b_["geom"].length > 3.0]
        mias = [a_ for a_ in acom if a_["reg"] == k]
        cands = []
        for g_ in sorted(ls, key=lambda g_: g_.distance(Point(r0))):
            s0 = g_.project(Point(q))
            for s_ in (s0 + sep_eq + 0.1, s0 - sep_eq - 0.1, s0 + sep_eq + 1.0, s0 - sep_eq - 1.0):
                if 0.0 <= s_ <= g_.length:
                    r = g_.interpolate(s_)
                    cands.append(_a_banqueta(BQ, AR, (r.x, r.y)))
        if not BQ.is_empty:  # ultimo recurso: el punto de banqueta mas cercano alrededor del poste
            for a_ in range(12):
                r = nearest_points(BQ, Point(q[0] + (sep_eq + 0.4) * math.cos(a_ * math.pi / 6), q[1] + (sep_eq + 0.4) * math.sin(a_ * math.pi / 6)))[0]
                cands.append((r.x, r.y))
        for r in cands:
            if math.dist(r, q) < sep_eq or AR.contains(Point(r)) or ULi.contains(Point(r)) or not all(math.dist(r, o) >= sep_eq - 1e-6 for o in ocup if o != r0):
                continue
            if any(math.dist(r, a_["f"]) > Q["long_acom_max"] or LineString([r, a_["f"]]).intersects(ULa) for a_ in mias):
                continue
            ocup[ocup.index(r0)] = r
            regset.discard(r0); regset.add(r)
            reg[k] = r
            for a_ in mias:
                a_["long"] = math.dist(r, a_["f"])
            if ls and min(g_.distance(Point(r)) for g_ in ls) > 0.5:  # quedo fuera de la linea: derivacion corta
                q0 = nearest_points(min(ls, key=lambda g_: g_.distance(Point(r))), Point(r))[0]
                if not LineString([(q0.x, q0.y), r]).intersects(ULc):
                    bt.append(dict(tr=de.get(mias[0]["lote"], 0) if mias else 0, geom=LineString([(q0.x, q0.y), r]), lotes=0, liga=True))
            return True
        return False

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
        val = {sd: [s_ for s_ in val[sd] if libre(pt(s_, sd))] or val[sd] for sd in (1, -1)}  # sin estaciones pegadas a un transformador, un registro u otra red
        # linderos: primero los libres; los que solo ocupa un registro de baja tension quedan de reserva (el registro se recorre, el poste tiene preferencia)
        lds0 = {sd: [x for x in linds.get((iv, sd), []) if sA <= x <= sB and not AR.contains(Point(pt(x, sd))) and libre_p(pt(x, sd))] for sd in (1, -1)}
        lds = {sd: [x for x in lds0[sd] if libre(pt(x, sd))] for sd in (1, -1)}
        frente = {sd: [(d["f0"], d["f1"]) for d in vec.get((iv, sd), [])] for sd in (1, -1)}

        def pon(s_, sd):
            """Estacion del poste: el lindero mas cercano; donde no hay lotes de frente, la estacion pedida (fuera del arroyo)."""
            for tabla_ in (lds, lds0):
                c_ = [x for x in tabla_[sd] if abs(x - s_) <= 0.6 * fr]
                if c_:
                    return min(c_, key=lambda x: abs(x - s_))
            s2 = min(val[sd], key=lambda x: abs(x - s_))
            if any(lo + 0.8 < s2 < hi - 0.8 for lo, hi in frente[sd]) and lds0[sd]:  # caeria a media fachada: se lleva al lindero aunque quede mas lejos
                return min(lds0[sd], key=lambda x: abs(x - s_))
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
                for k_ in [k_ for k_, r_ in enumerate(reg) if math.dist(r_, q) < sep_eq - 1e-6]:
                    corre_registro(k_, q)
                lum.append(q); pos.append(dict(calle=cl, cad=cad_de(v, s2), iv=iv, sd=sd)); ocup.append(q)
                lum_calle[cl] = lum_calle.get(cl, 0) + 1
        # circuito por la banqueta entre el primer y el ultimo poste; se prolonga hasta el crucero donde la calle continua en otro tramo
        s_min, s_max = min(p_[0] for p_ in ps), max(p_[0] for p_ in ps)
        for s_e, pe in ((0.0, g.coords[0]), (g.length, g.coords[-1])):
            if any(k != iv and calle_de(k) == cl and min(math.dist(pe, V[k]["geom"].coords[0]), math.dist(pe, V[k]["geom"].coords[-1])) < 1.5 for k in range(len(V))):
                s_min, s_max = min(s_min, s_e), max(s_max, s_e)
        if s_max - s_min < 1.0:
            s_min, s_max = max(s_min - 1.0, 0.0), min(s_max + 1.0, g.length)
        usados = sorted({p_[1] for p_ in ps})
        def linea_al(sd):  # por la banqueta; si un lote invade esa franja la linea se arrima a la guarnicion o baja al arroyo: nunca sobre el lote
            for o_ in (v["arroyo"] / 2 + 0.4, v["arroyo"] / 2 + 0.1, v["arroyo"] / 2 - 0.5, v["arroyo"] / 2 - 1.5):
                l_ = _lado(substring(g, s_min, s_max), sd * o_)
                if not l_.intersects(ULc):
                    break
            return l_

        nuevas = [linea_al(sd) for sd in usados]
        if len(nuevas) == 2:  # avenida con postes en los dos paramentos: un cruce perpendicular liga los dos lados
            a_, b_ = nuevas[0].interpolate(0.5, normalized=True), None
            b_ = nearest_points(nuevas[1], a_)[0]
            nuevas.append(LineString([(a_.x, a_.y), (b_.x, b_.y)]))
        for s2, sd, q, nuevo in ps:  # poste aprovechado de otra calle o fuera de la linea: derivacion corta
            q0 = nearest_points(nuevas[usados.index(sd)], Point(q))[0]
            if nuevo and math.dist((q0.x, q0.y), q) > 0.5 and not LineString([(q0.x, q0.y), q]).intersects(ULc):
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
        ops_q = [q] if q is not None else []
        for b in sorted(cs, key=lambda q_: -((q_[0] - c[0]) * u[0] + (q_[1] - c[1]) * u[1])):  # los demas linderos del retorno, del fondo hacia la entrada
            db = math.dist(b, c[:2])
            ops_q.append((b[0] + 0.6 * (c[0] - b[0]) / db, b[1] + 0.6 * (c[1] - b[1]) / db))
        ops_q.append(_a_banqueta(BQ, AR, (c[0] + u[0] * (rb - 3.0), c[1] + u[1] * (rb - 3.0))))
        q = next((q_ for q_ in ops_q if not AR.contains(Point(q_)) and not ULi.contains(Point(q_)) and libre(q_) and all(math.dist(q_, e_) >= 5.0 for e_ in lum)), None)
        if q is None:
            continue
        ocup.append(q)
        cl = calle_de(iv)
        lum.append(q); pos.append(dict(calle=cl, cad=cad_de(V[iv], s_), iv=iv, sd=0))
        nfin += 1
        lc = [o_["g"] for o_ in cir_calle.get(cl, []) if o_["iv"] == iv]
        if not lc:  # tramo corto sin postes propios (solo el retorno): su circuito corre por la banqueta y se liga al resto de la calle
            gn = _lado(g, V[iv]["arroyo"] / 2 + 0.4)
            prev = [o_ for o_ in cir_calle.get(cl, []) if o_["iv"] != iv]
            pn = g.coords[0] if s_ > g.length / 2 else g.coords[-1]
            rodeo = None
            if prev:  # de la linea de la misma calle sale a la banqueta y rodea el retorno hasta el poste
                o_ = min(prev, key=lambda o_: o_["g"].distance(Point(pn)))
                q0 = nearest_points(o_["g"], Point(pn))[0]
                rodeo = _arco(ANI, (q0.x, q0.y), q, ULc, snap=12.0) if o_["g"].distance(Point(pn)) < V[iv]["R"] + 3.0 else None
                if rodeo is not None:
                    piezas_ = [g_ for g_ in (LineString([(q0.x, q0.y), rodeo.coords[0]]), rodeo, LineString([rodeo.coords[-1], q])) if g_.length > 0.05]
                    if any(g_.intersects(ULc) for g_ in piezas_):
                        rodeo = None
            if rodeo is not None:
                cir += piezas_
                cir_calle.setdefault(cl, []).append(dict(iv=iv, g=rodeo))
                continue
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
                arco = _arco(ANI, (q0.x, q0.y), q, ULc)  # rodea el retorno por la banqueta en lugar de cruzarlo en recta
                if arco is not None:
                    cir += [g_ for g_ in (LineString([(q0.x, q0.y), arco.coords[0]]), arco, LineString([arco.coords[-1], q])) if g_.length > 0.05]
                elif not LineString([(q0.x, q0.y), q]).intersects(ULc):
                    cir.append(LineString([(q0.x, q0.y), q]))
    if nfin:
        lum_calle["Remates de retorno"] = nfin
    # --- continuidad de la baja tension: cada circuito debe quedar dibujado hasta su transformador y cada registro sobre una linea
    def enlace(p0, p1):
        """Union de dos puntos de la red: recta (cruce en el crucero) o, dentro de un retorno, rodeando por la banqueta. [] si pasaria sobre un lote."""
        recta = LineString([p0, p1])
        if not BUL.is_empty and BUL.contains(Point(p0)) and BUL.contains(Point(p1)) and recta.intersection(AR).length > 2.0:
            arco = _arco(ANI, p0, p1, ULc, snap=12.0)
            if arco is not None:
                pz_ = [g_ for g_ in (LineString([p0, arco.coords[0]]), arco, LineString([arco.coords[-1], p1])) if g_.length > 0.05]
                if not any(g_.intersects(ULc) for g_ in pz_) and sum(g_.intersection(AR).length for g_ in pz_) < recta.intersection(AR).length:
                    return pz_
        return [] if recta.intersects(ULc) else [recta]

    for j, t in enumerate(tr):
        for _ in range(40):
            gs = [b_["geom"] for b_ in bt if b_["tr"] == j]
            if not gs:
                break
            gr = list(range(len(gs)))
            for a_ in range(len(gs)):
                for b_ in range(a_ + 1, len(gs)):
                    if gr[a_] != gr[b_] and gs[a_].distance(gs[b_]) < 0.45:
                        x_, y_ = gr[a_], gr[b_]
                        gr = [x_ if z_ == y_ else z_ for z_ in gr]
            pt_t = Point(t["xy"])
            base_ = {gr[a_] for a_ in range(len(gs)) if gs[a_].distance(pt_t) < 1.0}
            if not base_:  # nada toca al transformador: el pedazo mas cercano es el de partida
                base_ = {gr[min(range(len(gs)), key=lambda a_: gs[a_].distance(pt_t))]}
            sueltas = [a_ for a_ in range(len(gs)) if gr[a_] not in base_]
            if not sueltas:
                break
            unidas = [gs[a_] for a_ in range(len(gs)) if gr[a_] in base_] + [pt_t]
            d_, a_, o_ = min(((gs[a_].distance(o_), a_, o_) for a_ in sueltas for o_ in unidas), key=lambda x_: x_[0])
            pa, pb = nearest_points(gs[a_], o_)
            recta = LineString([(pa.x, pa.y), (pb.x, pb.y)])
            une_ = enlace((pb.x, pb.y), (pa.x, pa.y)) if d_ <= 30.0 else []
            if une_:  # cruce de calle en el crucero o continuacion en recta por la banqueta
                bt.extend(dict(tr=j, geom=g_, lotes=0, liga=True) for g_ in une_)
                continue
            i2 = min(range(len(segs)), key=lambda i: segs[i]["geom"].distance(pa))  # mas lejos: alimentador por la banqueta desde el transformador
            geo, _u = camino(j, off_bt, dest=(i2, segs[i2]["geom"].project(pa), (pa.x, pa.y)))
            geo = [g_ for g_ in geo if not g_.intersects(ULc)] or ([recta] if not recta.intersects(ULc) else [])
            if not geo:
                break
            bt.extend(dict(tr=j, geom=g_, lotes=0, liga=True) for g_ in geo)
            if min(g_.distance(pa) for g_ in geo) > 0.45:
                break
    for k_, r_ in enumerate(reg):  # registro que quedo fuera de la linea (lote irregular, registro recorrido): derivacion corta
        if min(b_["geom"].distance(Point(r_)) for b_ in bt) > 0.45:
            j = next((de.get(a_["lote"]) for a_ in acom if a_["reg"] == k_), None)
            gs = [b_["geom"] for b_ in bt if j is None or b_["tr"] == j] or [b_["geom"] for b_ in bt]
            q0 = nearest_points(min(gs, key=lambda g_: g_.distance(Point(r_))), Point(r_))[0]
            bt.extend(dict(tr=j if j is not None else 0, geom=g_, lotes=0, liga=True) for g_ in enlace((q0.x, q0.y), r_))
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
            lineas_o = [o for y, ls in pzs.items() for n_, o in enumerate(ls) if (y, n_) not in ((ia, ja), (ib, jb))]
            if cola.length > 0.05 and any(o.distance(cola) < 0.5 and o.distance(X) > 0.05 for o in lineas_o):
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
    for _ in range(2 * len(mt_geo)):  # continuidad: mientras la linea quede en pedazos, se unen los dos mas cercanos (en escuadra si son puntas)
        todo = mt_geo + mt_lig
        grupo_ = list(range(len(todo)))
        for i_ in range(len(todo)):
            for j_ in range(i_ + 1, len(todo)):
                if grupo_[i_] != grupo_[j_] and todo[i_].distance(todo[j_]) < 0.05:
                    a_, b_ = grupo_[i_], grupo_[j_]
                    grupo_ = [a_ if x == b_ else x for x in grupo_]
        if len(set(grupo_)) < 2:
            break
        d_, i_, j_ = min((todo[i_].distance(todo[j_]), i_, j_) for i_ in range(len(todo)) for j_ in range(i_ + 1, len(todo)) if grupo_[i_] != grupo_[j_])
        if d_ > 30.0:
            break
        pa, pb = nearest_points(todo[i_], todo[j_])
        pn = ((pa.x + pb.x) / 2, (pa.y + pb.y) / 2)
        en_puntas = math.dist(_punta(todo[i_], pn), (pa.x, pa.y)) < 0.05 and math.dist(_punta(todo[j_], pn), (pb.x, pb.y)) < 0.05
        u_ = _une(todo[i_], todo[j_], pn, ULi) if en_puntas and d_ >= 0.3 else LineString([(pa.x, pa.y), (pb.x, pb.y)])
        mt_lig.append(u_ if u_ is not None else LineString([(pa.x, pa.y), (pb.x, pb.y)]))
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
                    if not AR2.contains(r) and libre((r.x, r.y)):
                        return (r.x, r.y)
        return None

    regmt = []
    for X, (ia, ja), (ib, jb) in cruces:  # un registro en banqueta a cada lado del cruce
        regmt += [reg_en(pzs[ia][ja], X), reg_en(pzs[ib][jb], X)]
    for g_ in mt_geo:  # puntas de linea
        regmt += [reg_en(g_, g_.coords[0]), reg_en(g_, g_.coords[-1])]
    # derivacion a transformador del paramento opuesto: registro al pie del cruce. Si el transformador esta del mismo lado, su propia base es el registro.
    regmt += [t["mt"] for t in tr if t.get("mt") and not AR2.contains(Point(t["mt"])) and math.dist(t["mt"], t["xy"]) >= sep_eq and libre(t["mt"])]
    unicos = []
    for q in regmt:
        if q is not None and all(math.dist(q, o) >= max(2.0, sep_eq) for o in unicos):
            unicos.append(q)
    # --- comprobacion: nada de la red pasa por propiedad privada (lotes, comercio y casa club)
    cruzan_det = dict(media_tension=sum(1 for g_ in mt_geo + mt_lig + mt_der if g_.intersects(ULc)), baja_tension=sum(1 for b in bt if b["geom"].intersects(ULc)),
                      acometidas=sum(1 for a_ in acom if a_["cruza"] or LineString([reg[a_["reg"]], a_["f"]]).intersects(ULa)),
                      alumbrado=sum(1 for g_ in al_geo + cir if g_.intersects(ULc)), equipos=sum(1 for q in reg + unicos + lum + [t["xy"] for t in tr] if ULc.contains(Point(q))))
    cruzan = sum(cruzan_det.values())
    choques, sobre_otras = _choques(dict(lum=lum, reg=reg, regmt=unicos, tr=tr), sep_eq, otras)
    en_arroyo = sum(1 for q in reg + unicos + lum + [t["xy"] for t in tr] if AR.contains(Point(q)))
    por_reg = {}
    for a_ in acom:
        por_reg[a_["reg"]] = por_reg.get(a_["reg"], 0) + 1
    return dict(tr=tr, mt=sorted(mt), mt_geo=mt_geo, mt_lig=mt_lig, mt_der=mt_der, lmt=lmt, regmt=unicos, mt_sin=sin, fases=fases, desb=desb, tri=tri, com_bt=com_bt, sin_vecino=sin_vecino,
                lum=lum, lum_calle=lum_calle, cir=cir, al=al, al_geo=al_geo, sep_real=sep_real, pos=pos, acc=acc, total=tot, dem=sum(t["dem"] for t in tr), bt=bt, reg=reg, de=de,
                acom=acom, acom_reg_max=max(por_reg.values() or [0]), acom_long_max=max([a_["long"] for a_ in acom] or [0.0]), en_arroyo=int(en_arroyo),
                cruzan_det=cruzan_det, choques=choques, sobre_otras=int(sobre_otras), otras=[tuple(o) for o in otras],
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
    alertas = []
    sep_eq = float(Q["sep_min_equipos"])
    if R["cruzan"]:
        alertas.append("%d linea(s) o equipo(s) electricos sobre lotes: %s. REVISAR el trazo." % (R["cruzan"], ", ".join("%s %d" % (k.replace("_", " "), n) for k, n in R["cruzan_det"].items() if n)))
    if R["choques"]:
        alertas.append("%d par(es) de equipos electricos a menos de %s m entre si (por ejemplo %s y %s a %.2f m)." % ((len(R["choques"]), format(sep_eq, "g")) + tuple(R["choques"][0])))
    if R["sobre_otras"]:
        alertas.append("%d equipo(s) electricos a menos de %s m de un pozo de visita, crucero de agua o hidrante." % (R["sobre_otras"], format(sep_eq, "g")))
    if R.get("en_arroyo"):
        alertas.append("%d registro(s), poste(s) o transformador(es) dentro del arroyo de la calle." % R["en_arroyo"])
    if R["mt_sin"]:
        alertas.append("%d transformador(es) sin conexion a la linea de media tension." % R["mt_sin"])

    def corta(filas, nmax, hoja_):
        """Un cuadro muy largo no cabe en la lamina: se dejan los primeros renglones y se remite al Excel, que los trae todos."""
        if len(filas) - 2 <= nmax:
            return filas
        return filas[:2 + nmax] + [["... y %d renglones mas: el cuadro completo esta en la hoja %s de la memoria de calculo en Excel." % (len(filas) - 2 - nmax, hoja_)]]

    def emite(lam, nombre, clave):
        """Arma la lamina y prueba que quepa en una hoja; si no cabe (cuadros enormes por parametros extremos) acorta los cuadros y avisa, en lugar de fallar."""
        for nmax in (120, 40, 12, 0):
            pl = lam(nmax)
            pr = copy.copy(pl)
            pr.L, pr.T, pr.C, pr.cajas, pr.capas, pr.avisos = list(pl.L), list(pl.T), list(pl.C), [dict(c) for c in pl.cajas], dict(pl.capas), []
            try:
                pr.componer()
            except ValueError:
                continue
            if nmax < 120:
                alertas.append("%s: los cuadros no caben completos en la lamina; se dejaron %d renglones por cuadro y el resto esta en el Excel. Revise los parametros electricos." % (clave, nmax))
                print("AVISO -", alertas[-1], file=sys.stderr)
            pl.guardar(base + nombre)
            return
        alertas.append("%s: el plano no cabe en ningun formato de hoja ni con los cuadros recortados; no se emitio. Revise los parametros electricos." % clave)
        print("AVISO -", alertas[-1], file=sys.stderr)

    # --- media tension
    def lam_mt(nmax):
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
        y = pl.tabla(x0, E["site"].bounds[3], corta(filas, nmax, "ELECTRICO"), [18, 30, 20, 26, 28, 26, 22, 14, 96], "CUADRO", hf=5.5, ht=2.3)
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
                ["Registros, postes o transformadores dentro del arroyo", int(R.get("en_arroyo", 0))],
            ["Equipos a menos de %s m entre si o de otra red (pozo, crucero, hidrante)" % format(sep_eq, "g"), len(R["choques"]) + int(R["sobre_otras"])]]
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
            "   Nunca pasa sobre un lote. Los registros van en banqueta, nunca en el arroyo, y a no menos de %s m de otro registro, poste, pozo de visita, crucero de agua o hidrante." % format(sep_eq, "g"),
            "   El transformador va sobre su propia base con registro; solo lleva registro aparte la derivacion que cruza la calle.",
            "8. Balance de fases: cada transformador monofasico se asigna a la fase menos cargada, del mayor al menor, y despues se intercambian mientras baje la diferencia entre fases.",
            "9. Capacidad de cada transformador: la menor de la serie que no rebasa el %d %% de carga con la demanda coincidente." % round(100 * Q["carga_trafo"]),
            "10. No incluye corto circuito, coordinacion de protecciones ni calculo del sistema de tierras: requieren los datos de la factibilidad de CFE."])
        return pl
    # --- baja tension y obra civil
    def lam_bt(nmax):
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
              ["Lineas o equipos sobre propiedad privada", int(R["cruzan"])], ["Registros o transformadores dentro del arroyo", int(R.get("en_arroyo", 0))],
              ["Equipos a menos de %s m entre si o de otra red (pozo, crucero, hidrante)" % format(sep_eq, "g"), len(R["choques"]) + int(R["sobre_otras"])]]
        y = pl.tabla(x0, E["site"].bounds[3], fb, [110, 45], "CUADRO")
        y = pl.tabla(x0, y - 12, [["SIMBOLOGIA"], ["TRAZO", "SIGNIFICADO"], ["Linea naranja", "Circuito de baja tension por banqueta, alimentador o cruce de calle"],
                                  ["Linea gris delgada", "Acometida del registro al frente del lote"], ["Cuadro chico verde", "Registro de baja tension en banqueta"],
                                  ["Cuadro con diagonal y etiqueta T-00", "Transformador pedestal: numero, capacidad y fase"]], [50, 105], "CUADRO", hf=5.5, ht=2.3)
        y = pl.notas(x0, y - 14, "NOTAS (a cotejar con la factibilidad de CFE)", [
            "1. Baja tension subterranea 240/120 V en banco de ductos de polietileno; numero y diametro de ductos a definir con la factibilidad de CFE.",
            "2. Registros de baja tension prefabricados en banqueta, en el lindero entre dos lotes; tipo y medidas a definir con la factibilidad de CFE. Donde un poste",
            "   ocupa el lindero, el registro se recorre %s m sobre la misma linea." % format(sep_eq, "g"),
            "3. Preparacion para acometida a cada lote con ducto del registro al limite del lote; diametro a definir con la factibilidad de CFE.",
            "4. Cinta de advertencia y compactacion del relleno del banco de ductos: segun la especificacion de CFE que marque la factibilidad.",
            "5. Caida de tension (%%) = 100 x 2 x I x (R cos fi + X sen fi) x Leq / 1000 / V, con factor de potencia %.2f y reactancia de %.2f ohm/km." % (Q["fp"], Q["x_bt"]),
            "6. Capacidad de conduccion de los conductores: NOM-001-SEDE-2012, tabla 310-15(b)(16), aluminio a 75 C.",
            "7. En el cuadro: LOTES = lotes del circuito; CORRIENTE = la del ramal mas cargado, con la que se calcula la caida; LONG. EQUIV. = la mitad del ramal mas el cruce de calle.",
            "8. Una calle con menos de %d viviendas no lleva transformador propio: se alimenta del transformador vecino por la banqueta (alimentador completo mas media calle)." % int(Q["viv_min_trafo"]),
            "9. " + _com_txt(Q, R),
            "10. Neutro corrido en todos los circuitos, aterrizado en el transformador y en los registros de fin de circuito; el sistema de tierras no se calcula en este anteproyecto.",
            "11. En los retornos la linea rodea por la banqueta, no cruza el arroyo en recta. Separacion minima entre registros, postes y transformadores, y de ellos a pozos de visita,",
            "    cruceros de agua e hidrantes: %s m (supuesto de proyecto, parametro sep_min_equipos)." % format(sep_eq, "g")])
        pl.tabla(x0, y - 6, corta(fc, nmax, "BAJA_TENSION"), [18, 20, 40, 16, 32, 30, 40, 22, 24], "CUADRO", hf=4.6, ht=2.0)
        return pl
    # --- alumbrado
    def lam_al(nmax):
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
              ["Postes dentro del arroyo de la calle", sum(1 for q in R["lum"] if E["arroyo"].buffer(-0.05).contains(Point(q)))],
              ["Equipos a menos de %s m entre si o de otra red (pozo, crucero, hidrante)" % format(sep_eq, "g"), len(R["choques"]) + int(R["sobre_otras"])]]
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
            "7. El estudio fotometrico (niveles de iluminacion y uniformidad) no se incluye: la separacion de postes es un criterio de proyecto.",
            "8. Ningun poste queda a menos de %s m de un registro, un transformador, un pozo de visita, un crucero de agua o un hidrante (supuesto, parametro sep_min_equipos)." % format(sep_eq, "g"),
            "9. En los retornos el circuito rodea por la banqueta hasta el poste del fondo."]) + 6
        fl = [["CIRCUITOS DE ALUMBRADO %d V" % Q["v_al"]], ["CIRC.", "CALLE", "TRANSF.", "LUMIN.", "ALIMENT. (m)", "CORRIENTE (A)", "CONDUCTOR", "CAIDA (%)", "ESTATUS"]]
        for i, a_ in enumerate(R["al"]):
            fl.append(["AL-%02d" % (i + 1), a_["calle"][:16], "T-%02d" % (a_["tr"] + 1), int(a_["n"]), float(a_["l0"]), float(a_["amp"]), a_["cable"], float(a_["dv"]),
                       "CUMPLE" if a_["dv"] <= Q["dv_al_max"] and a_["amp"] <= a_["cap"] else "REVISAR"])
        y = pl.tabla(x0, y - 12, corta(fl, nmax, "ELECTRICO"), [18, 34, 20, 18, 28, 30, 36, 22, 24], "CUADRO", hf=4.6, ht=2.0)
        pl.tabla(x0, y - 12, [["LUMINARIAS POR CALLE"], ["CALLE", "LUMINARIAS"]] + corta([[k, int(n)] for k, n in per.items()], nmax, "ELECTRICO")[2:], [80, 40], "CUADRO", hf=5.5, ht=2.3)
        return pl
    emite(lam_mt, "_MT-01_media_tension", "MT-01"); emite(lam_bt, "_BT-01_baja_tension", "BT-01"); emite(lam_al, "_AL-01_alumbrado", "AL-01")
    lmt, nl, lbt = R["lmt"], len(R["lum"]), sum(b["geom"].length for b in R["bt"])
    cir = [b for b in R["bt"] if not b.get("liga")]
    ok = lambda b: b["dv"] <= Q["dv_max"] and b.get("imax", 0) <= b.get("cap", 1e9)
    return dict(trafos=len(R["tr"]), kva_instalados=sum(t["kva"] for t in R["tr"]), demanda_kva=R["dem"], lum=nl, mt=lmt, mt_sin_conectar=int(R["mt_sin"]),
                fases={k: round(v, 2) for k, v in R["fases"].items()}, desbalance=R["desb"], bt=lbt, registros=len(R["reg"]), acom_reg_max=R["acom_reg_max"],
                acom_long_max=R["acom_long_max"], acom_fuera=int(R["acom_fuera"]), cruzan_lotes=int(R["cruzan"]), dv_max=max([b["dv"] for b in cir] or [0]),
                dv_fuera=sum(1 for b in cir if not ok(b)), al_circuitos=len(R["al"]), al_dv_max=max([a_["dv"] for a_ in R["al"]] or [0]),
                al_fuera=sum(1 for a_ in R["al"] if a_["dv"] > Q["dv_al_max"] or a_["amp"] > a_["cap"]), en_banqueta=sum(1 for t in R["tr"] if not t["verde"] and not t.get("com")),
                sep_real=R["sep_real"], en_arroyo=int(R.get("en_arroyo", 0)), comercio="trifasico" if R.get("tri") else "monofasico", comercio_en_bt=len(R.get("com_bt", [])),
                viviendas_colgadas=int(sum(t.get("colgadas", 0) for t in R["tr"])), trafo_carga_min=min([100 * t["dem"] / t["kva"] for t in R["tr"]] or [0]),
                cruces_sobre_lotes=dict(R["cruzan_det"]), choques_entre_equipos=len(R["choques"]), equipos_sobre_otras_redes=int(R["sobre_otras"]), sep_min_equipos=sep_eq, alertas=alertas)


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
    A = round(E["res"]["bruta"] / 1e4, 2)  # areas al centesimo de hectarea, como en la hoja PLUVIAL del Excel
    f = 2.778 * Q["c_esc"] * Q["i_lluvia"]
    pts = [dict(nodo=k, id="PB-%02d" % (i + 1), area=round(trib[k] / 1e4, 2), q=round(f * round(trib[k] / 1e4, 2), 2)) for i, k in enumerate(sorted(bajos, key=lambda k: nodos[k]["num"]))]
    # cada punto bajo se clasifica por su salida superficial; la obra es alcance pendiente (no se dimensiona nada)
    borde = E["site"].exterior
    sal = [(d_["x"], d_["y"]) for d_ in (E.get("salidas") or []) if isinstance(d_, dict)]
    ces = [g for g in (E.get("acd") or []) if not g.is_empty]
    for b in pts:
        k = b["nodo"]
        pt_ = Point(nodos[k]["xy"][:2])
        b["cesion"] = round(min(g.distance(pt_) for g in ces), 2) if ces else None
        if borde.distance(pt_) < 2.5 or any(math.dist(nodos[k]["xy"][:2], q) < 16.0 for q in sal):
            b["tipo"], b["cerrado"] = "en el lindero o acceso", False
            b["obra"] = "Sale por la superficie a la vialidad externa: verificar con el municipio que la calle de afuera lo reciba"
        elif len(ady.get(k, [])) <= 1:
            b["tipo"], b["cerrado"] = "retorno cerrado", True
            b["obra"] = "Boca de tormenta con tubo de salida al area de cesion o al cauce (por disenar)"
        else:
            b["tipo"], b["cerrado"] = "cruce interior cerrado", True
            b["obra"] = "Boca de tormenta o rejilla con colector pluvial hasta un punto de descarga (por disenar)"
    resto = round(A - sum(p["area"] for p in pts), 2)
    return dict(bajos=pts, area=A, resto=resto, q=round(f * A, 2), q_resto=round(f * resto, 2))


def plano_esc(E, ent, base, Q, nodos, segs, ady):
    pl = Plano("ESC-01", "ESCURRIMIENTOS PLUVIALES", E, ent)
    for n, c in (("ESC-CALLE", 5), ("ESC-TERRENO", 4), ("ESC-PUNTO-BAJO", 1), ("ESC-PUNTO-BAJO-CERRADO", 6), ("ESC-TEXTO", 5), ("CUADRO", 7)):
        pl.capa(n, c)
    pl.simb.update({"ESC-PUNTO-BAJO": "Punto bajo con salida superficial", "ESC-PUNTO-BAJO-CERRADO": "Punto bajo cerrado: requiere obra pluvial", "ESC-TEXTO": ""})
    pl.base()
    for s in segs:
        za, zb = nodos[s["a"]]["zr"], nodos[s["b"]]["zr"]
        g = s["geom"] if nk(s["geom"].coords[0]) == (s["a"] if za >= zb else s["b"]) else LineString(list(s["geom"].coords)[::-1])
        flecha(pl, g, "ESC-CALLE", d=0.0, k=3.0)
        _rotulo(pl, g, "%.1f %%" % (100 * abs(za - zb) / s["long"]), 1.5, "ESC-TEXTO", d=3.2)
    P = calc_esc(E, Q, nodos, segs, ady)
    bajos = P["bajos"]
    ejes = unary_union([s["geom"] for s in segs])
    ocup = []
    for b in bajos:
        x, y = nodos[b["nodo"]]["xy"][:2]
        capa = "ESC-PUNTO-BAJO-CERRADO" if b["cerrado"] else "ESC-PUNTO-BAJO"
        pl.circ(x, y, 2.5, capa)
        if b["cerrado"]:
            pl.circ(x, y, 3.4, capa)
        et = "%s  %s  Q = %.2f l/s" % (b["id"], b["tipo"].upper(), b["q"])
        e2 = "requiere boca de tormenta con salida (por disenar)" if b["cerrado"] else "sale a la vialidad externa"
        tx, ty, al = _junto(x, y, max(caja_texto(et, 0, 0, 1.5, "ML")[2], caja_texto(e2, 0, 0, 1.2, "ML")[2]), 4.2, ejes, r=4.5, ocup=ocup)
        pl.texto(et, tx, ty + 1.1, 1.5, capa, al); pl.texto(e2, tx, ty - 1.1, 1.2, capa, al)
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
         ["Gasto pluvial total (l/s)", float(qp)], ["Puntos bajos", len(bajos)], ["Puntos bajos cerrados (sin salida superficial)", sum(1 for b in bajos if b["cerrado"])],
         ["Gasto que llega a puntos bajos cerrados (l/s)", float(_r2(sum(b["q"] for b in bajos if b["cerrado"])))]]
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], f, [110, 45], "CUADRO")
    g = [["GASTO POR PUNTO BAJO Y OBRA QUE REQUIERE (alcance pendiente, sin dimensionar)"], ["PUNTO BAJO", "CRUCERO", "AREA (ha)", "GASTO (l/s)", "TIPO", "OBRA QUE REQUIERE"]]
    g += [[b["id"], "C-%02d" % nodos[b["nodo"]]["num"], float(b["area"]), float(b["q"]), b["tipo"], b["obra"]] for b in bajos]
    g.append(["Fuera de vialidad", "", float(P["resto"]), float(P["q_resto"]), "", "No llega a las calles"])
    y = pl.tabla(x0, y - 12, g, [30, 24, 24, 28, 44, 190], "CUADRO", hf=5.0, ht=2.1)
    pl.notas(x0, y - 14, "NOTAS (a cotejar con el organismo operador)", [
        "1. Metodo racional Q = 2.778 C i A. El area tributaria de cada punto bajo son las calles y los lotes que escurren hacia el.",
        "2. La intensidad, el periodo de retorno y la duracion son supuestos: la intensidad se lee de la curva oficial para ese periodo y esa duracion.",
        "3. Fuera de vialidad = areas verdes, cesion y franjas que no escurren a una calle; su gasto no llega a las bocas de tormenta.",
        "4. ALCANCE PENDIENTE: no se disenaron colectores pluviales ni bocas de tormenta. Cada punto bajo cerrado (doble circulo) acumula el gasto del cuadro y no tiene salida",
        "    por la superficie: requiere boca de tormenta o rejilla con tuberia hasta un area de cesion, cauce o colector. Falta su diseno y el permiso de descarga.",
        "5. El predio tiene cauce con zona federal: falta el estudio hidrologico del cauce y la delimitacion oficial de CONAGUA." if (E.get("fed") is not None and not E["fed"].is_empty)
        else "5. No se identifico cauce con zona federal dentro del predio.",
        "6. Junto a cada flecha de calle: pendiente de la rasante (%)."])
    pl.guardar(base + "_ESC-01_escurrimientos")
    return dict(bajos=len(bajos), q=qp, bajos_cerrados=sum(1 for b in bajos if b["cerrado"]), q_cerrados=float(_r2(sum(b["q"] for b in bajos if b["cerrado"]))))


def plano_acd(E, ent, base):
    pl = Plano("ACD-01", "AREAS DE CESION PARA DESTINOS", E, ent)
    pl.capa("ACD-LIMITE", 3); pl.capa("ACD-TEXTO", 3); pl.capa("ACD-REFERENCIA", 3); pl.capa("CUADRO", 7)
    pl.base()
    filas = [["CUADRO DE AREAS DE CESION"], ["CLAVE", "TIPO", "SUPERFICIE (m2)"]]
    tot = 0.0
    ocupados, fuera = [], []
    for nom, k, tipo in (("ACD", "acd", "Area verde / espacio abierto"), ("AV", "islas", "Isleta verde"), ("PTAR", "ptar", "Planta de tratamiento")):
        for i, g in enumerate(E[k]):
            pl.pol(g, "ACD-LIMITE")
            if not _rotular_area(pl, g, "%s-%02d" % (nom, i + 1), "ACD-TEXTO", ocupados):
                fuera.append(("%s-%02d" % (nom, i + 1), g))
            filas.append(["%s-%02d" % (nom, i + 1), tipo, float(g.area)]); tot += g.area
    # las cesiones en las que no cabe ni la clave se identifican con una referencia: la clave en la calle mas cercana y una raya al poligono
    libre = E["site"].difference(unary_union([l["geom"] for l in E["lotes"]] + [g for k in ("acd", "islas", "ptar", "cb", "cc", "inu") for g in E[k]]).buffer(0.3))
    sin = []
    for clave, g in fuera:
        c = g.representative_point()
        ok = False
        for radio in (25.0, 50.0, 100.0):
            for q in sorted([q for q in polis(libre.intersection(c.buffer(radio))) if q.area > 20.0], key=lambda q: q.distance(c)):
                x, y, rot, ok = _lugar_libre(q, clave, 2.2, ocupados, paso=1.0)
                if ok:
                    break
            if ok:
                break
        if not ok:  # ni asi: la clave va sobre el poligono aunque lo rebase, para que ninguna cesion quede sin identificar
            sin.append(clave)
            x, y = c.x, c.y
            pl.texto(clave, x, y, 2.2, "ACD-TEXTO")
            continue
        pl.texto(clave, x, y, 2.2, "ACD-TEXTO")
        ocupados.append(rect_texto(clave, x, y, 2.2, "MC", 0.0, 0.3))
        p, q = nearest_points(rect_texto(clave, x, y, 2.2, "MC", 0.0, 0.2), g)
        pl.linea([(p.x, p.y), (c.x, c.y)], "ACD-REFERENCIA")
    pl.rotulos = dict(areas_con_clave_encimada=sin, areas_con_referencia=[c for c, _g in fuera if c not in sin])
    b = E["res"]["bruta"]
    pct = float(E["P"]["cesion_pct"])
    filas += [["TOTAL", "", float(tot)], ["% del area bruta", "", float(100 * tot / b)], ["Requerido (%s %% del area bruta%s)" % (format(round(pct, 2), "g"), _cita_cesion(E)), "", float(pct / 100 * b)]]
    x0 = E["site"].bounds[2] + 30
    y = pl.tabla(x0, E["site"].bounds[3], filas, [50, 70, 45], "CUADRO", hf=5.0, ht=2.1)
    fc = cuadro_construccion(pl, E, capa="ACD-VERTICE")
    if fc:
        y = pl.tabla(x0, y - 15, fc, [18, 32, 24, 10, 30, 32, 28], "CUADRO", hf=5.0, ht=2.0)
    pl.simb.update({"ACD-VERTICE": "Vertice del poligono", "ACD-REFERENCIA": "Referencia a la clave de la cesion"})
    pl.notas(x0, y - 14, "NOTAS", [
        "1. Cada area de cesion lleva su clave y, donde cabe, su superficie; todas estan en el cuadro.",
        "2. Las areas angostas se identifican con su clave en la calle y una raya de referencia.",
        "3. Colindancias por indicar por el propietario conforme a su escritura."], h=2.0)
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
    kh, kv = 8.0, 40.0  # escala horizontal y vertical del croquis (vertical exagerada 5 veces)
    hs, tal, dsp = 1.6, float(Q["talud"]), float(pvial("despalme", Q, P))  # altura de corte o terraplen del croquis (m)
    xi, yi = E["site"].bounds[2] + 30, E["site"].bounds[3]
    pl.texto("SECCIONES TIPO  (escala vertical exagerada 5 veces; alturas de corte y terraplen ilustrativas)", xi, yi + 14, 4.0, "PAV-TEXTO", "ML")
    col_w = 0.0
    for ic, (cl, nom, V) in enumerate((("avenida", "AV. DE INGRESO (%s)" % P["colectora"]["jerarquia"], P["colectora"]), ("local", "CALLE LOCAL (%s)" % P["local"]["jerarquia"], P["local"]))):
        capas = [(c["nombre"], c["esp"], c["hgeo"]) for c in pav[cl]["capas"]]
        esp = pav[cl]["esp"]
        bq, ar, nl = float(V["banqueta"]), float(V["arroyo"]), int(V["lados_banqueta"])
        vuelo = (tal * (hs + 0.3) + 2.0) * kh  # lo que ocupan a cada lado el talud y el terreno natural
        x0 = xi + col_w + vuelo  # la avenida en una columna y la calle local en la siguiente
        ancho_txt = max(caja_texto("%s, %d cm" % (c[0], round(c[1] * 100)), 0, 0, 1.9, "ML")[2] for c in capas)
        col_w += vuelo * 2 + (ar + bq * nl) * kh + max(ancho_txt, 150.0) + 40
        y = yi
        for modo in ("corte", "terraplen"):
            yr = y - 26 - (hs * kv if modo == "corte" else 10.0)  # nivel de rasante en el eje: arriba caben el titulo y, en corte, el terreno natural
            pl.texto("%s  -  SECCION EN %s" % (nom, modo.upper()), x0 - vuelo, y - 4, 3.0, "PAV-TEXTO", "ML")
            xa, sup, (xl, xr_) = seccion_tipo(pl, x0, yr, V, kh, kv, float(Q["bombeo"]), "PAV-SECCION", "PAV-COTA")
            pts = [(xa + xx * kh, sup(xx)) for xx in np.linspace(0, ar, 21)]
            pl.linea([pts[0], (pts[0][0], pts[0][1] - esp * kv)], "PAV-CAPA"); pl.linea([pts[-1], (pts[-1][0], pts[-1][1] - esp * kv)], "PAV-CAPA")  # la caja va solo bajo el arroyo
            xt_ = xr_ + vuelo + 6  # columna de rotulos a la derecha, un renglon por capa
            rot, ac = [], 0.0
            for i, (cn, ce, hg_) in enumerate(capas):  # capas paralelas a la superficie
                ac += ce
                pl.linea([(px, py - ac * kv) for px, py in pts], "PAV-CAPA")
                rot.append(("%s, %d cm" % (cn, round(ce * 100)), sup(ar * 0.85) - (ac - ce / 2) * kv, "PAV-TEXTO"))
                if hg_ > 0:  # geocelda: solo la altura de la celda, asentada en el fondo de la capa sobre el geotextil; arriba queda el resto de la capa
                    pl.linea([(px, py - (ac - hg_) * kv) for px, py in pts], "PAV-GEOCELDA")
                    for xx in np.arange(0.15, ar, 0.30):
                        pl.linea([(xa + xx * kh, sup(xx) - (ac - hg_) * kv), (xa + xx * kh, sup(xx) - ac * kv + 0.3)], "PAV-GEOCELDA")
                    rot.append(("Geocelda de %d cm de altura en el fondo de la capa, sobre geotextil" % round(hg_ * 100), sup(ar * 0.85) - (ac - hg_ / 2) * kv, "PAV-GEOCELDA"))
            ysr = sup(0) - esp * kv
            rot.append(("Subrasante: terreno o terraplen compactado bajo la caja", sup(ar * 0.85) - esp * kv - 1.5, "PAV-TEXTO"))
            yt_ = yr + 4.0
            for j, (t_, ym, capa_) in enumerate(rot):  # rotulos separados 4.6 aunque la capa sea delgada, con su linea guia
                yl = yt_ - 4.6 * j
                pl.linea([(xa + ar * 0.85 * kh, ym), (xt_ - 8, ym), (xt_ - 3, yl), (xt_ - 1, yl)], "PAV-COTA")
                pl.texto(t_, xt_, yl, 1.9, capa_, "ML")
            # terreno natural y taludes: arrancan en el paramento, a nivel de banqueta (bajo las banquetas la terraceria llega a rasante)
            yh = lambda xx: sup(xx) + (0.15 + float(Q["bombeo"]) / 100 * bq) * kv  # nivel del hombro
            yl_, yrr = (yh(0.0) if nl >= 1 else sup(0.0)), (yh(ar) if nl >= 2 else sup(ar))
            if modo == "corte":
                yt = yr + hs * kv
                tl, tr_ = tal * (yt - yl_) / kv * kh, tal * (yt - yrr) / kv * kh
                pl.linea([(xl - tl - 12, yt), (xl - tl, yt), (xl, yl_)], "PAV-TERRENO"); pl.linea([(xr_, yrr), (xr_ + tr_, yt), (xr_ + tr_ + 12, yt)], "PAV-TERRENO")
                for xx in np.arange(xl - tl, xr_ + tr_, 6.0):  # terreno natural que se retira, a trazos
                    pl.linea([(xx, yt), (min(xx + 3.0, xr_ + tr_), yt)], "PAV-TERRENO")
                pl.texto("terreno natural (se corta)", (xl + xr_) / 2 + 30, yt + 2.5, 1.8, "PAV-TERRENO")
                pl.texto("talud de corte %.1f:1" % tal, xl - tl - 2, (yt + yl_) / 2, 1.7, "PAV-TERRENO", "MR")
                yc = ysr - 12
            else:
                yt = yr - hs * kv
                tl, tr_ = tal * (yl_ - yt) / kv * kh, tal * (yrr - yt) / kv * kh
                pl.linea([(xl - tl - 12, yt), (xl - tl, yt), (xl, yl_)], "PAV-TERRENO"); pl.linea([(xr_, yrr), (xr_ + tr_, yt), (xr_ + tr_ + 12, yt)], "PAV-TERRENO")
                pl.linea([(xl - tl, yt), (xr_ + tr_, yt)], "PAV-TERRENO")
                pl.linea([(xl - tl, yt - dsp * kv), (xr_ + tr_, yt - dsp * kv)], "PAV-COTA")
                pl.texto("terreno natural", xl - tl - 13, yt + 2.2, 1.7, "PAV-TERRENO", "ML")
                pl.texto("despalme de %.2f m bajo el terraplen" % dsp, xr_ + tr_ + 2, yt - dsp * kv, 1.7, "PAV-COTA", "ML")
                pl.texto("terraplen compactado en capas", xa + ar * 0.25 * kh, (ysr + yt) / 2, 1.8, "PAV-TERRENO")
                pl.texto("talud de terraplen %.1f:1" % tal, xl - tl / 2 - 3, (yt + yl_) / 2, 1.7, "PAV-TERRENO", "MR")
                yc = yt - dsp * kv - 9
            xe = xa + ar / 2 * kh
            pl.linea([(xe, yr - 3), (xe, ysr - 4)], "PAV-COTA")
            pl.texto("N. rasante = pavimento terminado en el eje", xe + 2, yr + 11.5, 1.8, "PAV-COTA", "ML")
            pl.texto("N. subrasante = rasante - %.2f m" % esp, xe + 2, ysr - 3.5, 1.8, "PAV-COTA", "ML")
            cotas_seccion(pl, x0, yc, V, kh, "PAV-COTA", h=2.0)
            y = yc - 30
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
            notas[-1].append("Adoquin: a = %.2f sobre adoquin y cama, equivalente al SN de 1.82 de ICPI Tech Spec 4 (0.44 por pulgada en 80 mm + 25 mm); validar con el fabricante." % A_["capas"][0]["a"])
    if pav["gi"] is not None:
        notas.append(["Geocelda de %d cm de altura en el fondo de la capa de %s, sobre geotextil separador%s." % (
            round(A_["capas"][pav["gi"]]["hgeo"] * 100), A_["capas"][pav["gi"]]["nombre"].split()[0].lower(),
            "; no se cuenta en el calculo de la losa" if rig else "; el factor de mejora de %.2f se aplica solo a esa altura, no a toda la capa" % Q["geocelda_factor"])])
    notas += [["Bombeo de %.1f %% del eje hacia las guarniciones. Taludes %.1f:1; con alturas mayores de %.1f m se requiere muro o estudio de estabilidad." % (Q["bombeo"], Q["talud"], float(P.get("altura_max_talud", 3.0)))],
              ["Los taludes arrancan en el paramento; antes de terraplenar se retira un despalme de %.2f m (supuesto)." % dsp],
              ["Los grados de compactacion y los espesores de capa son de anteproyecto (supuesto): los fija el estudio de mecanica de suelos."],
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
          ("Carga piezometrica en el crucero de conexion de la fuente", round(A["piez"][A["fuente"]], 2), "m", "Punto mas alto de la red mas la carga supuesta de la fuente (tanque elevado o red municipal)", True),
          ("Presion minima admisible", Q["pres_min"], "mca", "MAPAS CONAGUA", True),
          ("Presion maxima admisible", Q["pres_max"], "mca", "MAPAS CONAGUA", True),
          ("Demanda electrica por vivienda", Q["kva_viv"], "kVA", "Supuesto: no viene en los planos de referencia; confirmar con CFE", True),
          ("Capacidad del transformador", Q["kva_trafo"], "kVA", "Capacidad maxima de la serie de transformadores monofasicos (la serie esta en la hoja ELECTRICO, columna O); se elige la menor que cumple", True),
          ("Carga maxima del transformador", Q["carga_trafo"], "fraccion", "", True),
          ("Potencia por luminaria", Q["w_lum"], "W", "LED 60 W 220 V en poste conico de 7 m", True),
          ("Colchon minimo sobre la tuberia sanitaria", Q["colchon"], "m", "", True),
          ("Poblacion de proyecto", "=ROUNDUP(ROUND(B5*B6,6),0)", "hab", "Habitantes enteros (hacia arriba)", False),
          ("Gasto medio de agua potable", "=ROUND(B22*B7/86400,2)", "l/s", "Qmed = P x D / 86400", False),
          ("Gasto maximo diario", "=ROUND(B22*B7/86400*B8,2)", "l/s", "QMD = Qmed x CVd", False),
          ("Gasto maximo horario", "=ROUND(B22*B7/86400*B8*B9,2)", "l/s", "QMH = QMD x CVh", False),
          ("Gasto medio sanitario", "=ROUND(B22*B7*B10/86400,2)", "l/s", "Qmed sanitario = P x D x aportacion / 86400", False),
          ("Volumen de regulacion estimado", "=ROUND(B22*B7/86400*B8*86.4*0.3,2)", "m3", "30 % del volumen del dia de maxima demanda (afinar con la ley de demandas)", False),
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
          ("dur", "Duracion de la tormenta de diseno", Q["dur_lluvia"], "min", sup + "; la intensidad se lee de la curva oficial para este periodo y esta duracion"),
          ("caida", "Caida a partir de la cual el pozo se clasifica con caida", Q["caida_pozo"], "m", sup),
          ("sep", "Separacion maxima entre pozos de visita", Q["sep_pozos_max"], "m", sup + " (depende del diametro y del equipo de desazolve)"),
          ("hsep", "Separacion maxima entre hidrantes contra incendio, medida sobre la red", Q["hidrante_sep"], "m", sup + " y con Proteccion Civil"),
          ("hdia", "Diametro minimo de la tuberia que alimenta un hidrante", Q["hidrante_diam"] * 1000, "mm", sup + " y con Proteccion Civil"),
          ("apg", "Distancia de la tuberia de agua potable a la guarnicion (va en el arroyo)", Q["ap_dist_guarnicion"], "m", sup + ". Dato del trazo: cambiarlo aqui no mueve el plano"),
          ("apc", "Colchon de la tuberia de agua potable", Q["colchon_ap"], "m", sup),
          ("seph", "Separacion horizontal libre minima agua potable - drenaje", Q["sep_h_ap_ds"], "m", sup),
          ("sepv", "Separacion vertical libre minima en cruces (plantilla del agua sobre lomo del drenaje)", Q["sep_v_ap_ds"], "m", sup),
          ("flecha", "Desvio maximo del eje de la calle respecto de la recta entre dos pozos", Q["flecha_max_ds"], "m", "Criterio de proyecto. Dato del trazo: cambiarlo aqui no mueve el plano")]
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
    filas_s = [(segs[r["seg"]]["id"], pvn(nodos, r["up"]), pvn(nodos, r["dn"]), r["desc"], segs[r["seg"]]["long"], r,
                E["vias"][segs[r["seg"]]["via"]].get("calle", "") if segs[r["seg"]]["via"] >= 0 else "franja de servicio") for r in D["rows"]]
    ent_ = bool(D["em"].get("entrega"))
    filas_s.append(("EM-01", pvn(nodos, D["salida"]), "ENTREGA" if ent_ else "PLANTA", "COLECTOR MUNICIPAL" if ent_ else "PLANTA", D["em"]["long"], D["em"],
                    "entrega al colector municipal (punto por definir): tramo nominal de 1 m" if ent_ else "emisor"))
    pzs = D.get("pozos") or sorted(nodos, key=lambda q: nodos[q]["num"])
    pze = D["em"].get("pozos", [])
    uz = 4 + len(pzs) + len(pze)
    for i, (tid, pi, pf, desc, lg, r, calle) in enumerate(filas_s):
        k = 5 + i
        fila(ws, k, [tid, pi, pf, desc, round(lg, 2), round(r["viv"], 2),
                     "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d)+SUMIF(CARCAMOS!$E$5:$E$%d,A%d,CARCAMOS!$C$5:$C$%d),2)" % (k, u, k, u, uc, k, uc),
                     "=ROUNDUP(ROUND(G%d*PARAMETROS!$B$6,6),0)" % k, "=ROUND(H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % k,
                     "=ROUND(IF(H%d<1000,3.8,MAX(2.17,1+14/(4+SQRT(H%d/1000)))),2)" % (k, k), "=ROUND(MAX(%s,0.5*H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400),2)" % (PH["qmin"], k),
                     "=ROUND(H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400*IF(H%d<1000,3.8,MAX(2.17,1+14/(4+SQRT(H%d/1000)))),2)" % (k, k, k),
                     "=ROUND(H%d*PARAMETROS!$B$7*PARAMETROS!$B$10/86400*IF(H%d<1000,3.8,MAX(2.17,1+14/(4+SQRT(H%d/1000))))*PARAMETROS!$B$12,2)" % (k, k, k), round(r["zu"], 2), round(r["zd"], 2), round(r["iu"], 2), round(r["idn"], 2),
                     "=ROUND((P%d-Q%d)/E%d*1000,2)" % (k, k, k), round(r["d"] * 100, 2),
                     "=ROUND(0.312/PARAMETROS!$B$11*(S%d/100)^(8/3)*SQRT(R%d/1000)*1000,2)" % (k, k), "=ROUND(T%d/1000/(PI()*(S%d/100)^2/4),2)" % (k, k),
                     "=ROUND(M%d/T%d,2)" % (k, k), "=ROUND(N%d-P%d,2)" % (k, k), "=ROUND(O%d-Q%d,2)" % (k, k),
                     f_yd("(K%d/T%d)" % (k, k)), f_v("Y%d" % k, "U%d" % k), f_yd("(M%d/T%d)" % (k, k)), f_v("AA%d" % k, "U%d" % k),
                     '=IF(AND(AA%d<=%s,Z%d>=%s,AB%d<=%s,W%d<=%s,X%d<=%s,%s),"CUMPLE","REVISAR")' % (k, PH["llen"], k, PH["vmin"], k, PH["vmax"], k, PH["pmax"], k, PH["pmax"],
                                                                                                    "TRUE" if tid == "EM-01" else "E%d<=%s" % (k, PH["sep"])),
                     '=TRIM(IF(AA%d>%s,"llenado ","")&IF(Z%d<%s,"velocidad minima ","")&IF(AB%d>%s,"velocidad maxima ","")&IF(MAX(W%d,X%d)>%s,"profundidad ","")&%s)' % (
                         k, PH["llen"], k, PH["vmin"], k, PH["vmax"], k, k, PH["pmax"], '""' if tid == "EM-01" else 'IF(E%d>%s,"separacion entre pozos","")' % (k, PH["sep"])),
                     "=IFERROR(ROUND(Q%d-INDEX(POZOS!$E$5:$E$%d,MATCH(C%d,POZOS!$A$5:$A$%d,0)),2),0)" % (k, uz, k, uz), calle], azul=(18,))
    for k in range(5, u + 1):
        ws.cell(k, 8).number_format = "#,##0"  # habitantes enteros
    wp["B22"].number_format = "#,##0"
    fila(ws, u + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % u, "=ROUND(SUM(F5:F%d),2)" % u], negr=True)
    fila(ws, u + 2, ["Tramos por revisar", "", "", "", '=COUNTIF(AC5:AC%d,"REVISAR")' % u])
    fila(ws, u + 3, ["Separacion maxima entre pozos (m)", "", "", "", "=ROUND(MAX(E5:E%d),2)" % (u - 1)])
    fila(ws, u + 5, ["Los gastos maximo instantaneo y extraordinario se calculan con el gasto medio y el coeficiente de Harmon sin redondear; por eso pueden diferir un centesimo del producto de las columnas I y J. "
                     "El emisor (EM-01) no se revisa por separacion: sus pozos intermedios se declaran en el plano y en la memoria."])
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
    PB_ = "ROUNDUP(ROUND(C%d*PARAMETROS!$B$6,6),0)"  # habitantes enteros, hacia arriba
    for i, c in enumerate(D["carc"]):
        k = 5 + i
        fila(wc, k, [c["id"], pvn(nodos, c["nodo"]), "=ROUND(SUMIF(SANITARIO!$D$5:$D$%d,A%d,SANITARIO!$G$5:$G$%d)+SUMIF($E$5:$E$%d,A%d,$C$5:$C$%d),2)" % (u, k, u, uc, k, uc),
                     pvn(nodos, c["dest"]), c["desc"], "=ROUND(%s*PARAMETROS!$B$7*PARAMETROS!$B$10/86400,2)" % (PB_ % k),
                     "=ROUND(F%d*IF(%s<1000,3.8,MAX(2.17,1+14/(4+SQRT(%s/1000)))),2)" % (k, PB_ % k, PB_ % k), round(c["long"], 2), round(c["desnivel"], 2),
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
        fila(wz, 5 + i, [pvn(nodos, kk), round(nodos[kk]["xy"][0], 2), round(nodos[kk]["xy"][1], 2), round(nodos[kk]["zr"], 2), round(iv, 2), "=ROUND(D%d-E%d,2)" % (5 + i, 5 + i),
                         '=IF(F%d>%s,"especial por profundidad",IF(SUMPRODUCT(MAX((SANITARIO!$C$5:$C$%d=A%d)*SANITARIO!$AE$5:$AE$%d))>%s,"con caida","%s"))' % (
                             5 + i, PH["pmax"], u, 5 + i, u, PH["caida"], "cabeza de atarjea" if nodos[kk].get("cabeza") else "comun") if kk not in cn else "carcamo de bombeo",
                         '=IF(F%d<=%s,"CUMPLE","REVISAR")' % (5 + i, PH["pmax"])])
    for j, z_ in enumerate(pze):
        k = 5 + len(pzs) + j
        fila(wz, k, ["PV-%02d" % z_["pv"], round(z_["xy"][0], 2), round(z_["xy"][1], 2), round(z_["zr"], 2), round(z_["inv"], 2), "=ROUND(D%d-E%d,2)" % (k, k),
                     '=IF(F%d>%s,"especial por profundidad","de paso en el emisor")' % (k, PH["pmax"]), '=IF(F%d<=%s,"CUMPLE","REVISAR")' % (k, PH["pmax"])])
    fila(wz, uz + 2, ["Tipo: con caida cuando alguna llegada queda mas arriba de la plantilla del pozo que la caida de PARAMETROS (columna AE de SANITARIO); especial cuando rebasa la profundidad maxima de pozo comun."])
    # --- agua potable
    wa = wb.create_sheet("AGUA_POTABLE")
    hoja(wa, "RED DE AGUA POTABLE: GASTOS, PERDIDAS Y PRESIONES POR TRAMO (dinamica con gasto maximo horario y estatica sin gasto)",
         ["Tramo", "Crucero inicio", "Crucero fin", "Alimentado por", "Longitud (m)", "Viviendas propias", "Viviendas acumuladas", "Q max. horario (l/s)", "Diametro (mm)",
          "Velocidad (m/s)", "Perdida hf (m)", "Valvula reductora al inicio (VRP)", "Cota terreno inicio (m)", "Cota terreno fin (m)", "Piezometrica estatica (m)",
          "Piezometrica dinamica inicio (m)", "Piezometrica dinamica fin (m)", "Presion estatica fin (mca)", "Presion dinamica fin (mca)", "Estatus", "Calle",
          "Distancia entre ejes agua - drenaje (m)", "Diametro del drenaje de la calle (cm)", "Separacion horizontal libre (m)", "Estatus de la separacion"],
         [10, 10, 10, 12, 11, 11, 12, 12, 10, 10, 10, 12, 12, 12, 13, 13, 13, 12, 12, 16, 18, 13, 13, 13, 14])
    SH = sep_horizontal(E, Q, segsA, A)
    ua = 4 + len(A["rows"])
    for i, r in enumerate(A["rows"]):
        k = 5 + i
        s = segsA[r["seg"]]
        al = "MATCH(D%d,$A$5:$A$%d,0)" % (k, ua)
        fila(wa, k, [s["id"], "C-%02d" % nodosA[r["up"]]["num"], "C-%02d" % nodosA[r["dn"]]["num"], segsA[r["alim"]]["id"] if r["alim"] is not None else "FUENTE",
                     round(s["long"], 2), round(r["viv"], 2), "=ROUND(F%d+SUMIF($D$5:$D$%d,A%d,$G$5:$G$%d),2)" % (k, ua, k, ua),
                     "=ROUND(ROUNDUP(ROUND(G%d*PARAMETROS!$B$6,6),0)*PARAMETROS!$B$7*PARAMETROS!$B$8*PARAMETROS!$B$9/86400,2)" % k, round(r["d"] * 1000, 2),
                     "=ROUND(H%d/1000/(PI()*(I%d/1000)^2/4),2)" % (k, k),
                     "=ROUND(10.674*(H%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(I%d/1000)^4.871)*E%d,2)" % (k, k, k),
                     "VRP" if r.get("vrp") else "", round(nodosA[r["up"]]["zr"], 2), round(nodosA[r["dn"]]["zr"], 2),
                     '=ROUND(IF(L%d="VRP",MIN(M%d+%s,IF(D%d="FUENTE",PARAMETROS!$B$14,INDEX($O$5:$O$%d,%s))),IF(D%d="FUENTE",PARAMETROS!$B$14,INDEX($O$5:$O$%d,%s))),2)' % (k, k, PH["vrp"], k, ua, al, k, ua, al),
                     '=ROUND(MIN(O%d,IF(D%d="FUENTE",PARAMETROS!$B$14,INDEX($Q$5:$Q$%d,%s))),2)' % (k, k, ua, al), "=ROUND(P%d-K%d,2)" % (k, k),
                     "=ROUND(O%d-N%d,2)" % (k, k), "=ROUND(Q%d-N%d,2)" % (k, k),
                     '=IF(R%d>PARAMETROS!$B$16,"ALTA: REVISAR",IF(S%d<PARAMETROS!$B$15,"BAJA: REVISAR","CUMPLE"))' % (k, k), E["vias"][s["via"]].get("calle", ""),
                     SH[s["id"]]["eje"], round(SH[s["id"]]["dds"] * 100, 2) if SH[s["id"]]["dds"] else "sin drenaje",
                     ('=ROUND(V%d-I%d/2000-W%d/200,2)' % (k, k, k)) if SH[s["id"]]["dds"] else "",
                     ('=IF(X%d>=%s,"CUMPLE","REVISAR")' % (k, PH["seph"])) if SH[s["id"]]["dds"] else "no aplica"], azul=(8, 11))
    fila(wa, ua + 1, ["TOTAL", "", "", "", "=ROUND(SUM(E5:E%d),2)" % ua, "=ROUND(SUM(F5:F%d),2)" % ua], negr=True)
    fila(wa, ua + 2, ["Valvulas reductoras", "", "", "", '=COUNTIF(L5:L%d,"VRP")' % ua])
    fila(wa, ua + 3, ["Presion estatica maxima (mca)", "", "", "", "=ROUND(MAX(R5:R%d),2)" % ua]); fila(wa, ua + 4, ["Presion dinamica minima (mca)", "", "", "", "=ROUND(MIN(S5:S%d),2)" % ua])
    fila(wa, ua + 5, ["Tramos por revisar", "", "", "", '=COUNTIF(T5:T%d,"*REVISAR")' % ua])
    fila(wa, ua + 7, ["Nota: la presion maxima se revisa sin gasto (estatica) y la minima con el gasto maximo horario (dinamica). Escribir VRP en la columna L coloca una valvula reductora al inicio del tramo: "
                      "de ahi hacia abajo la piezometrica parte de la cota del crucero mas la presion de salida de PARAMETROS."])
    rh = ua + 10
    fila(wa, rh - 1, ["HIDRANTES CONTRA INCENDIO (verificacion declarada: la separacion y el diametro minimo son supuestos de PARAMETROS; no se reviso la red con gasto de incendio)"], negr=True)
    for j, c_ in enumerate(["Hidrante", "Crucero", "Tramo que lo alimenta", "Diametro (mm)", "Presion dinamica (mca)", "Estatus"]):
        x = wa.cell(rh, j + 1, c_); x.font, x.fill, x.border = fe, rell, bd
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wa.row_dimensions[rh].height = 44
    for i, h in enumerate(A.get("hid", [])):
        k = rh + 1 + i
        mt = "MATCH(C%d,$A$5:$A$%d,0)" % (k, ua)
        fila(wa, k, [h["id"], "C-%02d" % nodosA[h["nodo"]]["num"], segsA[h["alim"]]["id"], "=ROUND(INDEX($I$5:$I$%d,%s),2)" % (ua, mt),
                     ("=ROUND(INDEX($P$5:$P$%d,%s)-INDEX($M$5:$M$%d,%s),2)" if h["tanque"] else "=ROUND(INDEX($S$5:$S$%d,%s),2)") % ((ua, mt, ua, mt) if h["tanque"] else (ua, mt)),
                     '=IF(D%d>=%s,"CUMPLE","REVISAR: diametro")' % (k, PH["hdia"])])
    fila(wa, rh + 2 + len(A.get("hid", [])), ["Hidrantes por revisar", "", "", "", '=COUNTIF(F%d:F%d,"REVISAR*")' % (rh + 1, rh + max(len(A.get("hid", [])), 1))])
    def enc_(r_, cols_):
        for j, c_ in enumerate(cols_):
            x = wa.cell(r_, j + 1, c_); x.font, x.fill, x.border = fe, rell, bd
            x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        wa.row_dimensions[r_].height = 44

    # linea de alimentacion del tanque al crucero de conexion
    rl = rh + 5 + len(A.get("hid", []))
    tq = A.get("tanque")
    fila(wa, rl - 1, ["FUENTE: " + ("tanque elevado en %s junto al punto alto, con linea de alimentacion LA-01 al crucero de conexion" % tq["tipo"] if tq else
                                   "punto de conexion a la red municipal en el crucero mas alto (no hay area de cesion o de infraestructura junto al punto alto para un tanque); debe dar la carga de PARAMETROS")], negr=True)
    if tq:
        enc_(rl, ["Linea", "De", "A", "Longitud (m)", "Q max. horario total (l/s)", "Diametro (mm)", "Velocidad (m/s)", "Perdida hf (m)", "Nivel minimo del agua en el tanque (m)", "Terreno en el tanque (m)",
                  "Altura del nivel minimo sobre el terreno (m)"])
        fila(wa, rl + 1, ["LA-01", "TANQUE", "C-%02d" % nodosA[A["fuente"]]["num"], round(tq["long"], 2), "=PARAMETROS!$B$25", round(tq["d"] * 1000, 2), "=ROUND(E%d/1000/(PI()*(F%d/1000)^2/4),2)" % (rl + 1, rl + 1),
                          "=ROUND(10.674*(E%d/1000)^1.852/(PARAMETROS!$B$13^1.852*(F%d/1000)^4.871)*D%d,2)" % (rl + 1, rl + 1, rl + 1), "=ROUND(PARAMETROS!$B$14+H%d,2)" % (rl + 1), round(tq["zt"], 2),
                          "=ROUND(I%d-J%d,2)" % (rl + 1, rl + 1)], azul=(5,))
    # cruces con el drenaje: separacion vertical
    CR = ver_cruces(E, Q, segsA, A)
    rc = rl + 5
    fila(wa, rc - 1, ["CRUCES AGUA POTABLE - DRENAJE (verificacion declarada: el agua pasa por arriba; colchon del agua y separacion minima son supuestos de PARAMETROS)"], negr=True)
    enc_(rc, ["Cruce", "Tramo de agua", "Tramo de drenaje", "X", "Y", "Profundidad del lomo del drenaje (m)", "Diametro del agua (mm)", "Profundidad de la plantilla del agua (m)", "Separacion vertical libre (m)", "Estatus"])
    for i, c in enumerate(CR):
        k = rc + 1 + i
        fila(wa, k, [c["id"], c["ap"], c["ds"], round(c["xy"][0], 2), round(c["xy"][1], 2), c["prof"], "=ROUND(INDEX($I$5:$I$%d,MATCH(B%d,$A$5:$A$%d,0)),2)" % (ua, k, ua),
                     "=ROUND(%s+G%d/1000,2)" % (PH["apc"], k), "=ROUND(F%d-H%d,2)" % (k, k), '=IF(I%d>=%s,"CUMPLE","REVISAR")' % (k, PH["sepv"])])
    if not CR:
        fila(wa, rc + 1, ["sin cruces"])
    fila(wa, rc + 2 + max(len(CR), 1), ["Cruces por revisar", "", "", "", '=COUNTIF(J%d:J%d,"REVISAR")' % (rc + 1, rc + max(len(CR), 1))])
    fila(wa, rc + 3 + max(len(CR), 1), ["Separacion horizontal: tramos por revisar", "", "", "", '=COUNTIF(Y5:Y%d,"REVISAR")' % ua])
    # --- pluvial: gasto por punto bajo
    adyA = {}
    for i, s in enumerate(segsA):
        adyA.setdefault(s["a"], []).append((s["b"], i)); adyA.setdefault(s["b"], []).append((s["a"], i))
    PE = calc_esc(E, Q, nodosA, segsA, adyA)
    wl = wb.create_sheet("PLUVIAL")
    hoja(wl, "GASTO PLUVIAL POR PUNTO BAJO (metodo racional, Q = 2.778 C i A)", ["Punto bajo", "Crucero", "X", "Y", "Area tributaria (ha)", "Gasto (l/s)", "Tipo de punto bajo", "Obra que requiere (alcance pendiente, sin dimensionar)", "Distancia al area de cesion mas cercana (m)"],
         [22, 12, 14, 14, 14, 14, 24, 84, 16])
    ul = 4 + max(len(PE["bajos"]), 1)
    for i, b in enumerate(PE["bajos"]):
        k = 5 + i
        fila(wl, k, [b["id"], "C-%02d" % nodosA[b["nodo"]]["num"], round(nodosA[b["nodo"]]["xy"][0], 2), round(nodosA[b["nodo"]]["xy"][1], 2), round(b["area"], 2),
                     "=ROUND(2.778*PARAMETROS!$B$30*PARAMETROS!$B$31*E%d,2)" % k, b["tipo"], b["obra"], b["cesion"] if b["cesion"] is not None else "sin area de cesion"])
    fila(wl, ul + 1, ["TOTAL A PUNTOS BAJOS", "", "", "", "=ROUND(SUM(E5:E%d),2)" % ul, "=ROUND(SUM(F5:F%d),2)" % ul], negr=True)
    fila(wl, ul + 2, ["Fuera de vialidad (areas verdes y cesion)", "", "", "", "=ROUND(PARAMETROS!$B$32-E%d,2)" % (ul + 1), "=ROUND(2.778*PARAMETROS!$B$30*PARAMETROS!$B$31*E%d,2)" % (ul + 2)])
    fila(wl, ul + 3, ["TOTAL DEL PREDIO", "", "", "", "=ROUND(E%d+E%d,2)" % (ul + 1, ul + 2), "=ROUND(2.778*PARAMETROS!$B$30*PARAMETROS!$B$31*E%d,2)" % (ul + 3)], negr=True)
    fila(wl, ul + 5, ["Periodo de retorno declarado (anos)", "", "", "", "=%s" % PH["tr"]]); fila(wl, ul + 6, ["Duracion declarada (min)", "", "", "", "=%s" % PH["dur"]])
    fila(wl, ul + 7, ["Intensidad de diseno (mm/h)", "", "", "", "=PARAMETROS!$B$31"])
    fila(wl, ul + 4, ["Gasto que llega a puntos bajos cerrados (l/s)", "", "", "", "", '=ROUND(SUMIF(G5:G%d,"*cerrado",F5:F%d),2)' % (ul, ul)])
    fila(wl, ul + 10, ["Alcance pendiente: no se disenaron bocas de tormenta ni colectores pluviales. Cada punto bajo cerrado acumula su gasto sin salida por la superficie y requiere la obra de la columna H, su diseno y el permiso de descarga."])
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
          ("Separacion minima entre postes, registros y transformadores, y a pozos, cruceros de agua e hidrantes", QE["sep_min_equipos"], "m",
           "Supuesto de proyecto (sep_min_equipos); confirmar con CFE y con el organismo operador de agua"),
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
    ra = rs + 17  # circuitos de alumbrado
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
    fila(we, rs + 14, ["Pares de equipos (poste, registro, transformador) a menos de la separacion minima", len(R.get("choques", [])), "par", 0, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 14, rs + 14)])
    fila(we, rs + 15, ["Equipos a menos de la separacion minima de un pozo de visita, crucero de agua o hidrante", int(R.get("sobre_otras", 0)), "pieza", 0, '=IF(B%d<=D%d,"CUMPLE","REVISAR")' % (rs + 15, rs + 15)])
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
    hoja(wx, "TERRACERIAS A SUBRASANTE POR CADENAMIENTO (estaciones en los cruces y a cada 20 m; areas con talud y terreno a nivel en la seccion; caja de pavimento solo bajo el arroyo; volumen por promedio de areas extremas)",
         ["Calle", "Tramo", "Cadenamiento (m)", "Terreno natural (m)", "Rasante (m)", "Caja de pavimento (m)", "Subrasante (m)", "Ancho de corona (m)", "Ancho de arroyo (m)",
          "Rasante sobre terreno despalmado (m)", "Subrasante sobre terreno despalmado (m)", "Area de corte (m2)", "Area de terraplen (m2)", "Ancho de despalme (m)", "Distancia (m)",
          "Volumen de corte (m3)", "Volumen de terraplen (m3)", "Volumen de despalme (m3)", "Altura en el eje: rasante menos terreno (m)",
          "Curva masa del tramo: acumulado de corte x compactacion menos terraplen (m3 compactos)", "Aviso de altura"], [18, 9, 13, 13, 12, 11, 12, 11, 11, 13, 13, 12, 12, 12, 10, 13, 13, 13, 13, 18, 30])
    hlim = float(E["P"].get("altura_max_talud", 3.0))
    k = 5
    prim = k
    for j, f in enumerate(TE["filas"]):
        v = f["via"]
        ini = j == 0 or TE["filas"][j - 1]["via"] is not v
        fila(wx, k, [v.get("calle", ""), v["id"], round(cad_de(v, f["s"]), 2), f["tn"], f["ras"], "=PAVIMENTO!$B$%d" % ((RA if v.get("tipo") == "C" else RL) + 6),
                     "=ROUND(E%d-F%d,2)" % (k, k), f["R"], f["arroyo"], "=ROUND(E%d-(D%d-$X$5),2)" % (k, k), "=ROUND(G%d-(D%d-$X$5),2)" % (k, k),
                     "=ROUND(I%d*MAX(0,-K%d)+(H%d-I%d)*MAX(0,-J%d)+%s*MAX(0,-J%d)^2,2)" % (k, k, k, k, k, tal, k),
                     "=ROUND(I%d*MAX(0,K%d)+(H%d-I%d)*MAX(0,J%d)+%s*MAX(0,J%d)^2,2)" % (k, k, k, k, k, tal, k),
                     "=ROUND(H%d+2*%s*ABS(J%d),2)" % (k, tal, k), 0 if ini else f["d"],
                     0 if ini else "=ROUND((L%d+L%d)/2*O%d,2)" % (k - 1, k, k), 0 if ini else "=ROUND((M%d+M%d)/2*O%d,2)" % (k - 1, k, k),
                     0 if ini else "=ROUND((N%d+N%d)/2*O%d*$X$5,2)" % (k - 1, k, k), "=ROUND(E%d-D%d,2)" % (k, k),
                     "=ROUND(P%d*$X$7-Q%d,2)" % (k, k) if ini else "=ROUND(T%d+P%d*$X$7-Q%d,2)" % (k - 1, k, k),
                     '=IF(ABS(S%d)>$X$17,"MAYOR AL LIMITE: muro o estudio de taludes","")' % k])
        k += 1
    fila(wx, k, ["TOTAL"] + [""] * 14 + ["=ROUND(SUM(P%d:P%d),2)" % (prim, k - 1), "=ROUND(SUM(Q%d:Q%d),2)" % (prim, k - 1), "=ROUND(SUM(R%d:R%d),2)" % (prim, k - 1)], negr=True)
    for j, (c, a_) in enumerate((("BALANCE DE TERRACERIAS", 46), ("Valor", 14), ("Criterio", 70))):
        x = wx.cell(4, 23 + j, c); x.font, x.fill, x.border = fe, rell, bd
        wx.column_dimensions[x.column_letter].width = a_
    bal = [("Espesor de despalme (m)", TE["despalme"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Factor de abundamiento (m3 sueltos por m3 en banco)", TE["abundamiento"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Factor de compactacion (m3 compactos por m3 en banco)", TE["compactacion"], "Supuesto: confirmar con mecanica de suelos", True),
           ("Corte a subrasante, medido en banco (m3)", "=P%d" % k, "Suma de la tabla", False),
           ("Terraplen a subrasante, compacto (m3)", "=Q%d" % k, "Suma de la tabla", False),
           ("Despalme (m3)", "=R%d" % k, "Suma de la tabla; se retira aparte y no se usa en terraplen", False),
           ("Corte abundado para acarreo (m3 sueltos)", "=ROUND(X8*X6,2)", "Corte por factor de abundamiento", False),
           ("Terraplen que se forma con el corte (m3 compactos)", "=ROUND(X8*X7,2)", "Corte por factor de compactacion; supone que todo el corte sirve para terraplen", False),
           ("Balance: sobra (+) o falta (-) (m3 compactos)", "=ROUND(X12-X9,2)", "Terraplen formado menos terraplen requerido", False),
           ("Material de prestamo de banco (m3 en banco)", "=ROUND(MAX(0,-X13)/X7,2)", "Solo si el balance es negativo", False),
           ("Sobrante a tiro (m3 sueltos)", "=ROUND(MAX(0,X13)/X7*X6,2)", "Solo si el balance es positivo", False),
           ("Despalme a tiro (m3 sueltos)", "=ROUND(X10*X6,2)", "Despalme por factor de abundamiento", False),
           ("Altura limite de corte o terraplen en el eje sin muro (m)", hlim, "Parametro altura_max_talud; arriba de esta altura la columna U avisa", True),
           ("Altura maxima de corte en el eje, en las estaciones de la tabla (m)", "=ROUND(MAX(0,-MIN(S%d:S%d)),2)" % (prim, k - 1), "De la columna S; el plano da la maxima del perfil a cada 5 m y puede diferir centimetros", False),
           ("Altura maxima de terraplen en el eje, en las estaciones de la tabla (m)", "=ROUND(MAX(0,MAX(S%d:S%d)),2)" % (prim, k - 1), "De la columna S; el plano da la maxima del perfil a cada 5 m y puede diferir centimetros", False)]
    for i, t in enumerate(["Metodo: en cada estacion se calcula el area de corte y de terraplen de la seccion; el volumen entre dos estaciones es el promedio de sus areas por la distancia.",
                           "La seccion toma el terreno a nivel en el sentido transversal (cota del eje) y taludes iguales en corte y terraplen; es un volumen de anteproyecto.",
                           "Curva masa (columna T): si sube, en ese tramo sobra corte; si baja, falta material. El ultimo valor de cada tramo es su sobrante (+) o faltante (-).",
                           "La rasante de esta hoja es la misma de los perfiles del plano N-R-02, con el empate a la guarnicion de la avenida ya incluido."]):
        wx.cell(26 + i, 23, t).font = f0
    for i, (c, val, nota, az) in enumerate(bal):
        for j, q in enumerate((c, val, nota)):
            x = wx.cell(5 + i, 23 + j, q); x.border = bd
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
              ("Adoquin: " + FUENTES_VIAL["adoquin"] + " Aqui la cama es de 3 cm y a = 0.42 sobre 11 cm da ese mismo SN; validar con el fabricante y mecanica de suelos." if Q["pavimento"] == "adoquin" else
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
    import json
    U_ = json.load(open(a.params, encoding="utf-8")) if a.params else {}
    Q.update(U_)
    for k_ in ("pavimento", "geocelda"):  # si el usuario no lo indica aqui, se hereda el que uso la lotificacion
        if k_ not in U_ and E["P"].get(k_) is not None:
            Q[k_] = E["P"][k_]
    ent = None
    if a.dxf:  # dibujo original como fondo tenue
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import trazo_organico as T
        ent = T.leer_dxf(a.dxf, dict(E["P"]))[3]
    os.makedirs(a.out, exist_ok=True)
    base = os.path.join(a.out, E["P"]["proyecto"].replace(" ", "_"))
    nodos, segs, ady = red(E, Q)
    juego = Juego(base)  # las laminas se emiten juntas al final: numeradas "n de N", con indice y PDF unico
    nm = plano_lot(E, ent, base)
    plano_vtra(E, ent, base, Q)
    mal = plano_ras(E, ent, base, nodos, Q)
    acd = plano_acd(E, ent, base)
    nS, sS, aS = red_ds(E, Q, nodos, segs, ady)
    D = calc_ds(E, Q, nS, sS, aS); rd = plano_ds(E, ent, base, Q, nS, sS, D)
    A = calc_ap(E, Q, nodos, segs, ady); ra = plano_ap(E, ent, base, Q, nodos, segs, A)
    R = calc_re(E, Q, nodos, segs, ady); rr = planos_re(E, ent, base, Q, nodos, segs, R)
    re_ = plano_esc(E, ent, base, Q, nodos, segs, ady)
    rp_ = plano_pav(E, ent, base, Q)
    juego.emitir()
    memoria(E, Q, nodos, segs, D, A, R, base + "_memoria_calculo.xlsx", nS, sS)
    import json
    print(json.dumps(dict(manzanas=nm, calles=len({v.get("calle") for v in E["vias"]}), tramos=len(segs), nodos=len(nodos), rasantes_fuera=mal, cesion=acd,
                          sanitario=rd, agua=ra, electrico=rr, pluvial=re_, pavimento=rp_), indent=1, default=float))


if __name__ == "__main__":
    import entradas  # revisa las entradas y convierte cualquier falla en un mensaje llano, sin traza
    entradas.correr(main, "planos")
