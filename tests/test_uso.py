"""Pruebas rapidas de la interaccion con el usuario: archivo unico de parametros, revision previa del DXF, mensajes y codigos de salida.
No corren la lotificacion (eso lo cubre la regresion lenta)."""
import json
import os
import subprocess
import sys

import ezdxf
import pytest

import entradas as EN
import fraccionar as FR


# ------------------------------------------------------------------ utilerias
LINDERO = [(0, 0), (310, -12), (345, 120), (300, 280), (120, 292), (-14, 170)]


def hacer_dxf(ruta, escala=1.0, cerrado=True, curvas=True, capa="POLIGONO", salida=True, mover=(0.0, 0.0), geo=False):
    doc = ezdxf.new("R2010")
    m = doc.modelspace()

    def p(x, y):
        if geo:
            return (-103.4 + x / 102000.0, 20.67 + y / 110700.0)
        return (x * escala + mover[0], y * escala + mover[1])

    m.add_lwpolyline([p(*q) for q in LINDERO], close=cerrado, dxfattribs={"layer": capa})
    if curvas:
        for i in range(8):
            m.add_lwpolyline([p(-40, 40 * i), p(380, 40 * i + 15)], dxfattribs={"layer": "CURVAS", "elevation": (1500 + i) * (escala if not geo else 1)})
    if salida:
        m.add_point(p(155, -6), dxfattribs={"layer": "SALIDA 1"})
    doc.saveas(ruta)
    return str(ruta)


def toml_ejemplo(raiz, cambios=()):
    t = open(os.path.join(raiz, "ejemplos", "parametros.toml"), encoding="utf-8").read()
    for a, b in cambios:
        assert a in t, a
        t = t.replace(a, b)
    return t


def interpretar_toml(txt):
    import tomllib
    return EN.interpretar(tomllib.loads(txt), "toml", "prueba.toml")


def errores_de(txt):
    with pytest.raises(EN.ErrorEntrada) as e:
        interpretar_toml(txt)
    return e.value.problemas


def correr(raiz, *args, entrada=None):
    return subprocess.run([sys.executable] + list(args), capture_output=True, text=True, cwd=raiz, input=entrada, encoding="utf-8")


# ------------------------------------------------------------------ archivo unico de parametros
def test_la_plantilla_de_ejemplos_equivale_a_los_json_anteriores(raiz):
    par = EN.cargar_parametros(os.path.join(raiz, "ejemplos", "parametros.toml"))
    M = EN._motor()
    viejo = json.load(open(os.path.join(raiz, "ejemplos", "parametros_lotificacion.json"), encoding="utf-8"))
    assert M.T.merge(M.DEF, par["L"]) == M.T.merge(M.DEF, viejo)
    assert par["P"]["pavimento"] == "empedrado" and par["P"]["geocelda"] == "base"
    assert par["P"]["nombres"] and not par["P"]["nombres"][0].endswith(" 1")


def test_la_plantilla_sin_cambios_reproduce_los_valores_por_omision():
    par = interpretar_toml(EN.plantilla())
    M, om = EN._motor(), EN.omision_planos()
    assert M.T.merge(M.DEF, par["L"]) == M.DEF
    assert all(om[k] == v for k, v in par["P"].items())


def test_cada_campo_de_la_plantilla_lleva_comentario_y_valor_por_omision():
    ren = EN.plantilla().splitlines()
    for i, r in enumerate(ren):
        if " = " in r and not r.startswith("#"):
            assert ren[i - 1].startswith("# ") and "Por omision:" in ren[i - 1], r


def test_nombre_mal_escrito_sugiere_el_parecido(raiz):
    e = errores_de(toml_ejemplo(raiz, [('zona = "H4-U"', 'zonna = "H4-U"')]))
    assert len(e) == 1 and '"zonna"' in e[0] and 'Quiso decir "zona"' in e[0] and "[normativa]" in e[0]


def test_parametro_en_la_seccion_equivocada_dice_donde_va():
    e = errores_de('[proyecto]\nnombre = "X"\nfrente = 7.0\n')
    assert "[lote]" in e[0]


