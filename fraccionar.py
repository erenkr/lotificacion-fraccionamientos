#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fraccionar.py - Un solo comando para todo el flujo: lotificacion, planos, memorias y paquete de entrega.

  python3 fraccionar.py --nuevo                         asistente: pregunta lo indispensable y escribe el archivo de parametros
  python3 fraccionar.py --revisar predio.dxf            dice en lenguaje llano que trae el DXF y que le falta (segundos)
  python3 fraccionar.py predio.dxf parametros.toml      corre todo y deja el paquete de entrega ordenado

Corre motor.py, planos.py y memorias.py en orden, muestra el avance con tiempo estimado, junta avisos y supuestos al final
y maneja por dentro el archivo de estado (el usuario no lo toca). Con --desde planos se retoma sin repetir la lotificacion.
"""
import argparse
import hashlib
import html
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import entradas as EN  # noqa: E402

ETAPAS = ["lotificacion", "planos", "memorias", "paquete"]
TITULOS = dict(lotificacion="Lotificacion", planos="Planos de urbanizacion", memorias="Memorias y cuadros", paquete="Paquete de entrega")
CARPETAS = ["01_Planos_PDF", "02_Planos_DXF", "03_Memorias_de_calculo", "04_Cuadros_de_areas", "05_Programas"]
PROGRAMAS = ["fraccionar.py", "entradas.py", "motor.py", "trazo_organico.py", "planos.py", "memorias.py", "normas.py", "revisar_laminas.py", "requirements.txt"]
TIEMPOS_OMISION = dict(planos=75.0, memorias=30.0, paquete=3.0)
AVISO_ANTEPROYECTO = ("Esto es un ANTEPROYECTO. Los resultados son un punto de partida y deben ser revisados, corregidos y firmados por los profesionales "
                      "responsables antes de cualquier trámite u obra.")


def _mmss(s):
    s = max(0, int(round(s)))
    return "%d:%02d" % (s // 60, s % 60)


def _falta(s):
    if s < 45:
        return "menos de 1 min"
    return "unos %d min" % max(1, int(round(s / 60.0)))


def _sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _sha_txt(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _json(ruta, om=None):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return om


def _guardar_json(ruta, d):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False, default=str)


# ------------------------------------------------------------------ lo que ve el usuario
class Vista:
    """Pantalla y bitacora. En una terminal el avance se actualiza en un solo renglon; si la salida va a un archivo, un renglon por novedad."""

    def __init__(self, silencioso=False):
        self.silencioso = silencioso
        self.tty = sys.stdout.isatty() and not silencioso
        self.bit = None
        self._ancho = 0
        self._ultimo = None

    def abrir_bitacora(self, ruta):
        self.bit = open(ruta, "a", encoding="utf-8")
        self.bit.write("\n===== %s | %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(sys.argv)))
        self.bit.flush()

    def anotar(self, txt):
        if self.bit:
            self.bit.write("%s %s\n" % (time.strftime("%H:%M:%S"), txt))
            self.bit.flush()

    def _limpiar(self):
        if self.tty and self._ancho:
            sys.stdout.write("\r" + " " * self._ancho + "\r")
            self._ancho = 0

    def decir(self, txt="", siempre=False):
        for ren in txt.split("\n"):
            self.anotar(ren)
        if self.silencioso and not siempre:
            return
        self._limpiar()
        print(txt, flush=True)

    def error(self, txt):
        for ren in txt.split("\n"):
            self.anotar("ERROR " + ren)
        self._limpiar()
        print(txt, file=sys.stderr, flush=True)

    def avance(self, frac, detalle, t, falta=None):
        if self.silencioso:
            return
        frac = max(0.0, min(1.0, frac))
        if self.tty:
            n = int(round(frac * 24))
            s = "      [%s%s] %3d %%  %s | lleva %s%s" % ("#" * n, "." * (24 - n), int(frac * 100), detalle, _mmss(t), " | faltan %s" % _falta(falta) if falta is not None else "")
            s = s[:max(40, shutil.get_terminal_size((100, 20)).columns - 1)]
            sys.stdout.write("\r" + s + " " * max(0, self._ancho - len(s)))
            sys.stdout.flush()
            self._ancho = max(self._ancho, len(s))
        elif detalle != self._ultimo:
            self._ultimo = detalle
            print("      %3d %%  %s | lleva %s%s" % (int(frac * 100), detalle, _mmss(t), " | faltan %s" % _falta(falta) if falta is not None else ""), flush=True)

    def cerrar(self):
        self._limpiar()
        if self.bit:
            self.bit.close()
            self.bit = None


class Falla(Exception):
    """Una etapa no termino. codigo = codigo de salida del programa."""

    def __init__(self, texto, codigo):
        self.texto, self.codigo = texto, codigo
        super().__init__(texto)


CONSEJOS = {
    "ninguna traza fue viable": "Ninguna traza cupo en el predio con estos parametros. Pruebe un lote tipo mas chico, secciones de calle menores o menos lotes minimos "
                                "por manzana ([areas] manzana_min_lotes); revise tambien que el acceso este sobre el lindero.",
    "demasiado angosto": "El predio es mas angosto que lo que pide la avenida de ingreso mas una hilera de lotes. Reduzca la seccion de la avenida en [vialidades.avenida] "
                         "o el fondo del lote.",
    "no se encontro ruta para la colectora": "No se pudo llevar la avenida desde el acceso al interior del predio. Revise que SALIDA 1 este sobre el lindero y no detras de un cauce "
                                             "o restriccion.",
}


def correr_etapa(nombre, cmd, V, seguir, estimado):
    """Corre un programa hijo leyendo su salida en vivo. seguir(evento, dato, t) devuelve (fraccion, detalle, falta) para pintar el avance."""
    env = dict(os.environ, FRACCIONAR_REVISADO="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", MPLBACKEND="Agg")
    V.anotar("comando: " + " ".join(cmd))
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env, cwd=AQUI)
    q = queue.Queue()

    def leer(f, canal):
        for ren in f:
            q.put((canal, ren.rstrip("\n")))
        q.put((canal, None))

    for f, canal in ((p.stdout, "out"), (p.stderr, "err")):
        threading.Thread(target=leer, args=(f, canal), daemon=True).start()
    out, err, avisos, abiertos = [], [], [], 2
    try:
        while abiertos:
            try:
                canal, ren = q.get(timeout=0.5)
            except queue.Empty:
                canal, ren = "tic", ""
            t = time.time() - t0
            if ren is None:
                abiertos -= 1
                continue
            if canal == "out":
                out.append(ren)
            elif canal == "err":
                err.append(ren)
                V.anotar("  | " + ren)
                if "aviso" in ren.lower()[:40] and ren.strip() not in avisos:
                    avisos.append(ren.strip())
            fr, det, falta = seguir(canal, ren, t)
            V.avance(fr, det, t, falta)
        p.wait()
    except KeyboardInterrupt:
        p.terminate()  # solo el proceso que este programa lanzo
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
        raise
    dur = time.time() - t0
    if p.returncode != 0:
        i = next((k for k, r in enumerate(err) if r.startswith("ERROR")), None)
        cola = "\n".join(err[i:] if i is not None else err[-6:]).strip()
        for clave, consejo in CONSEJOS.items():
            if clave in cola:
                cola += "\n  Que hacer: " + consejo
        if p.returncode == EN.SALIDA_ENTRADA:
            raise Falla("La etapa de %s se detuvo a los %s:\n%s" % (TITULOS[nombre].lower(), _mmss(dur), cola), EN.SALIDA_ENTRADA)
        if p.returncode == EN.SALIDA_INTERNA and i is not None:
            raise Falla(cola, EN.SALIDA_INTERNA)
        raise Falla("La etapa de %s se detuvo de forma inesperada a los %s (codigo %s).\n  Lo ultimo que reporto: %s\n  El detalle completo esta en la bitacora."
                    % (TITULOS[nombre].lower(), _mmss(dur), p.returncode, (err[-1].strip() if err else "nada")[:300]), EN.SALIDA_INTERNA)
    return dict(out="\n".join(out), err=err, avisos=avisos, dur=dur)


def seguidor_motor(n_est, estimado):
    """Avance de la lotificacion visto desde fuera: el motor escribe un renglon por cada variante de traza que termina de evaluar."""
    import re
    e = dict(k=0, n=max(1, n_est), t_ult=0.0, fase="leyendo el DXF y el terreno", fin=None)

    def seguir(canal, ren, t):
        if canal == "err" and ren:
            if re.match(r"^\s+\S.*?\s+\d+ lotes \| hab ", ren):
                e["k"] += 1
                e["t_ult"] = t
                if e["k"] >= e["n"]:
                    e["n"] = e["k"] + 1
                e["fase"] = "variante %d de ~%d evaluada (%s)" % (e["k"], e["n"], " ".join(ren.split("|")[0].split()[-2:]))
            elif "terreno:" in ren:
                e["fase"] = "terreno leido; evaluando la primera variante de traza"
        elif canal == "out" and ren and e["fin"] is None:
            e["fin"] = t  # el motor ya eligio y esta escribiendo el resumen
            e["fase"] = "escribiendo resultados"
        if e["fin"] is not None:
            return 0.99, e["fase"], 2
        por = (e["t_ult"] / e["k"]) if e["k"] else estimado / (e["n"] + 0.6)
        parcial = min(0.95, (t - e["t_ult"]) / max(por, 1.0))
        hechos = e["k"] + parcial
        fr = 0.95 * hechos / (e["n"] + 0.3)
        return fr, e["fase"], max(5.0, (e["n"] + 0.3 - hechos) * por)

    seguir.estado = e
    return seguir


def seguidor_archivos(carpeta, patrones, total, estimado, que):
    """Avance de planos y memorias visto desde fuera: se cuentan los archivos que van apareciendo en la carpeta de trabajo."""
    def seguir(canal, ren, t):
        try:
            hechos = [f for f in sorted(os.listdir(carpeta)) if f.lower().endswith(patrones)]
        except OSError:
            hechos = []
        k = min(len(hechos), total)
        est = max(estimado, t * total / k) if k else max(estimado, t + 5)
        fr = max(k / float(total + 1), min(0.97, t / est) * 0.5 if not k else 0)
        return min(0.98, fr), "%d de %d %s" % (k, total, que), max(3.0, est - t)
    return seguir


# ------------------------------------------------------------------ resumen legible
def _n(v, dec=2):
    try:
        return format(float(v), ",.%df" % dec)
    except (TypeError, ValueError):
        return "s/d"


def _cuenta(x):
    """Numero de casos de una alerta que puede venir como entero, lista o diccionario por tipo."""
    if isinstance(x, dict):
        return sum(_cuenta(v) for v in x.values())
    if isinstance(x, (list, tuple)):
        return len(x)
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


def _metros(x):
    try:
        return "%.1f" % float(x) if float(x) > 0.05 else None
    except (TypeError, ValueError):
        return None


def armar_resumen(ctx):
    """Junta en un solo diccionario lo que va al RESUMEN: numeros clave, puntos por revisar, observaciones, avisos y supuestos."""
    r, pj, par = ctx["res"] or {}, ctx["planos"] or {}, ctx["par"]
    b = float(r.get("bruta") or 0) or 1.0
    pct = r.get("pct") or {}
    L = EN._motor().T.merge(EN.omision_lotificacion(), par["L"])
    claves, revisar = [], []
    cc, inf = float(r.get("casa_club") or 0), float(r.get("infra") or 0)
    claves += [("Área bruta del predio", "%s m2 (%.2f ha)" % (_n(b), b / 1e4)),
               ("Lotes habitacionales", "%s" % r.get("lotes", "s/d")),
               ("Norma, zona o tipo, y lote tipo", "%s, %s, %s x %s m" % ((r.get("norma") or {}).get("estado", "Jalisco"), (r.get("norma") or {}).get("nombre_tipo") or L["zona"], _n(L["lote"]["frente"]), _n(L["lote"]["fondo"]))),
               ("Habitacional", "%s m2 (%s %%)" % (_n(r.get("habitacional")), _n(pct.get("habitacional")))),
               ("Comercial", "%s m2 (%s %%)" % (_n(r.get("comercial")), _n(pct.get("comercial")))),
               ("Casa club e infraestructura", "%s m2 (%s %%)" % (_n(cc + inf), _n(100 * (cc + inf) / b))),
               ("Vialidad", "%s m2 (%s %%)" % (_n(r.get("vialidad")), _n(pct.get("vialidad")))),
               ("Cesión para destinos", "%s m2 (%s %%)" % (_n(r.get("cesion")), _n(pct.get("cesion")))),
               ("Sin calle que lo sirva (residual)", "%s m2 (%s %%)" % (_n(r.get("residual")), _n(pct.get("residual")))),
               ("Longitud de vialidad", "%s m, %s retornos" % (_n(r.get("long_vial")), r.get("retornos", "s/d"))),
               ("Terracerías", "corte %s m3, terraplén %s m3" % (
                   _n(((pj.get("pavimento") or {}).get("terracerias") or {}).get("corte", r.get("corte")), 0),
                   _n(((pj.get("pavimento") or {}).get("terracerias") or {}).get("terraplen", r.get("relleno")), 0))),
               ("Traza elegida", "%s (la de mejor puntaje de %d evaluadas)" % (r.get("traza", "s/d"), len(r.get("trazas") or [])))]
    vend = 100 * (float(r.get("habitacional") or 0) + float(r.get("comercial") or 0) + cc) / b
    mv, mvi = L.get("meta_vendible") or [56, 65], L.get("meta_vialidad") or [19, 23]
    if r:
        ces_obj = ((r.get("norma") or {}).get("cesion") or {}).get("objetivo_pct_bruta") if "cesion_pct" not in par["L"] else None
        ces_obj = float(ces_obj if ces_obj is not None else L["cesion_pct"])
        if abs(float(pct.get("cesion") or 0) - ces_obj) > 0.02:
            revisar.append("La cesión quedó en %s %% y se pidio %s %%." % (_n(pct.get("cesion")), _n(ces_obj)))
        ver = ((r.get("norma") or {}).get("cesion") or {}).get("verificacion") or {}
        if ver and ver.get("cumple") is False:
            revisar.append("La cesión no alcanza lo que pide la norma de %s: %s m2 contra %s m2 requeridos." % ((r.get("norma") or {}).get("estado", ""), _n(ver.get("proyecto_m2")), _n(ver.get("requerida_m2"))))
        if float(pct.get("residual") or 0) > 0.005:
            revisar.append("Quedó %s %% del predio sin calle que lo sirva: pide un tren o una liga adicional." % _n(pct.get("residual")))
        if not mv[0] - 0.05 <= vend <= mv[1] + 0.05:
            revisar.append("Área vendible de %s %%, fuera de la meta de %g a %g %%." % (_n(vend), mv[0], mv[1]))
        if not mvi[0] - 0.05 <= float(pct.get("vialidad") or 0) <= mvi[1] + 0.05:
            revisar.append("Vialidad de %s %%, fuera de la meta de %g a %g %%." % (_n(pct.get("vialidad")), mvi[0], mvi[1]))
    ing = []
    if pj:
        s, a, e, pl, pv = (pj.get(k) or {} for k in ("sanitario", "agua", "electrico", "pluvial", "pavimento"))
        ing += [("Manzanas, calles y tramos", "%s manzanas, %s calles, %s tramos" % (pj.get("manzanas", "s/d"), pj.get("calles", "s/d"), pj.get("tramos", "s/d"))),
                ("Drenaje sanitario", "%s pozos, %s m de atarjea, profundidad máxima %s m" % (s.get("pozos", "s/d"), _n(s.get("long"), 0), _n(s.get("pmax")))),
                ("Agua potable", "%s m de red, presión de %s a %s m, gasto máximo horario %s l/s" % (_n(a.get("long"), 0), _n(a.get("pmin"), 1), _n(a.get("pmax"), 1), _n(a.get("qmh")))),
                ("Eléctrica", "%s transformadores (%s kVA instalados, demanda %s kVA), caída de tensión máxima %s %%" % (
                    e.get("trafos", "s/d"), _n(e.get("kva_instalados"), 0), _n(e.get("demanda_kva"), 0), _n(e.get("dv_max")))),
                ("Alumbrado", "%s luminarias en %s circuitos" % (e.get("lum", "s/d"), e.get("al_circuitos", "s/d"))),
                ("Pluvial", "gasto de %s l/s, %s puntos bajos" % (_n(pl.get("q"), 0), pl.get("bajos", "s/d"))),
                ("Pavimento", "%s, %s, espesor total %s cm" % (pv.get("tipo", "s/d"), pv.get("metodo", "s/d"), _n(100 * float(pv.get("espesor") or 0), 0)))]
        for cond, txt in [(pj.get("rasantes_fuera"), "%s tramos de rasante fuera de la pendiente permitida (plano N-R-01)."),
                          (s.get("revisar"), "%s tramos de drenaje por revisar (plano DS-01)."), (s.get("carcamos"), "%s cárcamo(s) de bombeo en el drenaje."),
                          (a.get("fuera"), "%s cruceros de agua fuera del rango de presión (plano AP-01)."), (e.get("cruzan_lotes"), "%s líneas eléctricas cruzan lotes."),
                          (a.get("hidrantes_revisar"), "%s hidrantes sobre tubería menor a la mínima para incendio (plano AP-01)."),
                          (_cuenta(e.get("cruces_sobre_lotes")), "%s tramo(s) de la red eléctrica o de alumbrado pasan sobre lotes."),
                          (_cuenta(e.get("choques_entre_equipos")), "%s pares de postes, registros o transformadores a menos de la separación mínima."),
                          (_cuenta(e.get("equipos_sobre_otras_redes")), "%s equipos eléctricos encima de pozos, cruceros o hidrantes."),
                          (s.get("hondos"), "%s pozos de visita rebasan la profundidad máxima (plano DS-01)."),
                          (_metros(s.get("en_zona_federal")), "El drenaje cruza zona federal (%s m): requiere permiso de CONAGUA o reubicar el punto de vertido."),
                          (_metros(a.get("en_zona_federal")), "La red de agua cruza zona federal (%s m): requiere permiso de CONAGUA."),
                          (e.get("dv_fuera"), "%s circuitos de baja tensión rebasan la caída de tensión."), (e.get("mt_sin_conectar"), "%s transformadores sin liga de media tensión."),
                          (e.get("acom_fuera"), "%s acometidas fuera de la longitud máxima."), (e.get("al_fuera"), "%s circuitos de alumbrado rebasan la caída de tensión.")]:
            if cond:
                revisar.append(txt % cond)
        if s.get("emisor_cruza_lotes"):
            revisar.append("El emisor del drenaje cruza lotes.")
        for tipo in ("avenida", "local"):
            if isinstance(pv.get(tipo), dict) and pv[tipo].get("cumple") is False:
                revisar.append("El pavimento de la %s no cumple con AASHTO 93." % ("avenida" if tipo == "avenida" else "calle local"))
    return dict(proyecto=L["proyecto"], estado=par["info"].get("estado") or "Jalisco", fecha=time.strftime("%d/%m/%Y %H:%M"), dxf=ctx["dxf"], parametros=ctx["ruta_par"],
                claves=claves, ingenierias=ing, revisar=revisar, observaciones=list(r.get("observaciones") or []), avisos=ctx["avisos"],
                supuestos=EN.supuestos_por_confirmar(par), trazas=r.get("trazas") or [], contenido=ctx.get("contenido") or {}, imagen=ctx.get("imagen"),
                etapas=ctx.get("corridas") or [])


def resumen_txt(R):
    o = ["RESUMEN DEL ANTEPROYECTO: %s" % R["proyecto"], "=" * 78,
         "Fecha: %s    Criterios de: %s" % (R["fecha"], R["estado"]), "DXF: %s" % R["dxf"], "Parámetros: %s" % R["parametros"], "",
         "NÚMEROS CLAVE", "-" * 78]
    o += ["  %-36s %s" % (k, v) for k, v in R["claves"]]
    if R["ingenierias"]:
        o += ["", "INGENIERÍAS", "-" * 78] + ["  %-36s %s" % (k, v) for k, v in R["ingenierias"]]

    def lista(titulo, items, vacio):
        o.extend(["", "%s (%d)" % (titulo, len(items)), "-" * 78])
        o.extend(["  %d. %s" % (i + 1, x) for i, x in enumerate(items)] or ["  " + vacio])

    lista("PUNTOS POR REVISAR", R["revisar"], "Ninguno: cesión, vendible, vialidad y revisiones de ingeniería dentro de lo pedido.")
    lista("OBSERVACIONES DE LA LOTIFICACIÓN", R["observaciones"], "Ninguna.")
    lista("AVISOS DE LOS DATOS DE ENTRADA", R["avisos"], "Ninguno.")
    lista("SUPUESTOS POR CONFIRMAR", R["supuestos"], "Ninguno.")
    if R["trazas"]:
        o += ["", "TRAZAS EVALUADAS", "-" * 78, "  %-28s %6s %8s %8s %8s" % ("Traza", "Lotes", "Hab %", "Vial %", "Puntaje")]
        o += ["  %-28s %6s %8s %8s %8s" % (t.get("traza"), t.get("lotes"), _n(t.get("habitacional")), _n(t.get("vialidad")), _n(t.get("puntaje"))) for t in R["trazas"]]
    if R["contenido"]:
        o += ["", "CONTENIDO DEL PAQUETE", "-" * 78]
        for c, fs in R["contenido"].items():
            o += ["  %s/  (%d archivos)" % (c, len(fs))] + ["      " + f for f in fs]
    o += ["", AVISO_ANTEPROYECTO, ""]
    return "\n".join(o)


def resumen_html(R):
    h = html.escape

    def tabla(filas):
        return "<table>" + "".join("<tr><th>%s</th><td>%s</td></tr>" % (h(str(k)), h(str(v))) for k, v in filas) + "</table>"

    def lista(items, vacio):
        return "<ol>" + "".join("<li>%s</li>" % h(x) for x in items) + "</ol>" if items else "<p class='nada'>%s</p>" % h(vacio)

    p = ["<!DOCTYPE html><html lang='es'><head><meta charset='utf-8'><title>Resumen %s</title><style>" % h(R["proyecto"]),
         "body{font-family:'Century Gothic','Segoe UI',Arial,sans-serif;color:#1c2733;max-width:980px;margin:28px auto;padding:0 18px;line-height:1.45}",
         "h1{color:#1f3a5f;border-bottom:3px solid #1f3a5f;padding-bottom:6px;font-size:24px}h2{color:#1f3a5f;font-size:16px;margin-top:28px;border-bottom:1px solid #b8c4d2;padding-bottom:3px}",
         "table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:5px 9px;border-bottom:1px solid #dde3ea;font-size:13.5px;vertical-align:top}th{width:34%;font-weight:600;color:#33485f}",
         "table.t th{width:auto;background:#eef2f6}ol{font-size:13.5px}li{margin:4px 0}.meta{color:#5b6b7c;font-size:12.5px}.nada{color:#5b6b7c;font-size:13.5px}",
         ".rev{background:#fbf1ee;border-left:4px solid #a33a2b;padding:6px 14px}.sup{background:#f3f5f8;border-left:4px solid #6a7f98;padding:6px 14px}",
         ".aviso{margin-top:30px;padding:10px 14px;background:#eef2f6;border:1px solid #b8c4d2;font-size:12.5px}img{max-width:100%;border:1px solid #b8c4d2;margin-top:8px}",
         "</style></head><body>",
         "<h1>Resumen del anteproyecto: %s</h1>" % h(R["proyecto"]),
         "<p class='meta'>%s &nbsp;|&nbsp; Criterios de: %s &nbsp;|&nbsp; DXF: %s &nbsp;|&nbsp; Parámetros: %s</p>" % (h(R["fecha"]), h(R["estado"]), h(os.path.basename(R["dxf"])), h(os.path.basename(R["parametros"]))),
         "<h2>Números clave</h2>", tabla(R["claves"])]
    if R["imagen"]:
        p.append("<img src='%s' alt='Lotificación'>" % h(R["imagen"]))
    if R["ingenierias"]:
        p += ["<h2>Ingenierías</h2>", tabla(R["ingenierias"])]
    p += ["<h2>Puntos por revisar (%d)</h2><div class='%s'>" % (len(R["revisar"]), "rev" if R["revisar"] else "sup"),
          lista(R["revisar"], "Ninguno: cesión, vendible, vialidad y revisiones de ingeniería dentro de lo pedido."), "</div>",
          "<h2>Observaciones de la lotificación (%d)</h2>" % len(R["observaciones"]), lista(R["observaciones"], "Ninguna."),
          "<h2>Avisos de los datos de entrada (%d)</h2>" % len(R["avisos"]), lista(R["avisos"], "Ninguno."),
          "<h2>Supuestos por confirmar (%d)</h2><div class='sup'>" % len(R["supuestos"]), lista(R["supuestos"], "Ninguno."), "</div>"]
    if R["trazas"]:
        p.append("<h2>Trazas evaluadas</h2><table class='t'><tr><th>Traza</th><th>Lotes</th><th>Habitacional %</th><th>Vialidad %</th><th>Puntaje</th></tr>" + "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (h(str(t.get("traza"))), t.get("lotes"), _n(t.get("habitacional")), _n(t.get("vialidad")), _n(t.get("puntaje")))
            for t in R["trazas"]) + "</table>")
    if R["contenido"]:
        p.append("<h2>Contenido del paquete</h2>" + tabla([(c, ", ".join(fs) or "(vacia)") for c, fs in R["contenido"].items()]))
    p.append("<div class='aviso'>%s</div></body></html>" % h(AVISO_ANTEPROYECTO))
    return "\n".join(p)


# ------------------------------------------------------------------ paquete de entrega
def armar_paquete(ctx, V):
    sal, tr, base = ctx["salida"], ctx["trabajo"], ctx["base"]
    lot, pla, mem = (os.path.join(tr, x) for x in ("lot", "planos", "memorias"))

    def de(carpeta, *sufijos):
        if not os.path.isdir(carpeta):
            return []
        return [os.path.join(carpeta, f) for f in sorted(os.listdir(carpeta)) if f.startswith(base + "_") and f.lower().endswith(sufijos)]

    plan = {
        "01_Planos_PDF": de(pla, ".pdf") + de(lot, "_lotificacion.png", "_cos.png", "_rasantes.png"),
        "02_Planos_DXF": de(lot, ".dxf") + de(pla, ".dxf"),
        "03_Memorias_de_calculo": de(mem, ".docx") + de(pla, "_memoria_calculo.xlsx"),
        "04_Cuadros_de_areas": de(mem, ".xlsx") + de(lot, "_cuadros.xlsx"),
        "05_Programas": [os.path.join(AQUI, f) for f in PROGRAMAS if os.path.isfile(os.path.join(AQUI, f))] + [ctx["ruta_par"]] + ([ctx["ruta_par2"]] if ctx.get("ruta_par2") else []),
    }
    contenido = {}
    for carpeta, archivos in plan.items():
        dest = os.path.join(sal, carpeta)
        os.makedirs(dest, exist_ok=True)
        nuevos = {os.path.basename(a) for a in archivos}
        for f in os.listdir(dest):  # solo se retira lo que este mismo programa puso en una corrida anterior
            if f not in nuevos and (f.startswith(base + "_") or carpeta == "05_Programas") and os.path.isfile(os.path.join(dest, f)):
                os.remove(os.path.join(dest, f))
        for a in archivos:
            shutil.copy2(a, os.path.join(dest, os.path.basename(a)))
        if carpeta == "05_Programas" and os.path.isdir(os.path.join(AQUI, "normas")):  # sin esa carpeta el motor no encuentra la norma del estado
            shutil.rmtree(os.path.join(dest, "normas"), ignore_errors=True)
            shutil.copytree(os.path.join(AQUI, "normas"), os.path.join(dest, "normas"))
        contenido[carpeta] = sorted(nuevos)
    ctx["contenido"] = contenido
    img = os.path.join("01_Planos_PDF", base + "_lotificacion.png")
    ctx["imagen"] = img.replace(os.sep, "/") if os.path.isfile(os.path.join(sal, img)) else None
    R = armar_resumen(ctx)
    with open(os.path.join(sal, "RESUMEN.txt"), "w", encoding="utf-8-sig") as f:  # con marca para que el Bloc de notas muestre bien los acentos
        f.write(resumen_txt(R))
    with open(os.path.join(sal, "RESUMEN.html"), "w", encoding="utf-8") as f:
        f.write(resumen_html(R))
    faltan = [c for c in CARPETAS[:4] if not contenido[c]]
    ruta_zip = None
    if ctx["zip"]:
        ruta_zip = os.path.join(sal, base + "_entrega_completa.zip")
        with zipfile.ZipFile(ruta_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for nombre in ("RESUMEN.html", "RESUMEN.txt"):
                z.write(os.path.join(sal, nombre), nombre)
            for carpeta in CARPETAS:
                for f in contenido[carpeta]:
                    z.write(os.path.join(sal, carpeta, f), carpeta + "/" + f)
    return R, faltan, ruta_zip


# ------------------------------------------------------------------ flujo completo
def flujo(a, V):
    dxf, ruta_par = a.dxf, a.parametros
    if dxf and not ruta_par and dxf.lower().endswith((".toml", ".json")):
        dxf, ruta_par = None, dxf
    if dxf and ruta_par and dxf.lower().endswith((".toml", ".json")) and ruta_par.lower().endswith((".dxf", ".dwg")):
        dxf, ruta_par = ruta_par, dxf  # los escribio al reves: se entiende igual
    if not dxf:
        raise EN.ErrorEntrada("Falta el DXF del predio.\nUso:  python3 fraccionar.py predio.dxf parametros.toml\nSi es la primera vez:  python3 fraccionar.py --nuevo")
    if not ruta_par:
        raise EN.ErrorEntrada("Falta el archivo de parametros.\nUso:  python3 fraccionar.py %s parametros.toml\n"
                              "Para crearlo con preguntas:  python3 fraccionar.py --nuevo %s\nO copie y edite la plantilla ejemplos/parametros.toml" % (dxf, dxf))
    dxf, ruta_par = os.path.abspath(dxf), os.path.abspath(ruta_par)  # las etapas corren desde la carpeta del programa: se les pasa la ruta completa
    if a.params_planos:
        a.params_planos = os.path.abspath(a.params_planos)
    V.decir("Revisando parametros y DXF...")
    par = EN.cargar_parametros(ruta_par, a.params_planos)
    rev = EN.exigir_dxf(dxf, par["L"])
    avisos = list(par["avisos"]) + list(rev["avisos"])
    L = EN._motor().T.merge(EN.omision_lotificacion(), par["L"])
    base = L["proyecto"].replace(" ", "_")
    sal = os.path.abspath(a.salida or os.path.join("salida", base))
    EN.revisar_carpeta(sal)
    tr = EN.revisar_carpeta(os.path.join(sal, "_trabajo"))
    V.abrir_bitacora(os.path.join(tr, "bitacora.log"))
    for h in rev["hallazgos"][:-1]:
        V.decir("  " + h)
    V.decir("  Parametros: %s | zona %s | lote %g x %g m | pavimento %s | criterios de %s" % (
        os.path.basename(ruta_par), L["zona"], L["lote"]["frente"], L["lote"]["fondo"], par["P"].get("pavimento", EN.omision_planos()["pavimento"]), par["info"]["estado"]))
    V.decir("  Carpeta de salida: %s" % sal)

    lot, pla, mem = (os.path.join(tr, x) for x in ("lot", "planos", "memorias"))
    pj_l, pj_p = os.path.join(tr, "parametros_lotificacion.json"), os.path.join(tr, "parametros_planos.json")
    estado = os.path.join(lot, base + "_estado.pkl")
    huella_f, tiempos_f = os.path.join(tr, "huella.json"), os.path.join(tr, "tiempos.json")
    tiempos = _json(tiempos_f, {}) or {}
    huella_lot = dict(dxf=_sha(dxf), parametros=_sha_txt(par["L"]), programa=_sha_txt([_sha(os.path.join(AQUI, f)) for f in ("motor.py", "trazo_organico.py", "normas.py")] + sorted(_sha(os.path.join(AQUI, "normas", f)) for f in os.listdir(os.path.join(AQUI, "normas")) if f.endswith(".json"))))
    desde = ETAPAS.index(a.desde)
    previa = _json(huella_f, {}) or {}
    if desde > 0:
        # se retoma: el estado debe ser el que este mismo programa dejo en esta carpeta (es un pickle: no se abre ninguno ajeno ni alterado)
        if not os.path.isfile(estado) or not previa.get("estado"):
            raise EN.ErrorEntrada("No se puede retomar desde \"%s\": en %s todavia no hay una lotificacion terminada del proyecto %s.\n"
                                  "Corra el flujo completo (sin --desde), o revise que --salida y el nombre del proyecto sean los de la corrida anterior." % (a.desde, sal, L["proyecto"]))
        if _sha(estado) != previa["estado"]:
            raise EN.ErrorEntrada("El archivo interno de la lotificacion en %s fue modificado o no lo genero este programa, y por seguridad no se abre.\n"
                                  "Corra el flujo completo (sin --desde) para generarlo de nuevo." % lot)
        cambios = [n for k, n in (("dxf", "el DXF"), ("parametros", "los parametros de lotificacion (zona, lote, vialidades, areas)"), ("programa", "el programa de lotificacion"))
                   if previa.get(k) != huella_lot[k]]
        if cambios:
            avisos.append("Se retomo desde %s con la lotificacion anterior, pero desde entonces cambio %s. Para que esos cambios cuenten, corra el flujo completo."
                          % (a.desde, " y ".join(cambios)))
            V.decir("  AVISO: " + avisos[-1])
    elif previa.get("estado") and os.path.isfile(estado) and all(previa.get(k) == huella_lot[k] for k in huella_lot):
        V.decir("  Nota: ya hay una lotificacion con este mismo DXF y estos mismos parametros. Si solo cambio nombres, pavimento o ingenierias,\n"
                "        la proxima vez agregue  --desde planos  y se ahorra la lotificacion.")
    _guardar_json(pj_l, par["L"])
    _guardar_json(pj_p, par["P"])

    est = dict(lotificacion=float(tiempos.get("lotificacion") or 60 * EN.minutos_lotificacion(rev["datos"].get("area") or 1e5)))
    for k in ("planos", "memorias", "paquete"):
        est[k] = float(tiempos.get(k) or TIEMPOS_OMISION[k])
    por_correr = ETAPAS[desde:]
    total = sum(est[k] for k in por_correr)
    V.decir("")
    V.decir("Se van a correr %d etapas; tiempo estimado total: %s." % (len(por_correr), _falta(total)))
    ctx = dict(par=par, dxf=os.path.abspath(dxf), ruta_par=os.path.abspath(ruta_par), ruta_par2=os.path.abspath(a.params_planos) if a.params_planos else None,
               salida=sal, trabajo=tr, base=base, avisos=avisos, zip=a.zip, corridas=[])
    py = sys.executable
    for i, etapa in enumerate(por_correr):
        V.decir("[%d/%d] %s (estimado: %s)" % (i + 1, len(por_correr), TITULOS[etapa], _falta(est[etapa])))
        t0 = time.time()
        if etapa == "lotificacion":
            if os.path.isdir(lot):
                shutil.rmtree(lot)  # carpeta interna de este programa
            os.makedirs(lot)
            if os.path.isfile(huella_f):
                os.remove(huella_f)
            n_est = int(tiempos.get("variantes") or (L["fases"] * (4 if rev["datos"].get("curvas") or rev["datos"].get("cotas") else 2) if L["modo"] in ("auto", "todos") else L["fases"] * 2))
            seg = seguidor_motor(n_est, est[etapa])
            r = correr_etapa(etapa, [py, os.path.join(AQUI, "motor.py"), dxf, "--params", pj_l, "--out", lot], V, seg, est[etapa])
            if not os.path.isfile(estado):
                raise Falla("La lotificacion termino, pero no dejo su archivo de resultados en %s. Revise la bitacora." % lot, EN.SALIDA_INTERNA)
            _guardar_json(huella_f, dict(huella_lot, estado=_sha(estado), fecha=time.strftime("%Y-%m-%d %H:%M:%S")))
            tiempos["variantes"] = seg.estado["k"]
            res = _json(os.path.join(lot, base + "_resumen.json"), {}) or {}
            det = "%s lotes, cesion %s %%, vialidad %s %%" % (res.get("lotes", "s/d"), _n((res.get("pct") or {}).get("cesion")), _n((res.get("pct") or {}).get("vialidad")))
        elif etapa == "planos":
            if os.path.isdir(pla):
                shutil.rmtree(pla)
            os.makedirs(pla)
            r = correr_etapa(etapa, [py, os.path.join(AQUI, "planos.py"), estado, "--out", pla, "--dxf", dxf, "--params", pj_p], V,
                             seguidor_archivos(pla, (".pdf",), 11, est[etapa], "planos dibujados"), est[etapa])
            try:
                _guardar_json(os.path.join(tr, "planos_resumen.json"), json.loads(r["out"][r["out"].index("{"):]))
            except ValueError:
                pass
            det = "%d planos en PDF y DXF" % len([f for f in os.listdir(pla) if f.endswith(".pdf")])
        elif etapa == "memorias":
            if os.path.isdir(mem):
                shutil.rmtree(mem)
            os.makedirs(mem)
            r = correr_etapa(etapa, [py, os.path.join(AQUI, "memorias.py"), estado, "--out", mem, "--params", pj_p], V,
                             seguidor_archivos(mem, (".docx", ".xlsx"), 6, est[etapa], "documentos escritos"), est[etapa])
            det = "%d memorias en Word y cuadros de areas en Excel" % len([f for f in os.listdir(mem) if f.endswith(".docx")])
        else:
            ctx["res"] = _json(os.path.join(lot, base + "_resumen.json"), {})
            ctx["planos"] = _json(os.path.join(tr, "planos_resumen.json"), {})
            R, faltan, ruta_zip = armar_paquete(ctx, V)
            r = dict(avisos=[], dur=time.time() - t0)
            det = "RESUMEN.html, RESUMEN.txt y %d carpetas%s" % (len(CARPETAS), " mas el zip" if ruta_zip else "")
            if faltan:
                avisos.append("El paquete esta incompleto: sin archivos en %s. Corra el flujo completo o retome desde la etapa que falta." % ", ".join(faltan))
        for av in r["avisos"]:
            if av not in avisos:
                avisos.append(av)
        dur = time.time() - t0
        tiempos[etapa] = round(dur, 1)
        ctx["corridas"].append((etapa, dur))
        V.decir("      listo en %s: %s" % (_mmss(dur), det))
    _guardar_json(tiempos_f, tiempos)
    if faltan:  # el aviso de paquete incompleto tambien debe quedar escrito en el RESUMEN
        R, faltan, ruta_zip = armar_paquete(ctx, V)

    V.decir("")
    V.decir("=" * 78)
    V.decir("TERMINADO: %s" % R["proyecto"])
    for k, v in R["claves"][:2] + R["claves"][3:5] + R["claves"][6:8]:
        V.decir("  %-34s %s" % (k, v))
    for titulo, items in (("PUNTOS POR REVISAR", R["revisar"]), ("AVISOS DE LOS DATOS DE ENTRADA", R["avisos"]), ("SUPUESTOS POR CONFIRMAR", R["supuestos"])):
        if items:
            V.decir("")
            V.decir("%s (%d):" % (titulo, len(items)))
            for i, x in enumerate(items):
                V.decir("  %d. %s" % (i + 1, x))
    V.decir("")
    V.decir("Ademas hay %d observaciones de la lotificacion; estan en el RESUMEN." % len(R["observaciones"]))
    V.decir("Paquete de entrega:  %s" % sal)
    V.decir("Empiece por abrir:   %s" % os.path.join(sal, "RESUMEN.html"))
    if ruta_zip:
        V.decir("Zip para enviar:     %s" % ruta_zip)
    V.decir("Bitacora:            %s" % os.path.join(tr, "bitacora.log"))
    V.decir(AVISO_ANTEPROYECTO)
    if V.silencioso:
        print("Listo: %s" % sal, flush=True)
    return EN.SALIDA_OK


# ------------------------------------------------------------------ asistente de inicio
class SinRespuesta(Exception):
    pass


def asistente(dxf=None, entrada=input, decir=print, destino=None):
    """Pregunta lo indispensable y escribe el archivo de parametros. Devuelve la ruta escrita."""
    def preguntar(texto, om=None, opciones=None, validar=None):
        while True:
            if opciones:
                decir("")
                decir(texto)
                for i, (clave, nota) in enumerate(opciones):
                    decir("   %d) %s%s" % (i + 1, clave, "  - " + nota if nota else ""))
                ind = "Escriba el numero o el nombre" + (" [Enter = %s]: " % om if om is not None else ": ")
            else:
                ind = "\n%s%s: " % (texto, " [Enter = %s]" % om if om not in (None, "") else "")
            try:
                r = entrada(ind).strip()
            except EOFError:
                raise SinRespuesta()
            if not r and om is not None:
                r = str(om)
            if opciones:
                claves = [c for c, _ in opciones]
                if r.isdigit() and 1 <= int(r) <= len(claves):
                    return claves[int(r) - 1]
                m = [c for c in claves if EN._plano(c) == EN._plano(r)]
                if m:
                    return m[0]
                if validar is None:
                    s = EN._parecido(r, claves)
                    decir("   \"%s\" no es una opcion.%s" % (r, " Quiso decir \"%s\"?" % s if s else ""))
                    continue
            if validar:
                try:
                    return validar(r)
                except ValueError as ex:
                    decir("   " + str(ex))
                    continue
            if r:
                return r
            decir("   Hace falta una respuesta.")

    def numero(mn, mx):
        def f(r):
            try:
                v = float(r.replace(",", "."))
            except ValueError:
                raise ValueError("Escriba un numero, por ejemplo 7.5")
            if not mn <= v <= mx:
                raise ValueError("Debe estar entre %g y %g." % (mn, mx))
            return v
        return f

    def si_no(texto, om):
        def f(r):
            if EN._plano(r) not in ("s", "si", "n", "no"):
                raise ValueError("Responda s o n.")
            return EN._plano(r) in ("s", "si")
        return preguntar(texto + " (s/n)", "s" if om else "n", validar=f)

    def nombre_ok(r):
        import re
        if not r.strip():
            raise ValueError("Hace falta el nombre.")
        if re.search(r'[\\/:*?"<>|]', r):
            raise ValueError("El nombre no puede llevar \\ / : * ? \" < > |")
        return r.strip()

    M = EN._motor()
    decir("ASISTENTE DE INICIO")
    decir("Le hare unas preguntas y escribire el archivo de parametros. Enter acepta lo que esta entre corchetes.")
    decir("Todo lo demas (dotacion, lluvia, kVA, CBR...) queda con su valor por omision dentro del archivo, comentado, para que lo cambie cuando tenga las factibilidades.")
    v = {}
    v[("proyecto", "nombre")] = preguntar("1. Nombre del fraccionamiento (asi se rotulan los planos)", validar=nombre_ok)
    if dxf is None:
        r = preguntar("2. Ruta del DXF del predio (Enter si todavia no lo tiene a la mano)", om="", validar=lambda r: r)
        dxf = r or None
    if dxf:
        rev = EN.revisar_dxf(dxf)
        decir("")
        decir(EN.informe_dxf(rev))
        sal = rev["datos"].get("salidas") or {}
        if not rev["errores"] and not sal:
            decir("\nIMPORTANTE: antes de calcular marque en el DXF el acceso como SALIDA 1 (y SALIDA 2 si hay segunda salida): un punto o circulo sobre el lindero, en una capa con ese nombre.")
    else:
        decir("\nRecuerde marcar en el DXF los accesos: un punto o circulo sobre el lindero en una capa SALIDA 1 (ingreso principal) y, si hay segunda salida, SALIDA 2.")
        decir("Cuando lo tenga, reviselo con:  python3 fraccionar.py --revisar predio.dxf")
    estados = EN.catalogo_estados()
    if len(estados) > 1:
        est = preguntar("3. Estado cuyos criterios se aplican", om=estados[0], opciones=[(e, "") for e in estados])
    else:
        est = preguntar("3. Estado donde esta el predio (esta version trae los criterios de %s)" % estados[0], om=estados[0], validar=lambda r: r)
        if not EN.es_jalisco(est) and EN._plano(est) != EN._plano(estados[0]):
            decir("   Aviso: se calculara con los criterios de %s; revise frentes, superficies y cesion contra la ley de %s." % (estados[0], est))
    v[("normativa", "estado")] = est
    tipos = EN.catalogo_tipos(est)
    Z = M.ZONAS
    if tipos:  # otro estado: el tipo de fraccionamiento de su ley fija los minimos; no se pregunta la zona de Jalisco
        tipo = preguntar("4. Tipo de fraccionamiento segun la ley de %s" % est, om=tipos[0], opciones=[(t, "") for t in tipos])
        v[("normativa", "tipo_fraccionamiento")] = tipo
        fmin_, smin_ = EN.minimos_del_estado(est, tipo)
        z = dict(frente=fmin_ if fmin_ else 6.0, sup=smin_ if smin_ else 90.0)
        if not fmin_ or not smin_:
            decir("   Aviso: la norma capturada de %s no trae frente o superficie minima para ese tipo; se proponen %g m y %g m2. Confirmelos en la ley." % (est, z["frente"], z["sup"]))
    else:
        zona = preguntar("4. Zona", om=M.DEF["zona"], opciones=[(k, "frente minimo %g m, superficie minima %g m2" % (z["frente"], z["sup"])) for k, z in Z.items()])
        v[("normativa", "zona")] = zona
        z = Z[zona]
    fr = preguntar("5. Frente del lote tipo, en metros (minimo %g)" % z["frente"], om="%g" % z["frente"], validar=numero(z["frente"], 100))
    fmin = math.ceil(z["sup"] / fr * 100 - 1e-6) / 100
    fo = preguntar("   Fondo del lote tipo, en metros (minimo %g para cumplir %g m2)" % (fmin, z["sup"]), om="%g" % max(fmin, 15.0), validar=numero(z["sup"] / fr - 1e-9, 200))
    v[("lote", "frente")], v[("lote", "fondo")] = fr, fo
    dc, dl = M.DEF["colectora"], M.DEF["local"]
    if not si_no("6. Secciones de vialidad: avenida de %g m (arroyo %g + 2 banquetas de %g) y calles de %g m (arroyo %g + 2 banquetas de %g). Las dejo asi?"
                 % (dc["arroyo"] + 2 * dc["banqueta"], dc["arroyo"], dc["banqueta"], dl["arroyo"] + 2 * dl["banqueta"], dl["arroyo"], dl["banqueta"]), True):
        for sec, d, nom in (("vialidades.avenida", dc, "la avenida"), ("vialidades.calle", dl, "las calles")):
            v[(sec, "arroyo")] = preguntar("   Arroyo de %s, en metros" % nom, om="%g" % d["arroyo"], validar=numero(4, 40))
            v[(sec, "banqueta")] = preguntar("   Banqueta de %s, en metros" % nom, om="%g" % d["banqueta"], validar=numero(0, 8))
            v[(sec, "lados_banqueta")] = int(preguntar("   Banqueta de %s en cuantos lados (0, 1 o 2)" % nom, om="2", validar=numero(0, 2)))
    v[("areas", "comercial_pct")] = preguntar("7. Porcentaje de area comercial (lo usual es de 3 a 4; 0 = sin comercio)", om="4", validar=numero(0, 30))
    v[("areas", "planta_tratamiento")] = si_no("   Lleva planta de tratamiento?", False)
    tema = preguntar("8. Tema para los nombres de las calles", om="arboles", opciones=[(t, ", ".join(x.title() for x in EN.TEMAS[t][:3]) + "...") for t in EN.TEMAS])
    v[("calles", "tema")] = tema
    PAV = dict(empedrado="empedrado zampeado", adoquin="adoquin de concreto", asfalto="carpeta asfaltica", concreto="concreto hidraulico", hibrido="huellas de concreto con empedrado")
    v[("pavimento", "tipo")] = preguntar("9. Tipo de pavimento", om=EN.omision_planos()["pavimento"], opciones=[(k, PAV.get(k, "")) for k in EN._planos().PAVIMENTOS])
    lleva = si_no("10. Lleva geocelda?", True)
    v[("geocelda", "lleva")] = lleva
    if lleva:
        v[("geocelda", "capa")] = preguntar("   En que capa va la geocelda", om="base", opciones=[("base", "recomendada: sobre geotextil, confina el material justo bajo la superficie"), ("subbase", "")])
    if destino is None:
        sug = v[("proyecto", "nombre")].replace(" ", "_") + ".toml"
        destino = preguntar("11. Nombre del archivo de parametros a escribir", om=sug, validar=lambda r: r if r.lower().endswith(".toml") else r + ".toml")
        if os.path.exists(destino) and not si_no("   Ya existe %s. Lo reemplazo?" % destino, False):
            raise EN.ErrorEntrada("No se escribio nada: ya existe %s. Corra de nuevo el asistente y elija otro nombre." % destino)
    txt = EN.plantilla(v)
    import tomllib
    EN.interpretar(tomllib.loads(txt), "toml", destino)  # lo que se escribe tiene que pasar la misma validacion que al calcular
    try:
        with open(destino, "w", encoding="utf-8") as f:
            f.write(txt)
    except OSError as ex:
        raise EN.ErrorEntrada("No se pudo escribir %s (%s). Elija otra carpeta o nombre." % (destino, ex.strerror or ex))
    decir("")
    decir("Listo: se escribio %s" % os.path.abspath(destino))
    decir("Puede abrirlo con el Bloc de notas para ajustar cualquier valor; cada uno trae su explicacion.")
    decir("Siguiente paso:")
    if dxf:
        decir("   python3 fraccionar.py %s %s" % (dxf, destino))
    else:
        decir("   python3 fraccionar.py --revisar predio.dxf        (revisa el DXF en segundos)")
        decir("   python3 fraccionar.py predio.dxf %s" % destino)
    return destino


# ------------------------------------------------------------------ linea de comandos
class Analizador(argparse.ArgumentParser):
    def format_help(self):
        return super().format_help().replace("usage: ", "uso: ", 1)

    def error(self, message):
        t = {"unrecognized arguments": "opcion que no existe", "expected one argument": "le falta su valor", "invalid choice": "valor no permitido",
             "argument": "opcion", "choose from": "elija entre", "not allowed with": "no se puede combinar con"}
        for k, v in t.items():
            message = message.replace(k, v)
        sys.stderr.write("ERROR: comando mal escrito: %s\n\n%s\nAyuda completa:  python3 fraccionar.py --help\n" % (message, USO))
        sys.exit(EN.SALIDA_USO)


USO = """Uso:
  python3 fraccionar.py --nuevo [predio.dxf]              asistente: hace las preguntas y escribe el archivo de parametros
  python3 fraccionar.py --revisar predio.dxf              revisa el DXF en segundos y dice que le falta
  python3 fraccionar.py predio.dxf parametros.toml        corre todo: lotificacion, planos, memorias y paquete de entrega
  python3 fraccionar.py predio.dxf parametros.toml --desde planos --zip     retoma sin repetir la lotificacion y deja el zip
