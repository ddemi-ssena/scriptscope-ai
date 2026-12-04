# Fix: Strict intensity validation

**Type:** Fix
**Status:** verified
**Branch:** `fix/strict-intensity-validation`
**Fixes:** F-01

## The problem

`SceneAnalysis.intensity` (`src/schemas/screenplay.py:43`) is declared
`float = Field(ge=0.0, le=1.0)`, which pydantic validates in lax mode. So
`parse_response` in `src/analysis/scene_tagger.py` accepts a model answer
with `"intensity": "0.5"` (a string) or `"intensity": true` (stored as 1.0)
instead of raising `TaggingError`. Feature 3a treats the Gemini answer as
untrusted input to be validated locally; a boolean silently becoming maximum
intensity would skew the 3c curves. Real answers are unlikely to hit this
because the request also sends a JSON schema asking for a number.

## The fix

- Add `strict=True` to the `intensity` field only:
  `intensity: float = Field(ge=0.0, le=1.0, strict=True)`.
  - Strict float still accepts JSON integers (`0`, `1`) and floats, and the
    0.0-1.0 bounds are unchanged.
  - It rejects strings, booleans, and `null` in both Python and JSON
    validation (checked with pydantic in this repo's `.venv`).
- Must not break:
  - reading existing JSONL output with `SceneAnalysis.model_validate_json`
    (it holds plain JSON numbers);
  - `scene_index`, `emotion`, and `narrative_function` validation, which
    stay as they are;
  - `MovieMeta` and `Scene`, which are untouched.
- No change to `scene_tagger.py`; `parse_response` already turns a
  `ValidationError` into `TaggingError`.

## Build steps

- [x] **Step 1 - Strict intensity** -
  - Add `strict=True` to `SceneAnalysis.intensity`.
  - In `tests/test_scene_tagger.py`, add `answer(intensity=True)` and
    `answer(intensity="0.5")` to `test_parse_invalid_response_raises_tagging_error`,
    and add integer intensities `0` and `1` to the accepted-bounds test so
    the JSON-integer case stays covered.
  *Done when:* those cases raise or pass as stated, `python -m pytest`
  passes, and F-01 is marked `fixed` in `blueprint/context/findings.md`.

## Verify

- `python -m pytest` passes.
- In the `.venv` Python, `parse_response('{"emotion": "fear", "intensity": true,
  "narrative_function": "action"}', 0)` raises `TaggingError` naming scene 0,
  and the same call with `"intensity": 1` returns a `SceneAnalysis` with
  intensity 1.0.
- `data/processed/scene_analysis/tt0134273.jsonl` still loads line by line
  with `SceneAnalysis.model_validate_json`.
- No live Gemini call is needed.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2446,"specSha256":"2c19751de8dc703652c98b45b89b4597bcf665754dcd532742c6dcfe2f61d190","branch":"refs/heads/fix/strict-intensity-validation","head":"eaf4f9f99bb4b922b07f563de4ae39358f0c1fd1","baseRef":"refs/heads/main","baseCommit":"863a6814283c02990888df3771c5846364b50581","sourceTree":"f28e33cab433816f39d78c514643e2dac910c799","landing":"local-merge","absentOptional":[]} -->

## Findings

### strict-intensity-validation/F-01 [P3] closed - SceneAnalysis.intensity coerces strings and booleans from model output

