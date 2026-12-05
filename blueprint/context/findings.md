# Findings

> **Generated file.** The findings ledger: review findings raised by `/audit`
> against the work in progress, each with a durable ID, severity (P0-P3), and
> status. `/implement` marks repaired findings `fixed`, a later `/audit` pass
> moves them to `closed`, and `/complete` refuses to land while any P0 or P1
> finding is `open` or `fixed`, then archives resolved findings with the work
> and resets this file.

### F-03 [P3] open - JSONL reader splits records on Unicode line separators inside scene text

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
**Resolution:**

### F-04 [P3] open - Section-divider comments in the benchmark module and tests

**File:** src/benchmark/emotion_benchmark.py:36
**Found:** 2026-12-05 by /audit independent (scope: current; lens: quality)
**Why it matters:** `blueprint/context/coding-standards.md` (Comments) says
"No banner/header blocks, section dividers". The new code adds
`# --- sampling ---...` style dividers at src/benchmark/emotion_benchmark.py:36,
64 and 116, and tests/test_emotion_benchmark.py:76, 141, 186, 245 and 312.
Standards drift only; no behavior impact.
**Suggested fix:** Delete the eight divider lines. Nothing current is lost.
**Resolution:**
