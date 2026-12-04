# Findings

> **Generated file.** The findings ledger: review findings raised by `/audit`
> against the work in progress, each with a durable ID, severity (P0-P3), and
> status. `/implement` marks repaired findings `fixed`, a later `/audit` pass
> moves them to `closed`, and `/complete` refuses to land while any P0 or P1
> finding is `open` or `fixed`, then archives resolved findings with the work
> and resets this file.

### F-01 [P3] open - SceneAnalysis.intensity coerces strings and booleans from model output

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
**Resolution:**
