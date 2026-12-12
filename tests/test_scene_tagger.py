import json
import re
from typing import get_args

import pytest

from src.analysis import scene_tagger
from src.analysis.scene_tagger import (
    EMOTIONS,
    GEMINI_MODEL,
    MAX_SCENE_CHARS,
    NARRATIVE_FUNCTIONS,
    TRUNCATION_MARKER,
    TaggingError,
    build_prompt,
    make_gemini_generate,
    parse_response,
    tag_scenes,
)
from src.schemas.screenplay import Emotion, NarrativeFunction, Scene, SceneAnalysis

TAXI = Scene(
    index=2,
    heading="INT. TAXI -- DAY",
    text="Welles gets in .\nCAB DRIVER\nWhere to?",
    characters=["CAB DRIVER"],
)


def answer(**overrides):
    data = {"emotion": "fear", "intensity": 0.6, "narrative_function": "action"}
    data.update(overrides)
    return json.dumps(data)


def test_label_definitions_match_model_labels():
    assert set(EMOTIONS) == set(get_args(Emotion))
    assert set(NARRATIVE_FUNCTIONS) == set(get_args(NarrativeFunction))


def test_function_contrast_cues_name_other_real_labels():
    for label, meaning in NARRATIVE_FUNCTIONS.items():
        for named in re.findall(r"Not (\w+):", meaning):
            assert named in NARRATIVE_FUNCTIONS and named != label, (label, named)


@pytest.mark.parametrize(
    "label, other",
    [
        ("setup", "transition"),
        ("transition", "setup"),
        ("conflict", "action"),
        ("action", "conflict"),
        ("revelation", "setup"),
    ],
)
def test_benchmark_confused_pairs_have_contrast_cues(label, other):
    assert f"Not {other}:" in NARRATIVE_FUNCTIONS[label]


def test_build_prompt_contains_labels_heading_and_text():
    prompt = build_prompt(TAXI)
    for label in [*EMOTIONS, *NARRATIVE_FUNCTIONS]:
        assert f"- {label}:" in prompt
    assert "SCENE HEADING: INT. TAXI -- DAY" in prompt
    assert "CAB DRIVER\nWhere to?" in prompt
    assert TRUNCATION_MARKER not in prompt


def test_build_prompt_truncates_long_scene_text():
    long_scene = Scene(index=0, heading="INT. A", text="x" * (MAX_SCENE_CHARS + 50))
    prompt = build_prompt(long_scene)
    assert "x" * MAX_SCENE_CHARS + "\n" + TRUNCATION_MARKER in prompt
    assert "x" * (MAX_SCENE_CHARS + 1) not in prompt


def test_build_prompt_keeps_text_at_limit():
    scene = Scene(index=0, heading="INT. A", text="y" * MAX_SCENE_CHARS)
    assert TRUNCATION_MARKER not in build_prompt(scene)


def test_parse_valid_response():
    result = parse_response(answer(), scene_index=2)
    assert result == SceneAnalysis(
        scene_index=2, emotion="fear", intensity=0.6, narrative_function="action"
    )


def test_parse_ignores_model_scene_index_and_extra_keys():
    result = parse_response(answer(scene_index=99, reason="tense chase"), scene_index=2)
    assert result.scene_index == 2


@pytest.mark.parametrize("intensity", [0.0, 1.0, 0, 1])
def test_parse_accepts_intensity_bounds(intensity):
    assert parse_response(answer(intensity=intensity), scene_index=0).intensity == intensity


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"emotion": "fear"',
        "[1, 2, 3]",
        '"fear"',
        json.dumps({"intensity": 0.5, "narrative_function": "action"}),
        json.dumps({"emotion": "fear", "narrative_function": "action"}),
        json.dumps({"emotion": "fear", "intensity": 0.5}),
        answer(emotion="rage"),
        answer(emotion="Fear"),
        answer(narrative_function="climax"),
        answer(intensity=1.5),
        answer(intensity=-0.1),
        answer(intensity="very"),
        answer(intensity="0.5"),
        answer(intensity=True),
    ],
)
def test_parse_invalid_response_raises_tagging_error(text):
    with pytest.raises(TaggingError, match="Scene 7"):
        parse_response(text, scene_index=7)


def test_tagging_error_is_value_error():
    assert issubclass(TaggingError, ValueError)


