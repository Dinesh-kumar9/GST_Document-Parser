"""Read B: Qwen on Groq, on the free plan."""

import base64

from groq import Groq

from gstcheck.config import AI_TIMEOUT_SECONDS, MAX_PAGES
from gstcheck.files import PageImage, top_closeup
from gstcheck.models import ReadResult
from gstcheck.readers.base import PROMPT, PROMPT_VERSION, SetupError, answer_example, timed_read

CLOSEUP_NOTE = """
The last picture is an enlarged copy of the top of page 1. Use it to read small print there,
such as each GSTIN. It is not another page or another invoice.
"""


# JSON mode is the documented choice for pictures, so the shape of the answer goes in the prompt.
SHAPE_NOTE = """
Answer with one JSON object, written on one line, with exactly these keys:
{example}
Every value is text in quotes, or null. Only reverse_charge, handwritten, export_or_sez and
single_invoice are true, false or null. lines has one object for each item.
"""


class GroqReader:
    prompt_version = f"{PROMPT_VERSION}-short"  # change this when the notes or pictures here change

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise SetupError("GROQ_API_KEY is missing from your .env file.")
        self.model = model
        self._client = Groq(api_key=api_key, timeout=AI_TIMEOUT_SECONDS)

    def read(self, pages: list[PageImage]) -> ReadResult:
        return timed_read(self.model, self.prompt_version, lambda: self._ask(pages))

    def _ask(self, pages: list[PageImage]) -> tuple[str, int, int]:
        pictures = [page.jpeg for page in pages]
        # Qwen misread GSTINs on whole pages, so it also gets a close-up if there is room.
        has_closeup = len(pages) < MAX_PAGES
        if has_closeup:
            pictures.append(top_closeup(pages[0]))
        images = [
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}}
            for jpeg in pictures
        ]
        instructions = PROMPT + (CLOSEUP_NOTE if has_closeup else "") + SHAPE_NOTE.format(example=answer_example())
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
