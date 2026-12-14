"""Pesquisa externa da AlexIA: provedores e normalização de resultados."""

from backend.research.service import (
    ResearchError,
    classify_research_category,
    contains_sensitive_query,
    enrich_research_results,
    infer_search_scope,
    search_web,
    should_research,
)

__all__ = [
    "ResearchError",
    "classify_research_category",
    "contains_sensitive_query",
    "enrich_research_results",
    "infer_search_scope",
    "search_web",
    "should_research",
]
