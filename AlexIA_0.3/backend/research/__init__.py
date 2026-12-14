"""Pesquisa externa da AlexIA: provedores e normalização de resultados."""

from backend.research.service import (
    ResearchError,
    infer_search_scope,
    search_web,
    should_research,
)

__all__ = [
    "ResearchError",
    "infer_search_scope",
    "search_web",
    "should_research",
]
