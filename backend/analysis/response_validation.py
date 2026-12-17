"""Validate research citation identifiers without rewriting delimited code."""
import re
from enum import Enum

_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})([^\r\n]*)$")
_TICKS = re.compile(r"`+")
_CITATION = re.compile(r"\[\[SRC:([A-Za-z0-9_-]{1,32})\]\]|\[(\d{1,3})\]")


def _inline_regions(text):
    """Pair equal-length backtick runs in linear time; keep code spans intact."""
    runs = list(_TICKS.finditer(text))
    next_equal = [None] * len(runs)
    last = {}
    for index in range(len(runs) - 1, -1, -1):
        length = len(runs[index].group())
        next_equal[index] = last.get(length)
        last[length] = index
    cursor = index = 0
    while index < len(runs):
        end_index = next_equal[index]
        if end_index is None:
            index += 1
            continue
        start, end = runs[index].start(), runs[end_index].end()
        if start > cursor:
            yield False, text[cursor:start]
        yield True, text[start:end]
        cursor, index = end, end_index + 1
    if cursor < len(text):
        yield False, text[cursor:]


def _markdown_regions(text):
    """Keep fenced blocks (including unfinished ones) outside citation processing."""
    prose = []
    fence = None
    for line in text.splitlines(keepends=True):
        marker = _FENCE.fullmatch(line.rstrip("\r\n"))
        if fence is not None:
            yield True, line
            if (marker and marker.group(1)[0] == fence[0]
                    and len(marker.group(1)) >= len(fence) and not marker.group(2).strip()):
                fence = None
        elif marker:
            if prose:
                yield from _inline_regions("".join(prose))
                prose.clear()
            fence = marker.group(1)
            yield True, line
        else:
            prose.append(line)
    if prose:
        yield from _inline_regions("".join(prose))


def normalize_citation_text(answer: str, source_numbers: dict[str, int]) -> tuple[str, int, int]:
    """Resolve web citations in prose; preserve code and unrelated whitespace.

    This checks identifier integrity, not the factual accuracy of claims.
    """
    valid = removed = 0
    output = []
    for protected, part in _markdown_regions(answer):
        if protected:
            output.append(part)
            continue
        cursor = 0
        for match in _CITATION.finditer(part):
            prefix = part[cursor:match.start()]
            number = source_numbers.get(match.group(1))
            if number is not None:
                output.extend((prefix, f"[{number}]"))
                valid += 1
            else:
                # Remove only the space adjacent to a discarded marker, never
                # collapse indentation or newlines elsewhere in the answer.
                following = part[match.end():match.end() + 1]
                if prefix.endswith(" ") and (not following or following in " \t\r\n,.;!?"):
                    prefix = prefix[:-1]
                output.append(prefix)
                removed += 1
            cursor = match.end()
        output.append(part[cursor:])
    return "".join(output), valid, removed


class ValidationAction(str, Enum):
    NOT_APPLICABLE = "not_applicable"
    ACCEPT = "accept"
    WARN = "warn"
    RETRY = "retry"
    WITHHOLD = "withhold"


def choose_python_validation_action(*, blocks: int, has_issues: bool,
                                    repairable: bool, must_withhold: bool,
                                    retry_available: bool) -> ValidationAction:
    """Classify the existing validator's findings without a new inference."""
    if not blocks:
        return ValidationAction.NOT_APPLICABLE
    if not has_issues:
        return ValidationAction.ACCEPT
    if repairable and retry_available:
        return ValidationAction.RETRY
    if must_withhold:
        return ValidationAction.WITHHOLD
    return ValidationAction.WARN
