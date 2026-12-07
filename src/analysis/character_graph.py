"""Character interaction graph for one MovieSum film (Feature 4).

The graph is about who speaks, not who is present: a character is a node only
if they have at least one <character> cue, and two characters share an edge
for every scene in which both speak. Characters who appear without speaking
are not detected.

`X'S VOICE`, `X' VOICE` and `X VOICE` are merged into `X` when `X` also
speaks in the film; otherwise the name is kept as is.

Usage: python -m src.analysis.character_graph <imdb_id>
"""
import argparse
import re
from itertools import combinations
from pathlib import Path

import networkx as nx
import pandas as pd
from matplotlib.figure import Figure

from src.analysis.curves import GRID, INK, SECONDARY_INK, SERIES_COLOR
from src.analysis.scene_tagger import MOVIES_FILE
from src.parser.moviesum_xml import parse_moviesum_xml
from src.schemas.character_graph import (
    CharacterEdge,
    CharacterGraph,
    CharacterStats,
    FilmGraphMetrics,
)
from src.schemas.screenplay import Scene

OUTPUT_DIR = Path("data/processed/character_graph")
VOICE_VARIANT = re.compile(r"^(?P<base>.+?)(?:'S|')? VOICE$")
LABELED_CHARACTERS = 15
LAYOUT_SEED = 7


def merge_voice_variants(scenes: list[Scene]) -> tuple[list[Scene], dict[str, str]]:
    """Fold 'X'S VOICE' and similar into X when X also speaks in the film."""
    speakers = {name for scene in scenes for name in scene.speech_counts}
    merged: dict[str, str] = {}
    for name in sorted(speakers):
        match = VOICE_VARIANT.match(name)
        if match and match["base"] in speakers:
            merged[name] = match["base"]
    if not merged:
        return scenes, merged
    result = []
    for scene in scenes:
        counts: dict[str, int] = {}
        for name, count in scene.speech_counts.items():
            target = merged.get(name, name)
            counts[target] = counts.get(target, 0) + count
        characters = list(dict.fromkeys(merged.get(name, name) for name in scene.characters))
        result.append(scene.model_copy(update={"characters": characters, "speech_counts": counts}))
    return result, merged


def build_graph(scenes: list[Scene]) -> nx.Graph:
    graph = nx.Graph()
    for scene in scenes:
        for name, count in scene.speech_counts.items():
            if name not in graph:
                graph.add_node(name, speeches=0, scenes=0, first_scene=scene.index, last_scene=scene.index)
            node = graph.nodes[name]
            node["speeches"] += count
            node["scenes"] += 1
            node["last_scene"] = scene.index
        for a, b in combinations(sorted(scene.speech_counts), 2):
            weight = graph.edges[a, b]["weight"] + 1 if graph.has_edge(a, b) else 1
            graph.add_edge(a, b, weight=weight)
    return graph


def graph_metrics(graph: nx.Graph, scenes: list[Scene], imdb_id: str, title: str,
                  merged: dict[str, str]) -> CharacterGraph:
    total = sum(speeches for _, speeches in graph.nodes(data="speeches"))
    characters = sorted(
        (
            CharacterStats(
                name=name, speeches=data["speeches"], scenes=data["scenes"],
                speech_share=data["speeches"] / total if total else 0.0,
                degree=graph.degree(name), weighted_degree=graph.degree(name, weight="weight"),
                first_scene=data["first_scene"], last_scene=data["last_scene"],
            )
            for name, data in graph.nodes(data=True)
        ),
        key=lambda c: (-c.speeches, c.name),
    )
    edges = sorted(
        (CharacterEdge(source=a, target=b, weight=w) for a, b, w in
         ((*sorted((u, v)), w) for u, v, w in graph.edges(data="weight"))),
        key=lambda e: (-e.weight, e.source, e.target),
    )
    top = characters[0] if characters else None
    film = FilmGraphMetrics(
        character_count=graph.number_of_nodes(),
        edge_count=graph.number_of_edges(),
        density=nx.density(graph) if graph.number_of_nodes() > 1 else 0.0,
        total_speeches=total,
        scenes_with_dialogue=sum(bool(scene.speech_counts) for scene in scenes),
        components=nx.number_connected_components(graph) if graph.number_of_nodes() else 0,
        top_character=top.name if top else None,
        top_speech_share=top.speech_share if top else 0.0,
    )
    return CharacterGraph(imdb_id=imdb_id, title=title, merged_names=merged, film=film,
                          characters=characters, edges=edges)


