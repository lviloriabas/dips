from datetime import datetime

from openpyxl import Workbook, load_workbook
import pytest

from dips_audit.filtrar import filtrar, main, pendiente, ruta_salida

ENCABEZADO = ["Fault Barcode", "Fault Status", "DIP Open Audit User", "DIP Closed Audit User"]


def test_pendiente():
    assert pendiente("ACTV", " ", " ")
    assert pendiente("ACTV (Active)", None, "X")
    assert not pendiente("ACTV", "KCAMPOS", " ")
    assert pendiente("COMPLETE", "KCAMPOS", " ")
    assert not pendiente("COMPLETE", " ", "KCAMPOS")
    assert not pendiente("CANCEL", " ", " ")


@pytest.mark.parametrize("estado", [
    "IN WORK", " in  work (In Work) ", "PAUSE", " pause (Paused) ",
    "ACTV (Active)", "ACTIVE", "OPEN",
])
def test_estados_abiertos_pendientes_de_apertura(estado):
    assert pendiente(estado, None, "KCAMPOS")
    assert not pendiente(estado, "KCAMPOS", None)


def test_filtrar(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "DIPs Audit (55)"
    ws.append(ENCABEZADO)
    ws.append(["A1", "ACTV", " ", " "])
    ws.append(["A2", "ACTV", "KCAMPOS", " "])
    ws.append(["C1", "COMPLETE", "KCAMPOS", "KCAMPOS"])
    ws.append(["C2", "COMPLETE", "KCAMPOS", " "])
    ws.append(["P1", "PAUSE", " ", " "])
    ws.append(["P2", "PAUSE", "KCAMPOS", " "])
    ws.append(["W1", "IN WORK (In Work)", " ", "KCAMPOS"])
    ws.append(["W2", "IN WORK", "KCAMPOS", " "])
    ws.append(["X1", "CANCEL", " ", " "])
    ws.auto_filter.ref = "A1:D10"
    otra = wb.create_sheet("Notas")
    otra.append(["sin columnas"])
    entrada = tmp_path / "DIPs Audit (25SEP2026).xlsx"
    wb.save(entrada)

    salida, resumen = filtrar(entrada)

    assert salida == ruta_salida(entrada) == tmp_path / "filtered" / "DIPs Audit (25SEP2026) FILTERED.xlsx"
    assert not (tmp_path / salida.name).exists()
    original = load_workbook(entrada)
    assert original["DIPs Audit (55)"].max_row == 10
    original.close()
    assert resumen == {"DIPs Audit (55)": (4, 9)}
    ws = load_workbook(salida)["DIPs Audit (55)"]
    assert [r[0] for r in ws.iter_rows(min_row=2, values_only=True)] == ["A1", "C2", "P1", "W1"]
    assert ws.auto_filter.ref == "A1:D5"


def test_filtrar_reutiliza_carpeta_y_actualiza_copia(tmp_path):
    entrada = tmp_path / "reporte.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(ENCABEZADO)
    ws.append(["A1", "ACTV", None, None])
    wb.save(entrada)
    salida, _ = filtrar(entrada)
    otro = salida.parent / "otro.txt"
    otro.write_text("conservar", encoding="utf-8")
    ws.append(["C1", "COMPLETE", None, None])
    wb.save(entrada)

    repetida, resumen = filtrar(entrada)

    assert repetida == salida
    assert resumen == {"Sheet": (2, 2)}
    assert otro.read_text(encoding="utf-8") == "conservar"
    copia = load_workbook(salida)
    assert copia.active.max_row == 3
    copia.close()


def test_filtrar_complete_sin_marcas_del_export(tmp_path):
    entrada = tmp_path / "DIPs Audit.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "ACTV"
    encabezado = [*ENCABEZADO, "DIP Open - RT Audit Completed", "DIP Closed - RT Audit Completed"]
    ws.append(encabezado)
    ws.append(["A1", "ACTV"])
    ws = wb.create_sheet("COMPLETE")
    ws.append(encabezado)
    marca = datetime(2026, 10, 22, 15, 30)
    ws.append(["C1", "COMPLETE", None, None, marca, None])
    ws.append(["C2", "COMPLETE", None, None, None, marca])
    ws.append(["C3", "COMPLETE", None, None, marca, marca])
    ws.append(["C4", "complete (Complete)", "AUDITOR", "AUDITOR", " ", None])
    ws.auto_filter.ref = "A1:F5"
    ws.auto_filter.add_filter_column(1, ["ACTV"])
    ws.row_dimensions[2].hidden = True
    ws.row_dimensions[5].hidden = True
    wb.save(entrada)

    assert main([str(entrada), "--complete-sin-auditoria"]) == 0

    salida = tmp_path / "salida" / "DIPs Audit COMPLETE SIN AUDITORIA.xlsx"
    copia = load_workbook(salida)
    assert copia["ACTV"].max_row == 1
    assert copia.active.title == "COMPLETE"
    assert [r[0] for r in copia.active.iter_rows(min_row=2, values_only=True)] == ["C4"]
    assert copia.active.auto_filter.ref == "A1:F2"
    assert not copia.active.auto_filter.filterColumn
    assert not copia.active.row_dimensions[2].hidden
    copia.close()


@pytest.mark.parametrize("columna", ["Technical Reference", "technical references"])
def test_filtrar_complete_sin_marcas_en_referencia_tecnica(tmp_path, columna):
    entrada = tmp_path / "reporte.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Fault Barcode", "Fault Status", columna])
    ws.append(["C1", "COMPLETE", "AMM 35-11-01\nDIP OPEN - RT AUDIT COMPLETED"])
    ws.append(["C2", "COMPLETE", "dip closed - rt\u00a0audit completed"])
    ws.append(["C3", "COMPLETE", "AMM 35-11-01"])
    ws.append(["C4", "COMPLETE", None])
    ws.append(["O1", "OPEN", None])
    wb.create_sheet("Notas").append(["conservar"])
    wb.save(entrada)

    salida, resumen = filtrar(entrada, complete_sin_auditoria=True)

    assert resumen == {"Sheet": (2, 5)}
    copia = load_workbook(salida)
    assert [r[0] for r in copia.active.iter_rows(min_row=2, values_only=True)] == ["C3", "C4"]
    assert copia["Notas"]["A1"].value == "conservar"
    copia.close()


