"""Advisory lock helpers for orchestration runtime state."""

from threading import Lock
from typing import Dict, Set


class AdvisoryLockManager:
    def __init__(self):
        self._guard = Lock()
        self._held: Set[str] = set()
        self._owners: Dict[str, str] = {}

    def acquire(self, key: str, owner: str) -> bool:
        with self._guard:
            if key in self._held:
                return False
            self._held.add(key)
            self._owners[key] = owner
            return True

    def release(self, key: str, owner: str) -> bool:
        with self._guard:
            if self._owners.get(key) != owner:
                return False
            self._owners.pop(key, None)
            self._held.discard(key)
            return True

    def is_locked(self, key: str) -> bool:
        with self._guard:
            return key in self._held
