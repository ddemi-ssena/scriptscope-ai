"""Emotion benchmark (Feature 3b): sample scenes, hand-label them, tag them, score agreement.

Usage: python -m src.benchmark.emotion_benchmark {sample,label,tag,report} [--backend ollama|transformer]

Gemini tags and their report live in model_tags.jsonl and report.md; the local
Ollama tagger (Feature 9) writes model_tags.ollama.jsonl and report.ollama.md, and
`--ollama-model NAME` (Feature 11c) writes model_tags.ollama-<name slug>.jsonl and
report.ollama-<name slug>.md for any model other than the default;
Gemini with several scenes per request (`tag --batch N`) writes model_tags.batch.jsonl
and report.batch.md. The local transformer emotion classifier (Feature 11a) tags
emotion only, into model_tags.transformer.jsonl and report.transformer.md.
"""
import argparse
import random
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, get_args

import pandas as pd
from pydantic import BaseModel, ValidationError

from src.analysis.emotion_classifier import EMOTION_MODEL, classify_scene, make_transformer_classify
from src.analysis.scene_tagger import (BACKENDS, BATCH_RESPONSE_SCHEMA, GEMINI_MODEL, MAX_BATCH_SIZE,
                                       GeminiStopped, Generate, group_batches, make_gemini_generate,
                                       make_ollama_tag_generate, tag_scenes)
from src.benchmark.labeler import Ask, Show, run_labeler
from src.benchmark.metrics import accuracy, cohen_kappa, confusion
from src.llm.ollama import OLLAMA_MODEL
from src.parser.moviesum_xml import parse_moviesum_xml
from src.schemas.benchmark import BenchmarkScene, EmotionTag, HandLabel, ModelTag
from src.schemas.screenplay import Emotion, NarrativeFunction, Scene

SAMPLE_SIZE = 60
SAMPLE_SEED = 3
MOVIES_FILE = Path("data/processed/movies.parquet")
BENCHMARK_DIR = Path("data/processed/benchmark")
COMMAND = "python -m src.benchmark.emotion_benchmark"
# Gemini free tier allows 5 requests per minute; 13 s apart stays under it.
REQUEST_PAUSE_SECONDS = 13
TRANSFORMER = "transformer"
BENCHMARK_BACKENDS = BACKENDS + (TRANSFORMER,)
Sleep = Callable[[float], None]


def _path(name: str) -> Path:
    return BENCHMARK_DIR / name  # resolved at call time so tests can point it elsewhere


def _backend_file(stem: str, suffix: str, backend: str) -> Path:
    """Gemini keeps the original names; other backends get their own files."""
    return _path(f"{stem}{suffix}" if backend == "gemini" else f"{stem}.{backend}{suffix}")


def _ollama_files(model: str) -> str:
    """The file infix for an Ollama model: "ollama" for the default, "ollama-<slug>" otherwise."""
    if model == OLLAMA_MODEL:
        return "ollama"
    return "ollama-" + re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")


def draw_sample(movies: pd.DataFrame, size: int, seed: int) -> list[BenchmarkScene]:
    """One random non-headless scene from each of `size` random films; reproducible per seed."""
    rng = random.Random(seed)
    films = list(movies.sort_values("imdb_id").itertuples(index=False))
    rng.shuffle(films)
    picked: list[BenchmarkScene] = []
    for film in films:
        if len(picked) == size:
            break
        scenes, _ = parse_moviesum_xml(film.script)
        taggable = [scene for scene in scenes if scene.heading]
        if not taggable:
            continue
        scene = rng.choice(taggable)
        picked.append(
            BenchmarkScene(
                sample_id=len(picked) + 1, imdb_id=film.imdb_id, title=film.title,
                scene_index=scene.index, heading=scene.heading, text=scene.text,
            )
        )
    if len(picked) < size:
        raise ValueError(f"Only {len(picked)} films have a taggable scene; the sample needs {size}.")
    return picked


