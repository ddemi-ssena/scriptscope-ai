"""Script Doctor: run one screenplay through every analysis tool and write a coverage report (Feature 7).

A fixed pipeline, not a model-driven loop: parser, pacing and emotion curves,
character graph, reception baseline and similar-film RAG run in order, then a
local Ollama model writes a short assessment from the computed facts. A draft
(--file) can first have its scenes tagged (Feature 13a) into its report folder,
never the corpus tag folder. Scene text leaves the machine only with
`--tagger gemini`.

Usage:
  python -m src.report.coverage report <imdb_id> [--no-llm]
  python -m src.report.coverage report --file <draft.txt> [--no-llm] [--tagger none|ollama|gemini]
"""
import argparse
import functools
import re
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from src.analysis.character_graph import build_graph, draw_graph, graph_metrics, merge_voice_variants
from src.analysis import scene_tagger
from src.analysis.arc import ARC_FEATURES, MIN_ARC_SCENES, SPAN_END, SPAN_START, arc_features
from src.analysis.corpus import DEFAULT_BATCH as GEMINI_BATCH  # scenes per Gemini request, as in the corpus run
from src.analysis.curves import build_curves, draw_curves, headed_scenes, read_analyses
from src.analysis.scene_tagger import (
    GEMINI_MODEL, MOVIES_FILE, OUTPUT_DIR as TAGS_DIR, PROGRESS_EVERY, Generate, GeminiStopped, analysis_writer,
    tag_scenes,
)
from src.parser.moviesum_xml import parse_moviesum_xml
from src.parser.scene_parser import split_scenes
from src.rag import store
from src.rag.documents import structural_note
from src.reception import baseline
from src.reception.features import script_features
from src.report import norms
from src.report.assessment import OLLAMA_MODEL, build_prompt, clean_assessment, make_ollama_generate
from src.report.facts import character_summary, emotion_summary, pacing_summary
from src.report.render import CURVES_PNG, GRAPH_PNG, render_markdown
from src.schemas.coverage import CoverageReport
from src.schemas.screenplay import Scene

REPORTS_DIR = Path("data/processed/reports")
REFERENCE_FILMS = 5
FEW_ARC_FILMS = 30  # below this, the arc reference values get a caveat
CORPUS_COMMAND = "python -m src.analysis.corpus tag"
COMMAND = "python -m src.report.coverage"
FILE_CAVEAT = ("Character cues in plain-text scripts are detected from layout (speaker names in capitals on "
               "their own line above dialogue), so dialogue and character numbers are approximate.")
NO_CUES_CAVEAT = "No character cues were found, so reference films match on scene structure only."
NO_CUES = "no character cues were found (speaker names in capitals on their own line above dialogue)."
DRAFT_TAGS_FILE = "tags.jsonl"  # in the draft's report folder; drafts never go to TAGS_DIR
NO_ASSESSMENT = ("not requested. Tick \"Write an assessment with the local model\" in the demo UI, or run "
                 "without `--no-llm` on the command line.")
TAGGERS = ("none", "ollama", "gemini")
GEMINI_NOTICE = f"Note: --tagger gemini sends the draft's scene text to Google Gemini ({GEMINI_MODEL})."
TAGGER_LABELS = {"ollama": f"{OLLAMA_MODEL} (ollama, local)", "gemini": f"{GEMINI_MODEL} (gemini)"}
UNTAGGED_DRAFT = ("this draft was not tagged. Choose a scene tagger: Ollama (local) or Gemini (sends scene text "
                  "to Google); on the command line, `--tagger ollama` or `--tagger gemini`.")
Progress = Callable[[int, int, bool], None]  # (scenes sent, total headed scenes, tagging done)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _load_film(imdb_id: str) -> pd.Series:
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    movies = pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "year", "genres", "summary", "script",
                                                   "split"])
    film = movies[movies["imdb_id"] == imdb_id]
    if film.empty:
        raise ValueError(f"No film with imdb_id {imdb_id!r} in {MOVIES_FILE}.")
    return film.iloc[0]


