"""Pesquisa externa da AlexIA: provedores e normalização de resultados."""

from backend.research.service import (
    ResearchError,
    contains_sensitive_query,
    infer_search_scope,
    search_web,
    should_research,
)

__all__ = [
    "ResearchError",
    "contains_sensitive_query",
    "infer_search_scope",
    "search_web",
    "should_research",
]
