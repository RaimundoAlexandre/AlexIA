"""Shared precedence rules for conversation-memory projection and persistence."""


def accepts_memory_update(*, previous_id, previous_role, incoming_id,
                          incoming_role, incoming_origin, incoming_status,
                          current_message=False):
    """A repeated suggestion cannot undo an explicit user decision.

    Message IDs establish order within a conversation. Only the current user
    input (not yet assigned a source ID in the prompt projection) may replace
    a sourced record without an ID. Explicit newer user decisions still win.
    """
    if previous_id is not None:
        if incoming_id is None:
            if not (current_message and incoming_role == "user"):
                return False
        elif incoming_id < previous_id:
            return False
    if (previous_role == "user" and incoming_role == "assistant"
            and incoming_origin == "assistant" and incoming_status == "pending"):
        return False
    return True