def _load_file(path: Path) -> list[Scene]:
    if not path.is_file():
        raise FileNotFoundError(f"No script file at {path}.")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path} is not UTF-8 text.") from error
    scenes = split_scenes(text)
    if not any(scene.heading for scene in scenes):
        raise ValueError(f"{path} has no sluglines (scene headings such as `INT. KITCHEN - NIGHT`).")
    return scenes


class BackendStopped(RuntimeError):
    """The tagger's backend call failed (timeout, empty answer, API error); tagging stops there."""


def _guarded(tag: Generate) -> Generate:
    """Turn errors of the backend call itself into BackendStopped, so a draft run still reports."""
    from google.genai import errors

    def generate(prompt: str) -> str:
        try:
            return tag(prompt)
        except (TimeoutError, ValueError, errors.APIError) as error:
            raise BackendStopped(f"{type(error).__name__}: {error}") from error

    return generate


def _tag_draft(scenes: list[Scene], tag: Generate, batch_size: int, output: Path, label: str,
               show: Callable[[str], None], report_progress: Progress | None) -> str | None:
    """Tag a draft's scenes into `output` (replaced). Returns why tagging stopped early, or None."""
    total = sum(1 for scene in scenes if scene.heading)
    show(f"Tagging {total} scenes with {label}")
    sent_so_far = 0
    if report_progress:
        report_progress(0, total, False)

    def progress(sent: int) -> None:
        nonlocal sent_so_far
        sent_so_far = sent
        if report_progress:
            report_progress(sent, total, False)
        if sent % PROGRESS_EVERY == 0 and sent < total:
            show(f"  {sent}/{total} scenes")

    try:
        with analysis_writer(output, keep=False) as save:
            try:
                tag_scenes(scenes, _guarded(tag), progress, save, batch_size)
            except (GeminiStopped, RuntimeError) as error:  # quota, retries, Ollama down, BackendStopped
                return str(error)
        return None
    finally:  # finished or stopped early: the demo UI stops showing the scene count
        if report_progress:
            report_progress(sent_so_far, total, True)


