"""Tests of how the two readers are chosen from the settings."""

import pytest

from gstcheck.config import Settings
from gstcheck.modes import is_demo, real_readers
from gstcheck.readers.base import SetupError
from gstcheck.readers.gemini import GeminiReader
from gstcheck.readers.groq import GroqReader

QWEN = "groq:qwen/qwen3.8-27b"


def test_two_gemini_models_need_only_the_gemini_key():
    settings = Settings("model-a", "gemini:model-b", False, "key", "")
    assert not is_demo(settings)
    first, second = real_readers(settings)
    assert (first.model, second.model) == ("model-a", "model-b")
    assert isinstance(first, GeminiReader) and isinstance(second, GeminiReader)


def test_a_groq_second_reader_needs_the_groq_key():
    assert is_demo(Settings("model-a", QWEN, False, "key", ""))
    settings = Settings("model-a", QWEN, False, "key", "key-b")
    assert not is_demo(settings)
    second = real_readers(settings)[1]
    assert isinstance(second, GroqReader) and second.model == "qwen/qwen3.8-27b"


def test_demo_mode_without_a_gemini_key_or_when_chosen():
    assert is_demo(Settings("model-a", "gemini:model-b", False, "", "key-b"))
    assert is_demo(Settings("model-a", "gemini:model-b", True, "key", "key-b"))


@pytest.mark.parametrize("second", ["gemini:model-a", "model-b", "gemini:", "other:model-b", ""])
def test_a_wrong_second_reader_is_explained(second):
    with pytest.raises(SetupError, match="different models|gemini:NAME"):
        real_readers(Settings("model-a", second, False, "key", "key-b"))
