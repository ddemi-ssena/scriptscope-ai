import threading

import pytest
from fastapi.testclient import TestClient

from src.web.app import create_app
from src.web.jobs import JobManager
from tests.test_web_uploads import text_pdf


class FakeRunner:
    def __init__(self, release: threading.Event | None = None):
        self.calls = []
        self.taggers = []
        self.release = release

    def __call__(self, imdb_id, file, use_llm, tagger, snapshot_dir, progress):
        self.calls.append((imdb_id, file, use_llm, file.read_text(encoding="utf-8") if file else None))
        self.taggers.append(tagger)
        if tagger != "none":
            progress(0, 3, False)
            progress(3, 3, True)
        if self.release:
            self.release.wait(5)
        if imdb_id == "tt404":
            raise ValueError("No film with imdb_id 'tt404'.")
        report_id = imdb_id or "file-draft"
        snapshot_dir.mkdir(parents=True)
        (snapshot_dir / "report.json").write_text(f'{{"report_id": "{report_id}", "run": {len(self.calls)}}}',
                                                  encoding="utf-8")
        (snapshot_dir / "curves.png").write_bytes(b"\x89PNG fake")
        return report_id


@pytest.fixture
def setup(tmp_path):
    runner = FakeRunner()
    jobs = JobManager(runner)
    client = TestClient(create_app(jobs, tmp_path / "web_jobs"))
    return client, jobs, runner, tmp_path


def finish(client, jobs, job_id):
    jobs.wait(job_id, 5)
    return client.get(f"/api/jobs/{job_id}").json()


def test_dataset_job_runs_to_done(setup):
    client, jobs, runner, _ = setup
    response = client.post("/api/jobs", data={"imdb_id": " tt1 ", "use_llm": "true"})
    assert response.status_code == 202 and response.json()["status"] == "running"
    job = finish(client, jobs, response.json()["job_id"])
    assert job == {"job_id": response.json()["job_id"], "status": "done", "report_id": "tt1", "error": None,
                   "tagged": None, "total": None, "tagging_done": False}
    assert runner.calls == [("tt1", None, True, None)]


def test_txt_and_pdf_uploads_are_saved_as_text(setup):
    client, jobs, runner, tmp_path = setup
    response = client.post("/api/jobs", files={"file": ("../My Draft!.txt", b"INT. A - DAY\nHi.\n", "text/plain")})
    job_id = response.json()["job_id"]
    finish(client, jobs, job_id)
    imdb_id, path, use_llm, text = runner.calls[0]
    assert imdb_id is None and use_llm is False and text == "INT. A - DAY\nHi.\n"
    assert path == tmp_path / "web_jobs" / job_id / "upload" / "My Draft_.txt"
    response = client.post("/api/jobs", files={"file": ("draft.pdf", text_pdf("INT. B - NIGHT"), "application/pdf")})
    finish(client, jobs, response.json()["job_id"])
    assert "INT. B - NIGHT" in runner.calls[1][3]


def test_failed_job_reports_its_message(setup):
    client, jobs, _, _ = setup
    job_id = client.post("/api/jobs", data={"imdb_id": "tt404"}).json()["job_id"]
    job = finish(client, jobs, job_id)
    assert job["status"] == "failed" and job["error"] == "No film with imdb_id 'tt404'."


@pytest.mark.parametrize("data, files, message", [
    ({}, None, "not both"),
    ({"imdb_id": "tt1"}, {"file": ("a.txt", b"x", "text/plain")}, "not both"),
    ({"imdb_id": "8MM"}, None, "looks like tt0134273"),
    ({}, {"file": ("a.docx", b"x", "application/octet-stream")}, ".txt or .pdf"),
    ({}, {"file": ("a.txt", "café".encode("latin-1"), "text/plain")}, "not UTF-8"),
    ({}, {"file": ("a.pdf", b"%PDF-1.4 broken", "application/pdf")}, "could not be read"),
    ({}, {"file": ("a.txt", b"x" * (5 * 1024 * 1024 + 1), "text/plain")}, "larger than 5 MB"),
])
def test_bad_requests(setup, data, files, message):
    client, _, runner, tmp_path = setup
    response = client.post("/api/jobs", data=data, files=files)
    assert response.status_code == 400 and message in response.json()["detail"]
    assert runner.calls == [] and not (tmp_path / "web_jobs").exists()


