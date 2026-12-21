"""Small deterministic rasterizer for isolated text-art geometry requests.

The drawing is sampled from geometry, not recalled as a canned answer.
Unrecognized shapes, mixed requests and unsupported constraints go to the model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import json
import re
import unicodedata


def _normalized(text: str) -> str:
    value = unicodedata.normalize("NFKD", text)
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
    value = re.sub(r"\s*/(?:no_think|think)\s*$", "", value)
    return " ".join(value.split()).strip(" ?!.,;:")


# Grammar of a request, not a list of complete example sentences.
# Optional discourse, courtesy, modal and recipient slots surround an action.
# The target and ALL remaining modifiers must still be understood.
_COURTESY = r"(?:por favor|por gentileza|pfv?|se puder)"
_LEADING = re.compile(
    r"^(?:(?:agora|entao|enfim|em fim|hum+|hmm+|bom|bem|certo|vamos la|se possivel|" + _COURTESY + r")\s*[,;:]?\s+|"
    r"(?:(?:tenho|farei|vou fazer|quero fazer|gostaria de fazer)\s+(?:uma\s+)?"
    r"pergunta(?:\s+(?:simples|rapida|facil))?|uma\s+pergunta(?:\s+(?:simples|rapida|facil))?)"
    r"\s*[,;:]\s*)"
)
_TRAILING = re.compile(r"(?:\s*[,;:]\s*|\s+)" + _COURTESY + r"$")


def _without_courtesy_suffix(text: str) -> str:
    while (trailing := _TRAILING.search(text)):
        text = text[:trailing.start()].rstrip(" ?!.,;:")
    return text


_RECIPIENT = r"(?:(?:pra|para) mim|me)"
_ACTION = (
    r"(?:desenh(?:e|a|ar|asse)|fac[ao]|faz|fazer|fizesse|crie|criar|criasse|gere|gerar|gerasse|"
    r"monte|montar|montasse|represente|representar|representasse|mostre|mostrar|mostrasse|produza|produzir|produzisse)"
)
_COMMAND = re.compile(
    r"^(?:(?:eu\s+)?(?:quero|gostaria|queria|preciso)\s+(?:que\s+|de\s+)?|"
    r"(?:seria|e)\s+possivel\s+|(?:da|daria)\s+(?:para|pra)\s+)?"
    r"(?:(?:vc|voce)\s+)?(?:(?:consegue|pode|poderia|conseguiria)\s+)?"
    r"(?:" + _RECIPIENT + r"\s+)?(?P<action>" + _ACTION + r")\b\s*"
)
# A second clause may confirm execution of the SAME request, not add tasks.
# Only accept it following a capability question.
_CAPABILITY = re.compile(r"\b(?:consegue|pode|poderia|conseguiria|possivel|daria|da (?:para|pra))\b")
_CONFIRMATION = re.compile(
    r"\s*[?!.;,]\s*(?:se\s+sim|se\s+conseguir|se\s+puder)\s*[,;:]?\s+"
    r"(?:" + _RECIPIENT + r"\s+)?" + _ACTION
    + r"(?:\s+(?:isso|o desenho|a figura|o mesmo|a mesma))?"
    + r"(?:\s+" + _RECIPIENT + r")?$"
)
_FORMAT = re.compile(
    r"\b(?:seguindo\s+(?:o\s+)?padrao\s+(?:utf-?8|ascii)|"
    r"em\s+(?:(?:formato\s+de\s+)?texto(?:\s+simples)?|ascii|utf-?8|caracteres)|"
    r"(?:usando|com)\s+(?:apenas\s+)?(?:caracteres(?:\s+(?:ascii|utf-?8))?|asteriscos)|"
    r"de\s+texto|"
    r"arte\s+(?:ascii|textual))\b"
)


def _request_body(question: str) -> tuple[str, str] | None:
    if len(question) > 256 or "\x00" in question:
        return None
    # Do not interpret quoted examples, multi-line snippets or Markdown code
    # as a direct user command. Ordinary line wrapping is still accepted.
    if "```" in question:
        return None
    text = _normalized(question)
    # Bounded by the original input limit; every match consumes characters.
    while (leading := _LEADING.match(text)):
        text = text[leading.end():].lstrip()
    text = _without_courtesy_suffix(text)
    command = _COMMAND.match(text)
    if command is None:
        # An isolated indefinite noun phrase with an explicit textual medium
        # is also a natural request ("um ... em ASCII, por favor").
        # Still apply the same complete target/modifier grammar below.
        return (text, "") if re.match(r"^(?:um|uma)\s+", text) and _FORMAT.search(text) else None
    confirmation = _CONFIRMATION.search(text)
    if confirmation is not None and _CAPABILITY.search(command[0]):
        text = text[:confirmation.start()].rstrip(" ?!.,;:")
    body = text[command.end():].strip()
    # Recipient can appear before or after the shape/representation.
    body = re.sub(r"^" + _RECIPIENT + r"\s*[,;:]?\s+", "", body)
    body = re.sub(r"\s+" + _RECIPIENT + r"$", "", body)
    # In a text-only chat, a bare draw command for a supported geometric
    # shape has a textual default. The full shape/modifier grammar still
    # rejects image requests and added requirements.
    return (body, command["action"]) if (_FORMAT.search(body) or command["action"].startswith("desenh")) else None


# Shape names are parameters of one rasterizer. The entire remaining request
# must match this grammar; no extra requirement is silently dropped.
_SHAPES = ("coracao", "circulo", "losango", "triangulo", "quadrado", "retangulo", "estrela")
_SHAPE = re.compile(r"^(?:(?:um|uma|o|a)\s+)?(?P<shape>" + "|".join(_SHAPES) + r")\b")
_COLOR_NAMES = {
    "red": ("vermelho", "vermelha"), "blue": ("azul",), "green": ("verde",),
    "yellow": ("amarelo", "amarela"), "orange": ("laranja",),
    "purple": ("roxo", "roxa", "violeta"), "pink": ("rosa",),
    "cyan": ("ciano",), "teal": ("turquesa",), "lime": ("lima",),
    "white": ("branco", "branca"), "gray": ("cinza", "grey"),
    "success": (), "warning": (), "error": (), "info": (), "muted": (),
}
_COLORS = {name: color for color, names in _COLOR_NAMES.items() for name in (color, *names)}
_MOD_COLOR = re.compile(
    r"(?:(?:com (?:a )?cor|na cor|de cor|da cor|em|de|cor|para)\s+)?(?P<color>"
    + "|".join(sorted(_COLORS, key=len, reverse=True)) + r")\b"
)
_MOD_CLEAR = re.compile(r"(?:sem cor|cor padrao|na cor padrao)\b")
_MOD_OUTLINE = re.compile(r"(?:em contorno|so o contorno|apenas o contorno|contorno|vazad[oa]|sem preenchimento)\b")
_MOD_FILL = re.compile(r"(?:preenchid[oa]|com preenchimento|em preenchimento|solido|solida)\b")
_MOD_ROWS = re.compile(r"(?:com|de|para)\s+(?P<rows>\d{1,2})\s+(?:linhas|fileiras)\b")
_EDIT_PREFIX = re.compile(
    r"^(?:(?:e|agora|entao|por favor|pf)\s*[,;:]?\s+)*"
    r"(?:(?:(?:vc|voce)\s+)?(?:(?:consegue|pode|poderia|conseguiria)\s+)?"
    r"(?:desenh(?:e|a|ar)|fac[ao]|fazer|deix[ae]|deixar|coloque|colocar|"
    r"pinte|pintar|mude|mudar|troque|trocar|colora|colorir|refaca|refazer)\b\s*)?"
    r"(?:(?:o desenho|a figura|ele|ela|isso|o mesmo|a mesma)\s+)?"
)
# The fence info string carries state without a database migration or hidden
# user preference. Only supported enumerations may be decoded.
_STATE_HEADER = re.compile(
    r"^text-art-(" + "|".join(_SHAPES) + r")-(\d{1,2})-(fill|outline)-([a-z]+)-([01])([01])$"
)
_FEEDBACK = re.compile(
    r"^(?:(?:mas|ainda|na verdade)\s+)*"
    r"(?:(?:isso|isto|esse desenho|essa figura|o desenho|a figura|ele|ela)\s+"
    r"(?:(?:nao|n)\s+(?:e|parece)\s+.{1,45}|(?:ficou|esta|ta)\s+(?:muito\s+)?(?:errad[oa]|ruim|feio|feia))|"
    r"(?:(?:completamente|totalmente|muito|ainda)\s+)?(?:esta\s+|ficou\s+)?(?:errad[oa]|ruim)|"
    r"(?:nao|n)\s+(?:ficou|parece)\s+(?:bom|boa|certo|certa|correto|correta)|"
    r"(?:tente|tenta|experimente)\s+(?:de novo|novamente)|refaca(?:\s+(?:isso|o desenho|a figura))?)$"
)


@dataclass(frozen=True)
class Drawing:
    shape: str
    rows: int = 13
    outline: bool = False
    explicit_rows: bool = False
    explicit_style: bool = False
    color: str | None = None


def _shape_body(body: str) -> str:
    body = _FORMAT.sub(" ", body)
    body = " ".join(body.split()).strip(" ,")
    body = re.sub(r"^" + _RECIPIENT + r"\s*[,;:]?\s+", "", body)
    body = re.sub(r"^(?:um[ ]+)?desenho\s+(?:de|do|da)\s+", "", body)
    return re.sub(r"\s+" + _RECIPIENT + r"$", "", body)


def is_text_art_request(question: str) -> bool:
    frame = _request_body(question)
    if frame is None:
        return False
    body, action = frame
    # A generic request for prose or a table "em texto" must not get drawing
    # instructions just because a courtesy/action wrapper was recognized.
    return bool(_SHAPE.match(_shape_body(body)) or action.startswith("desenh")
                or re.match(r"^(?:um\s+)?desenho\b", body)
                or re.search(r"\barte\s+(?:ascii|textual)\b", body))


@dataclass(frozen=True)
class DrawingChange:
    outline: bool | None = None
    rows: int | None = None
    color: str | None = None
    change_color: bool = False

    def apply(self, spec: Drawing) -> Drawing:
        return replace(
            spec,
            outline=spec.outline if self.outline is None else self.outline,
            rows=spec.rows if self.rows is None else self.rows,
            color=self.color if self.change_color else spec.color,
            explicit_rows=spec.explicit_rows or self.rows is not None,
            explicit_style=spec.explicit_style or self.outline is not None,
        )


def _parse_modifiers(text: str) -> DrawingChange | None:
    """Consume the entire modifier list, rejecting unsupported/conflicting edits."""
    change = DrawingChange()
    text = text.strip()
    while text:
        match = _MOD_OUTLINE.match(text) or _MOD_FILL.match(text)
        if match:
            if change.outline is not None:
                return None
            change = replace(change, outline=bool(_MOD_OUTLINE.fullmatch(match[0])))
        elif (match := _MOD_ROWS.match(text)):
            rows = int(match["rows"])
            if change.rows is not None or not 7 <= rows <= 31:
                return None
            change = replace(change, rows=rows)
        elif (match := _MOD_CLEAR.match(text)):
            if change.change_color:
                return None
            change = replace(change, change_color=True, color=None)
        elif (match := _MOD_COLOR.match(text)):
            if change.change_color:
                return None
            change = replace(change, change_color=True, color=_COLORS[match["color"]])
        else:
            return None
        text = text[match.end():].lstrip()
        if text.startswith(","):
            text = text[1:].lstrip()
            if not text:
                return None
        if text.startswith("e "):
            text = text[2:].lstrip()
            if not text:
                return None
    return change



def colored_shape_table(question: str) -> str | None:
    """Small textual-symbol tables; do not consume additional layout requests."""
    if len(question) > 240 or "\n" in question:
        return None
    text = _without_courtesy_suffix(_normalized(question))
    match = re.fullmatch(
        r"(?:gere|crie|faca|monte) uma tabela colorida e (?:desenhe|coloque|inclua) "
        r"(.+?) (?:nessa|nesta|na) tabela,? cada (?:um|uma) (?:de|com) uma cor diferente",
        text)
    if not match:
        return None
    shapes = re.split(r"\s*,\s*|\s+e\s+", match[1])
    shapes = [re.sub(r"^(?:um|uma|o|a) ", "", shape) for shape in shapes]
    symbols = {"coracao": ("Coração", "♥"), "quadrado": ("Quadrado", "■"),
               "circulo": ("Círculo", "●"), "triangulo": ("Triângulo", "▲"),
               "losango": ("Losango", "◆"), "retangulo": ("Retângulo", "▬"),
               "estrela": ("Estrela", "★")}
    palette = ("red", "blue", "green", "yellow", "purple", "cyan", "orange")
    if not 2 <= len(shapes) <= len(palette) or len(set(shapes)) != len(shapes) or any(
            shape not in symbols for shape in shapes):
        return None
    rows = ["| Forma | Desenho |", "| --- | --- |"]
    for shape, color in zip(shapes, palette):
        name, symbol = symbols[shape]
        rows.append(f"| {name} | [color={color}]{symbol}[/color] |")
    return "\n".join(rows)


def parse_drawing(question: str) -> Drawing | None:
    frame = _request_body(question)
    if frame is None:
        return None
    body = _shape_body(frame[0])
    match = _SHAPE.match(body)
    if not match:
        return None
    modifiers = body[match.end():].lstrip()
    # An explicit color edit joined to a shape creation is still a single
    # shape request. Only consume this fully bounded color modifier.
    modifiers = re.sub(r"^(?:e )?(?:deixe|deixa|pinte|colora)[ -]?(?:o|a|ele|ela)\s+", "", modifiers)
    if modifiers.startswith(","):
        modifiers = modifiers[1:].lstrip()
    change = _parse_modifiers(modifiers)
    return change.apply(Drawing(match["shape"])) if change is not None else None


def parse_drawing_change(question: str) -> DrawingChange | None:
    """Only edits with no new subject; an adjacent art request is required."""
    if len(question) > 128:
        return None
    text = _normalized(question)
    text = _without_courtesy_suffix(text)
    # A pergunta de confirmação, separada por vírgula, não muda a operação.
    # Aceite uma transposição adjacente no verbo modal, sem alterar o texto
    # original nem fazer correção ortográfica de alvos ou valores.
    if "," in text:
        edit, suffix = text.rsplit(",", 1)
        words = suffix.strip().split()
        if len(words) == 2 and words[0] in {"vc", "voce"}:
            modal = words[1]
            modals = ("consegue", "pode", "poderia", "conseguiria")
            if any(modal == word or (len(modal) == len(word) and any(
                    modal == word[:i] + word[i+1] + word[i] + word[i+2:]
                    for i in range(len(word)-1))) for word in modals):
                text = edit.rstrip()
    # Portuguese clitic may be typed with no hyphen (deixe-o / deixeo).
    text = re.sub(r"\b(deixe|deixa|pinte|colora)[-]([oa])(?=\s)", r"\1 ele", text)
    text = re.sub(r"\b(deixe|deixa)([oa])(?=\s)", r"\1 ele", text)
    prefix = _EDIT_PREFIX.match(text)
    body = text[prefix.end():].strip() if prefix else text
    if not body:
        return None
    change = _parse_modifiers(body)
    if change is None or change == DrawingChange():
        return None
    return change


def drawing_change_candidate(question: str) -> bool:
    return parse_drawing_change(question) is not None


_CORRECTION_TARGET = re.compile(
    r"^(?:(?:nao|n|mas|na verdade)\s*[,;:]?\s+)?"
    r"(?:(?:eu\s+)?(?:falei|pedi|quis dizer|queria|solicitei)\s+|(?:nao|n)\s*[,;:]\s+)"
    r"(?:(?:um|uma|o|a)\s+)?(" + "|".join(_SHAPES) + r")$"
)


def correction_shape(question: str) -> str | None:
    if len(question) > 110:
        return None
    text = _normalized(question)
    text = _without_courtesy_suffix(text)
    match = _CORRECTION_TARGET.fullmatch(text)
    return match[1] if match is not None else None


def drawing_feedback_candidate(question: str) -> bool:
    if len(question) > 110:
        return False
    text = _without_courtesy_suffix(_normalized(question))
    return bool(_FEEDBACK.fullmatch(text) or correction_shape(question))


def drawing_revision_anchor(previous_questions: list[str], question: str) -> int | None:
    if not drawing_feedback_candidate(question):
        return None
    for index in range(len(previous_questions) - 1, max(-1, len(previous_questions) - 3), -1):
        previous = previous_questions[index]
        if parse_drawing(previous) is not None:
            return index
        if not drawing_feedback_candidate(previous):
            break
    return None


def _adjacent_questions(history: list[dict] | None) -> list[str]:
    # Do not skip unfinished users, foreign roles, or unrelated turns.
    questions = []
    tail = history or []
    for end in range(len(tail), max(1, len(tail)-4), -2):
        user, assistant = tail[end-2:end]
        if (user.get("role") != "user" or assistant.get("role") != "assistant"
                or not isinstance(user.get("content"), str)
                or not isinstance(assistant.get("content"), str)):
            break
        questions.append(user["content"])
    return list(reversed(questions))


def has_drawing_revision_context(history: list[dict] | None, question: str) -> bool:
    return drawing_feedback_candidate(question) and (
        active_drawing(history) is not None
        or drawing_revision_anchor(_adjacent_questions(history), question) is not None
    )


def _inside_polygon(x: float, y: float, vertices: tuple[tuple[float, float], ...]) -> bool:
    inside = False
    for i, (x1, y1) in enumerate(vertices):
        x2, y2 = vertices[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


_STAR = tuple(
    (radius * math.cos(math.pi / 2 + i * math.pi / 5),
     radius * math.sin(math.pi / 2 + i * math.pi / 5))
    for i in range(10) for radius in (1.0 if i % 2 == 0 else 0.44,)
)


def _inside(shape: str, x: float, y: float) -> bool:
    eps = 1e-9
    if shape == "coracao":
        return (x*x + y*y - 1)**3 - x*x*y**3 <= eps
    if shape == "circulo":
        return x*x + y*y <= 1 + eps
    if shape == "losango":
        return abs(x) + abs(y) <= 1 + eps
    if shape == "triangulo":
        return abs(x) <= (1-y)/2 + eps
    if shape in ("quadrado", "retangulo"):
        return abs(x) <= 1 + eps and abs(y) <= 1 + eps
    if shape == "estrela":
        return _inside_polygon(x, y, _STAR) or (abs(x) < eps and abs(y-1) < eps)
    raise ValueError("Forma sem geometria definida")


def render_drawing(spec: Drawing) -> str:
    # Typical monospace cells are taller than wide. Keep a bounded raster and
    # use roughly twice as many columns as rows for square physical proportions.
    rows = spec.rows
    if type(rows) is not int or not 7 <= rows <= 31:
        raise ValueError("Altura fora do intervalo suportado")
    columns = rows * (3 if spec.shape == "retangulo" else 2) - 1
    if spec.shape == "coracao":
        x_limit, top, bottom = 1.15, 1.2, -1.0
    elif spec.shape == "estrela":
        x_limit = max(abs(x) for x, _ in _STAR)
        top, bottom = max(y for _, y in _STAR), min(y for _, y in _STAR)
    else:
        x_limit, top, bottom = 1.0, 1.0, -1.0
    grid = [
        [_inside(spec.shape, -x_limit + 2*x_limit*c/(columns-1),
                 top + (bottom-top)*r/(rows-1)) for c in range(columns)]
        for r in range(rows)
    ]
    if spec.shape == "estrela":
        # Rasterize polygon edges too, so narrow tips survive low resolutions.
        points = [((x+x_limit)*(columns-1)/(2*x_limit), (top-y)*(rows-1)/(top-bottom))
                  for x, y in _STAR]
        for i, (x1, y1) in enumerate(points):
            x2, y2 = points[i-1]
            steps = max(1, math.ceil(2*max(abs(x2-x1), abs(y2-y1))))
            for step in range(steps+1):
                c = round(x1+(x2-x1)*step/steps)
                r = round(y1+(y2-y1)*step/steps)
                grid[r][c] = True

    def edge(r: int, c: int) -> bool:
        return any(not (0 <= rr < rows and 0 <= cc < columns and grid[rr][cc])
                   for rr, cc in ((r-1,c), (r+1,c), (r,c-1), (r,c+1)))
    lines = [
        "".join("*" if occupied and (not spec.outline or edge(r, c)) else " "
                for c, occupied in enumerate(row)).rstrip()
        for r, row in enumerate(grid)
    ]
    if spec.color is not None and spec.color not in _COLOR_NAMES:
        raise ValueError("Cor fora da paleta")
    header = (
        f"text-art-{spec.shape}-{spec.rows}-{'outline' if spec.outline else 'fill'}-"
        f"{spec.color or 'none'}-{int(spec.explicit_rows)}{int(spec.explicit_style)}"
    )
    return "```" + header + "\n" + "\n".join(lines) + "\n```"


def active_drawing(history: list[dict] | None) -> Drawing | None:
    """Decode only the immediately preceding, validated drawing in this chat."""
    if not history or len(history) < 2:
        return None
    user, assistant = history[-2:]
    if user.get("role") != "user" or assistant.get("role") != "assistant":
        return None
    question, answer = user.get("content"), assistant.get("content")
    if not isinstance(question, str) or not isinstance(answer, str) or len(answer) > 4096:
        return None
    original = parse_drawing(question)
    header, sep, _ = answer.partition("\n")
    if not sep or not header.startswith("```"):
        return None
    match = _STATE_HEADER.fullmatch(header[3:])
    if match:
        shape, rows, style, color, explicit_rows, explicit_style = match.groups()
        if not 7 <= int(rows) <= 31 or (color != "none" and color not in _COLOR_NAMES):
            return None
        spec = Drawing(shape, int(rows), style == "outline", explicit_rows == "1",
                       explicit_style == "1", None if color == "none" else color)
        if original is not None and spec != original:
            return None
        target = correction_shape(question)
        if target is not None and spec.shape != target:
            return None
        return spec if render_drawing(spec) == answer else None
    # Compatibility with a drawing saved before the typed-fence protocol.
    if original is not None and header == "```text":
        legacy = "```text\n" + render_drawing(original).partition("\n")[2]
        return original if legacy == answer else None
    return None


def editable_drawing(history: list[dict] | None) -> Drawing | None:
    spec = active_drawing(history)
    if spec is not None:
        return spec
    # An old model response can be malformed. Recover parameters only from the
    # last complete explicit user request, never by trusting that bad response.
    questions = _adjacent_questions(history)
    return parse_drawing(questions[-1]) if questions else None


def change_drawing(history: list[dict] | None, question: str) -> str | None:
    change = parse_drawing_change(question)
    spec = editable_drawing(history)
    if spec is None or change is None:
        return None
    return render_drawing(change.apply(spec))


# Optional semantic fallback. The model proposes a small parameter change in
# its normal response; only the application can apply it to the verified
# current artifact. No second inference or arbitrary markup.
_EDIT_RESPONSE = "ALEXIA_ART_EDIT "


def drawing_edit_guidance(spec: Drawing) -> str:
    return (
        f"ARTE TEXTUAL ATIVA: forma={spec.shape}, linhas={spec.rows}, "
        f"contorno={str(spec.outline).lower()}, cor={spec.color or 'padrao'}. "
        "Se o pedido atual for somente editar cor, altura ou contorno desta arte, "
        'responda apenas ALEXIA_ART_EDIT {"color":"green","rows":15,"outline":true} '
        "com somente os campos pedidos (o exemplo não é a intenção). "
        f"Color: {', '.join(_COLOR_NAMES)} ou null; rows: inteiro 7–31; outline: booleano. "
        "Não use o protocolo para perguntas sobre outro assunto, pedidos compostos "
        "ou restrições não suportadas; responda naturalmente nesses casos. "
        "O renderizador preserva todos os parâmetros que não forem modificados."
    )


def apply_semantic_drawing_edit(answer: str, spec: Drawing | None) -> str:
    if not answer.startswith(_EDIT_RESPONSE):
        return answer
    invalid = "Não consegui aplicar essa alteração com segurança. Qual cor, tamanho ou contorno deseja?"
    if spec is None or len(answer) > 256:
        return invalid

    def unique_fields(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Campos duplicados")
        return values

    try:
        fields = json.loads(answer[len(_EDIT_RESPONSE):], object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return invalid
    if not isinstance(fields, dict) or not fields or set(fields) - {"color", "rows", "outline"}:
        return invalid
    if "color" in fields and fields["color"] is not None and (
            not isinstance(fields["color"], str) or fields["color"] not in _COLOR_NAMES):
        return invalid
    if "rows" in fields and (type(fields["rows"]) is not int or not 7 <= fields["rows"] <= 31):
        return invalid
    if "outline" in fields and type(fields["outline"]) is not bool:
        return invalid
    change = DrawingChange(outline=fields.get("outline"), rows=fields.get("rows"),
                           color=fields.get("color"), change_color="color" in fields)
    return render_drawing(change.apply(spec))


_REFERENCE_REPLY = (
    "Pode me mostrar uma referência em texto ou indicar o formato que você quer? "
    "Assim ajusto o desenho sem repetir a tentativa anterior."
)


def revise_drawing(history: list[dict] | None, question: str) -> str | None:
    """Repair a failed model drawing or revise a verified rasterized artifact."""
    if not drawing_feedback_candidate(question):
        return None
    target = correction_shape(question)
    spec = active_drawing(history)
    if spec is not None:
        if target is not None and target != spec.shape:
            return render_drawing(replace(spec, shape=target))
        if drawing_feedback_candidate(history[-2]["content"]) or (spec.explicit_rows and spec.explicit_style):
            return _REFERENCE_REPLY
        if not spec.explicit_style:
            return render_drawing(replace(spec, outline=not spec.outline))
        return render_drawing(replace(spec, rows=17 if spec.rows != 17 else 13))

    # The old reply may be a triangle/diamond generated by Qwen even though
    # the user originally requested a heart. Trust the request, not its output.
    questions = _adjacent_questions(history)
    anchor = drawing_revision_anchor(questions, question)
    if anchor is None:
        return None
    spec = parse_drawing(questions[anchor])
    if spec is None:
        return None
    # Earlier explicit corrections may have changed the requested shape.
    for previous in questions[anchor+1:]:
        corrected = correction_shape(previous)
        if corrected is not None:
            spec = replace(spec, shape=corrected)
    if target is not None:
        spec = replace(spec, shape=target)
    if history[-1]["content"] == _REFERENCE_REPLY:
        return _REFERENCE_REPLY
    return render_drawing(spec)
