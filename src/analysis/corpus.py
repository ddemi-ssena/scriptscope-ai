"""Tag a tier-balanced sample of dataset films so emotion data exists beyond one film (Feature 11b).

Usage: python -m src.analysis.corpus {sample,tag,status}

`sample` draws per-tier films (tiers are the reception baseline's train-split
vote_average tertiles), spread over the splits in proportion, into
data/processed/corpus/sample.json. `tag` sends ~30 evenly spaced scenes of each
film to Gemini, several per request, appending to the usual
data/processed/scene_analysis/<imdb_id>.jsonl. It stops when the free daily quota
is used up; the same command resumes. `status` counts progress without any request.
"""
import argparse
import math
import random
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from src.analysis import scene_tagger
from src.analysis.curves import read_analyses
from src.analysis.scene_tagger import (
    BATCH_RESPONSE_SCHEMA,
    MAX_BATCH_SIZE,
    RESPONSE_SCHEMA,
    Generate,
    GeminiStopped,
    analysis_writer,
    group_batches,
    tag_scenes,
)
from src.parser.moviesum_xml import parse_moviesum_xml
from src.reception.baseline import assign_tier, tier_cuts
from src.schemas.corpus import CorpusFilm, CorpusSample
from src.schemas.screenplay import Scene, SceneAnalysis

SAMPLE_FILE = Path("data/processed/corpus/sample.json")
PER_TIER = 50
SCENES_PER_FILM = 30
DEFAULT_BATCH = 15  # the size used for the 8MM batch run
REQUESTS_PER_DAY = 20  # the free tier's daily quota (scene_tagger.DAILY_QUOTA)
TIER_ORDER = ("high", "medium", "low")
SAMPLE_COMMAND = "python -m src.analysis.corpus sample"

Show = Callable[[str], None]


def _allocate(total: int, sizes: dict[str, int]) -> dict[str, int]:
    """Split `total` over the keys in proportion to `sizes`, by largest remainder (ties by key)."""
    whole = sum(sizes.values())
    quotas = {key: total * size / whole for key, size in sizes.items()}
    counts = {key: math.floor(quota) for key, quota in quotas.items()}
    by_remainder = sorted(sizes, key=lambda key: (-(quotas[key] - counts[key]), key))
    for key in by_remainder[: total - sum(counts.values())]:
        counts[key] += 1
    return counts


def draw_corpus_sample(movies: pd.DataFrame, per_tier: int = PER_TIER, seed: int = 0) -> CorpusSample:
    """`per_tier` films per reception tier, spread over the splits in proportion; reproducible per seed."""
    cuts = tier_cuts(movies.loc[movies["split"] == "train", "vote_average"])
    tiers = movies["vote_average"].map(lambda value: assign_tier(float(value), cuts))
    rng = random.Random(seed)
    drawn: dict[str, list[str]] = {}
    for tier in TIER_ORDER:
        films = movies[tiers == tier]
        if len(films) < per_tier:
            raise ValueError(f"Only {len(films)} films are in the {tier} tier; --per-tier {per_tier} needs that many.")
        sizes = films["split"].value_counts().to_dict()
        chosen: list[str] = []
        for split, count in sorted(_allocate(per_tier, sizes).items()):
            chosen += rng.sample(sorted(films.loc[films["split"] == split, "imdb_id"]), count)
        rng.shuffle(chosen)  # so a partial run mixes splits too
        drawn[tier] = chosen
    rows = movies.set_index("imdb_id")
    order = [(tier, imdb_id) for round_ in zip(*(drawn[tier] for tier in TIER_ORDER))
             for tier, imdb_id in zip(TIER_ORDER, round_)]
    films = [
        CorpusFilm(imdb_id=imdb_id, title=str(rows.at[imdb_id, "title"]), split=str(rows.at[imdb_id, "split"]),
                   tier=tier, vote_average=float(rows.at[imdb_id, "vote_average"]))
        for tier, imdb_id in order
    ]
    return CorpusSample(seed=seed, per_tier=per_tier, scenes_per_film=SCENES_PER_FILM, cuts=cuts, films=films)