def test_zona_inexistente(raiz):
    e = errores_de(toml_ejemplo(raiz, [('zona = "H4-U"', 'zona = "H9-X"')]))
    assert "H9-X" in e[0] and "H4-U" in e[0]


def test_lote_menor_que_el_minimo_de_la_zona(raiz):
    e = errores_de(toml_ejemplo(raiz, [("frente = 6.0", "frente = 4.0")]))
    assert "4.00 m de frente" in e[0] and "6.00 m" in e[0]
    e = errores_de(toml_ejemplo(raiz, [("fondo = 20.0", "fondo = 12.0")]))
    assert "72.00 m2" in e[0] and "90.00 m2" in e[0] and "15.00 m" in e[0]


def test_rangos_tipos_y_opciones_se_explican_todos_juntos(raiz):
    e = errores_de(toml_ejemplo(raiz, [('tipo = "empedrado"', 'tipo = "empedrao"'), ("dotacion = 300.0", "dotacion = -5"), ("lleva = true", 'lleva = "si"'),
                                       ('tema = "arboles"', 'tema = "vikingo"')]))
    assert len(e) == 4
    junto = "\n".join(e)
    assert 'Quiso decir "empedrado"' in junto and "entre 50 y 600" in junto and "true o false" in junto and "egipcio" in junto


def test_avanzado_valida_nombres_internos():
    e = errores_de('[proyecto]\nnombre = "X"\n[avanzado.planos]\nmaning = 0.013\n')
    assert 'Quiso decir "manning"' in e[0]
    par = interpretar_toml('[proyecto]\nnombre = "X"\n[calles]\ntema = "griego"\n[avanzado.planos]\nmanning = 0.013\n[avanzado.lotificacion]\nlote_fondo_max = 28.0\n')
    assert par["P"]["manning"] == 0.013 and par["L"]["lote_fondo_max"] == 28.0 and par["P"]["nombre_avenida"] == "AV. ATENEA"


def test_geocelda_y_transito_se_traducen():
    par = interpretar_toml('[geocelda]\nlleva = false\n[pavimento]\nesal_calle = 80000.0\n[calles]\nnombres = ["UNO", "DOS"]\n')
    assert par["P"]["geocelda"] is None and par["P"]["esal"][1] == 80000.0 and par["P"]["nombres"] == ["UNO", "DOS"]


def test_json_anteriores_siguen_sirviendo(raiz, tmp_path):
    ej = os.path.join(raiz, "ejemplos")
    par = EN.cargar_parametros(os.path.join(ej, "parametros_lotificacion.json"), os.path.join(ej, "parametros_planos.json"))
    assert par["L"]["zona"] == "H4-U" and par["P"]["pavimento"] == "empedrado"
    uno = tmp_path / "todo.json"
    uno.write_text(json.dumps({"proyecto": "X", "zona": "H3-U", "lote": {"frente": 8.0, "fondo": 18.0}, "pavimento": "adoquin", "dotacion": 250.0}), encoding="utf-8")
    par = EN.cargar_parametros(str(uno))
    assert par["L"]["zona"] == "H3-U" and par["P"] == {"pavimento": "adoquin", "dotacion": 250.0}
    uno.write_text(json.dumps({"zonna": "H3-U", "lote": {"frnte": 8.0}}), encoding="utf-8")
    with pytest.raises(EN.ErrorEntrada) as e:
        EN.cargar_parametros(str(uno))
    assert len(e.value.problemas) == 2 and "lote.frente" in e.value.problemas[1]


def test_error_de_escritura_dice_renglon_y_columna(tmp_path):
    f = tmp_path / "malo.json"
    f.write_text('{"proyecto": "X",\n "zona": "H4-U",,\n "ptar": true}', encoding="utf-8")
    with pytest.raises(EN.ErrorEntrada) as e:
        EN.cargar_parametros(str(f))
    assert "renglon 2" in e.value.problemas[0] and '"zona": "H4-U",,' in e.value.problemas[0]
    g = tmp_path / "malo.toml"
    g.write_text('[normativa]\nzona = H4-U\n', encoding="utf-8")
    with pytest.raises(EN.ErrorEntrada) as e:
        EN.cargar_parametros(str(g))
    assert "renglon 2" in e.value.problemas[0] and "comillas" in e.value.problemas[0]
    with pytest.raises(EN.ErrorEntrada) as e:
        EN.cargar_parametros(str(tmp_path / "no_hay.toml"))
    assert "--nuevo" in e.value.problemas[0]


