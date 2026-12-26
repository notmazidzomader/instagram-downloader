"""Downloads: what was asked for, how far it got, and the queue that runs them."""

import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from PySide6.QtCore import (QObject, QProcess, QProcessEnvironment, QTimer,
                            Signal)

from . import session
from .sheet import Saved, SheetModel
from .targets import Target
from .worker import FATAL, SECTION_ORDER

# How to start this app again: the .exe itself, or Python with app.py.
FROZEN = getattr(sys, "frozen", False)
APP = [] if FROZEN else [
    "-X", "utf8", str(Path(__file__).resolve().parent.parent / "app.py")]


def start_worker(process, task="download"):
    """Run part of the app in the background, without a window."""
    process.setProcessEnvironment(QProcessEnvironment.systemEnvironment())
    process.start(sys.executable, [*APP, "--worker", task])


@dataclass
class Options:
    folder: str
    sections: list = field(default_factory=lambda: [
        "avatar", "stories", "highlights", "posts", "reels"])
    range: str = "all"          # all, new, latest or since
    latest: int = 50
    since: int = 0
    photos: bool = True
    videos: bool = True
    captions: bool = True
    best_video: bool = True


class Job(QObject):
    """One download. Emits ``changed`` whenever the window should look again."""

    changed = Signal()
    ended = Signal(object)

    def __init__(self, target: Target, options: Options, parent=None):
        super().__init__(parent)
        self.target, self.options = target, options
        self.state = "queued"   # queued, running, finished, stopped, failed
        self.model = SheetModel(self)
        self.captions = {}
        self.user = {}
        self.log = []
        self._reset()

        self._process = None
        self._buffer = b""
        self._flush = QTimer(self, singleShot=True, interval=80)
        self._flush.timeout.connect(self._deliver)

    def _reset(self):
        self.new = self.old = 0
        self.posts = 0
        self.section = ""
        self.continuing = self.catching_up = False
        self.wait_until = 0.0
        self.wait_reason = ""
        self.speed = 0
        self.problem = None         # (code, section, detail)
        self._got_done = False
        self._pending, self._share = [], None

    @property
    def folder(self):
        """The most specific folder that exists for this download."""
        name = self.user.get("username") or (
            self.target.name if self.target.kind in ("profile", "reposts")
            else "")
        base = Path(self.options.folder)
        if self.model.items and self.target.kind != "profile":
            return Path(self.model.items[0].path).parent
        return base / name if name and (base / name).is_dir() else base

    @property
    def expected_posts(self):
        if self.section != "posts":
            return 0
        if self.options.range == "latest":
            return self.options.latest
        if self.options.range == "all" and not self.catching_up:
            return int(self.user.get("posts") or 0)
        return 0

    # -- running ---------------------------------------------------------

    def start(self):
        self._reset()
        self.state = "running"
        target, spec = self.target, asdict(self.options)
        spec.update(url=target.url, name=target.name, mine=target.private, username="",
                    cookies=session.load() or MEMORY_ONLY, sections=[])
        if target.kind == "profile":
            spec["sections"] = [s for s in SECTION_ORDER
                                if s in self.options.sections]
        elif target.browsable:
            spec["sections"] = [target.kind]
        if target.kind in ("profile", "reposts"):
            spec["username"] = target.name

        self._buffer = b""
        process = self._process = QProcess(self)
        process.readyReadStandardOutput.connect(self._read)
        process.readyReadStandardError.connect(self._read_errors)
        process.finished.connect(self._finished)
        process.errorOccurred.connect(self._failed_to_start)
        start_worker(process)
        # The sign-in goes through the pipe, never on the command line.
        process.write(json.dumps(spec).encode("utf-8"))
        process.closeWriteChannel()
        self.changed.emit()

    def stop(self):
        if self.state == "running":
            self.state = "stopped"
            self._process.kill()    # finished files and position are on disk
        elif self.state == "queued":
            self.state = "stopped"
            self.changed.emit()

    def _read(self):
        if self._process is None:
            return
        self._buffer += self._process.readAllStandardOutput().data()
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            handler = getattr(self, "_on_" + event.get("t", ""), None)
            if handler:
                handler(event)
        if lines and not self._flush.isActive():
            self._flush.start()

    def _read_errors(self):
        if self._process is None:
            return
        text = self._process.readAllStandardError().data().decode(
            "utf-8", "replace")
        self._log(text.rstrip())

    def _log(self, text):
        self.log += [line for line in text.splitlines() if line.strip()]
        del self.log[:-2000]

    def _failed_to_start(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._log(self._process.errorString())
            self._finished()

    def _finished(self, *_):
        if self._process is None:
            return
        self._read()
        self._read_errors()
        self._process.deleteLater()
        self._process = None
        self._share = None
        self.wait_until = 0.0
        if self.state == "running":
            if not self._got_done and not self.problem:
                self.problem = ("crash", self.section,
                                self.log[-1] if self.log else "")
            failed = self.problem and self.problem[0] != "some_files"
            self.state = "failed" if failed else "finished"
        self._flush.stop()
        self._deliver()
        self.ended.emit(self)

    def _deliver(self):
        """Hand batched files to the grid, then let the window update."""
        if self._pending:
            self.model.add(self._pending)
            self._pending = []
        self.model.set_developing(
            self._share if self.state == "running" else None)
        self.changed.emit()

    # -- events from the worker --------------------------------------------

    def _on_engine(self, event):
        self._log(f"Download engine: gallery-dl {event['version']}")

    def _on_section(self, event):
        self.section = event["name"]
        self.continuing = event["resumed"]
        self.catching_up = event.get("newest", False)
        self.posts = event["seen"]
        self.wait_until = 0.0

    def _on_user(self, event):
        self.user = event

    def _on_post(self, event):
        self.posts += 1
        if event["url"]:
            self.captions[event["url"]] = event["caption"]

    def _on_wait(self, event):
        self.wait_until = time.monotonic() + event["seconds"]
        self.wait_reason = event["reason"]
        self._share = None

    def _on_start(self, _event):
        self.wait_until = 0.0
        self.speed = 0
        self._share = 0.0

    def _on_progress(self, event):
        self.speed = event["speed"]
        if event["total"]:
            self._share = event["done"] / event["total"]

    def _on_file(self, event):
        self.wait_until = 0.0
        self._share = None
        if event["new"]:
            self.new += 1
        else:
            self.old += 1
        self._pending.append(Saved(event["path"], event["video"],
                                   float(event["seconds"] or 0),
                                   event["url"]))

    def _on_log(self, event):
        prefix = "" if event["level"] == "info" else event["level"] + ": "
        self._log(prefix + event["text"])

    def _on_problem(self, event):
        if self.problem is None or self.problem[0] == "some_files":
            self.problem = (event["code"], event["section"], event["detail"])

    def _on_done(self, _event):
        self._got_done = True


# Used when the sign-in couldn't be written to disk; lasts until we close.
MEMORY_ONLY = {}


class Queue(QObject):
    """Runs downloads one after another.

    Never in parallel: two at once would double the request rate, which is
    what gets accounts limited.
    """

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = []
        self.running = None

    def add(self, job):
        job.setParent(self)
        job.ended.connect(self._ended)
        self.jobs.append(job)
        self._next()
        self.changed.emit()

    def restart(self, job):
        job.state = "queued"
        self._next()
        self.changed.emit()

    def remove(self, job):
        self.jobs.remove(job)
        job.stop()
        if job is not self.running:
            job.deleteLater()
        self.changed.emit()

    def _next(self):
        if self.running:
            return
        for job in self.jobs:
            if job.state == "queued":
                self.running = job
                job.start()
                return

    def _ended(self, job):
        self.running = None
        if job not in self.jobs:
            job.deleteLater()
        # If Instagram is turning us away, the next one would fail as well.
        if not (job.state == "failed" and job.problem[0] in FATAL):
            self._next()
        self.changed.emit()

    def shut_down(self):
        job = self.running
        if job and job._process:
            process = job._process
            job.stop()
            process.waitForFinished(3000)
