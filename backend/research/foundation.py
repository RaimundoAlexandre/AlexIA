"""Conservative historical relation checks shared by retrieval and validation."""
import re

from backend.analysis.research_intent import normalize_place_text

_FOUNDATION_LOOKUP = re.compile(r"\b(?:fundad[oa]s?|fundacao)\b")
_FOUNDATION_YEAR_PATTERNS = (
    re.compile(r"\b(?:fundad[oa]s?|founded|established|fundacao(?: (?:ocorreu|foi))?)\s+"
               r"(?:em|in|no ano de)\s+(1\d{3}|20\d{2})\b"),
    re.compile(r"\b(?:fundad[oa]s?|founded) (?:por|by) [a-z]+(?: [a-z]+){0,6},? "
               r"(?:em|in) (1\d{3}|20\d{2})\b"),
    re.compile(r"\b(?:ano de fundacao|foundation year|founding year)\s*:\s*(1\d{3}|20\d{2})\b"),
    re.compile(r"\b(?:em|in) (1\d{3}|20\d{2}),? (?:[a-z]+ ){0,6}"
               r"(?:foi fundad[oa]|was founded)\b"),
)
_HISTORICAL_YEAR = r"(?<!\d)(?:1\d{3}|20\d{2})(?!\d)"


def _foundation_years(text: str) -> set[str]:
    # Markdown emphasis around a year must not bypass relation checking.
    plain = normalize_place_text(text.replace("*", "").replace("_", "").replace("`", ""))
    return {year for pattern in _FOUNDATION_YEAR_PATTERNS for year in pattern.findall(plain)}


# Opening a first restaurant is a separate historical milestone, not proof
# of the legal incorporation date of the company.
_OPENING_YEAR_PATTERNS = (
    re.compile(r"\b(?:abriu|abriram|inaugurou|inauguraram|opened) (?:[a-z]+ ){0,9}"
               r"(?:primeiro|first|original) (?:[a-z]+(?:'[a-z]+)? ){0,3}(?:restaurante|restaurant)"
               r"(?: [a-z]+){0,6} (?:em|in) (1\d{3}|20\d{2})\b"),
    re.compile(r"\b(?:em|in) (1\d{3}|20\d{2}),? (?:[a-z]+ ){0,9}"
               r"(?:abriu|abriram|inaugurou|inauguraram|opened) (?:[a-z]+ ){0,9}"
               r"(?:primeiro|first|original) (?:[a-z]+(?:'[a-z]+)? ){0,3}(?:restaurante|restaurant)\b"),
    re.compile(r"\b(?:primeiro|first|original) (?:[a-z]+(?:'[a-z]+)? ){0,3}(?:restaurante|restaurant)"
               r"(?: [a-z]+){0,5} (?:aberto|inaugurado|opened) (?:em|in) (1\d{3}|20\d{2})\b"),
)


def _opening_years(text: str) -> set[str]:
    plain = normalize_place_text(text.replace("*", "").replace("_", "").replace("`", ""))
    return {year for pattern in _OPENING_YEAR_PATTERNS for year in pattern.findall(plain)}
