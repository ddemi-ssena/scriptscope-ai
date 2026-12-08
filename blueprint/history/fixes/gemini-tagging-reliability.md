# Fix: Gemini tagging reliability

**Type:** Fix
**Status:** verified
**Branch:** `fix/gemini-tagging-reliability`

## The problem

Gemini tagging (`src/analysis/scene_tagger.py` and the benchmark `tag` command
in `src/benchmark/emotion_benchmark.py`) breaks on the free tier's normal
failures:

- **Timeouts and outages crash the run.** A 504 `DEADLINE_EXCEEDED` or another
  5xx error propagates as a traceback. Retries are off on purpose
  (`attempts=1`), so nothing tries again.
- **Per-minute 429s crash the run.** The quota is 5 requests a minute. The
  error says when to retry (`RetryInfo.retryDelay`, for example `51s`), but
  nothing waits for it.
- **The daily quota crashes the run with a traceback.** The quota is 20
  requests a day, and the error's `quotaId` ends in
  `PerDayPerProjectPerModel-FreeTier`.
- **The scene tagger loses work and can't continue.** It writes
  `<imdb_id>.jsonl` only at the end, so a stop at scene 15 keeps nothing. A
  second run refuses because the file exists, unless `--overwrite` throws away
  what was there. So 8MM can't be tagged across several days. It has 282
  scenes, which is about 14 days at 20 requests a day.
- **The benchmark `tag` command has no `--limit`.** It always tries every
  remaining scene, so each daily run ends in the quota error.

## The fix

- **Retries inside `make_gemini_generate`** (scene tagger). The client's own
  retries stay off; the wrapper decides:
  - **5xx or a client timeout** (`google.genai.errors.ServerError`,
    `httpx.TimeoutException`): up to 2 retries, after 30 s and then 60 s.
  - **Per-minute 429:** a `QuotaFailure` violation whose `quotaId` contains
    `PerMinute`, or a 429 that names no quota. Wait the `retryDelay` plus 1 s
    (60 s if it's missing; never more than 120 s), up to 3 retries.
  - **Daily 429:** a `quotaId` containing `PerDay`. Don't retry; raise
    `GeminiStopped` right away.
  - **Out of retries:** raise `GeminiStopped` with the last status.
  - Each wait prints one line, for example `Gemini 504 DEADLINE_EXCEEDED;
    retrying in 30 s (retry 1 of 2)`.
  - Other errors (400, 403, a missing key) still raise as today.
  - `sleep` and the print function are parameters, so tests don't wait.
- **`GeminiStopped(RuntimeError)`** carries a plain message:
  - daily quota: "Gemini's daily free-tier quota (20 requests for
    gemini-3.6-flash) is used up. Progress is saved; run the same command
    again after the quota resets (about Nh from now)." The hours come from
    `retryDelay`, and the clause is left out when it is missing;
  - out of retries: "Gemini kept failing (504 DEADLINE_EXCEEDED) after 2
    retries. Progress is saved; run the same command again later."
- **Scene tagger:**
  - **Saves as it goes:** each `SceneAnalysis` line is appended and flushed
    when it is tagged. `--overwrite` empties the file first.
  - **`--resume`:** keeps the existing file, skips scenes already in it, and
    tags the next `--limit N` untagged scenes (default 5) or `--all` of them.
    Failed scenes aren't saved, so a later resume tries them again.
  - An existing file with neither flag gives the current error, now naming
    `--resume` as well as `--overwrite`.
  - An existing file with an invalid line stops with the file and line
    number, using the same `read_analyses` check the report uses. Nothing is
    sent.
- **Benchmark `tag`:**
  - `--limit N` tags at most N remaining scenes.
  - The 13 s pause stays.
  - It already saves each tag as it goes.
- **Both commands** catch `GeminiStopped`, print the usual counts and the
  message, and exit with status 1 and no traceback. Everything tagged before
  the stop stays on disk.

**Must not break:**
- Prompts, `RESPONSE_SCHEMA` and the model are unchanged.
- The file formats are unchanged. The report reads tags by scene index, so
  lines appended out of order are fine.
- The Ollama backend is unchanged. Ollama errors still raise as they do now.
- Never write `data/processed/benchmark/labels.jsonl` or
  `model_tags.v1.jsonl`.

