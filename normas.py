#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""normas.py - Criterios normativos por estado para la lotificacion.

Cada estado es un archivo JSON de la carpeta normas/ (ver normas/README.md). Este modulo los carga, los valida y los
traduce a los parametros que usa motor.py (zona, superficie y frente minimos, cesion objetivo, secciones viales).

Uso desde otro programa:
    import normas
    normas.listar_estados()                      -> ["aguascalientes", "chihuahua", ...]
    N = normas.cargar("nayarit")                 -> diccionario validado
    R = normas.aplicar(P, "nayarit", "popular")  -> R["P"] parametros para el motor, R["sin_fuente"], R["advertencias"]
Uso en consola:
    python3 normas.py                 lista los estados y sus tipos
    python3 normas.py nayarit         resumen del estado y datos sin fuente

Los datos son de referencia para anteproyecto: los reglamentos municipales pueden ser mas estrictos y la norma debe
confirmarse en su texto vigente antes de cualquier tramite.
"""
import copy
import json
import math
import os
import sys
import unicodedata

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "normas")
SIN_FUENTE = "sin fuente verificada: capturar del ordenamiento vigente"
ADVERTENCIA = ("Los reglamentos y programas municipales pueden ser mas estrictos que la norma estatal y la ley pudo reformarse despues de la consulta: "
               "confirmar el texto vigente y la norma municipal antes de cualquier tramite.")
# base sobre la que la ley calcula la cesion -> como la entiende el programa
BASES = {
    "bruta": "superficie total del predio",
    "neta_sin_vialidad": "superficie total menos vialidades y areas no donables",
    "vendible": "superficie vendible (lotes habitacionales y comerciales)",
    "total_menos_vialidad_primaria_y_restricciones": "superficie total menos vialidades primarias y restricciones",
    "neta_urbanizada_sin_definicion_verificada": "superficie neta urbanizada (definicion sin verificar: se aplica al area bruta)",
}
DATOS_TIPO = ("cesion_pct", "base_cesion", "lote_min_m2", "frente_min_m", "densidad_max", "cerrada_max_m", "retorno", "obras_minimas")
DATOS_VIA = ("derecho_via_m", "arroyo_m", "banqueta_m")
NOMBRES = {"cesion_pct": "porcentaje de cesion o donacion", "base_cesion": "base de calculo de la cesion", "lote_min_m2": "superficie minima de lote",
           "frente_min_m": "frente minimo de lote", "densidad_max": "densidad maxima", "cerrada_max_m": "largo maximo de calle cerrada",
           "retorno": "dimension del retorno", "obras_minimas": "obras minimas de urbanizacion", "derecho_via_m": "derecho de via", "banqueta_m": "banqueta"}


def clave(estado):
    """'Nuevo León' -> 'nuevo_leon'."""
    s = unicodedata.normalize("NFKD", str(estado or "")).encode("ascii", "ignore").decode("ascii")
    return "_".join(s.strip().lower().replace("-", " ").split())


def listar_estados():
    if not os.path.isdir(DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(DIR) if f.endswith(".json"))


def _es_dato(x):
    return isinstance(x, dict) and "valor" in x and "articulo" in x and "fuente" in x


def validar(N):
    """Devuelve la lista de errores de estructura de una norma (vacia si esta bien)."""
    e = []
    if not isinstance(N, dict):
        return ["la norma no es un objeto JSON"]
    for k in ("estado", "clave", "ordenamientos", "tipos", "tipo_omision", "notas"):
        if k not in N:
            e.append("falta '%s'" % k)
    if e:
        return e
    O = N["ordenamientos"]
    if not isinstance(O, dict) or not O:
        e.append("'ordenamientos' debe traer al menos un ordenamiento")
        O = {}
    for k, o in O.items():
        for c in ("nombre", "url", "consulta"):
            if not (isinstance(o, dict) and o.get(c)):
                e.append("ordenamiento %s: falta '%s'" % (k, c))
        if isinstance(o, dict) and not str(o.get("url", "")).startswith("http"):
            e.append("ordenamiento %s: la liga debe empezar con http" % k)

    def dato(d_, donde):
        if not _es_dato(d_):
            e.append("%s: debe ser un dato con valor, articulo y fuente" % donde)
            return
        if d_["valor"] is None:
            if SIN_FUENTE not in str(d_.get("nota", "")):
                e.append("%s: un dato en null lleva la nota '%s'" % (donde, SIN_FUENTE))
        else:
            if not d_["articulo"]:
                e.append("%s: falta el articulo" % donde)
            if d_["fuente"] not in O:
                e.append("%s: la fuente '%s' no esta en ordenamientos" % (donde, d_["fuente"]))

    T_ = N["tipos"]
    if not isinstance(T_, dict) or not T_:
        e.append("'tipos' debe traer al menos un tipo de fraccionamiento")
        T_ = {}
    if N["tipo_omision"] not in T_:
        e.append("tipo_omision '%s' no esta en tipos" % N["tipo_omision"])
    for tk, t in T_.items():
        if not isinstance(t, dict) or not t.get("nombre"):
            e.append("tipo %s: falta 'nombre'" % tk)
            continue
        for c in DATOS_TIPO:
            if c not in t:
                e.append("tipo %s: falta '%s'" % (tk, c))
            else:
                dato(t[c], "tipo %s, %s" % (tk, c))
        for c in ("cesion_m2_por_vivienda", "fondo_min_m", "cos", "cus"):
            if c in t:
                dato(t[c], "tipo %s, %s" % (tk, c))
        b = t.get("base_cesion")
        if _es_dato(b) and b["valor"] is not None and b["valor"] not in BASES:
            e.append("tipo %s: base_cesion '%s' no es valida (%s)" % (tk, b["valor"], ", ".join(BASES)))
        dm = t.get("densidad_max")
        if _es_dato(dm) and dm["valor"] is not None and dm.get("unidad") not in ("viv/ha", "hab/ha"):
            e.append("tipo %s: densidad_max lleva unidad 'viv/ha' o 'hab/ha'" % tk)
        for c in ("cesion_pct", "lote_min_m2", "frente_min_m", "cerrada_max_m", "cesion_m2_por_vivienda", "fondo_min_m", "cos", "cus"):
            v = t.get(c, {}).get("valor") if isinstance(t.get(c), dict) else None
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0):
                e.append("tipo %s: %s debe ser un numero positivo" % (tk, c))
        p = t.get("cesion_pct", {}).get("valor") if isinstance(t.get("cesion_pct"), dict) else None
        if isinstance(p, (int, float)) and p > 60:
            e.append("tipo %s: cesion_pct fuera de rango" % tk)
        V = t.get("vialidades")
        if not isinstance(V, dict):
            e.append("tipo %s: falta 'vialidades'" % tk)
            continue
        for vk, v in V.items():
            for c in DATOS_VIA:
                if not isinstance(v, dict) or c not in v:
                    e.append("tipo %s, vialidad %s: falta '%s'" % (tk, vk, c))
                else:
                    dato(v[c], "tipo %s, vialidad %s, %s" % (tk, vk, c))
    for i, x in enumerate(N.get("no_computa_cesion") or []):
        dato(x, "no_computa_cesion[%d]" % i)
    eq = N.get("equivalencia_motor") or {}
    for k in eq:
        if k not in ("local", "colectora"):
            e.append("equivalencia_motor: clave '%s' desconocida (local o colectora)" % k)
    return e


def cargar(estado):
    """Lee y valida normas/<estado>.json. ValueError si el estado no existe o el archivo esta mal formado."""
    k = clave(estado)
    ruta = os.path.join(DIR, k + ".json")
    if not k or not os.path.isfile(ruta):
        raise ValueError("no hay norma para el estado '%s'. Estados disponibles: %s. Para agregar uno, ver normas/README.md." % (estado, ", ".join(listar_estados()) or "ninguno"))
    try:
        N = json.load(open(ruta, encoding="utf-8"))
    except ValueError as x:
        raise ValueError("normas/%s.json no es un JSON valido: %s" % (k, x))
    err = validar(N)
    if err:
        raise ValueError("normas/%s.json tiene errores: %s" % (k, "; ".join(err[:8])))
    return N


def _v(t, c):
    d_ = t.get(c)
    return d_.get("valor") if isinstance(d_, dict) else None


def _cita(N, d_):
    o = N["ordenamientos"].get(d_.get("fuente")) or {}
    return "%s, art. %s" % (o.get("nombre", "s/f"), d_.get("articulo"))


def sin_fuente(N, tipo):
    """Datos del tipo que quedaron en null, como textos para avisar al usuario."""
    t = N["tipos"][tipo]
    out = []
    for c in DATOS_TIPO:
        if _v(t, c) is None:
            nota = str(t[c].get("nota", "")).replace(SIN_FUENTE, "").strip(" ()")
            out.append(NOMBRES[c] + ((" (" + nota + ")") if nota else ""))
    eq = N.get("equivalencia_motor") or {}
    for m in ("local", "colectora"):
        v = t["vialidades"].get(eq.get(m, m))
        for c in ("derecho_via_m", "banqueta_m"):
            if v is None or _v(v, c) is None:
                out.append("%s de la vialidad %s" % (NOMBRES[c], "local" if m == "local" else "de ingreso"))
    return out


def cesion_objetivo(t, P):
    """Porcentaje del area bruta que el motor debe reservar para cumplir la cesion del tipo. Devuelve (pct, explicacion) o (None, motivo)."""
    pct, base, m2v = _v(t, "cesion_pct"), _v(t, "base_cesion"), _v(t, "cesion_m2_por_vivienda")
    if pct is None and m2v is None:
        return None, "la norma no trae porcentaje de cesion con fuente"
    conserv = P.get("cesion_base_modo", "estimada") == "bruta"
    cand, txt = [], []
    if pct is not None:
        f, por = 1.0, "area bruta"
        if not conserv and base == "neta_sin_vialidad":
            f, por = 1.0 - P["meta_vialidad"][0] / 100.0, "area neta, estimada con la vialidad minima esperada de %.0f %%" % P["meta_vialidad"][0]
        elif not conserv and base == "vendible":
            f, por = P["meta_vendible"][1] / 100.0, "area vendible, estimada con el vendible maximo esperado de %.0f %%" % P["meta_vendible"][1]
        elif base not in (None, "bruta"):
            por = "area bruta (criterio conservador para la base '%s')" % BASES.get(base, base)
        cand.append(pct * f)
        txt.append("%.2f %% del %s" % (pct, por))
    if m2v is not None:
        L = P["lote"]
        a = max(L["frente"] * L["fondo"], L.get("area_min") or 0.0, 1.0)
        cand.append(100.0 * m2v / a * P["meta_vendible"][1] / 100.0)
        txt.append("%.0f m2 por vivienda con lote tipo de %.0f m2" % (m2v, a))
    return math.ceil(max(cand) * 100 - 1e-9) / 100.0, "; ".join(txt)


def aplicar(P, estado=None, tipo=None, usuario=None, zonas=None):
    """Traduce la norma del estado a los parametros del motor.

    P        parametros ya fusionados con los valores por omision del motor (no se modifica; se devuelve una copia).
    estado   nombre o clave del estado (por omision "jalisco").
    tipo     tipo de fraccionamiento del estado (por omision el del archivo; en Jalisco, la zona H1-U a H4-U).
    usuario  parametros tal como los escribio el usuario: lo que el usuario fijo a mano se respeta y solo se advierte.
    zonas    tabla ZONAS del motor (para no repetir en Jalisco valores que el motor ya trae).
    Devuelve un diccionario con: P, estado, tipo, zona (clave para el motor), zona_motor (sup, frente, cos, cus, dens, rf, rp),
    cesion (pct de la norma, base, objetivo sobre area bruta), ordenamientos, sin_fuente y advertencias.
    """
    U = usuario or {}
    N = cargar(estado or "jalisco")
    k = N["clave"]
    es_jal = k == "jalisco"
    tipo = tipo or (P.get("zona") if es_jal else None) or N["tipo_omision"]
    if tipo not in N["tipos"]:
        raise ValueError("el tipo de fraccionamiento '%s' no existe en %s. Tipos validos: %s." % (tipo, N["estado"], ", ".join(N["tipos"])))
    t = N["tipos"][tipo]
    P = copy.copy(P)
    for c in ("lote", "local", "colectora"):
        P[c] = dict(P[c])
    adv, L = [], P["lote"]
    sf = sin_fuente(N, tipo)
    for o in N["ordenamientos"].values():
        if o.get("vigencia") != "confirmada_en_fuente":
            adv.append("%s: vigencia del texto consultado sin confirmar. %s" % (o["nombre"], o.get("nota", "")))

    # zona para el motor
    sup, fr, fo = _v(t, "lote_min_m2"), _v(t, "frente_min_m"), _v(t, "fondo_min_m")
    if sup is None and fr and fo:
        sup = fr * fo
        adv.append("Superficie minima de lote tomada como frente por fondo minimos (%.2f x %.2f = %.2f m2): la ley no da la superficie." % (fr, fo, sup))
    dm, dens = t["densidad_max"], 10 ** 6
    if dm["valor"] is not None:
        if dm.get("unidad") == "viv/ha":
            dens = dm["valor"]
        elif P.get("habitantes_por_vivienda"):
            dens = dm["valor"] / float(P["habitantes_por_vivienda"])
        else:
            adv.append("Densidad maxima de %s hab/ha (art. %s): no se revisa sola porque la ley la da en habitantes; indique 'habitantes_por_vivienda' en los parametros para convertirla." % (dm["valor"], dm["articulo"]))
    cos, cus = _v(t, "cos") or P.get("cos"), _v(t, "cus") or P.get("cus")
    if not es_jal and not cos:
        adv.append("La norma estatal no fija COS: el plano de huellas (_cos) dibuja el lote completo. Indique 'cos' y 'cus' del programa municipal en los parametros.")
    Z = dict(sup=float(sup or 0.0), frente=float(fr or 0.0), cos=float(cos or 1.0), cus=float(cus or cos or 1.0), dens=dens,
             rf=float(_v(t, "restriccion_frontal_m") or 0.0), rp=float(_v(t, "restriccion_posterior_m") or 0.0))
    zona = t.get("zona_motor") or ("%s:%s" % (k, tipo))
    if es_jal and zonas and zona in zonas:
        dif = [c for c in Z if abs(float(zonas[zona][c]) - float(Z[c])) > 1e-9]
        if dif:
            adv.append("La tabla ZONAS del programa difiere de normas/jalisco.json en %s de %s: se conserva la del programa." % (", ".join(dif), zona))
        Z = dict(zonas[zona])

    if not es_jal:
        P["zona"] = zona
        # lote tipo: se sube al minimo del estado
        if fr and L["frente"] < fr - 1e-9:
            adv.append("Lote tipo: el frente de %.2f m se subio al minimo de %.2f m de %s." % (L["frente"], fr, N["estado"]))
            L["frente"] = float(fr)
        if fo and L["fondo"] < fo - 1e-9:
            adv.append("Lote tipo: el fondo de %.2f m se subio al minimo de %.2f m." % (L["fondo"], fo))
            L["fondo"] = float(fo)
        if sup and L["frente"] * L["fondo"] < sup - 1e-9:
            nf = math.ceil(sup / L["frente"] * 2 - 1e-9) / 2.0
            adv.append("Lote tipo: el fondo de %.2f m se subio a %.2f m para alcanzar la superficie minima de %.2f m2." % (L["fondo"], nf, sup))
            L["fondo"] = nf
        if not fr or not sup:
            adv.append("La norma estatal no fija %s: el programa usa el lote tipo del usuario como minimo; confirmar con el programa municipal." % (
                "frente ni superficie minimos" if not fr and not sup else ("frente minimo" if not fr else "superficie minima")))
            Z["frente"], Z["sup"] = Z["frente"] or float(L.get("frente_min") or L["frente"]), Z["sup"] or float(L.get("area_min") or 0.0)
        # cesion objetivo (ya con el lote tipo ajustado)
        ces_pct, ces_txt = cesion_objetivo(t, P)
        if "cesion_pct" in U:
            if ces_pct is not None and U["cesion_pct"] < ces_pct - 1e-9:
                adv.append("Cesion: el usuario fijo %.2f %% del area bruta, menor al objetivo de %.2f %% que resulta de la norma (%s)." % (U["cesion_pct"], ces_pct, ces_txt))
        elif ces_pct is not None:
            P["cesion_pct"] = ces_pct
        else:
            adv.append("Cesion: %s; se conserva %.2f %% del area bruta del programa. Capturar el porcentaje del ordenamiento vigente." % (ces_txt, P["cesion_pct"]))
        # secciones viales
        eq = N.get("equivalencia_motor") or {}
        for m, nom in (("local", "Calle local"), ("colectora", "Vialidad de ingreso")):
            V = P[m]
            v = t["vialidades"].get(V.get("jerarquia")) if m == "colectora" and V.get("jerarquia") in t["vialidades"] and V.get("jerarquia") != "local" else t["vialidades"].get(eq.get(m, m))
            if not v:
                continue
            dv, bq = _v(v, "derecho_via_m"), _v(v, "banqueta_m")
            act = V["arroyo"] + V["banqueta"] * V["lados_banqueta"]
            if m in U and any(c in U[m] for c in ("arroyo", "banqueta", "lados_banqueta")):
                if dv and act < dv - 0.01:
                    adv.append("%s: la seccion de %.2f m que fijo el usuario es menor al derecho de via minimo de %.2f m (%s)." % (nom, act, dv, _cita(N, v["derecho_via_m"])))
                if bq and V["banqueta"] < bq - 0.01:
                    adv.append("%s: la banqueta de %.2f m que fijo el usuario es menor a la minima de %.2f m (%s)." % (nom, V["banqueta"], bq, _cita(N, v["banqueta_m"])))
                continue
            if bq and V["banqueta"] < bq - 0.01:
                V["banqueta"], V["lados_banqueta"] = float(bq), 2
            nuevo = V["arroyo"] + V["banqueta"] * V["lados_banqueta"]
            if dv and nuevo < dv - 0.01:
                V["arroyo"] = round(dv - V["banqueta"] * V["lados_banqueta"], 2)
            nuevo = V["arroyo"] + V["banqueta"] * V["lados_banqueta"]
            if abs(nuevo - act) > 0.01:
                adv.append("%s: seccion ajustada de %.2f a %.2f m (arroyo %.2f m y banquetas de %.2f m) por la norma de %s." % (nom, act, nuevo, V["arroyo"], V["banqueta"], N["estado"]))
        # calle cerrada y retorno
        cm, rt = _v(t, "cerrada_max_m"), _v(t, "retorno") or {}
        if cm:
            for c in ("retorno_largo_max", "retorno_largo_ladera"):
                if P[c] > cm + 1e-9:
                    if c in U:
                        adv.append("Calle cerrada: '%s' de %.0f m rebasa el maximo de %.0f m (%s)." % (c, P[c], cm, _cita(N, t["cerrada_max_m"])))
                    else:
                        P[c] = float(cm)
        rmin = rt.get("radio_m") or (rt.get("diametro_m") or 0) / 2.0
        if rmin and P["radio_retorno"] < rmin - 1e-9:
            if "radio_retorno" in U:
                adv.append("Retorno: el radio de %.2f m es menor al minimo de %.2f m (%s)." % (P["radio_retorno"], rmin, _cita(N, t["retorno"])))
            else:
                P["radio_retorno"] = float(rmin)
    else:
        ces_pct, ces_txt = cesion_objetivo(t, P)
        if "cesion_pct" in U and ces_pct is not None and U["cesion_pct"] < ces_pct - 1e-9:
            adv.append("Cesion: el usuario fijo %.2f %% del area bruta, menor al %.2f %% de la norma (%s)." % (U["cesion_pct"], ces_pct, _cita(N, t["cesion_pct"])))

    P["estado"], P["tipo_fraccionamiento"] = k, tipo
    R = dict(P=P, norma=N, estado=k, nombre_estado=N["estado"], tipo=tipo, nombre_tipo=t["nombre"], zona=P["zona"], zona_motor=Z,
             cesion=dict(pct_norma=_v(t, "cesion_pct"), m2_por_vivienda=_v(t, "cesion_m2_por_vivienda"), base=_v(t, "base_cesion"), articulo=t["cesion_pct"].get("articulo"),
                         objetivo_pct_bruta=P["cesion_pct"], criterio=ces_txt),
             ordenamientos=[dict(nombre=o["nombre"], url=o["url"], consulta=o["consulta"], vigencia=o.get("vigencia", "no_confirmada")) for o in N["ordenamientos"].values()],
             sin_fuente=sf, advertencias=adv)
    P["_norma"] = {c: R[c] for c in ("estado", "nombre_estado", "tipo", "nombre_tipo", "zona", "cesion", "ordenamientos", "sin_fuente", "advertencias")}
    return R


def verificar_cesion(R, res):
    """Compara la cesion del proyecto con la que pide la norma sobre su base real. res es el resumen de areas del motor."""
    c = R["cesion"]
    pct, base, m2v = c["pct_norma"], c["base"], c["m2_por_vivienda"]
    b, vial, restr = res["bruta"], res.get("vialidad", 0.0), res.get("restriccion", 0.0)
    bases = {"bruta": b, "neta_sin_vialidad": b - vial - restr, "vendible": res.get("habitacional", 0.0) + res.get("comercial", 0.0),
             "total_menos_vialidad_primaria_y_restricciones": b - restr}
    sup = bases.get(base, b)
    req = [x for x in ((pct / 100.0 * sup) if pct is not None else None, (m2v * res.get("lotes", 0)) if m2v is not None else None) if x is not None]
    proy = res.get("cesion", 0.0)
    estricta = proy - res.get("verde_vial", 0.0) - res.get("ptar", 0.0)
    out = dict(base=base, base_m2=round(sup, 2), proyecto_m2=round(proy, 2), sin_verde_vial_ni_ptar_m2=round(estricta, 2))
    if req:
        r = max(req)
        out.update(requerida_m2=round(r, 2), cumple=bool(proy >= r - 0.5), cumple_sin_verde_vial_ni_ptar=bool(estricta >= r - 0.5))
    else:
        out.update(requerida_m2=None, cumple=None, cumple_sin_verde_vial_ni_ptar=None)
    return out


def observaciones(R, res, obs=None):
    """Observaciones de la norma aplicada para el reporte del motor. Devuelve una lista nueva (obs original + las de la norma)."""
    out = []
    jal = R["estado"] == "jalisco"
    for o in obs or []:
        if not jal and "Zonificacion de Jalisco" in o:
            o += " [Criterio de diseno de referencia del programa; en %s rige su propia norma.]" % R["nombre_estado"]
        out.append(o)
    out.append("Norma aplicada: %s, tipo %s. Ordenamientos: %s. %s" % (
        R["nombre_estado"], R["nombre_tipo"], "; ".join("%s (consulta %s, %s)" % (o["nombre"], o["consulta"], o["url"]) for o in R["ordenamientos"]), ADVERTENCIA))
    if not jal:
        c, v = R["cesion"], verificar_cesion(R, res)
        if v["requerida_m2"] is not None:
            out.append("Cesion segun %s (art. %s): %s%s sobre %s = %.2f m2 requeridos; el proyecto cede %.2f m2 (%s). Sin areas verdes en vialidad ni planta de tratamiento: %.2f m2 (%s)." % (
                R["nombre_estado"], c["articulo"], ("%.2f %%" % c["pct_norma"]) if c["pct_norma"] is not None else "", (" o %.0f m2 por vivienda, lo mayor," % c["m2_por_vivienda"]) if c["m2_por_vivienda"] else "",
                BASES.get(c["base"], "area bruta"), v["requerida_m2"], v["proyecto_m2"], "cumple" if v["cumple"] else "NO CUMPLE", v["sin_verde_vial_ni_ptar_m2"],
                "cumple" if v["cumple_sin_verde_vial_ni_ptar"] else "NO CUMPLE"))
        nc = [x["valor"] for x in R["norma"].get("no_computa_cesion") or []]
        if nc:
            out.append("No cuenta como cesion en %s: %s. Revisar los poligonos de cesion contra esta lista." % (R["nombre_estado"], "; ".join(nc)))
    for a in R["advertencias"]:
        out.append("Norma: " + a)
    if R["sin_fuente"]:
        out.append("Norma: datos %s (%s): %s." % (SIN_FUENTE, R["nombre_estado"], "; ".join(R["sin_fuente"])))
    return out


def resumen(R, res):
    """Bloque 'norma' para el resumen.json del motor."""
    return dict(estado=R["nombre_estado"], clave=R["estado"], tipo=R["tipo"], nombre_tipo=R["nombre_tipo"], zona=R["zona"],
                lote_min_m2=R["zona_motor"]["sup"], frente_min_m=R["zona_motor"]["frente"], ordenamientos=R["ordenamientos"],
                cesion=dict(R["cesion"], verificacion=verificar_cesion(R, res)), sin_fuente=R["sin_fuente"], advertencias=R["advertencias"], aviso=ADVERTENCIA)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        for k in listar_estados():
            N = cargar(k)
            print("%-15s %s" % (k, ", ".join(N["tipos"])))
        return 0
    try:
        N = cargar(a[0])
    except ValueError as x:
        print("ERROR: %s" % x)
        return 1
    print("%s" % N["estado"])
    for o in N["ordenamientos"].values():
        print("  %s\n    %s (consulta %s)" % (o["nombre"], o["url"], o["consulta"]))
    for tk, t in N["tipos"].items():
        dm = t["densidad_max"]
        print("  %s: cesion %s %% sobre %s | lote %s m2 | frente %s m | densidad %s %s" % (tk, _v(t, "cesion_pct"), _v(t, "base_cesion"), _v(t, "lote_min_m2"), _v(t, "frente_min_m"),
                                                                                      dm["valor"], dm.get("unidad", "")))
        sf = sin_fuente(N, tk)
        if sf:
            print("    %s: %s" % (SIN_FUENTE, "; ".join(sf)))
    print("  " + ADVERTENCIA)
    return 0


if __name__ == "__main__":
    sys.exit(main())
