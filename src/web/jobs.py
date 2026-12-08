"""In-memory background jobs for the demo UI: one report at a time (Feature 8)."""
import logging
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.report.assessment import make_ollama_generate
from src.report.coverage import run_report

log = logging.getLogger(__name__)
UNEXPECTED = "Unexpected error; see the server log."

# (imdb_id, file, use_llm, snapshot_dir) -> report_id; the test seam
Runner = Callable[[str | None, Path | None, bool, Path], str]


def run_coverage(imdb_id: str | None, file: Path | None, use_llm: bool, snapshot_dir: Path) -> str:
    """Run the report, then copy its folder for this job: a later run of the same film
    rewrites the shared report folder, but never this job's copy."""
    report, folder = run_report(imdb_id=imdb_id, file=file, generate=make_ollama_generate() if use_llm else None)
    shutil.copytree(folder, snapshot_dir, dirs_exist_ok=True)
    return report.report_id


@dataclass
class Job:
    job_id: str
    status: Literal["running", "done", "failed"] = "running"
    report_id: str | None = None
    error: str | None = None


class JobBusy(RuntimeError):
    """Another report is still running."""


class JobManager:
    def __init__(self, runner: Runner = run_coverage) -> None:
        self._runner = runner
        self._jobs: dict[str, Job] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def busy(self) -> bool:
        with self._lock:
            return any(job.status == "running" for job in self._jobs.values())

    def start(self, job_id: str, imdb_id: str | None, file: Path | None, use_llm: bool,
              snapshot_dir: Path) -> Job:
        with self._lock:
            if any(job.status == "running" for job in self._jobs.values()):
                raise JobBusy("A report is already running; wait for it to finish.")
            job = Job(job_id)
            self._jobs[job_id] = job
            thread = threading.Thread(target=self._run, args=(job, imdb_id, file, use_llm, snapshot_dir),
                                      daemon=True)
            self._threads[job_id] = thread
        thread.start()
        return Job(job_id)  # a snapshot; the worker updates its own copy

    def _run(self, job: Job, imdb_id: str | None, file: Path | None, use_llm: bool, snapshot_dir: Path) -> None:
        try:
            report_id = self._runner(imdb_id, file, use_llm, snapshot_dir)
        except (ValueError, FileNotFoundError, RuntimeError) as error:
            self._finish(job, "failed", error=str(error))
        except Exception:
            log.exception("Report job %s failed", job.job_id)
            self._finish(job, "failed", error=UNEXPECTED)
        else:
            self._finish(job, "done", report_id=report_id)

    def _finish(self, job: Job, status: Literal["done", "failed"], report_id: str | None = None,
                error: str | None = None) -> None:
        with self._lock:
            job.status, job.report_id, job.error = status, report_id, error

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return Job(job.job_id, job.status, job.report_id, job.error) if job else None

    def wait(self, job_id: str, timeout: float) -> None:
        """Block until the job's thread ends (tests and shutdown)."""
        thread = self._threads.get(job_id)
        if thread:
            thread.join(timeout)
