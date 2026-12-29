"""Read A: Gemini, on the free tier."""

import base64

from google import genai

from gstcheck.config import AI_TIMEOUT_SECONDS
from gstcheck.files import PageImage
from gstcheck.models import ReadResult
from gstcheck.readers.base import PROMPT, PROMPT_VERSION, SetupError, answer_schema, timed_read


def image_part(jpeg: bytes) -> dict:
    return {"type": "image", "mime_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}


def token_counts(usage: object) -> tuple[int, int]:
    """Input and output tokens. Thinking is charged as output."""
    if usage is None:
        return 0, 0
    return (
        usage.total_input_tokens or 0,
        (usage.total_output_tokens or 0) + (usage.total_thought_tokens or 0),
    )


class GeminiReader:
    prompt_version = PROMPT_VERSION

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise SetupError("GEMINI_API_KEY is missing from your .env file.")
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def read(self, pages: list[PageImage]) -> ReadResult:
        return timed_read(self.model, self.prompt_version, lambda: self._ask(pages))

    def _ask(self, pages: list[PageImage]) -> tuple[str, int, int]:
        answer = self._client.interactions.create(
            model=self.model,
            system_instruction=PROMPT,
            input=[*(image_part(page.jpeg) for page in pages), {"type": "text", "text": "Copy this invoice."}],
            response_format={"type": "text", "mime_type": "application/json", "schema": answer_schema()},
            generation_config={"thinking_level": "low"},
            store=False,
            timeout=AI_TIMEOUT_SECONDS,
        )
        return (answer.output_text or "", *token_counts(answer.usage))
