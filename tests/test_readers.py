"""Tests of the real reader code against a stand-in server on this computer."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import picture
from google import genai
from groq import Groq

from gstcheck.agent import GeminiAgent, ToolCall, ToolResult
from gstcheck.files import to_pages
from gstcheck.models import Invoice, InvoiceLine
from gstcheck.readers.base import QuotaError, SetupError, answer_schema
from gstcheck.readers.gemini import GeminiReader
from gstcheck.readers.groq import GroqReader


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.server.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps(self.server.answer).encode()
            self.send_response(self.server.code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.answer, server.code = [], {}, 200
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


def connect(reader, server):
    """Point a reader at the stand-in server, with no retries."""
    url = f"http://127.0.0.1:{server.server_port}"
    if isinstance(reader, GroqReader):
        reader._client = Groq(api_key="test", base_url=url, max_retries=0)
    else:
        options = {"base_url": url, "retry_options": {"attempts": 1}}
        reader._client = genai.Client(api_key="test", http_options=options)
    return reader


def gemini_answer(steps: list[dict]) -> dict:
    return {"id": "1", "status": "completed", "model": "m", "steps": steps, "created": "2026-12-29T00:00:00Z",
            "updated": "2026-12-29T00:00:00Z",
            "usage": {"total_input_tokens": 10, "total_output_tokens": 5, "total_thought_tokens": 2}}


def gemini_text(text: str) -> dict:
    return gemini_answer([{"type": "model_output", "content": [{"type": "text", "text": text}]}])


def groq_text(text: str) -> dict:
    return {"id": "1", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 7, "total_tokens": 17}}


READERS = [(GeminiReader, gemini_text), (GroqReader, groq_text)]


@pytest.mark.parametrize("kind, answer", READERS)
def test_a_good_answer_is_read(server, invoice, kind, answer):
    server.answer = answer(invoice.model_dump_json())
    result = connect(kind("key", "m"), server).read(to_pages(picture()))
    assert result.error is None and result.invoice == invoice
    assert (result.input_tokens, result.output_tokens) == (10, 7)
    sent = json.dumps(server.requests[0])
    assert "Never guess" in sent and '"m"' in sent


def test_gemini_request_has_the_schema_and_is_not_stored(server, invoice):
    server.answer = gemini_text(invoice.model_dump_json())
    connect(GeminiReader("key", "m"), server).read(to_pages(picture()))
    request = server.requests[0]
    assert request["store"] is False
    assert request["response_format"]["schema"] == answer_schema()
    parts = request["input"][0]["content"]  # the SDK wraps them in one user step
    assert [part["type"] for part in parts] == ["image", "text"]


@pytest.mark.parametrize("pages, pictures, has_note", [(1, 2, True), (2, 3, True), (3, 3, False)])
def test_groq_gets_a_closeup_when_there_is_room(server, invoice, pages, pictures, has_note):
    server.answer = groq_text(invoice.model_dump_json())
    connect(GroqReader("key", "m"), server).read(to_pages(picture()) * pages)
    system, user = server.requests[0]["messages"]
    assert [part["type"] for part in user["content"]] == ["image_url"] * pictures + ["text"]
    assert ("enlarged copy" in system["content"]) is has_note


@pytest.mark.parametrize("kind, answer", READERS)
@pytest.mark.parametrize("text", ["", "not json", '{"approved": true}', "[]"])
def test_a_badly_formed_answer_is_an_error(server, kind, answer, text):
    server.answer = answer(text)
    result = connect(kind("key", "m"), server).read(to_pages(picture()))
    assert result.invoice is None and result.error


@pytest.mark.parametrize("kind", [GeminiReader, GroqReader])
@pytest.mark.parametrize("code, expected", [(429, QuotaError), (401, SetupError), (403, SetupError), (404, SetupError)])
def test_limits_and_bad_keys_stop_the_batch(server, kind, code, expected):
    server.code, server.answer = code, {"error": {"message": "no", "code": code, "status": "X"}}
    with pytest.raises(expected):
        connect(kind("key", "m"), server).read(to_pages(picture()))


@pytest.mark.parametrize("kind", [GeminiReader, GroqReader])
def test_a_server_error_is_a_failed_read(server, kind):
    server.code, server.answer = 500, {"error": {"message": "secret details", "code": 500, "status": "X"}}
    result = connect(kind("key", "m"), server).read(to_pages(picture()))
    assert result.invoice is None and "secret" not in result.error


@pytest.mark.parametrize("kind", [GeminiReader, GroqReader])
def test_a_missing_key_is_explained(kind):
    with pytest.raises(SetupError, match="missing"):
        kind("", "m")


def test_agent_conversation(server):
    call = {"type": "function_call", "id": "c1", "name": "past_invoices", "arguments": {}}
    server.answer = gemini_answer([{"type": "thought", "signature": "c2ln"}, call])
    agent = connect(GeminiAgent("key", "m"), server)
    assert agent.start(to_pages(picture()), "hello") == [ToolCall("c1", "past_invoices", {})]
    agent.reply([ToolResult(ToolCall("c1", "past_invoices", {}), "none", picture())])
    history = server.requests[1]["input"]
    assert [step["type"] for step in history] == ["user_input", "thought", "function_call", "function_result"]
    assert history[1]["signature"] == "c2ln"  # thoughts must go back unchanged
    assert [part["type"] for part in history[3]["result"]] == ["text", "image"]


def test_groq_is_told_every_key(server, invoice):
    server.answer = groq_text(invoice.model_dump_json())
    result = connect(GroqReader("key", "m"), server).read(to_pages(picture()))
    prompt = server.requests[0]["messages"][0]["content"]
    assert all(f'"{name}"' in prompt for name in [*Invoice.model_fields, *InvoiceLine.model_fields])
    assert result.prompt_version == GroqReader.prompt_version != GeminiReader.prompt_version


def test_schema_needs_every_field_and_allows_null():
    schema = answer_schema()
    assert set(schema["required"]) == set(Invoice.model_fields)
    assert schema["additionalProperties"] is False
    assert "$ref" not in json.dumps(schema)


def test_not_found_words_become_empty():
    read = Invoice.model_validate_json('{"supplier_name": "Not found", "cgst": " ", "invoice_total": 118.5}')
    assert (read.supplier_name, read.cgst, read.invoice_total) == (None, None, "118.5")
