"""Tag each scene's emotion and narrative function with an LLM (Feature 3a).

Gemini by default; `--backend ollama` uses the local model instead (Feature 9).
"""
import argparse
import importlib
import json
import math
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
from pydantic import ValidationError

from src.llm import ollama
from src.parser.moviesum_xml import parse_moviesum_xml
from src.schemas.screenplay import Scene, SceneAnalysis

# Pinned (not the "-latest" alias) so results don't change silently.
# Chosen from https://ai.google.dev/gemini-api/docs/models (December 2026).
# gemini-3.8-flash is listed for our key but every request timed out (504),
# so 3a uses gemini-3.6-flash, which answers.
GEMINI_MODEL = "gemini-3.6-flash"
API_KEY_VARIABLE = "GEMINI_API_KEY"
MAX_SCENE_CHARS = 8000
MOVIES_FILE = Path("data/processed/movies.parquet")
OUTPUT_DIR = Path("data/processed/scene_analysis")
DEFAULT_LIMIT = 5
PROGRESS_EVERY = 10  # scenes between progress lines
BACKENDS = ("gemini", "ollama")
REQUEST_TIMEOUT_MS = 120_000  # one request (a batch answers slower); fail instead of hanging
MAX_BATCH_SIZE = 20
MAX_BATCH_CHARS = 40_000  # scene text per batched request
# Retries happen in make_gemini_generate, not the SDK, so each wait is visible and
# the daily quota is never retried. A retry may still count against that quota.
TRANSIENT_WAITS = (30, 60)  # seconds before retry 1 and 2 after a 5xx or a timeout
MINUTE_RETRIES = 3  # per-minute 429s
MINUTE_WAIT_DEFAULT = 60
MINUTE_WAIT_MAX = 120
DAILY_QUOTA = "20 requests for gemini-3.6-flash"
TRUNCATION_MARKER = "[...truncated]"

EMOTIONS = {
    "anger": "annoyance, frustration, rage",
    "disgust": "revulsion, contempt",
    "fear": "nervousness, dread, terror",
    "joy": "happiness, amusement, love, relief, pride",
    "sadness": "grief, disappointment, remorse",
    "surprise": "shock, amazement, confusion",
    "neutral": "no clear emotion dominates",
}
# "Not <label>:" cues separate the pairs the 3b benchmark confused; they rely
# only on what one scene shows, since the model sees one scene at a time.
NARRATIVE_FUNCTIONS = {
    "setup": (
        "shows who the characters are, how they live, or what situation they are in, "
        "and nothing changes by the end. "
        "Not transition: it has to tell us something about the characters. "
        "Not revelation: nothing learned here changes anyone's understanding."
    ),
    "conflict": (
        "tension or opposition is the point of the scene: an argument, confrontation, "
        "refusal, threat, or obstacle a character struggles against, including an inner struggle. "
        "Not action: if the struggle is mainly physical (fighting, chasing, fleeing), choose action. "
        "Not decision: a choice one character announces and another opposes is conflict."
    ),
    "revelation": (
        "a character or the audience learns a specific new fact (news, a discovery, a diagnosis, "
        "a confession, a realization) that changes what they understand or plan. "
        "Not setup: setup shows how things already are; revelation delivers something not known before."
    ),
    "decision": (
        "a character makes a choice in this scene that changes their direction "
        "(commits, quits, refuses, picks a side). "
        "Not conflict: if the scene is mostly opposition and the choice is not its point, choose conflict."
    ),
    "action": (
        "physical activity is the main content: a fight, chase, escape, rescue, "
        "or task done under pressure. "
        "Not transition: walking, driving, or arriving with nothing at stake is transition. "
        "Not conflict: if the opposition is mainly in words, choose conflict."
    ),
    "transition": (
        "a short connective scene that moves time or place: an establishing shot, travel, "
        "an arrival, or a brief moment with little or no dialogue where the story does not move. "
        "Not setup: if it tells us who a character is or what their situation is, choose setup."
    ),
    "resolution": "a conflict or story thread is settled in this scene: won, lost, reconciled, or ended.",
}


class TaggingError(ValueError):
    """The model's answer for a scene could not be turned into a SceneAnalysis."""


class GeminiStopped(RuntimeError):
    """Gemini can't go on for now (daily quota, or repeated failures); what was tagged is kept."""


