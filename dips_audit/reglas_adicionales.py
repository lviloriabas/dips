"""Extensiones por DIP en alcance. Ejemplo y pruebas en docs/panel.md."""
from .referencias import EntradaCatalogo
from .reglas import Contexto, ResultadoReglas


def revisar(dip: dict, entrada: EntradaCatalogo | None, ctx: Contexto,
            resultado: ResultadoReglas) -> None:
    """Añada aquí llamadas a verificaciones independientes antes de calcular el estado."""
