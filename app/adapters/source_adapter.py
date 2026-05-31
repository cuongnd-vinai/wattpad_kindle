from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import StoryDocument


class SourceAdapter(ABC):
    @abstractmethod
    def fetch(self, url: str) -> StoryDocument:
        raise NotImplementedError

