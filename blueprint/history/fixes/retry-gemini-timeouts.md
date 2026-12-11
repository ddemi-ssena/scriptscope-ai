# Fix: Retry Gemini timeouts

**Type:** Fix
**Status:** verified
**Branch:** `fix/retry-gemini-timeouts`

## The problem

A Gemini request that times out crashes the tagger with a traceback instead
of being retried.

- On 2026-12-11, `scene_tagger tt0134273 --overwrite --all --batch 15` saved
  150 of 282 scenes. Then a 504 was retried, the retry timed out, and the run
  died with `httpx2.ReadTimeout`. The saved scenes were kept.
- `classify_gemini_error` in `src/analysis/scene_tagger.py` treats a timeout
  as transient only when it is an `httpx.TimeoutException`.
- `requirements.txt` does not pin `google-genai`. The installed 3.7.0 sends
  requests through `httpx2`, whose `httpx2.TimeoutException` is not a
  subclass of the `httpx` one. The timeout is classed "other" and re-raised.
- The test `test_gemini_timeout_is_retried` builds its timeout with `httpx`,
  so it still passes.

## The fix

Recognize a timeout from either HTTP library as transient.

- `classify_gemini_error` treats `TimeoutException` from `httpx` and from
  `httpx2` as transient, importing each only if it is installed. An install
  with only one of them still works.
- Everything else stays as it is:
  - the retry waits (30 s, 60 s), then `GeminiStopped` with "Gemini kept
    failing (timeout)" and exit status 1;
  - 5xx, per-minute and daily 429 handling;
  - "other" errors (400, 403) still raise as they are;
  - the benchmark shares `make_gemini_generate`, so it gets the fix with no
    change of its own.
- No version pin and no new dependency. `httpx2` already comes with the
  installed `google-genai`.

## Build steps

- [x] **Step 1 - Classify `httpx2` timeouts as transient**
  - Update `classify_gemini_error` as above.
  - Tests:
    - an `httpx2.ReadTimeout` is classed transient, and a generate that
      first raises one retries after 30 s and returns the answer;
    - two more timeouts end in `GeminiStopped` naming "timeout";
    - the existing `httpx` timeout test still passes;
    - an unrelated exception (`ValueError`) is still "other".

  *Done when:* those tests and `python -m pytest` pass.

## Verify

- `python -m pytest`.
- Live, only with the user's go-ahead: finish 8MM with
  `python -m src.analysis.scene_tagger tt0134273 --resume --all --batch 15`.
  It continues after the 150 saved scenes (about 9 requests). A timeout now
  prints "Gemini timeout; retrying in 30 s" instead of a traceback.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2418,"specSha256":"8cd45bc0b0ceabb6fcf643431dbedc2ef5780fcd448538d64f2a5589810220be","branch":"refs/heads/fix/retry-gemini-timeouts","head":"547d8abcd45db70a97da8fbaaf1976d7b7682456","baseRef":"refs/heads/main","baseCommit":"547d8abcd45db70a97da8fbaaf1976d7b7682456","sourceTree":"407441c47139f59291b6340b8cdcc7c3a2dd63ab","landing":"local-merge","absentOptional":[]} -->

## Results

Checked on 2026-12-11:

- `python -m pytest`: 438 passed. New tests: an `httpx2.ReadTimeout` is
  classed transient and retried after 30 s; three in a row stop with
  "Gemini kept failing (timeout) after 2 retries"; a `ValueError` is still
  "other". The existing `httpx` timeout test still passes.
- The installed `google-genai` 3.7.0 lists `httpx2` as its HTTP dependency,
  and `httpx2.ReadTimeout` is not a subclass of `httpx.TimeoutException`,
  which is why the 8MM run crashed after saving 150 of 282 scenes.
- No live Gemini call was made for this fix.

## Try it now

A live Gemini call that uses quota; run only on a day with quota left:

```powershell
.\.venv\Scripts\python.exe -m src.analysis.scene_tagger tt0134273 --resume --all --batch 15
```

1. It skips the 150 saved 8MM scenes and tags the remaining 132 in about
   9 requests.
2. A timeout prints "  Gemini timeout; retrying in 30 s (retry 1 of 2)"
   and the run continues instead of ending in a traceback.