def test_estado_distinto_de_jalisco_avisa_si_el_motor_no_lo_aplica():
    par = interpretar_toml('[normativa]\nestado = "Nayarit"\n[calles]\ntema = "aves"\n')
    if not EN.motor_aplica_estado():
        assert any("Nayarit" in a and "Jalisco" in a for a in par["avisos"]) and "estado" not in par["L"]
    assert par["info"]["estado"] == "Nayarit"


def test_supuestos_por_confirmar_solo_los_que_siguen_por_omision():
    todos = EN.supuestos_por_confirmar(interpretar_toml('[calles]\ntema = "aves"\n'))
    menos = EN.supuestos_por_confirmar(interpretar_toml('[calles]\ntema = "aves"\n[ingenierias]\ndotacion = 250.0\n[pavimento]\ncbr = 8.0\ntipo = "asfalto"\n'))
    assert any("Dotacion" in s for s in todos) and not any("Dotacion" in s or "CBR" in s or "Pavimento de" in s for s in menos)
    assert len(menos) == len(todos) - 3


# ------------------------------------------------------------------ revision previa del DXF
def test_revision_del_ejemplo_lo_encuentra_todo(dxf_ejemplo):
    R = EN.revisar_dxf(dxf_ejemplo)
    assert not R["errores"] and not R["avisos"]
    d = R["datos"]
    assert d["capa_poligono"] == "POLIGONO" and d["area"] == pytest.approx(93764.0) and d["curvas"] == 21
    assert d["z_min"] == pytest.approx(1537.0) and d["z_max"] == pytest.approx(1557.0) and list(d["salidas"]) == [1] and d["cauces"] == 0
    txt = EN.informe_dxf(R)
    assert "9.38 ha" in txt and "21 curvas de nivel" in txt and "SALIDA 1" in txt and "listo para calcular" in txt


def test_revision_poligono_abierto(tmp_path):
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "a.dxf", cerrado=False))
    assert len(R["errores"]) == 1 and "ABIERTA" in R["errores"][0] and "capa POLIGONO" in R["errores"][0] and "Cerrar" in R["errores"][0]


def test_revision_sin_curvas_avisa_pero_deja_calcular(tmp_path):
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "a.dxf", curvas=False))
    assert not R["errores"] and any("PLANO" in a for a in R["avisos"])


def test_revision_en_milimetros(tmp_path):
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "a.dxf", escala=1000.0))
    assert len(R["errores"]) == 1 and "milimetros" in R["errores"][0] and "0.001" in R["errores"][0] and not R["hallazgos"]


def test_revision_en_coordenadas_geograficas(tmp_path):
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "a.dxf", geo=True))
    assert len(R["errores"]) == 1 and "geograficas" in R["errores"][0] and "UTM" in R["errores"][0]


def test_revision_capa_con_otro_nombre_y_sin_acceso(tmp_path):
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "a.dxf", capa="0-PERIMETRO", salida=False))
    assert not R["errores"] and R["datos"]["capa_poligono"] == "0-PERIMETRO"
    assert any("capa_poligono" in a for a in R["avisos"]) and any("SALIDA 1" in a for a in R["avisos"])
    R = EN.revisar_dxf(hacer_dxf(tmp_path / "b.dxf", capa="0-PERIMETRO"), {"capa_poligono": "PERIM"})
    assert not any("capa_poligono" in a for a in R["avisos"])


