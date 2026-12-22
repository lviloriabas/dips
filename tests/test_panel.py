import re
from datetime import datetime
from io import BytesIO

import openpyxl
import pandas as pd
import pytest
import yaml

from dips_audit.asociacion import asociar
from dips_audit.auditor import Auditor, RAIZ
from dips_audit.cargador import cargar_export
from dips_audit.historial import Historial
from dips_audit.panel import crear_app
from dips_audit.proceso import procesar
from dips_audit.texto import normalizar


@pytest.fixture
def panel(tmp_path, config):
    cfg = {**config, "carpeta_salida": tmp_path}
    app = crear_app(lambda: cfg)
    app.testing = True
    return app.test_client(), cfg


def campo(respuesta, nombre):
    return re.search(f'name="{nombre}" value="([^"]+)"', respuesta.text)[1]


def test_panel_completo(panel, tmp_path):
    cliente, cfg = panel
    ruta = RAIZ / "benchmark" / "dips_auditados.xlsx"
    token = campo(cliente.get("/"), "token")
    with ruta.open("rb") as libro:
        previa = cliente.post("/cargar", data={"token": token, "archivo": (libro, ruta.name)})
    assert "50 DIPs" in previa.text
    datos = dict(token=token, clave=campo(previa, "clave"), local="on", fecha="2026-10-20T10:30")
    respuesta = cliente.post("/auditar", data=datos)
    assert respuesta.status_code == 303
    assert cliente.post("/auditar", data=datos).status_code == 409
    url = respuesta.location
    assert "Resultados" in cliente.get(url).text
    assert "Anterior" in cliente.get(url + "?p=2").text
    db = Historial(tmp_path / "panel")
    r, = db.listar()
    assert sum(r["conteos"].values()) == r["total"] == 50
    n, filas = db.buscar(r["id"])
    assert n == 50 and len(filas) == 30
    f = filas[0]
    assert db.buscar(r["id"], f["RESULTADO"], f["Fault Barcode"].lower())[0] == 1
    assert db.buscar(r["id"], texto="%")[0] == 0
    assert cliente.get(f"{url}/fila/{f['Fila Excel']}").json == db.detalle(r["id"], f["Fila Excel"])
    with cliente.get(url + "/excel") as descarga:
        assert openpyxl.load_workbook(BytesIO(descarga.data)).sheetnames[-2:] == ["Auditoría", "Hallazgos"]
    assert cliente.get("/auditorias/otro/excel").status_code == 404


def test_errores_ingesta(panel):
    cliente, _ = panel
    assert cliente.post("/cargar").status_code == 403
    token = campo(cliente.get("/"), "token")
    for nombre in ("fallo.xlsx", "otro.csv"):
        r = cliente.post("/cargar", data=dict(token=token, archivo=(BytesIO(b"x"), nombre)))
        assert r.status_code == 400
    assert cliente.get("/historial").status_code == 200


def test_mismo_resultado_que_cli(config):
    ruta = RAIZ / "benchmark" / "dips_auditados.xlsx"
    fecha = datetime(2026, 10, 20, 10, 30)
    esperado = Auditor(config, fecha).auditar_archivo(ruta)
    real, _, _ = procesar(cargar_export(ruta), config, local=True, fecha=fecha)
    pd.testing.assert_frame_equal(real.filas, esperado.filas)
    pd.testing.assert_frame_equal(real.hallazgos, esperado.hallazgos)
    assert real.advertencias == esperado.advertencias


def test_referencias_y_reglas_se_actualizan_sin_reiniciar(panel, tmp_path):
    cliente, cfg = panel
    ruta = tmp_path / "referencias.xlsx"
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = "References"
    hoja.append(["TYPE", "AREA", "ATA", "FLEET", "DESCRIPTION", "PARENT ASSY", "REFERENCES", "TA", "RIR"])
    hoja.append(["OTHERS", "", 31, "", "FDR REPORT", "", "", "30 DAYS", ""])
    libro.save(ruta)
    cfg["referencias"] = ruta
    nombre = "ZEBRA QUARTZ SENSOR"
    url = "/referencias?tipo=OTHERS&q=ZEBRA"
    assert nombre not in cliente.get(url).text
    hoja.append(["OTHERS", "", 31, "", nombre, "", "AMM 31-21-00-100-801", "12 DAYS", ""])
    libro.save(ruta)
    assert nombre in cliente.get(url).text
    entrada = asociar(nombre, Auditor(cfg).catalogo).entrada
    assert entrada.automatica and entrada.referencias[0].ta == "12 DAYS"
    cfg["catalogo"] = tmp_path / "catalogo.yaml"
    cfg["catalogo"].write_text(yaml.safe_dump([
        dict(id="SENSOR", referencias=[nombre], requiere=[["QUARTZ", "ZQMOD"]])
    ]), encoding="utf-8")
    assert asociar("ZQMOD", Auditor(cfg).catalogo).entrada.id == "SENSOR"
    assert nombre in cliente.get("/referencias?tipo=OTHERS&q=ZQMOD").text
    hoja["H3"] = "45 DAYS"
    libro.save(ruta)
    assert "45 DAYS" in cliente.get(url).text
    hoja.delete_rows(3)
    libro.save(ruta)
    assert nombre not in cliente.get(url).text
    assert asociar(nombre, Auditor(cfg).catalogo).entrada is None
    assert asociar("ZQMOD", Auditor(cfg).catalogo).entrada is None

    reglas = yaml.safe_load(cfg["discrepancias"].read_text(encoding="utf-8"))
    tipo = next(t for t in reglas["tipos"].values() if "intervalo_excedido" in t["reglas"])
    tipo["reglas"]["intervalo_excedido"] = {"activa": False, "severidad": "REVISAR"}
    cfg["discrepancias"] = tmp_path / "reglas.yaml"
    cfg["discrepancias"].write_text(yaml.safe_dump(reglas), encoding="utf-8")
    assert "Inactiva" in cliente.get("/reglas").text.split("intervalo_excedido")[1].split("</tr>")[0]
    assert not Auditor(cfg).discrepancias.activa("intervalo_excedido")


def test_alias_por_palabras():
    assert normalizar("O2 / MEDICAL KID / TYRE TYRES / ELT2") == "OXYGEN MEDICAL KIT TIRE TIRE ELT 2"
    assert normalizar("FIRE EXT LIFE JACKET O2A") == "FIRE EXTINGUISHER LIFEVEST O2A"
