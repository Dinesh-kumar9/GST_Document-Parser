"""Read B: Qwen on Groq, on the free plan."""

import base64

from groq import Groq

from gstcheck.config import AI_TIMEOUT_SECONDS
from gstcheck.files import PageImage
from gstcheck.models import ReadResult
from gstcheck.readers.base import PROMPT, SetupError, schema_text, timed_read


class GroqReader:
    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise SetupError("GROQ_API_KEY is missing from your .env file.")
        self.model = model
        self._client = Groq(api_key=api_key, timeout=AI_TIMEOUT_SECONDS)

    def read(self, pages: list[PageImage]) -> ReadResult:
        return timed_read(self.model, lambda: self._ask(pages))

    def _ask(self, pages: list[PageImage]) -> tuple[str, int, int]:
        images = [
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(page.jpeg).decode("ascii")}}
            for page in pages
        ]
        # JSON mode is the documented choice for pictures, so the schema goes in the prompt.
        instructions = f"{PROMPT}\nAnswer with one JSON object that follows this JSON schema:\n{schema_text()}"
        answer = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": instructions},
                {"role": "user", "content": [*images, {"type": "text", "text": "Copy this invoice as JSON."}]},
            ],
            response_format={"type": "json_object"},
            reasoning_effort="none",
            reasoning_format="hidden",
            temperature=0,
            max_completion_tokens=4096,
        )
        usage = answer.usage
        return (
            answer.choices[0].message.content or "",
            usage.prompt_tokens if usage else 0,
            usage.completion_tokens if usage else 0,
        )
