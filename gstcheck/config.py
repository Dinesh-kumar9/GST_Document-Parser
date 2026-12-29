"""Settings, read from the environment or the .env file."""

import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = ROOT / "reference"
SAMPLES_DIR = ROOT / "samples"
SAMPLE_STATEMENTS_DIR = SAMPLES_DIR / "gstr2b"
SAVED_ANSWERS_PATH = SAMPLES_DIR / "saved_answers.json"
DATABASE_PATH = ROOT / "data" / "gstcheck.db"

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES_PER_BATCH = 20
MAX_PAGES = 3  # Groq accepts at most 3 images per request
AI_TIMEOUT_SECONDS = 60
MAX_AGENT_STEPS = 3


@dataclass(frozen=True)
class Settings:
    gemini_model: str
    second_reader: str  # provider:model
    demo_mode: bool
    # repr=False keeps the keys out of logs and error messages.
    gemini_api_key: str = field(repr=False)
    groq_api_key: str = field(repr=False)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        second_reader=os.getenv("SECOND_READER", "gemini:gemini-3.1-flash-lite").strip(),
        demo_mode=os.getenv("DEMO_MODE", "off").strip().lower() == "on",
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
    )


def today_in_india() -> date:
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
