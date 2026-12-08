import io
import json
import urllib.error

import pytest

from src.llm import ollama
from src.llm.ollama import make_ollama_generate


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def capture(monkeypatch, answer="Strengths: pace."):
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"], seen["timeout"] = request.full_url, timeout
        seen["body"] = json.loads(request.data)
        return FakeResponse(json.dumps({"response": answer}).encode())

    monkeypatch.setattr(ollama.urllib.request, "urlopen", fake_urlopen)
    return seen


def test_request_and_response(monkeypatch):
    seen = capture(monkeypatch)
    assert make_ollama_generate("m:1")("PROMPT") == "Strengths: pace."
    assert seen["url"] == "http://localhost:11434/api/generate" and seen["timeout"] == 600
    assert seen["body"] == {"model": "m:1", "prompt": "PROMPT", "stream": False,
                            "options": {"temperature": 0, "seed": 0}}


def test_response_format_is_sent_as_format(monkeypatch):
    seen = capture(monkeypatch, '{"emotion": "joy"}')
    schema = {"type": "object"}
    assert make_ollama_generate(response_format=schema)("P") == '{"emotion": "joy"}'
    assert seen["body"]["format"] == schema and seen["body"]["model"] == "llama3.1:8b"


def test_not_running(monkeypatch):
    def refuse(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

    monkeypatch.setattr(ollama.urllib.request, "urlopen", refuse)
    with pytest.raises(RuntimeError, match=r"^Ollama isn't running at http://localhost:11434/api/generate. Start it.$"):
        make_ollama_generate()("x")


def test_model_missing(monkeypatch):
    def missing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", None, io.BytesIO(b"{}"))

    monkeypatch.setattr(ollama.urllib.request, "urlopen", missing)
    with pytest.raises(RuntimeError, match=r"Model llama3.1:8b isn't installed. Run `ollama pull llama3.1:8b`, or X.$"):
        make_ollama_generate(alternative=", or X")("x")


def test_server_error_shows_its_message(monkeypatch):
    def broken(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "Internal Server Error", None,
                                     io.BytesIO(b'{"error":"model runner has unexpectedly stopped"}'))

    monkeypatch.setattr(ollama.urllib.request, "urlopen", broken)
    with pytest.raises(RuntimeError, match='HTTP 500: {"error":"model runner has unexpectedly stopped"}. Rerun.'):
        make_ollama_generate()("x")


def test_answer_without_text(monkeypatch):
    monkeypatch.setattr(ollama.urllib.request, "urlopen",
                        lambda request, timeout: FakeResponse(b'{"error": "bad"}'))
    with pytest.raises(ValueError, match="no text response"):
        make_ollama_generate()("x")
