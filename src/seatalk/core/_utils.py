from __future__ import annotations
from typing import Any


class Accessor:
    """Helper class to access nested dicts more cleanly."""

    def __init__(self, obj: Any):
        self._obj = obj

    def __getattr__(self, name: str) -> Accessor:
        return Accessor(self._obj[name])

    def unwrap(self) -> Any:
        return self._obj
