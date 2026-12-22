"""Persistencia local. El motor no conoce SQLite ni el servidor web."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .auditor import ResultadoAuditoria
from .reporte import exportar_excel


class Historial:
    def __init__(self, carpeta: Path):
        self.carpeta = carpeta
        carpeta.mkdir(parents=True, exist_ok=True)
        self.base = carpeta / "historial.sqlite3"
        with closing(sqlite3.connect(self.base)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS auditorias (
                    id TEXT PRIMARY KEY, archivo TEXT, hoja TEXT, fecha TEXT,
                    fuente TEXT, avisos TEXT, conteos TEXT, total INTEGER
                );
                CREATE TABLE IF NOT EXISTS dips (
                    auditoria TEXT, fila INTEGER, estado TEXT, busqueda TEXT, datos TEXT,
                    PRIMARY KEY (auditoria, fila)
                );
                CREATE INDEX IF NOT EXISTS estados ON dips(auditoria, estado, fila);
                CREATE TABLE IF NOT EXISTS hallazgos (
                    auditoria TEXT, fila INTEGER, codigo TEXT, datos TEXT
                );
                CREATE INDEX IF NOT EXISTS detalle ON hallazgos(auditoria, fila);
            """)

    def reporte(self, clave):
        return self.carpeta / f"Auditoria_{clave}.xlsx"

    def guardar(self, resultado: ResultadoAuditoria, fecha, fuente: str) -> str:
        clave = uuid4().hex
        lote = resultado.lote
        filas = resultado.filas.to_dict("records")
        conteos = resultado.filas["RESULTADO"].value_counts().to_dict()
        ruta = self.reporte(clave)
        try:
            exportar_excel(resultado, ruta)
            with closing(sqlite3.connect(self.base)) as db, db:
                db.execute("INSERT INTO auditorias VALUES (?,?,?,?,?,?,?,?)", (
                    clave, lote.ruta.name, lote.hoja, fecha.isoformat(timespec="minutes"),
                    fuente, json.dumps(resultado.advertencias), json.dumps(conteos), len(filas)))
                db.executemany("INSERT INTO dips VALUES (?,?,?,?,?)", (
                    (clave, f["Fila Excel"], f["RESULTADO"],
                     " ".join(str(f[k]) for k in ("Fault Barcode", "Aircraft", "Fault Name")).casefold(),
                     json.dumps(f, default=str)) for f in filas))
                db.executemany("INSERT INTO hallazgos VALUES (?,?,?,?)", (
                    (clave, h["Fila Excel"], h["Código"], json.dumps(h, default=str))
                    for h in resultado.hallazgos.to_dict("records")))
        except Exception:
            ruta.unlink(missing_ok=True)
            raise
        return clave

    def _consultar(self, sql, *args):
        with closing(sqlite3.connect(self.base)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, args)]

    def listar(self, *, clave=None, limite=-1):
        if clave:
            registros = self._consultar("SELECT * FROM auditorias WHERE id=?", clave)
        else:
            registros = self._consultar("SELECT * FROM auditorias ORDER BY rowid DESC LIMIT ?", limite)
        for r in registros:
            for campo in ("conteos", "avisos"):
                r[campo] = json.loads(r[campo])
        return registros

    def buscar(self, clave, estado="", texto="", pagina=1, limite=30):
        filtro = "FROM dips WHERE auditoria=?"
        args = [clave]
        if estado:
            filtro += " AND estado=?"
            args.append(estado)
        if texto:
            filtro += " AND instr(busqueda, ?)>0"
            args.append(texto.casefold())
        total = self._consultar("SELECT COUNT(*) AS n " + filtro, *args)[0]["n"]
        filas = self._consultar("SELECT datos " + filtro + " ORDER BY fila LIMIT ? OFFSET ?",
                                *args, limite, (pagina - 1) * limite)
        return total, [json.loads(f["datos"]) for f in filas]

    def detalle(self, clave, fila):
        return [json.loads(h["datos"]) for h in self._consultar(
            "SELECT datos FROM hallazgos WHERE auditoria=? AND fila=? ORDER BY rowid", clave, fila)]
