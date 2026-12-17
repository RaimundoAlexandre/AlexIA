"""Pure routing decisions for AlexIA's cognitive coordinator.

Phase 1 preserves the existing pipeline: no I/O, model calls or persistence.
The router owns execution, and the existing classifier owns intent analysis.
"""
from enum import Enum


class ResearchAction(str, Enum):
    NONE = "none"
    LOCAL_ONLY = "local_only"
    YOUTUBE = "youtube"
    WEB = "web"


def choose_research(*, provider, operation_mode, analysis, literal_reply):
    """Select one research route; explicit prohibition always takes precedence."""
    if provider != "local" or literal_reply or analysis.external_search_prohibited:
        return ResearchAction.NONE
    if operation_mode != "hybrid":
        if analysis.explicit_search_requested or analysis.requires_current_information:
            return ResearchAction.LOCAL_ONLY
        return ResearchAction.NONE
    if not analysis.requires_web_search:
        return ResearchAction.NONE
    if analysis.topic == "youtube_channel":
        return ResearchAction.YOUTUBE
    return ResearchAction.WEB


def should_consult_sinapse(*, enabled, provider, context_free, literal_reply,
                           learning_reply, research_attempted, referenced_context,
                           python_review, documented_migration):
    """Preserve current exclusions until paired tests establish safe expansion."""
    return bool(enabled and provider == "local" and not (
        context_free or literal_reply or learning_reply or research_attempted
        or referenced_context or python_review or documented_migration
    ))


def is_research_complement_candidate(analysis):
    """Allow only non-current, independent questions in supported intent families."""
    return bool(
        analysis.requires_web_search
        and analysis.explicit_search_requested
        and not analysis.external_search_prohibited
        and not analysis.requires_current_information
        and not analysis.requires_conversation_context
        and analysis.topic in {"general", "programming", "technical_advice", "logic", "portability"}
        and analysis.intent in {"general_question", "programming_help",
                                "technical_advice", "reasoning_problem"}
    )
