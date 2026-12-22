"""Búsqueda exploratoria en el catálogo vigente. No decide la asociación de un DIP."""
from collections import Counter
from math import log, sqrt

from rapidfuzz.fuzz import token_set_ratio

from .referencias import EntradaCatalogo
from .texto import normalizar


def fragmentos(texto):
    for palabra in texto.split():
        borde = f" {palabra} "
        for n in (3, 4, 5):
            for i in range(len(borde) - n + 1):
                yield borde[i:i + n]


class IndiceSimilitud:
    """TF-IDF con frecuencia binaria, IDF suavizada y normalización L2."""
    def __init__(self, entradas: list[EntradaCatalogo]):
        self.textos = {
            e.id: normalizar(" ".join([e.nombre, *(r.descripcion for r in e.referencias),
                                       *(s for grupo in e.requiere for s in grupo)]))
            for e in entradas}
        frecuencias = Counter(g for t in self.textos.values() for g in set(fragmentos(t)))
        self.pesos = {g: 1 + log((1 + len(self.textos)) / (1 + n)) for g, n in frecuencias.items()}
        self.vectores = {k: self.vector(t) for k, t in self.textos.items()}

    def vector(self, texto: str) -> dict[str, float]:
        pesos = {g: self.pesos[g] for g in fragmentos(texto) if g in self.pesos}
        norma = sqrt(sum(v * v for v in pesos.values()))
        return {g: v / norma for g, v in pesos.items()}

    def candidatos(self, nombre: str, metodo: str = "TF-IDF") -> list[tuple[str, float]]:
        texto = normalizar(nombre)
        if metodo == "RapidFuzz":
            puntos = {k: token_set_ratio(texto, t) / 100 for k, t in self.textos.items()}
        elif metodo == "TF-IDF":
            consulta = self.vector(texto)
            puntos = {k: sum(v * doc.get(g, 0) for g, v in consulta.items())
                      for k, doc in self.vectores.items()}
        else:
            raise ValueError(metodo)
        return sorted(puntos.items(), key=lambda par: (-par[1], par[0]))
