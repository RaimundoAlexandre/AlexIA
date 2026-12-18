"""Small, validated display artifacts; the content never comes from an edit proposal.

A drawing supplied by the user is preserved as literal monospaced text.
A single colored inline span can be restyled without asking the model to
rewrite it. Other content and unsupported edits stay with the regular model.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import re
from backend.analysis.text_art import (
    _COLOR_NAMES, _normalized, _without_courtesy_suffix, parse_drawing,
    active_drawing, is_text_art_request, parse_drawing_change,
)

_PALETTE = frozenset(_COLOR_NAMES)
_ART_HEADER = re.compile(r"^\x60\x60\x60text-art-custom-([a-z]+)\n([\s\S]+)\n\x60\x60\x60$")
_INLINE = re.compile(r"^\[color=([a-z]+)\]([^\r\n]+)\[/color\]$")
_REFERENCE_INTRO = re.compile(
    r"(?:\b(?:tem|deve ter) (?:esse|este|o seguinte) (?:formato|contorno|desenho)|"
    r"\b(?:e|fica) (?:assim|deste jeito|desse jeito)|"
    r"\b(?:use|copie|reproduza|repita|considere) (?:este|esse|o seguinte) "
    r"(?:desenho|formato|modelo|arte|exemplo))\s*:?$"
)
_DISCOURSE = re.compile(r"^(?:(?:e|agora|entao|por favor|pf)\s*[,;:]?\s+)*")
_STYLE = re.compile(
    r"(?:(?:deixe|coloque|faca|ponha)\s+(?:(?:ele|ela|isso|o texto|a palavra)\s+)?)?"
    r"(?:em\s+)?(?P<style>negrito|italico|sem negrito|sem italico|sem destaque)"
    r"(?:\s*(?:,|e)?\s*(?:mantendo|mantenha|sem mudar|sem alterar)\s+(?:a )?cor)?$"
)
_EDIT_PREFIX = "ALEXIA_DISPLAY_EDIT "


def _valid_art(body: str) -> bool:
    if len(body) > 4096 or "\r" in body:
        return False
    rows = body.split("\n")
    # Only literal drawing symbols. No source code, links, prose or fences.
    return (3 <= len(rows) <= 64 and all(
        0 < len(row) <= 120 and row.strip()
        and re.fullmatch(r"[ *#@.+:=\-|/\\_()<>░▒▓█▄▀■□●○]+", row)
        for row in rows
    ) and len(set(rows)) >= 2)


@dataclass(frozen=True)
class DisplayArtifact:
    kind: str
    body: str
    color: str | None = None
    style: str | None = None

    def render(self) -> str:
        if self.kind == "drawing":
            return "```text-art-custom-" + (self.color or "none") + "\n" + self.body + "\n```"
        body = self.body
        if self.style == "bold":
            body = "**" + body + "**"
        elif self.style == "italic":
            body = "*" + body + "*"
        return "[color=" + self.color + "]" + body + "[/color]" if self.color else body


def _last_pair(history):
    if not history or len(history) < 2:
        return None
    user, assistant = history[-2:]
    if (user.get("role") == "user" and assistant.get("role") == "assistant"
            and isinstance(user.get("content"), str) and isinstance(assistant.get("content"), str)):
        return user["content"], assistant["content"]
    return None


def active_display_artifact(history) -> DisplayArtifact | None:
    pair = _last_pair(history)
    if not pair:
        return None
    question, answer = pair
    if len(answer) > 4200:
        return None
    match = _ART_HEADER.fullmatch(answer)
    if match and (match[1] == "none" or match[1] in _PALETTE) and _valid_art(match[2]):
        return DisplayArtifact("drawing", match[2], None if match[1] == "none" else match[1])
    if (is_text_art_request(question) and answer.startswith("```text\n") and answer.endswith("\n```")
            and _valid_art(answer[8:-4]) and active_drawing(history) is None):
        return DisplayArtifact("drawing", answer[8:-4])
    match = _INLINE.fullmatch(answer)
    if not match or match[1] not in _PALETTE:
        return None
    body, style = match[2], None
    if body.startswith("**") and body.endswith("**"):
        body, style = body[2:-2], "bold"
    elif body.startswith("*") and body.endswith("*"):
        body, style = body[1:-1], "italic"
    # Deliberately one literal span; no re-parsing complex Markdown or links.
    if not body.strip() or len(body) > 512 or re.search(r"[\x00-\x1f\[\]*_`~<>]", body):
        return None
    return DisplayArtifact("inline", body, match[1], style)


def supplied_drawing(question: str, history) -> DisplayArtifact | None:
    if len(question) > 4400:
        return None
    intro, sep, body = question.replace("\r\n", "\n").partition("\n")
    if not sep or not _REFERENCE_INTRO.search(_normalized(intro)):
        return None
    # A shape example is a reference only in an existing drawing exchange.
    pair = _last_pair(history)
    if not pair or not (parse_drawing(pair[0]) or is_text_art_request(pair[0])
                        or active_drawing(history) or (
                            (artifact := active_display_artifact(history)) and artifact.kind == "drawing")):
        return None
    if body.startswith("```text\n") and body.endswith("\n```"):
        body = body[8:-4]
    # Avoid strip(): indentation belongs to the drawing.
    body = body.rstrip("\n")
    return DisplayArtifact("drawing", body) if _valid_art(body) else None


def display_reply(question: str, history) -> str | None:
    reference = supplied_drawing(question, history)
    if reference:
        return reference.render()
    artifact = active_display_artifact(history)
    if artifact is None:
        return None
    change = parse_drawing_change(question)
    if change and change.change_color and change.rows is None and change.outline is None:
        return replace(artifact, color=change.color).render()
    if artifact.kind != "inline":
        return None
    match = _STYLE.fullmatch(_DISCOURSE.sub("", _without_courtesy_suffix(_normalized(question))))
    if not match:
        return None
    style = {"negrito": "bold", "italico": "italic"}.get(match["style"])
    # Removing one style must not remove a different style.
    if match["style"] == "sem negrito" and artifact.style != "bold":
        style = artifact.style
    elif match["style"] == "sem italico" and artifact.style != "italic":
        style = artifact.style
    return replace(artifact, style=style).render()


def display_edit_guidance(artifact: DisplayArtifact) -> str:
    fields = "color (paleta permitida ou null)"
    if artifact.kind == "inline":
        fields += ", style (bold, italic ou null)"
    return (
        "ARTEFATO DE EXIBIÇÃO ATIVO: " + artifact.kind + ". "
        "Somente se o usuário pedir alterar sua aparência, sem alterar seu conteúdo, "
        "responda exclusivamente ALEXIA_DISPLAY_EDIT seguido de JSON com os campos solicitados: "
        + fields + ". Preserve campos não mencionados. Em novo assunto ou pedido composto, "
        "responda normalmente. A interface suporta cores e negrito; não alegue ter visto "
        "a renderização no computador do usuário."
    )


def apply_display_edit(answer: str, artifact: DisplayArtifact) -> str:
    if not answer.startswith(_EDIT_PREFIX):
        return answer
    invalid = "Não consegui aplicar essa alteração. Qual aparência deseja manter ou mudar?"
    if len(answer) > 256:
        return invalid

    def unique(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("duplicate fields")
        return values

    try:
        fields = json.loads(answer[len(_EDIT_PREFIX):], object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return invalid
    allowed = {"color", "style"} if artifact.kind == "inline" else {"color"}
    if not isinstance(fields, dict) or not fields or set(fields) - allowed:
        return invalid
    if "color" in fields and fields["color"] is not None and (
            not isinstance(fields["color"], str) or fields["color"] not in _PALETTE):
        return invalid
    if "style" in fields and fields["style"] not in ("bold", "italic", None):
        return invalid
    return replace(artifact, **fields).render()