def spread_scenes(scenes: list[Scene], count: int) -> list[Scene]:
    """`count` scenes evenly spaced from the first to the last; all of them when there are no more."""
    if len(scenes) <= count:
        return list(scenes)
    if count == 1:
        return [scenes[0]]
    step = (len(scenes) - 1) / (count - 1)  # >= 1, so the rounded positions are distinct
    return [scenes[round(i * step)] for i in range(count)]


def load_sample() -> CorpusSample:
    if not SAMPLE_FILE.exists():
        raise FileNotFoundError(f"{SAMPLE_FILE} not found. Run `{SAMPLE_COMMAND}` first.")
    return CorpusSample.model_validate_json(SAMPLE_FILE.read_text(encoding="utf-8"))


def _read_movies(columns: list[str], imdb_ids: list[str] | None = None) -> pd.DataFrame:
    path = scene_tagger.MOVIES_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `python -m src.data_prep.merge` first.")
    filters = [("imdb_id", "in", imdb_ids)] if imdb_ids is not None else None
    return pd.read_parquet(path, columns=columns, filters=filters)


class FilmPlan:
    """One sample film's chosen scenes and what its tag file already holds."""

    def __init__(self, film: CorpusFilm, script: str, scenes_per_film: int) -> None:
        self.film = film
        # front matter (heading "") is not tagged; a film may have no headed scene at all
        headed = [scene for scene in parse_moviesum_xml(script)[0] if scene.heading]
        self.chosen = spread_scenes(headed, scenes_per_film)
        self.output = scene_tagger.OUTPUT_DIR / f"{film.imdb_id}.jsonl"
        self.headed_indexes = {scene.index for scene in headed}

    def todo(self) -> list[Scene]:
        done = read_analyses(self.output, self.headed_indexes)
        return [scene for scene in self.chosen if scene.index not in done]


def plan_films(sample: CorpusSample) -> list[FilmPlan]:
    ids = [film.imdb_id for film in sample.films]
    scripts = _read_movies(["imdb_id", "script"], ids).set_index("imdb_id")["script"]
    missing = [imdb_id for imdb_id in ids if imdb_id not in scripts.index]
    if missing:
        raise ValueError(f"{len(missing)} sample films are not in {scene_tagger.MOVIES_FILE}, e.g. {missing[0]}. "
                         f"Redraw with `{SAMPLE_COMMAND} --overwrite`.")
    return [FilmPlan(film, scripts[film.imdb_id], sample.scenes_per_film) for film in sample.films]


def summarize(plans: list[FilmPlan], batch: int = DEFAULT_BATCH) -> list[str]:
    """Per-tier complete / partial / not started counts, scenes tagged, and requests left."""
    table = {tier: {"complete": 0, "partial": 0, "not started": 0} for tier in TIER_ORDER}
    tagged = chosen = requests = skipped = 0
    for plan in plans:
        if not plan.chosen:
            skipped += 1
            continue
        todo = plan.todo()
        state = "complete" if not todo else "not started" if len(todo) == len(plan.chosen) else "partial"
        table[plan.film.tier][state] += 1
        chosen += len(plan.chosen)
        tagged += len(plan.chosen) - len(todo)
        requests += len(group_batches(todo, batch))
    lines = ["| tier | complete | partial | not started |", "|---|---|---|---|"]
    lines += [f"| {tier} | {row['complete']} | {row['partial']} | {row['not started']} |" for tier, row in table.items()]
    complete = sum(row["complete"] for row in table.values())
    lines.append(f"Films complete: {complete} of {len(plans) - skipped}"
                 + (f" ({skipped} skipped: no headed scenes)" if skipped else ""))
    lines.append(f"Scenes tagged: {tagged} of {chosen} chosen")
    lines.append(f"Requests left at --batch {batch}: {requests} "
                 f"(about {math.ceil(requests / REQUESTS_PER_DAY)} days at {REQUESTS_PER_DAY} a day)")
    return lines