def test_filtrar_complete_requiere_columnas_de_marcas(tmp_path):
    entrada = tmp_path / "reporte.xlsx"
    wb = Workbook()
    wb.active.append([*ENCABEZADO, "DIP Open - RT Audit Completed"])
    wb.active.append(["C1", "COMPLETE"])
    wb.save(entrada)

    with pytest.raises(ValueError, match="Technical Reference.*DIP Closed - RT Audit Completed"):
        filtrar(entrada, complete_sin_auditoria=True)


@pytest.mark.parametrize("opcion, sufijo, barcodes", [
    ("--actv-sin-auditoria", "ACTV", ["A1", "A2"]),
    ("--actv-complete-sin-auditoria", "ACTV Y COMPLETE", ["A1", "A2", "C1"]),
])
def test_filtrar_actv_sin_marcas(tmp_path, opcion, sufijo, barcodes):
    entrada = tmp_path / "reporte.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["Fault Barcode", "Fault Status", "Technical Reference",
               "DIP Open - RT Audit Completed", "DIP Closed - RT Audit Completed"])
    ws.append(["A1", "actv (Active)", "AMM 35-11-01"])
    ws.append(["A2", "ACTIVE"])
    ws.append(["A3", "ACTV", "DIP CLOSED - RT AUDIT COMPLETED"])
    ws.append(["A4", "ACTIVE", None, "10/22/2026 15:30"])
    ws.append(["C1", "COMPLETE"])
    ws.append(["C2", "COMPLETE", "DIP OPEN - RT AUDIT COMPLETED"])
    ws.append(["C3", "COMPLETE", None, None, "10/22/2026 15:30"])
    for estado in ("OPEN", "IN WORK", "PAUSE", "CANCEL"):
        ws.append([estado, estado])
    wb.save(entrada)

    assert main([str(entrada), opcion]) == 0

    copia = load_workbook(tmp_path / "salida" / f"reporte {sufijo} SIN AUDITORIA.xlsx")
    assert [fila[0] for fila in copia.active.iter_rows(min_row=2, values_only=True)] == barcodes
    copia.close()