def scenes(*headings):
    return [Scene(index=i, heading=h, text=f"text {i}") for i, h in enumerate(headings)]


class FakeGenerate:
    """Answers from a list in order and records the prompts it received."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        result = self.answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_tag_scenes_in_order():
    fake = FakeGenerate(answer(emotion="joy"), answer(emotion="sadness"))
    analyses, counts, failures = tag_scenes(scenes("INT. A", "EXT. B"), fake)
    assert [(a.scene_index, a.emotion) for a in analyses] == [(0, "joy"), (1, "sadness")]
    assert "SCENE HEADING: INT. A" in fake.prompts[0]
    assert "SCENE HEADING: EXT. B" in fake.prompts[1]
    assert counts == {"tagged": 2, "failed": 0, "skipped_headless": 0}
    assert failures == {}


def test_tag_scenes_skips_headless_front_matter():
    fake = FakeGenerate(answer())
    analyses, counts, _ = tag_scenes(scenes("", "INT. A"), fake)
    assert [a.scene_index for a in analyses] == [1]
    assert len(fake.prompts) == 1
    assert counts["skipped_headless"] == 1


def test_tag_scenes_failure_in_middle_does_not_stop_loop():
    fake = FakeGenerate(answer(), "not json", answer(emotion="rage"), answer())
    analyses, counts, failures = tag_scenes(scenes("INT. A", "INT. B", "INT. C", "INT. D"), fake)
    assert [a.scene_index for a in analyses] == [0, 3]
    assert set(failures) == {1, 2}
    assert "Scene 1" in failures[1] and "Scene 2" in failures[2]
    assert counts == {"tagged": 2, "failed": 2, "skipped_headless": 0}


def test_tag_scenes_other_errors_propagate():
    fake = FakeGenerate(answer(), ConnectionError("network down"))
    with pytest.raises(ConnectionError):
        tag_scenes(scenes("INT. A", "INT. B", "INT. C"), fake)


def test_tag_scenes_empty_input():
    assert tag_scenes([], FakeGenerate()) == ([], {"tagged": 0, "failed": 0, "skipped_headless": 0}, {})


@pytest.mark.parametrize("value", [None, "", "   "])
def test_make_gemini_generate_requires_api_key(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", value)
    with pytest.raises(RuntimeError, match=r"GEMINI_API_KEY.*\.env"):
        make_gemini_generate()


def test_make_gemini_generate_calls_pinned_model_with_json_config(monkeypatch):
    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append((model, contents, config))
            return type("Response", (), {"text": None if len(calls) > 1 else answer()})()

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            assert api_key == "test-key"
            self.models = FakeModels()

    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", " test-key ")
    monkeypatch.setattr(genai, "Client", FakeClient)
    generate = make_gemini_generate()

    assert generate("prompt one") == answer()
    model, contents, config = calls[0]
    assert model == GEMINI_MODEL == scene_tagger.GEMINI_MODEL
    assert contents == "prompt one"
    assert config.temperature == 0
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["required"] == ["emotion", "intensity", "narrative_function"]
    assert config.thinking_config.thinking_level == "LOW"
    assert generate("prompt two") == ""  # no text (e.g. blocked) becomes "" -> TaggingError later


def xml_script(n_scenes, title_page=True):
    lead = "<scene><scene_description>A SCRIPT by Someone</scene_description></scene>" if title_page else ""
    body = "".join(
        f"<scene><stage_direction>INT. ROOM {i} - DAY</stage_direction>"
        f"<dialogue>Line {i}.</dialogue></scene>"
        for i in range(n_scenes)
    )
    return f"<script>{lead}{body}</script>"


@pytest.fixture
def film_data(tmp_path, monkeypatch):
    import pandas as pd

    movies = tmp_path / "movies.parquet"
    pd.DataFrame(
        {"imdb_id": ["tt1", "tt2"], "title": ["Film One", "Film Two"],
         "script": [xml_script(8), xml_script(3, title_page=False)]}
    ).to_parquet(movies)
    out_dir = tmp_path / "scene_analysis"
    monkeypatch.setattr(scene_tagger, "MOVIES_FILE", movies)
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", out_dir)
    return out_dir


def always(text):
    calls = []

    def generate(prompt):
        calls.append(prompt)
        return text

    generate.calls = calls
    return generate


def read_lines(path):
    return [SceneAnalysis.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_main_default_limit_writes_jsonl(film_data, capsys):
    generate = always(answer(emotion="joy"))
    scene_tagger.main(["tt1"], generate=generate)
    rows = read_lines(film_data / "tt1.jsonl")
    # scene 0 is the title page (skipped); the next 5 scenes are tagged
    assert [r.scene_index for r in rows] == [1, 2, 3, 4, 5]
    assert all(r.emotion == "joy" for r in rows)
    assert len(generate.calls) == 5
    out = capsys.readouterr().out
    assert "Film One (tt1): wrote 5 scenes" in out
    assert "skipped_headless: 1" in out


def test_main_limit_and_all(film_data):
    scene_tagger.main(["tt1", "--limit", "2"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(film_data / "tt1.jsonl")] == [1, 2]
    scene_tagger.main(["tt2", "--all"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(film_data / "tt2.jsonl")] == [0, 1, 2]


def test_main_limit_without_title_page(film_data):
    scene_tagger.main(["tt2", "--limit", "2"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(film_data / "tt2.jsonl")] == [0, 1]


def test_main_refuses_to_overwrite_before_any_call(film_data):
    scene_tagger.main(["tt2", "--limit", "1"], generate=always(answer()))
    generate = always(answer())
    with pytest.raises(FileExistsError, match="--overwrite"):
        scene_tagger.main(["tt2", "--all"], generate=generate)
    assert generate.calls == []
    assert len(read_lines(film_data / "tt2.jsonl")) == 1

    scene_tagger.main(["tt2", "--all", "--overwrite"], generate=always(answer()))
    assert len(read_lines(film_data / "tt2.jsonl")) == 3


def test_main_reports_failures_and_writes_the_rest(film_data, capsys):
    answers = iter([answer(), "not json", answer()])
    scene_tagger.main(["tt2", "--all"], generate=lambda prompt: next(answers))
    assert [r.scene_index for r in read_lines(film_data / "tt2.jsonl")] == [0, 2]
    out = capsys.readouterr().out
    assert "failed: 1" in out
    assert "failed scene 1: Scene 1: response is not valid JSON" in out


def test_main_unknown_imdb_id(film_data):
    with pytest.raises(ValueError, match="tt999"):
        scene_tagger.main(["tt999"], generate=always(answer()))


def test_main_missing_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr(scene_tagger, "MOVIES_FILE", tmp_path / "missing.parquet")
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", tmp_path / "out")
    with pytest.raises(FileNotFoundError, match=r"src\.data_prep\.merge"):
        scene_tagger.main(["tt1"], generate=always(answer()))


@pytest.mark.parametrize("argv", [["tt1", "--limit", "0"], ["tt1", "--limit", "2", "--all"]])
def test_main_rejects_bad_arguments(film_data, argv):
    with pytest.raises(SystemExit):
        scene_tagger.main(argv, generate=always(answer()))


def test_main_without_key_fails_before_any_request(film_data, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        scene_tagger.main(["tt1"])
    assert not (film_data / "tt1.jsonl").exists()


def test_make_gemini_generate_sets_timeout_and_disables_retries(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            seen["http_options"] = http_options

    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", FakeClient)
    make_gemini_generate()
    options = seen["http_options"]
    assert options.timeout == scene_tagger.REQUEST_TIMEOUT_MS == 120_000
    assert options.retry_options.attempts == 1


def test_main_ollama_backend_uses_the_local_model(film_data, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)  # Gemini is never needed
    seen = {}

    def fake_ollama(prompt):
        seen.setdefault("prompts", []).append(prompt)
        return answer(emotion="fear")

    monkeypatch.setattr(scene_tagger, "make_ollama_tag_generate", lambda: fake_ollama)
    scene_tagger.main(["tt2", "--all", "--backend", "ollama"])
    rows = read_lines(film_data / "tt2.jsonl")
    assert [r.scene_index for r in rows] == [0, 1, 2] and all(r.emotion == "fear" for r in rows)
    assert len(seen["prompts"]) == 3 and "SCENE HEADING: INT. ROOM 0 - DAY" in seen["prompts"][0]
    assert "Film Two (tt2): tagging 3 scenes with ollama (llama3.1:8b)" in capsys.readouterr().out


def test_make_ollama_tag_generate_sends_the_response_schema(monkeypatch):
    seen = {}

    def fake_make(**kwargs):
        seen.update(kwargs)
        return lambda prompt: ""

    monkeypatch.setattr(scene_tagger.ollama, "make_ollama_generate", fake_make)
    scene_tagger.make_ollama_tag_generate()
    assert seen == {"model": "llama3.1:8b", "response_format": scene_tagger.RESPONSE_SCHEMA}
    scene_tagger.make_ollama_tag_generate("qwen2.5:14b")
    assert seen["model"] == "qwen2.5:14b"


def test_main_prints_progress_every_ten_scenes(tmp_path, monkeypatch, capsys):
    import pandas as pd

    movies = tmp_path / "movies.parquet"
    pd.DataFrame({"imdb_id": ["tt3"], "title": ["Long"], "script": [xml_script(25)]}).to_parquet(movies)
    monkeypatch.setattr(scene_tagger, "MOVIES_FILE", movies)
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", tmp_path / "out")
    scene_tagger.main(["tt3", "--all"], generate=always(answer()))
    out = capsys.readouterr().out
    assert "Long (tt3): tagging 25 scenes with gemini (gemini-3.6-flash)" in out
    progress = [line for line in out.splitlines() if " s per scene" in line]
    assert [line.split()[0] for line in progress] == ["10/25", "20/25"]


def test_tag_scenes_reports_progress_including_failures():
    seen = []
    scenes = [Scene(index=i, heading=f"INT. {i}", text="x") for i in range(3)]
    answers = iter([answer(), "not json", answer()])
    tag_scenes(scenes, lambda prompt: next(answers), seen.append)
    assert seen == [1, 2, 3]


def gemini_error(code, status, quota_id=None, retry_delay=None):
    from google.genai import errors

    details = []
    if quota_id:
        details.append({"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": quota_id, "quotaValue": "20"}]})
    if retry_delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay})
    body = {"error": {"code": code, "message": "x", "status": status, "details": details}}
    return (errors.ServerError if code >= 500 else errors.ClientError)(code, body)


PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
PER_DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"


def scripted_gemini(monkeypatch, *outcomes):
    """make_gemini_generate with a fake client answering `outcomes` in turn; returns generate, waits, shown."""
    queue = list(outcomes)

    class FakeModels:
        def generate_content(self, model, contents, config):
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return type("Response", (), {"text": outcome})()

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = FakeModels()

    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", FakeClient)
    waits, shown = [], []
    return make_gemini_generate(sleep=waits.append, show=shown.append), waits, shown


def test_gemini_retries_a_504_then_answers(monkeypatch):
    generate, waits, shown = scripted_gemini(monkeypatch, gemini_error(504, "DEADLINE_EXCEEDED"), answer())
    assert generate("p") == answer() and waits == [30]
    assert shown == ["  Gemini 504 DEADLINE_EXCEEDED; retrying in 30 s (retry 1 of 2)"]


def test_gemini_stops_after_two_transient_retries(monkeypatch):
    error = gemini_error(504, "DEADLINE_EXCEEDED")
    generate, waits, _ = scripted_gemini(monkeypatch, error, error, error)
    with pytest.raises(scene_tagger.GeminiStopped,
                       match=r"kept failing \(504 DEADLINE_EXCEEDED\) after 2 retries. Progress is saved"):
        generate("p")
    assert waits == [30, 60]


def test_gemini_timeout_is_retried(monkeypatch):
    import httpx

    generate, waits, shown = scripted_gemini(monkeypatch, httpx.ReadTimeout("slow"), answer())
    assert generate("p") == answer() and waits == [30] and "Gemini timeout" in shown[0]


def test_gemini_httpx2_timeout_is_retried(monkeypatch):
    # google-genai 3.7 sends through httpx2, whose timeouts are not httpx ones
    httpx2 = pytest.importorskip("httpx2")

    assert scene_tagger.classify_gemini_error(httpx2.ReadTimeout("slow")) == ("transient", None)
    generate, waits, shown = scripted_gemini(monkeypatch, httpx2.ReadTimeout("slow"), answer())
    assert generate("p") == answer() and waits == [30]
    assert shown == ["  Gemini timeout; retrying in 30 s (retry 1 of 2)"]


def test_gemini_stops_after_repeated_httpx2_timeouts(monkeypatch):
    httpx2 = pytest.importorskip("httpx2")

    error = httpx2.ReadTimeout("slow")
    generate, waits, _ = scripted_gemini(monkeypatch, error, error, error)
    with pytest.raises(scene_tagger.GeminiStopped, match=r"kept failing \(timeout\) after 2 retries"):
        generate("p")
    assert waits == [30, 60]


def test_unrelated_error_is_not_retried():
    assert scene_tagger.classify_gemini_error(ValueError("bad")) == ("other", None)


def test_gemini_per_minute_429_waits_the_retry_delay(monkeypatch):
    generate, waits, shown = scripted_gemini(
        monkeypatch, gemini_error(429, "RESOURCE_EXHAUSTED", PER_MINUTE, "51.3s"),
        gemini_error(429, "RESOURCE_EXHAUSTED", PER_MINUTE, "500s"),
        gemini_error(429, "RESOURCE_EXHAUSTED"), answer())
    assert generate("p") == answer()
    assert waits == [52.3, 120, 60]
    assert shown[0] == "  Gemini 429 RESOURCE_EXHAUSTED; retrying in 52 s (retry 1 of 3)"


def test_gemini_per_minute_429_gives_up_after_three_retries(monkeypatch):
    error = gemini_error(429, "RESOURCE_EXHAUSTED", PER_MINUTE, "5s")
    generate, waits, _ = scripted_gemini(monkeypatch, error, error, error, error)
    with pytest.raises(scene_tagger.GeminiStopped, match="after 3 retries"):
        generate("p")
    assert waits == [6, 6, 6]


def test_gemini_daily_quota_stops_at_once(monkeypatch):
    generate, waits, _ = scripted_gemini(monkeypatch, gemini_error(429, "RESOURCE_EXHAUSTED", PER_DAY, "39823s"))
    with pytest.raises(scene_tagger.GeminiStopped) as stopped:
        generate("p")
    assert waits == []
    assert str(stopped.value) == (
        "Gemini's daily free-tier quota (20 requests for gemini-3.6-flash) is used up. Progress is saved; "
        "run the same command again after the quota resets (about 11h from now).")


def test_gemini_daily_quota_without_delay_has_no_hint(monkeypatch):
    generate, _, _ = scripted_gemini(monkeypatch, gemini_error(429, "RESOURCE_EXHAUSTED", PER_DAY))
    with pytest.raises(scene_tagger.GeminiStopped, match=r"after the quota resets\.$"):
        generate("p")


def test_gemini_other_errors_are_not_retried(monkeypatch):
    from google.genai import errors

    generate, waits, _ = scripted_gemini(monkeypatch, gemini_error(400, "INVALID_ARGUMENT"))
    with pytest.raises(errors.ClientError):
        generate("p")
    assert waits == []


def stop_after(count):
    """A generate that answers `count` times, then reports the daily quota."""
    calls = []

    def generate(prompt):
        calls.append(prompt)
        if len(calls) > count:
            raise scene_tagger.GeminiStopped("Gemini's daily free-tier quota is used up. Progress is saved.")
        return answer()

    generate.calls = calls
    return generate


def test_main_daily_stop_keeps_what_was_tagged(film_data, capsys):
    with pytest.raises(SystemExit) as exit_info:
        scene_tagger.main(["tt1", "--limit", "5"], generate=stop_after(2))
    assert exit_info.value.code == 1
    assert [r.scene_index for r in read_lines(film_data / "tt1.jsonl")] == [1, 2]
    out = capsys.readouterr().out
    assert "stopped after saving 2 scenes" in out and "daily free-tier quota is used up" in out


def test_main_resume_tags_only_the_next_untagged_scenes(film_data, capsys):
    scene_tagger.main(["tt1", "--limit", "3"], generate=always(answer(emotion="joy")))
    generate = always(answer(emotion="fear"))
    scene_tagger.main(["tt1", "--resume", "--limit", "2"], generate=generate)
    rows = read_lines(film_data / "tt1.jsonl")
    assert [(r.scene_index, r.emotion) for r in rows] == [(1, "joy"), (2, "joy"), (3, "joy"), (4, "fear"),
                                                          (5, "fear")]
    assert len(generate.calls) == 2 and "SCENE HEADING: INT. ROOM 3 - DAY" in generate.calls[0]
    assert "wrote 2 scenes to" in capsys.readouterr().out
    scene_tagger.main(["tt1", "--resume", "--all"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(film_data / "tt1.jsonl")] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert "(8 tagged in total)" in capsys.readouterr().out


def test_main_resume_without_a_file_starts_fresh(film_data):
    scene_tagger.main(["tt2", "--resume", "--limit", "2"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(film_data / "tt2.jsonl")] == [0, 1]


def test_main_resume_appends_after_a_cut_off_last_line(film_data):
    path = film_data / "tt2.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(SceneAnalysis(scene_index=0, **json.loads(answer())).model_dump_json(),
                    encoding="utf-8")  # no final newline
    scene_tagger.main(["tt2", "--resume", "--limit", "1"], generate=always(answer()))
    assert [r.scene_index for r in read_lines(path)] == [0, 1]


def test_main_resume_refuses_a_bad_file_before_any_call(film_data):
    path = film_data / "tt2.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("not json\n", encoding="utf-8")
    generate = always(answer())
    with pytest.raises(ValueError, match=r"tt2.jsonl:1: invalid SceneAnalysis"):
        scene_tagger.main(["tt2", "--resume"], generate=generate)
    assert generate.calls == [] and path.read_text(encoding="utf-8") == "not json\n"


def test_main_existing_file_message_names_resume(film_data):
    scene_tagger.main(["tt2", "--limit", "1"], generate=always(answer()))
    with pytest.raises(FileExistsError, match="--resume .* or --overwrite"):
        scene_tagger.main(["tt2", "--limit", "1"], generate=always(answer()))
    with pytest.raises(SystemExit):
        scene_tagger.main(["tt2", "--resume", "--overwrite"], generate=always(answer()))


def batch_answer(*entries):
    return json.dumps({"scenes": [{"scene_index": i, "emotion": e, "intensity": 0.5, "narrative_function": "action"}
                                  for i, e in entries]})


def scene(i, words=3):
    return Scene(index=i, heading=f"INT. ROOM {i} - DAY", text=" ".join(["word"] * words))


def test_batch_prompt_gives_labels_once_and_every_scene():
    prompt = scene_tagger.build_batch_prompt([scene(3), scene(7)])
    assert prompt.count("- fear: nervousness, dread, terror") == 1
    assert prompt.count("- transition:") == 1
    assert "SCENE 3\nSCENE HEADING: INT. ROOM 3 - DAY\nSCENE TEXT:\nword word word\n" in prompt
    assert prompt.endswith("SCENE 7\nSCENE HEADING: INT. ROOM 7 - DAY\nSCENE TEXT:\nword word word\n")
    assert '{"scenes": [{"scene_index": <the number after SCENE>' in prompt


def test_batch_prompt_still_truncates_each_scene():
    long = Scene(index=1, heading="INT. A - DAY", text="x" * (MAX_SCENE_CHARS + 50))
    assert TRUNCATION_MARKER in scene_tagger.build_batch_prompt([long])


def test_group_batches_respects_size_and_characters(monkeypatch):
    scenes = [scene(i) for i in range(7)]
    assert [[s.index for s in b] for b in scene_tagger.group_batches(scenes, 3)] == [[0, 1, 2], [3, 4, 5], [6]]
    monkeypatch.setattr(scene_tagger, "MAX_BATCH_CHARS", 30)
    sized = [scene(0, 5), scene(1, 5), scene(2, 20), scene(3, 1)]  # 24, 24, 99, 4 characters
    assert [[s.index for s in b] for b in scene_tagger.group_batches(sized, 10)] == [[0], [1], [2], [3]]
    small = [scene(i, 1) for i in range(9)]  # 4 characters each: 7 fit in 30
    assert [len(b) for b in scene_tagger.group_batches(small, 10)] == [7, 2]


def test_parse_batch_response_full_answer():
    found, failed = scene_tagger.parse_batch_response(batch_answer((2, "joy"), (5, "fear")), [2, 5])
    assert failed == {} and {i: a.emotion for i, a in found.items()} == {2: "joy", 5: "fear"}


def test_parse_batch_response_bad_entries_fail_only_their_scene():
    entries = json.loads(batch_answer((1, "joy"), (2, "fear"), (2, "joy"), (9, "joy")))["scenes"]
    entries.append({"scene_index": 3, "emotion": "boredom", "intensity": 0.5, "narrative_function": "action"})
    found, failed = scene_tagger.parse_batch_response(json.dumps({"scenes": entries}), [1, 2, 3, 4])
    assert list(found) == [1]
    assert "more than one entry" in failed[2] and "invalid tags" in failed[3]
    assert failed[4] == "Scene 4: missing from the batch answer" and 9 not in failed


@pytest.mark.parametrize("text, message", [("not json", "not valid JSON"), ('{"tags": []}', 'no "scenes" list'),
                                           ("[1, 2]", 'no "scenes" list')])
def test_parse_batch_response_unreadable_answer_fails_the_batch(text, message):
    found, failed = scene_tagger.parse_batch_response(text, [1, 2])
    assert found == {} and set(failed) == {1, 2} and message in failed[1]


def test_tag_scenes_in_batches_saves_and_reports_per_scene():
    scenes = [Scene(index=0, heading="", text="title page")] + [scene(i) for i in range(1, 6)]
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        indexes = [int(n) for n in re.findall(r"^SCENE (\d+)$", prompt, re.MULTILINE)]
        return batch_answer(*[(i, "joy") for i in indexes if i != 4])  # scene 4 left out

    saved, sent = [], []
    analyses, counts, failures = tag_scenes(scenes, generate, sent.append, saved.append, batch_size=3)
    assert len(prompts) == 2
    assert [a.scene_index for a in analyses] == [1, 2, 3, 5] == [a.scene_index for a in saved]
    assert sent == [1, 2, 3, 4, 5] and list(failures) == [4]
    assert counts == {"tagged": 4, "failed": 1, "skipped_headless": 1}


def test_batch_size_one_sends_the_single_scene_prompts():
    prompts = []
    tag_scenes([scene(1), scene(2)], lambda p: prompts.append(p) or answer(), batch_size=1)
    assert prompts == [build_prompt(scene(1)), build_prompt(scene(2))]


def test_gemini_batch_schema_is_passed_to_the_config(monkeypatch):
    seen = {}

    class FakeModels:
        def generate_content(self, model, contents, config):
            seen["schema"] = config.response_json_schema
            return type("Response", (), {"text": "{}"})()

    class FakeClient:
        def __init__(self, api_key, http_options=None):
            self.models = FakeModels()

    from google import genai

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(genai, "Client", FakeClient)
    make_gemini_generate(schema=scene_tagger.BATCH_RESPONSE_SCHEMA)("p")
    assert seen["schema"]["properties"]["scenes"]["items"]["required"] == [
        "scene_index", "emotion", "intensity", "narrative_function"]


def batch_generate():
    """Answers every SCENE <n> block of a batch prompt; records the prompts."""
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        return batch_answer(*[(int(n), "joy") for n in re.findall(r"^SCENE (\d+)$", prompt, re.MULTILINE)])

    generate.calls = prompts
    return generate


def test_main_batch_sends_fewer_requests(film_data, capsys):
    generate = batch_generate()
    scene_tagger.main(["tt1", "--limit", "7", "--batch", "3"], generate=generate)
    assert len(generate.calls) == 3
    assert [r.scene_index for r in read_lines(film_data / "tt1.jsonl")] == [1, 2, 3, 4, 5, 6, 7]
    assert "tagging 7 scenes with gemini (gemini-3.6-flash), up to 3 scenes per request" in capsys.readouterr().out


def test_main_batch_with_resume_skips_tagged_scenes(film_data):
    scene_tagger.main(["tt1", "--limit", "2"], generate=always(answer()))
    generate = batch_generate()
    scene_tagger.main(["tt1", "--resume", "--all", "--batch", "4"], generate=generate)
    assert len(generate.calls) == 2 and "SCENE 1\n" not in generate.calls[0]
    assert [r.scene_index for r in read_lines(film_data / "tt1.jsonl")] == [1, 2, 3, 4, 5, 6, 7, 8]


@pytest.mark.parametrize("argv", [["tt1", "--batch", "3", "--backend", "ollama"], ["tt1", "--batch", "0"],
                                  ["tt1", "--batch", "21"]])
def test_main_rejects_bad_batch_arguments(film_data, argv):
    with pytest.raises(SystemExit):
        scene_tagger.main(argv, generate=always(answer()))
    assert not (film_data / "tt1.jsonl").exists()