def test_revision_archivos_que_no_sirven(tmp_path):
    assert "No se encuentra" in EN.revisar_dxf(str(tmp_path / "nada.dxf"))["errores"][0]
    f = tmp_path / "texto.dxf"
    f.write_text("esto no es un dxf\n")
    assert "no se pudo leer como DXF" in EN.revisar_dxf(str(f))["errores"][0]
    g = tmp_path / "plano.dwg"
    g.write_bytes(b"AC1027")
    assert "Guardar como" in EN.revisar_dxf(str(g))["errores"][0]
    with pytest.raises(EN.ErrorEntrada):
        EN.exigir_dxf(str(f))


def test_carpeta_de_salida_imposible(tmp_path):
    f = tmp_path / "archivo.txt"
    f.write_text("x")
    with pytest.raises(EN.ErrorEntrada) as e:
        EN.revisar_carpeta(str(f / "sub"))
    assert "--salida" in e.value.problemas[0]


# ------------------------------------------------------------------ mensajes y codigos de salida
def test_fraccionar_rechaza_parametro_mal_escrito_sin_traza(raiz, tmp_path, dxf_ejemplo):
    f = tmp_path / "p.toml"
    f.write_text(toml_ejemplo(raiz, [('zona = "H4-U"', 'zonna = "H4-U"')]), encoding="utf-8")
    r = correr(raiz, "fraccionar.py", dxf_ejemplo, str(f), "--salida", str(tmp_path / "s"))
    assert r.returncode == 1 and "Traceback" not in r.stderr and 'Quiso decir "zona"' in r.stderr
    assert not (tmp_path / "s").exists()  # no se creo nada antes de validar


def test_fraccionar_comando_mal_escrito_sale_con_2(raiz, dxf_ejemplo):
    r = correr(raiz, "fraccionar.py", dxf_ejemplo, "ejemplos/parametros.toml", "--desde", "plano")
    assert r.returncode == 2 and "comando mal escrito" in r.stderr and "Traceback" not in r.stderr


def test_motor_y_planos_ya_no_muestran_trazas(raiz):
    r = correr(raiz, "motor.py", "no_existe.dxf", "--params", "ejemplos/parametros_lotificacion.json")
    assert r.returncode == 1 and "Traceback" not in r.stderr and "No se encuentra" in r.stderr
    r = correr(raiz, "planos.py", "salida/no_hay_estado.pkl")
    assert r.returncode == 1 and "Traceback" not in r.stderr and "fraccionar.py" in r.stderr


def test_revisar_desde_la_linea_de_comandos(raiz, tmp_path, dxf_ejemplo):
    r = correr(raiz, "fraccionar.py", "--revisar", dxf_ejemplo)
    assert r.returncode == 0 and "listo para calcular" in r.stdout
    r = correr(raiz, "fraccionar.py", "--revisar", hacer_dxf(tmp_path / "mm.dxf", escala=1000.0))
    assert r.returncode == 1 and "[FALTA]" in r.stdout and "Traceback" not in r.stderr


def test_retomar_no_abre_un_estado_ajeno_o_alterado(raiz, tmp_path, dxf_ejemplo, capsys):
    par = os.path.join(raiz, "ejemplos", "parametros.toml")
    sal = tmp_path / "s"
    assert FR.main([dxf_ejemplo, par, "--salida", str(sal), "--desde", "planos", "--silencioso"]) == 1
    assert "todavia no hay una lotificacion" in capsys.readouterr().err
    lot = sal / "_trabajo" / "lot"
    lot.mkdir(parents=True)
    (lot / "EJEMPLO_estado.pkl").write_bytes(b"\x80\x04contenido ajeno")
    (sal / "_trabajo" / "huella.json").write_text(json.dumps({"estado": "0" * 64}), encoding="utf-8")
    assert FR.main([dxf_ejemplo, par, "--salida", str(sal), "--desde", "planos", "--silencioso"]) == 1
    assert "por seguridad no se abre" in capsys.readouterr().err
    assert not (sal / "_trabajo" / "planos").exists()


