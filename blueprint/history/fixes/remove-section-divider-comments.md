# Fix: Remove section-divider comments

**Type:** Fix
**Status:** verified
**Branch:** `fix/remove-section-divider-comments`
**Fixes:** F-04

## The problem

`blueprint/context/coding-standards.md` (Comments) says: "No banner/header
blocks, section dividers, or step-by-step narration of obvious code." These
`# --- <name> -----...` dividers break that rule:

| File | Lines |
|---|---|
| `src/benchmark/emotion_benchmark.py` | 36, 64, 121 |
| `tests/test_emotion_benchmark.py` | 76, 141, 186, 245, 312 |
| `tests/test_scene_tagger.py` | 35, 110, 209 |

F-04 named the first eight. The three in `test_scene_tagger.py` came from
Feature 3a in the same style and were found while writing this spec. A
repository search finds no other dividers in `src/`, `tests/` or `data/`.

Related cleanup in the same test file: the U+2028/U+2029 test
(`tests/test_emotion_benchmark.py:342`) has those two characters as raw,
invisible characters. An editor that normalizes them would quietly stop
testing them. The 3b-fix review flagged this as a remaining risk.

## The fix

- Delete the 11 divider lines, plus any blank line left doubled where a
  divider sat, so spacing between functions stays two blank lines.
- In the U+2028 test, write the characters as `\u2028` and `\u2029`
  escapes. U+0085 is already escaped. The string's value is unchanged.
- Must not change: any code, test logic, test names, or the test count
  (199). It removes comment lines only, plus the escape spelling.

## Build steps

- [x] **Step 1 - Delete dividers and escape the test characters** -
  - Remove the 11 lines listed above, and any doubled blank lines they leave.
  - Replace the raw U+2028/U+2029 in `tests/test_emotion_benchmark.py` with
    `\u2028`/`\u2029`.
  *Done when:*
  - a search for `^\s*# ---` in `src/` and `tests/` finds nothing;
  - `tests/test_emotion_benchmark.py` contains no raw U+2028/U+2029 bytes;
  - `python -m pytest` reports 199 passed;
  - F-04 is marked `fixed` in `blueprint/context/findings.md`.

## Verify

- `python -m pytest`: 199 passed, as before.
- `git diff --stat` shows only deletions in the three files, plus the
  one-line escape change. `git diff -w` shows no code changes.
- No API call and nothing under `data/` is touched.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2242,"specSha256":"c05c4779904c81830ed24a8a04e75f7693ccc8670bf5d9fe7c91a9f7f3ce37c4","branch":"refs/heads/fix/remove-section-divider-comments","head":"aecb4cfc05497551340d38aa38e824d790dfd3ed","baseRef":"refs/heads/main","baseCommit":"aecb4cfc05497551340d38aa38e824d790dfd3ed","sourceTree":"10b725636c6b64b43900e0277becd16f82d87660","landing":"local-merge","absentOptional":[]} -->
