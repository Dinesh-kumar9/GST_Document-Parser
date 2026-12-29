"""Chooses the readers: real AI, or saved answers in demo mode."""

import json
import sqlite3

from gstcheck import store
from gstcheck.config import SAMPLES_DIR, SAVED_ANSWERS_PATH, Settings
from gstcheck.models import Invoice, ReadResult
from gstcheck.readers.base import PROMPT_VERSION, Reader, SetupError
from gstcheck.readers.demo import DemoReader
from gstcheck.readers.gemini import GeminiReader
from gstcheck.readers.groq import GroqReader


def is_demo(settings: Settings) -> bool:
    """Demo mode is on if it was chosen, or if a needed API key is missing."""
    needs_groq = settings.second_reader.startswith("groq:")
    return settings.demo_mode or not settings.gemini_api_key or (needs_groq and not settings.groq_api_key)


def make_reader(settings: Settings, name: str) -> Reader:
    """Build a reader from its provider and model, such as gemini:gemini-3.1-flash-lite."""
    provider, _, model = name.partition(":")
    if provider == "gemini" and model:
        return GeminiReader(settings.gemini_api_key, model)
    if provider == "groq" and model:
        return GroqReader(settings.groq_api_key, model)
    raise SetupError(f"Write a model as gemini:NAME or groq:NAME, not {name!r}.")


def real_readers(settings: Settings) -> tuple[Reader, Reader]:
    first = make_reader(settings, f"gemini:{settings.gemini_model}")
    second = make_reader(settings, settings.second_reader)
    if first.model == second.model:
        raise SetupError("GEMINI_MODEL and SECOND_READER must be different models, or comparing them shows nothing.")
    return first, second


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
