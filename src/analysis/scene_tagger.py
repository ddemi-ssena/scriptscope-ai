"""Tag each scene's emotion and narrative function with an LLM (Feature 3a).

Gemini by default; `--backend ollama` uses the local model instead (Feature 9).
"""
import argparse
import json
import os
import time
from collections.abc import Callable, Iterable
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
REQUEST_TIMEOUT_MS = 60_000  # one request; fail instead of hanging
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


def _label_lines(labels: dict[str, str]) -> str:
    return "\n".join(f"- {name}: {meaning}" for name, meaning in labels.items())


def build_prompt(scene: Scene) -> str:
    text = scene.text
    if len(text) > MAX_SCENE_CHARS:
        text = text[:MAX_SCENE_CHARS] + "\n" + TRUNCATION_MARKER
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
    scenes: Iterable[Scene], generate: Generate, progress: Callable[[int], None] | None = None
) -> tuple[list[SceneAnalysis], dict[str, int], dict[int, str]]:
    """Tag scenes in order. Returns analyses, counts, and failures (scene index -> message).

    Leading front matter (heading "") is skipped. A bad answer for one scene is
    recorded and the loop continues; any other error (network, auth, quota) stops it.
    `progress`, if given, receives the number of scenes sent so far after each one.
    """
    analyses: list[SceneAnalysis] = []
    failures: dict[int, str] = {}
    skipped = 0
    for scene in scenes:
        if scene.heading == "":
            skipped += 1
            continue
        try:
            analyses.append(parse_response(generate(build_prompt(scene)), scene.index))
        except TaggingError as error:
            failures[scene.index] = str(error)
        if progress:
            progress(len(analyses) + len(failures))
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


def make_gemini_generate() -> Generate:
    """Build a `generate` function backed by Gemini. Needs GEMINI_API_KEY in the environment."""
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
        response_json_schema=RESPONSE_SCHEMA,
        # Picking two labels needs little reasoning; the default level timed out (504).
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
    )

    def generate(prompt: str) -> str:
        response = client.models.generate_content(model=GEMINI_MODEL, contents=prompt, config=config)
        return response.text or ""  # no text (e.g. blocked) -> invalid JSON -> TaggingError

    return generate


def make_ollama_tag_generate() -> Generate:
    """A `generate` function backed by the local Ollama model; answers follow RESPONSE_SCHEMA."""
    return ollama.make_ollama_generate(response_format=RESPONSE_SCHEMA)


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
        help=f"tag only the first N scenes (default {DEFAULT_LIMIT})",
    )
    amount.add_argument("--all", action="store_true", help="tag every scene of the film")
    parser.add_argument("--overwrite", action="store_true", help="replace an existing output file")
    parser.add_argument("--backend", choices=BACKENDS, default="gemini",
                        help="gemini (default; API, daily quota) or ollama (local model, no quota)")
    args = parser.parse_args(argv)
    if args.limit < 1:
        parser.error("--limit must be at least 1")

    output = OUTPUT_DIR / f"{args.imdb_id}.jsonl"
    if output.exists() and not args.overwrite:
        raise FileExistsError(f"{output} already exists. Pass --overwrite to replace it.")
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
    if not args.all:
        leading = 1 if scenes and scenes[0].heading == "" else 0
        scenes = scenes[: leading + args.limit]

    if generate is None:
        if args.backend == "ollama":
            generate = make_ollama_tag_generate()
        else:
            from dotenv import load_dotenv

            load_dotenv()
            generate = make_gemini_generate()
    model = ollama.OLLAMA_MODEL if args.backend == "ollama" else GEMINI_MODEL
    total = sum(1 for scene in scenes if scene.heading)
    print(f"{title} ({args.imdb_id}): tagging {total} scenes with {args.backend} ({model})", flush=True)
    started = time.monotonic()

    def progress(done: int) -> None:
        if done % PROGRESS_EVERY == 0 and done < total:
            print(f"  {done}/{total} scenes, {(time.monotonic() - started) / done:.1f} s per scene", flush=True)

    analyses, counts, failures = tag_scenes(scenes, generate, progress)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "".join(analysis.model_dump_json() + "\n" for analysis in analyses), encoding="utf-8"
    )
    print(f"{title} ({args.imdb_id}): wrote {len(analyses)} scenes to {output}")
    for name, count in counts.items():
        print(f"  {name}: {count}")
    for scene_index, message in failures.items():
        print(f"  failed scene {scene_index}: {message}")


if __name__ == "__main__":
    main()
