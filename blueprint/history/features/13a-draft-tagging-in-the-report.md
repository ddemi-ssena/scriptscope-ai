# Feature: Draft tagging in the report

**From build-plan:** feature 13a
**Build attempt:** 1
**Branch:** feature/draft-tagging-in-the-report
**Status:** verified

## Goal

An uploaded draft (`coverage report --file`) can have its scenes tagged with
emotion and narrative function by a backend the writer picks, so the draft's
report gets the emotion section, the arc comparison and arc-aware reference
films that dataset films already get (Features 3a, 12a, 12b). Nothing is
tagged unless the writer asks; the tags stay in the draft's report folder and
never enter the corpus tag folder.

## In scope

- `--tagger none|ollama|gemini` on `python -m src.report.coverage report`,
  default `none`. Allowed only with `--file`; with an imdb_id it is a parser
  error (dataset films use their saved corpus tags).
- `gemini` prints a one-line notice before tagging that scene text is sent to
  Google Gemini (`gemini-3.6-flash`), and sends scenes in batches of 15
  (`corpus.DEFAULT_BATCH`, `BATCH_RESPONSE_SCHEMA`). `ollama` uses the local
  default model (`llama3.1:8b`), one scene per request. A missing
  `GEMINI_API_KEY` fails before any tagging, with the existing message.
- Progress lines while tagging (`<n>/<total> scenes`), every 10 scenes, as
  the scene tagger CLI prints them.
- Tags go to `<report folder>/tags.jsonl` (e.g.
  `data/processed/reports/file-my-draft/tags.jsonl`), replaced on every tagged
  run; a run with `--tagger none` leaves any earlier file untouched but does
  not read it. `data/processed/scene_analysis/` is never written for a draft.
- Report sections for a tagged draft:
  - **Emotion:** filled from the draft's tags (same `emotion_summary`); the
    existing "Emotion covers only X of Y scenes" caveat covers partial runs.
  - **Arc:** compared with the arc norms exactly as for dataset films,
    including the existing skip reasons (too few/unspread tags, no arc norms)
    and the small-norms caveat.
  - **Reference films:** draft references alternate structure matches and
    arc matches (when the draft has an arc), the way `similar_to_film`
    alternates; without an arc they stay structure-only as today.
  - A caveat names the tagger: "Scene emotions were tagged by <model>
    (<backend>)."
- Partial runs still produce a report:
  - `GeminiStopped` (daily quota, exhausted retries) or an Ollama
    `RuntimeError` (not running, model missing, HTTP error) stops tagging;
    the scenes saved so far are used and a caveat says tagging stopped early,
    with the error message. So does any other error raised by the backend
    call itself: a read `TimeoutError`, Ollama's empty-answer `ValueError`,
    or a Gemini `APIError` (e.g. 400/403); errors outside the backend call
    still abort the report.
  - If no scene was tagged, Emotion and Arc are skipped with
    "scene tagging stopped before any scene was tagged: <message>".
  - Per-scene bad answers (`TaggingError`) are left untagged, as in the
    corpus run.
- Untagged draft skip reasons replace "scene tagging runs only on dataset
  films." with: Emotion: "this draft was not tagged. Pass `--tagger ollama`
  (local) or `--tagger gemini` (sends scene text to Google)."; Arc: "this
  draft was not tagged (see Emotion)."
- Module docstring and README updated: drafts can be tagged; scene text
  leaves the machine only with `--tagger gemini`.

## Out of scope

- The demo UI choice, privacy warning and progress count (13b). The web job
  runner keeps calling `run_report` without tagging.
- Resuming a draft's earlier tags, choosing the Ollama model or batch size
  from the CLI, adding draft tags to norms, RAG or the corpus.
- Changing the tagger prompt, schema or retry behaviour.

## Build loop

`workflow.stepReview: feature`, `checkpointCommits: disabled`: build all steps,
run the focused tests per step, then `python -m pytest` once, then one final
review packet. `/complete` makes the single feature commit.

## Build steps

- [x] 1. **Draft references with an arc.** In `src/rag/store.py` give
  `similar_to_scenes` an optional `arc: dict[str, float] | None = None`; with
  an arc it alternates the structure list and an `ARC` query list (shared
  alternation helper with `similar_to_film`, no behaviour change there).
  Done when: new tests in `tests/test_rag_store.py` show alternation and
  dedup with an arc and unchanged structure-only results without one;
  existing RAG tests pass.