def read_records[M: BaseModel](path: Path, model: type[M], known_ids: set[int] | None = None) -> list[M]:
    """Validate every line; a bad line, duplicate sample_id, or unknown id fails loudly."""
    if not path.exists():
        return []
    records: list[M] = []
    seen: set[int] = set()
    # Split on "\n" only: splitlines() also breaks on U+2028/U+2029/U+0085, which
    # model_dump_json() leaves raw inside strings.
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()  # the empty piece after the final newline
    for number, line in enumerate(lines, start=1):
        try:
            record = model.model_validate_json(line)
        except ValidationError as error:
            raise ValueError(f"{path}:{number}: invalid {model.__name__}: {error}") from error
        sample_id = record.sample_id
        if sample_id in seen:
            raise ValueError(f"{path}:{number}: duplicate sample_id {sample_id}")
        if known_ids is not None and sample_id not in known_ids:
            raise ValueError(f"{path}:{number}: sample_id {sample_id} is not in the sample")
        seen.add(sample_id)
        records.append(record)
    return records


def append_record(handle: IO[str], record: BaseModel) -> None:
    handle.write(record.model_dump_json() + "\n")
    handle.flush()  # each answer is on disk before the next question


def _open_append(path: Path) -> IO[str]:
    """Open for append only (saved work is never rewritten), starting on a fresh line."""
    needs_newline = path.exists() and path.stat().st_size > 0 and _last_byte(path) != b"\n"
    handle = path.open("a", encoding="utf-8", newline="\n")
    if needs_newline:  # a hand edit or cut-off write left no final newline
        handle.write("\n")
        handle.flush()
    return handle


def _last_byte(path: Path) -> bytes:
    with path.open("rb") as handle:
        handle.seek(-1, 2)
        return handle.read(1)


def load_sample() -> list[BenchmarkScene]:
    path = _path("sample.jsonl")
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `{COMMAND} sample` first.")
    return read_records(path, BenchmarkScene)


def cmd_sample(show: Show) -> None:
    path = _path("sample.jsonl")
    if path.exists():
        raise FileExistsError(f"{path} already exists; labels depend on it, so it is never overwritten.")
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    movies = pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "script"])
    sample = draw_sample(movies, SAMPLE_SIZE, SAMPLE_SEED)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:  # "x": fail rather than overwrite
        for scene in sample:
            handle.write(scene.model_dump_json() + "\n")
    show(f"Wrote {len(sample)} scenes to {path}")


def cmd_label(ask: Ask, show: Show) -> None:
    sample = load_sample()
    path = _path("labels.jsonl")
    labels = read_records(path, HandLabel, {scene.sample_id for scene in sample})
    with _open_append(path) as handle:
        counts = run_labeler(
            sample, {label.sample_id for label in labels},
            save=lambda label: append_record(handle, label), ask=ask, show=show,
        )
    show(f"Labeled this session: {counts['labeled']}, skipped: {counts['skipped']}, "
         f"remaining: {counts['remaining']}")


def _tag_with_transformer(sample: list[BenchmarkScene], limit: int | None, show: Show) -> None:
    """Emotion-only tags from the local classifier; no pauses, no API."""
    path = _backend_file("model_tags", ".jsonl", TRANSFORMER)
    tags = read_records(path, EmotionTag, {scene.sample_id for scene in sample})
    tagged_ids = {tag.sample_id for tag in tags}
    remaining = [scene for scene in sample if scene.sample_id not in tagged_ids][:limit]
    classify = make_transformer_classify() if remaining else None
    started = time.perf_counter()
    with _open_append(path) as handle:
        for scene in remaining:
            emotion, score = classify_scene(scene.text, classify)
            append_record(handle, EmotionTag(sample_id=scene.sample_id, emotion=emotion, intensity=score))
    seconds = time.perf_counter() - started
    show(f"Tagged this run: {len(remaining)}, failed: 0, already tagged: {len(tagged_ids)}, "
         f"remaining: {len(sample) - len(tagged_ids) - len(remaining)}")
    if remaining:
        show(f"Classifier time: {seconds:.1f}s, {seconds / len(remaining):.2f}s per scene (model load included)")


