import json

import pandas as pd
import pytest

from src.benchmark import emotion_benchmark as bench
from src.benchmark.emotion_benchmark import build_report, draw_sample, read_records
from src.schemas.benchmark import BenchmarkScene, EmotionTag, HandLabel, ModelTag

TITLE_PAGE = "<scene><scene_description>A SCRIPT by Someone</scene_description></scene>"


def xml_script(n_scenes, title_page=True, prefix="ROOM"):
    body = "".join(
        f"<scene><stage_direction>INT. {prefix} {i} - DAY</stage_direction>"
        f"<dialogue>Line {i}.</dialogue></scene>"
        for i in range(n_scenes)
    )
    return f"<script>{TITLE_PAGE if title_page else ''}{body}</script>"


def movies_frame(n_films, untaggable=()):
    rows = []
    for i in range(n_films):
        imdb_id = f"tt{i:03d}"
        script = f"<script>{TITLE_PAGE}</script>" if imdb_id in untaggable else xml_script(4, prefix=imdb_id)
        rows.append({"imdb_id": imdb_id, "title": f"Film {i}", "script": script})
    return pd.DataFrame(rows)


def answer(**overrides):
    data = {"emotion": "fear", "intensity": 0.6, "narrative_function": "action"}
    data.update(overrides)
    return json.dumps(data)


class Output:
    def __init__(self):
        self.lines = []

    def __call__(self, text):
        self.lines.append(text)

    @property
    def text(self):
        return "\n".join(self.lines)


@pytest.fixture(autouse=True)
def no_real_sleep(monkeypatch):
    """Tests never wait: the tag pause is replaced unless a test passes its own sleep."""
    monkeypatch.setattr(bench.time, "sleep", lambda seconds: None)


@pytest.fixture
def bench_dir(tmp_path, monkeypatch):
    movies = tmp_path / "movies.parquet"
    movies_frame(8, untaggable={"tt005"}).to_parquet(movies)
    out = tmp_path / "benchmark"
    monkeypatch.setattr(bench, "MOVIES_FILE", movies)
    monkeypatch.setattr(bench, "BENCHMARK_DIR", out)
    monkeypatch.setattr(bench, "SAMPLE_SIZE", 5)
    return out


def write_lines(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(record.model_dump_json() + "\n" for record in records), encoding="utf-8")


def sample_scene(sample_id):
    return BenchmarkScene(sample_id=sample_id, imdb_id=f"tt{sample_id}", title="F",
                          scene_index=sample_id, heading="INT. A", text="t")


def test_draw_sample_is_reproducible_and_one_per_film():
    movies = movies_frame(20)
    first = draw_sample(movies, 10, seed=3)
    assert first == draw_sample(movies.sample(frac=1, random_state=1), 10, seed=3)  # row order ignored
    assert [scene.sample_id for scene in first] == list(range(1, 11))
    assert len({scene.imdb_id for scene in first}) == 10
    assert first != draw_sample(movies, 10, seed=4)


def test_draw_sample_never_picks_headless_and_skips_untaggable_films():
    movies = movies_frame(6, untaggable={"tt002", "tt004"})
    sample = draw_sample(movies, 4, seed=3)
    assert {scene.imdb_id for scene in sample} == {"tt000", "tt001", "tt003", "tt005"}
    for scene in sample:
        assert scene.heading.startswith(f"INT. {scene.imdb_id} ")
        assert scene.scene_index >= 1  # index 0 is the title page


def test_draw_sample_too_few_films():
    with pytest.raises(ValueError, match="Only 3 films"):
        draw_sample(movies_frame(4, untaggable={"tt001"}), 4, seed=3)


def test_sample_command_writes_once_and_refuses_overwrite(bench_dir):
    show = Output()
    bench.main(["sample"], show=show)
    sample = read_records(bench_dir / "sample.jsonl", BenchmarkScene)
    assert len(sample) == 5 and "tt005" not in {scene.imdb_id for scene in sample}
    assert "Wrote 5 scenes" in show.text
    before = (bench_dir / "sample.jsonl").read_bytes()
    assert b"\r" not in before
    with pytest.raises(FileExistsError, match="never overwritten"):
        bench.main(["sample"], show=show)
    assert (bench_dir / "sample.jsonl").read_bytes() == before


