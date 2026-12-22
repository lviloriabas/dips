"""Experimento aislado. Ejecutar con python -m tools.evaluar_similitud."""
from dips_audit.asociacion import _equivalentes, asociar
from dips_audit.auditor import Auditor, cargar_configuracion
from dips_audit.benchmark import cargar_casos
from dips_audit.similitud import IndiceSimilitud


def evaluar():
    catalogo = Auditor(cargar_configuracion()).catalogo
    indice = IndiceSimilitud(catalogo.entradas)
    casos = [c for c in cargar_casos() if asociar(c.nombre, catalogo).entrada is None]
    print(f"Sin asignar: {len(casos)}. Positivos: {sum(c.grupo == 'positivo' for c in casos)}")
    for metodo, umbrales in (("RapidFuzz", (0, .70, .85)), ("TF-IDF", (0, .25, .50))):
        for umbral in umbrales:
            primero = tres = falsas = negativos = 0
            for caso in casos:
                esperado = catalogo.por_id(caso.esperado)
                ids = [k for k, valor in indice.candidatos(caso.nombre, metodo)[:3]
                       if valor > 0 and valor >= umbral]
                aciertos = [k == caso.esperado or (esperado is not None and
                            _equivalentes([esperado, catalogo.por_id(k)])) for k in ids]
                if aciertos:
                    primero += aciertos[0]
                    tres += any(aciertos)
                    falsas += not aciertos[0]
                    negativos += caso.grupo == "negativo"
            print(f"{metodo} >= {umbral:.2f}: aciertos top 1 = {primero}, top 3 = {tres}, "
                  f"primeras erróneas = {falsas} (sin referencia = {negativos})")


if __name__ == "__main__":
    evaluar()
