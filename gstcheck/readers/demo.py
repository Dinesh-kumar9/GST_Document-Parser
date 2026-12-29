"""Demo mode: answers are already in the database, so no AI is ever called."""

from gstcheck.files import PageImage
from gstcheck.models import ReadResult
from gstcheck.readers.base import PROMPT_VERSION, SetupError


class DemoReader:
    prompt_version = PROMPT_VERSION

    def __init__(self, model: str) -> None:
        self.model = model

    def read(self, pages: list[PageImage]) -> ReadResult:
        raise SetupError("Demo mode can read only the sample invoices.")