def test_empty_file_field_counts_as_no_file(setup):
    client, jobs, _, _ = setup
    response = client.post("/api/jobs", data={"imdb_id": "tt1"}, files={"file": ("", b"", "application/octet-stream")})
    assert response.status_code == 202
    finish(client, jobs, response.json()["job_id"])


def test_one_job_at_a_time(tmp_path):
    release = threading.Event()
    jobs = JobManager(FakeRunner(release))
    client = TestClient(create_app(jobs, tmp_path / "web_jobs"))
    first = client.post("/api/jobs", data={"imdb_id": "tt1"}).json()["job_id"]
    response = client.post("/api/jobs", files={"file": ("a.txt", b"INT. A\n", "text/plain")})
    assert response.status_code == 409 and "already running" in response.json()["detail"]
    assert not (tmp_path / "web_jobs").exists()  # the refused upload was never saved
    release.set()
    jobs.wait(first, 5)


def test_each_job_serves_its_own_report_and_charts(setup):
    client, jobs, *_ = setup
    first = client.post("/api/jobs", data={"imdb_id": "tt1"}).json()["job_id"]
    finish(client, jobs, first)
    second = client.post("/api/jobs", data={"imdb_id": "tt1"}).json()["job_id"]
    finish(client, jobs, second)
    assert client.get(f"/api/jobs/{first}/report").json() == {"report_id": "tt1", "run": 1}
    assert client.get(f"/api/jobs/{second}/report").json() == {"report_id": "tt1", "run": 2}
    chart = client.get(f"/api/jobs/{first}/charts/curves.png")
    assert chart.status_code == 200 and chart.headers["content-type"] == "image/png"
    for url in ["/api/jobs/nope", "/api/jobs/nope/report", f"/api/jobs/{first}/charts/graph.png",
                f"/api/jobs/{first}/charts/report.json", f"/api/jobs/{first}/charts/..%2Freport.json",
                "/api/jobs/..%2F..%2Fsecret/report", f"/api/jobs/{first}/../x"]:
        assert client.get(url).status_code == 404, url


def test_unfinished_or_failed_job_has_no_report(tmp_path):
    release = threading.Event()
    jobs = JobManager(FakeRunner(release))
    client = TestClient(create_app(jobs, tmp_path / "web_jobs"))
    job_id = client.post("/api/jobs", data={"imdb_id": "tt404"}).json()["job_id"]
    assert client.get(f"/api/jobs/{job_id}/report").status_code == 404  # still running
    release.set()
    jobs.wait(job_id, 5)
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "failed"
    assert client.get(f"/api/jobs/{job_id}/report").status_code == 404


def test_page_and_static_files(setup):
    client, *_ = setup
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert '<main id="app" v-cloak>' in page.text and "v-html" not in page.text
    assert "vue v3.5.47" in client.get("/static/vue.global.prod.js").text[:400]
    assert client.get("/static/app.js").status_code == 200


DRAFT_FILE = {"file": ("draft.txt", b"INT. A - DAY\nHi.\n", "text/plain")}


def test_tagger_defaults_to_none(setup):
    client, jobs, runner, _ = setup
    finish(client, jobs, client.post("/api/jobs", files=DRAFT_FILE).json()["job_id"])
    assert runner.taggers == ["none"]


def test_gemini_tagger_reaches_the_runner_and_reports_progress(setup):
    client, jobs, runner, _ = setup
    response = client.post("/api/jobs", files=DRAFT_FILE, data={"tagger": "gemini"})
    job = finish(client, jobs, response.json()["job_id"])
    assert runner.taggers == ["gemini"] and (job["tagged"], job["total"], job["tagging_done"]) == (3, 3, True)


def test_unknown_tagger_is_rejected(setup):
    client, _, runner, _ = setup
    response = client.post("/api/jobs", files=DRAFT_FILE, data={"tagger": "claude"})
    assert response.status_code == 400 and response.json()["detail"] == "tagger must be none, ollama or gemini."
    assert runner.calls == []


def test_tagger_with_a_dataset_film_is_rejected(setup):
    client, _, runner, _ = setup
    response = client.post("/api/jobs", data={"imdb_id": "tt1", "tagger": "ollama"})
    assert response.status_code == 400 and "dataset films use their saved tags" in response.json()["detail"]
    assert runner.calls == []
