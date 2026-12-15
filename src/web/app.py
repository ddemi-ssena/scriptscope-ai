"""Local demo UI for the Script Doctor report: a small FastAPI app and one Vue page (Feature 8).

Listens on 127.0.0.1 only. Reports run one at a time as background jobs the
page polls, because the local model can take minutes.

Usage: python -m src.web.app
"""
import dataclasses
import logging
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.report.coverage import TAGGERS
from src.report.render import CURVES_PNG, GRAPH_PNG
from src.web.jobs import JobBusy, JobManager
from src.web.uploads import MAX_UPLOAD_BYTES, UploadError, safe_stem, upload_text

HOST = "127.0.0.1"
PORT = 8000
STATIC_DIR = Path(__file__).parent / "static"
JOBS_DIR = Path("data/processed/web_jobs")  # <job_id>/upload/ and <job_id>/report/
IMDB_ID = re.compile(r"tt\d+")
CHARTS = {CURVES_PNG, GRAPH_PNG}


def create_app(jobs: JobManager | None = None, jobs_dir: Path = JOBS_DIR) -> FastAPI:
    jobs = jobs or JobManager()
    app = FastAPI(title="ScriptScope demo", docs_url=None, redoc_url=None)

    def snapshot(job_id: str) -> Path:
        """This job's own report copy; only ids of finished jobs reach the filesystem."""
        job = jobs.get(job_id)
        if job is None or job.status != "done":
            raise HTTPException(404, "No report for this job.")
        return jobs_dir / job_id / "report"

    @app.post("/api/jobs", status_code=202)
    async def start_job(imdb_id: str | None = Form(None), file: UploadFile | None = File(None),
                        use_llm: bool = Form(False), tagger: str = Form("none")) -> dict:
        imdb_id = (imdb_id or "").strip() or None
        if tagger not in TAGGERS:
            raise HTTPException(400, "tagger must be none, ollama or gemini.")
        if file is not None and not file.filename:
            file = None  # an empty file field
        if (imdb_id is None) == (file is None):
            raise HTTPException(400, "Give either a dataset imdb_id or a script file, not both.")
        if jobs.busy():
            raise HTTPException(409, "A report is already running; wait for it to finish.")
        job_id = uuid.uuid4().hex
        path = None
        if imdb_id is not None:
            if not IMDB_ID.fullmatch(imdb_id):
                raise HTTPException(400, "An imdb_id looks like tt0134273.")
            if tagger != "none":
                raise HTTPException(400, "Scene tagging is for uploaded scripts; dataset films use their saved tags.")
        else:
            data = await file.read(MAX_UPLOAD_BYTES + 1)
            try:
                text = upload_text(file.filename, data)
            except UploadError as error:
                raise HTTPException(400, str(error)) from error
            path = jobs_dir / job_id / "upload" / f"{safe_stem(file.filename)}.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        try:
            job = jobs.start(job_id, imdb_id, path, use_llm, jobs_dir / job_id / "report", tagger=tagger)
        except JobBusy as error:
            raise HTTPException(409, str(error)) from error
        return dataclasses.asdict(job)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "No such job.")
        return dataclasses.asdict(job)

    @app.get("/api/jobs/{job_id}/report")
    def get_report(job_id: str) -> FileResponse:
        path = snapshot(job_id) / "report.json"
        if not path.is_file():
            raise HTTPException(404, "No report for this job.")
        return FileResponse(path, media_type="application/json")

    @app.get("/api/jobs/{job_id}/charts/{name}")
    def get_chart(job_id: str, name: str) -> FileResponse:
        path = snapshot(job_id) / name
        if name not in CHARTS or not path.is_file():
            raise HTTPException(404, "No such chart.")
        return FileResponse(path, media_type="image/png")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    print(f"ScriptScope demo on http://{HOST}:{PORT} (local only; Ctrl+C to stop)")
    uvicorn.run(create_app(), host=HOST, port=PORT)


if __name__ == "__main__":
    main()
