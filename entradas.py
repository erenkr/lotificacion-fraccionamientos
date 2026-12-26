#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""entradas.py - Todo lo que tiene que ver con lo que el usuario ENTREGA al programa, antes de calcular:

  - el archivo unico de parametros (TOML comentado en espanol, o los JSON anteriores): lectura, valores por omision,
    validacion de nombres (sugiere el mas parecido) y de rangos (explica por que no se puede);
  - la revision previa del DXF en lenguaje llano (capa y area del poligono, curvas, accesos, cauces, unidades);
  - los mensajes de error: ninguno es una traza de Python; cada uno dice que paso, donde y que hacer.

No calcula ni dibuja nada. Lo usan fraccionar.py y, al arrancar, motor.py, planos.py y memorias.py.
Codigos de salida comunes: 0 termino bien, 1 hay que corregir una entrada, 2 comando mal escrito, 3 falla interna, 130 interrumpido.
"""
import contextlib
import difflib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import traceback

SALIDA_OK, SALIDA_ENTRADA, SALIDA_USO, SALIDA_INTERNA, SALIDA_INTERRUMPIDO = 0, 1, 2, 3, 130


class ErrorEntrada(Exception):
    """Algo que el usuario puede corregir. problemas: lista de textos, cada uno con que paso, donde y que hacer."""

    def __init__(self, problemas, titulo=None):
        self.problemas = [problemas] if isinstance(problemas, str) else list(problemas)
        self.titulo = titulo
        super().__init__("\n".join(self.problemas))

    def texto(self):
        n = len(self.problemas)
        cab = self.titulo or ("No se puede continuar: hay 1 cosa por corregir." if n == 1 else "No se puede continuar: hay %d cosas por corregir." % n)
        return cab + "\n" + "\n".join("  %d. %s" % (i + 1, p.replace("\n", "\n     ")) for i, p in enumerate(self.problemas))


def consola_segura():
    """En Windows la consola puede no tener todos los caracteres: se sustituyen en vez de tronar."""
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(errors="replace")
        except Exception:
            pass


# ------------------------------------------------------------------ catalogos (se leen de los programas, no se duplican)
_CACHE = {}


def _motor():
    if "motor" not in _CACHE:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import motor
        _CACHE["motor"] = motor
    return _CACHE["motor"]


def _planos():
    if "planos" not in _CACHE:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import planos
        _CACHE["planos"] = planos
    return _CACHE["planos"]


def omision_lotificacion():
    return _motor().DEF


def omision_planos():
    PL = _planos()
    d = dict(nombre_avenida=None, nombres=[])
    d.update(PL.DEF_VIAL)
    d.update(getattr(PL, "DEF_RE", {}))
    d.update(PL.DEF)
    return d


# claves que otro modulo puede agregar al motor (criterios por estado); se aceptan aunque el motor todavia no las conozca
CLAVES_NORMATIVA = ("estado", "tipo_fraccionamiento")


def catalogo_estados():
    """Estados con norma capturada en la carpeta normas/ (Jalisco primero, que es el criterio por omision)."""
    try:
        import normas
        nombres = [normas.cargar(e).get("estado") or e for e in normas.listar_estados()]
    except Exception:
        nombres = []
    nombres = sorted(set(nombres), key=lambda n: (_plano(n) != "jalisco", _plano(n)))
    return nombres or ["Jalisco"]


def catalogo_tipos(estado=None):
    """Tipos de fraccionamiento que define la ley del estado. En Jalisco el tipo lo da la zona (H1-U a H4-U)."""
    if es_jalisco(estado):
        return []
    try:
        import normas
        t = normas.cargar(estado).get("tipos") or {}
        return list(t) if isinstance(t, dict) else [x.get("clave") for x in t if x.get("clave")]
    except Exception:
        return []


def minimos_del_estado(estado, tipo):
    """Frente y superficie minimos de lote segun la norma del estado y tipo (None si la norma no los trae)."""
    try:
        import normas
        M = _motor()
        z = normas.aplicar(dict(M.DEF), estado, tipo or None, usuario={}, zonas=M.ZONAS).get("zona_motor") or {}
        return z.get("frente"), z.get("sup")
    except (Exception, SystemExit):
        return None, None


def motor_aplica_estado():
    try:
        import normas
        return bool(normas.listar_estados())
    except Exception:
        return False


def _plano(s):
    """Texto sin acentos y en minusculas, para comparar lo que escribe el usuario."""
    s = str(s).strip().lower()
    for a, b in zip("áéíóúüñ", "aeiouun"):
        s = s.replace(a, b)
    return s


def es_jalisco(estado):
    return estado is None or _plano(estado) in ("", "jalisco", "jal", "jal.")


# ------------------------------------------------------------------ nombres de calles por tema
TEMAS = {
    "egipcio": ["RAMSES", "NEFERTITI", "OSIRIS", "ISIS", "HORUS", "ANUBIS", "TUTANKAMON", "CLEOPATRA", "KEOPS", "KEFREN", "MICERINO", "LUXOR", "KARNAK", "TEBAS", "MENFIS",
                "ABU SIMBEL", "GIZA", "HATSHEPSUT", "AMON", "SETI", "NEFERTARI", "ASUAN", "SAQQARA", "EDFU"],
    "griego": ["ATENEA", "APOLO", "ARTEMISA", "HERMES", "POSEIDON", "DEMETER", "HERA", "ZEUS", "AFRODITA", "HEFESTO", "ARES", "DIONISIO", "OLIMPO", "DELFOS", "ITACA",
               "CORINTO", "ESPARTA", "CRETA", "RODAS", "MICENAS", "ATENAS", "TROYA", "PERSEFONE", "HELIOS"],
    "celta": ["AVALON", "MERLIN", "MORGANA", "BRIGID", "DAGDA", "LUGH", "CERNUNNOS", "EPONA", "TARA", "ERIN", "DANU", "OGMA", "BELENUS", "TARANIS", "NUADA",
              "RHIANNON", "ARIANRHOD", "CAMELOT", "EXCALIBUR", "DRUIDA", "TREBOL", "ARTURO", "GINEBRA", "LANCELOT"],
    "romano": ["JUPITER", "JUNO", "MINERVA", "NEPTUNO", "MARTE", "VENUS", "DIANA", "MERCURIO", "VULCANO", "CERES", "VESTA", "SATURNO", "JANO", "AURORA", "FORTUNA",
               "VICTORIA", "CONCORDIA", "POMPEYA", "CAPITOLIO", "PALATINO", "AVENTINO", "TIBER", "APIA", "AUGUSTA"],
    "prehispanico": ["QUETZALCOATL", "TLALOC", "TONATIUH", "XOCHIQUETZAL", "MEZTLI", "CITLALLI", "XOCHITL", "TENOCHTITLAN", "TLATELOLCO", "TEXCOCO", "CUAUHTEMOC", "MOCTEZUMA",
                     "NEZAHUALCOYOTL", "IZTACCIHUATL", "POPOCATEPETL", "MITLA", "TULA", "UXMAL", "PALENQUE", "TULUM", "COBA", "KUKULKAN", "IXCHEL", "ITZAMNA"],
    "arboles": ["ENCINO", "ROBLE", "FRESNO", "PRIMAVERA", "JACARANDA", "TABACHIN", "MEZQUITE", "HUIZACHE", "PAROTA", "CEIBA", "AHUEHUETE", "PINO", "CEDRO", "NOGAL", "SABINO",
                "LAUREL", "OLMO", "ALAMO", "SAUCE", "GUAMUCHIL", "ROSA MORADA", "CAOBA", "HIGUERA", "ARRAYAN"],
    "flores": ["BUGAMBILIA", "AZUCENA", "GARDENIA", "MAGNOLIA", "ORQUIDEA", "DALIA", "GIRASOL", "TULIPAN", "JAZMIN", "LAVANDA", "MARGARITA", "CAMELIA", "AZALEA", "GERANIO",
               "ALCATRAZ", "NARDO", "VIOLETA", "AMAPOLA", "CLAVEL", "HORTENSIA", "LIRIO", "PETUNIA", "BEGONIA", "NOCHEBUENA"],
    "aves": ["CENZONTLE", "COLIBRI", "GORRION", "CARDENAL", "CALANDRIA", "QUETZAL", "AGUILA", "HALCON", "GAVIOTA", "GARZA", "PELICANO", "GOLONDRINA", "JILGUERO", "TUCAN",
             "GUACAMAYA", "FLAMENCO", "CODORNIZ", "PALOMA", "CANARIO", "RUISENOR", "ALONDRA", "FAISAN", "TORTOLA", "ZENZONTLE REAL"],
    "volcanes": ["CEBORUCO", "SANGANGUEY", "COLIMA", "TEQUILA", "PARICUTIN", "JORULLO", "TANCITARO", "XINANTECATL", "MALINCHE", "CITLALTEPETL", "AJUSCO", "TACANA",
                 "CHICHONAL", "SAN JUAN", "TEPETILTIC", "NEVADO", "PICO DE ORIZABA", "COFRE DE PEROTE", "TELAPON", "TLALOC", "XITLE", "CERRO GRANDE", "LAS NAVAJAS", "SAN PEDRO"],
    "rios": ["LERMA", "SANTIAGO", "AMECA", "BALSAS", "PANUCO", "GRIJALVA", "USUMACINTA", "PAPALOAPAN", "BRAVO", "CONCHOS", "YAQUI", "FUERTE", "SUCHIATE", "COATZACOALCOS",
             "TUXPAN", "NAZAS", "AGUANAVAL", "ACAPONETA", "SAN PEDRO", "HUAYNAMOTA", "BOLANOS", "VERDE", "ATOYAC", "TAMESI"],
}


def nombres_por_tema(tema):
    """(avenida, calles) del tema, o None si el tema no esta en la lista."""
    t = _plano(tema)
    for k in TEMAS:
        if t == k or t.rstrip("s") == k.rstrip("s"):
            n = TEMAS[k]
            return "AV. " + n[0], ["CALLE " + x for x in n[1:]]
    return None


# ------------------------------------------------------------------ el archivo unico de parametros
# Cada campo: seccion y clave como las escribe el usuario; destino "L" (lotificacion), "P" (planos y memorias) o "X" (lo arma el programa);
# ruta = nombre interno que leen motor.py o planos.py; rango y opciones para validar; ayuda = comentario que sale en la plantilla.
def _c(sec, clave, dest, ruta, ayuda, mn=None, mx=None, op=None, tipo=None, om=None, confirmar=None):
    return dict(sec=sec, clave=clave, dest=dest, ruta=ruta, ayuda=ayuda, mn=mn, mx=mx, op=op, tipo=tipo, om=om, confirmar=confirmar)


SECCIONES = [
    ("proyecto", "PROYECTO"),
    ("normativa", "ESTADO, TIPO DE FRACCIONAMIENTO Y ZONA\n# La zona fija el frente y la superficie minimos del lote."),
    ("lote", "LOTE TIPO (metros)"),
    ("areas", "AREAS: cesion, comercio, planta de tratamiento"),
    ("vialidades", "VIALIDADES\n# Seccion total de una calle = arroyo + banqueta x lados_banqueta."),
    ("vialidades.avenida", "Avenida de ingreso (eje vial unico que parte de la SALIDA 1)"),
    ("vialidades.calle", "Calles locales"),
    ("calles", "NOMBRES DE CALLES\n# Elija un tema o escriba sus propios nombres; asi ningun plano sale con \"CALLE 1\"."),
    ("pavimento", "PAVIMENTO (se revisa con AASHTO 93 por tipo de calle)"),
    ("geocelda", "GEOCELDA"),
    ("ingenierias", "INGENIERIAS: agua potable, drenaje, pluvial, electrica y alumbrado\n"
                    "# Son valores de anteproyecto: sustituyalos por los de la factibilidad del organismo operador y de CFE."),
    ("dxf", "LECTURA DEL DXF (solo si sus capas tienen otros nombres)\n"
            "# Deje \"\" para que el programa las reconozca solo. Acepta parte del nombre: \"PERIM\" encuentra la capa 0-PERIMETRO."),
    ("trazo", "TRAZO"),
]

CAMPOS = [
    _c("proyecto", "nombre", "L", "proyecto", "Nombre del fraccionamiento: rotula los planos y nombra los archivos."),
    _c("normativa", "estado", "X", "estado", "Estado de la Republica cuyos criterios se aplican.", tipo=str, om="Jalisco"),
    _c("normativa", "tipo_fraccionamiento", "X", "tipo_fraccionamiento", "Tipo de fraccionamiento segun la ley del estado. Deje \"\" para el habitacional urbano de la zona.", tipo=str, om=""),
    _c("normativa", "zona", "L", "zona", "Zona habitacional."),
    _c("lote", "frente", "L", "lote.frente", "Frente del lote tipo, en metros. No puede ser menor que el minimo de la zona.", mn=3.0, mx=100.0),
    _c("lote", "fondo", "L", "lote.fondo", "Fondo del lote tipo, en metros. Frente x fondo no puede ser menor que la superficie minima de la zona.", mn=6.0, mx=200.0),
    _c("areas", "cesion_pct", "L", "cesion_pct", "Area de cesion para destinos, en % del area bruta. Todo lo verde cuenta como cesion.", mn=0.0, mx=40.0),
    _c("areas", "comercial_pct", "L", "comercial_pct", "Area comercial, en % del area bruta (lo usual es de 2 a 6; 0 = sin comercio).", mn=0.0, mx=30.0),
    _c("areas", "planta_tratamiento", "L", "ptar", "Reservar sitio para planta de tratamiento (dentro de la cesion, en el punto bajo)."),
    _c("areas", "manzana_min_lotes", "L", "manzana_min_lotes", "Lotes minimos para que una hilera cuente como manzana.", mn=2, mx=60, tipo=int),
    _c("vialidades", "pendiente_minima", "L", "pend_min", "Pendiente minima de la rasante para que escurra, en %.", mn=0.0, mx=3.0),
    _c("vialidades", "pendiente_maxima_calle", "L", "pend_max_local", "Pendiente maxima de las calles locales, en %.", mn=2.0, mx=20.0),
    _c("vialidades.avenida", "jerarquia", "L", "colectora.jerarquia", "Jerarquia vial (fija pendiente maxima y radio)."),
    _c("vialidades.avenida", "arroyo", "L", "colectora.arroyo", "Ancho del arroyo, en metros.", mn=5.0, mx=40.0),
    _c("vialidades.avenida", "banqueta", "L", "colectora.banqueta", "Ancho de cada banqueta, en metros.", mn=0.0, mx=8.0),
    _c("vialidades.avenida", "lados_banqueta", "L", "colectora.lados_banqueta", "Banqueta en 1 o en 2 lados (0 = sin banqueta).", op=[0, 1, 2], tipo=int),
    _c("vialidades.calle", "jerarquia", "L", "local.jerarquia", "Jerarquia vial."),
    _c("vialidades.calle", "arroyo", "L", "local.arroyo", "Ancho del arroyo, en metros (en cotos cerrados suele ser de 7 a 9).", mn=4.0, mx=30.0),
    _c("vialidades.calle", "banqueta", "L", "local.banqueta", "Ancho de cada banqueta, en metros.", mn=0.0, mx=8.0),
    _c("vialidades.calle", "lados_banqueta", "L", "local.lados_banqueta", "Banqueta en 1 o en 2 lados (0 = sin banqueta).", op=[0, 1, 2], tipo=int),
    _c("calles", "tema", "X", "tema", "Tema de los nombres. Se usa solo si la lista \"nombres\" esta vacia.", tipo=str, om=""),
    _c("calles", "avenida", "P", "nombre_avenida", "Nombre de la avenida de ingreso. \"\" = el primero del tema.", tipo=str, om=""),
    _c("calles", "nombres", "P", "nombres", "Nombres propios de las calles, en orden. [] = se toman del tema.", tipo=list, om=[]),
    _c("pavimento", "tipo", "P", "pavimento", "Superficie de rodamiento."),
    _c("pavimento", "cbr", "P", "cbr", "CBR de la subrasante, en %.", mn=1.0, mx=100.0, confirmar="el estudio de mecanica de suelos"),
    _c("pavimento", "esal_avenida", "X", "esal.0", "Ejes equivalentes de 8.2 t en la vida util, avenida.", mn=1000.0, mx=1e8, tipo=float, confirmar="el estudio de transito"),
    _c("pavimento", "esal_calle", "X", "esal.1", "Ejes equivalentes de 8.2 t en la vida util, calles locales.", mn=1000.0, mx=1e8, tipo=float, confirmar="el estudio de transito"),
    _c("geocelda", "lleva", "X", "geocelda_lleva", "Si el pavimento lleva geocelda.", tipo=bool),
    _c("geocelda", "capa", "X", "geocelda_capa", "Capa donde se coloca. Se recomienda la base, sobre geotextil.", op=["base", "subbase"], tipo=str),
    _c("ingenierias", "habitantes_por_vivienda", "P", "hab_viv", "Habitantes por vivienda.", mn=1.0, mx=12.0, confirmar="el organismo operador de agua"),
    _c("ingenierias", "dotacion", "P", "dotacion", "Dotacion de agua potable, en litros por habitante al dia.", mn=50.0, mx=600.0, confirmar="el organismo operador de agua"),
    _c("ingenierias", "aportacion", "P", "aportacion", "Parte de la dotacion que llega al drenaje (0.80 = 80 %).", mn=0.5, mx=1.0),
    _c("ingenierias", "intensidad_lluvia", "P", "i_lluvia", "Intensidad de lluvia de diseno, en mm por hora.", mn=10.0, mx=400.0, confirmar="el estudio hidrologico o las isoyetas de la SICT"),
    _c("ingenierias", "coeficiente_escurrimiento", "P", "c_esc", "Coeficiente de escurrimiento (de 0 a 1).", mn=0.05, mx=1.0),
    _c("ingenierias", "kva_por_vivienda", "P", "kva_viv", "Demanda electrica por vivienda, en kVA.", mn=0.3, mx=25.0, confirmar="la factibilidad de CFE"),
    _c("ingenierias", "kva_transformador", "P", "kva_trafo", "Capacidad del transformador tipo, en kVA.", mn=10.0, mx=500.0, confirmar="la factibilidad de CFE"),
    _c("ingenierias", "caida_tension_max", "P", "dv_max", "Caida de tension maxima en baja tension, en %.", mn=0.5, mx=5.0),
    _c("ingenierias", "watts_luminaria", "P", "w_lum", "Potencia de cada luminaria, en watts.", mn=10.0, mx=400.0),
    _c("ingenierias", "separacion_luminarias", "P", "sep_lum", "Separacion maxima entre postes de alumbrado, en metros.", mn=10.0, mx=60.0),
    _c("dxf", "capa_poligono", "L", "capa_poligono", "Capa del lindero del predio.", tipo=str, om=""),
    _c("dxf", "capa_curvas", "L", "capa_curvas", "Capa de las curvas de nivel.", tipo=str, om=""),
    _c("dxf", "capa_cotas", "L", "capa_cotas", "Capa de los puntos con cota.", tipo=str, om=""),
    _c("trazo", "modo", "L", "modo", "auto = el programa prueba varias trazas y elige la de mejor puntaje.",
       op=["auto", "todos", "urbanista", "ordenado", "hibrido", "organico"]),
    _c("trazo", "variantes_organico", "L", "variantes_organico", "Trazas organicas a probar cuando las ordenadas no dan (mas variantes = mas minutos).", mn=1, mx=12, tipo=int),
]

AYUDA_AVANZADO = (
    "AVANZADO: cualquier otro criterio de los programas, con su nombre interno.\n"
    "# La lista completa y sus valores por omision se ven con:  python3 fraccionar.py --parametros\n"
    "# Ejemplo:\n"
    "#   [avanzado.lotificacion]\n"
    "#   lote_fondo_max = 30.0\n"
    "#   [avanzado.planos]\n"
    "#   manning = 0.010")

# rangos de las claves internas (para los JSON anteriores y la seccion avanzado); lo que no esta aqui solo se revisa por tipo
RANGOS_INTERNOS = {("L", "celda"): (0.5, 20.0), ("L", "fases"): (1, 8), ("L", "franja_restriccion"): (0.0, 100.0), ("L", "radio_esquina"): (0.0, 20.0),
                   ("L", "ptar_m2"): (50.0, 20000.0), ("L", "infra_max_pct"): (0.0, 5.0), ("L", "lote_area_max_factor"): (1.0, 10.0), ("L", "talud"): (0.25, 5.0),
                   ("P", "manning"): (0.008, 0.05), ("P", "cvd"): (1.0, 2.0), ("P", "cvh"): (1.0, 3.0), ("P", "bombeo"): (0.5, 5.0), ("P", "talud"): (0.25, 5.0),
                   ("P", "geocelda_factor"): (1.0, 3.0), ("P", "carga_trafo"): (0.3, 1.0), ("P", "fp"): (0.5, 1.0), ("P", "colchon"): (0.3, 3.0)}


def _om_campo(c):
    """Valor por omision de un campo, tomado de los programas."""
    if c["om"] is not None:
        return c["om"]
    if c["ruta"] == "geocelda_lleva":
        return omision_planos().get("geocelda") in ("base", "subbase")
    if c["ruta"] == "geocelda_capa":
        return omision_planos().get("geocelda") or "base"
    if c["ruta"].startswith("esal."):
        return float(omision_planos()["esal"][int(c["ruta"][-1])])
    d = omision_lotificacion() if c["dest"] == "L" else omision_planos()
    for p in c["ruta"].split("."):
        d = d[p]
    return d


def _opciones(c):
    if c["op"]:
        return c["op"]
    if c["ruta"] == "zona":
        return list(_motor().ZONAS)
    if c["ruta"].endswith(".jerarquia"):
        return list(_motor().JERARQ)
    if c["ruta"] == "pavimento":
        return list(_planos().PAVIMENTOS)
    return None


def _toml_valor(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return '""'
    if isinstance(v, (int, float)):
        return repr(v) if not isinstance(v, float) or abs(v) < 1e15 else "%.1f" % v
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_valor(x) for x in v) + "]"
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _num(v):
    return ("%g" % v) if isinstance(v, (int, float)) and not isinstance(v, bool) else _toml_valor(v)


def plantilla(valores=None, avanzado=None):
    """Texto del archivo de parametros, comentado. valores: {(seccion, clave): valor}; lo que falte sale con su valor por omision."""
    valores = valores or {}
    o = ["# ============================================================================",
         "# PARAMETROS DEL FRACCIONAMIENTO  (un solo archivo para lotificacion, planos y memorias)",
         "#",
         "# Como se llena: cambie solo lo que esta a la derecha del signo =",
         "#   - los textos van entre comillas:      zona = \"H4-U\"",
         "#   - los numeros van sin comillas:       frente = 6.0",
         "#   - si o no se escribe:                 true  o  false",
         "#   - lo que empieza con # es comentario y el programa no lo lee",
         "# Si se equivoca en un nombre o en un valor, el programa le dice cual y como corregirlo; no calcula nada hasta que este bien.",
         "#",
         "# Uso:   python3 fraccionar.py predio.dxf ESTE_ARCHIVO.toml",
         "# ============================================================================"]
    for sec, titulo in SECCIONES:
        campos = [c for c in CAMPOS if c["sec"] == sec]
        o += ["", "# ---------------------------------------------------------------- " + titulo, "[%s]" % sec]
        for c in campos:
            om = _om_campo(c)
            v = valores.get((sec, c["clave"]), om)
            nota = c["ayuda"]
            ops = _opciones(c)
            if c["ruta"] == "zona":
                Z = _motor().ZONAS
                nota += " Jalisco: " + "; ".join("%s frente %g m y %g m2" % (k, z["frente"], z["sup"]) for k, z in Z.items()) + "."
            elif c["ruta"] == "estado":
                nota += " Disponibles en esta version: %s." % ", ".join(catalogo_estados())
            elif c["ruta"] == "tema":
                nota += " Temas: %s." % ", ".join(TEMAS)
            elif ops:
                nota += " Opciones: %s." % ", ".join(str(x) for x in ops)
            if c["mn"] is not None:
                nota += " De %s a %s." % (_num(c["mn"]), _num(c["mx"]))
            if c["confirmar"]:
                nota += " SUPUESTO: confirmar con %s." % c["confirmar"]
            nota += " Por omision: %s" % _toml_valor(om)
            o.append("# " + nota)
            o.append("%s = %s" % (c["clave"], _toml_valor(v)))
    o += ["", "# ---------------------------------------------------------------- " + AYUDA_AVANZADO]
    for sub in ("lotificacion", "planos"):
        d = (avanzado or {}).get(sub) or {}
        if d:
            o += ["", "[avanzado.%s]" % sub] + ["%s = %s" % (k, _toml_valor(v)) for k, v in d.items()]
    return "\n".join(o) + "\n"


def _parecido(nombre, candidatos):
    m = difflib.get_close_matches(str(nombre), [str(c) for c in candidatos], n=1, cutoff=0.6)
    if not m:
        bajos = {_plano(c): str(c) for c in candidatos}
        m2 = difflib.get_close_matches(_plano(nombre), list(bajos), n=1, cutoff=0.6)
        m = [bajos[m2[0]]] if m2 else []
    return m[0] if m else None


def _desconocido(que, nombre, candidatos, donde):
    s = _parecido(nombre, candidatos)
    if s:
        return "%s: no existe %s \"%s\". Quiso decir \"%s\"? Corrijalo y vuelva a correr." % (donde, que, nombre, s)
    lista = ", ".join(str(c) for c in list(candidatos)[:14]) + (", ..." if len(candidatos) > 14 else "")
    return "%s: no existe %s \"%s\". Los que si existen: %s." % (donde, que, nombre, lista)


def _es_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _tipo_ok(v, om, tipo=None):
    """(bien, descripcion de lo que se esperaba)."""
    if tipo is bool or (tipo is None and isinstance(om, bool)):
        return isinstance(v, bool), "true o false (sin comillas)"
    if tipo is int:
        return _es_num(v) and float(v) == int(v), "un numero entero"
    if tipo is float or (tipo is None and _es_num(om)):
        return _es_num(v), "un numero (sin comillas)"
    if tipo is str or (tipo is None and isinstance(om, str)):
        return isinstance(v, str), "un texto entre comillas"
    if tipo is list or (tipo is None and isinstance(om, (list, tuple))):
        return isinstance(v, (list, tuple)), "una lista entre corchetes [ ]"
    if tipo is None and isinstance(om, dict):
        return isinstance(v, dict), "un grupo de valores"
    return True, ""


def _fuera_de_rango(v, mn, mx):
    return _es_num(v) and ((mn is not None and v < mn) or (mx is not None and v > mx))


def _leer_archivo(ruta):
    """Lee un TOML o un JSON y devuelve (dict, formato). Los errores de sintaxis salen con renglon y columna."""
    if not ruta or not os.path.isfile(ruta):
        raise ErrorEntrada("No se encuentra el archivo de parametros \"%s\" (se busco en %s).\n"
                           "Revise el nombre y la carpeta. Si todavia no tiene uno, crielo con:  python3 fraccionar.py --nuevo" % (ruta, os.path.abspath(ruta or ".")))
    try:
        crudo = open(ruta, "rb").read()
        txt = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        txt = crudo.decode("latin-1")
    except OSError as ex:
        raise ErrorEntrada("No se pudo abrir el archivo de parametros \"%s\": %s. Revise que no este abierto en otro programa y que tenga permiso de lectura." % (ruta, ex.strerror or ex))
    ext = os.path.splitext(ruta)[1].lower()
    es_json = ext == ".json" or (ext != ".toml" and txt.lstrip().startswith("{"))
    if es_json:
        try:
            d = json.loads(txt)
        except json.JSONDecodeError as ex:
            ren = txt.splitlines()[ex.lineno - 1] if ex.lineno - 1 < len(txt.splitlines()) else ""
            raise ErrorEntrada("El archivo de parametros \"%s\" tiene un error de escritura en el renglon %d, columna %d:\n    %s\n    %s^\n"
                               "Lo mas comun: una coma de mas o de menos, o unas comillas sin cerrar. Corrija ese renglon y vuelva a correr."
                               % (ruta, ex.lineno, ex.colno, ren[:150], " " * min(ex.colno - 1, 150)))
        if not isinstance(d, dict):
            raise ErrorEntrada("El archivo de parametros \"%s\" debe empezar con { y terminar con }." % ruta)
        return d, "json"
    try:
        import tomllib
    except ImportError:
        raise ErrorEntrada("Para leer parametros en formato .toml se necesita Python 3.11 o posterior (este es %d.%d).\n"
                           "Actualice Python, o use los archivos .json anteriores." % sys.version_info[:2])
    try:
        return tomllib.loads(txt), "toml"
    except tomllib.TOMLDecodeError as ex:
        m = re.search(r"at line (\d+), column (\d+)", str(ex))
        if m:
            n, col = int(m.group(1)), int(m.group(2))
            ren = txt.splitlines()[n - 1] if n - 1 < len(txt.splitlines()) else ""
            raise ErrorEntrada("El archivo de parametros \"%s\" tiene un error de escritura en el renglon %d, columna %d:\n    %s\n    %s^\n"
                               "Recuerde: los textos van entre comillas (zona = \"H4-U\"), los numeros sin comillas y si/no se escribe true o false.\n"
                               "Corrija ese renglon y vuelva a correr." % (ruta, n, col, ren[:150], " " * min(col - 1, 150)))
        raise ErrorEntrada("El archivo de parametros \"%s\" tiene un error de escritura: %s. Lo mas comun es una clave repetida o unas comillas sin cerrar." % (ruta, ex))


def _validar_internos(d, dest, donde, errs):
    """Revisa un diccionario con nombres internos (JSON anterior o seccion avanzado): nombres, tipos y rangos."""
    om = omision_lotificacion() if dest == "L" else omision_planos()
    validos = set(om) | (set(CLAVES_NORMATIVA) if dest == "L" else set())
    for k, v in d.items():
        if k not in validos:
            errs.append(_desconocido("el parametro", k, sorted(validos), donde))
            continue
        if k in CLAVES_NORMATIVA and k not in om:
            continue
        if isinstance(om[k], dict):
            if not isinstance(v, dict):
                errs.append("%s: \"%s\" debe ser un grupo de valores, por ejemplo %s." % (donde, k, json.dumps(om[k])))
                continue
            for k2, v2 in v.items():
                if k2 not in om[k]:
                    errs.append(_desconocido("el parametro", "%s.%s" % (k, k2), ["%s.%s" % (k, x) for x in om[k]], donde))
                elif v2 is not None:
                    _validar_valor(dest, "%s.%s" % (k, k2), v2, om[k][k2], donde, errs)
            continue
        if v is not None:
            _validar_valor(dest, k, v, om[k], donde, errs)


def _validar_valor(dest, ruta, v, om, donde, errs, campo=None):
    campo = campo or next((c for c in CAMPOS if c["dest"] == dest and c["ruta"] == ruta), None)
    nombre = "\"%s\"" % (campo["clave"] if campo and donde.startswith("[") else ruta)
    ok, esperado = _tipo_ok(v, om, campo["tipo"] if campo else None)
    if not ok:
        errs.append("%s: %s vale %s, pero debe ser %s." % (donde, nombre, json.dumps(v, ensure_ascii=False), esperado))
        return
    ops = _opciones(campo) if campo else None
    if ruta == "zona" and ops:
        return  # la zona se revisa aparte, porque depende del estado
    if ops and v not in ops:
        s = _parecido(v, ops)
        errs.append("%s: %s vale %s, que no es una opcion.%s Opciones: %s." % (donde, nombre, json.dumps(v, ensure_ascii=False), " Quiso decir \"%s\"?" % s if s else "",
                                                                             ", ".join(str(x) for x in ops)))
        return
    mn, mx = (campo["mn"], campo["mx"]) if campo and campo["mn"] is not None else RANGOS_INTERNOS.get((dest, ruta), (None, None))
    if _fuera_de_rango(v, mn, mx):
        errs.append("%s: %s vale %s y debe estar entre %s y %s. %s" % (donde, nombre, _num(v), _num(mn), _num(mx), campo["ayuda"] if campo else ""))
    elif _es_num(v) and _es_num(om) and mn is None and v < 0 <= om:
        errs.append("%s: %s vale %s; no puede ser negativo." % (donde, nombre, _num(v)))


def _titulo_errores(errs):
    return "Los parametros tienen %s. No se calculo nada." % ("1 dato por corregir" if len(errs) == 1 else "%d datos por corregir" % len(errs))


def _poner(d, ruta, v):
    p = ruta.split(".")
    for k in p[:-1]:
        d = d.setdefault(k, {})
    d[p[-1]] = v


def _sacar(d, ruta, om=None):
    for k in ruta.split("."):
        if not isinstance(d, dict) or k not in d:
            return om
        d = d[k]
    return d


def interpretar(datos, formato, ruta="parametros", datos_planos=None, ruta_planos=None):
    """Convierte lo leido en los dos juegos de parametros que usan los programas.
    Devuelve dict(L=lotificacion, P=planos, info=..., avisos=[...]); si algo esta mal lanza ErrorEntrada con TODOS los problemas juntos."""
    errs, avisos = [], []
    L, P, info = {}, {}, dict(estado="Jalisco", tipo_fraccionamiento="", tema="", formato=formato)
    arch = os.path.basename(ruta)
    if formato == "toml":
        secs = [s for s, _ in SECCIONES]
        raiz_validas = sorted({s.split(".")[0] for s in secs} | {"avanzado"})
        planos_ = {}

        def recorrer(sec, d):
            campos = {c["clave"]: c for c in CAMPOS if c["sec"] == sec}
            subs = {s[len(sec) + 1:] for s in secs if s.startswith(sec + ".")}
            for k, v in d.items():
                donde = "[%s] en %s" % (sec, arch)
                if k in subs:
                    if isinstance(v, dict):
                        recorrer(sec + "." + k, v)
                    else:
                        errs.append("%s: \"%s\" es una seccion; se escribe [%s.%s] en su propio renglon." % (donde, k, sec, k))
                    continue
                if k not in campos:
                    otra = next((c for c in CAMPOS if c["clave"] == k), None)
                    if otra and not _parecido(k, [x for x in campos if x != k]):
                        errs.append("%s: \"%s\" no va en esta seccion; va en [%s]." % (donde, k, otra["sec"]))
                    else:
                        errs.append(_desconocido("el parametro", k, list(campos) + sorted(subs), donde))
                    continue
                c = campos[k]
                if isinstance(v, str) and v == "" and c["ruta"].startswith("capa_"):
                    continue
                _validar_valor(c["dest"], c["ruta"], v, _om_campo(c), donde, errs, campo=c)
                if c["dest"] == "L":
                    _poner(L, c["ruta"], v)
                elif c["dest"] == "P":
                    planos_[c["ruta"]] = v
                else:
                    info[c["ruta"]] = v

        for k, v in datos.items():
            if k == "avanzado":
                if not isinstance(v, dict):
                    errs.append("[avanzado] en %s: se escribe [avanzado.lotificacion] o [avanzado.planos]." % arch)
                    continue
                for sub, d in v.items():
                    if sub not in ("lotificacion", "planos") or not isinstance(d, dict):
                        errs.append("[avanzado] en %s: solo existen [avanzado.lotificacion] y [avanzado.planos]; se encontro \"%s\"." % (arch, sub))
                        continue
                    _validar_internos(d, "L" if sub == "lotificacion" else "P", "[avanzado.%s] en %s" % (sub, arch), errs)
                    if sub == "lotificacion":
                        for k2, v2 in d.items():
                            L[k2] = _motor().T.merge(L.get(k2, {}), v2) if isinstance(v2, dict) and isinstance(L.get(k2), dict) else v2
                    else:
                        planos_.update(d)
            elif k in raiz_validas and isinstance(v, dict):
                recorrer(k, v)
            elif k in raiz_validas:
                errs.append("%s: \"%s\" es el nombre de una seccion; se escribe [%s] en su propio renglon y debajo sus valores." % (arch, k, k))
            else:
                en = next((c for c in CAMPOS if c["clave"] == k), None)
                if en and not isinstance(v, dict):
                    errs.append("%s: \"%s\" esta escrito antes de la primera seccion; va debajo de [%s]." % (arch, k, en["sec"]))
                else:
                    errs.append(_desconocido("la seccion", k, raiz_validas, arch))
        P.update(planos_)
        if "esal.0" in info or "esal.1" in info:
            e0 = list(omision_planos()["esal"])
            P["esal"] = [float(info.pop("esal.0", e0[0])), float(info.pop("esal.1", e0[1]))]
        if "geocelda_lleva" in info or "geocelda_capa" in info:
            lleva = info.pop("geocelda_lleva", True)
            capa = info.pop("geocelda_capa", omision_planos().get("geocelda") or "base")
            P["geocelda"] = capa if lleva else None
        for k in CLAVES_NORMATIVA:
            if isinstance(info.get(k), str) and info[k].strip() and motor_aplica_estado() and not es_jalisco(info.get("estado")):
                L[k] = info[k].strip()
        if motor_aplica_estado() and not es_jalisco(info.get("estado")):  # la densidad de algunas leyes viene en habitantes: el motor la convierte con este dato
            L["habitantes_por_vivienda"] = float(P.get("hab_viv", omision_planos()["hab_viv"]))
    else:
        dl, dp = dict(datos), dict(datos_planos or {})
        oml, omp = omision_lotificacion(), omision_planos()
        if datos_planos is None:  # un solo JSON con todo: cada nombre va al programa que lo conoce
            dp = {k: v for k, v in dl.items() if k in omp}
            dl = {k: v for k, v in dl.items() if k in oml or k in CLAVES_NORMATIVA or k not in omp}
        _validar_internos(dl, "L", arch, errs)
        if dp:
            _validar_internos(dp, "P", os.path.basename(ruta_planos or ruta), errs)
        L, P = dl, dp
        for k in CLAVES_NORMATIVA:
            if isinstance(dl.get(k), str):
                info[k] = dl[k]
            if k in L and not motor_aplica_estado():
                L.pop(k)

    # --- nombres de calles
    tema = str(info.get("tema") or "").strip()
    if not isinstance(P.get("nombres", []), list) or any(not isinstance(x, str) for x in P.get("nombres") or []):
        P.pop("nombres", None)
    elif not P.get("nombres"):
        P.pop("nombres", None)
        if tema:
            t = nombres_por_tema(tema)
            if t is None:
                errs.append(_desconocido("el tema de nombres", tema, list(TEMAS), "[calles] en %s" % arch) + " O escriba su propia lista en \"nombres\".")
            else:
                P["nombres"] = t[1]
                if not P.get("nombre_avenida"):
                    P["nombre_avenida"] = t[0]
    if not P.get("nombre_avenida"):
        P.pop("nombre_avenida", None)
    if not P.get("nombres"):
        avisos.append("Las calles no tienen nombre: los planos saldran con \"CALLE 1, CALLE 2...\". Elija un tema o escriba los nombres en la seccion [calles].")

    # --- estado, zona y lote minimo
    estado = info.get("estado") or "Jalisco"
    estados = catalogo_estados()
    if _plano(estado) not in [_plano(e) for e in estados]:
        if motor_aplica_estado():
            errs.append(_desconocido("el estado", estado, estados, "[normativa] en %s" % arch))
        else:
            avisos.append("Estado \"%s\": esta version del programa solo trae los criterios de Jalisco (Reglamento Estatal de Zonificacion). "
                          "Se calculo con ellos; revise frentes, superficies y cesion contra la ley de %s." % (estado, estado))
    if not es_jalisco(estado) and motor_aplica_estado() and _plano(estado) in [_plano(e) for e in estados]:
        tps = catalogo_tipos(estado)
        tp = info.get("tipo_fraccionamiento") or ""
        if tp and tps and _plano(tp) not in [_plano(t) for t in tps]:
            errs.append(_desconocido("el tipo de fraccionamiento", tp, tps, "[normativa] en %s" % arch))
        fmin, smin = minimos_del_estado(estado, tp)
        fr, fo = _sacar(L, "lote.frente", omision_lotificacion()["lote"]["frente"]), _sacar(L, "lote.fondo", omision_lotificacion()["lote"]["fondo"])
        if _es_num(fr) and _es_num(fo) and fr > 0 and fo > 0:
            if _es_num(fmin) and fr < fmin - 1e-9:
                errs.append("%s: el lote tipo tiene %.2f m de frente y la norma de %s pide %.2f m como minimo para ese tipo de fraccionamiento." % (arch, fr, estado, fmin))
            elif _es_num(smin) and fr * fo < smin - 1e-6:
                errs.append("%s: el lote tipo de %.2f x %.2f m tiene %.2f m2 y la norma de %s pide %.2f m2 como minimo para ese tipo de fraccionamiento." % (arch, fr, fo, fr * fo, estado, smin))
        cj = omision_lotificacion()["cesion_pct"]
        if _es_num(L.get("cesion_pct")) and abs(L["cesion_pct"] - cj) < 1e-9:
            del L["cesion_pct"]  # ese porcentaje es el criterio de Jalisco: en otro estado manda su norma
            avisos.append("Cesion: el %g %% de la plantilla es el criterio de Jalisco; para %s se aplica el porcentaje y la base de calculo de su norma. "
                          "Si quiere fijar otro porcentaje, escribalo distinto de %g en [areas] cesion_pct." % (cj, estado, cj))
        elif _es_num(L.get("cesion_pct")):
            avisos.append("Cesion de %.2f %% capturada a mano: se respeta en lugar de la que marca la norma de %s." % (L["cesion_pct"], estado))
        avisos.append("Criterios de %s: se aplican los datos capturados en normas/ con su articulo y liga; los que la fuente no trae quedan con los valores por omision y salen "
                      "en las observaciones. Confirme la norma estatal y la municipal antes de un tramite." % estado)
    Z = _motor().ZONAS
    zona = L.get("zona", omision_lotificacion()["zona"])
    revisa_zona = es_jalisco(estado) or not motor_aplica_estado()
    if isinstance(zona, str) and revisa_zona:
        if zona not in Z:
            s = _parecido(zona, list(Z))
            errs.append("%s: la zona \"%s\" no existe.%s Zonas disponibles: %s." % (arch, zona, " Quiso decir \"%s\"?" % s if s else "", ", ".join(Z)))
        else:
            fr, fo = _sacar(L, "lote.frente", omision_lotificacion()["lote"]["frente"]), _sacar(L, "lote.fondo", omision_lotificacion()["lote"]["fondo"])
            if _es_num(fr) and _es_num(fo) and fr > 0 and fo > 0:
                z = Z[zona]
                if fr < z["frente"] - 1e-9:
                    caben = ["%s (frente desde %g m)" % (k, x["frente"]) for k, x in Z.items() if x["frente"] <= fr + 1e-9]
                    errs.append("%s: el lote tipo tiene %.2f m de frente y la zona %s pide %.2f m como minimo.\n"
                                "Suba el frente a %.2f m o mas%s." % (arch, fr, zona, z["frente"], z["frente"],
                                                                     ", o cambie a una zona que admita ese frente: " + ", ".join(caben) if caben else
                                                                     "; ninguna zona del catalogo admite un frente de %.2f m" % fr))
                elif fr * fo < z["sup"] - 1e-6:
                    errs.append("%s: el lote tipo de %.2f x %.2f m tiene %.2f m2 y la zona %s pide %.2f m2 como minimo.\n"
                                "Con ese frente, el fondo debe ser de %.2f m o mas." % (arch, fr, fo, fr * fo, zona, z["sup"], math.ceil(z["sup"] / fr * 100 - 1e-6) / 100))
    nombre = L.get("proyecto", omision_lotificacion()["proyecto"])
    if not isinstance(nombre, str) or not nombre.strip():
        errs.append("%s: falta el nombre del proyecto." % arch)
    elif re.search(r'[\\/:*?"<>|]', nombre):
        errs.append("%s: el nombre del proyecto \"%s\" lleva un caracter que no se puede usar en nombres de archivo (\\ / : * ? \" < > |). Quitelo." % (arch, nombre))
    com = L.get("comercial_pct")
    if _es_num(com) and com > 6:
        avisos.append("Comercial de %.1f %%: lo usual es de 2 a 6 %%. Se respeta lo capturado." % com)
    ces = L.get("cesion_pct")
    if _es_num(ces) and abs(ces - omision_lotificacion()["cesion_pct"]) > 1e-9 and es_jalisco(estado):
        avisos.append("Cesion de %.2f %%: el criterio de Jalisco con que trabaja el programa es %.2f %%. Se respeta lo capturado." % (ces, omision_lotificacion()["cesion_pct"]))
    if errs:
        raise ErrorEntrada(errs, _titulo_errores(errs))
    info["estado"], info["tema"] = estado, tema
    return dict(L=L, P=P, info=info, avisos=avisos)


def cargar_parametros(ruta, ruta_planos=None):
    """Lee y valida el archivo de parametros (TOML unico, o los JSON anteriores: uno con todo, o el de lotificacion mas el de planos)."""
    datos, formato = _leer_archivo(ruta)
    dp = None
    if ruta_planos:
        dp, f2 = _leer_archivo(ruta_planos)
        if formato != "json" or f2 != "json":
            raise ErrorEntrada("El archivo de parametros de planos aparte (%s) solo se usa con los JSON anteriores. Con el archivo .toml todo va en uno solo." % ruta_planos)
    return interpretar(datos, formato, ruta, dp, ruta_planos)


def supuestos_por_confirmar(par):
    """Valores de calculo que siguen en su valor por omision y deben salir de una factibilidad o de un estudio."""
    P, om, o = par["P"], omision_planos(), []
    for c in CAMPOS:
        if not c["confirmar"]:
            continue
        if c["ruta"].startswith("esal."):
            i = int(c["ruta"][-1])
            v, d = (P.get("esal") or om["esal"])[i], om["esal"][i]
        else:
            v, d = P.get(c["ruta"], om[c["ruta"]]), om[c["ruta"]]
        if v == d:
            o.append("%s = %s (valor por omision): confirmar con %s." % (c["ayuda"].rstrip("."), _num(v), c["confirmar"]))
    pav = P.get("pavimento", om["pavimento"])
    if pav in ("empedrado", "adoquin", "hibrido"):
        o.append("Pavimento de %s: su coeficiente estructural no esta tabulado en AASHTO 93; es un supuesto que confirma mecanica de suelos." % pav)
    if all(abs(float(f) - 1.0) < 1e-9 for _n, f in om.get("coinc", [])) and "coinc" not in P:
        o.append("Demanda electrica sin factor de coincidencia (1.00): capturar la tabla de la factibilidad de CFE.")
    return o


def tabla_parametros():
    """Texto con todos los nombres internos y su valor por omision (para la seccion avanzado)."""
    o = ["PARAMETROS DE LOTIFICACION  ->  seccion [avanzado.lotificacion]"]
    for k, v in sorted(omision_lotificacion().items()):
        o.append("  %-28s %s" % (k, json.dumps(v, ensure_ascii=False)))
    o += ["", "PARAMETROS DE PLANOS Y MEMORIAS  ->  seccion [avanzado.planos]"]
    for k, v in sorted(omision_planos().items()):
        o.append("  %-28s %s" % (k, json.dumps(v, ensure_ascii=False)))
    return "\n".join(o)


# ------------------------------------------------------------------ carpeta de salida
def revisar_carpeta(ruta):
    """Crea la carpeta de salida y comprueba que se puede escribir en ella."""
    try:
        os.makedirs(ruta, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".prueba_", dir=ruta)
        os.close(fd)
        os.remove(tmp)
    except OSError as ex:
        raise ErrorEntrada("No se puede escribir en la carpeta de salida \"%s\" (%s).\n"
                           "Elija otra carpeta con --salida, por ejemplo una dentro de Documentos, o revise los permisos de esa." % (os.path.abspath(ruta), ex.strerror or ex))
    return ruta


# ------------------------------------------------------------------ revision previa del DXF
UNIDADES_DXF = {0: "sin unidad declarada", 1: "pulgadas", 2: "pies", 4: "milimetros", 5: "centimetros", 6: "metros", 7: "kilometros"}
PAT_POLIGONO = "POLIG|LINDER|LIMITE|PREDIO|TERRENO|BOUND"


def _ha(a):
    return "%s m2 (%s ha)" % (format(round(a, 2), ",.2f"), format(a / 1e4, ",.2f"))


def minutos_lotificacion(area_m2):
    """Estimado grueso de los minutos de lotificacion, calibrado con el predio de ejemplo (9.4 ha, unos 3.5 minutos en 2 nucleos)."""
    return max(1.0, 3.5 * (max(area_m2, 1.0) / 93764.0) ** 0.8)


def revisar_dxf(ruta, L=None):
    """Revisa el DXF con la MISMA lectura que usa la lotificacion y lo explica en lenguaje llano.
    Devuelve dict(errores, avisos, hallazgos, datos). errores = impide calcular; avisos = se puede calcular, pero conviene saberlo."""
    R = dict(errores=[], avisos=[], hallazgos=[], datos={}, archivo=ruta)
    E, A, H, D = R["errores"], R["avisos"], R["hallazgos"], R["datos"]
    if not ruta or not os.path.isfile(ruta):
        E.append("No se encuentra el archivo \"%s\" (se busco en %s). Revise el nombre y la carpeta." % (ruta, os.path.abspath(ruta or ".")))
        return R
    ext = os.path.splitext(ruta)[1].lower()
    if ext == ".dwg":
        E.append("\"%s\" es un DWG. El programa lee DXF: abralo en AutoCAD o similar y use Guardar como > DXF (version 2010 o 2013)." % ruta)
        return R
    import ezdxf
    try:
        doc = ezdxf.readfile(ruta)
    except Exception as ex:
        motivo = "el archivo no tiene formato DXF" if "not a DXF" in str(ex) else str(ex).splitlines()[0][:160]
        E.append("\"%s\" no se pudo leer como DXF (%s).\nVuelva a guardarlo desde AutoCAD con Guardar como > DXF (version 2010 o 2013); "
                 "si le cambio la extension a mano a otro tipo de archivo, eso no lo convierte." % (ruta, motivo))
        return R
    M = _motor()
    T = M.T
    P = T.merge(M.DEF, {k: v for k, v in (L or {}).items() if k in M.DEF})
    capas, abiertas = {}, []
    for e in doc.modelspace():
        capas.setdefault(e.dxf.layer, {}).setdefault(e.dxftype(), 0)
        capas[e.dxf.layer][e.dxftype()] += 1
    D["capas"] = {k: dict(v) for k, v in capas.items()}
    uni = doc.header.get("$INSUNITS", 0)
    D["unidad_declarada"] = UNIDADES_DXF.get(uni, "codigo %s" % uni)
    buf = io.StringIO()
    falla = None
    try:
        with contextlib.redirect_stderr(buf):
            site, curvas, acc, ent, lim = T.leer_dxf(ruta, P)
    except SystemExit as ex:
        falla = str(ex)
    except Exception as ex:
        E.append("El DXF se abrio, pero su contenido no se pudo interpretar (%s: %s). Guardelo de nuevo como DXF 2010 con solo el lindero, las curvas y las marcas de acceso."
                 % (type(ex).__name__, str(ex)[:120]))
        return R
    lista_capas = ", ".join("%s (%s)" % (k, ", ".join("%d %s" % (n, t) for t, n in sorted(v.items()))) for k, v in sorted(capas.items())[:12])
    if falla:
        # por que no hubo poligono: se busca la polilinea abierta que parece ser el lindero
        from ezdxf import path as ezpath
        for e in doc.modelspace():
            if e.dxftype() not in ("LWPOLYLINE", "POLYLINE", "SPLINE"):
                continue
            try:
                pts = [(v.x, v.y, v.z) for v in ezpath.make_path(e).flattening(0.2)]
            except Exception:
                continue
            if len(pts) >= 3 and abs(sum(q[2] for q in pts)) < 1e-9:
                largo = sum(math.dist(pts[i][:2], pts[i + 1][:2]) for i in range(len(pts) - 1))
                abiertas.append((bool(re.search(P["capa_poligono"].upper() if P["capa_poligono"] else PAT_POLIGONO, e.dxf.layer.upper())), largo,
                                 math.dist(pts[0][:2], pts[-1][:2]), e.dxf.layer))
        if not capas:
            E.append("El DXF esta vacio: no tiene ningun dibujo en el espacio modelo. Revise que el lindero y las curvas no esten en una presentacion (layout).")
        elif "ninguna polilinea cerrada" in falla and abiertas:
            en_capa, largo, hueco, capa = max(abiertas)
            E.append("No se encontro el poligono del predio: en la capa %s hay una polilinea de %s m de largo que esta ABIERTA (entre su primer y su ultimo punto faltan %s m).\n"
                     "En AutoCAD: seleccionela, orden EDITPOL (PEDIT) > Cerrar, guarde el DXF y vuelva a correr."
                     % (capa, format(largo, ",.1f"), format(hueco, ",.2f")))
        elif "ninguna polilinea cerrada" in falla:
            E.append("No se encontro el poligono del predio: el DXF no tiene ninguna polilinea cerrada.\n"
                     "Dibuje el lindero como UNA polilinea cerrada (no lineas sueltas) en una capa llamada POLIGONO. Capas que trae el archivo: %s." % lista_capas)
        elif "no se encontro el poligono" in falla:
            E.append("No se encontro el poligono del predio: las polilineas cerradas del DXF tienen elevacion o estan en capas de curvas de nivel, y por eso no se toman como lindero.\n"
                     "Ponga el lindero en una capa llamada POLIGONO con elevacion 0, o escriba el nombre de su capa en [dxf] capa_poligono. Capas que trae el archivo: %s." % lista_capas)
        else:
            E.append("El DXF no se pudo usar: %s" % falla.replace("ERROR: ", ""))
        return R
    area = site.area
    minx, miny, maxx, maxy = site.bounds
    ancho, alto = maxx - minx, maxy - miny
    D.update(capa_poligono=lim["capa"], area=area, ancho=ancho, alto=alto, perimetro=site.exterior.length)
    por_nombre = bool(re.search(P["capa_poligono"].upper() if P["capa_poligono"] else PAT_POLIGONO, lim["capa"]))
    H.append("Poligono del predio: capa %s, %s, de %s x %s m." % (lim["capa"], _ha(area), format(ancho, ",.1f"), format(alto, ",.1f")))
    # --- unidades
    geo = -180 <= minx and maxx <= 180 and -90 <= miny and maxy <= 90 and area < 1.0
    if geo:
        E.append("El dibujo parece estar en coordenadas geograficas (grados de longitud y latitud): el predio mide %.5f x %.5f unidades.\n"
                 "El programa trabaja en metros. Exporte el levantamiento en coordenadas UTM (metros) y vuelva a guardar el DXF." % (ancho, alto))
    elif area > 5e7:
        if 500 <= area / 1e6 <= 5e7:
            sug = "Si el dibujo esta en milimetros, el predio mediria %s: escale todo el dibujo por 0.001 (orden ESCALA, punto base 0,0) y guarde de nuevo." % _ha(area / 1e6)
        elif 500 <= area / 1e4 <= 5e7:
            sug = "Si el dibujo esta en centimetros, el predio mediria %s: escale todo el dibujo por 0.01 (orden ESCALA, punto base 0,0) y guarde de nuevo." % _ha(area / 1e4)
        else:
            sug = "Revise la escala del dibujo."
        E.append("El predio mide %s, demasiado para un fraccionamiento: el dibujo no esta en metros%s.\n%s"
                 % (_ha(area), " (el archivo declara %s)" % D["unidad_declarada"] if uni in (1, 2, 4, 5, 7) else "", sug))
    elif area < 500.0:
        E.append("El predio mide solo %.2f m2: no cabe un fraccionamiento. Revise las unidades (el dibujo debe estar en metros; si esta en kilometros, escale por 1000) "
                 "y que la capa %s sea la del lindero completo." % (area, lim["capa"]))
    else:
        H.append("Unidades: se toman como metros%s." % (" (el archivo declara %s)" % D["unidad_declarada"] if uni else ""))
        if uni in (1, 2, 4, 5, 7):
            A.append("El archivo declara sus unidades en %s, pero por las medidas parece estar en metros. Confirme que el predio mide %s." % (D["unidad_declarada"], _ha(area)))
        if area > 5e6:
            A.append("El predio mide %s: es muy grande para un solo fraccionamiento; confirme las unidades. El calculo puede tardar mucho." % _ha(area))
    if not por_nombre:
        A.append("El lindero no esta en una capa con nombre de poligono: se tomo la polilinea cerrada sin elevacion mas grande (capa %s). "
                 "Si no es esa, ponga el lindero en una capa POLIGONO o escriba su capa en [dxf] capa_poligono." % lim["capa"])
    if E:
        del H[:]  # con las unidades mal, las medidas del poligono solo confunden
        return R
    try:
        from shapely.geometry import Polygon, LineString, Point
        if not Polygon([q[:2] for q in lim["pts"]]).is_valid:
            A.append("El lindero se cruza consigo mismo; se uso su parte mas grande (%s). Revise los vertices de la capa %s." % (_ha(area), lim["capa"]))
        # --- curvas de nivel
        cur = [e for e in curvas if len(e["pts"]) > 1]
        cotas = [e for e in curvas if len(e["pts"]) == 1]
        D.update(curvas=len(cur), cotas=len(cotas))
        if not curvas:
            sin_z = sum(1 for e in ent if e is not lim and abs(e["z"]) < 1e-9 and e["zvar"] < 1e-9)
            A.append("No hay curvas de nivel ni puntos con cota: el terreno se calculara como si fuera PLANO. Rasantes, terracerias, drenaje y pluvial no seran confiables.%s"
                     % (" Hay %d polilineas con elevacion 0: si son las curvas, les falta la elevacion (propiedad Elevacion de cada polilinea)." % sin_z if sin_z else
                        " Agregue las curvas como polilineas con elevacion, o puntos con cota Z."))
        else:
            zs = sorted([e["z"] for e in cur] + [e["pts"][0][2] for e in cotas])
            cerca = site.buffer(max(60.0, 0.3 * math.sqrt(area)))
            dentro = sum(1 for e in cur if LineString([q[:2] for q in e["pts"]]).intersects(cerca)) + sum(1 for e in cotas if cerca.contains(Point(e["pts"][0][:2])))
            niv = sorted(set(round(z, 3) for z in zs))
            difs = sorted(b - a for a, b in zip(niv, niv[1:]))
            equi = difs[len(difs) // 2] if difs and cur else None
            D.update(z_min=zs[0], z_max=zs[-1], equidistancia=equi, curvas_en_predio=dentro)
            capas_c = sorted({e["capa"] for e in curvas})
            H.append("Topografia: %s%s%s, en capa %s; elevaciones de %.2f a %.2f m (desnivel %.2f m)%s." % (
                "%d curvas de nivel" % len(cur) if cur else "", " y " if cur and cotas else "", "%d puntos con cota" % len(cotas) if cotas else "",
                ", ".join(capas_c[:4]), zs[0], zs[-1], zs[-1] - zs[0], ", a cada %.2f m" % equi if equi else ""))
            if dentro == 0:
                E.append("Las curvas de nivel no tocan el predio: estan lejos del poligono. Revise que el lindero y la topografia esten en las mismas coordenadas.")
            elif dentro < 3 and len(cur) + len(cotas) >= 3:
                A.append("Solo %d curvas o cotas caen en el predio o junto a el: la topografia quedara muy pobre. Revise que las curvas cubran todo el poligono." % dentro)
            if zs[-1] - zs[0] > 0.6 * math.hypot(ancho, alto):
                A.append("El desnivel de las curvas (%.1f m) es muy grande para un predio de %.0f m de largo: revise que las elevaciones esten en metros." % (zs[-1] - zs[0], math.hypot(ancho, alto)))
            if len(cur) + len(cotas) < 3:
                A.append("Hay muy poca topografia (%d curvas o cotas): el relieve se interpolara con poco sustento." % (len(cur) + len(cotas)))
        # --- accesos
        sal = P.get("_salidas") or {}
        D["salidas"] = {int(k): tuple(v) for k, v in sal.items()}
        if sal:
            partes = []
            for n, p in sorted(sal.items()):
                d = site.exterior.distance(Point(p))
                partes.append("SALIDA %d en (%.2f, %.2f)%s" % (n, p[0], p[1], "" if d <= 5.0 else ", a %.1f m del lindero" % d))
                if d > 5.0:
                    A.append("La marca de SALIDA %d esta a %.1f m del lindero; se proyecta al punto mas cercano del lindero. Coloquela sobre el lindero para evitar dudas." % (n, d))
            H.append("Accesos: %s. El ingreso principal es SALIDA %d." % ("; ".join(partes), min(sal)))
            if len(sal) > 1:
                A.append("SALIDA 2: el programa intenta ligarla a la red vial con un tramo corto; si eso cuesta mas lotes que el limite (salida_liga_lotes_max) la deja solo registrada y dibujada, y lo explica en las observaciones.")
        else:
            A.append("No hay accesos marcados: el ingreso se pondra a la mitad del lado mas largo del predio. "
                     "Para fijarlo, dibuje un punto o circulo sobre el lindero en una capa llamada SALIDA 1 (y SALIDA 2 si hay segunda salida).")
        # --- cauces y afectaciones
        restr, afect = P.get("_restr") or [], P.get("_afect") or []
        D.update(cauces=len(restr), afectaciones=len(afect))
        if restr:
            toca = sum(1 for g in restr if g.intersects(site.buffer(P["franja_restriccion"])))
            H.append("Cauces y restricciones: %d trazo(s) en capas ARROYO, CAUCE, RESTRIC, SERVID o FEDERAL%s. Se respeta una franja de %g m." % (
                len(restr), "" if toca == len(restr) else " (%d tocan el predio)" % toca, P["franja_restriccion"]))
        else:
            H.append("Cauces y restricciones: ninguno (se buscan en capas ARROYO, CAUCE, RESTRIC, SERVID o FEDERAL).")
        if afect:
            H.append("Afectaciones viales: %d trazo(s)." % len(afect))
        # --- lo que no se leyo
        m = re.search(r"entidades del DXF que no se leyeron: (.*)\.", buf.getvalue())
        if m:
            D["omitidas"] = m.group(1)
            A.append("Entidades que el programa no usa y se ignoraron: %s. Si ahi venian el lindero o las curvas (por ejemplo como sombreados, regiones o bloques), "
                     "conviertalos a polilineas." % m.group(1))
        otras = len([e for e in ent if e["cerrada"] and e is not lim and abs(e["z"]) < 1e-9 and e["zvar"] < 1e-9])
        if otras:
            A.append("Hay %d polilineas cerradas mas sin elevacion; se tomo como predio la %s. Confirme que el area de %s es la del predio."
                     % (otras, "de la capa %s" % lim["capa"] if por_nombre else "mas grande", _ha(area)))
        mins = minutos_lotificacion(area)
        D["minutos"] = mins
        H.append("Tiempo estimado del calculo completo: de %.0f a %.0f minutos (la lotificacion es lo que mas tarda)." % (max(2, math.floor(mins + 1)), math.ceil(mins * 1.6 + 2)))
    except Exception as ex:  # la revision nunca debe impedir el calculo por una falla propia
        A.append("La revision del DXF no pudo completarse (%s); la lectura basica si funciono." % type(ex).__name__)
    return R


def informe_dxf(R):
    """Texto llano de la revision del DXF."""
    o = ["REVISION DEL DXF: %s" % R["archivo"]]
    if R["hallazgos"]:
        o += ["", "Lo que se encontro:"]
        o += ["  [OK]    " + h for h in R["hallazgos"]]
    if R["avisos"]:
        o += ["", "Avisos (se puede calcular, pero conviene revisarlos):"]
        o += ["  [AVISO] " + a.replace("\n", "\n          ") for a in R["avisos"]]
    if R["errores"]:
        o += ["", "Lo que falta o hay que corregir antes de calcular:"]
        o += ["  [FALTA] " + e.replace("\n", "\n          ") for e in R["errores"]]
    o.append("")
    if R["errores"]:
        o.append("RESULTADO: el DXF todavia NO sirve para calcular. Corrija lo marcado como [FALTA] y vuelva a revisar.")
    elif R["avisos"]:
        o.append("RESULTADO: el DXF sirve para calcular, con %d aviso(s)." % len(R["avisos"]))
    else:
        o.append("RESULTADO: el DXF esta completo y listo para calcular.")
    return "\n".join(o)


def exigir_dxf(ruta, L=None):
    """Revisa el DXF y lanza ErrorEntrada si no sirve. Devuelve la revision (con sus avisos)."""
    R = revisar_dxf(ruta, L)
    if R["errores"]:
        raise ErrorEntrada(R["errores"], "El DXF no sirve todavia para calcular. No se calculo nada.")
    return R


# ------------------------------------------------------------------ arranque seguro de motor.py, planos.py y memorias.py
def _args(argv, con_valor):
    """Lectura tolerante de la linea de comandos: {opcion: valor} y lista de posicionales."""
    op, pos, i = {}, [], 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--") and "=" in a:
            op[a.split("=", 1)[0]] = a.split("=", 1)[1]
        elif a in con_valor and i + 1 < len(argv):
            op[a] = argv[i + 1]
            i += 1
        elif not a.startswith("-"):
            pos.append(a)
        i += 1
    return op, pos


def _revisar_estado(ruta, programa):
    if not os.path.isfile(ruta):
        raise ErrorEntrada("No se encuentra el archivo de estado \"%s\".\nEse archivo lo deja la lotificacion (motor.py) en su carpeta de salida; corra primero la lotificacion "
                           "o, mas sencillo, use un solo comando:  python3 fraccionar.py predio.dxf parametros.toml" % ruta)
    with open(ruta, "rb") as f:
        cab = f.read(2)
    if len(cab) < 2 or cab[0] != 0x80:
        raise ErrorEntrada("\"%s\" no es un archivo de estado de la lotificacion. %s necesita el archivo que termina en _estado.pkl." % (ruta, programa))


def revisar_arranque(programa, argv):
    """Revisa las entradas de un programa antes de que empiece a calcular. Lanza ErrorEntrada con mensajes llanos."""
    if "-h" in argv or "--help" in argv or os.environ.get("FRACCIONAR_REVISADO") == "1":
        return
    op, pos = _args(argv, ("--params", "--out", "--dxf"))
    if not pos:
        return  # argparse explica el uso
    if programa == "motor":
        par = dict(L={})
        if op.get("--params"):
            datos, formato = _leer_archivo(op["--params"])
            if formato != "json":
                raise ErrorEntrada("motor.py lee parametros en JSON. Para usar el archivo .toml corra:  python3 fraccionar.py %s %s" % (pos[0], op["--params"]))
            errs = []
            _validar_internos(datos, "L", os.path.basename(op["--params"]), errs)
            if errs:
                raise ErrorEntrada(errs, _titulo_errores(errs))
            par = interpretar(datos, "json", op["--params"], {})
        R = exigir_dxf(pos[0], par["L"])
        for a in par.get("avisos", []) + R["avisos"]:
            if "calles no tienen nombre" not in a:
                print("  aviso: " + a, file=sys.stderr)
        revisar_carpeta(op.get("--out", "salida"))
    else:
        _revisar_estado(pos[0], programa + ".py")
        if op.get("--params"):
            datos, formato = _leer_archivo(op["--params"])
            if formato != "json":
                raise ErrorEntrada("%s.py lee parametros en JSON. Para usar el archivo .toml corra fraccionar.py." % programa)
            errs = []
            _validar_internos(datos, "P", os.path.basename(op["--params"]), errs)
            if errs:
                raise ErrorEntrada(errs, _titulo_errores(errs))
        if op.get("--dxf") and not os.path.isfile(op["--dxf"]):
            raise ErrorEntrada("No se encuentra el DXF \"%s\" que se pidio como fondo de los planos (--dxf). Revise el nombre y la carpeta." % op["--dxf"])
        revisar_carpeta(op.get("--out", "planos" if programa == "planos" else "memorias"))


def guardar_traza(programa, carpeta=None):
    """Guarda la traza tecnica de una falla interna en un archivo y devuelve su ruta."""
    carpeta = carpeta if carpeta and os.path.isdir(carpeta) else tempfile.gettempdir()
    ruta = os.path.join(carpeta, "%s_falla_%s.log" % (programa, time.strftime("%Y%m%d_%H%M%S")))
    try:
        with open(ruta, "w", encoding="utf-8") as f:
            f.write("Comando: %s\n\n" % " ".join(sys.argv))
            f.write(traceback.format_exc())
    except OSError:
        return None
    return ruta


def mensaje_falla(programa, ex, ruta_traza):
    if isinstance(ex, MemoryError):
        que = "el calculo pidio mas memoria de la que tiene el equipo. Casi siempre es porque el dibujo no esta en metros (predio enorme)"
    elif isinstance(ex, PermissionError):
        que = "no se pudo escribir \"%s\". Si es un Excel, Word o PDF de una corrida anterior, cierrelo y vuelva a correr" % (ex.filename or "un archivo de salida")
    elif isinstance(ex, OSError) and ex.filename:
        que = "no se pudo abrir o escribir \"%s\" (%s)" % (ex.filename, ex.strerror or type(ex).__name__)
    else:
        que = "el programa encontro un caso que no sabe resolver (%s)" % type(ex).__name__
    return ("ERROR en %s: %s.\n  No es un dato suyo mal escrito%s.\n  Que hacer: revise el DXF con  python3 fraccionar.py --revisar predio.dxf  ;"
            " si todo sale bien, reporte la falla adjuntando ese archivo." % (
                programa, que, "; el detalle tecnico quedo en %s" % ruta_traza if ruta_traza else ""))


def correr(main, programa):
    """Envuelve el main de un programa: revisa entradas, y convierte cualquier falla en un mensaje llano con el codigo de salida correcto."""
    consola_segura()
    try:
        revisar_arranque(programa, sys.argv[1:])
        main()
    except ErrorEntrada as ex:
        print("ERROR: " + ex.texto(), file=sys.stderr)
        sys.exit(SALIDA_ENTRADA)
    except KeyboardInterrupt:
        print("\nInterrumpido por el usuario. Lo ya escrito en la carpeta de salida puede estar incompleto.", file=sys.stderr)
        sys.exit(SALIDA_INTERRUMPIDO)
    except SystemExit as ex:
        if isinstance(ex.code, str):  # los programas avisan de un problema de datos con sys.exit("ERROR: ...")
            print(ex.code if ex.code.startswith("ERROR") else "ERROR: " + ex.code, file=sys.stderr)
            sys.exit(SALIDA_ENTRADA)
        raise
    except Exception as ex:
        if os.environ.get("FRACCIONAR_TRAZA") == "1":
            raise
        op, _pos = _args(sys.argv[1:], ("--params", "--out", "--dxf"))
        print(mensaje_falla(programa + ".py", ex, guardar_traza(programa, op.get("--out"))), file=sys.stderr)
        sys.exit(SALIDA_INTERNA)
