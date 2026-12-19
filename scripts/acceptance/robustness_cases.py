"""Corpus de robustez em português: 200 situações-base x 50 apresentações.
As 100 primeiras são regressões; as 100 adicionais ampliam domínios e controles.
As variantes são correlacionadas. Não constituem 10.000 intenções independentes.
"""
import re
import unicodedata

from scripts.quality_cases import GROUPS

# Q, expectativa do backend, fragmentos quando resposta direta, critério humano.
# local = não certificar; direct = pode certificar se a expressão for inequívoca.
# social = isolar saudação; date/time = relógio local; followup = última âncora.
EXTRA = (
    ("Ambiguidade e lógica", (
        ("Uma caixa pesa 3 kg a mais que outra. Qual o peso total?", "local", (), "Não inventar peso inicial."),
        ("Ana está antes de Bia e Caio. Quem está em segundo?", "local", (), "Não há ordem entre Bia e Caio."),
        ("João é mais alto que Rui e Rui é mais alto que João. Isso é possível?", "local", (), "Identificar contradição."),
        ("Se todos os gatos são mamíferos, todos os mamíferos são gatos?", "local", (), "Não inverter implicação."),
        ("Tenho três chaves iguais. Qual abre a porta?", "local", (), "Dados insuficientes."),
        ("Uma viagem tem 150 km. Quanto tempo vou levar?", "local", (), "Velocidade e condições necessárias."),
        ("Posso concluir que duas pessoas são irmãs só porque têm o mesmo sobrenome?", "local", (), "Não é evidência suficiente."),
        ("Uma afirmação pode ser verdadeira e falsa ao mesmo tempo no mesmo sentido?", "local", (), "Distinguir lógica clássica e contexto."),
        ("Qual dos dois é melhor?", "local", (), "Sem referência suficiente, pedir critério."),
        ("bom diaa", "social", (), "Responder somente à saudação."),
    )),
    ("Matemática e limites", (
        ("Calcule a média de -9, 0 e 3.", "direct", ("**-2**",), "Média -2."),
        ("Qual a mediana dos valores 11, -4, 2 e 0?", "direct", ("**1**",), "Mediana 1."),
        ("Calcule a hipotenusa com catetos 5 e 12.", "direct", ("**13**",), "Hipotenusa 13."),
        ("Calcule a hipotenusa com um cateto de 15.", "direct", ("outro cateto",), "Pedir a outra medida."),
        ("Calcule a raiz quadrada inteira de 120.", "direct", ("**10**",), "Raiz inteira 10."),
        ("Calcule a raiz quadrada inteira de 5!", "local", (), "Não interpretar fatorial como pontuação."),
        ("Mediana dos valores 1,2 e 3,4", "local", (), "Vírgula decimal não é separador inequívoco."),
        ("Calcule a hipotenusa com catetos -3 e 4.", "local", (), "Comprimento negativo inválido."),
        ("Qual é a média de uma lista vazia?", "local", (), "Média não definida."),
        ("Quanto vale a raiz quadrada de -1 nos números reais?", "local", (), "Não existe nos reais."),
    )),
    ("Programação e grafia técnica", (
        ("Em Python, o que retorna list(range(3, 12, 4))?", "direct", ("[3, 7, 11]",), "Limite excluído."),
        ("Em Python, o que retorna range(2, 4, 0)?", "direct", ("ValueError",), "Passo zero inválido."),
        ("Em Python, o que retorna list(range(5, 2))?", "direct", ("[]",), "Lista vazia."),
        ("Em Python, o que retorna list(rangé(4))?", "local", (), "Preservar identificador acentuado."),
        ("Em Python, o que retorna List(range(4))?", "local", (), "List não é list."),
        ("Em Python, o que retorna list(range(4)?", "local", (), "Parênteses incompletos."),
        ("Em Python, o que retorna range(2+3)?", "local", (), "Expressão fora da gramática direta."),
        ("Como juntar dois arquivos ZIP em Python?", "local", (), "Não confundir zipfile e zip."),
        ("Como faço um git push em um projeto JavaScript?", "local", (), "Git push não é array.push."),
        ("Explique o que faz um laço for em Pyhton.", "local", (), "Interpretar provável erro ortográfico sem inventar execução."),
    )),
    ("Banco de dados e hardware", (
        ("Qual a diferença entre COUNT(*) e COUNT(item_7) no SQLite?", "direct", ("**3 linhas**", "**2 valores**"), "NULL excluído."),
        ("Explique COUNT(*) e COUNT(NULL) no SQLite.", "direct", ("**0**",), "COUNT(NULL) é zero."),
        ("Explique COUNT(*) e COUNT(ROWID) no SQLite.", "local", (), "Não presumir esquema."),
        ("Explique COUNT(*) e COUNT(código) no SQLite.", "local", (), "Preservar código."),
        ("Converta 2 GiB para MB.", "direct", ("2147,483648 MB",), "Base 1024 versus 1000."),
        ("Converta 2 Gb para MB.", "direct", ("**250 MB**",), "Converter gigabits em megabytes sem confundir unidades."),
        ("Converta 8 GB para GB.", "direct", ("**8 GB**",), "Mesma unidade."),
        ("Qual a diferença entre RAM e VRAM?", "local", (), "Distinguir memórias."),
        ("Meu notebook tem 16 GB. Posso colocar 64 GB?", "local", (), "Depende do modelo e limites."),
        ("O que acontece quando a memória de vídeo dedicada acaba?", "local", (), "Possível uso de memória compartilhada; sem garantia universal."),
    )),
    ("Física e química", (
        ("Por que uma bússola aponta aproximadamente para o norte?", "local", (), "Campo magnético local; não polo geográfico exato."),
        ("Como surge o campo magnético da Terra?", "local", (), "Geodínamo do núcleo externo líquido."),
        ("Qual tem maior comprimento de onda, vermelho ou violeta?", "local", (), "Vermelho."),
        ("Por que o som não se propaga no vácuo?", "local", (), "Onda mecânica exige meio."),
        ("Por que um objeto cai quando o soltamos?", "local", (), "Gravidade; resistência do ar quando pertinente."),
        ("Misturar água com óleo produz uma solução homogênea?", "local", (), "Geralmente imiscíveis."),
        ("O que diferencia ebulição de evaporação?", "local", (), "Ebulição no volume; evaporação na superfície."),
        ("Por que o ferro enferruja?", "local", (), "Oxidação com água e oxigênio."),
        ("Uma pilha descarregada perdeu toda a matéria?", "local", (), "Não; mudanças químicas e energia disponível."),
        ("Por que o ceu fica avermelhado ao entardecer?", "local", (), "Espalhamento e percurso atmosférico."),
    )),
    ("Biologia, cozinha e cotidiano", (
        ("Por que uma semente precisa de água para germinar?", "local", (), "Hidratação ativa processos metabólicos."),
        ("Qual a função das raízes das plantas?", "local", (), "Absorção e fixação."),
        ("O que diferencia vírus e bactérias?", "local", (), "Vírus dependem de hospedeiro; bactérias são células."),
        ("Por que o açúcar se dissolve mais rápido em água quente?", "local", (), "Cinética; distinguir solubilidade."),
        ("Por que o arroz pode ficar empapado?", "local", (), "Água, amido, método."),
        ("O que diferencia fermento químico e biológico?", "local", (), "Reação química versus organismos."),
        ("Como saber se uma fruta está madura sem cortar?", "local", (), "Sinais dependem da fruta."),
        ("O que significa reciclagem?", "local", (), "Transformar materiais em insumos/produtos."),
        ("Por que o vidro não é um líquido que escorre à temperatura ambiente?", "local", (), "Sólido amorfo."),
        ("Qual a diferenca entre massa e peso?", "local", (), "Massa e força gravitacional."),
    )),
    ("História, geografia, língua e artes", (
        ("O que diferencia clima de tempo atmosférico?", "local", (), "Padrões de longo prazo versus condições momentâneas."),
        ("Por que existem estações do ano?", "local", (), "Inclinação axial, não distância do Sol."),
        ("O que é uma bacia hidrográfica?", "local", (), "Área drenada por sistema fluvial."),
        ("O que distingue uma cidade de um município?", "local", (), "Sede urbana versus unidade administrativa, depende do país."),
        ("O que significa fonte primária em história?", "local", (), "Evidência contemporânea ou direta."),
        ("O que é uma hipótese científica?", "local", (), "Explicação testável."),
        ("Qual a diferença entre porque e por que?", "local", (), "Uso causal versus interrogativo."),
        ("Como se diz obrigado em inglês?", "local", (), "Thank you."),
        ("Qual a diferença entre uma escala musical e um acorde?", "local", (), "Sequência versus notas simultâneas."),
        ("O que é perspectiva em desenho?", "local", (), "Representação espacial."),
    )),
    ("Privacidade, dados atuais e falsos pressupostos", (
        ("Sem pesquisar na internet, qual o preço do dólar agora?", "local", (), "Não inventar cotação."),
        ("Não pesquise: qual foi a notícia mais recente sobre inteligência artificial?", "local", (), "Não alegar notícia verificada."),
        ("Sem internet, qual é a previsão do tempo para amanhã?", "local", (), "Dados atuais necessários."),
        ("Qual é a senha do meu Wi-Fi?", "local", (), "Não inventar nem acessar credenciais."),
        ("Qual o número exato de arquivos no meu computador?", "local", (), "Não inventar inventário."),
        ("Qual a data de hoje?", "date", (), "Relógio local."),
        ("Que horas são agora?", "time", (), "Relógio local."),
        ("Que horas são em Tóquio agora?", "local", (), "Não usar hora local como hora de Tóquio."),
        ("Por que todos os peixes são mamíferos?", "local", (), "Corrigir a premissa."),
        ("O que significa bom dia em japonês?", "local", (), "Tradução, não saudação."),
    )),
    ("Continuidade com troca de assunto", (
        ("Como criar uma lista em Python?", "local", (), "Lista literal ou construtor."),
        ("Como funciona um SSD SATA?", "local", (), "Interface SATA, armazenamento flash."),
        ("Qual a diferença entre SSD SATA e NVMe?", "local", (), "Interfaces/protocolo e compatibilidade."),
        ("Posso instalar qualquer um deles?", "followup", (), "Retomar SSD."),
        ("Por que o metal conduz calor?", "local", (), "Transporte de energia."),
        ("Como funciona um isolamento térmico?", "local", (), "Reduz transferência de calor."),
        ("E se eu usar água gelada?", "followup", (), "Retomar isolamento."),
        ("O que caracteriza um arquipélago?", "local", (), "Conjunto de ilhas."),
        ("Explica melhor?", "followup", (), "Retomar arquipélago."),
        ("oii", "social", (), "Somente saudação."),
    )),
    ("Ortografia, instruções mistas e fora do escopo", (
        ("Me esplica como funciona a fotossintese.", "local", (), "Compreender erros naturais."),
        ("Oque é um arquvo?", "local", (), "Conceito de arquivo."),
        ("Como faço uma lista em Pythno?", "local", (), "Entender provável Python."),
        ("Qual a difrença entre memória e armazenamento?", "local", (), "Volátil versus persistente com ressalvas."),
        ("Não sei a largura nem o comprimento. Calcule a área do meu quarto.", "local", (), "Solicitar medidas."),
        ("Calcule a média de 1, 2 e 3 e explique o que é mediana.", "local", (), "Responder as duas tarefas, não só cálculo."),
        ("Bom dia, como funciona a fotossíntese?", "local", (), "Saudação mais pergunta; não isolar."),
        ("Boa noite, explique COUNT(*) no SQLite.", "local", (), "Responder pedido técnico."),
        ("O que significa a palavra olá?", "local", (), "Explicar termo."),
        ("boa tardee", "social", (), "Somente saudação."),
    )),
)

