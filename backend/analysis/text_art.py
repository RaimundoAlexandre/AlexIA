"""Small deterministic rasterizer for isolated text-art geometry requests.

The drawing is sampled from geometry, not recalled as a canned answer.
Unrecognized shapes, mixed requests and unsupported constraints go to the model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import re
import unicodedata


def _normalized(text: str) -> str:
    value = unicodedata.normalize("NFKD", text)
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).casefold()
    value = re.sub(r"\s*/(?:no_think|think)\s*$", "", value)
    return " ".join(value.split()).strip(" ?!.,;:")


_COMMAND = re.compile(
    r"^(?:(?:agora|por favor|pf)\s*[,;:]?\s+)*"
    r"(?:(?:vc|voce)\s+)?(?:(?:consegue|pode|poderia|conseguiria)\s+)?"
    r"(?:desenh(?:e|a|ar)|fac[ao]|fazer|crie|criar|gere|gerar|monte|montar|represente|representar)\b\s*"
)
_FORMAT = re.compile(
    r"\b(?:seguindo\s+(?:o\s+)?padrao\s+(?:utf-?8|ascii)|"
    r"em\s+(?:texto(?:\s+simples)?|ascii|utf-?8|caracteres)|"
    r"(?:usando|com)\s+(?:apenas\s+)?caracteres|"
    r"arte\s+(?:ascii|textual))\b"
)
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


def is_text_art_request(question: str) -> bool:
    text = _normalized(question)
    return bool(_COMMAND.match(text) and _FORMAT.search(text))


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


def parse_drawing(question: str) -> Drawing | None:
    if len(question) > 256:
        return None
    text = _normalized(question)
    command = _COMMAND.match(text)
    if not command or not _FORMAT.search(text):
        return None
    body = _FORMAT.sub(" ", text[command.end():])
    body = " ".join(body.split()).strip(" ,")
    body = re.sub(r"^(?:(?:pra|para) mim\s+)?", "", body)
    body = re.sub(r"^(?:um\s+)?desenho\s+(?:de|do|da)\s+", "", body)
    body = re.sub(r"\s+(?:pra|para) mim$", "", body)
    match = _SHAPE.match(body)
    if not match:
        return None
    change = _parse_modifiers(body[match.end():])
    return change.apply(Drawing(match["shape"])) if change is not None else None


def parse_drawing_change(question: str) -> DrawingChange | None:
    """Only edits with no new subject; a real previous artifact is required."""
    if len(question) > 128:
        return None
    text = _normalized(question)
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


def drawing_feedback_candidate(question: str) -> bool:
    text = _normalized(question)
    return len(text) <= 110 and bool(_FEEDBACK.fullmatch(text))


def drawing_revision_anchor(previous_questions: list[str], question: str) -> int | None:
    if not drawing_feedback_candidate(question):
        return None
    for index in range(len(previous_questions) - 1, max(-1, len(previous_questions) - 3), -1):
        previous = previous_questions[index]
        if is_text_art_request(previous):
            return index
        if not drawing_feedback_candidate(previous):
            break
    return None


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
    if original is None and not (drawing_change_candidate(question) or drawing_feedback_candidate(question)):
        return None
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
        return spec if render_drawing(spec) == answer else None
    # Compatibility with a drawing saved before the typed-fence protocol.
    if original is not None and header == "```text":
        legacy = "```text\n" + render_drawing(original).partition("\n")[2]
        return original if legacy == answer else None
    return None


def change_drawing(history: list[dict] | None, question: str) -> str | None:
    change = parse_drawing_change(question)
    spec = active_drawing(history)
    if spec is None or change is None:
        return None
    return render_drawing(change.apply(spec))


def revise_active_drawing(history: list[dict] | None, question: str) -> str | None:
    spec = active_drawing(history)
    if spec is None or not drawing_feedback_candidate(question):
        return None
    if drawing_feedback_candidate(history[-2]["content"]) or (spec.explicit_rows and spec.explicit_style):
        return "Pode me mostrar uma referência em texto ou indicar o formato que você quer? Assim ajusto o desenho sem repetir a tentativa anterior."
    if not spec.explicit_style:
        return render_drawing(replace(spec, outline=not spec.outline))
    return render_drawing(replace(spec, rows=17 if spec.rows != 17 else 13))


def revise_drawing(previous_questions: list[str], question: str) -> str | None:
    anchor = drawing_revision_anchor(previous_questions, question)
    if anchor is None:
        return None
    spec = parse_drawing(previous_questions[anchor])
    if spec is None:
        return None
    # Only one automatic alternative; repeated criticism needs a concrete
    # reference. Never silently change a user-specified style or row count.
    if anchor != len(previous_questions) - 1 or (spec.explicit_rows and spec.explicit_style):
        return "Pode me mostrar uma referência em texto ou indicar o formato que você quer? Assim ajusto o desenho sem repetir a tentativa anterior."
    if not spec.explicit_style:
        revised = replace(spec, outline=not spec.outline)
    else:
        revised = replace(spec, rows=17 if spec.rows != 17 else 13)
    return render_drawing(revised)
