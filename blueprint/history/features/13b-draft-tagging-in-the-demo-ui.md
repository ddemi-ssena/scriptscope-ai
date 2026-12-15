# Feature: Draft tagging in the demo UI

**From build-plan:** feature 13b
**Build attempt:** 1
**Branch:** feature/draft-tagging-in-the-demo-ui
**Status:** verified

## Goal

The local demo UI (`python -m src.web.app`) lets a writer pick how an uploaded
draft's scenes are tagged (none, local Ollama, or Gemini), warns before a
Gemini run that scene text goes to Google, and shows a scene progress count
while tagging runs, so drafts reach the emotion and arc sections that 13a
added to the report without the command line.

## In scope

- **Form (index.html / app.js):** a "Scene emotions" radio group shown only
  for "Upload a script", with three options and `None` selected by default:
  - None: no tagging (today's behaviour).
  - Local (Ollama, llama3.1:8b): "slow, about 12 s per scene; nothing leaves
    this machine".
  - Gemini (gemini-3.6-flash): selecting it shows a warning paragraph,
    linked to the group with `aria-describedby`: "Gemini sends this draft's
    scene text to Google. It uses about 1 request per 15 scenes of the free
    daily quota of 20, shared with corpus tagging. Needs GEMINI_API_KEY in
    .env."
  - The group is disabled while a job runs, like the other inputs.
  - The page lead "Nothing is uploaded anywhere else." becomes "Nothing
    leaves this machine unless you choose Gemini tagging."
- **API (`POST /api/jobs`):** a `tagger` form field, `none` (default),
  `ollama` or `gemini`. Any other value is 400 "tagger must be none, ollama
  or gemini."; a tagger other than `none` with an `imdb_id` is 400 "Scene
  tagging is for uploaded scripts; dataset films use their saved tags."
- **Job runner:** `run_coverage` builds the tagger with the same code as the
  CLI (a public `coverage.make_tagger(name) -> (generate, label, batch)`,
  which `main` also uses) and calls `run_report(..., tag=, tagger=,
  batch_size=, progress=)`. A missing `GEMINI_API_KEY` fails the job with the
  existing `RuntimeError` message, shown in the page alert.
- **Progress:** `run_report` gets a keyword `progress: Callable[[int, int,
  bool], None] | None` that `_tag_draft` calls with (scenes sent, total
  headed scenes, done) once before tagging (0, total, False), after every
  scene (False), and once when tagging ends, finished or stopped early
  (sent, total, True); printed progress lines are unchanged. `Job` gains
  `tagged: int | None`, `total: int | None` (both `None` when nothing is
  tagged) and `tagging_done: bool` (False until the done call) that the
  worker updates under the job lock; `GET /api/jobs/{id}` returns them.
- **Status line:** while a job runs with a total and `tagging_done` is
  false, the polite live status reads "Tagging scenes 34/110... 120 s";
  once tagging is done (also after an early stop, F-05) or without a total
  it reads "Analysing... N s".
- **Untagged-draft skip text:** `coverage.UNTAGGED_DRAFT` becomes neutral to
  both surfaces: "this draft was not tagged. Choose a scene tagger: Ollama
  (local) or Gemini (sends scene text to Google); on the command line,
  `--tagger ollama` or `--tagger gemini`."
- README: the demo UI tagging choice in one line.

## Out of scope

- Cancelling a running job, choosing the Ollama model or batch size,
  resuming earlier draft tags, tagging dataset films from the UI.
- Changes to the report sections themselves (13a already renders emotion,
  arc and caveats).
- Browser test tooling (none is configured; the UI is checked by hand).

## Build loop

`workflow.stepReview: feature`, `checkpointCommits: disabled`: build all steps,
run the focused tests per step, then `python -m pytest` once, then one final
review packet. `/complete` makes the single feature commit.

## Build steps

- [x] 1. **Report progress and shared tagger factory.** In
  `src/report/coverage.py` add the `progress` keyword to `run_report` /
  `_tag_draft`, make `make_tagger(name)` public returning
  `(generate, TAGGER_LABELS[name], batch)` and use it in `main`, and update
  `UNTAGGED_DRAFT`.
  Done when: `tests/test_report_coverage.py` shows progress calls
  `(0, 25)` first and `(25, 25)` last for a tagged draft, no calls for an
  untagged one, and the new skip text; existing CLI tests pass.
- [x] 2. **Jobs carry the tagger and progress.** `src/web/jobs.py`: the
  runner seam becomes `(imdb_id, file, use_llm, tagger, snapshot_dir,
  progress)`; `JobManager.start` takes `tagger`, `Job` gets `tagged`/`total`,
  and the worker's `progress` updates them under the lock; `run_coverage`
  passes the tagger and progress to `run_report`.
  Done when: `tests/test_web_jobs.py` shows a runner's progress calls
  visible through `get()` while it runs and after it ends, `run_coverage`
  passing `tag`/`batch_size` for `gemini` and none for `none` (with
  `make_tagger` faked), and a `RuntimeError` from `make_tagger` failing the
  job with its message.
- [x] 3. **API field.** `src/web/app.py` reads `tagger` with the 400s above
  and passes it to `jobs.start`.
  Done when: `tests/test_web_app.py` covers the default `none`, `gemini`
  with a file reaching the runner, an unknown value, and a tagger with an
  imdb_id (400, no job started), plus `tagged`/`total` in the job JSON.
- [x] 4. **Page.** `index.html` / `app.js`: the radio group, the Gemini
  warning, the lead text, sending `tagger` only for uploads, and the
  progress status line.
  Done when: by hand in a browser (the user starts the server): the group
  shows only for uploads, the warning appears only for Gemini, a Local run
  on a short draft shows "Tagging scenes n/N" and then a report with the
  Emotion section; `python -m pytest` passes.
- [x] 5. **Docs.** README line for the UI choice.
  Done when: README updated; `python -m pytest` passes.
- [x] 6. **Review repair (F-05).** The done call and `tagging_done` above,
  and the status line switching on it, so an early stop no longer leaves
  "Tagging scenes n/N" on screen.
  Done when: tests show the done call after a full run and after a stop
  (`(22, 25, True)`), `tagging_done` through `get()` and the job JSON, and
  `python -m pytest` passes.

## Files / areas

- `src/report/coverage.py` - `progress`, `make_tagger`, `UNTAGGED_DRAFT`
- `src/web/jobs.py`, `src/web/app.py`
- `src/web/static/index.html`, `src/web/static/app.js` (style.css only if
  the warning needs the existing `.hint`/`.alert`-like styling)
- `tests/test_report_coverage.py`, `tests/test_web_jobs.py`,
  `tests/test_web_app.py`
- `README.md`

## Data / contracts

- `POST /api/jobs` form: existing `imdb_id` | `file`, `use_llm`, plus
  `tagger` (`none` | `ollama` | `gemini`, default `none`). Errors are the
  existing `{"detail": "<message>"}` 400 shape.
- `GET /api/jobs/{id}`: `{"job_id", "status", "report_id", "error",
  "tagged", "total", "tagging_done"}`; `tagged`/`total` are integers while
  or after a tagged run, otherwise `null`; `tagging_done` is a boolean.
- Runner seam: `(imdb_id, file, use_llm, tagger, snapshot_dir, progress)`
  where `progress(sent, total, done)`.
- Tags stay in the report folder (`tags.jsonl`), copied with the rest of the
  report into the job's snapshot folder; no corpus write.

## Testing

- Fake runners and a faked `make_tagger`; no Gemini or Ollama call in tests.
- Thread-visible progress tested with an `Event`-gated fake runner, as the
  existing busy-job tests do.
- The page has no automated test (no browser test command); step 4 is a
  manual browser check that the user runs.
- Final: `python -m pytest`.

## Notes for the AI

- All new page text is static; report text stays in Vue interpolation,
  never `v-html`.
- Keep CRLF line endings in Python files that have them.
- Do not start the dev server; ask the user to run `python -m src.web.app`
  for step 4.
- Do not touch `.env`, `draft.txt` or the corpus tag folder.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":7774,"specSha256":"c06bcf33c3f06525497220593337c2575a090b3de95790c051348baa7278827e","branch":"refs/heads/feature/draft-tagging-in-the-demo-ui","head":"b60a85d657dd4029c863b79e41d1253496854c7b","baseRef":"refs/heads/main","baseCommit":"911b537273c639879ca656d000cdd98e262d3f3c","sourceTree":"c6bc4993226c974d5585e888bf72d9a0d23ee15f","landing":"local-merge","absentOptional":[]} -->

## Findings

### 13b/F-05 [P3] closed - Status line stays on "Tagging scenes n/N" after tagging stops early

**File:** src/web/static/app.js:86
**Found:** 2026-12-15 by /audit independent (scope: current; lenses: quality, security, performance, tests)
**Why it matters:** The poll shows "Tagging scenes" while `job.total && job.tagged < job.total`.
When `_tag_draft` stops early (Gemini quota, retries, Ollama down; src/report/coverage.py:121-124)
the run goes on to the report and, with "Write an assessment" ticked, to the roughly 3 minute local
assessment, but `tagged` never reaches `total`. So the live status keeps saying
"Tagging scenes 30/110... N s" until the job ends. This follows the spec's literal switch condition
(tagged == total), so it is a UX gap and not a contract break. The report's caveat still explains
the early stop.
**Suggested fix:** When `_tag_draft` returns, report one final `(total, total)` call, or have the
worker record that tagging has ended, so the page switches to "Analysing...". Needs a spec decision
on what the count should show after an early stop. Nothing current is lost.
**Resolution:** `progress` now takes a third `done` argument: `_tag_draft` reports `(sent, total, True)` in a `finally` once tagging ends, finished or stopped early; `Job.tagging_done` carries it and app.js shows "Tagging scenes n/N" only while `!job.tagging_done`. Tests cover the done call after a full run and after a stop at 22/25, and `tagging_done` through `get()` and the job JSON. Fixed in step 6 by /implement, 2026-12-15.
Closed 2026-12-15 by /audit independent (fresh subagent, claude-opus-5-5) against
911b537..b60a85d: `_tag_draft` (src/report/coverage.py:107-133) reports `(sent_so_far, total, True)` in a
`finally` on finish, early stop and unexpected error; `JobManager._run` stores it under the job lock
(src/web/jobs.py:75-77); app.js:86 shows the count only while `job.total && !job.tagging_done`. Tests
`test_progress_reports_done_after_an_early_stop`, `test_progress_is_visible_while_running_and_after` and the
job JSON test cover it; no new defect introduced.

## Independent review

**Status:** passed
**Target commit:** b60a85d657dd4029c863b79e41d1253496854c7b
**Base commit:** 911b537273c639879ca656d000cdd98e262d3f3c
**Base ref:** main
**Spec hash:** c06bcf33c3f06525497220593337c2575a090b3de95790c051348baa7278827e
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-15T12:31:00Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-15T12:33:00Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Handoff

Review the active spec and the complete `911b537273c639879ca656d000cdd98e262d3f3c..b60a85d657dd4029c863b79e41d1253496854c7b` delta in a fresh
session or isolated subagent without the builder conversation. Run all Audit lenses from scratch.
Run Check when required above. Do not edit product code, accept findings, or
reuse the existing findings as the review scope.

### Commands

- `git rev-parse HEAD`: pass (equals Target commit)
- `git merge-base main b60a85d`: pass (equals Base commit)
- `sha256sum blueprint/context/current-feature.md`: pass (equals Spec hash; spec is tracked, no snapshot)
- `git status --porcelain=v1 --untracked-files=all`: pass (only review.md and findings.md differ)
- `git diff 911b537..b60a85d`: reviewed in full (11 files, both commits)
- `.venv/Scripts/python -m pytest -q`: pass (540 passed, 1 third-party deprecation warning)

### Evidence

- Form: `tagger` is checked against `coverage.TAGGERS` before use (src/web/app.py:46-47) and rejected with an imdb_id (app.py:59-60), both with the spec's exact 400 messages; tests cover default, gemini, unknown and dataset cases with no job started.
- Thread safety: the worker's `progress` closure writes `tagged`/`total`/`tagging_done` under `JobManager._lock` (src/web/jobs.py:75-77); `get()` copies with `dataclasses.replace` under the same lock; no call path holds the lock while calling the runner.
- Done call: `_tag_draft` reports `(sent_so_far, total, True)` in a `finally` after the writer closes, on finish, early stop or unexpected error (src/report/coverage.py:107-133); tested at 25/25 and 22/25.
- Missing GEMINI_API_KEY: `make_gemini_generate` raises RuntimeError at construction (src/analysis/scene_tagger.py:334-339), inside the worker before `run_report`, so the job fails with that message; tested with `make_tagger` faked.
- Privacy: the Gemini warning shows only when Gemini is selected, linked via `aria-describedby` on the group; the lead text and the Ollama option say nothing leaves the machine; `tagger` is sent only for uploads (app.js:57).
- Safe rendering: all new page text is static; no `v-html` or `innerHTML` added; the existing test asserts `v-html` is absent from the page.
- Vue chain: the IMDb `<div v-else>` now pairs with the new fieldset's `v-if="source === 'file'"`, which has the same condition as the file div, so rendering is unchanged.
- Standards: CRLF line endings preserved in every changed Python, JS and HTML file; no em dash, en dash or ellipsis characters added; `make_tagger` is shared by `main` and `run_coverage`.
- Performance: one lock acquisition per scene and a 2 s poll; no unbounded work added.

### Findings

- None new. F-05 [P3] closed after re-review of src/web/static/app.js and src/report/coverage.py. F-04 [P3] stays `fixed` (its files are outside this delta; non-blocking).

### Remaining risk

- No browser test command is configured; the page (group visibility, Gemini warning, "Tagging scenes n/N" status) was reviewed from source only, and the step 4 manual browser check by the user is the only runtime UI evidence.
- No lint, format or typecheck command is configured.
- Real Ollama and Gemini backends were not exercised (tests use fakes by design).

## Try it now

Start the demo UI and open http://127.0.0.1:8000:

```powershell
python -m src.web.app
```

With "Upload a script", the "Scene emotions" group offers None (default),
Local (Ollama) and Gemini; choosing Gemini shows the warning that scene text
goes to Google. Upload a draft with Local chosen (Ollama running): the status
line counts "Tagging scenes n/N... s", then "Analysing... s", and the report
shows the Emotion section and the "Scene emotions were tagged by
llama3.1:8b (ollama, local)" caveat. Choosing "Dataset film" hides the group.