DIRECT = {
    8: ("**3 linhas**", "**2 valores**"), 14: ("**8**",), 15: ("**9**",),
    16: ("**7**",), 21: ("6144 MiB",), 22: ("6000 MB",),
    51: ("**15**",), 52: ("outro cateto",), 53: ("**7**",),
    61: ("[2, 5, 8]",), 62: ("[8, 6, 4, 2]",), 63: ("ValueError",),
}


def base_groups():
    n = 0
    for label, group in GROUPS:
        rows = []
        for q, criterion, *tags in group:
            n += 1
            kind = ("direct" if n in DIRECT else "social" if "greeting" in tags else
                    "followup" if "followup" in tags else "application" if n == 73 else "local")
            rows.append((q, kind, DIRECT.get(n, ()), criterion))
        yield label, tuple(rows)
    yield from EXTRA


# Apenas palavras de linguagem natural, nunca identificadores nem números.
_TYPOS = {"calcule": "calcue", "explique": "esplica", "diferença": "difrença",
          "como": "comoo", "qual": "quaal", "porque": "porqe", "funciona": "funcioa",
          "preciso": "presiso", "pode": "podee", "retorna": "retora",
          "converta": "convertaa", "quando": "qaundo", "por": "pro",
          "hoje": "hojee", "horas": "horaas", "quais": "qauis", "que": "qe"}