def _layout(graph: nx.Graph) -> dict[str, tuple[float, float]]:
    """Largest group in a square on the left; smaller groups stacked in a column on the right.

    A single spring layout pushes disconnected groups to the corners and
    squeezes the main cluster, so each connected group is laid out on its own.
    """
    groups = sorted(nx.connected_components(graph), key=lambda g: (-len(g), min(g)))
    main = graph.subgraph(groups[0])
    positions = nx.spring_layout(main, seed=LAYOUT_SEED, weight=None,
                                 k=2.5 / max(len(main), 1) ** 0.5, center=(0, 0))
    others = groups[1:]
    for slot, group in enumerate(others):
        center = (1.6, 1 - 2 * (slot + 0.5) / len(others))
        if len(group) == 1:
            positions[next(iter(group))] = center
        else:
            positions.update(nx.spring_layout(graph.subgraph(group), seed=LAYOUT_SEED,
                                              center=center, scale=0.6 / len(others)))
    return {name: (float(x), float(y)) for name, (x, y) in positions.items()}


def draw_graph(graph: nx.Graph, title: str, path: Path) -> None:
    """Draw the network: node area ~ speeches, edge width ~ shared scenes."""
    figure = Figure(figsize=(12, 10), layout="constrained")
    axes = figure.subplots()
    axes.set_axis_off()
    speeches = sum(s for _, s in graph.nodes(data="speeches"))
    figure.suptitle(f"{title} - {graph.number_of_nodes()} characters, {speeches} speeches", color=INK)
    if graph.number_of_nodes() == 0:
        axes.text(0.5, 0.5, "No speaking characters found", ha="center", va="center",
                  color=SECONDARY_INK, transform=axes.transAxes)
    else:
        layout = _layout(graph)
        top_weight = max((w for _, _, w in graph.edges(data="weight")), default=1)
        nx.draw_networkx_edges(
            graph, layout, ax=axes, edge_color=GRID,
            width=[0.5 + 4 * w / top_weight for _, _, w in graph.edges(data="weight")],
        )
        top_speeches = max(s for _, s in graph.nodes(data="speeches"))
        nx.draw_networkx_nodes(
            graph, layout, ax=axes, node_color=SERIES_COLOR, edgecolors="white", linewidths=1.5,
            node_size=[60 + 1400 * s / top_speeches for _, s in graph.nodes(data="speeches")],
        )
        ranked = sorted(graph.nodes(data="speeches"), key=lambda item: (-item[1], item[0]))
        labels = {name: name for name, _ in ranked[:LABELED_CHARACTERS]}
        label_positions = {name: (x, y + 0.045) for name, (x, y) in layout.items()}  # above the dot
        nx.draw_networkx_labels(
            graph, label_positions, labels=labels, ax=axes, font_size=9, font_color=INK,
            verticalalignment="bottom",
            bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 1},
        )
        axes.margins(0.08)
        axes.text(0, 0, f"Labels: top {min(LABELED_CHARACTERS, len(ranked))} by speeches. "
                  "Node size = speeches, edge width = shared scenes.",
                  transform=axes.transAxes, color=SECONDARY_INK, fontsize=9)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=100, facecolor="white")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m src.analysis.character_graph",
        description="Build one film's character interaction graph and metrics (no API calls).",
    )
    parser.add_argument("imdb_id", help="film to analyze, e.g. tt0134273")
    args = parser.parse_args(argv)

    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    movies = pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "script"])
    film = movies[movies["imdb_id"] == args.imdb_id]
    if film.empty:
        raise ValueError(f"No film with imdb_id {args.imdb_id!r} in {MOVIES_FILE}.")
    title = film.iloc[0]["title"]
    scenes, _ = parse_moviesum_xml(film.iloc[0]["script"])
    scenes, merged = merge_voice_variants(scenes)
    graph = build_graph(scenes)
    result = graph_metrics(graph, scenes, args.imdb_id, title, merged)

    json_path = OUTPUT_DIR / f"{args.imdb_id}.json"
    png_path = OUTPUT_DIR / f"{args.imdb_id}.png"
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    draw_graph(graph, f"{title} ({args.imdb_id})", png_path)
    print(f"Wrote {json_path} and {png_path}")
    print(f"  {result.film.character_count} characters, {result.film.edge_count} pairs, "
          f"top: {result.film.top_character} ({result.film.top_speech_share:.0%} of speeches)")


if __name__ == "__main__":
    main()
