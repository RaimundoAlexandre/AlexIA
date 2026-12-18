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
_SHAPE = re.compile(
    r"^(?:(?:um|uma|o|a)\s+)?"
    r"(?P<shape>coracao|circulo|losango|triangulo|quadrado|retangulo|estrela)"
    r"(?P<style>\s+(?:preenchid[oa]|vazad[oa]|em contorno|so o contorno))?"
    r"(?:\s+(?:com|de)\s+(?P<rows>\d{1,2})\s+(?:linhas|fileiras))?$"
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


def is_text_art_request(question: str) -> bool:
    text = _normalized(question)
    return bool(_COMMAND.match(text) and _FORMAT.search(text))


def parse_drawing(question: str) -> Drawing | None:
    text = _normalized(question)
    command = _COMMAND.match(text)
    if not command or not _FORMAT.search(text):
        return None
    body = _FORMAT.sub(" ", text[command.end():])
    body = " ".join(body.split()).strip(" ,")
    body = re.sub(r"^(?:(?:pra|para) mim\s+)?", "", body)
    body = re.sub(r"^(?:um\s+)?desenho\s+(?:de|do|da)\s+", "", body)
    body = re.sub(r"\s+(?:pra|para) mim$", "", body)
    match = _SHAPE.fullmatch(body)
    if not match:
        return None
    rows = int(match["rows"]) if match["rows"] else 13
    if not 7 <= rows <= 31:
        return None
    style = (match["style"] or "").strip()
    return Drawing(match["shape"], rows, style.startswith("vazad") or "contorno" in style,
                   match["rows"] is not None, bool(style))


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
    return "```text\n" + "\n".join(lines) + "\n```"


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
