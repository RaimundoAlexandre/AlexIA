"""Aprendizagem persistente e controlada da AlexIA."""

from backend.learning.store import (
    build_learning_context,
    ensure_learning_schema,
    record_feedback,
    record_research_event,
    record_user_observation,
)

__all__ = [
    "build_learning_context",
    "ensure_learning_schema",
    "record_feedback",
    "record_research_event",
    "record_user_observation",
]