**Limit:** a retried 504 may still count against the 20-a-day quota. The retry
counts are kept small for that reason.

## Build steps

- [x] **Step 1 - Retries and a clean stop**
  - In `scene_tagger.py`: `GeminiStopped`, a helper that classifies an error
    (transient, per-minute, daily or other) from the error's `code` and
    `details`, and the retry loop in `make_gemini_generate(sleep=time.sleep,
    show=print)`.
  - Tests use fake `ClientError`/`ServerError` objects built from the real
    error JSON shapes:
    - a 504 then success retries once, waiting 30 s;
    - three 504s raise `GeminiStopped` after waits of 30 s and 60 s;
    - a per-minute 429 waits `retryDelay` plus 1 s, capped at 120 s;
    - a daily 429 raises at once with the hours in the message;
    - a 400 is not retried;
    - a timeout is retried.

  *Done when:* those tests pass.

- [x] **Step 2 - Resume, save as you go, limits**
  - In `scene_tagger.main`:
    - append each line as it is tagged;
    - `--resume`;
    - the clearer existing-file message;
    - catch `GeminiStopped`.
  - In the benchmark: `tag --limit N`, and catch `GeminiStopped`.
  - Tests:
    - a stop after 2 of 5 scenes leaves 2 lines and exits with status 1 and
      the message;
    - `--resume --limit 2` tags only the next 2 untagged scenes and keeps the
      old lines;
    - `--resume` on a file with a bad line stops before any call;
    - the existing-file message names `--resume`;
    - `--overwrite` starts empty;
    - benchmark `--limit 2` tags 2 and leaves the rest remaining;
    - a benchmark stop keeps the earlier tags and exits with status 1.

  *Done when:* `python -m pytest` passes.

## Verify

- `python -m pytest`.
- With the user's go-ahead, since these are live Gemini calls against the
  20-a-day quota:
  - `python -m src.benchmark.emotion_benchmark tag --limit 20` continues the
    current-prompt re-tag. 16 of 60 are tagged, so this takes about 3 days.
  - Or `python -m src.analysis.scene_tagger tt0134273 --resume --limit 20`
    continues 8MM (5 of 282 tagged).
  - Each run either tags its 20 scenes or stops with the daily-quota message
    and status 1, keeping what it tagged. A retry line appears if a 504 or a
    per-minute 429 happens.
  - The two commands share the same daily quota, so a day goes to one of them.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":6347,"specSha256":"a7a3992f2f2df8a94ddfa90e25630947b14b7e092ba29cf6d9fc0ac493568681","branch":"refs/heads/fix/gemini-tagging-reliability","head":"6f308d46b8e38e23096a9a4188d6a527c29e98ff","baseRef":"refs/heads/main","baseCommit":"6f308d46b8e38e23096a9a4188d6a527c29e98ff","sourceTree":"359eb00405497df15f5c5a1161578d7b8c78c382","landing":"local-merge","absentOptional":[]} -->

## Results

Checked on 2026-12-08:

- `python -m pytest`: 384 passed. Retry tests use fake `ServerError` and
  `ClientError` objects built from the real 504 and 429 (per-minute and
  per-day) response shapes in earlier run logs.
- Simulated daily-quota stop on the real 8MM file
  (`--resume --limit 20` with a generate that raises `GeminiStopped`): it read
  the 5 existing tags, printed "stopped after saving 0 scenes" and the
  message, exited with status 1, and left the file byte-for-byte unchanged.
- No live Gemini call was made. A real 504 or 429 has not been observed with
  the new code yet; the first live tagging runs will show it.

## Try it now

Live Gemini calls against the 20-a-day quota; one command per day:

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark tag --limit 20
.\.venv\Scripts\python.exe -m src.analysis.scene_tagger tt0134273 --resume --limit 20
```

1. The benchmark command continues the current-prompt re-tag (16 of 60 done)
   and prints "Tagged this run: 20 ... remaining: 24", or the daily-quota
   message with status 1.
2. The 8MM command continues from its 5 tagged scenes, prints a progress line
   at 10 and "(25 tagged in total)", or stops with the quota message and keeps
   what it saved.
3. A timeout or per-minute limit prints "retrying in ... s" and the run goes on.
