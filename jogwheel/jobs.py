"""Tiny background-job runner so long tasks (analysis, copying, updating) don't freeze the UI."""
import threading
import time
import uuid

_JOBS = {}
_LOCK = threading.Lock()
JOB_RETENTION_SECONDS = 600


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
        self.done, self.total, self.message = done, total, message

    def cancel(self):
        self.cancel_requested = True

    def check(self):
        """Call between units of work; stops the job if Cancel was pressed."""
        if self.cancel_requested:
            raise Cancelled()

    def to_dict(self):
        return {"id": self.id, "status": self.status, "done": self.done, "total": self.total,
                "message": self.message, "result": self.result, "error": self.error}

    def to_status(self):
        """to_dict() plus what the progress screen needs."""
        d = self.to_dict()
        d.update(kind=self.kind, detail=dict(self.detail), cancel_requested=self.cancel_requested,
                 elapsed=round((self.ended or time.time()) - self.started, 1))
        return d


def _prune_expired(now):
    expired = [
        job_id for job_id, job in _JOBS.items()
        if job.finished_at is not None
        and now - job.finished_at >= JOB_RETENTION_SECONDS
    ]
    for job_id in expired:
        del _JOBS[job_id]


def start(fn, *args, kind=""):
    job = Job()
    job.kind = kind

    with _LOCK:
        _prune_expired(time.monotonic())
        _JOBS[job.id] = job

    def run():
        try:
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

    threading.Thread(target=run, daemon=True).start()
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
