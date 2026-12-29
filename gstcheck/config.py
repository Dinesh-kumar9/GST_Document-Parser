"""Settings, read from the environment or the .env file."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = ROOT / "reference"
SAMPLES_DIR = ROOT / "samples"
DATABASE_PATH = ROOT / "data" / "gstcheck.db"

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES_PER_BATCH = 20
MAX_AGENT_STEPS = 3


@dataclass(frozen=True)
class Settings:
    gemini_model: str
    groq_model: str
    demo_mode: bool
    # repr=False keeps the keys out of logs and error messages.
    gemini_api_key: str = field(repr=False)
    groq_api_key: str = field(repr=False)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        groq_model=os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
        demo_mode=os.getenv("DEMO_MODE", "off").strip().lower() == "on",
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
    )
