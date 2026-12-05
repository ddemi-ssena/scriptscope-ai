# Fix: JSONL reader line separators

**Type:** Fix
**Status:** verified
**Branch:** `fix/jsonl-reader-line-separators`
**Fixes:** F-03

## The problem

`read_records` in `src/benchmark/emotion_benchmark.py:73` splits each benchmark
file with `str.splitlines()`. Besides `\n`, that also breaks on U+2028, U+2029,
U+0085 and a few other separators. `model_dump_json()` writes those characters
raw inside JSON strings, so a record whose text contains one is written as one
valid line but read back as two broken pieces. `read_records` then raises
`ValueError: <file>:<n>: invalid <Model>`. Because `sample` never overwrites an
existing sample, a sample containing such a scene would block `label`, `tag`
and `report` until the file is edited by hand.

None of the current data contains these characters. All 1,478 scripts are
clear, and the existing 60-scene sample, 60 labels and 60 tags all load. The
risk is a future re-draw or new data.

## The fix

- Split on `"\n"` only, and drop just the final empty piece that a trailing
  newline leaves.
- Must not change:
  - a line ending in `\r` (a CRLF hand edit) still parses, since JSON allows
    trailing whitespace;
  - a blank line or malformed line in the middle of a file still raises
    `ValueError` naming the file and line, so nothing is silently dropped;
  - duplicate and unknown `sample_id` checks;
  - a missing file still returns `[]`;
  - a file without a final newline still reads its last line.
- Only `read_records` changes. Writers, `_open_append`, the records, and
  `src/analysis/` are untouched. F-04 (section dividers) is out of scope and
  stays open.

## Build steps

- [x] **Step 1 - Split on newline only** -
  - Replace `.splitlines()` in `read_records` with a `"\n"` split that drops
    only the trailing empty piece.
  - In `tests/test_emotion_benchmark.py`, add tests:
    - a `BenchmarkScene` whose `text` contains U+2028, U+2029 and U+0085 is
      written, then reads back equal to the original;
    - a file with CRLF line endings reads back;
    - a blank line in the middle still raises `ValueError` naming its line
      number.
  *Done when:* those tests pass, the existing `read_records` tests still pass,
  `python -m pytest` passes, and F-03 is marked `fixed` in
  `blueprint/context/findings.md`.

## Verify

- `python -m pytest` passes.
- `python -m src.benchmark.emotion_benchmark report` still loads the real
  60 / 60 / 60 files and prints the same numbers: emotion 0.817 / 0.764,
  function 0.583 / 0.489. This makes no API call and changes nothing under
  `data/` except regenerating `report.md`.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2595,"specSha256":"0e4698a6355d033edb6284a8585575a814cf299ec07c3c6dba306b48a919dddf","branch":"refs/heads/fix/jsonl-reader-line-separators","head":"f30cc7fa92ea7af2405230a8031edb9c286c3614","baseRef":"refs/heads/main","baseCommit":"a52406bef9e670bc59b7c004a9fb3ef3b6e31342","sourceTree":"34b858392f7f20ec10e0e7db960275350d561f34","landing":"local-merge","absentOptional":[]} -->

## Findings

### jsonl-reader-line-separators/F-03 [P3] closed - JSONL reader splits records on Unicode line separators inside scene text

**File:** src/benchmark/emotion_benchmark.py:73
**Found:** 2026-12-05 by /audit independent (scope: current; lens: quality)
**Why it matters:** `read_records` splits the file with `str.splitlines()`,
which also breaks on U+2028, U+2029 and U+0085. pydantic's
`model_dump_json()` writes those characters raw inside JSON strings.
Reproduced in a temporary directory: a `BenchmarkScene` whose `text` contains
any of them is written as one valid line by `cmd_sample`, then fails to read
back with `sample.jsonl:1: invalid BenchmarkScene`. Because `sample` never
overwrites an existing sample, a fresh draw that picked such a scene would
leave `label`, `tag` and `report` unusable until the file is edited by hand.
Not reachable with the current data: a read-only scan found none of these
characters in any of the 1478 scripts in `movies.parquet`, and the existing
60-scene sample, 60 labels and 60 tags all load.
**Suggested fix:** Split on `\n` only, for example
`path.read_text(encoding="utf-8").split("\n")`, dropping only the final empty
element (CRLF from a hand edit still parses, since JSON allows trailing
whitespace). Add a test that round-trips a scene containing U+2028. Nothing
current is lost.
**Resolution:** Fixed on `fix/jsonl-reader-line-separators`: `read_records`
splits on `"\n"` only and drops just the final empty piece. Tests round-trip
a scene with U+2028, U+2029 and U+0085, read CRLF and no-final-newline files,
and still reject a blank middle line. Closed 2026-12-05 by independent
re-review of f30cc7f (fresh subagent, all four lenses): src/benchmark/emotion_benchmark.py:73-78
now uses `read_text(...).split("\n")` and pops only a trailing empty piece.
A temp-dir probe round-tripped a `BenchmarkScene` whose text holds U+2028,
U+2029, U+0085, U+001C, VT, CR and FF; an empty file still returns `[]`, and
`"\n"` or `"\n\n"` alone still raise `ValueError` at line 1. `read_text`'s
universal-newline mode keeps CRLF hand edits parsing. Duplicate/unknown id
checks and the missing-file path are unchanged. tests/test_emotion_benchmark.py:340-360
cover the round-trip (U+2028/U+2029 are raw characters in the literal, U+0085
escaped), CRLF plus no final newline, and the blank-middle-line error.
`python -m pytest`: 199 passed. No new defect found.