def cmd_tag(generate: Generate | None, show: Show, sleep: Sleep | None = None, backend: str = "gemini",
            limit: int | None = None, batch: int = 1, ollama_model: str = OLLAMA_MODEL) -> None:
    sleep = sleep or time.sleep  # looked up per call so it can be replaced in tests
    sample = load_sample()
    if backend == TRANSFORMER:
        _tag_with_transformer(sample, limit, show)
        return
    files = "batch" if batch > 1 else _ollama_files(ollama_model) if backend == "ollama" else backend
    path = _backend_file("model_tags", ".jsonl", files)
    tags = read_records(path, ModelTag, {scene.sample_id for scene in sample})
    tagged_ids = {tag.sample_id for tag in tags}
    remaining = [scene for scene in sample if scene.sample_id not in tagged_ids][:limit]
    if remaining and generate is None:
        if backend == "ollama":
            generate = make_ollama_tag_generate(ollama_model)
        else:
            from dotenv import load_dotenv

            load_dotenv()
            # fails on a missing key before any request
            generate = make_gemini_generate(sleep, show, BATCH_RESPONSE_SCHEMA) if batch > 1 \
                else make_gemini_generate(sleep, show)
    tagged = 0
    failures: dict[int, str] = {}
    stopped: GeminiStopped | None = None
    if batch > 1:  # sample scenes come from different films, so a batch numbers them by sample_id
        groups = group_batches([Scene(index=s.sample_id, heading=s.heading, text=s.text) for s in remaining], batch)
        sample_ids = [{scene.index: scene.index for scene in group} for group in groups]
    else:  # one request per scene, numbered as in its film
        groups = [[Scene(index=s.scene_index, heading=s.heading, text=s.text)] for s in remaining]
        sample_ids = [{s.scene_index: s.sample_id} for s in remaining]
    with _open_append(path) as handle:
        for position, (group, ids) in enumerate(zip(groups, sample_ids)):
            if position and backend == "gemini":
                sleep(REQUEST_PAUSE_SECONDS)  # Gemini's per-minute quota; none before the first request
            try:
                analyses, _, group_failures = tag_scenes(group, generate, batch_size=batch)
            except GeminiStopped as error:  # daily quota or repeated failures; saved tags stay
                stopped = error
                break
            for analysis in analyses:
                fields = analysis.model_dump(exclude={"scene_index"})
                append_record(handle, ModelTag(sample_id=ids[analysis.scene_index], **fields))
                tagged += 1
            failures.update({ids[index]: message for index, message in group_failures.items()})
    show(f"Tagged this run: {tagged}, failed: {len(failures)}, already tagged: {len(tagged_ids)}, "
         f"remaining: {len(sample) - len(tagged_ids) - tagged}")
    for sample_id, message in failures.items():
        show(f"  failed sample {sample_id}: {message}")
    if stopped:
        show(str(stopped))
        raise SystemExit(1)


def _kappa_text(value: float | None) -> str:
    return "n/a (one label dominates both sides)" if value is None else f"{value:.3f}"


def _section(name: str, pairs: list[tuple[str, str]], labels: tuple[str, ...]) -> list[str]:
    table = confusion(pairs, labels)
    lines = [
        f"## {name}", "",
        f"- Scored pairs: {len(pairs)}",
        f"- Accuracy: {accuracy(pairs):.3f}",
        f"- Cohen's kappa: {_kappa_text(cohen_kappa(pairs))}", "",
        "| human \\ model | " + " | ".join(labels) + " |",
        "|---" * (len(labels) + 1) + "|",
    ]
    lines += [f"| {human} | " + " | ".join(str(row[model]) for model in labels) + " |"
              for human, row in table.items()]
    return lines + [""]


def build_report(sample: list[BenchmarkScene], labels: list[HandLabel], tags: list[ModelTag] | list[EmotionTag],
                 tagger: str | None = None) -> str:
    """Score labeled, non-skipped scenes that also have a model tag; `tagger` names a non-default tagger."""
    tag_by_id = {tag.sample_id: tag for tag in tags}
    scored = [(label, tag_by_id[label.sample_id]) for label in labels
              if not label.skipped and label.sample_id in tag_by_id]
    skipped = sum(label.skipped for label in labels)
    lines = [
        "# Emotion benchmark report", "",
        *([f"- Tagger: {tagger}"] if tagger else []),
        f"- Sampled: {len(sample)}",
        f"- Labeled: {len(labels) - skipped}",
        f"- Skipped: {skipped}",
        f"- Not yet labeled: {len(sample) - len(labels)}",
        f"- Not yet tagged: {len(sample) - len(tags)}", "",
    ]
    if not scored:
        return "\n".join(lines + ["Nothing to score yet: no scene has both a hand label and a model tag.", ""])
    lines += _section("Emotion", [(h.emotion, m.emotion) for h, m in scored], get_args(Emotion))
    if all(isinstance(m, ModelTag) for _, m in scored):
        lines += _section("Narrative function",
                          [(h.narrative_function, m.narrative_function) for h, m in scored],
                          get_args(NarrativeFunction))
    else:
        lines += ["Narrative function: not tagged by this backend.", ""]
    return "\n".join(lines)


