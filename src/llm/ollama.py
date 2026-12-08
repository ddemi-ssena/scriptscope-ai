"""A minimal client for a local Ollama server (standard library only).

Used by the Script Doctor assessment (Feature 7) and the local scene tagger
(Feature 9). Nothing is sent anywhere but localhost.
"""
import json
import urllib.error
import urllib.request
from collections.abc import Callable

OLLAMA_MODEL = "llama3.1:8b"
OLLAMA_URL = "http://localhost:11434/api/generate"
TIMEOUT_SECONDS = 600  # an 8B model on CPU can take minutes


def make_ollama_generate(model: str = OLLAMA_MODEL, url: str = OLLAMA_URL, response_format: dict | None = None,
                         alternative: str = "") -> Callable[[str], str]:
    """A prompt -> text function. `response_format` is a JSON schema the answer must follow;
    `alternative` ends each error message, e.g. ", or use --no-llm"."""

    def generate(prompt: str) -> str:
        payload = {"model": model, "prompt": prompt, "stream": False, "options": {"temperature": 0, "seed": 0}}
        if response_format is not None:
            payload["format"] = response_format
        request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise RuntimeError(f"Model {model} isn't installed. Run `ollama pull {model}`{alternative}.") from error
            detail = error.read().decode("utf-8", "replace").strip()
            raise RuntimeError(f"Ollama answered HTTP {error.code}: {detail or error.reason}. "
                               f"Rerun{alternative}.") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Ollama isn't running at {url}. Start it{alternative}.") from error
        if not isinstance(data, dict) or not isinstance(data.get("response"), str):
            raise ValueError("Ollama's answer has no text response.")
        return data["response"]

    return generate