## Independent review

**Status:** passed
**Target commit:** f30cc7fa92ea7af2405230a8031edb9c286c3614
**Base commit:** a52406bef9e670bc59b7c004a9fb3ef3b6e31342
**Base ref:** main
**Spec hash:** 0e4698a6355d033edb6284a8585575a814cf299ec07c3c6dba306b48a919dddf
**Prepared by:** claude
**Builder model:** claude-opus-5-5
**Requested reviewer:** claude
**Requested model:** claude-opus-5-5
**Requested execution:** automatic
**Requested at:** 2026-12-05T17:34:58Z
**Workflow:** regular
**Check required:** no
**Reviewer adapter:** claude
**Reviewer model:** claude-opus-5-5
**Reviewer context:** fresh subagent
**Actual execution:** automatic
**Reviewed at:** 2026-12-05T17:36:11Z
**Scope:** current
**Lenses:** quality, security, performance, tests
**Verdict:** passed
**Check result:** not-required

### Handoff

Review the active spec and the complete `a52406bef9e670bc59b7c004a9fb3ef3b6e31342..f30cc7fa92ea7af2405230a8031edb9c286c3614` delta in a fresh
session or isolated subagent without the builder conversation. Run all Audit lenses from scratch.
Run Check when required above. Do not edit product code, accept findings, or
reuse the existing findings as the review scope.

### Commands

- `git rev-parse HEAD` / `git merge-base main HEAD` / `sha256sum blueprint/context/current-feature.md` / `git status --porcelain --untracked-files=all`: pass (HEAD, merge base and spec hash match the request; only blueprint/context/review.md differs)
- `.venv/Scripts/python.exe -m pytest`: pass (199 passed)
- temp-dir probe of `read_records` (scratchpad script, `tempfile.TemporaryDirectory`): pass
- `python -m src.benchmark.emotion_benchmark report`: unavailable (not run; it rewrites data/processed/benchmark/report.md, which this reviewer may not write)

### Evidence

- Delta covers src/benchmark/emotion_benchmark.py (read_records, lines 73-78), tests/test_emotion_benchmark.py (3 new tests, lines 340-360), blueprint/context/current-feature.md and blueprint/context/findings.md; writers, `_open_append`, records and src/analysis/ are untouched as the spec requires.
- Probe: a BenchmarkScene with U+2028, U+2029, U+0085, U+001C, VT, CR and FF in its text round-trips; empty file returns []; "\n" and "\n\n" alone still raise ValueError naming line 1.
- CRLF hand edits still parse via `read_text` universal newlines; duplicate/unknown sample_id checks and the missing-file path are unchanged.
- No network, secret, or data/ access in the delta; the reader still reads the whole file once, as before.
- F-03 re-examined against the repaired code and moved from fixed to closed; F-04 unchanged (the delta adds no new dividers).

### Findings

- F-03 [P3] closed
- F-04 [P3] open (out of this fix's scope; unchanged)

### Remaining risk

- The spec's Verify run of `python -m src.benchmark.emotion_benchmark report` against the real 60/60/60 files was not run in this review; it writes under data/.
- No lint, format, or typecheck command is configured.
- The U+2028/U+2029 test input uses raw invisible characters in the string literal; an editor that normalizes them would silently weaken that test.

## Try it now

From the repo root (no API call; it rereads the benchmark files and
regenerates `data/processed/benchmark/report.md`):

```powershell
.\.venv\Scripts\python.exe -m src.benchmark.emotion_benchmark report
```

Expected: the same numbers as before the fix: Labeled 60, emotion 0.817 /
0.764, narrative function 0.583 / 0.489.