def _label_lines(labels: dict[str, str]) -> str:
    return "\n".join(f"- {name}: {meaning}" for name, meaning in labels.items())


def _scene_text(scene: Scene) -> str:
    if len(scene.text) > MAX_SCENE_CHARS:
        return scene.text[:MAX_SCENE_CHARS] + "\n" + TRUNCATION_MARKER
    return scene.text


def build_prompt(scene: Scene) -> str:
    text = _scene_text(scene)
    return (
        "You analyze one scene of a screenplay.\n\n"
        "Pick the single dominant emotion of the scene:\n"
        f"{_label_lines(EMOTIONS)}\n\n"
        "Rate its intensity from 0.0 (barely present) to 1.0 (overwhelming).\n\n"
        "Pick the scene's narrative function:\n"
        f"{_label_lines(NARRATIVE_FUNCTIONS)}\n\n"
        "Answer with only a JSON object: "
        '{"emotion": "<label>", "intensity": <number>, "narrative_function": "<label>"}\n\n'
        f"SCENE HEADING: {scene.heading}\n"
        f"SCENE TEXT:\n{text}\n"
    )


def build_batch_prompt(scenes: list[Scene]) -> str:
    """One prompt for several scenes: the same instructions and labels, given once."""
    blocks = "".join(f"SCENE {scene.index}\nSCENE HEADING: {scene.heading}\nSCENE TEXT:\n{_scene_text(scene)}\n\n"
                     for scene in scenes)
    return (
        "You analyze several scenes of a screenplay. Judge each scene on its own.\n\n"
        "For each scene, pick the single dominant emotion of that scene:\n"
        f"{_label_lines(EMOTIONS)}\n\n"
        "Rate its intensity from 0.0 (barely present) to 1.0 (overwhelming).\n\n"
        "Pick the scene's narrative function:\n"
        f"{_label_lines(NARRATIVE_FUNCTIONS)}\n\n"
        "Answer with only a JSON object holding exactly one entry per scene: "
        '{"scenes": [{"scene_index": <the number after SCENE>, "emotion": "<label>", '
        '"intensity": <number>, "narrative_function": "<label>"}]}\n\n'
        f"{blocks}"
    ).rstrip("\n") + "\n"


def parse_batch_response(text: str, scene_indexes: list[int]) -> tuple[dict[int, SceneAnalysis], dict[int, str]]:
    """Validate a batch answer. A bad entry fails only its scene; an unreadable answer fails them all."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return {}, {i: f"Scene {i}: batch response is not valid JSON: {error}" for i in scene_indexes}
    entries = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return {}, {i: f"Scene {i}: batch response has no \"scenes\" list" for i in scene_indexes}
    wanted = set(scene_indexes)
    analyses: dict[int, SceneAnalysis] = {}
    failures: dict[int, str] = {}
    seen: set[int] = set()
    for entry in entries:
        index = entry.get("scene_index") if isinstance(entry, dict) else None
        if not isinstance(index, int) or isinstance(index, bool) or index not in wanted:
            continue  # unknown scene: nothing to attach it to
        if index in seen:
            analyses.pop(index, None)
            failures[index] = f"Scene {index}: the batch answer has more than one entry for it"
            continue
        seen.add(index)
        try:
            analyses[index] = SceneAnalysis.model_validate(entry)
        except ValidationError as error:
            failures[index] = f"Scene {index}: invalid tags: {error}"
    for index in scene_indexes:
        if index not in seen:
            failures[index] = f"Scene {index}: missing from the batch answer"
    return analyses, failures


def group_batches(scenes: list[Scene], size: int) -> list[list[Scene]]:
    """Consecutive groups of at most `size` scenes and about MAX_BATCH_CHARS of text; a longer scene goes alone."""
    batches: list[list[Scene]] = []
    current: list[Scene] = []
    chars = 0
    for scene in scenes:
        length = len(_scene_text(scene))
        if current and (len(current) == size or chars + length > MAX_BATCH_CHARS):
            batches.append(current)
            current, chars = [], 0
        current.append(scene)
        chars += length
    if current:
        batches.append(current)
    return batches


def parse_response(text: str, scene_index: int) -> SceneAnalysis:
    """Validate the model's JSON answer; scene_index comes from the caller, not the model."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise TaggingError(f"Scene {scene_index}: response is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise TaggingError(f"Scene {scene_index}: response is not a JSON object")
    try:
        return SceneAnalysis.model_validate({**data, "scene_index": scene_index})
    except ValidationError as error:
        raise TaggingError(f"Scene {scene_index}: invalid tags: {error}") from error


