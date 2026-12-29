"""Read A: Gemini, on the free tier. (Phase 2)"""

from gstcheck.files import PageImage
from gstcheck.models import ReadResult


class GeminiReader:
    def __init__(self, api_key: str, model: str) -> None:
        self.model = model
        self._api_key = api_key

    def read(self, pages: list[PageImage]) -> ReadResult:
        raise NotImplementedError("Phase 2")
