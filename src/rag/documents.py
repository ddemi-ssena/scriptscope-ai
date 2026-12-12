"""Documents for the similar-film RAG store (Feature 6).

Each "successful" film (vote_average at or above the reception high-tier cut)
gets two documents: its plot summary and a structural note generated from its
screenplay. A film with saved scene tags that give an emotion arc (Feature 12a)
also gets an arc note (Feature 12b). Nothing here calls an LLM or the network.
"""
from dataclasses import dataclass, field

import pandas as pd

from src.analysis.arc import FUNCTIONS, film_arc
from src.analysis.character_graph import build_graph, graph_metrics, merge_voice_variants
from src.parser.moviesum_xml import parse_moviesum_xml
from src.reception.features import script_features
from src.schemas.screenplay import Scene

SUMMARY = "summary"
STRUCTURE = "structure"
ARC = "arc"
# Valence words: below -0.3 dark, to -0.1 somewhat dark, to 0.1 neutral, to 0.3 somewhat bright, above bright.
DARK, SOMEWHAT_DARK, NEUTRAL_UP, SOMEWHAT_BRIGHT_UP = -0.3, -0.1, 0.1, 0.3
ENDING_SHIFT = 0.1  # an ending shift beyond +-0.1 reads as brighter / darker than the middle
NARROW_BELOW, MIXED_UP_TO = 0.5, 0.75  # emotion diversity words
MAIN_FUNCTIONS = 3


@dataclass
class RagDocument:
    id: str
    text: str
    metadata: dict[str, str | int | float] = field(default_factory=dict)


def _percent(share: float) -> str:
    return f"{round(share * 100)}%"


def structural_note(scenes: list[Scene]) -> str:
    """Plain-English description of a screenplay's structure, numbers rounded for reading."""
    f = script_features(scenes)  # raises ValueError when there are no headed scenes
    headed = [scene for scene in scenes if scene.heading]
    merged, aliases = merge_voice_variants(headed)
    graph = graph_metrics(build_graph(merged), merged, "", "", aliases)
    sentences = [
        f"{int(f['scene_count'])} scenes and about {int(f['total_words']):,} words; "
        f"a typical scene runs {round(f['median_scene_words'])} words.",
        f"{_percent(f['short_scene_share'])} of scenes are short (under 50 words) and "
        f"{_percent(f['long_scene_share'])} are long (over 500 words).",
        f"{_percent(f['int_share'])} of scenes are interiors and {_percent(f['night_share'])} take place at night.",
        f"Dialogue appears in {_percent(f['dialogue_scene_share'])} of scenes, "
        f"about {f['speeches_per_scene']:.1f} speeches per scene.",
    ]
    if graph.characters:
        top = ", ".join(f"{c.name} ({_percent(c.speech_share)})" for c in graph.characters[:3])
        sentences.append(f"{int(f['character_count'])} speaking characters; most speeches go to {top}.")
        sentences.append(f"The character network has density {f['graph_density']:.2f}.")
    else:
        sentences.append("No speaking characters were found.")
    return " ".join(sentences)


def _tone(valence: float) -> str:
    if valence < DARK:
        return "dark"
    if valence < SOMEWHAT_DARK:
        return "somewhat dark"
    if valence <= NEUTRAL_UP:
        return "neutral"
    if valence <= SOMEWHAT_BRIGHT_UP:
        return "somewhat bright"
    return "bright"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def arc_note(arc: dict[str, float]) -> str:
    """Plain-English description of an emotion arc (src/analysis/arc.py): words for search, numbers for readers."""
    thirds = ", ".join(f"a {_tone(arc[f'valence_{part}'])} {part} ({arc[f'valence_{part}']:+.2f})"
                       for part in ("beginning", "middle"))
    end = f"a {_tone(arc['valence_end'])} end ({arc['valence_end']:+.2f})"
    shift = arc["ending_shift"]
    ending = ("ends brighter than its middle" if shift > ENDING_SHIFT
              else "ends darker than its middle" if shift < -ENDING_SHIFT else "ends close to its middle")
    diversity = arc["emotion_diversity"]
    variety = "Narrow" if diversity < NARROW_BELOW else "Mixed" if diversity <= MIXED_UP_TO else "Varied"
    shares = sorted(((arc[f"{f}_share"], -i, f) for i, f in enumerate(FUNCTIONS)), reverse=True)
    main = [f"{f} ({_percent(share)})" for share, _, f in shares[:MAIN_FUNCTIONS] if share > 0]
    sentences = [
        f"Emotional arc: {thirds} and {end}; it {ending}.",
        f"{int(arc['turning_points'])} turning points.",
        f"{variety} emotions ({diversity:.2f}).",
    ]
    if main:
        sentences.append(f"Most scenes are {_join(main)}.")
    return " ".join(sentences)


def _metadata(film, kind: str) -> dict[str, str | int | float]:
    genres = film.genres if film.genres is not None else []
    return {
        "imdb_id": film.imdb_id,
        "title": film.title,
        "year": int(film.year) if pd.notna(film.year) else 0,
        "vote_average": float(film.vote_average),
        "kind": kind,
        "genres": ", ".join(str(g) for g in genres),
    }


def film_documents(movies: pd.DataFrame, high_cut: float) -> tuple[list[RagDocument], dict[str, int]]:
    """Two documents per successful film, plus counts of what was indexed or skipped."""
    successful = movies[movies["vote_average"] >= high_cut]
    documents: list[RagDocument] = []
    counts = {"films": len(successful), "no_summary": 0, "no_structure": 0, "arc": 0}
    for film in successful.itertuples(index=False):
        summary = (film.summary or "").strip() if isinstance(film.summary, str) else ""
        if summary:
            documents.append(RagDocument(f"{film.imdb_id}:{SUMMARY}", summary, _metadata(film, SUMMARY)))
        else:
            counts["no_summary"] += 1
        try:
            scenes, _ = parse_moviesum_xml(film.script)
            note = structural_note(scenes)
        except ValueError:  # invalid XML or no headed scenes
            counts["no_structure"] += 1
        else:
            documents.append(RagDocument(f"{film.imdb_id}:{STRUCTURE}", note, _metadata(film, STRUCTURE)))
            _, arc = film_arc(film.imdb_id, scenes)
            if arc is not None:
                documents.append(RagDocument(f"{film.imdb_id}:{ARC}", arc_note(arc), _metadata(film, ARC)))
                counts["arc"] += 1
    counts["documents"] = len(documents)
    return documents, counts
