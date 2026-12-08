# Feature: Local coverage demo UI

**From build-plan:** feature 8
**Build attempt:** 1
**Type:** Feature
**Status:** verified
**Branch:** `feature/local-coverage-demo-ui`

## Goal

A local web page for the Script Doctor report (Feature 7). The user uploads a
screenplay (`.txt` or `.pdf`) or enters a dataset `imdb_id`, chooses whether
the local model writes an assessment, starts the analysis, and reads the
report beside its emotion/pacing and character-network charts.

- FastAPI serves a small JSON API and one static Vue page.
- Reports run as a background job the page polls, because a report with the
  local model takes about 3 minutes.
- Everything stays on this machine: the server listens on `127.0.0.1` only.

## In scope

- **Server** (`python -m src.web.app`):
  - uvicorn on `127.0.0.1:8000`, fixed (no host option), so the API is never
    reachable from the network;
  - prints the URL on start.
- **API** (JSON unless stated):
  - `POST /api/jobs` (multipart form) starts a report. Fields:
    - `imdb_id` (text) **or** `file` (upload); exactly one;
    - `use_llm`: `true`/`false`, default `false`.
    - Answers `202 {"job_id", "status": "running"}`.
    - `400 {"detail": "<message>"}` when:
      - both or neither of `imdb_id` and `file` are given;
      - `imdb_id` doesn't match `^tt\d+$`;
      - the file isn't `.txt` or `.pdf`, or is over 5 MB;
      - a `.txt` file isn't UTF-8;
      - a PDF can't be read or has no extractable text ("scanned PDFs are
        not supported").
    - `409` while another job is running (one job at a time).
  - `GET /api/jobs/{job_id}` returns
    `{"job_id", "status": "running"|"done"|"failed", "report_id", "error"}`.
    `report_id` is set when done; `error` is a message when failed. Unknown
    id: `404`.
  - `GET /api/jobs/{job_id}/report` returns that job's own copy of
    `report.json` (`CoverageReport`). Review change: when a job finishes, its
    report folder is copied to `data/processed/web_jobs/<job_id>/report/`, so
    a later run of the same film can't replace what the page shows.
    - Only the id of a known, finished job reaches the filesystem; anything
      else is `404`.
  - `GET /api/jobs/{job_id}/charts/{name}`: `name` is `curves.png` or
    `graph.png` only, from the same copy. Returns the PNG; `404` otherwise.
  - `GET /` serves `index.html`; `/static/...` serves the page's files.