Generate = Callable[[str], str]  # prompt -> response text; the test seam


def tag_scenes(
    scenes: Iterable[Scene], generate: Generate, progress: Callable[[int], None] | None = None,
    save: Callable[[SceneAnalysis], None] | None = None, batch_size: int = 1,
) -> tuple[list[SceneAnalysis], dict[str, int], dict[int, str]]:
    """Tag scenes in order. Returns analyses, counts, and failures (scene index -> message).

    Leading front matter (heading "") is skipped. A bad answer for one scene is
    recorded and the loop continues; any other error (network, auth, quota) stops it.
    `progress`, if given, receives the number of scenes sent so far after each one;
    `save`, if given, receives each analysis as soon as it is made. With `batch_size`
    above 1, scenes go to the model in groups (see group_batches) and the answer
    must use BATCH_RESPONSE_SCHEMA.
    """
    analyses: list[SceneAnalysis] = []
    failures: dict[int, str] = {}
    scenes = list(scenes)
    headed = [scene for scene in scenes if scene.heading != ""]
    skipped = len(scenes) - len(headed)

    def record(scene: Scene, analysis: SceneAnalysis | None, failure: str | None) -> None:
        if analysis is not None:
            analyses.append(analysis)
            if save:
                save(analysis)
        else:
            failures[scene.index] = failure or f"Scene {scene.index}: no answer"
        if progress:
            progress(len(analyses) + len(failures))

    if batch_size <= 1:
        for scene in headed:
            try:
                record(scene, parse_response(generate(build_prompt(scene)), scene.index), None)
            except TaggingError as error:
                record(scene, None, str(error))
    else:
        for batch in group_batches(headed, batch_size):
            found, failed = parse_batch_response(generate(build_batch_prompt(batch)), [s.index for s in batch])
            for scene in batch:
                record(scene, found.get(scene.index), failed.get(scene.index))
    counts = {"tagged": len(analyses), "failed": len(failures), "skipped_headless": skipped}
    return analyses, counts, failures


RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "emotion": {"type": "string", "enum": list(EMOTIONS)},
        "intensity": {"type": "number", "minimum": 0, "maximum": 1},
        "narrative_function": {"type": "string", "enum": list(NARRATIVE_FUNCTIONS)},
    },
    "required": ["emotion", "intensity", "narrative_function"],
}
BATCH_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"scene_index": {"type": "integer"}, **RESPONSE_SCHEMA["properties"]},
                "required": ["scene_index", *RESPONSE_SCHEMA["required"]],
            },
        },
    },
    "required": ["scenes"],
}


def _seconds(delay: object) -> float | None:
    match = re.fullmatch(r"(\d+(?:\.\d+)?)s", delay) if isinstance(delay, str) else None
    return float(match.group(1)) if match else None


def _timeout_errors() -> tuple[type[Exception], ...]:
    """Timeout classes of the installed HTTP libraries: google-genai 3.7 sends through httpx2, older ones httpx."""
    found = []
    for name in ("httpx", "httpx2"):
        try:
            found.append(importlib.import_module(name).TimeoutException)
        except ImportError:
            pass
    return tuple(found)


def classify_gemini_error(error: Exception) -> tuple[str, float | None]:
    """("transient" | "minute" | "daily" | "other", the server's retry delay in seconds or None)."""
    from google.genai import errors

    if isinstance(error, (errors.ServerError, *_timeout_errors())):
        return "transient", None
    if not (isinstance(error, errors.ClientError) and error.code == 429):
        return "other", None
    body = error.details.get("error", error.details) if isinstance(error.details, dict) else {}
    items = [item for item in body.get("details", []) if isinstance(item, dict)] if isinstance(body, dict) else []
    quota_ids = [str(v.get("quotaId", "")) for item in items for v in item.get("violations", []) if isinstance(v, dict)]
    delay = next((_seconds(item["retryDelay"]) for item in items if "retryDelay" in item), None)
    return ("daily" if any("PerDay" in q for q in quota_ids) else "minute"), delay


