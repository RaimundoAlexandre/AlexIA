"""Per-request limit for actual model completion attempts, including failures."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class GenerationBudget:
    limit: int = 3
    _used: int = field(default=0, init=False, repr=False)

    def __post_init__(self):
        if type(self.limit) is not int or self.limit < 1:
            raise ValueError("Generation limit must be a positive integer")

    @property
    def used(self):
        return self._used

    @property
    def remaining(self):
        return max(0, self.limit - self._used)

    def consume(self):
        """Charge before issuing a completion; failed attempts also count."""
        if not self.remaining:
            return False
        self._used += 1
        return True


_active_budget: ContextVar[GenerationBudget | None] = ContextVar(
    "alexia_generation_budget", default=None
)


@contextmanager
def use_generation_budget(budget: GenerationBudget):
    token = _active_budget.set(budget)
    try:
        yield
    finally:
        _active_budget.reset(token)


def current_generation_budget():
    """Standalone provider callers retain the same bounded default."""
    budget = _active_budget.get()
    return budget if budget is not None else GenerationBudget()
