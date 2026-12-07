# Fix: Narrative-function definitions

**Type:** Fix
**Status:** verified
**Branch:** `fix/narrative-function-definitions`

## The problem

The 3b benchmark (60 scenes, `data/processed/benchmark/`) shows strong emotion
agreement (accuracy 0.817, kappa 0.764), but only moderate narrative-function
agreement (0.583, 0.489). The one-line definitions in `NARRATIVE_FUNCTIONS`
(`src/analysis/scene_tagger.py:36`) give no rule for where neighboring labels
meet.

A read-only comparison of `labels.jsonl` and `model_tags.jsonl` (25 mismatches
out of 60) shows four patterns. Arrows read human → model:

| Boundary | Mismatches | Examples |
|---|---|---|
| setup ↔ transition | 6 (3 each way) | short establishing shots, a phone ringing, a character lying in bed |
| conflict → other | 7 of 11 conflicts | an argument read as decision (#1) or revelation (#53); an attack read as action (#24); a refusal read as action (#20); inner struggle read as setup (#31) |
| revelation → setup | 3 of 7 revelations | a medical exam (#12), news about a rival (#22), a voice-over realization (#29) |
| action → transition | 3 | walking to the arena (#59), hiding a box (#30), a building exterior (#48) |

Two causes:

- **The definitions have no contrast rules.** Nothing says when `setup`
  stops and `transition` starts, or when opposition counts as `conflict` rather
  than `action` or `decision`.
- **Some hand labels contradict each other.** Establishing shots #3 and #25
  are labeled `setup`, but #52 and #60 are labeled `transition`. No definition
  can match both, so some mismatches will remain after this fix.

## The fix

Replace the seven `NARRATIVE_FUNCTIONS` definitions with these. Each one keeps
a short meaning and adds "Not <label>:" contrast cues for the confused pairs.
The cues can only use what the scene itself shows, because the model sees one
scene at a time.

| Label | New definition |
|---|---|
| setup | shows who the characters are, how they live, or what situation they are in, and nothing changes by the end. Not transition: it has to tell us something about the characters. Not revelation: nothing learned here changes anyone's understanding. |
| conflict | tension or opposition is the point of the scene: an argument, confrontation, refusal, threat, or obstacle a character struggles against, including an inner struggle. Not action: if the struggle is mainly physical (fighting, chasing, fleeing), choose action. Not decision: a choice one character announces and another opposes is conflict. |
| revelation | a character or the audience learns a specific new fact (news, a discovery, a diagnosis, a confession, a realization) that changes what they understand or plan. Not setup: setup shows how things already are; revelation delivers something not known before. |
| decision | a character makes a choice in this scene that changes their direction (commits, quits, refuses, picks a side). Not conflict: if the scene is mostly opposition and the choice is not its point, choose conflict. |
| action | physical activity is the main content: a fight, chase, escape, rescue, or task done under pressure. Not transition: walking, driving, or arriving with nothing at stake is transition. Not conflict: if the opposition is mainly in words, choose conflict. |
| transition | a short connective scene that moves time or place: an establishing shot, travel, an arrival, or a brief moment with little or no dialogue where the story does not move. Not setup: if it tells us who a character is or what their situation is, choose setup. |
| resolution | a conflict or story thread is settled in this scene: won, lost, reconciled, or ended. |

The fix must not change any of these:

- the label set, its order, and `RESPONSE_SCHEMA` (they come from
  `project-plan.md` and the `NarrativeFunction` type);
- the emotion definitions, the prompt layout, the cut-off, the model, and the
  request settings;
- `data/processed/benchmark/` (no file there is read or written by the build);
- the labeler code. `src/benchmark/labeler.py` already imports
  `NARRATIVE_FUNCTIONS`, so its `?` help shows the new text automatically.
  Only its test changes.

No Gemini call is made during the build.

## Build steps

- [x] **Step 1 - Rewrite the definitions and pin them in tests**
  - Replace the `NARRATIVE_FUNCTIONS` values in `src/analysis/scene_tagger.py`
    with the table above, keeping the dict's key order.
  - In `tests/test_scene_tagger.py`, add two tests:
    - every "Not <label>:" cue names another real label, not the label itself;
    - the benchmark's confused pairs each have a cue: setup has "Not
      transition:", transition has "Not setup:", conflict has "Not action:",
      action has "Not conflict:", revelation has "Not setup:".
  - In `tests/test_labeler.py`:
    - replace the hard-coded old `action` text in
      `test_question_mark_shows_definitions` with `NARRATIVE_FUNCTIONS["action"]`;
    - add a test that `?` at the Function prompt shows every
      `NARRATIVE_FUNCTIONS` meaning, and each one also appears in
      `build_prompt(...)` as `- <label>: <meaning>`, so the human and the model
      read identical text.

  *Done when:* the new and updated tests pass, `python -m pytest` passes, and
  `git status` shows no change under `data/`.

## Verify

- `python -m pytest` passes.
- The user's manual re-tag after review (not part of this build):
  1. Rename `data/processed/benchmark/model_tags.jsonl` to
     `model_tags.v1.jsonl`, and `report.md` to `report.v1.md`. `tag` only
     fills in missing scenes, so it would skip all 60 if the old file stayed.
     The old results are also recorded in
     `blueprint/history/features/03b-emotion-benchmark.md`.
  2. Run `python -m src.benchmark.emotion_benchmark tag`. That is 60 requests,
     13 s apart; at the free tier's 20 per day it is resumable over runs.
  3. Run `python -m src.benchmark.emotion_benchmark report`. Compare the
     function numbers with 0.583 / 0.489, and check that emotion stays close to
     0.817 / 0.764.

## Notes

- **The re-run score is optimistic.** The definitions were tuned on these same
  60 scenes, and there is no held-out set, so any improvement overstates how
  well they generalize.
- **The hand labels were made under the old definitions**, and they stay
  untouched. Disagreements caused by inconsistent hand labels (such as the
  establishing shots) will remain.


<!-- blueprint:completion {"schemaVersion":2,"specBytes":6403,"specSha256":"b8f0c94d634b52beeab1a33480c30790bf149a02bce7b773729f4bf9021c6872","branch":"refs/heads/fix/narrative-function-definitions","head":"d628f1c2f6af1897398e7069a2f22beb2aba31a2","baseRef":"refs/heads/main","baseCommit":"d628f1c2f6af1897398e7069a2f22beb2aba31a2","sourceTree":"c856b0e7e16c28811c1b1248a4269b06c52833a3","landing":"local-merge","absentOptional":[]} -->

## Try it now

From the repo root in PowerShell (no API call; it prints the prompt for a
made-up scene):

```powershell
@'
from src.analysis.scene_tagger import build_prompt
from src.schemas.screenplay import Scene
print(build_prompt(Scene(index=0, heading="INT. ROOM - DAY", text="Hi.")))
'@ | .venv\Scripts\python.exe -
```

Expected: under "Pick the scene's narrative function:" are seven `- <label>:`
lines with the new definitions; `- setup:` ends with "Not transition: it has
to tell us something about the characters. Not revelation: nothing learned
here changes anyone's understanding." The emotion lines are unchanged.