def _label(error: Exception) -> str:
    code, status = getattr(error, "code", None), getattr(error, "status", None)
    return f"{code} {status}" if code else "timeout"


def _reset_hint(delay: float | None) -> str:
    if delay is None:
        return ""
    if delay >= 3600:
        return f" (about {round(delay / 3600)}h from now)"
    return f" (about {math.ceil(delay / 60)} min from now)"


def make_gemini_generate(sleep: Callable[[float], None] = time.sleep, show: Callable[[str], None] = print,
                         schema: dict = RESPONSE_SCHEMA) -> Generate:
    """Build a `generate` function backed by Gemini. Needs GEMINI_API_KEY in the environment.

    Retries 5xx errors and timeouts twice and per-minute 429s up to three times; the daily
    quota and exhausted retries raise GeminiStopped. Other errors (400, 403) raise as they are.
    """
    api_key = os.environ.get(API_KEY_VARIABLE, "").strip()
    if not api_key:
        raise RuntimeError(
            f"{API_KEY_VARIABLE} is not set. Add it to the .env file in the repo root "
            f"({API_KEY_VARIABLE}=...) or set it in the environment."
        )
    from google import genai
    from google.genai import types

    # attempts=1 turns off the SDK's silent retries (retries are out of scope),
    # so a server error or timeout surfaces as an exception within a minute.
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    config = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=schema,
        # Picking two labels needs little reasoning; the default level timed out (504).
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
    )

    def generate(prompt: str) -> str:
        transient = minute = 0
        while True:
            try:
                response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt, config=config)
            except Exception as error:
                kind, delay = classify_gemini_error(error)
                if kind == "other":
                    raise
                if kind == "daily":
                    raise GeminiStopped(
                        f"Gemini's daily free-tier quota ({DAILY_QUOTA}) is used up. Progress is saved; "
                        f"run the same command again after the quota resets{_reset_hint(delay)}."
                    ) from error
                if kind == "transient":
                    retry, total = transient + 1, len(TRANSIENT_WAITS)
                    wait = TRANSIENT_WAITS[transient] if transient < total else None
                    transient = retry
                else:
                    retry, total = minute + 1, MINUTE_RETRIES
                    base = MINUTE_WAIT_DEFAULT if delay is None else delay + 1
                    wait = min(base, MINUTE_WAIT_MAX) if minute < total else None
                    minute = retry
                if wait is None:
                    raise GeminiStopped(
                        f"Gemini kept failing ({_label(error)}) after {total} retries. Progress is saved; "
                        "run the same command again later."
                    ) from error
                show(f"  Gemini {_label(error)}; retrying in {wait:.0f} s (retry {retry} of {total})")
                sleep(wait)
                continue
            return response.text or ""  # no text (e.g. blocked) -> invalid JSON -> TaggingError

    return generate


