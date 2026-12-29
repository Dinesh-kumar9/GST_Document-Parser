"""Read B: Qwen on Groq, on the free plan. (Phase 2)"""

from gstcheck.files import PageImage
from gstcheck.models import ReadResult


class GroqReader:
    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._api_key = api_key

    def read(self, pages: list[PageImage]) -> ReadResult:
        raise NotImplementedError("Phase 2")
