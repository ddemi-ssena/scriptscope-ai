# Feature: Character interaction graph

**From build-plan:** feature 4
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/character-interaction-graph`

## Goal

For one MovieSum film, build a NetworkX graph of its speaking characters.
- **Nodes** are characters, with their speech count and scene count.
- **Edges** join characters who speak in the same scene, weighted by how
  many scenes they share.

From the graph, compute basic speaking and structure metrics. Write them to
`data/processed/character_graph/<imdb_id>.json`, which the coverage report
(feature 7) will consume, and draw the network as a PNG beside it.

## In scope

- **Speech counts in the parser:**
  - `Scene` gets an optional `speech_counts: dict[str, int]` field
    (`Field(default_factory=dict)`), mapping each normalized character name
    to the number of `<character>` cues in that scene.
  - `parse_moviesum_xml` fills it.
  - `characters` is unchanged: unique names in first-appearance order.
- **Voice-variant merge:**
  - A name of the form `X'S VOICE`, `X' VOICE` or `X VOICE` merges into `X`,
    but only when `X` also speaks somewhere in the same film.
  - Otherwise it stays as it is: `MARY'S VOICE` stays because there's no
    `MARY`, and `MAN'S VOICE` stays because there's no `MAN`.
  - The merge sums the speech counts and keeps first-appearance order.
  - Other near-duplicates such as `DINO` and `DINO VELVET` stay separate.
- **The graph:** an undirected `networkx.Graph` over all of the film's scenes.
  - **Node attributes:** `speeches` (total cues), `scenes` (number of scenes
    where the character speaks), `first_scene` and `last_scene`
    (`Scene.index`).
  - **Edges:** one per pair of characters who speak in the same scene, with
    `weight` = the number of shared scenes.
- **Per-character metrics:**
  - `speeches`, `scenes`, `first_scene`, `last_scene`;
  - `speech_share`: the character's speeches ÷ all speeches in the film;
  - `degree`: the number of distinct scene partners;
  - `weighted_degree`: the sum of edge weights.
- **Film metrics:**
  - `character_count`, `edge_count`, `density`, `total_speeches`;
  - `scenes_with_dialogue`: scenes with at least one character;
  - `components`: the number of connected components;
  - `top_character`: most speeches, with ties broken by name. It's `None`
    when there's no character.
  - `top_speech_share`.
- **The JSON output:** new pydantic models in `src/schemas/character_graph.py`
  (`CharacterStats`, `CharacterEdge`, `FilmGraphMetrics`, `CharacterGraph`),
  written with `model_dump_json(indent=2)`.
- **The PNG:** a network drawing with a fixed layout seed, so reruns look the
  same.
  - Node size scales with speeches and edge width with weight.
  - Only the top 15 characters by speeches get name labels.
  - One series color and gray edges, following the dataviz skill's reference
    palette.
  - The title reads `"<title> (<imdb_id>) - N characters, M speeches"`.
- **The CLI:** `python -m src.analysis.character_graph <imdb_id>`.
  - It writes `data/processed/character_graph/<imdb_id>.json` and `.png`,
    replacing older copies, since both can be rebuilt from the inputs.
  - It prints both paths and a one-line summary.
- Add `networkx` to `requirements.txt` and install it into `.venv`.

## Out of scope

- **Plain-text scripts** (`split_scenes` has no character cues; this is an
  open question in the overview) and uploads.
- **Name merging beyond the VOICE rule:** fuzzy or alias merging, and
  non-speaking mentions of characters in action lines.
- **Advanced analysis:** centrality beyond degree, community detection,
  sentiment on edges, and changes over time.
- **Later features:** the report (feature 7), the UI (feature 8), and
  dataset-wide statistics.
- **No LLM or API calls.**

## Build loop

`workflow.stepReview` is `feature`. Build all steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Speech counts in the parser**
  - Add `speech_counts` to `Scene` in `src/schemas/screenplay.py`.
  - In `src/parser/moviesum_xml.py`, `_SceneDraft.add` increments the count
    for each normalized cue, and the final `Scene(...)` passes it through.
    Repaired splits and headless scenes keep their cues where they already
    go.
  - Add tests in `tests/test_moviesum_xml.py`:
    - repeated cues are counted;
    - `(V.O.)` and `(CONT'D)` cues count toward the base name;
    - a scene without cues has `{}`;
    - the counts match `characters`' keys;
    - `split_scenes` scenes default to `{}`.

  *Done when:* those tests pass and the existing 229 tests still pass.

- [x] **Step 2 - Graph and metrics (pure)**
  - Add `src/schemas/character_graph.py` with the four models.
  - New `src/analysis/character_graph.py` with:
    - `merge_voice_variants(scenes) -> tuple[list[Scene], dict[str, str]]`,
      returning the merged scenes and the alias→name map;
    - `build_graph(scenes) -> nx.Graph`;
    - `graph_metrics(graph, scenes, imdb_id, title, merged) -> CharacterGraph`.
  - Characters are sorted by speeches (descending), then name. Edges are
    sorted by weight (descending), then names.
  - Tests in `tests/test_character_graph.py`:
    - the merge rule (merged, kept without a base, `X'` form, summed counts);
    - edge weights over shared scenes;
    - node attributes and first/last scene;
    - each film metric on a small hand-made film, including density and
      components;
    - the top-character tie-break;
    - a film with no speaking characters: an empty graph, zero counts,
      `top_character` `None`, `density` 0, and no error.

  *Done when:* those tests pass.