- [x] 2. **Tag the draft in `run_report`.** Add keyword parameters
  `tag: Generate | None = None`, `tagger: str | None = None` (label, e.g.
  `gemini-3.6-flash (gemini)`), `batch_size: int = 1` and a `show` printer
  (default `print`); `tag` with an imdb_id raises `ValueError`. For a file
  with `tag`, run `tag_scenes` on the draft scenes through
  `analysis_writer(folder / "tags.jsonl", keep=False)`, catch
  `GeminiStopped`/`RuntimeError` as partial, read the saved tags back with
  `read_analyses`, and feed them to curves, emotion, arc and references with
  the caveats and skip reasons above.
  Done when: `tests/test_report_coverage.py` covers a fully tagged draft
  (emotion, arc table, arc references, tagger caveat, `tags.jsonl` in the
  report folder, nothing in the corpus tag folder), a stop after some scenes
  (partial caveat), a stop before any scene (skip reasons), the untagged
  draft's new skip reasons, and `tag` with an imdb_id rejected.
- [x] 3. **CLI option.** `--tagger {none,ollama,gemini}` in `main`, with the
  parser error for an imdb_id, the Gemini notice, `load_dotenv` and
  `make_gemini_generate(schema=BATCH_RESPONSE_SCHEMA)` with batch 15, or
  `make_ollama_tag_generate()`; a `tag_generate` test seam on `main`; the
  summary lines after the run unchanged.
  Done when: CLI tests show `--tagger gemini` prints the notice and fills
  emotion with a fake generate, `--tagger` with an imdb_id exits with a
  parser error, and the default runs no tagger.
- [x] 4. **Docs.** Coverage module docstring and README (run commands, the
  privacy sentence, Limitations if it says drafts get no emotion).
  Done when: README shows the `--tagger` commands; `python -m pytest` passes.
- [x] 5. **Review repairs (F-05, F-06, F-07).** Arc uses the spec's
  "scene tagging stopped before any scene was tagged: <message>" text when
  tagging stopped before any scene (F-05); progress lines are flushed (F-06);
  backend-call errors (`TimeoutError`, `ValueError`, Gemini `APIError`) from
  the tagger's `generate` become a partial stop instead of aborting (F-07).
  Done when: tests cover the arc text, a timeout after some scenes and an
  empty-answer `ValueError` before any scene giving a report, and a
  non-backend error still raising; `python -m pytest` passes.

## Files / areas

- `src/report/coverage.py` - option, tagging, sections, caveats, docstring
- `src/rag/store.py` - `similar_to_scenes` with an arc
- `tests/test_report_coverage.py`, `tests/test_rag_store.py`
- `README.md`
- Reused unchanged: `scene_tagger.tag_scenes`, `analysis_writer`,
  `make_gemini_generate`, `make_ollama_tag_generate`, `BATCH_RESPONSE_SCHEMA`,
  `curves.read_analyses`/`build_curves`, `arc.arc_features`,
  `documents.arc_note`, `corpus.DEFAULT_BATCH`

## Data / contracts

- `tags.jsonl`: one `SceneAnalysis` JSON line per tagged headed scene, the
  same format as `data/processed/scene_analysis/<imdb_id>.jsonl`.
- `CoverageReport` schema unchanged; the tagger and partial runs appear as
  caveats, the skip reasons as `skipped` strings.
- `run_report(...)` keeps its current positional order; new parameters are
  keyword arguments with defaults, so `src/web/jobs.py` is unchanged.

## Testing

- Fake `generate` functions only; no Gemini or Ollama call in tests. A fake
  that raises `GeminiStopped` / `RuntimeError` after N scenes covers partial
  runs.
- Reuse the `env` / `arc_env` fixtures in `tests/test_report_coverage.py`
  (arc norms, HashEmbedding store) and a draft text with 20+ headed scenes.
- Final: `python -m pytest`.

## Notes for the AI

- Keep CRLF line endings in Python files that have them.
- The draft's headed scenes are the tagging set (`headed_scenes`); the
  front-matter scene is skipped by `tag_scenes` as usual.