- **Uploads** (`src/web/uploads.py`):
  - `upload_text(filename, data)` returns the script text:
    - `.txt` is decoded as UTF-8;
    - `.pdf` text comes from `pypdf`, pages joined with newlines.
  - `safe_stem(filename)` keeps only the file name's stem:
    - characters outside `[A-Za-z0-9 _.-]` become `_`;
    - trimmed to 80 characters;
    - an empty result becomes `script`.
  - The text is saved as `data/processed/web_jobs/<job_id>/upload/<safe_stem>.txt` and
    passed to `run_report(file=...)`, so the report title is the uploaded
    name and its id is `file-<slug>` (Feature 7's rule).
  - Uploaded files are never executed or served back.
- **Jobs** (`src/web/jobs.py`): `JobManager`
  - an in-memory dict and one worker thread per job;
  - `start(...)` raises `JobBusy` while a job runs;
  - finished jobs stay in memory until the server stops.
  - The runner is injectable; by default it calls
    `run_report(imdb_id=..., file=..., generate=make_ollama_generate() if use_llm else None)`.
  - Errors from the runner:
    - expected ones (`ValueError`, `FileNotFoundError`, `RuntimeError`) mark
      the job `failed` with their message (for example "Ollama isn't
      running…" or "No film with imdb_id…");
    - anything else marks it `failed` with "Unexpected error; see the server
      log." and logs the traceback.
- **Page** (`src/web/static/index.html` and `app.js`, Vue 3 global build
  vendored as `src/web/static/vue.global.prod.js`, pinned version in the
  file's header comment):
  - **Form:**
    - a "Source" choice: upload a file / dataset film;
    - a labelled file input (`accept=".txt,.pdf"`) or a labelled `imdb_id`
      input with a hint ("e.g. tt0134273");
    - a checkbox "Write an assessment with the local model (about 3
      minutes; Ollama must be running)";
    - an "Analyse" button, disabled while a job runs.
  - **States:**
    - idle;
    - running: status text with elapsed seconds in an `aria-live="polite"`
      region, polling every 2 s;
    - failed: the error message in a `role="alert"` box, with the form usable
      again;
    - done: the report renders and focus moves to its heading.
  - **Report view**, rendered from the JSON, in the Feature 7 section order:
    - Overview, Pacing (with the curves chart), Emotion, Characters (with the
      network chart), Reception, Reference films, Assessment, Caveats;
    - a skipped section shows its reason;
    - charts have alt text.
  - **Safe rendering:** all report text, including the model's assessment, is
    shown with Vue text interpolation (never `v-html`). The assessment is
    plain text in a `white-space: pre-wrap` block; its markdown is not
    rendered.
- **Dependencies:** add `fastapi`, `python-multipart`, `uvicorn` and `pypdf`
  to `requirements.txt`. `httpx`, needed by FastAPI's `TestClient`, is
  already installed.
- **Docs:**
  - the `AGENTS.md` Commands section gains "Run the demo UI:
    `python -m src.web.app`";
  - the `coding-standards.md` Stack line "No web framework, UI, or database
    yet" becomes "FastAPI + a no-build Vue page for the local demo; no
    database".

## Out of scope

- Accounts, auth, CORS, HTTPS, network access, deployment.
- Persisting jobs across restarts, a job list or history page, cancelling a
  job, several jobs at once.
- Rendering the assessment's markdown, editing reports, downloads beyond the
  charts.
- OCR for scanned PDFs, character-cue detection for uploads, `.fdx` or other
  formats.
- An npm/Vite toolchain, Vue single-file components, a browser test runner.
- Changes to Feature 7's report logic.

## Build loop

`workflow.stepReview` is `feature`. Build all steps, then present one review
packet. Checkpoint commits are disabled. `/complete` makes the single feature
commit.

## Build steps

- [x] **Step 1 - Uploads and jobs (no web framework)**
  - Install `pypdf` into `.venv` and add it to `requirements.txt`.
  - `src/web/__init__.py`, `src/web/uploads.py` (`upload_text`,
    `safe_stem`, `UploadError`) and `src/web/jobs.py` (`JobManager`, `Job`,
    `JobBusy`).
  - Tests:
    - `tests/test_web_uploads.py`:
      - UTF-8 text;
      - non-UTF-8 text;
      - a real one-page PDF made in the test (pypdf writes it, or bytes are
        embedded);
      - a PDF with no text, and corrupt PDF bytes;
      - wrong extension and the size limit;
      - `safe_stem` cases.
    - `tests/test_web_jobs.py`:
      - a done job, with a fake runner returning a `report_id`;
      - a failed job with an expected error's message;
      - an unexpected error and its generic message;
      - `JobBusy` while running (the fake runner waits on an event).

  *Done when:* those tests pass.

- [x] **Step 2 - FastAPI app**
  - Install `fastapi`, `python-multipart` and `uvicorn` and add them to
    `requirements.txt`.
  - `src/web/app.py`:
    - `create_app(jobs: JobManager | None = None, reports_dir: Path | None = None)`
      with the endpoints above;
    - `main()` runs uvicorn on `127.0.0.1:8000`.
  - Update `AGENTS.md` Commands and the `coding-standards.md` Stack line.
  - Tests in `tests/test_web_app.py` (`TestClient`, fake runner, `tmp_path`
    reports):
    - every `400` case, `409`, the `202` → done flow, and the job `404`;
    - report JSON;
    - `404` for a bad report id (including `..%2F` and `tt1/../x`), a
      missing report and an unknown chart name;
    - the PNG content type;
    - `GET /` returns the page.

  *Done when:* those tests pass.

- [x] **Step 3 - Vue page**
  - Download a pinned Vue 3 global production build into
    `src/web/static/vue.global.prod.js`, recording its version and source URL
    in a header comment.
  - Write `index.html` (markup and form) and `app.js` (state, polling,
    report view), plus a small `style.css` (readable column, chart width
    100%, visible focus).
  - Manual browser check: the user starts `python -m src.web.app`; Playwright
    then drives:
    - the dataset film `tt0134273` with the model off: running, then done,
      with all sections and both charts;
    - a small `.txt` upload: characters and reception show their skip
      reasons;
    - a bad `imdb_id`: an alert shows.
    - Screenshots are saved to the scratchpad, never committed.

  *Done when:*
  - `python -m pytest` passes;
  - the three browser flows above behave as described, with screenshots;
  - the browser console shows no errors.

## Files / areas

- **New:**
  - `src/web/__init__.py`, `src/web/uploads.py`, `src/web/jobs.py` and
    `src/web/app.py`;
  - `src/web/static/index.html`, `app.js`, `style.css` and
    `vue.global.prod.js`;
  - `tests/test_web_uploads.py`, `tests/test_web_jobs.py` and
    `tests/test_web_app.py`.
- **Changed:** `requirements.txt`, `AGENTS.md` (Commands) and
  `blueprint/context/coding-standards.md` (Stack line).
- **Reused, unchanged:** `src.report.coverage.run_report` and
  `REPORTS_DIR`, `src.report.assessment.make_ollama_generate`,
  `src.report.render.CURVES_PNG`/`GRAPH_PNG`, and
  `src.schemas.coverage.CoverageReport`.
- **Generated, gitignored:** `data/processed/web_jobs/` and
  `data/processed/reports/`.

## Data / contracts

- **Job JSON:** `{"job_id": str (uuid4 hex), "status": "running"|"done"|"failed",
  "report_id": str | null, "error": str | null}`.
- **Report JSON:** exactly Feature 7's `CoverageReport` as saved on disk.
- **Errors:** FastAPI's `{"detail": "<message>"}` with `400`, `404` or
  `409`.
- **Upload limit:** 5 MB. Formats: `.txt` (UTF-8) and `.pdf` with a text
  layer.
- **Limits:** one running job; no job persistence.

## Testing

- pytest only; no browser runner is configured, so the page is checked
  manually with Playwright and screenshots in Step 3.
- Tests never touch `data/`, never call Ollama, and never start a real server
  (`TestClient` runs the app in-process).
- The job runner is faked; thread completion is awaited with a timeout, never
  a sleep loop.

## Notes for the AI

- Never use `v-html`; the assessment and all script-derived text (headings,
  character names, titles) are untrusted.
- Uploaded names are only used through `safe_stem`; report ids and chart
  names are matched against fixed patterns before touching the filesystem.
- Keep the job manager small: a dict, a lock and a thread. No queue, no
  persistence.
- Starting the server for the browser check is the user's action; ask them
  to run `python -m src.web.app`.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":10766,"specSha256":"ef2b54e4a14d3d411c6c8794fc2c91819dd0ab6fa7c851b4165a9a52f363ddef","branch":"refs/heads/feature/local-coverage-demo-ui","head":"a09487f8a061622049c2abb414209f8af2cb664d","baseRef":"refs/heads/main","baseCommit":"a09487f8a061622049c2abb414209f8af2cb664d","sourceTree":"352b90f3fd5d21cdd94105bc8b0c57278f2f01f7","landing":"local-merge","absentOptional":[]} -->

## Browser check

Playwright against the user's running server on 2026-12-08 (screenshots kept
outside the repo):

- Dataset film `tt0134273`, model off: report ready in 4-6 s; 8 sections in
  order; curves and network charts load with alt text; focus moves to the
  report heading.
- Upload `Rainy Night.txt`: titled "Rainy Night"; pacing chart only;
  emotion, characters, reception and assessment show their skip reasons;
  5 structure-matched reference films and the plain-text caveat.
- `imdb_id` `8MM`: alert "An imdb_id looks like tt0134273." receives focus.
- A 409 from a concurrent run showed the busy alert. The user then ran 8MM
  with the local model from the page and got an assessment.
- Fixed during the check: valence thirds rendered as "+0, +0.0, +0.00"
  (`Array.map` passed the index as the digit count), and a favicon 404.
- Review change: each finished job copies its report folder to
  `data/processed/web_jobs/<job_id>/report/`, and the page reads
  `/api/jobs/{job_id}/report` and `/charts/{name}`, so a later run of the same
  film can't replace what a page shows. Rechecked in the browser after the
  change (all three flows).
- Console: no script errors; only the browser's own log of the expected 400
  and 409 responses.

Known rough edges: a skipped assessment reads "skipped with --no-llm."
(Feature 7 wording); an earlier report stays visible under a new error; jobs
are forgotten on server restart (reports stay on disk).

## Try it now

From the repo root, start the server (local only) and open
http://127.0.0.1:8000:

```powershell
.\.venv\Scripts\python.exe -m src.web.app
```

1. Choose **Dataset film**, enter `tt0134273`, press **Analyse**: within
   seconds the 8MM report appears with the curves and network charts.
2. Choose **Upload a script** and pick a `.txt` or text-based `.pdf`
   screenplay: pacing and reference films show; characters and reception say
   why they are skipped.
3. Tick the local-model box and analyse `tt0134273` again (Ollama running,
   `llama3.1:8b` pulled): after about 3 minutes an Assessment section appears
   as plain text.
4. Enter `8MM` as the IMDb id: a red alert explains the expected format.