"""


def analizador():
    ap = Analizador(prog="fraccionar.py", formatter_class=argparse.RawDescriptionHelpFormatter, add_help=False,
                    description="Lotifica un fraccionamiento desde un DXF y deja planos, memorias, cuadros y un resumen, con un solo comando.\n\n" + USO,
                    epilog="Etapas: lotificacion (la que mas tarda), planos, memorias, paquete.\n"
                           "Codigos de salida: 0 termino bien; 1 hay que corregir un dato de entrada; 2 comando mal escrito; 3 falla interna; 130 interrumpido.\n"
                           "Ejemplo:  python3 fraccionar.py ejemplos/predio_ejemplo.dxf ejemplos/parametros.toml")
    ap.usage = "python3 fraccionar.py [predio.dxf] [parametros.toml] [opciones]"
    ap._positionals.title, ap._optionals.title = "archivos", "opciones"
    ap.add_argument("-h", "--help", action="help", help="muestra esta ayuda")
    ap.add_argument("dxf", nargs="?", help="DXF del predio: lindero cerrado, curvas de nivel y accesos SALIDA 1 / SALIDA 2")
    ap.add_argument("parametros", nargs="?", help="archivo de parametros (.toml; tambien acepta los .json anteriores)")
    ap.add_argument("--nuevo", action="store_true", help="asistente de inicio: pregunta lo indispensable y escribe el archivo de parametros")
    ap.add_argument("--revisar", action="store_true", help="solo revisa el DXF (y los parametros, si se dan) y dice que encontro y que falta")
    ap.add_argument("--parametros-avanzados", "--parametros", dest="lista", action="store_true", help="lista todos los parametros internos y su valor por omision")
    ap.add_argument("--salida", metavar="CARPETA", help="carpeta del paquete de entrega (por omision: salida/NOMBRE_DEL_PROYECTO)")
    ap.add_argument("--desde", choices=ETAPAS, default="lotificacion", help="retoma desde esa etapa usando lo ya calculado en la carpeta de salida")
    ap.add_argument("--zip", action="store_true", help="ademas deja el paquete en un solo archivo NOMBRE_entrega_completa.zip")
    ap.add_argument("--silencioso", action="store_true", help="no muestra el avance; solo errores y el renglon final (todo queda en la bitacora)")
    ap.add_argument("--params-planos", metavar="JSON", help="solo con los JSON anteriores: el archivo de parametros de planos, si va aparte")
    return ap


def main(argv=None):
    EN.consola_segura()
    a = analizador().parse_args(argv)
    V = Vista(a.silencioso)
    try:
        if a.lista:
            print(EN.tabla_parametros())
            return EN.SALIDA_OK
        if a.nuevo:
            asistente(a.dxf)
            return EN.SALIDA_OK
        if a.revisar:
            if not a.dxf:
                raise EN.ErrorEntrada("Falta el DXF a revisar.\nUso:  python3 fraccionar.py --revisar predio.dxf")
            dxf, par_r = (a.parametros, a.dxf) if a.dxf.lower().endswith((".toml", ".json")) and a.parametros else (a.dxf, a.parametros)
            par = EN.cargar_parametros(par_r, a.params_planos) if par_r else None
            R = EN.revisar_dxf(dxf, par["L"] if par else None)
            print(EN.informe_dxf(R))
            if par:
                print("\nPARAMETROS: %s sin errores%s" % (par_r, "." if not par["avisos"] else ", con %d aviso(s):" % len(par["avisos"])))
                for x in par["avisos"]:
                    print("  [AVISO] " + x)
            if not R["errores"]:
                print("\nSiguiente paso:  python3 fraccionar.py %s %s" % (dxf, par_r or "parametros.toml   (si no tiene parametros: python3 fraccionar.py --nuevo %s)" % dxf))
            return EN.SALIDA_ENTRADA if R["errores"] else EN.SALIDA_OK
        return flujo(a, V)
    except EN.ErrorEntrada as ex:
        V.error("ERROR: " + ex.texto())
        return EN.SALIDA_ENTRADA
    except SinRespuesta:
        V.error("ERROR: el asistente necesita que usted conteste en la terminal y no hay quien conteste (entrada cerrada).\n"
                "  Corralo en una terminal, o copie y edite la plantilla ejemplos/parametros.toml")
        return EN.SALIDA_ENTRADA
    except Falla as ex:
        V.error("ERROR: " + ex.texto.replace("ERROR: ", "", 1) if ex.texto.startswith("ERROR: ") else "ERROR: " + ex.texto)
        if V.bit:
            V.error("  Bitacora con el detalle: %s" % V.bit.name)
        return ex.codigo
    except BrokenPipeError:  # la salida se mando a otro programa que cerro antes (por ejemplo "| head")
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        return EN.SALIDA_OK
    except KeyboardInterrupt:
        V.error("\nInterrumpido por el usuario. Lo ya terminado se conserva; puede retomar con --desde ETAPA.")
        return EN.SALIDA_INTERRUMPIDO
    except Exception as ex:
        if os.environ.get("FRACCIONAR_TRAZA") == "1":
            raise
        V.error(EN.mensaje_falla("fraccionar.py", ex, EN.guardar_traza("fraccionar")))
        return EN.SALIDA_INTERNA
    finally:
        V.cerrar()


if __name__ == "__main__":
    sys.exit(main())