def cmd_sample(show: Show, per_tier: int, seed: int, overwrite: bool) -> None:
    if SAMPLE_FILE.exists() and not overwrite:
        raise FileExistsError(f"{SAMPLE_FILE} already exists. Pass --overwrite to draw a new sample "
                              "(tags already saved are kept).")
    sample = draw_corpus_sample(_read_movies(["imdb_id", "title", "split", "vote_average"]), per_tier, seed)
    SAMPLE_FILE.parent.mkdir(parents=True, exist_ok=True)
    SAMPLE_FILE.write_text(sample.model_dump_json(indent=2) + "\n", encoding="utf-8")
    show(f"Wrote {len(sample.films)} films to {SAMPLE_FILE} (seed {seed}).")
    show(f"Tier cuts (train vote_average): low < {sample.cuts[0]:.3f} <= medium < {sample.cuts[1]:.3f} <= high")
    for tier in TIER_ORDER:
        splits = pd.Series([film.split for film in sample.films if film.tier == tier]).value_counts()
        show(f"  {tier}: " + ", ".join(f"{split} {count}" for split, count in sorted(splits.items())))


def cmd_tag(generate: Generate | None, show: Show, batch: int, films: int | None) -> None:
    plans = plan_films(load_sample())
    saved = attempted = 0
    for plan in plans:
        film = plan.film
        if not plan.chosen:
            show(f"{film.title} ({film.imdb_id}): no headed scenes, skipped")
            continue
        todo = plan.todo()
        if not todo:
            continue
        if films is not None and attempted >= films:
            break
        attempted += 1
        if generate is None:
            from dotenv import load_dotenv

            load_dotenv()
            generate = scene_tagger.make_gemini_generate(
                schema=BATCH_RESPONSE_SCHEMA if batch > 1 else RESPONSE_SCHEMA)
        show(f"{film.title} ({film.imdb_id}, {film.tier}): tagging {len(todo)} scenes")
        with analysis_writer(plan.output, keep=True) as write:

            def save(analysis: SceneAnalysis) -> None:
                nonlocal saved
                write(analysis)
                saved += 1

            try:
                analyses, _, failures = tag_scenes(todo, generate, None, save, batch)
            except GeminiStopped as stopped:
                show(f"Stopped during {film.title}: saved {saved} scenes this run.")
                for line in summarize(plans, batch):
                    show(line)
                show(str(stopped))
                raise SystemExit(1) from None
        show(f"  tagged {len(analyses)} of {len(todo)}")
        for scene_index, message in failures.items():
            show(f"  failed scene {scene_index} (retried next run): {message}")
    show(f"Saved {saved} scenes this run.")
    for line in summarize(plans, batch):
        show(line)


def main(argv: list[str] | None = None, generate: Generate | None = None, show: Show = print) -> None:
    parser = argparse.ArgumentParser(prog="python -m src.analysis.corpus",
                                     description="Draw and tag the tier-balanced sample corpus (Gemini, batched).")
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample", help=f"draw the sample into {SAMPLE_FILE}")
    sample.add_argument("--per-tier", type=int, default=PER_TIER, help=f"films per tier (default {PER_TIER})")
    sample.add_argument("--seed", type=int, default=0, help="random seed (default 0)")
    sample.add_argument("--overwrite", action="store_true", help="replace an existing sample file")
    tag = commands.add_parser("tag", help="tag the sample's untagged chosen scenes until done or the quota stops")
    tag.add_argument("--batch", type=int, default=DEFAULT_BATCH, metavar="N",
                     help=f"scenes per request (1-{MAX_BATCH_SIZE}, default {DEFAULT_BATCH})")
    tag.add_argument("--films", type=int, metavar="N", help="tag at most N films that still have untagged scenes")
    commands.add_parser("status", help="count progress; sends no request")
    args = parser.parse_args(argv)
    if args.command == "sample":
        if args.per_tier < 1:
            parser.error("--per-tier must be at least 1")
        cmd_sample(show, args.per_tier, args.seed, args.overwrite)
    elif args.command == "tag":
        if not 1 <= args.batch <= MAX_BATCH_SIZE:
            parser.error(f"--batch must be between 1 and {MAX_BATCH_SIZE}")
        if args.films is not None and args.films < 1:
            parser.error("--films must be at least 1")
        cmd_tag(generate, show, args.batch, args.films)
    else:
        for line in summarize(plan_films(load_sample())):
            show(line)


if __name__ == "__main__":
    main()
