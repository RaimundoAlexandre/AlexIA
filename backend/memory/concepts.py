"""Conceitos locais em português. Combina pistas, sem memorizar perguntas."""
from __future__ import annotations

import re


def expand(words: set[str], plain: str) -> None:
    if "zip" in words and words & {"arquivo", "arquivos", "compactar", "descompactar", "extensao"}:
        words.discard("zip")
    if words & {"python", "py"}:
        if (words & {"posicao", "indice", "indices", "contador", "numerar"}
                and words & {"elemento", "elementos", "itens", "item", "valor", "valores", "lista"}):
            words.add("enumerate")
        if (words & {"percorrer", "iterar", "combinar", "parear"}
                and words & {"listas", "iteraveis"} and words & {"duas", "varias", "paralelo", "simultaneamente"}):
            words.add("zip")
        if (words & {"dicionario", "dict"} and words & {"chave", "keyerror"}
                and words & {"padrao", "inexistente", "ausente", "keyerror", "existir"}):
            words.add("get")
        if words & {"teclado", "digitado", "digitada"} and words & {"ler", "entrada", "numero"}:
            words.add("input")
    if words & {"js", "javascript"} and words & {"array", "vetor", "lista"}:
        if words & {"filtrar", "selecionar", "manter"} and words & {"condicao", "criterio", "pares", "elementos"}:
            words.add("filter")
        if words & {"transformar", "converter", "dobrar"} and words & {"cada", "todos"}:
            words.add("map")
    if words & {"sqlite", "sqlite3"}:
        if words & {"contar", "contagem", "quantidade"} and words & {"linhas", "registros", "nulos"}:
            words.add("count")
        if "media" in words and words & {"coluna", "null", "registros", "sql"}:
            words.add("avg")
        if "integridade" in words and "referencial" in words:
            words.add("foreign_keys")
    if "media" in words and re.search(r"\b[0-9]+(?:, |; ?| e )-?[0-9]+\b", plain):
        words.add("numeros")
    if words & {"placa", "memoria"} and "video" in words:
        words.add("gpu")
