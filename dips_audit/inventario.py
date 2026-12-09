"""Inventario de oxygen generators: el PDF que se adjunta a los DIPs de generators.

Es un formulario (Word -> PDF) con una fila por posición (ASU, LSU/LAV, PSU): Position, PN,
SN, Manufac. Date, Exp. Date y DIP Barcode. Los datos están en los campos del formulario,
no en el texto de la página: "SNRow4" = "BEFA-F016-171", "Exp DateRow4" = "01-2029",
"DIP BarcodeRow4" = "T40S009JAH7"; en las PSU la fila es la posición ("SN1EF 1DEF",
"_2" el segundo generator de la PSU). El vencimiento del generator es el último día del mes
de Exp. Date: con él se audita el due date del DIP.
"""

from __future__ import annotations

import calendar
import io
import re
from dataclasses import dataclass
from datetime import date

from .limites_declarados import fechas_de_vencimiento
from .texto import clave_sn, clave_sn_completa, extraer_fechas, menciones_sn, sin_acentos

# Prefijo del nombre del campo -> columna. Los más largos primero ("POSITION" antes que "PN").
_COLUMNAS = [("MANUFAC DATE", "fabricacion"), ("EXP DATE", "vence"), ("DIP BARCODE", "dip"),
             ("POSITION", "posicion"), ("PN", "pn"), ("SN", "sn")]
_VACIOS = {"", "X", "N/A", "NA", "-", "--"}
_MES_ANIO = re.compile(r"^(\d{1,2})\s*[/\-. ]\s*(\d{4})$")   # 01/2029, 01-2029


@dataclass(frozen=True)
class Generador:
    posicion: str
    pn: str
    sn: str
    vence: date | None    # último día del mes de Exp. Date
    vence_texto: str      # tal como está en el PDF
    dip: str              # DIP Barcode del PDF ("" si N/A)


def leer_campos_pdf(datos: bytes) -> dict[str, str]:
    """Campos del formulario del PDF que tienen valor."""
    from pypdf import PdfReader

    campos = PdfReader(io.BytesIO(datos)).get_fields() or {}
    salida = {}
    for nombre, campo in campos.items():
        valor = campo.get("/V")
        if valor is not None and str(valor).strip():
            salida[str(nombre)] = str(valor).strip()
    return salida


def fecha_de_vencimiento(texto: str) -> date | None:
    """'01/2029' o '01-2029' -> 31-ENE-2029; también '31-JAN-2029', 'JAN-2029'."""
    t = texto.strip().upper()
    m = _MES_ANIO.match(t)
    if m and 1 <= int(m.group(1)) <= 12 and int(m.group(2)) > 0:
        anio, mes = int(m.group(2)), int(m.group(1))
        return date(anio, mes, calendar.monthrange(anio, mes)[1])
    fechas = extraer_fechas(t)
    return fechas[0] if fechas else None


def _columna(nombre: str) -> tuple[str, str] | None:
    """('vence', 'Row4') para 'Exp DateRow4'."""
    n = re.sub(r"\s+", " ", sin_acentos(nombre)).upper()
    for prefijo, columna in _COLUMNAS:
        if n.startswith(prefijo):
            return columna, n[len(prefijo):].strip()
    return None


def leer_inventario(campos: dict[str, str]) -> list[Generador]:
    """Generators del formulario. Una fila sin S/N (vacía, X o N/A) no cuenta."""
    filas: dict[str, dict[str, str]] = {}
    for nombre, valor in campos.items():
        col = _columna(nombre)
        if col:
            filas.setdefault(col[1], {})[col[0]] = str(valor).strip()
    salida = []
    for clave, f in filas.items():
        sn = f.get("sn", "")
        if sn.upper() in _VACIOS:
            continue
        vence = f.get("vence", "")
        dip = f.get("dip", "")
        posicion = f.get("posicion") or re.sub(r"_\d+$", "", clave).strip()
        salida.append(Generador(posicion=posicion, pn=f.get("pn", ""), sn=sn,
                                vence=fecha_de_vencimiento(vence), vence_texto=vence,
                                dip="" if dip.upper() in _VACIOS else dip.upper()))
    return salida


def es_inventario(generadores: list[Generador]) -> bool:
    return any(g.vence for g in generadores)