def test_avance_del_motor_se_estima_desde_fuera():
    seg = FR.seguidor_motor(4, 100.0)
    f0, det, _ = seg("tic", "", 1.0)
    assert f0 < 0.05 and "DXF" in det
    seg("err", "  terreno: planicie | pendiente media 3.4 % | P90 4.0 % | desnivel 13.5 m", 2.0)
    f1, det, falta = seg("err", "  ordenado 178 grados f0  393 lotes | hab 56.6 % | com 4.0 % | vial 22.4 %", 20.0)
    assert "variante 1 de ~4" in det and "393 lotes" in det and 0.15 < f1 < 0.35 and 40 < falta < 80
    for t in (40.0, 60.0, 80.0, 100.0):
        f2, det, _ = seg("err", "  ordenado 88 grados f1   332 lotes | hab 52.5 % | com 3.6 %", t)
    assert "variante 5 de ~6" in det and f1 < f2 < 0.95  # si hay mas variantes de las previstas, el total se corrige
    assert seg("out", "{", 101.0)[0] == 0.99


def test_resumen_legible(raiz):
    par = EN.cargar_parametros(os.path.join(raiz, "ejemplos", "parametros.toml"))
    res = dict(bruta=93764.0, lotes=393, habitacional=53108.71, comercial=3754.07, vialidad=20974.8, cesion=15003.61, infra=458.88, casa_club=463.93, residual=0,
               long_vial=1750.92, retornos=11, corte=4005.08, relleno=2047.27, traza="ordenado", observaciones=["Una observacion."],
               pct=dict(habitacional=56.64, comercial=4.0, vialidad=22.37, cesion=16.0, residual=0.0), trazas=[dict(traza="ordenado", lotes=393, habitacional=56.64, vialidad=22.37, puntaje=60.36)])
    ctx = dict(par=par, res=res, planos={}, dxf="predio.dxf", ruta_par="p.toml", avisos=["Un aviso."])
    R = FR.armar_resumen(ctx)
    assert R["revisar"] == []
    txt, htm = FR.resumen_txt(R), FR.resumen_html(R)
    for s in ("393", "16.00 %", "Una observacion.", "Un aviso.", "ANTEPROYECTO", "confirmar con"):
        assert s in txt and s in htm
    res["pct"]["cesion"], res["pct"]["residual"] = 17.2, 1.5
    R = FR.armar_resumen(ctx)
    assert len(R["revisar"]) == 2 and "17.20" in R["revisar"][0]


def test_asistente_escribe_un_archivo_valido(tmp_path, dxf_ejemplo):
    resp = iter(["Prados del Sol", "", "3", "8", "18", "s", "3.5", "n", "egipcio", "adoquin", "n"])
    dicho = []
    destino = str(tmp_path / "prados.toml")
    FR.asistente(dxf=dxf_ejemplo, entrada=lambda _p: next(resp), decir=dicho.append, destino=destino)
    par = EN.cargar_parametros(destino)
    assert par["L"]["proyecto"] == "Prados del Sol" and par["L"]["zona"] == "H3-U" and par["L"]["lote"] == {"frente": 8.0, "fondo": 18.0}
    assert par["L"]["comercial_pct"] == 3.5 and par["P"]["pavimento"] == "adoquin" and par["P"]["geocelda"] is None
    assert par["P"]["nombre_avenida"] == "AV. RAMSES" and "REVISION DEL DXF" in "\n".join(dicho)


def test_asistente_repite_la_pregunta_si_la_respuesta_no_sirve(tmp_path):
    resp = iter(["Mi/Predio", "Los Encinos", "", "", "H7", "4", "5", "6", "20", "s", "4", "s", "1", "1", "s", "1"])
    dicho = []
    destino = str(tmp_path / "e.toml")
    FR.asistente(entrada=lambda _p: next(resp), decir=dicho.append, destino=destino)
    par = EN.cargar_parametros(destino)
    assert par["L"]["proyecto"] == "Los Encinos" and par["L"]["zona"] == "H4-U" and par["L"]["lote"]["frente"] == 6.0 and par["L"]["ptar"] is True
    junto = "\n".join(dicho)
    assert "no puede llevar" in junto and "no es una opcion" in junto and "Debe estar entre 6 y 100" in junto and "SALIDA 1" in junto