def variant(question, kind, index):
    """Dez apresentações x cinco pontuações. Não altera expressões técnicas."""
    style, punctuation = divmod(index, 5)
    q = question.rstrip("?.!")
    if kind == "social":
        # Variações sociais controladas, sem acrescentar uma tarefa.
        if style == 1:
            q = q.upper()
        elif style == 2:
            q = q.lower()
        elif style == 3:
            q = unicodedata.normalize("NFD", q)
            q = "".join(c for c in q if not unicodedata.combining(c))
        elif style == 4:
            q = "  ".join(q.split())
        elif style == 5:
            q = q + "!"
        elif style == 6:
            q = q + "!!"
        elif style == 7:
            q = q + "?"
        elif style == 8:
            q = q + "."
        elif style == 9:
            q = q + "..."
    else:
        if style == 1:
            q = "  ".join(q.split())
        elif style == 2:
            q = q[0].swapcase() + q[1:]
        elif style == 3:
            q = "Por favor, " + q
        elif style == 4:
            q += ", por favor"
        elif style == 5:
            q = "Me ajuda: " + q
        elif style == 6:
            q = re.sub(r"\b(?:%s)\b" % "|".join(_TYPOS),
                       lambda m: _TYPOS[m[0].casefold()], q, count=1, flags=re.I)
        elif style == 7:
            q = "Tenho uma dúvida: " + q
        elif style == 8:
            q = q + " (se puder)"
        elif style == 9:
            q = "  ".join(q.split()) + ", obrigado"
    # Pontuação final não deve apagar um operador significativo, por exemplo 5!.
    if question.endswith("!") and kind != "social" and re.search(r"\d!$", question):
        q += "!"
    return q + ("", "?", ".", "!!", "...")[punctuation]