@dataclass
class CruceInventario:
    generadores: list[Generador]
    sn_fuera: list[str]
    sin_mencion: list[Generador]
    posiciones_distintas: list[tuple[str, Generador]]
    menciones: list[tuple[Generador, list[date]]]

    @property
    def vence(self) -> date | None:
        primero = self.primero
        return primero.vence if primero else None

    @property
    def primero(self) -> Generador | None:
        con_fecha = [g for g in self.generadores if g.vence]
        return min(con_fecha, key=lambda g: g.vence) if con_fecha else None


_POSICION = re.compile(
    r"\b(?:\d{1,2} *[A-F]{2,3}|LAV(?:ATORY)?[ /-]*[A-Z]"
    r"|(?:FWD|AFT)[ /-]+[LR]/?H|[LR]/?H[ /-]+(?:FWD|AFT))\b"
)


def _clave_posicion(posicion: str) -> str:
    clave = re.sub(r"[^A-Z0-9]", "", posicion.replace("LAVATORY", "LAV"))
    if clave[:2] in {"LH", "RH"} and clave[2:] in {"FWD", "AFT"}:
        return clave[2:] + clave[:2]
    # En las filas PSU, el orden de las letras no cambia los asientos.
    m = re.fullmatch(r"(\d+)([A-F]+)", clave)
    return m[1] + "".join(sorted(m[2])) if m else clave


def _posiciones(texto: str) -> list[re.Match]:
    return list(_POSICION.finditer(re.sub(r"[\t\r]", " ", texto)))


def _por_serial(inventario: list[Generador], sn: str) -> list[Generador]:
    clave = clave_sn_completa(sn)
    exactos = [g for g in inventario if clave_sn_completa(g.sn) == clave]
    if exactos:
        return exactos
    # Se admite un prefijo omitido si el sufijo identifica un solo S/N de la tabla.
    digitos = clave_sn(sn)
    parciales = [g for g in inventario
                 if clave_sn(g.sn) == digitos and clave_sn_completa(g.sn).endswith(clave)]
    return parciales if len({clave_sn_completa(g.sn) for g in parciales}) == 1 else []


def cruzar(inventario: list[Generador], barcode: str, texto: str,
           titulo: str = "") -> CruceInventario:
    """Cruza los S/N de la descripción con las filas del inventario de posiciones."""
    descripcion = sin_acentos(texto).upper()
    seriales = menciones_sn(descripcion)
    propias = [g for g in inventario if g.dip and g.dip == barcode.upper()]
    mencionadas, sn_fuera, posiciones_distintas, menciones = [], [], [], []
    comunes = fechas_de_vencimiento(descripcion[:seriales[0][1]]) if seriales else []
    comunes = comunes or fechas_de_vencimiento(titulo)
    fin_anterior = 0
    for i, (sn, inicio, fin) in enumerate(seriales):
        posiciones = _posiciones(descripcion[fin_anterior:inicio])
        fin_anterior = fin
        candidatos = _por_serial(inventario, sn)
        if not candidatos:
            sn_fuera.append(sn)
            continue
        if posiciones:
            posicion = posiciones[-1][0]
            clave = _clave_posicion(posicion)
            en_posicion = [g for g in candidatos if clave in {
                _clave_posicion(m[0]) for m in _posiciones(g.posicion.upper())
            }]
            if not en_posicion and any(_posiciones(g.posicion.upper()) for g in candidatos):
                posiciones_distintas.append((posicion, candidatos[0]))
            candidatos = en_posicion or candidatos
        candidatos = [g for g in candidatos if g in propias] or candidatos
        siguiente = seriales[i + 1][1] if i + 1 < len(seriales) else len(descripcion)
        fechas = fechas_de_vencimiento(descripcion[fin:siguiente])
        for g in candidatos:
            mencionadas.append(g)
            menciones.append((g, fechas or comunes))
    sin_mencion = [g for g in dict.fromkeys(propias) if g not in mencionadas]
    return CruceInventario(list(dict.fromkeys(propias + mencionadas)),
                           list(dict.fromkeys(sn_fuera)), sin_mencion,
                           list(dict.fromkeys(posiciones_distintas)), menciones)
