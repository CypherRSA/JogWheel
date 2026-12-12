"""Tiny background-job runner so long tasks (analysis, copying, updating) don't freeze the UI."""
import threading
import uuid

_JOBS = {}


class Job:
    def __init__(self):
        self.id = uuid.uuid4().hex[:10]
        self.status = "running"  # running | done | error
        self.done = 0
        self.total = 0
        self.message = ""
        self.result = None
        self.error = None

    def update(self, done, total, message=""):
        self.done, self.total, self.message = done, total, message

    def to_dict(self):
        return {"id": self.id, "status": self.status, "done": self.done, "total": self.total,
                "message": self.message, "result": self.result, "error": self.error}


def start(fn, *args):
    job = Job()
    _JOBS[job.id] = job

    def run():
        try:
            job.result = fn(job, *args)
            job.status = "done"
        except Exception as e:  # shown to the user, so keep it readable
            job.error = str(e) or e.__class__.__name__
            job.status = "error"

    threading.Thread(target=run, daemon=True).start()
    return job


def get(job_id):
    return _JOBS.get(job_id)
