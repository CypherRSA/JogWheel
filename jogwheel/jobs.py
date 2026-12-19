"""Tiny background-job runner so long tasks (analysis, copying, updating) don't freeze the UI."""
import threading
import time
import uuid

from . import config

_JOBS = {}
_LOCK = threading.Lock()
_DL_COND = threading.Condition(_LOCK)
_ACTIVE_DOWNLOADS = 0
JOB_RETENTION_SECONDS = 600
MAX_FINISHED_JOBS = 100


def max_concurrent_downloads():
    try:
        val = int(config.load().get("max_concurrent_downloads", 3))
    except (TypeError, ValueError):
        val = 3
    return max(1, min(8, val))


class Cancelled(Exception):
    """Raised inside a job when the user pressed Cancel."""


class Job:
    def __init__(self):
        self.id = uuid.uuid4().hex[:10]
        self.status = "running"  # running | done | error | cancelled
        self.done = 0
        self.total = 0
        self.message = ""
        self.result = None
        self.error = None
        self.finished_at = None
        self.kind = ""
        self.detail = {}  # stage-specific extras for the UI (current file, ETA, ...)
        self.cancel_requested = False
        self.started = time.time()
        self.ended = None

    def update(self, done, total, message=""):
        with _LOCK:
            self.done, self.total, self.message = done, total, message

    def cancel(self):
        with _DL_COND:
            self.cancel_requested = True
            _DL_COND.notify_all()

    def check(self):
        """Call between units of work; stops the job if Cancel was pressed."""
        with _LOCK:
            cancelled = self.cancel_requested
        if cancelled:
            raise Cancelled()

    def to_dict(self):
        with _LOCK:
            return {"id": self.id, "status": self.status, "done": self.done, "total": self.total,
                    "message": self.message, "result": self.result, "error": self.error}

    def to_status(self):
        """to_dict() plus what the progress screen needs."""
        with _LOCK:
            return {"id": self.id, "status": self.status, "done": self.done, "total": self.total,
                    "message": self.message, "result": self.result, "error": self.error,
                    "kind": self.kind, "detail": dict(self.detail),
                    "cancel_requested": self.cancel_requested,
                    "elapsed": round((self.ended or time.time()) - self.started, 1)}


def _prune_expired(now):
    expired = [
        job_id for job_id, job in _JOBS.items()
        if job.finished_at is not None
        and now - job.finished_at >= JOB_RETENTION_SECONDS
    ]
    for job_id in expired:
        del _JOBS[job_id]

    finished = sorted(
        ((job.finished_at, job_id) for job_id, job in _JOBS.items() if job.finished_at is not None),
    )
    overflow = len(finished) - MAX_FINISHED_JOBS
    if overflow > 0:
        for _, job_id in finished[:overflow]:
            del _JOBS[job_id]


def start(fn, *args, kind=""):
    job = Job()
    job.kind = kind

    with _LOCK:
        _prune_expired(time.monotonic())
        _JOBS[job.id] = job

    def run():
        global _ACTIVE_DOWNLOADS
        acquired_dl = False
        try:
            if kind == "download":
                limit = max_concurrent_downloads()
                with _DL_COND:
                    if _ACTIVE_DOWNLOADS >= limit:
                        job.done, job.total, job.message = 0, 100, "Queued"
                    while _ACTIVE_DOWNLOADS >= max_concurrent_downloads():
                        if job.cancel_requested:
                            raise Cancelled()
                        _DL_COND.wait(timeout=0.5)
                    if job.cancel_requested:
                        raise Cancelled()
                    _ACTIVE_DOWNLOADS += 1
                    acquired_dl = True
            result = fn(job, *args)
            with _LOCK:
                job.result = result
                job.status = "done"
                job.finished_at = time.monotonic()
                job.ended = time.time()
        except Cancelled:
            with _LOCK:
                job.status = "cancelled"
                job.finished_at = time.monotonic()
                job.ended = time.time()
        except Exception as e:  # shown to the user, so keep it readable
            with _LOCK:
                job.error = str(e) or e.__class__.__name__
                job.status = "error"
                job.finished_at = time.monotonic()
                job.ended = time.time()
        finally:
            if acquired_dl:
                with _DL_COND:
                    _ACTIVE_DOWNLOADS = max(0, _ACTIVE_DOWNLOADS - 1)
                    _DL_COND.notify_all()

    threading.Thread(target=run, daemon=True, name=f"jw-job-{kind or 'task'}-{job.id}").start()
    return job


def get(job_id):
    with _LOCK:
        _prune_expired(time.monotonic())
        return _JOBS.get(job_id)


def running(kind=None):
    """Jobs still going, optionally only of one kind."""
    with _LOCK:
        return [j for j in _JOBS.values()
                if j.status == "running" and (kind is None or j.kind == kind)]
