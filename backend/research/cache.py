"""Bounded in-memory cache for public research evidence, not generated answers."""
import hashlib
import json
import threading
import time
from copy import deepcopy


def cache_key(provider: str, query: str, *scope: str) -> str:
    """Keep case-sensitive identifiers and execution scopes distinct."""
    encoded = json.dumps((provider, query, *scope), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def cache_allowed(topic: str, authorized: bool) -> bool:
    """Explicitly authorized queries and time-sensitive topics bypass reuse."""
    return not authorized and topic not in {"currency", "current_information"}


class ResearchCache:
    def __init__(self, *, limit: int = 128, ttl: float = 900):
        self._limit = limit
        self._ttl = ttl
        self._entries = {}
        self._lock = threading.Lock()

    def clear(self):
        with self._lock:
            self._entries.clear()

    def __len__(self):
        with self._lock:
            return len(self._entries)

    def get(self, key):
        with self._lock:
            item = self._entries.get(key)
            if item is None:
                return None
            created, result = item
            if time.monotonic() - created >= self._ttl:
                self._entries.pop(key, None)
                return None
        # Results contain mutable nested dictionaries despite a frozen dataclass.
        return deepcopy(result)

    def put(self, key, result):
        if not result.sources:
            return
        snapshot = deepcopy(result)
        with self._lock:
            now = time.monotonic()
            for expired in [k for k, (created, _) in self._entries.items()
                            if now - created >= self._ttl]:
                self._entries.pop(expired, None)
            if key not in self._entries and len(self._entries) >= self._limit:
                oldest = min(self._entries, key=lambda k: self._entries[k][0])
                self._entries.pop(oldest, None)
            self._entries[key] = (now, snapshot)