- [x] **Step 3 - JSON, PNG and the CLI**
  - Add `networkx` to `requirements.txt` and run
    `pip install -r requirements.txt`.
  - `draw_graph(graph, title, path)` uses `matplotlib.figure.Figure` and
    `networkx` drawing on its axes. With no characters, it draws a "No
    speaking characters found" note instead of a network.
  - `main(argv)` follows `src/analysis/curves.py`:
    - it raises `FileNotFoundError` for a missing `movies.parquet`, pointing
      to `src.data_prep.merge`;
    - it raises `ValueError` for an unknown `imdb_id`;
    - it writes the JSON and PNG, creating the folder.
  - Tests:
    - the JSON round-trips through `CharacterGraph.model_validate_json`;
    - the PNG starts with the PNG signature, for a normal film and an empty
      one;
    - `main` writes both files with paths pointed at `tmp_path`;
    - an unknown film raises;
    - a missing dataset raises.

  *Done when:*
  - `python -m pytest` passes;
  - `python -m src.analysis.character_graph tt0134273` writes both files,
    and the JSON shows `top_character` `WELLES` with `WELLES' VOICE` and
    `WELLES VOICE` merged into him;
  - the PNG is opened and checked for label collisions.

## Files / areas

- **Changed:** `src/schemas/screenplay.py` (`Scene.speech_counts`),
  `src/parser/moviesum_xml.py`, and `requirements.txt` (`networkx`).
- **New:** `src/schemas/character_graph.py`,
  `src/analysis/character_graph.py`, and `tests/test_character_graph.py`.
- **Tests extended:** `tests/test_moviesum_xml.py`, and possibly
  `tests/test_scene_parser.py` for the default.
- **Patterns reused:** `MOVIES_FILE`, and the `Figure` and palette approach
  of `src/analysis/curves.py`.

## Data / contracts

- **`Scene.speech_counts`** is additive and optional, so existing scenes and
  tests stay valid. No persisted file stores `Scene` objects today:
  `sample.jsonl` stores `BenchmarkScene`, which is unchanged.
- **`CharacterGraph` JSON**
  (`data/processed/character_graph/<imdb_id>.json`, gitignored):
  - `imdb_id`, `title`;
  - `merged_names` (`dict[str, str]`, alias → name);
  - `film` (`FilmGraphMetrics`);
  - `characters` (`list[CharacterStats]`);
  - `edges` (`list[CharacterEdge]` with `source`, `target`, `weight`).
  - It is regenerable, and feature 7 reads it.
- **PNG:** `data/processed/character_graph/<imdb_id>.png`, gitignored and
  regenerable.
- **Errors:** a missing dataset and an unknown film fail loudly, and so do
  invalid MovieSum XML errors from the parser. A film with no speaking
  characters isn't an error.

## Testing

- `python -m pytest`, with small hand-made `Scene` lists and MovieSum XML
  strings, plus `tmp_path`.
- No network and no real dataset in the tests.
- PNG tests check the signature, not pixels.
- The real 8MM output is a manual Try It Now.

## Notes for the AI

- **The graph is about who speaks, not who is present.** Characters who
  appear but never speak don't show up. Say so in the module docstring.
- **Keep graph and metric functions pure.** File I/O belongs only in
  `main`, `draw_graph` and the JSON write.
- **Use escapes, not raw separator characters,** in test strings (lesson
  from F-04).
- **The layout uses a fixed seed** (`spring_layout(seed=...)`), so the PNG
  is reproducible.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8972,"specSha256":"a34689052e557a11fe3f33888bda361b136eb1af2c190e3bbec0095bc7d4cf76","branch":"refs/heads/feature/character-interaction-graph","head":"bfcdd843055d7df81a97f4e82789de4a230e3e64","baseRef":"refs/heads/main","baseCommit":"bfcdd843055d7df81a97f4e82789de4a230e3e64","sourceTree":"276761dd8d56c8cc32328da2aada80c4dc2950b5","landing":"local-merge","absentOptional":[]} -->

## Try it now

From the repo root (local data only, no API call):

```powershell
.\.venv\Scripts\python.exe -m src.analysis.character_graph tt0134273
```

Expected: it prints `Wrote data\processed\character_graph\tt0134273.json and data\processed\character_graph\tt0134273.png`, then
`27 characters, 45 pairs, top: WELLES (45% of speeches)`. The JSON's
`merged_names` maps `WELLES' VOICE` and `WELLES VOICE` to `WELLES`,
`DINO VELVET'S VOICE` to `DINO VELVET` and `AMY'S VOICE` to `AMY`. The PNG
shows WELLES as the large central node, with `MARY'S VOICE` and two unlabeled
dots in a column on the right.