@contextmanager
def analysis_writer(output: Path, keep: bool) -> Iterator[Callable[[SceneAnalysis], None]]:
    """Yield a `save` that writes one SceneAnalysis line to `output`, on disk as soon as it is saved.

    `keep` appends to an existing file (repairing a cut-off last line); otherwise the file is replaced.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    keep = keep and output.exists()
    needs_newline = keep and output.stat().st_size > 0 and not output.read_bytes().endswith(b"\n")
    with output.open("a" if keep else "w", encoding="utf-8", newline="\n") as handle:
        if needs_newline:
            handle.write("\n")

        def save(analysis: SceneAnalysis) -> None:
            handle.write(analysis.model_dump_json() + "\n")
            handle.flush()

        yield save


def make_ollama_tag_generate(model: str = ollama.OLLAMA_MODEL) -> Generate:
    """A `generate` function backed by a local Ollama model; answers follow RESPONSE_SCHEMA."""
    return ollama.make_ollama_generate(model=model, response_format=RESPONSE_SCHEMA)


def main(argv: list[str] | None = None, generate: Generate | None = None) -> None:
    """Tag one film's scenes and write data/processed/scene_analysis/<imdb_id>.jsonl."""
    parser = argparse.ArgumentParser(
        prog="python -m src.analysis.scene_tagger",
        description="Tag one MovieSum film's scenes with emotion and narrative function (Gemini or local Ollama).",
    )
    parser.add_argument("imdb_id", help="film to tag, e.g. tt0134273")
    amount = parser.add_mutually_exclusive_group()
    amount.add_argument(
        "--limit", type=int, default=DEFAULT_LIMIT,
        help=f"tag only the first N scenes, or the next N untagged ones with --resume (default {DEFAULT_LIMIT})",
    )
    amount.add_argument("--all", action="store_true",
                        help="tag every scene of the film (every untagged one with --resume)")
    existing = parser.add_mutually_exclusive_group()
    existing.add_argument("--overwrite", action="store_true", help="replace an existing output file")
    existing.add_argument("--resume", action="store_true",
                          help="keep an existing output file and tag scenes it doesn't have yet")
    parser.add_argument("--backend", choices=BACKENDS, default="gemini",
                        help="gemini (default; API, daily quota) or ollama (local model, no quota)")
    parser.add_argument("--batch", type=int, default=1, metavar="N",
                        help=f"Gemini only: send up to N scenes per request (1-{MAX_BATCH_SIZE}, default 1)")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    if not 1 <= args.batch <= MAX_BATCH_SIZE:
        parser.error(f"--batch must be between 1 and {MAX_BATCH_SIZE}")
    if args.batch > 1 and args.backend != "gemini":
        parser.error("--batch works with the gemini backend only")

    output = OUTPUT_DIR / f"{args.imdb_id}.jsonl"
    if output.exists() and not (args.overwrite or args.resume):
        raise FileExistsError(f"{output} already exists. Pass --resume to tag the scenes it doesn't have yet, "
                              "or --overwrite to replace it.")
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(
            f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first."
        )
    movies = pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "script"])
    film = movies[movies["imdb_id"] == args.imdb_id]
    if film.empty:
        raise ValueError(f"No film with imdb_id {args.imdb_id!r} in {MOVIES_FILE}.")
    title = film.iloc[0]["title"]
    scenes, _ = parse_moviesum_xml(film.iloc[0]["script"])
    done: set[int] = set()
    if args.resume and output.exists():
        from src.analysis.curves import read_analyses  # imported here: curves imports this module

        done = set(read_analyses(output, {scene.index for scene in scenes if scene.heading}))
    todo = [scene for scene in scenes if scene.index not in done]
    if not args.all:  # keep front matter (skipped and counted by tag_scenes) and the first N headed scenes
        headed = [scene.index for scene in todo if scene.heading][: args.limit]
        todo = [scene for scene in todo if not scene.heading or scene.index in headed]

    if generate is None:
        if args.backend == "ollama":
            generate = make_ollama_tag_generate()
        else:
            from dotenv import load_dotenv

            load_dotenv()
            generate = make_gemini_generate(schema=BATCH_RESPONSE_SCHEMA if args.batch > 1 else RESPONSE_SCHEMA)
    model = ollama.OLLAMA_MODEL if args.backend == "ollama" else GEMINI_MODEL
    total = sum(1 for scene in todo if scene.heading)
    per_request = f", up to {args.batch} scenes per request" if args.batch > 1 else ""
    print(f"{title} ({args.imdb_id}): tagging {total} scenes with {args.backend} ({model}){per_request}", flush=True)
    started = time.monotonic()

    def progress(sent: int) -> None:
        if sent % PROGRESS_EVERY == 0 and sent < total:
            print(f"  {sent}/{total} scenes, {(time.monotonic() - started) / sent:.1f} s per scene", flush=True)

    keep = args.resume and output.exists()
    saved = 0
    with analysis_writer(output, keep) as write:

        def save(analysis: SceneAnalysis) -> None:
            nonlocal saved
            write(analysis)
            saved += 1

        try:
            analyses, counts, failures = tag_scenes(todo, generate, progress, save, args.batch)
        except GeminiStopped as stopped:
            print(f"{title} ({args.imdb_id}): stopped after saving {saved} scenes to {output}")
            print(str(stopped))
            raise SystemExit(1) from None

    print(f"{title} ({args.imdb_id}): wrote {len(analyses)} scenes to {output}"
          + (f" ({len(done) + len(analyses)} tagged in total)" if keep else ""))
    for name, count in counts.items():
        print(f"  {name}: {count}")
    for scene_index, message in failures.items():
        print(f"  failed scene {scene_index}: {message}")


if __name__ == "__main__":
    main()
