# Fix: Assessment skip text says --no-llm in the web report

**Type:** Fix
**Status:** verified
**Branch:** fix/assessment-skip-text-says-no-llm-in-the-web-report

## The problem

When no assessment is written, `run_report` records
`skipped["assessment"] = "skipped with --no-llm."`
(`src/report/coverage.py`, the `generate is None` branch). The demo UI shows
the same reason ("Not available: skipped with --no-llm."), but the web page
has no `--no-llm` option: there the assessment is skipped because the
"Write an assessment with the local model" box was not ticked. The text is
command-line language in a web report.

## The fix

- Replace the literal with a module constant `NO_ASSESSMENT` whose text fits
  both surfaces: "not requested. Tick \"Write an assessment with the local
  model\" in the demo UI, or run without `--no-llm` on the command line."
- Use it in the `generate is None` branch; no other behaviour changes (the
  assessment is still skipped exactly when `generate` is `None`).
- Update the two assertions in `tests/test_report_coverage.py` that pin the
  old string to use `coverage.NO_ASSESSMENT`. `tests/test_report_render.py`
  passes its own sample skip string to the renderer and stays unchanged.
- Older saved `report.json` files keep their old text; they are not
  rewritten.

## Build steps

- [x] 1. **New skip text.** `NO_ASSESSMENT` in `src/report/coverage.py`,
  used for `skipped["assessment"]`; the two coverage tests updated, plus one
  assertion that the text names both the demo UI box and `--no-llm`.
  Done when: `python -m pytest` passes and a `--no-llm` report's
  `skipped.assessment` is the new text.

## Verify

- `python -m pytest`.
- `python -m src.report.coverage report --file draft.txt --no-llm`: the
  summary line reads `assessment: skipped - not requested. Tick "Write an
  assessment with the local model" in the demo UI, or run without
  `--no-llm` on the command line.`
- In the demo UI, an upload with the assessment box unticked shows the same
  sentence under "Not available:".


<!-- blueprint:completion {"schemaVersion":2,"specBytes":2039,"specSha256":"233c60e1f37cf0e04499884d6bc21f31573af990f5108574749c295f08bc8017","branch":"refs/heads/fix/assessment-skip-text-says-no-llm-in-the-web-report","head":"c5f4060ee9c1be595cc9e9de62498231a0eef817","baseRef":"refs/heads/main","baseCommit":"c5f4060ee9c1be595cc9e9de62498231a0eef817","sourceTree":"d29ff7869efdd294f66236507caeffea550f5241","landing":"local-merge","absentOptional":[]} -->

## Try it now

```powershell
python -m src.report.coverage report --file draft.txt --no-llm
```

The last summary line reads `assessment: skipped - not requested. Tick "Write
an assessment with the local model" in the demo UI, or run without
`--no-llm` on the command line.` In the demo UI, an upload with the
assessment box unticked shows the same sentence under "Not available:".