def run_report(imdb_id: str | None = None, file: Path | None = None, generate: Generate | None = None,
               model: str = OLLAMA_MODEL, *, tag: Generate | None = None, tagger: str | None = None,
               batch_size: int = 1, show: Callable[[str], None] = functools.partial(print, flush=True),
               progress: Progress | None = None) -> tuple[CoverageReport, Path]:
    """Build, save and return the report and its folder. `generate=None` skips the assessment.

    `tag` (drafts only) tags the draft's scenes first; `tagger` names it in the report;
    `progress(sent, total, done)` follows the tagging (the demo UI's counter); `done` is True once it ends.
    """
    if (imdb_id is None) == (file is None):
        raise ValueError("Give exactly one of an imdb_id or a script file.")
    if tag is not None and imdb_id is not None:
        raise ValueError("Only a draft (file) is tagged here; dataset films use their saved scene tags.")
    skipped: dict[str, str] = {}
    caveats: list[str] = []
    summary: str | None = None
    if imdb_id is not None:
        film = _load_film(imdb_id)
        scenes, _ = parse_moviesum_xml(film["script"])
        report_id, source, title = imdb_id, "dataset", str(film["title"])
        year = int(film["year"]) if pd.notna(film["year"]) else None
        genres = [str(g) for g in film["genres"]] if film["genres"] is not None else []
        summary = film["summary"].strip() if isinstance(film["summary"], str) and film["summary"].strip() else None
    else:
        scenes = _load_file(file)
        report_id, source, title, year, genres = f"file-{_slug(file.stem)}".rstrip("-"), "file", file.stem, None, []
        caveats.append(FILE_CAVEAT)
    has_cues = any(scene.speech_counts for scene in scenes)
    if source == "file" and not has_cues:
        caveats.append(NO_CUES_CAVEAT)

    folder = REPORTS_DIR / report_id
    folder.mkdir(parents=True, exist_ok=True)
    charts: set[str] = set()
    pacing = pacing_summary(scenes)
    note = structural_note(scenes)
    label = f"{title} ({imdb_id})" if imdb_id else title

    headed = headed_scenes(scenes)
    indexes = {s.index for s in headed}
    stopped = None
    if imdb_id:
        analyses = read_analyses(TAGS_DIR / f"{imdb_id}.jsonl", indexes)
    elif tag is not None:
        tagger = tagger or "an unnamed tagger"
        stopped = _tag_draft(scenes, tag, batch_size, folder / DRAFT_TAGS_FILE, tagger, show, progress)
        analyses = read_analyses(folder / DRAFT_TAGS_FILE, indexes)
        caveats.append(f"Scene emotions were tagged by {tagger}.")
    else:
        analyses = {}
    curves = build_curves(headed, analyses)
    draw_curves(curves, label, folder / CURVES_PNG)
    charts.add(CURVES_PNG)
    emotion = None
    if source == "file" and tag is None:
        skipped["emotion"] = UNTAGGED_DRAFT
    elif not analyses and stopped is not None:
        skipped["emotion"] = f"scene tagging stopped before any scene was tagged: {stopped}"
    elif not analyses and source == "file":
        skipped["emotion"] = "the tagger gave no usable answer for any scene."
    elif not analyses:
        skipped["emotion"] = (f"this film has no scene tags yet. Run `python -m src.analysis.scene_tagger "
                              f"{imdb_id} --all` (one Gemini call per scene), or add `--backend ollama` "
                              "to tag locally.")
    else:
        emotion = emotion_summary(curves, analyses)
        if stopped is not None:
            caveats.append(f"Scene tagging stopped early ({stopped}); the report uses the {emotion.tagged} "
                           "scenes tagged before it stopped.")
        if emotion.tagged < emotion.total:
            caveats.append(f"Emotion covers only {emotion.tagged} of {emotion.total} scenes; untagged "
                           "scenes are left out.")
    arc = arc_features(curves) if emotion is not None else None

    characters = None
    graph_path = folder / GRAPH_PNG
    if source == "file" and not has_cues:
        skipped["characters"] = NO_CUES
    else:
        merged_scenes, aliases = merge_voice_variants(scenes)
        graph = build_graph(merged_scenes)
        characters = character_summary(graph_metrics(graph, merged_scenes, imdb_id or "", title, aliases))
        if characters is None:
            skipped["characters"] = "no speaking characters were found."
        else:
            draw_graph(graph, label, graph_path)
            charts.add(GRAPH_PNG)
    if GRAPH_PNG not in charts:
        graph_path.unlink(missing_ok=True)  # a stale chart from an earlier run

    reception = None
    if source == "file" and not has_cues:
        skipped["reception"] = "the model needs dialogue and character features; " + NO_CUES
    else:
        try:
            booster, meta = baseline.load_model()
        except FileNotFoundError:
            skipped["reception"] = f"no trained model. Run `{baseline.COMMAND} train`."
        else:
            in_training = source == "dataset" and film["split"] == "train"
            reception = baseline.predict_scenes(scenes, booster, meta, in_training=in_training)
            caveats.extend(reception.caveats)

    references = []
    try:
        collection = store.open_store(store.STORE_DIR, store.EMBEDDING_FUNCTION)
    except (FileNotFoundError, ValueError):
        skipped["reference_films"] = f"no RAG store. Run `{store.COMMAND} build`."
    else:
        if imdb_id:
            references = store.similar_to_film(collection, imdb_id, summary or "", scenes, REFERENCE_FILMS)
        else:
            references = store.similar_to_scenes(collection, scenes, REFERENCE_FILMS, arc=arc)

    comparisons = []
    reference = norms.load_norms()
    if reference is None:
        skipped["comparisons"] = f"no reference values. Run `{norms.COMMAND}`."
    else:
        names = norms.STRUCTURE_FEATURES + (norms.DIALOGUE_FEATURES if source == "dataset" or has_cues else ())
        comparisons = norms.compare(script_features(scenes), reference, names)

    arc_comparisons = []
    if source == "file" and tag is None:
        skipped["arc"] = "this draft was not tagged (see Emotion)."
    elif emotion is None and stopped is not None:
        skipped["arc"] = f"scene tagging stopped before any scene was tagged: {stopped}"
    elif emotion is None:
        skipped["arc"] = ("no scene of this draft was tagged (see Emotion)." if source == "file"
                          else "this film has no scene tags yet (see Emotion).")
    elif arc is None:
        skipped["arc"] = (f"an arc needs at least {MIN_ARC_SCENES} tagged scenes spread over the film (the first "
                          f"in the first {SPAN_START:.0%} of scenes, the last in the final "
                          f"{1 - SPAN_END:.0%}).")
    elif reference is None or not reference.get("arc_films"):
        skipped["arc"] = (f"no arc reference values. Run `{CORPUS_COMMAND}` to tag highly rated films, "
                          f"then `{norms.COMMAND}`.")
    else:
        arc_comparisons = norms.compare(arc, reference, ARC_FEATURES)
        if reference["arc_films"] < FEW_ARC_FILMS:
            caveats.append(f"The emotion-arc reference values come from only {reference['arc_films']} highly rated "
                           "films; they will change as more films are tagged.")

    report = CoverageReport(
        report_id=report_id, title=title, year=year, genres=genres, imdb_id=imdb_id, source=source,
        structural_note=note, pacing=pacing, emotion=emotion, characters=characters, reception=reception,
        reference_films=references, assessment=None, assessment_model=None, skipped=skipped, caveats=caveats,
        comparisons=comparisons, arc_comparisons=arc_comparisons,
    )
    if generate is None:
        report.skipped["assessment"] = NO_ASSESSMENT
    else:
        report.assessment = clean_assessment(generate(build_prompt(report)))
        report.assessment_model = model

    (folder / "report.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (folder / "report.md").write_text(render_markdown(report, charts), encoding="utf-8")
    return report, folder


def make_tagger(name: str, generate: Generate | None = None) -> tuple[Generate, str, int]:
    """The draft tagger for `ollama` or `gemini` (CLI and demo UI): (generate, label, scenes per request).

    Gemini needs GEMINI_API_KEY (.env); a missing key raises RuntimeError. `generate` replaces the
    real backend (the test seam).
    """
    if generate is None and name == "ollama":
        generate = scene_tagger.make_ollama_tag_generate()
    elif generate is None:
        from dotenv import load_dotenv

        load_dotenv()
        generate = scene_tagger.make_gemini_generate(schema=scene_tagger.BATCH_RESPONSE_SCHEMA)
    return generate, TAGGER_LABELS[name], GEMINI_BATCH if name == "gemini" else 1


def main(argv: list[str] | None = None, generate: Generate | None = None,
         tag_generate: Generate | None = None) -> None:
    parser = argparse.ArgumentParser(prog=COMMAND, description="Script Doctor coverage report (local only).")
    commands = parser.add_subparsers(dest="command", required=True)
    report_parser = commands.add_parser("report", help="write a coverage report for one script")
    report_parser.add_argument("imdb_id", nargs="?", help="dataset film, e.g. tt0134273")
    report_parser.add_argument("--file", type=Path, help="plain-text screenplay instead of a dataset film")
    report_parser.add_argument("--no-llm", action="store_true", help="skip the local model's assessment")
    report_parser.add_argument("--tagger", choices=TAGGERS, default="none",
                               help="tag a --file draft's scenes first: ollama (local) or gemini (sends scene "
                                    "text to Google); default none")
    args = parser.parse_args(argv)
    if (args.imdb_id is None) == (args.file is None):
        parser.error("give either an imdb_id or --file, not both")
    if args.tagger != "none" and args.file is None:
        parser.error("--tagger works with --file drafts only; dataset films use their saved scene tags")

    tag, tagger, batch_size = None, None, 1
    if args.tagger != "none":
        if args.tagger == "gemini":
            print(GEMINI_NOTICE, flush=True)
        tag, tagger, batch_size = make_tagger(args.tagger, tag_generate)
    if args.no_llm:
        generate = None
    elif generate is None:
        generate = make_ollama_generate()
    report, folder = run_report(args.imdb_id, args.file, generate, tag=tag, tagger=tagger, batch_size=batch_size)

    print(f"Wrote {folder / 'report.md'} and report.json")
    for name in ("comparisons", "emotion", "arc", "characters", "reception", "reference_films", "assessment"):
        print(f"  {name}: " + (f"skipped - {report.skipped[name]}" if name in report.skipped else "filled"))


if __name__ == "__main__":
    main()
