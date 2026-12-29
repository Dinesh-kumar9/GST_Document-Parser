"""What every AI reader must do, and the prompt they share."""

from typing import Protocol

from gstcheck.files import PageImage
from gstcheck.models import ReadResult

# Change this whenever the prompt changes, so old saved answers are not reused.
PROMPT_VERSION = "v0"

PROMPT = ""  # Phase 2


class QuotaError(Exception):
    """The free limit has run out. Stop and continue later; do not mark as failed."""


class SetupError(Exception):
    """The API key is missing or wrong."""


class Reader(Protocol):
    model: str

    def read(self, pages: list[PageImage]) -> ReadResult:
        """Read one invoice.

        Return a ReadResult with an error when the AI fails or its answer is badly
        formed. Raise QuotaError or SetupError when no invoice could be read.
        """
        ...