- Do not touch the user's untracked `draft.txt`, `.env`, or the corpus tag
  folder. Never call the real Gemini or Ollama from tests or as a check.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":8314,"specSha256":"ae25e72ac0d7bfe165ec221fd8dec567c2fa90d11c2501b038c9bd4229f31de6","branch":"refs/heads/feature/draft-tagging-in-the-report","head":"156759472b73b181abe350b7f07f3d3a210b86f9","baseRef":"refs/heads/main","baseCommit":"f9bbaebab9498384b2210c4e55e727ad8720f7c7","sourceTree":"b96195385590dd9d41e7b7a5381d87e903051d04","landing":"local-merge","absentOptional":[]} -->

## Findings

### 13a/F-05 [P3] closed - Arc skip reason after a stop before any scene differs from the spec wording

**File:** src/report/coverage.py:230
**Found:** 2026-12-15 by /audit independent (scope: current; lens: quality)
**Why it matters:** The spec (In scope, Partial runs) says that when no scene was
tagged, "Emotion and Arc are skipped with 'scene tagging stopped before any scene
was tagged: <message>'". Emotion uses that string, but Arc gets "no scene of this
draft was tagged (see Emotion)." and
`test_ollama_down_before_any_scene_skips_emotion_and_arc` pins the different text.
The reader still reaches the reason through Emotion, so it is a small contract
drift, not a defect.
**Suggested fix:** Pick one: use the spec string for `skipped["arc"]` in that
branch, or amend the spec to the "(see Emotion)" pointer form, which matches the
untagged-draft arc text. Either way the user decides, since it is shipped text
against the approved spec. No current requirement is lost.
**Resolution:** Arc now uses the spec text "scene tagging stopped before any scene was tagged: <message>" when tagging stopped before any scene; the test pins it. Fixed in step 5 by /implement, 2026-12-15. Closed 2026-12-15 by /audit independent (fresh subagent, target 1567594): src/report/coverage.py `skipped["arc"]` uses the spec string when `emotion is None and stopped is not None`; `test_ollama_down_before_any_scene_skips_emotion_and_arc` and `test_empty_backend_answer_before_any_scene_skips_emotion_and_arc` pin it; no new defect.

### 13a/F-06 [P3] closed - Draft tagging progress lines are not flushed

**File:** src/report/coverage.py:108
**Found:** 2026-12-15 by /audit independent (scope: current; lens: quality)
**Why it matters:** The spec asks for progress lines "as the scene tagger CLI
prints them"; that CLI prints with `flush=True` (src/analysis/scene_tagger.py:491).
`run_report` defaults `show` to plain `print`, and `main` does not override it, so
with stdout redirected or piped (block-buffered) the "Tagging N scenes" and
"n/total scenes" lines of a long Ollama run do not appear until the buffer fills
or the run ends. The Gemini notice itself is flushed.
**Suggested fix:** Pass `show=lambda line: print(line, flush=True)` from `main`
(or default `show` to `functools.partial(print, flush=True)`). Nothing is lost.
**Resolution:** run_report's `show` defaults to `functools.partial(print, flush=True)`; a test checks the default. Fixed in step 5 by /implement, 2026-12-15. Closed 2026-12-15 by /audit independent (fresh subagent, target 1567594): `main` passes no `show`, so the flushed default prints the "Tagging N scenes" and "n/total scenes" lines; the Gemini notice is flushed separately; no new defect.

### 13a/F-07 [P3] closed - Some backend errors escape the partial-run handling

**File:** src/report/coverage.py:101
**Found:** 2026-12-15 by /audit independent (scope: current; lens: quality)
**Why it matters:** `_tag_draft` catches `GeminiStopped` and `RuntimeError`, as
the spec lists. By reading, other errors still escape and abort the whole report
after tags.jsonl has already been truncated and partly rewritten: an Ollama read
timeout during `getresponse` (raw `TimeoutError`, not wrapped as `URLError`),
Ollama's `ValueError("Ollama's answer has no text response.")` in
src/llm/ollama.py:39 (a `ValueError`, not `TaggingError`, so `tag_scenes` does
not treat it as a per-scene failure), and Gemini 400/403 client errors that
`make_gemini_generate` re-raises unchanged. Not reproduced; the spec scopes
partial handling to the two listed types, and the scene tagger CLI behaves the
same.
**Suggested fix:** If a long draft run should always yield a report, also catch
`TimeoutError` (and decide on the Ollama `ValueError`) in `_tag_draft`, with a
fake-generate test. Needs a user decision because it widens the spec.
**Resolution:** The spec now covers backend-call errors: `_guarded` turns `TimeoutError`, `ValueError` and Gemini `APIError` raised by the tagger's generate into a partial stop (`BackendStopped`); tests cover a timeout after 24 scenes, an empty-answer ValueError before any scene, a 403 ClientError, and a KeyError that still aborts. Fixed in step 5 by /implement, 2026-12-15. Closed 2026-12-15 by /audit independent (fresh subagent, target 1567594): `_guarded` wraps only the `generate` call, so `TaggingError` (a `ValueError` raised by `parse_response` outside it) is still a per-scene failure; batch answers are parsed without raising; `BackendStopped` subclasses `RuntimeError` and is caught in `_tag_draft` after the writer has flushed each saved line; no new defect.