def cmd_report(show: Show, backend: str = "gemini", batch: bool = False, ollama_model: str = OLLAMA_MODEL) -> None:
    sample = load_sample()
    ids = {scene.sample_id for scene in sample}
    files = "batch" if batch else _ollama_files(ollama_model) if backend == "ollama" else backend
    tagger = (f"{GEMINI_MODEL}, several scenes per request" if batch
              else f"ollama ({ollama_model})" if backend == "ollama"
              else f"{TRANSFORMER} ({EMOTION_MODEL})" if backend == TRANSFORMER else None)
    record = EmotionTag if backend == TRANSFORMER else ModelTag
    report = build_report(
        sample,
        read_records(_path("labels.jsonl"), HandLabel, ids),
        read_records(_backend_file("model_tags", ".jsonl", files), record, ids),
        tagger=tagger,
    )
    show(report)
    _backend_file("report", ".md", files).write_text(report, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None, generate: Generate | None = None,
         ask: Ask = input, show: Show = print, sleep: Sleep | None = None) -> None:
    parser = argparse.ArgumentParser(prog=COMMAND, description="Benchmark the scene tagger against hand labels.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample", help=f"draw {SAMPLE_SIZE} scenes, one per film (never overwrites)")
    commands.add_parser("label", help="hand-label the sample in the terminal (resumable)")
    tag = commands.add_parser(
        "tag", help=f"tag the sample with Gemini, {REQUEST_PAUSE_SECONDS}s apart (resumable; calls the API), "
                    "or locally with --backend ollama|transformer into model_tags.<backend>.jsonl"
    )
    report = commands.add_parser("report", help="score agreement and write report.md "
                                                "(report.<backend>.md with --backend ollama|transformer)")
    for command in (tag, report):
        command.add_argument("--backend", choices=BENCHMARK_BACKENDS, default="gemini",
                             help="which tagger's tags (default gemini)")
        command.add_argument("--ollama-model", default=OLLAMA_MODEL, metavar="NAME",
                             help=f"with --backend ollama: the local model (default {OLLAMA_MODEL}); "
                                  "other models get their own files")
    tag.add_argument("--limit", type=int, help="tag at most N remaining scenes (e.g. to fit the daily quota)")
    tag.add_argument("--batch", type=int, default=1, metavar="N",
                     help=f"Gemini only: up to N scenes per request (1-{MAX_BATCH_SIZE}) into model_tags.batch.jsonl")
    report.add_argument("--batch", action="store_true", help="score model_tags.batch.jsonl into report.batch.md")
    args = parser.parse_args(argv)
    if args.command == "tag" and args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.command == "tag" and not 1 <= args.batch <= MAX_BATCH_SIZE:
        parser.error(f"--batch must be between 1 and {MAX_BATCH_SIZE}")
    batching = args.batch > 1 if args.command == "tag" else getattr(args, "batch", False) is True
    if batching and args.backend != "gemini":
        parser.error("--batch works with the gemini backend only")
    if args.command in ("tag", "report") and args.ollama_model != OLLAMA_MODEL and args.backend != "ollama":
        parser.error("--ollama-model works with --backend ollama only")
    if args.command == "sample":
        cmd_sample(show)
    elif args.command == "label":
        cmd_label(ask, show)
    elif args.command == "tag":
        cmd_tag(generate, show, sleep, args.backend, args.limit, args.batch, args.ollama_model)
    else:
        cmd_report(show, args.backend, args.batch, args.ollama_model)


if __name__ == "__main__":
    main()
