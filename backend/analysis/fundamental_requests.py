"""Small closed requests with locally verifiable facts or safe examples."""
import re
import unicodedata


def fundamental_reply(raw: str) -> tuple[str, str] | None:
    if not isinstance(raw, str) or len(raw) > 240 or "\n" in raw or "```" in raw:
        return None
    text = " ".join("".join(c for c in unicodedata.normalize("NFKD", raw)
                           if not unicodedata.combining(c)).casefold().split()).strip(" ?!.")
    text = re.sub(r"^(?:agora |por favor,? |pf,? )+", "", text)
    text = re.sub(r"(?:,? (?:por favor|pf))$", "", text)
    if re.fullmatch(r"(?:me )?(?:mostre|exiba|envie|gere|crie) (?:para mim |pra mim )?"
                    r"(?:a |uma )?(?:foto|fotografia) (?:de|do|da) [\w -]{1,90}", text) and not re.search(
                        r"\b(?:e|depois) (?:explique|pesquise|crie|escreva|analise|compare)\b", text):
        return ("photo_unavailable",
                "Não posso exibir fotos nesta instalação. A busca e exibição de fotografias ainda não estão implementadas.")
    insect = re.fullmatch(r"quantas (?:patas|pernas) (?:tem|possui) (?:uma? |a |o )?"
                         r"(formiga|abelha|mosca|mosquito|besouro|barata|borboleta|gafanhoto)", text)
    if insect:
        return ("insect_legs", f"Insetos adultos típicos, como {insect[1]}s, têm **seis patas** (três pares).")
    tools = re.fullmatch(
        r"(?:e )?quant[oa]s+ (martelos|pas|picaretas|enxadas) (?:uma |a )?formiga "
        r"(?:usa|utiliza) (?:para|pra) (?:construir|contruir|cavar) (?:a |sua |uma )?(?:toca|ninho|formigueiro)", text
    )
    if tools:
        opening = "Nenhum martelo!" if tools[1] == "martelos" else "Nenhuma ferramenta desse tipo!"
        return ("ant_tools", opening + " Formigas usam principalmente as mandíbulas "
                "para escavar, soltar e transportar material na construção do ninho.")
    # An overtake changes rank to the rank of the overtaken competitor, not
    # one position ahead of that competitor. Closed single-overtake questions.
    race = re.fullmatch(
        r"(?:se (?:eu )?|ao )(?:ultrapassar|passar) (?:o|a) "
        r"(primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa]|sext[oa]|setim[oa]|oitav[oa]|non[oa]|decim[oa]|[1-9]\d{0,2}[ºªoa]) "
        r"(?:colocad[oa]|corredor[a]?) (?:em uma corrida,? |numa corrida,? |na corrida,? |,? ?)"
        r"(?:em )?(?:qual|que) posicao (?:ficarei|fico|vou ficar|estarei)", text)
    if race:
        rank = race[1]
        if rank[-1:] in "ºªoa" and rank[:-1].isdigit():
            position = rank[:-1] + "ª"
        else:
            position = rank[:-1] + "a"
        return ("race_position", f"Você ficará na **{position} posição**, pois assume a posição de quem ultrapassou.")
    # Do not silently treat a division with no divisor as multiplication.
    if re.fullmatch(r"(?:qual (?:e )?a |calcule a )?raiz quadrada de \d+(?:[,.]\d+)? "
                    r"multiplicad[oa] (?:pela|por uma) divisao de \d+(?:[,.]\d+)?", text):
        return ("incomplete_division", "Qual é o divisor? A divisão precisa de dois números. "
                "Você quer multiplicar a raiz quadrada pelo número informado ou pelo resultado de uma divisão?")
    # An explicit proposal to put ice against electronics merits immediate
    # advice, not an experiment or an unsupported promise of cooling.
    if re.match(r"^(?:(?:e )?se (?:eu )?|(?:posso|devo) )?(?:colocar|coloco|puser|por|ponho|botar) "
                r"(?:(?:um|uma) (?:bloco|bolsa|cubo|saco) de )?gelo "
                r"(?:em cima (?:do|da)|sobre (?:o|a)|dentro (?:do|da)|no|na) "
                r"(?:pc|computador|notebook|gabinete)\b", text):
        return ("ice_on_computer", "Não coloque gelo sobre ou dentro do computador. Ele pode resfriar uma "
                "superfície, mas o gelo derrete e o frio pode provocar condensação da umidade do ar. "
                "A água pode atingir componentes, causando curtos-circuitos, corrosão e danos ao equipamento. "
                "Use refrigeração apropriada, boa ventilação e manutenção do sistema de resfriamento.")
    # A self-contained introductory template, not a substitute for arbitrary
    # GUI programs or a claim that the native window was executed here.
    if re.fullmatch(
        r"(?:(?:preciso|quero|gostaria) que (?:vc|voce) )?(?:crie|faca|gere|escreva) "
        r"(?:(?:pra|para) mim )?(?:(?:um )?codigo (?:em )?python (?:para|pra) (?:fazer|criar|montar) )?"
        r"(?:uma? )?(?:(?:interface(?: grafica)?|janela|exemplo) simples|simples (?:interface|janela|exemplo)) "
        r"(?:com|em|de|usando) tkinter", text
    ):
        return ("tkinter_example", """Exemplo de uma interface simples com Tkinter:

```python
import tkinter as tk

janela = tk.Tk()
janela.title("Minha interface")
janela.geometry("300x160")

mensagem = tk.Label(janela, text="Olá, mundo!")
mensagem.pack(pady=10)

def cumprimentar():
    mensagem.config(text="Você clicou no botão!")

tk.Button(janela, text="Clique aqui", command=cumprimentar).pack()
janela.mainloop()
```

Salve como `interface.py` e execute com o Python de desktop que tenha Tkinter instalado. O executor isolado da AlexIA não oferece janelas gráficas nativas; o código não foi executado aqui.""")
    return None
