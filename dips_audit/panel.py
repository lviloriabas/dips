"""Panel para un único operador local. Ejecutar con python -m dips_audit.panel."""
import webbrowser
from datetime import datetime
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock, Timer
from uuid import UUID
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from flask import Flask, abort, redirect, render_template, request, send_file, url_for
from openpyxl.utils.exceptions import InvalidFileException
from yaml import YAMLError

from .auditor import cargar_configuracion
from .cargador import ErrorCarga, cargar_libro
from .discrepancias import cargar_discrepancias, validar_cobertura
from .extractor_icam import ErrorExtraccion
from .fuente_referencias import referencias_locales
from .historial import Historial
from .proceso import procesar
from .referencias import ErrorCatalogo, cargar_catalogos_por_tipo, cargar_referencias
from .reglas import etapa
from .similitud import IndiceSimilitud


def crear_app(configuracion=cargar_configuracion, historial=None):
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=32 * 1024**2, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
    db = historial or Historial(configuracion()["carpeta_salida"] / "panel")
    exclusivo = Lock()
    pendientes = {}
    token = token_urlsafe()

    @app.after_request
    def proteger(respuesta):
        respuesta.headers["Cache-Control"] = "no-store"
        respuesta.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; object-src 'none'")
        return respuesta

    @app.context_processor
    def contexto():
        return dict(token=token, pagina=request.endpoint)

    def inicio(error=None, **datos):
        return render_template("inicio.html", recientes=db.listar(limite=5), error=error, **datos)

    @app.errorhandler(413)
    def grande(error):
        return inicio("El envío supera los 32 MB. Seleccione un archivo más pequeño."), 413

    @app.errorhandler(ErrorCatalogo)
    @app.errorhandler(YAMLError)
    @app.errorhandler(ValueError)
    def configuracion_invalida(error):
        return inicio(str(error)), 400

    @app.get("/")
    def nueva():
        return inicio()

    @app.post("/cargar")
    def cargar():
        if request.form.get("token") != token:
            abort(403)
        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename.lower().endswith(".xlsx"):
            return inicio("Seleccione un libro de Excel .xlsx."), 400
        nombre = Path(archivo.filename.replace("\\", "/").split("/")[-1])
        try:
            with ZipFile(archivo.stream) as libro:
                if sum(i.file_size for i in libro.infolist()) > 150 * 1024**2:
                    raise ErrorCarga("El contenido descomprimido supera los 150 MB.")
            lote = cargar_libro(archivo.stream, nombre, request.form.get("hoja") or None)
            if lote.datos.empty:
                raise ErrorCarga("La hoja no contiene DIPs con Fault Barcode.")
        except ErrorCarga as exc:
            return inicio(str(exc)), 400
        except (BadZipFile, InvalidFileException, KeyError, ValueError, OSError, ParseError, RuntimeError):
            return inicio("No se pudo leer el libro. Compruebe que sea un .xlsx sin contraseña."), 400
        clave = token_urlsafe()
        with exclusivo:
            pendientes.clear()
            pendientes[clave] = lote
        return inicio(lote=lote, clave=clave, muestra=lote.datos.head(5).to_dict("records"))

    @app.post("/auditar")
    def auditar():
        if request.form.get("token") != token:
            abort(403)
        with exclusivo:
            lote = pendientes.pop(request.form.get("clave"), None)
            if lote is None:
                return inicio("La vista previa se reemplazó o ya se procesó. Vuelva a cargar el libro."), 409
            try:
                fecha = request.form.get("fecha")
                resultado, fecha, fuente = procesar(
                    lote, configuracion(), local="local" in request.form, icam="icam" in request.form,
                    fecha=datetime.strptime(fecha, "%Y-%m-%dT%H:%M") if fecha else None)
                clave = db.guardar(resultado, fecha, fuente)
            except (ErrorCatalogo, ErrorCarga, ErrorExtraccion, ValueError, OSError) as exc:
                return inicio(str(exc)), 400
        return redirect(url_for("resultados", clave=clave), code=303)

    @app.get("/historial")
    def historial_panel():
        return render_template("historial.html", recientes=db.listar())

    @app.get("/auditorias/<clave>")
    def resultados(clave):
        registros = db.listar(clave=clave)
        if not registros:
            abort(404)
        estado = request.args.get("estado", "")
        q = request.args.get("q", "").strip()
        numero = min(10**7, max(1, request.args.get("p", 1, type=int)))
        total, filas = db.buscar(clave, estado, q, numero)
        return render_template("resultados.html", r=registros[0], total=total, filas=filas,
                               estado=estado, q=q, numero=numero)

    @app.get("/auditorias/<clave>/fila/<int:fila>")
    def detalle(clave, fila):
        return db.detalle(clave, fila)

    @app.get("/auditorias/<clave>/excel")
    def excel(clave):
        try:
            ruta = db.reporte(UUID(clave).hex)
        except ValueError:
            abort(404)
        if not ruta.is_file():
            abort(404)
        return send_file(ruta.resolve(), as_attachment=True)

    @app.get("/referencias")
    def referencias():
        config = configuracion()
        ruta = referencias_locales(config)
        if not isinstance(ruta, Path) or not ruta.is_file():
            return inicio("No hay una copia local de referencias disponible."), 400
        filas = cargar_referencias(ruta, config.get("hoja_referencias", "References"))
        catalogos = cargar_catalogos_por_tipo(config["catalogo"], filas)
        tipo = request.args.get("tipo", "")
        if tipo not in catalogos:
            abort(400)
        catalogo = catalogos[tipo]
        q = request.args.get("q", "").strip()
        if q:
            indice = IndiceSimilitud(catalogo.entradas)
            opciones = [(catalogo.por_id(k), valor) for k, valor in indice.candidatos(q)[:3]
                        if valor > 0]
        else:
            opciones = [(e, None) for e in catalogo.entradas]
        return render_template("referencias.html", opciones=opciones, q=q, tipo=tipo,
                               tipos=catalogos.keys(), archivo=ruta.name)

    @app.get("/reglas")
    def reglas():
        catalogo = cargar_discrepancias(configuracion()["discrepancias"])
        validar_cobertura(catalogo)
        return render_template("reglas.html", catalogo=catalogo, etapa=etapa)

    return app


if __name__ == "__main__":
    from waitress import create_server

    servidor = create_server(crear_app(), host="127.0.0.1", port=0)
    url = f"http://127.0.0.1:{servidor.effective_port}"
    print(f"Panel de auditoría en {url} · Ctrl+C para salir")
    Timer(0.4, webbrowser.open, args=[url]).start()
    servidor.run()
