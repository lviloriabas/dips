"""Proceso compartible por la interfaz local y tareas de Python."""
from datetime import datetime

from .auditor import Auditor, ResultadoAuditoria
from .cargador import Lote, completar_con_icam
from .extractor_icam import extraer, sesion_edge
from .fuente_referencias import preparar_referencias, referencias_locales


def procesar(lote: Lote, config: dict, *, local=False, icam=False,
             fecha: datetime | None = None) -> tuple[ResultadoAuditoria, datetime, str]:
    config = config.copy()
    conexion = config["icam"]
    avisos = []
    enlace = config.get("referencias_sharepoint") if not local else None
    if local and str(config["referencias"]).startswith("https://"):
        raise ValueError("Configure una ruta de referencias local.")
    with sesion_edge(conexion):
        config["referencias"] = preparar_referencias(
            enlace or referencias_locales(config), conexion, avisos.append,
            respaldo=config["referencias"] if enlace else None,
            hoja=config.get("hoja_referencias", "References"))
        if icam:
            estado = extraer(lote.datos["barcode"].tolist(), conexion, conexion["archivo"],
                             print, vigencia_minutos=float(conexion.get("vigencia_minutos", 60)))
            avisos.extend(f"{b}: {e}" for b, e in estado.items() if e.startswith("error"))
            completar_con_icam(lote, conexion["archivo"])
        auditor = Auditor(config, fecha)
        resultado = auditor.auditar_lote(lote)
    resultado.advertencias.extend(avisos)
    fuente = "Excel + ICAM" if icam else "Excel"
    return resultado, auditor.fecha_auditoria, f"{fuente} · {config['referencias'].name}"
