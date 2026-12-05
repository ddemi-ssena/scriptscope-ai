"""Terminal labeler for the emotion benchmark (Feature 3b).

The human sees the same label definitions and the same text cut-off as the
model, and never sees the model's tags.
"""
from collections.abc import Callable, Iterable

from src.analysis.scene_tagger import (
    EMOTIONS,
    MAX_SCENE_CHARS,
    NARRATIVE_FUNCTIONS,
    TRUNCATION_MARKER,
)
from src.schemas.benchmark import BenchmarkScene, HandLabel

Ask = Callable[[str], str]
Show = Callable[[str], None]
SKIP = "skip"
RESUME_HINT = "Stopped. Saved labels are kept; run `python -m src.benchmark.emotion_benchmark label` to resume."


class _Quit(Exception):
    pass


def scene_text(scene: BenchmarkScene) -> str:
    """The scene text cut exactly as the tagger cuts it before sending it to the model."""
    if len(scene.text) > MAX_SCENE_CHARS:
        return scene.text[:MAX_SCENE_CHARS] + "\n" + TRUNCATION_MARKER
    return scene.text


def _choose(kind: str, labels: dict[str, str], ask: Ask, show: Show) -> str:
    names = list(labels)
    show(f"{kind}: " + "  ".join(f"{i} {name}" for i, name in enumerate(names, start=1)))
    while True:
        raw = ask(f"{kind} [1-{len(names)}, ? definitions, s skip, q quit]: ").strip().lower()
        if raw == "?":
            for name, meaning in labels.items():
                show(f"  {name}: {meaning}")
        elif raw == "s":
            return SKIP
        elif raw == "q":
            raise _Quit
        elif raw.isdigit() and 1 <= int(raw) <= len(names):
            return names[int(raw) - 1]
        else:
            show(f"Please type a number 1-{len(names)}, ?, s, or q.")


def run_labeler(
    scenes: Iterable[BenchmarkScene],
    labeled_ids: set[int],
    save: Callable[[HandLabel], None],
    ask: Ask = input,
    show: Show = print,
) -> dict[str, int]:
    """Ask for labels on every scene not yet labeled; save each one when both answers are in."""
    scenes = list(scenes)
    remaining = [scene for scene in scenes if scene.sample_id not in labeled_ids]
    counts = {"labeled": 0, "skipped": 0}
    for scene in remaining:
        show("")
        show(f"Scene {scene.sample_id}/{len(scenes)} - {scene.title} ({scene.imdb_id}) #{scene.scene_index}")
        show(scene.heading)
        show("")
        show(scene_text(scene))
        show("")
        try:
            emotion = _choose("Emotion", EMOTIONS, ask, show)
            function = SKIP if emotion == SKIP else _choose("Function", NARRATIVE_FUNCTIONS, ask, show)
        except (_Quit, EOFError, KeyboardInterrupt):
            show(RESUME_HINT)
            break
        if SKIP in (emotion, function):
            save(HandLabel(sample_id=scene.sample_id, skipped=True))
            counts["skipped"] += 1
        else:
            save(HandLabel(sample_id=scene.sample_id, emotion=emotion, narrative_function=function))
            counts["labeled"] += 1
    counts["remaining"] = len(remaining) - counts["labeled"] - counts["skipped"]
    return counts
