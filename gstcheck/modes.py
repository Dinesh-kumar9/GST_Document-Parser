"""Chooses the readers: real AI, or saved answers in demo mode."""

import json
import sqlite3

from gstcheck import store
from gstcheck.config import SAMPLES_DIR, SAVED_ANSWERS_PATH, Settings
from gstcheck.models import Invoice, ReadResult
from gstcheck.readers.base import PROMPT_VERSION, Reader
from gstcheck.readers.demo import DemoReader
from gstcheck.readers.gemini import GeminiReader
from gstcheck.readers.groq import GroqReader


def is_demo(settings: Settings) -> bool:
    """Demo mode is on if it was chosen, or if either API key is missing."""
    return settings.demo_mode or not (settings.gemini_api_key and settings.groq_api_key)


def real_readers(settings: Settings) -> tuple[Reader, Reader]:
    return (
        GeminiReader(settings.gemini_api_key, settings.gemini_model),
        GroqReader(settings.groq_api_key, settings.groq_model),
    )


def demo_readers(connection: sqlite3.Connection) -> tuple[Reader, Reader]:
    """Put the saved answers and a demo client in the database."""
    saved = json.loads(SAVED_ANSWERS_PATH.read_text(encoding="utf-8"))
    for key, item in saved["answers"].items():
        for slot in ("a", "b"):
            store.save_read(connection, key, ReadResult(
                model=saved[f"model_{slot}"], prompt_version=PROMPT_VERSION, seconds=0.0,
                invoice=Invoice.model_validate(item[slot]),
            ))
    if not store.list_clients(connection):
        answers = json.loads((SAMPLES_DIR / "answers.json").read_text(encoding="utf-8"))
        store.add_client(connection, answers["client"], answers["client_gstins"])
    return DemoReader(saved["model_a"]), DemoReader(saved["model_b"])


def demo_source() -> str:
    """Say honestly where the demo answers came from."""
    return json.loads(SAVED_ANSWERS_PATH.read_text(encoding="utf-8"))["source"]