## Independent review

**Status:** passed
**Target commit:** 156759472b73b181abe350b7f07f3d3a210b86f9
**Base commit:** f9bbaebab9498384b2210c4e55e727ad8720f7c7
**Base ref:** main
**Spec hash:** ae25e72ac0d7bfe165ec221fd8dec567c2fa90d11c2501b038c9bd4229f31de6
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-15T11:38:52Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-15T11:41:04Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Commands

- `git rev-parse HEAD`, `git merge-base main HEAD`, `sha256sum blueprint/context/current-feature.md`, `git status --porcelain --untracked-files=all`: pass (HEAD, merge base and spec hash match the request; only review.md and findings.md differ)
- `git diff f9bbaeb..1567594`: pass (whole delta reviewed: README.md, build-plan.md, current-feature.md, project-overview.md, src/rag/store.py, src/report/coverage.py, tests/test_rag_store.py, tests/test_report_coverage.py)
- `.venv/Scripts/python -m pytest -q`: pass (529 passed, 1 third-party deprecation warning)

### Evidence

- src/rag/store.py: `_alternate` is the old `similar_to_film` loop moved verbatim; `similar_to_scenes` without an arc returns the same structure query as before.
- src/report/coverage.py: `--tagger` is parser-rejected without `--file`; `run_report(tag=..., imdb_id=...)` raises `ValueError`; tags go to `<report folder>/tags.jsonl` through `analysis_writer(keep=False)`; `--tagger none` neither reads nor writes it; TAGS_DIR is only read for dataset films.
- Partial runs: `_guarded` limits `TimeoutError`/`ValueError`/`APIError` handling to the backend call; `GeminiStopped` and Ollama `RuntimeError` are caught in `_tag_draft`; per-scene `TaggingError` and batch parse failures stay per-scene.
- Gemini path prints the flushed notice before `make_gemini_generate`, which raises the existing missing-key `RuntimeError` before any tagging; batch size 15 with `BATCH_RESPONSE_SCHEMA`; Ollama is one scene per request.
- src/web/jobs.py calls `run_report` with keywords only and is unchanged, so the demo UI never tags.
- Tests use fake generate functions only; no Gemini or Ollama call. No em/en dashes or ellipses in added lines.

### Findings

- None new. F-05, F-06, F-07 (P3) closed after re-review of src/report/coverage.py. F-04 (P3, fixed) is outside this delta and was not re-examined.

### Remaining risk

- `_make_tagger` (real `load_dotenv` plus `make_gemini_generate(schema=BATCH_RESPONSE_SCHEMA)` or `make_ollama_tag_generate()`) is bypassed by the `tag_generate` seam in tests, so that wiring is verified by reading only; no real Ollama or Gemini run was made.
- The "Scene emotions were tagged by <tagger>." caveat is also added when tagging stopped before any scene; the skip reasons state the stop, so this is wording only.
- Check was not required and was not run. No lint, format or typecheck command is configured. No browser tests are configured (the demo UI is out of scope for 13a).

## Try it now

Tag a draft locally (Ollama running, `llama3.1:8b` installed; no text leaves the machine):

```powershell
python -m src.report.coverage report --file <your_draft>.txt --no-llm --tagger ollama
```

Expect a `Tagging N scenes with llama3.1:8b (ollama, local)` line, progress
every 10 scenes, and `emotion: filled`. The report folder
`data/processed/reports/file-<name>/` holds `tags.jsonl` and a `report.md`
with the Emotion section and the "Scene emotions were tagged by ..." note; a
draft with 20+ well-spread tagged scenes also gets the arc table and arc
matches among the reference films. `--tagger gemini` prints the
"sends the draft's scene text to Google Gemini" notice first and uses about 8
requests for a 110-scene draft.
