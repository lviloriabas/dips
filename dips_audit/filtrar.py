"""Filtra el Excel "DIPs Audit (...)" y deja solo los DIPs que faltan por auditar.

Por defecto se queda con las filas que cumplen alguna de estas reglas:

- Fault Status ACTV, ACTIVE, OPEN, IN WORK o PAUSE y "DIP Open Audit User" vacío:
  falta la auditoría de apertura.
- Fault Status COMPLETE y "DIP Closed Audit User" vacío: falta la auditoría de cierre.

Con --complete-sin-auditoria quedan solo los COMPLETE sin marca OPEN ni CLOSED de
auditoría. Este modo guarda la copia en "salida". El filtro de pendientes usa "filtered".
Ambos conservan las hojas, el formato de las celdas y los desplegables del filtro.

Uso: python -m dips_audit.filtrar "DIPs Audit (25SEP2026).xlsx"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .cargador import COLUMNAS
from .estados import ACTIVOS, normalizar_estado
from .icam import MARCA_AUDITORIA

COL_ESTADO = "Fault Status"
COL_OPEN_USER = "DIP Open Audit User"
COL_CLOSED_USER = "DIP Closed Audit User"
COL_MARCA_OPEN = "DIP Open - RT Audit Completed"
COL_MARCA_CLOSED = "DIP Closed - RT Audit Completed"

OPCION_COMPLETE_SIN_AUDITORIA = "--complete-sin-auditoria"
AYUDA_COMPLETE_SIN_AUDITORIA = (
    "Seleccionar solo los DIPs COMPLETE sin marca OPEN ni CLOSED "
    "de auditoría en Technical Reference o en las columnas RT Audit Completed del Excel."
)

COMPLETO = {"COMPLETE"}


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def pendiente(estado, open_user, closed_user) -> bool:
    """True si al DIP le falta la auditoría que corresponde a su estado."""
    e = normalizar_estado(_texto(estado))
    if e in ACTIVOS:
        return not _texto(open_user)
    if e in COMPLETO:
        return not _texto(closed_user)
    return False


def _filtrar_hoja(ws, complete_sin_auditoria: bool) -> tuple[int, int] | None:
    """Borra de la hoja las filas que no cumplen el filtro."""
    encabezado = {_texto(c.value).casefold(): c.column for c in ws[1]}
    ce = encabezado.get(COL_ESTADO.casefold())
    if ce is None:
        return None

    filas = range(2, ws.max_row + 1)
    if complete_sin_auditoria:
        referencias = [encabezado[nombre.casefold()] for nombre in COLUMNAS["referencia_tecnica"]
                       if nombre.casefold() in encabezado]
        marcas = [encabezado[nombre.casefold()] for nombre in (COL_MARCA_OPEN, COL_MARCA_CLOSED)
                  if nombre.casefold() in encabezado]
        if not referencias and len(marcas) != 2:
            raise ValueError(f"La hoja {ws.title!r} debe tener 'Technical Reference' o las dos "
                             f"columnas {COL_MARCA_OPEN!r} y {COL_MARCA_CLOSED!r}.")
        borrar = [fila for fila in filas
                  if normalizar_estado(_texto(ws.cell(fila, ce).value)) not in COMPLETO
                  or any(_texto(ws.cell(fila, col).value) for col in marcas)
                  or any(MARCA_AUDITORIA.search(_texto(ws.cell(fila, col).value)) for col in referencias)]
    else:
        co = encabezado.get(COL_OPEN_USER.casefold())
        cc = encabezado.get(COL_CLOSED_USER.casefold())
        if co is None or cc is None:
            return None
        borrar = [fila for fila in filas
                  if not pendiente(ws.cell(fila, ce).value, ws.cell(fila, co).value, ws.cell(fila, cc).value)]

    total = ws.max_row - 1
    # De abajo hacia arriba y por tramos seguidos: delete_rows es lento fila por fila.
    i = len(borrar) - 1
    while i >= 0:
        fin = borrar[i]
        while i > 0 and borrar[i - 1] == borrar[i] - 1:
            i -= 1
        ws.delete_rows(borrar[i], fin - borrar[i] + 1)
        i -= 1

    if ws.auto_filter.ref:
        ws.auto_filter.ref = f"A1:{get_column_letter(ws.max_column)}{max(ws.max_row, 1)}"
    if complete_sin_auditoria:
        # El filtro anterior del reporte puede ocultar filas que acabamos de conservar.
        ws.auto_filter.filterColumn.clear()
        ultima_fila = ws.max_row
        for fila, dimension in ws.row_dimensions.items():
            if 2 <= fila <= ultima_fila:
                dimension.hidden = False
    return total - len(borrar), total


def ruta_salida(entrada: Path, *, complete_sin_auditoria: bool = False,
                carpeta_salida: Path | None = None) -> Path:
    if complete_sin_auditoria:
        if carpeta_salida is None:
            pruebas = Path(__file__).resolve().parent.parent / "pruebas"
            base = pruebas if entrada.resolve().is_relative_to(pruebas) else entrada.parent
            carpeta_salida = base / "salida"
        return carpeta_salida / f"{entrada.stem} COMPLETE SIN AUDITORIA{entrada.suffix}"
    return entrada.parent / "filtered" / f"{entrada.stem} FILTERED{entrada.suffix}"


def filtrar(entrada: Path, *, complete_sin_auditoria: bool = False,
            carpeta_salida: Path | None = None) -> tuple[Path, dict[str, tuple[int, int]]]:
    wb = load_workbook(entrada)
    resumen = {}
    for ws in wb.worksheets:
        r = _filtrar_hoja(ws, complete_sin_auditoria)
        if r is not None:
            resumen[ws.title] = r
    if not resumen:
        if complete_sin_auditoria:
            raise ValueError(f"Ninguna hoja tiene la columna {COL_ESTADO!r}.")
        raise ValueError(
            f"Ninguna hoja tiene las columnas {COL_ESTADO!r}, {COL_OPEN_USER!r} y {COL_CLOSED_USER!r}."
        )
    if complete_sin_auditoria and not resumen.get(wb.active.title, (0, 0))[0]:
        primera_con_datos = next((hoja for hoja, (quedan, _) in resumen.items() if quedan), None)
        if primera_con_datos:
            wb.active = wb[primera_con_datos]
    salida = ruta_salida(entrada, complete_sin_auditoria=complete_sin_auditoria, carpeta_salida=carpeta_salida)
    salida.parent.mkdir(parents=True, exist_ok=True)
    wb.save(salida)
    return salida, resumen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m dips_audit.filtrar",
        description="Deja solo los DIPs ACTV, ACTIVE, OPEN, IN WORK o PAUSE sin auditoría de "
                    "apertura y COMPLETE sin auditoría de cierre.",
    )
    parser.add_argument("excel", type=Path, help='Excel "DIPs Audit (...)"')
    parser.add_argument(OPCION_COMPLETE_SIN_AUDITORIA, action="store_true", help=AYUDA_COMPLETE_SIN_AUDITORIA)
    args = parser.parse_args(argv)

    if not args.excel.is_file():
        print(f"No existe el archivo: {args.excel}", file=sys.stderr)
        return 1
    try:
        salida, resumen = filtrar(args.excel, complete_sin_auditoria=args.complete_sin_auditoria)
    except (ValueError, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for hoja, (quedan, total) in resumen.items():
        print(f"{hoja}: {quedan} de {total} filas")
    print(f"Guardado: {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
