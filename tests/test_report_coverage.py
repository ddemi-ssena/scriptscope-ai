import json
import re

import numpy as np
import pandas as pd
import pytest

from src.rag import store
from src.rag.documents import film_documents
from src.reception import baseline
from src.report import coverage, norms
from src.schemas.coverage import CoverageReport
from src.schemas.screenplay import SceneAnalysis
from tests.test_rag_store import HashEmbedding
from tests.test_reception_baseline import meta, synthetic


def xml_scene(heading, *speakers, words=20):
    lines = "".join(f"<character>{name}</character><dialogue>Line.</dialogue>" for name in speakers)
    action = " ".join(["walk"] * words)
    return f"<scene><stage_direction>{heading}</stage_direction><scene_description>{action}" \
           f"</scene_description>{lines}</scene>"


def xml_script(*scenes):
    return "<script>" + "".join(scenes) + "</script>"


FULL = xml_script(xml_scene("INT. A - DAY", "ANNA", "BOB"), xml_scene("EXT. B - NIGHT", "ANNA"),
                  xml_scene("INT. C - NIGHT", "BOB", "ANNA", words=80))


@pytest.fixture
def env(tmp_path, monkeypatch):
    rows = [
        {"imdb_id": "tt1", "title": "Hunt", "year": 2001, "genres": np.array(["Crime"]), "split": "train",
         "summary": "a detective hunts a killer", "script": FULL, "vote_average": 8.0},
        {"imdb_id": "tt2", "title": "Stalk", "year": 2010, "genres": np.array(["Thriller"]), "split": "test",
         "summary": "a killer stalks a detective", "script": FULL, "vote_average": 7.9},
        {"imdb_id": "tt3", "title": "Quiet", "year": None, "genres": np.array([], dtype=object), "split": "test",
         "summary": None, "script": xml_script(xml_scene("INT. ROOM - DAY")), "vote_average": 7.5},
    ]
    frame = pd.DataFrame(rows)
    frame["year"] = frame["year"].astype("Int64")
    movies = tmp_path / "movies.parquet"
    frame.to_parquet(movies)
    monkeypatch.setattr(coverage, "MOVIES_FILE", movies)

    tags = tmp_path / "tags"
    tags.mkdir()
    lines = [SceneAnalysis(scene_index=i, emotion=e, intensity=0.5, narrative_function="conflict")
             for i, e in [(0, "joy"), (1, "fear")]]
    (tags / "tt1.jsonl").write_text("".join(a.model_dump_json() + "\n" for a in lines), encoding="utf-8")
    monkeypatch.setattr(coverage, "TAGS_DIR", tags)

    documents, _ = film_documents(frame, 7.3)
    store.build_store(documents, tmp_path / "chroma", HashEmbedding())
    monkeypatch.setattr(store, "STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(store, "EMBEDDING_FUNCTION", HashEmbedding())

    reception = tmp_path / "reception"
    reception.mkdir()
    features, labels = synthetic()
    baseline.train_model(features, labels).save_model(reception / "model.json")
    (reception / "meta.json").write_text(json.dumps(meta()), encoding="utf-8")
    monkeypatch.setattr(baseline, "RECEPTION_DIR", reception)

    monkeypatch.setattr(coverage, "REPORTS_DIR", tmp_path / "reports")
    norms_file = tmp_path / "reports" / "norms.json"
    norms_file.parent.mkdir()
    norms_file.write_text(json.dumps(norms.build_norms(frame, 7.3)), encoding="utf-8")
    monkeypatch.setattr(norms, "NORMS_FILE", norms_file)
    return tmp_path


TOO_FEW = ("an arc needs at least 20 tagged scenes spread over the film (the first in the first 10% of scenes, "
           "the last in the final 10%).")


def fake_generate(calls):
    def generate(prompt):
        calls.append(prompt)
        return "# Strengths\nClear pacing."
    return generate


def test_dataset_report_fills_every_section(env, capsys):
    calls = []
    coverage.main(["report", "tt1"], generate=fake_generate(calls))
    folder = env / "reports" / "tt1"
    assert sorted(p.name for p in folder.iterdir()) == ["curves.png", "graph.png", "report.json", "report.md"]
    report = CoverageReport.model_validate_json((folder / "report.json").read_text(encoding="utf-8"))
    assert len(calls) == 1 and "walk walk" not in calls[0]
    assert "a detective hunts a killer" not in calls[0] and "Hunt" not in calls[0]
    assert report.skipped == {"arc": TOO_FEW}  # two tagged scenes are no arc
    assert report.title == "Hunt" and report.year == 2001 and report.genres == ["Crime"]
    assert report.emotion.tagged == 2 and report.emotion.total == 3
    assert report.characters.top[0].name == "ANNA"
    assert report.reception is not None and baseline.TRAINING_CAVEAT in report.caveats
    assert "Emotion covers only 2 of 3 scenes; untagged scenes are left out." in report.caveats
    assert [f.imdb_id for f in report.reference_films] and "tt1" not in [f.imdb_id for f in report.reference_films]
    assert report.assessment == "#### Strengths\nClear pacing." and report.assessment_model == "llama3.1:8b"
    assert [c.feature for c in report.comparisons] == list(norms.STRUCTURE_FEATURES + norms.DIALOGUE_FEATURES)
    assert "Compared with highly rated films" in calls[0] and "percentile; typical" in calls[0]
    markdown = (folder / "report.md").read_text(encoding="utf-8")
    assert "![Character network](graph.png)" in markdown and "| scenes | 3 |" in markdown
    out = capsys.readouterr().out
    assert "  emotion: filled" in out and "  assessment: filled" in out


def test_no_llm_never_calls_generate(env):
    calls = []
    coverage.main(["report", "tt1", "--no-llm"], generate=fake_generate(calls))
    report = CoverageReport.model_validate_json((env / "reports" / "tt1" / "report.json").read_text(encoding="utf-8"))
    assert calls == [] and report.assessment is None
    assert report.skipped == {"arc": TOO_FEW, "assessment": coverage.NO_ASSESSMENT}


def test_file_report_without_cues_skips_characters_and_reception(env, capsys):
    draft = env / "My Draft!.txt"
    draft.write_text("FADE IN:\n\nINT. KITCHEN - NIGHT\n\nAnna cooks.\n\nEXT. STREET - DAY\n\nRain.\n",
                     encoding="utf-8")
    coverage.main(["report", "--file", str(draft), "--no-llm"])
    folder = env / "reports" / "file-my-draft"
    assert sorted(p.name for p in folder.iterdir()) == ["curves.png", "report.json", "report.md"]
    report = CoverageReport.model_validate_json((folder / "report.json").read_text(encoding="utf-8"))
    assert report.source == "file" and report.imdb_id is None and report.title == "My Draft!"
    assert set(report.skipped) == {"emotion", "arc", "characters", "reception", "assessment"}
    assert report.characters is None and report.reception is None
    assert report.reference_films and all(f.matched_on == "structure" for f in report.reference_films)
    assert coverage.FILE_CAVEAT in report.caveats and coverage.NO_CUES_CAVEAT in report.caveats
    assert report.skipped["characters"] == coverage.NO_CUES
    assert [c.feature for c in report.comparisons] == list(norms.STRUCTURE_FEATURES)
    assert f"  characters: skipped - {coverage.NO_CUES}" in capsys.readouterr().out


def test_file_report_with_cues_fills_characters_and_reception(env, capsys):
    draft = env / "cues.txt"
    draft.write_text("INT. KITCHEN - NIGHT\n\nAnna cooks.\n\nANNA\nHungry?\n\nBOB (O.S.)\nAlways.\n\n"
                     "EXT. STREET - DAY\n\nRain.\n\nANNA\nLet's go.\n", encoding="utf-8")
    coverage.main(["report", "--file", str(draft), "--no-llm"])
    folder = env / "reports" / "file-cues"
    assert sorted(p.name for p in folder.iterdir()) == ["curves.png", "graph.png", "report.json", "report.md"]
    report = CoverageReport.model_validate_json((folder / "report.json").read_text(encoding="utf-8"))
    assert set(report.skipped) == {"emotion", "arc", "assessment"}
    assert [c.name for c in report.characters.top] == ["ANNA", "BOB"]
    assert report.reception is not None and baseline.TRAINING_CAVEAT not in report.caveats
    assert coverage.FILE_CAVEAT in report.caveats and coverage.NO_CUES_CAVEAT not in report.caveats
    assert [c.feature for c in report.comparisons] == list(norms.STRUCTURE_FEATURES + norms.DIALOGUE_FEATURES)
    out = capsys.readouterr().out
    assert "  characters: filled" in out and "  reception: filled" in out


def test_missing_tags_store_and_model_are_skipped_with_commands(env, monkeypatch):
    monkeypatch.setattr(store, "STORE_DIR", env / "no-store")
    monkeypatch.setattr(baseline, "RECEPTION_DIR", env / "no-model")
    report, folder = coverage.run_report(imdb_id="tt2")
    assert report.skipped["emotion"].endswith("Run `python -m src.analysis.scene_tagger tt2 --all` "
                                              "(one Gemini call per scene), or add `--backend ollama` "
                                              "to tag locally.")
    assert report.skipped["reception"] == "no trained model. Run `python -m src.reception.baseline train`."
    assert report.skipped["reference_films"] == "no RAG store. Run `python -m src.rag.store build`."
    assert report.emotion is None and report.reception is None and report.reference_films == []


def test_film_without_speakers_drops_a_stale_graph(env):
    folder = env / "reports" / "tt3"
    folder.mkdir(parents=True)
    (folder / "graph.png").write_bytes(b"old")
    report, _ = coverage.run_report(imdb_id="tt3")
    assert report.skipped["characters"] == "no speaking characters were found."
    assert report.year is None and report.genres == []
    assert not (folder / "graph.png").exists()


def test_errors(env):
    with pytest.raises(ValueError, match="No film with imdb_id 'tt404'"):
        coverage.main(["report", "tt404", "--no-llm"])
    with pytest.raises(FileNotFoundError, match="No script file at"):
        coverage.main(["report", "--file", str(env / "missing.txt"), "--no-llm"])
    latin = env / "latin.txt"
    latin.write_bytes("INT. CAFÉ - DAY\n".encode("latin-1"))
    with pytest.raises(ValueError, match="is not UTF-8 text"):
        coverage.main(["report", "--file", str(latin), "--no-llm"])
    prose = env / "prose.txt"
    prose.write_text("Just a story with no scene headings.\n", encoding="utf-8")
    with pytest.raises(ValueError, match="has no sluglines"):
        coverage.main(["report", "--file", str(prose), "--no-llm"])
    with pytest.raises(SystemExit):
        coverage.main(["report", "tt1", "--file", str(prose)])
    with pytest.raises(SystemExit):
        coverage.main(["report"])


def test_missing_dataset_raises(env, monkeypatch):
    monkeypatch.setattr(coverage, "MOVIES_FILE", env / "missing.parquet")
    with pytest.raises(FileNotFoundError, match="src.data_prep.merge"):
        coverage.main(["report", "tt1", "--no-llm"])


def test_missing_norms_skip_only_the_comparison(env, monkeypatch, capsys):
    monkeypatch.setattr(norms, "NORMS_FILE", env / "no-norms.json")
    coverage.main(["report", "tt1", "--no-llm"])
    report = CoverageReport.model_validate_json((env / "reports" / "tt1" / "report.json").read_text(encoding="utf-8"))
    assert report.comparisons == []
    assert report.skipped == {"comparisons": "no reference values. Run `python -m src.report.norms build`.",
                              "arc": TOO_FEW,
                              "assessment": coverage.NO_ASSESSMENT}
    assert report.characters is not None and report.reception is not None and report.reference_films
    assert "  comparisons: skipped - no reference values." in capsys.readouterr().out


def test_report_json_without_comparisons_still_loads(env):
    report, folder = coverage.run_report(imdb_id="tt1")
    data = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    del data["comparisons"]
    assert CoverageReport.model_validate(data).comparisons == []


LONG = xml_script(*(xml_scene(f"INT. ROOM {i} - DAY", "ANNA") for i in range(25)))


def tag_long(folder, imdb_id, emotion):
    lines = [SceneAnalysis(scene_index=i, emotion=emotion, intensity=0.5, narrative_function="setup")
             for i in range(25)]
    (folder / f"{imdb_id}.jsonl").write_text("".join(a.model_dump_json() + "\n" for a in lines), encoding="utf-8")


@pytest.fixture
def arc_env(env, monkeypatch):
    """tt1 and tt2 become 25-scene films with full tags; norms are rebuilt so both add arcs."""
    from src.analysis import scene_tagger

    frame = pd.read_parquet(env / "movies.parquet")
    frame.loc[frame["imdb_id"].isin(["tt1", "tt2"]), "script"] = LONG
    frame.to_parquet(env / "movies.parquet")
    tag_long(env / "tags", "tt1", "joy")
    tag_long(env / "tags", "tt2", "sadness")
    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", env / "tags")
    (env / "reports" / "norms.json").write_text(json.dumps(norms.build_norms(frame, 7.3)), encoding="utf-8")
    return env


def test_tagged_dataset_film_gets_the_arc_table_and_small_norms_caveat(arc_env):
    calls = []
    report, folder = coverage.run_report(imdb_id="tt1", generate=fake_generate(calls))
    from src.analysis.arc import ARC_FEATURES

    assert [c.feature for c in report.arc_comparisons] == list(ARC_FEATURES)
    assert "arc" not in report.skipped
    assert ("The emotion-arc reference values come from only 2 highly rated films; they will change as more "
            "films are tagged.") in report.caveats
    by_name = {c.feature: c for c in report.arc_comparisons}
    assert by_name["valence_end"].value == 0.5 and by_name["setup_share"].value == 1.0
    markdown = (folder / "report.md").read_text(encoding="utf-8")
    assert "### Emotion arc compared with highly rated films" in markdown
    assert "| valence, last third | +0.50 |" in markdown and "| setup scenes | 100% |" in markdown
    assert "Emotion arc compared with highly rated films" in calls[0] and "valence, last third +0.50" in calls[0]


def test_arc_is_skipped_without_arc_norms(arc_env, monkeypatch):
    from src.analysis import scene_tagger

    monkeypatch.setattr(scene_tagger, "OUTPUT_DIR", arc_env / "no-tags")
    frame = pd.read_parquet(arc_env / "movies.parquet")
    (arc_env / "reports" / "norms.json").write_text(json.dumps(norms.build_norms(frame, 7.3)), encoding="utf-8")
    report, folder = coverage.run_report(imdb_id="tt1")
    assert report.arc_comparisons == []
    assert report.skipped["arc"] == ("no arc reference values. Run `python -m src.analysis.corpus tag` to tag "
                                     "highly rated films, then `python -m src.report.norms build`.")
    assert "Emotion arc compared with highly rated films" in (folder / "report.md").read_text(encoding="utf-8")


def test_arc_skip_reasons_for_files_and_untagged_films(env):
    report, _ = coverage.run_report(imdb_id="tt2")
    assert report.skipped["arc"] == "this film has no scene tags yet (see Emotion)."
    draft = env / "draft.txt"
    draft.write_text("INT. ROOM - DAY\nShe waits.\n", encoding="utf-8")
    report, folder = coverage.run_report(file=draft)
    assert report.skipped["arc"] == "this draft was not tagged (see Emotion)."
    assert report.skipped["emotion"] == coverage.UNTAGGED_DRAFT
    assert "Emotion arc" not in (folder / "report.md").read_text(encoding="utf-8")  # emotion is skipped too


def test_report_json_without_arc_comparisons_still_loads(env):
    report, folder = coverage.run_report(imdb_id="tt1")
    data = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    del data["arc_comparisons"]
    assert CoverageReport.model_validate(data).arc_comparisons == []


DRAFT = "".join(f"INT. ROOM {i} - DAY\n\nShe waits for the call number {i}.\n\n" for i in range(25))


def write_draft(folder):
    draft = folder / "draft.txt"
    draft.write_text(DRAFT, encoding="utf-8")
    return draft


def scene_tags(emotion="joy", stop_after=None, error=None):
    """A one-scene-per-request tagger; with `stop_after`, it raises `error` on the next call."""
    calls = []

    def tag(prompt):
        if stop_after is not None and len(calls) >= stop_after:
            raise error
        calls.append(prompt)
        return json.dumps({"emotion": emotion, "intensity": 0.6, "narrative_function": "setup"})
    return tag, calls


def batch_tags(prompt):
    indexes = [int(i) for i in re.findall(r"^SCENE (\d+)$", prompt, flags=re.MULTILINE)]
    return json.dumps({"scenes": [{"scene_index": i, "emotion": "fear", "intensity": 0.7,
                                   "narrative_function": "conflict"} for i in indexes]})


@pytest.fixture
def draft_env(arc_env):
    """arc_env plus a store whose tagged films (tt1 joy, tt2 sadness) have arc notes."""
    frame = pd.read_parquet(arc_env / "movies.parquet")
    documents, counts = film_documents(frame, 7.3)
    assert counts["arc"] == 2
    store.build_store(documents, arc_env / "chroma", HashEmbedding())
    return arc_env


def test_tagged_draft_gets_emotion_arc_and_arc_references(draft_env):
    tag, calls = scene_tags()
    shown = []
    report, folder = coverage.run_report(file=write_draft(draft_env), tag=tag, tagger="test-model (test)",
                                         show=shown.append)
    assert len(calls) == 25
    assert report.emotion is not None and report.emotion.tagged == report.emotion.total == 25
    assert "emotion" not in report.skipped and "arc" not in report.skipped
    assert [c.feature for c in report.arc_comparisons]
    assert "Scene emotions were tagged by test-model (test)." in report.caveats
    assert "arc" in [f.matched_on for f in report.reference_films]
    assert (folder / "tags.jsonl").read_text(encoding="utf-8").count("\n") == 25
    assert sorted(p.name for p in (draft_env / "tags").iterdir()) == ["tt1.jsonl", "tt2.jsonl"]
    assert shown[0] == "Tagging 25 scenes with test-model (test)" and "  10/25 scenes" in shown
    assert "### Emotion arc compared with highly rated films" in (folder / "report.md").read_text(encoding="utf-8")


def test_tagging_replaces_earlier_draft_tags(draft_env):
    draft = write_draft(draft_env)
    coverage.run_report(file=draft, tag=scene_tags("joy")[0], show=lambda line: None)
    report, folder = coverage.run_report(file=draft, tag=scene_tags("fear")[0], show=lambda line: None)
    assert (folder / "tags.jsonl").read_text(encoding="utf-8").count('"fear"') == 25
    assert "Scene emotions were tagged by an unnamed tagger." in report.caveats
    untagged, _ = coverage.run_report(file=draft)
    assert untagged.emotion is None and (folder / "tags.jsonl").exists()  # left on disk, not read


def test_gemini_stop_after_some_scenes_reports_the_tagged_part(draft_env):
    from src.analysis.scene_tagger import GeminiStopped

    tag, _ = scene_tags(stop_after=22, error=GeminiStopped("Daily quota used up."))
    report, _ = coverage.run_report(file=write_draft(draft_env), tag=tag, tagger="g (gemini)", show=lambda line: None)
    assert report.emotion.tagged == 22
    assert ("Scene tagging stopped early (Daily quota used up.); the report uses the 22 scenes tagged before it "
            "stopped.") in report.caveats
    assert "Emotion covers only 22 of 25 scenes; untagged scenes are left out." in report.caveats
    assert report.skipped["arc"] == ("an arc needs at least 20 tagged scenes spread over the film (the first in "
                                     "the first 10% of scenes, the last in the final 10%).")


def test_ollama_down_before_any_scene_skips_emotion_and_arc(draft_env):
    tag, _ = scene_tags(stop_after=0, error=RuntimeError("Ollama isn't running."))
    report, _ = coverage.run_report(file=write_draft(draft_env), tag=tag, tagger="o (ollama)", show=lambda line: None)
    assert report.skipped["emotion"] == "scene tagging stopped before any scene was tagged: Ollama isn't running."
    assert report.skipped["arc"] == "scene tagging stopped before any scene was tagged: Ollama isn't running."
    assert all(f.matched_on == "structure" for f in report.reference_films)


def test_unusable_answers_skip_emotion(draft_env):
    report, _ = coverage.run_report(file=write_draft(draft_env), tag=lambda prompt: "not json",
                                    show=lambda line: None)
    assert report.skipped["emotion"] == "the tagger gave no usable answer for any scene."


def test_tag_is_for_drafts_only(env):
    with pytest.raises(ValueError, match="Only a draft"):
        coverage.run_report(imdb_id="tt1", tag=lambda prompt: "")


def test_cli_gemini_tagger_prints_the_notice_and_batches(draft_env, capsys):
    calls = []

    def tag(prompt):
        calls.append(prompt)
        return batch_tags(prompt)

    coverage.main(["report", "--file", str(write_draft(draft_env)), "--no-llm", "--tagger", "gemini"],
                  tag_generate=tag)
    out = capsys.readouterr().out
    assert out.startswith("Note: --tagger gemini sends the draft's scene text to Google Gemini (gemini-3.6-flash).")
    assert len(calls) == 2  # 25 scenes, 15 per request
    report = CoverageReport.model_validate_json(
        (draft_env / "reports" / "file-draft" / "report.json").read_text(encoding="utf-8"))
    assert report.emotion.tagged == 25 and "Scene emotions were tagged by gemini-3.6-flash (gemini)." in report.caveats
    assert "  emotion: filled" in out


def test_cli_ollama_tagger_sends_one_scene_per_request(draft_env, capsys):
    tag, calls = scene_tags()
    coverage.main(["report", "--file", str(write_draft(draft_env)), "--no-llm", "--tagger", "ollama"],
                  tag_generate=tag)
    assert len(calls) == 25 and "Google" not in capsys.readouterr().out


def test_cli_default_runs_no_tagger(draft_env):
    tag, calls = scene_tags()
    coverage.main(["report", "--file", str(write_draft(draft_env)), "--no-llm"], tag_generate=tag)
    assert calls == []


def test_cli_tagger_with_a_dataset_film_is_a_parser_error(env, capsys):
    with pytest.raises(SystemExit):
        coverage.main(["report", "tt1", "--no-llm", "--tagger", "gemini"], tag_generate=lambda prompt: "")
    assert "--tagger works with --file drafts only" in capsys.readouterr().err


def test_backend_timeout_after_some_scenes_still_reports(draft_env):
    tag, _ = scene_tags(stop_after=24, error=TimeoutError("timed out"))
    report, folder = coverage.run_report(file=write_draft(draft_env), tag=tag, show=lambda line: None)
    assert report.emotion.tagged == 24
    assert ("Scene tagging stopped early (TimeoutError: timed out); the report uses the 24 scenes tagged before "
            "it stopped.") in report.caveats
    assert (folder / "report.json").exists()


def test_empty_backend_answer_before_any_scene_skips_emotion_and_arc(draft_env):
    tag, _ = scene_tags(stop_after=0, error=ValueError("Ollama's answer has no text response."))
    report, _ = coverage.run_report(file=write_draft(draft_env), tag=tag, show=lambda line: None)
    reason = "scene tagging stopped before any scene was tagged: ValueError: Ollama's answer has no text response."
    assert report.skipped["emotion"] == reason and report.skipped["arc"] == reason


def test_gemini_api_error_stops_tagging_with_a_report(draft_env):
    from google.genai import errors

    tag, _ = scene_tags(stop_after=3, error=errors.ClientError(403, {"error": {"message": "denied"}}))
    report, _ = coverage.run_report(file=write_draft(draft_env), tag=tag, show=lambda line: None)
    assert report.emotion.tagged == 3 and any("ClientError: 403" in c for c in report.caveats)


def test_errors_outside_the_backend_list_still_abort(draft_env):
    tag, _ = scene_tags(stop_after=2, error=KeyError("bug"))
    with pytest.raises(KeyError):
        coverage.run_report(file=write_draft(draft_env), tag=tag, show=lambda line: None)


def test_progress_lines_are_flushed_by_default():
    import inspect

    show = inspect.signature(coverage.run_report).parameters["show"].default
    assert show.func is print and show.keywords == {"flush": True}


def test_progress_follows_draft_tagging(draft_env):
    seen = []
    coverage.run_report(file=write_draft(draft_env), tag=scene_tags()[0], show=lambda line: None,
                        progress=lambda sent, total, done: seen.append((sent, total, done)))
    assert seen[0] == (0, 25, False) and seen[-2] == (25, 25, False) and seen[-1] == (25, 25, True)
    assert len(seen) == 27 and [call for call in seen if call[2]] == [(25, 25, True)]
    untagged = []
    coverage.run_report(file=write_draft(draft_env), progress=lambda *call: untagged.append(call))
    assert untagged == []


def test_progress_reports_done_after_an_early_stop(draft_env):
    from src.analysis.scene_tagger import GeminiStopped

    seen = []
    tag, _ = scene_tags(stop_after=22, error=GeminiStopped("Daily quota used up."))
    coverage.run_report(file=write_draft(draft_env), tag=tag, show=lambda line: None,
                        progress=lambda *call: seen.append(call))
    assert seen[-1] == (22, 25, True) and seen[-2] == (22, 25, False)


def test_untagged_draft_skip_text_fits_cli_and_ui():
    assert "Choose a scene tagger: Ollama (local) or Gemini" in coverage.UNTAGGED_DRAFT
    assert "`--tagger ollama`" in coverage.UNTAGGED_DRAFT


def test_make_tagger_labels_and_batches():
    fake = lambda prompt: ""
    assert coverage.make_tagger("gemini", fake) == (fake, "gemini-3.6-flash (gemini)", 15)
    assert coverage.make_tagger("ollama", fake) == (fake, "llama3.1:8b (ollama, local)", 1)


def test_assessment_skip_text_fits_cli_and_ui():
    assert "Write an assessment with the local model" in coverage.NO_ASSESSMENT
    assert "`--no-llm`" in coverage.NO_ASSESSMENT