def test_sample_command_missing_parquet(bench_dir, monkeypatch, tmp_path):
    monkeypatch.setattr(bench, "MOVIES_FILE", tmp_path / "missing.parquet")
    with pytest.raises(FileNotFoundError, match=r"src\.data_prep\.merge"):
        bench.main(["sample"], show=Output())


def test_commands_need_a_sample_first(bench_dir):
    for command in ["label", "tag", "report"]:
        with pytest.raises(FileNotFoundError, match="sample` first"):
            bench.main([command], generate=lambda prompt: answer(), show=Output())


def test_read_records_rejects_bad_lines(tmp_path):
    path = tmp_path / "labels.jsonl"
    path.write_text(HandLabel(sample_id=1, skipped=True).model_dump_json() + "\n{not json\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"labels\.jsonl:2: invalid HandLabel"):
        read_records(path, HandLabel)
    write_lines(path, [HandLabel(sample_id=1, skipped=True)] * 2)
    with pytest.raises(ValueError, match=r":2: duplicate sample_id 1"):
        read_records(path, HandLabel)
    write_lines(path, [HandLabel(sample_id=9, skipped=True)])
    with pytest.raises(ValueError, match="sample_id 9 is not in the sample"):
        read_records(path, HandLabel, known_ids={1, 2})
    assert read_records(tmp_path / "missing.jsonl", HandLabel) == []


def scripted(*answers):
    answers = list(answers)

    def ask(prompt):
        if not answers:
            raise EOFError
        return answers.pop(0)

    return ask


def test_label_command_appends_and_resumes(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    show = Output()
    bench.main(["label"], ask=scripted("4", "1", "s"), show=show)  # 1 labeled, 2 skipped, then EOF
    assert "Labeled this session: 1, skipped: 1, remaining: 1" in show.text
    bench.main(["label"], ask=scripted("7", "6"), show=show)
    labels = read_records(bench_dir / "labels.jsonl", HandLabel)
    assert labels == [
        HandLabel(sample_id=1, emotion="joy", narrative_function="setup"),
        HandLabel(sample_id=2, skipped=True),
        HandLabel(sample_id=3, emotion="neutral", narrative_function="transition"),
    ]
    assert b"\r" not in (bench_dir / "labels.jsonl").read_bytes()


def test_label_command_rejects_unknown_ids_without_touching_file(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    write_lines(bench_dir / "labels.jsonl", [HandLabel(sample_id=5, skipped=True)])
    before = (bench_dir / "labels.jsonl").read_bytes()
    with pytest.raises(ValueError, match="not in the sample"):
        bench.main(["label"], ask=scripted("1", "1"), show=Output())
    assert (bench_dir / "labels.jsonl").read_bytes() == before


def test_labeler_never_reads_model_tags(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    (bench_dir / "model_tags.jsonl").write_text("{not valid", encoding="utf-8")
    bench.main(["label"], ask=scripted("4", "1"), show=Output())  # a corrupt tags file is never opened
    assert read_records(bench_dir / "labels.jsonl", HandLabel)[0].emotion == "joy"


class FakeGenerate:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        result = self.answers.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_tag_command_appends_in_order_and_resumes(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    show = Output()
    bench.main(["tag"], generate=FakeGenerate(answer(emotion="joy"), "not json", answer()), show=show)
    tags = read_records(bench_dir / "model_tags.jsonl", ModelTag)
    assert [(tag.sample_id, tag.emotion) for tag in tags] == [(1, "joy"), (3, "fear")]
    assert "Tagged this run: 2, failed: 1, already tagged: 0, remaining: 1" in show.text
    assert "failed sample 2: Scene 2: response is not valid JSON" in show.text

    retry = FakeGenerate(answer(emotion="sadness"))
    bench.main(["tag"], generate=retry, show=show)
    assert len(retry.prompts) == 1 and "SCENE HEADING: INT. A" in retry.prompts[0]
    tags = read_records(bench_dir / "model_tags.jsonl", ModelTag)
    assert [(tag.sample_id, tag.emotion) for tag in tags] == [(1, "joy"), (3, "fear"), (2, "sadness")]
    assert "Tagged this run: 1, failed: 0, already tagged: 2, remaining: 0" in show.text


def test_tag_command_network_error_keeps_saved_tags(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    with pytest.raises(ConnectionError):
        bench.main(["tag"], generate=FakeGenerate(answer(), ConnectionError("down")), show=Output())
    assert [tag.sample_id for tag in read_records(bench_dir / "model_tags.jsonl", ModelTag)] == [1]


def test_tag_command_missing_key_fails_before_any_request(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        bench.main(["tag"], show=Output())
    assert not (bench_dir / "model_tags.jsonl").exists()


def test_tag_command_with_everything_tagged_needs_no_key(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    write_lines(bench_dir / "model_tags.jsonl",
                [ModelTag(sample_id=1, emotion="joy", intensity=0.5, narrative_function="setup")])
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    show = Output()
    bench.main(["tag"], show=show)
    assert "Tagged this run: 0, failed: 0, already tagged: 1, remaining: 0" in show.text


def tag(sample_id, emotion, function):
    return ModelTag(sample_id=sample_id, emotion=emotion, intensity=0.5, narrative_function=function)


def label(sample_id, emotion=None, function=None):
    if emotion is None:
        return HandLabel(sample_id=sample_id, skipped=True)
    return HandLabel(sample_id=sample_id, emotion=emotion, narrative_function=function)


def test_report_scores_only_labeled_and_tagged_pairs():
    sample = [sample_scene(i) for i in range(1, 7)]
    labels = [label(1, "joy", "setup"), label(2, "fear", "action"), label(3, "fear", "conflict"),
              label(4), label(5, "anger", "conflict")]
    tags = [tag(1, "joy", "setup"), tag(2, "fear", "conflict"), tag(3, "joy", "conflict"),
            tag(4, "sadness", "setup")]
    report = build_report(sample, labels, tags)
    for line in ["- Sampled: 6", "- Labeled: 4", "- Skipped: 1", "- Not yet labeled: 1",
                 "- Not yet tagged: 2", "- Scored pairs: 3"]:
        assert line in report
    emotion, function = report.split("## Narrative function")
    assert "- Accuracy: 0.667" in emotion and "- Accuracy: 0.667" in function
    assert "| human \\ model | anger | disgust | fear | joy | sadness | surprise | neutral |" in emotion
    assert "| fear | 0 | 0 | 1 | 1 | 0 | 0 | 0 |" in emotion
    assert "| action | 0 | 1 | 0 | 0 | 0 | 0 | 0 |" in function


def test_report_kappa_not_available_when_one_label_dominates():
    report = build_report([sample_scene(1)], [label(1, "neutral", "setup")], [tag(1, "neutral", "setup")])
    assert "- Cohen's kappa: n/a (one label dominates both sides)" in report


def test_report_with_nothing_to_score(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    write_lines(bench_dir / "labels.jsonl", [label(1)])
    show = Output()
    bench.main(["report"], show=show)
    assert "Nothing to score yet" in show.text and "- Not yet tagged: 2" in show.text
    written = (bench_dir / "report.md").read_bytes()
    assert written.decode("utf-8") == show.lines[-1] and b"\r" not in written


def test_tag_command_pauses_between_requests_only(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    events = []
    generate = FakeGenerate(answer(), answer(), answer())

    def recording_generate(prompt):
        events.append("request")
        return generate(prompt)

    bench.main(["tag"], generate=recording_generate, show=Output(),
               sleep=lambda seconds: events.append(("sleep", seconds)))
    assert events == ["request", ("sleep", 13), "request", ("sleep", 13), "request"]
    assert bench.REQUEST_PAUSE_SECONDS == 13


def test_tag_command_single_request_does_not_sleep(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    sleeps = []
    bench.main(["tag"], generate=lambda prompt: answer(), show=Output(), sleep=sleeps.append)
    assert sleeps == []


def test_label_appends_on_a_new_line_after_hand_edit_without_final_newline(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    labels_path = bench_dir / "labels.jsonl"
    labels_path.write_text(label(1, "joy", "setup").model_dump_json(), encoding="utf-8")  # no final newline
    bench.main(["label"], ask=scripted("3", "2"), show=Output())
    assert read_records(labels_path, HandLabel) == [label(1, "joy", "setup"), label(2, "fear", "conflict")]
    assert labels_path.read_bytes().count(b"\n") == 2


def test_tag_appends_on_a_new_line_after_cut_off_file(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    tags_path = bench_dir / "model_tags.jsonl"
    tags_path.write_text(tag(1, "joy", "setup").model_dump_json(), encoding="utf-8")
    bench.main(["tag"], generate=lambda prompt: answer(), show=Output())
    assert [t.sample_id for t in read_records(tags_path, ModelTag)] == [1, 2]


def test_append_after_final_newline_adds_no_blank_line(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    write_lines(bench_dir / "labels.jsonl", [label(1)])
    bench.main(["label"], ask=scripted("1", "1"), show=Output())
    assert b"\n\n" not in (bench_dir / "labels.jsonl").read_bytes()
    assert len(read_records(bench_dir / "labels.jsonl", HandLabel)) == 2


def test_read_records_keeps_unicode_line_separators_inside_text(tmp_path):
    path = tmp_path / "sample.jsonl"
    scene = sample_scene(1).model_copy(update={"text": "one\u2028two\u2029three\u0085four"})
    write_lines(path, [scene, sample_scene(2)])
    assert read_records(path, BenchmarkScene) == [scene, sample_scene(2)]


def test_read_records_accepts_crlf_and_missing_final_newline(tmp_path):
    path = tmp_path / "labels.jsonl"
    first, second = label(1), label(2, "joy", "setup")
    path.write_bytes((first.model_dump_json() + "\r\n" + second.model_dump_json()).encode("utf-8"))
    assert read_records(path, HandLabel) == [first, second]
    path.write_bytes(b"")
    assert read_records(path, HandLabel) == []


def test_read_records_blank_line_in_the_middle_still_fails(tmp_path):
    path = tmp_path / "labels.jsonl"
    path.write_text(label(1).model_dump_json() + "\n\n" + label(2).model_dump_json() + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"labels\.jsonl:2: invalid HandLabel"):
        read_records(path, HandLabel)


def test_ollama_tags_go_to_their_own_file_without_pauses(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    gemini_tags = [ModelTag(sample_id=1, emotion="joy", intensity=0.5, narrative_function="setup")]
    write_lines(bench_dir / "model_tags.jsonl", gemini_tags)
    before = (bench_dir / "model_tags.jsonl").read_bytes()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)  # Gemini is never needed
    local = FakeGenerate(answer(emotion="fear"), "not json", answer(emotion="sadness"))
    monkeypatch.setattr(bench, "make_ollama_tag_generate", lambda model: local)
    sleeps = []
    show = Output()
    bench.main(["tag", "--backend", "ollama"], show=show, sleep=sleeps.append)
    assert sleeps == [] and len(local.prompts) == 3
    tags = read_records(bench_dir / "model_tags.ollama.jsonl", ModelTag)
    assert [(t.sample_id, t.emotion) for t in tags] == [(1, "fear"), (3, "sadness")]
    assert "Tagged this run: 2, failed: 1, already tagged: 0, remaining: 1" in show.text
    assert (bench_dir / "model_tags.jsonl").read_bytes() == before

    retry = FakeGenerate(answer(emotion="joy"))
    monkeypatch.setattr(bench, "make_ollama_tag_generate", lambda model: retry)
    bench.main(["tag", "--backend", "ollama"], show=show)
    assert len(retry.prompts) == 1
    assert [t.sample_id for t in read_records(bench_dir / "model_tags.ollama.jsonl", ModelTag)] == [1, 3, 2]


def test_ollama_report_scores_the_ollama_tags(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    write_lines(bench_dir / "labels.jsonl", [label(1, "joy", "setup"), label(2, "fear", "action")])
    write_lines(bench_dir / "model_tags.jsonl", [tag(1, "sadness", "setup")])
    write_lines(bench_dir / "model_tags.ollama.jsonl", [tag(1, "joy", "setup"), tag(2, "fear", "action")])
    show = Output()
    bench.main(["report", "--backend", "ollama"], show=show)
    written = (bench_dir / "report.ollama.md").read_text(encoding="utf-8")
    assert "- Tagger: ollama (llama3.1:8b)" in written and "- Accuracy: 1.000" in written
    assert not (bench_dir / "report.md").exists()
    bench.main(["report"], show=show)
    gemini = (bench_dir / "report.md").read_text(encoding="utf-8")
    assert "Tagger" not in gemini and "- Not yet tagged: 1" in gemini


def test_tag_command_limit_tags_only_n(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    show = Output()
    generate = FakeGenerate(answer(), answer())
    bench.main(["tag", "--limit", "2"], generate=generate, show=show)
    assert [t.sample_id for t in read_records(bench_dir / "model_tags.jsonl", ModelTag)] == [1, 2]
    assert "Tagged this run: 2, failed: 0, already tagged: 0, remaining: 1" in show.text
    with pytest.raises(SystemExit):
        bench.main(["tag", "--limit", "0"], generate=generate, show=show)


def test_tag_command_daily_stop_keeps_saved_tags(bench_dir):
    from src.analysis.scene_tagger import GeminiStopped

    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    show = Output()
    generate = FakeGenerate(answer(), GeminiStopped("Gemini's daily free-tier quota is used up."))
    with pytest.raises(SystemExit) as exit_info:
        bench.main(["tag"], generate=generate, show=show)
    assert exit_info.value.code == 1
    assert [t.sample_id for t in read_records(bench_dir / "model_tags.jsonl", ModelTag)] == [1]
    assert "Tagged this run: 1, failed: 0, already tagged: 0, remaining: 2" in show.text
    assert show.lines[-1] == "Gemini's daily free-tier quota is used up."


def test_batch_tag_writes_its_own_file_and_pauses_per_request(bench_dir):
    import json as json_module
    import re as re_module

    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3, 4, 5)])
    write_lines(bench_dir / "model_tags.jsonl", [tag(1, "sadness", "setup")])
    before = (bench_dir / "model_tags.jsonl").read_bytes()
    events = []

    def generate(prompt):
        ids = [int(n) for n in re_module.findall(r"^SCENE (\d+)$", prompt, re_module.MULTILINE)]
        events.append(ids)
        entries = [{"scene_index": i, "emotion": "joy", "intensity": 0.5, "narrative_function": "setup"}
                   for i in ids if i != 4]  # sample 4 left out
        return json_module.dumps({"scenes": entries})

    show = Output()
    bench.main(["tag", "--batch", "2"], generate=generate, show=show,
               sleep=lambda seconds: events.append(("sleep", seconds)))
    assert events == [[1, 2], ("sleep", 13), [3, 4], ("sleep", 13), [5]]
    tags = read_records(bench_dir / "model_tags.batch.jsonl", ModelTag)
    assert [t.sample_id for t in tags] == [1, 2, 3, 5]
    assert "Tagged this run: 4, failed: 1, already tagged: 0, remaining: 1" in show.text
    assert "failed sample 4: Scene 4: missing from the batch answer" in show.text
    assert (bench_dir / "model_tags.jsonl").read_bytes() == before


def test_batch_report_scores_the_batch_file(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    write_lines(bench_dir / "labels.jsonl", [label(1, "joy", "setup")])
    write_lines(bench_dir / "model_tags.batch.jsonl", [tag(1, "joy", "setup")])
    bench.main(["report", "--batch"], show=Output())
    written = (bench_dir / "report.batch.md").read_text(encoding="utf-8")
    assert "- Tagger: gemini-3.6-flash, several scenes per request" in written and "- Accuracy: 1.000" in written
    assert not (bench_dir / "report.md").exists()


@pytest.mark.parametrize("argv", [["tag", "--batch", "2", "--backend", "ollama"],
                                  ["report", "--batch", "--backend", "ollama"], ["tag", "--batch", "21"]])
def test_batch_argument_errors(bench_dir, argv):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    with pytest.raises(SystemExit):
        bench.main(argv, generate=lambda prompt: "{}", show=Output())


def test_transformer_tags_go_to_their_own_file_and_resume(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    write_lines(bench_dir / "model_tags.jsonl", [tag(1, "joy", "setup")])
    before = (bench_dir / "model_tags.jsonl").read_bytes()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)  # Gemini is never needed
    calls = []

    def classify(texts):
        calls.append(texts)
        return [{"fear": 0.8, "neutral": 0.2} for _ in texts]

    monkeypatch.setattr(bench, "make_transformer_classify", lambda: classify)
    sleeps = []
    show = Output()
    bench.main(["tag", "--backend", "transformer", "--limit", "2"], show=show, sleep=sleeps.append)
    assert sleeps == [] and len(calls) == 2
    tags = read_records(bench_dir / "model_tags.transformer.jsonl", EmotionTag)
    assert [(t.sample_id, t.emotion, t.intensity) for t in tags] == [(1, "fear", 0.8), (2, "fear", 0.8)]
    assert "Tagged this run: 2, failed: 0, already tagged: 0, remaining: 1" in show.text
    assert (bench_dir / "model_tags.jsonl").read_bytes() == before

    bench.main(["tag", "--backend", "transformer"], show=show)
    assert len(calls) == 3
    assert [t.sample_id for t in read_records(bench_dir / "model_tags.transformer.jsonl", EmotionTag)] == [1, 2, 3]


def test_transformer_with_everything_tagged_loads_no_model(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    write_lines(bench_dir / "model_tags.transformer.jsonl", [EmotionTag(sample_id=1, emotion="joy", intensity=0.9)])

    def no_model():
        raise AssertionError("the model must not load")

    monkeypatch.setattr(bench, "make_transformer_classify", no_model)
    show = Output()
    bench.main(["tag", "--backend", "transformer"], show=show)
    assert "Tagged this run: 0, failed: 0, already tagged: 1, remaining: 0" in show.text


def test_transformer_report_scores_emotion_only(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1), sample_scene(2)])
    write_lines(bench_dir / "labels.jsonl", [label(1, "joy", "setup"), label(2, "fear", "action")])
    write_lines(bench_dir / "model_tags.transformer.jsonl",
                [EmotionTag(sample_id=1, emotion="joy", intensity=0.9),
                 EmotionTag(sample_id=2, emotion="sadness", intensity=0.4)])
    bench.main(["report", "--backend", "transformer"], show=Output())
    written = (bench_dir / "report.transformer.md").read_text(encoding="utf-8")
    assert "- Tagger: transformer (j-hartmann/emotion-english-distilroberta-base)" in written
    assert "## Emotion" in written and "- Accuracy: 0.500" in written
    assert "## Narrative function" not in written
    assert "Narrative function: not tagged by this backend." in written
    assert not (bench_dir / "report.md").exists()


def test_transformer_rejects_batch(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    with pytest.raises(SystemExit):
        bench.main(["tag", "--backend", "transformer", "--batch", "2"], show=Output())


def test_ollama_model_option_uses_its_own_files_and_resumes(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(i) for i in (1, 2, 3)])
    write_lines(bench_dir / "model_tags.ollama.jsonl", [tag(1, "joy", "setup")])
    before = (bench_dir / "model_tags.ollama.jsonl").read_bytes()
    models = []

    def make(model):
        models.append(model)
        return FakeGenerate(*[answer(emotion="anger")] * 3)

    monkeypatch.setattr(bench, "make_ollama_tag_generate", make)
    show = Output()
    bench.main(["tag", "--backend", "ollama", "--ollama-model", "qwen2.5:14b", "--limit", "2"], show=show)
    path = bench_dir / "model_tags.ollama-qwen2-5-14b.jsonl"
    assert models == ["qwen2.5:14b"]
    assert [t.sample_id for t in read_records(path, ModelTag)] == [1, 2]
    assert (bench_dir / "model_tags.ollama.jsonl").read_bytes() == before

    bench.main(["tag", "--backend", "ollama", "--ollama-model", "qwen2.5:14b"], show=show)
    assert [t.sample_id for t in read_records(path, ModelTag)] == [1, 2, 3]
    assert (bench_dir / "model_tags.ollama.jsonl").read_bytes() == before


def test_default_ollama_model_keeps_the_original_file(bench_dir, monkeypatch):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    models = []

    def make(model):
        models.append(model)
        return FakeGenerate(answer())

    monkeypatch.setattr(bench, "make_ollama_tag_generate", make)
    bench.main(["tag", "--backend", "ollama"], show=Output())
    assert models == ["llama3.1:8b"]
    assert [t.sample_id for t in read_records(bench_dir / "model_tags.ollama.jsonl", ModelTag)] == [1]
    assert not list(bench_dir.glob("model_tags.ollama-*.jsonl"))


def test_ollama_model_report_names_the_model(bench_dir):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    write_lines(bench_dir / "labels.jsonl", [label(1, "joy", "setup")])
    write_lines(bench_dir / "model_tags.ollama-qwen2-5-14b.jsonl", [tag(1, "joy", "setup")])
    bench.main(["report", "--backend", "ollama", "--ollama-model", "qwen2.5:14b"], show=Output())
    written = (bench_dir / "report.ollama-qwen2-5-14b.md").read_text(encoding="utf-8")
    assert "- Tagger: ollama (qwen2.5:14b)" in written and "- Accuracy: 1.000" in written
    assert not (bench_dir / "report.ollama.md").exists()


@pytest.mark.parametrize("argv", [["tag", "--ollama-model", "x"], ["report", "--backend", "transformer",
                                                                     "--ollama-model", "x"]])
def test_ollama_model_needs_the_ollama_backend(bench_dir, argv):
    write_lines(bench_dir / "sample.jsonl", [sample_scene(1)])
    with pytest.raises(SystemExit):
        bench.main(argv, generate=lambda prompt: "{}", show=Output())
