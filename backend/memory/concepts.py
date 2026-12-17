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

    # Windows e informática cotidiana: exigir uma combinação de pistas
    # específica do conceito. Não ativar pelo nome do sistema sozinho.
    windows = bool(words & {"windows", "win10", "win11"})
    other_os = not windows and bool(words & {"linux", "ubuntu", "debian", "macos", "android", "ios"})
    file_words = {"arquivo", "arquivos", "ficheiro", "ficheiros", "pasta", "pastas", "original"}
    if (not other_os and words & {"atalho", "atalhos", "lnk"}
            and (words & file_words or re.search(r"\barea de trabalho\b", plain))
            and words & {"apagar", "apago", "excluir", "excluo", "deletar", "deleto",
                         "remover", "removo", "apagado", "excluido", "destino", "original"}
            and not words & {"teclado", "teclas", "tecla"}):
        words.add("windows_atalho")
    if (words & {"extensao", "extensoes"} and words & file_words
            and (windows or words & {"renomear", "renomeio", "mudar", "trocar", "alterar",
                                    "converter", "conversao", "formato", "explorador"})):
        words.add("windows_extensao")
    if (words & {"fat32", "exfat", "ntfs"}
            and words & {"arquivo", "arquivos", "ficheiro", "ficheiros", "limite", "tamanho",
                         "formatar", "formato", "formatacao", "diferenca", "comparar", "pendrive"}):
        words.add("windows_fat32")
    if (not other_os and words & {"pendrive", "usb", "externo", "externa"}
            and words & {"ejetar", "ejeto", "desconectar", "desconecto", "retirar",
                         "retiro", "remover", "remocao", "segura", "seguranca"}
            and (windows or "pendrive" in words or "disco" in words or "hd" in words or "ssd" in words)
            and not words & {"teclado", "mouse", "impressora"}):
        words.add("windows_ejecao")
    if (windows and words & {"reiniciar", "reinicio", "desligar", "desligamento"}
            and (words & {"rapida", "kernel"} or
                 (words & {"reiniciar", "reinicio"} and words & {"desligar", "desligamento"}))):
        words.add("windows_reinicio")
    if ("pagefile" in words or (windows and
            ("paginacao" in words or {"memoria", "virtual"} <= words))):
        words.add("windows_paginacao")
    if (windows and words & {"ssd", "hdd", "hd"}
            and words & {"trim", "desfragmentar", "desfragmentacao", "otimizar", "otimizacao"}):
        words.add("windows_otimizacao")
    m2 = bool(re.search(r"\bm[.\s]?2\b", plain))
    if (words & {"ssd", "sata", "nvme"} and
            (m2 or {"sata", "nvme"} <= words)
            and words & {"diferenca", "compatibilidade", "compativel", "compativeis",
                         "encaixe", "encaixa", "instalar", "funciona", "protocolo",
                         "formato", "interface", "suporta", "aceita", "qual"}):
        words.add("hardware_ssd_interface")

    # Física cotidiana: pistas combinadas, sem acionar pelo termo "física" sozinho.
    if (words & {"espelho", "vidro", "copo", "oculos", "janela"}
            and words & {"embaca", "embacam", "embacado", "embacar", "gotas", "goticulas",
                         "condensa", "condensacao", "suado"}
            and words & {"banho", "quente", "frio", "gelado", "gelada", "umido", "umidade",
                         "vapor", "agua", "temperatura", "condensacao"}):
        words.add("fisica_condensacao")
    elif ("condensacao" in words and words & {"agua", "vapor"}
          and words & {"ar", "goticulas", "gotas", "temperatura", "orvalho"}):
        words.add("fisica_condensacao")
    if ({"metal", "madeira"} <= words and
            words & {"frio", "fria", "quente", "temperatura", "calor", "condutividade",
                     "conducao", "toque", "tocar"}):
        words.add("fisica_conducao")
    modes = words & {"conducao", "conveccao", "radiacao"}
    if len(modes) >= 2 and words & {"calor", "termica", "termico", "transferencia", "temperatura"}:
        words.add("fisica_calor")
    if (words & {"vermelho", "vermelha"} and "violeta" in words and
            (words & {"espectro", "frequencia", "frequencias"} or
             {"comprimento", "onda"} <= words)):
        words.add("fisica_espectro")
    if ("vento" in words and words & {"folha", "folhas", "galho", "galhos"}
            and words & {"mover", "moverem", "movem", "movimento", "mexer", "mexem",
                         "balancar", "balancam", "balancarem", "forca", "arrasto"}):
        words.add("fisica_vento")
    if (words & {"ima", "imas", "magneto", "magnetos", "magnetico", "magneticos"}
            and words & {"polos", "polo", "atraem", "atrair", "atracao", "repelem",
                         "repelir", "repulsao", "opostos", "iguais"}):
        words.add("fisica_magnetismo")
    if ("corrente" in words and words & {"eletrica", "eletrico"}
            and words & {"significa", "definicao", "ampere", "amperes", "carga", "cargas",
                         "eletrons", "sentido", "medida", "mede", "que"}):
        words.add("fisica_corrente")