**File:** src/schemas/screenplay.py:43
**Found:** 2026-12-04 by /audit independent (scope: current; lens: security, tests)
**Why it matters:** The spec treats the Gemini response as untrusted input that
must be validated locally. `intensity: float = Field(ge=0.0, le=1.0)` runs in
pydantic lax mode, so `parse_response` accepts `"intensity": "0.5"` (string) and
`"intensity": true` (stored as 1.0) without a `TaggingError`. Verified offline by
calling `parse_response` directly. A boolean silently becoming maximum intensity
would skew 3c curves. Impact is low because the request also sends a JSON schema
that asks for a number.
**Suggested fix:** Add `strict=True` to the `intensity` field (strict float still
accepts JSON integers such as `0` and `1`) and add `true` and `"0.5"` cases to
`test_parse_invalid_response_raises_tagging_error`. No current requirement is lost.
**Resolution:** Fixed on `fix/strict-intensity-validation`: `intensity` is now
`Field(ge=0.0, le=1.0, strict=True)`; tests reject `true` and `"0.5"` and
accept integer `0` and `1`. Awaiting re-review.
Closed 2026-12-04 by /audit independent (fresh subagent, scope: current, all
lenses) at eaf4f9f99bb4b922b07f563de4ae39358f0c1fd1. Re-examined
`src/schemas/screenplay.py:44`: `strict=True` is on `intensity` only, bounds
unchanged. Offline probes through `parse_response` raise `TaggingError` for
`true`, `false`, `"0.5"`, `null`, `NaN`, `Infinity`, and `[0.5]`, and accept
`0`, `1`, `0.5`, and `1e-1` as floats. Python construction with an int still
works, the existing `tt0134273.jsonl` output (5 lines) still loads with
`model_validate_json`, and `python -m pytest` passes (151). The repair
introduced no new defect.

## Independent review

**Status:** passed
**Target commit:** eaf4f9f99bb4b922b07f563de4ae39358f0c1fd1
**Base commit:** 863a6814283c02990888df3771c5846364b50581
**Base ref:** main
**Spec hash:** 2c19751de8dc703652c98b45b89b4597bcf665754dcd532742c6dcfe2f61d190
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-04T19:12:18Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-04T19:13:11Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Handoff

Review the active spec and the complete `863a6814283c02990888df3771c5846364b50581..eaf4f9f99bb4b922b07f563de4ae39358f0c1fd1` delta in a fresh
session or isolated subagent without the builder conversation. Run all Audit lenses from scratch.
Run Check when required above. Do not edit product code, accept findings, or
reuse the existing findings as the review scope.

### Commands

- `git rev-parse HEAD`, `git merge-base main HEAD`, `sha256sum blueprint/context/current-feature.md`, `git status --porcelain --untracked-files=all`: pass (HEAD, merge base, and spec hash match the request; only `blueprint/context/review.md` differed from the target)
- `.venv/Scripts/python.exe -m pytest`: pass (151 passed)
- Offline `parse_response` and `SceneAnalysis.model_validate_json` probe script in the reviewer scratchpad (no network, no Gemini client): pass

### Evidence

- Delta `863a681..eaf4f9f` touches `src/schemas/screenplay.py` (one field gains `strict=True` plus a why-comment), `tests/test_scene_tagger.py` (int bounds `0`/`1` accepted; `"0.5"` and `true` rejected), and the spec and findings files.
- `parse_response` (`src/analysis/scene_tagger.py:73-84`) already maps `ValidationError` to `TaggingError`; unchanged, as the spec requires.
- Probes: `true`, `false`, `"0.5"`, `null`, `NaN`, `Infinity`, `[0.5]` raise `TaggingError` naming the scene; `0`, `1`, `0.5`, `1e-1` return float intensities; Python construction with an int still works.
- Existing `data/processed/scene_analysis/tt0134273.jsonl` (5 lines) still loads line by line with `SceneAnalysis.model_validate_json`.
- `scene_index`, `emotion`, `narrative_function`, `MovieMeta`, and `Scene` are untouched. No new dependency, I/O, or network path; no performance impact.

### Findings

- F-01 [P3] closed: strict `intensity` validation re-reviewed and confirmed; no new findings.

### Remaining risk

- No lint, format, or typecheck command is configured, so those signals are unavailable.
- Live Gemini behavior was not exercised (no network by design); only the local validation path was verified.

## Try it now

From the repo root in PowerShell (no API call). The script is piped to Python
so PowerShell does not mangle the quotes; the closing `'@` must start its line.

```powershell
@'
import json
from src.analysis.scene_tagger import parse_response
answer = {"emotion": "joy", "intensity": 1, "narrative_function": "setup"}
print(parse_response(json.dumps(answer), 0))
answer["intensity"] = True
parse_response(json.dumps(answer), 0)
'@ | .\.venv\Scripts\python.exe -
```

Expected: `scene_index=0 emotion='joy' intensity=1.0 narrative_function='setup'`,
then a traceback ending in
`TaggingError: Scene 0: invalid tags: ... Input should be a valid number [type=float_type, input_value=True, input_type=bool]`.
