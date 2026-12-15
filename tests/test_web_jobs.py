import threading
from pathlib import Path

import pytest

from src.web import jobs as jobs_module
from src.web.jobs import UNEXPECTED, JobBusy, JobManager, run_coverage

OUT = Path("unused")


def test_done_job_records_report_id():
    seen = []

    def runner(imdb_id, file, use_llm, tagger, snapshot_dir, progress):
        seen.append((imdb_id, file, use_llm, tagger, snapshot_dir))
        return "tt1"

    jobs = JobManager(runner)
    assert jobs.start("a", "tt1", None, True, OUT).status == "running"
    jobs.wait("a", 5)
    job = jobs.get("a")
    assert (job.status, job.report_id, job.error) == ("done", "tt1", None)
    assert seen == [("tt1", None, True, "none", OUT)] and not jobs.busy()
    assert (job.tagged, job.total, job.tagging_done) == (None, None, False)


@pytest.mark.parametrize("error", [ValueError("No film with imdb_id 'tt9'."),
                                   RuntimeError("Ollama isn't running at x.")])
def test_expected_error_message_is_kept(error):
    def runner(*args):
        raise error

    jobs = JobManager(runner)
    jobs.start("a", "tt9", None, False, OUT)
    jobs.wait("a", 5)
    assert (jobs.get("a").status, jobs.get("a").error) == ("failed", str(error))


def test_unexpected_error_is_generic_and_logged(caplog):
    def runner(*args):
        raise KeyError("secret detail")

    jobs = JobManager(runner)
    jobs.start("a", "tt1", None, False, OUT)
    jobs.wait("a", 5)
    assert jobs.get("a").error == UNEXPECTED
    assert "Report job a failed" in caplog.text


def test_one_job_at_a_time():
    release = threading.Event()

    def runner(*args):
        release.wait(5)
        return "tt1"

    jobs = JobManager(runner)
    jobs.start("a", "tt1", None, False, OUT)
    assert jobs.busy()
    with pytest.raises(JobBusy):
        jobs.start("b", "tt2", None, False, OUT)
    release.set()
    jobs.wait("a", 5)
    jobs.start("b", "tt2", None, False, OUT)
    jobs.wait("b", 5)
    assert jobs.get("b").status == "done" and jobs.get("missing") is None


def test_run_coverage_copies_the_report_folder(tmp_path, monkeypatch):
    shared = tmp_path / "reports" / "tt1"
    shared.mkdir(parents=True)
    (shared / "report.json").write_text("first", encoding="utf-8")
    (shared / "curves.png").write_bytes(b"png")
    seen = {}

    class Report:
        report_id = "tt1"

    def fake_run_report(imdb_id, file, generate, **options):
        seen["generate"] = generate
        seen.update(options)
        return Report(), shared

    monkeypatch.setattr(jobs_module, "run_report", fake_run_report)
    snapshot = tmp_path / "web_jobs" / "a" / "report"
    progress = lambda sent, total, done: None
    assert run_coverage("tt1", None, False, "none", snapshot, progress) == "tt1" and seen["generate"] is None
    assert seen["tag"] is None and seen["tagger"] is None and seen["progress"] is progress
    (shared / "report.json").write_text("second run", encoding="utf-8")  # a later job of the same film
    assert (snapshot / "report.json").read_text(encoding="utf-8") == "first"
    assert (snapshot / "curves.png").read_bytes() == b"png"


def test_progress_is_visible_while_running_and_after():
    halfway, release = threading.Event(), threading.Event()

    def runner(imdb_id, file, use_llm, tagger, snapshot_dir, progress):
        progress(0, 4, False)
        progress(2, 4, False)
        halfway.set()
        release.wait(5)
        progress(2, 4, True)  # stopped early after 2 scenes
        return "file-draft"

    jobs = JobManager(runner)
    jobs.start("a", None, Path("draft.txt"), False, OUT, tagger="ollama")
    assert halfway.wait(5)
    job = jobs.get("a")
    assert (job.status, job.tagged, job.total, job.tagging_done) == ("running", 2, 4, False)
    release.set()
    jobs.wait("a", 5)
    job = jobs.get("a")
    assert (job.status, job.tagged, job.total, job.tagging_done) == ("done", 2, 4, True)


def test_run_coverage_builds_the_chosen_tagger(tmp_path, monkeypatch):
    shared = tmp_path / "reports" / "file-draft"
    shared.mkdir(parents=True)
    seen = {}

    class Report:
        report_id = "file-draft"

    def fake_run_report(imdb_id, file, generate, **options):
        seen.update(options)
        return Report(), shared

    fake_generate = lambda prompt: ""
    monkeypatch.setattr(jobs_module, "run_report", fake_run_report)
    monkeypatch.setattr(jobs_module, "make_tagger", lambda name: (fake_generate, f"label {name}", 15))
    run_coverage(None, Path("draft.txt"), False, "gemini", tmp_path / "snap", lambda sent, total, done: None)
    assert (seen["tag"], seen["tagger"], seen["batch_size"]) == (fake_generate, "label gemini", 15)


def test_missing_gemini_key_fails_the_job_with_its_message(monkeypatch):
    def no_key(name):
        raise RuntimeError("GEMINI_API_KEY is not set.")

    monkeypatch.setattr(jobs_module, "make_tagger", no_key)
    jobs = JobManager()
    jobs.start("a", None, Path("draft.txt"), False, OUT, tagger="gemini")
    jobs.wait("a", 5)
    assert (jobs.get("a").status, jobs.get("a").error) == ("failed", "GEMINI_API_KEY is not set.")
