"""The main window."""

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QDate, QProcess, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import (QDesktopServices, QGuiApplication, QKeySequence,
                           QPainter)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QStackedWidget, QTabBar,
                               QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, engine, jobs, paths, session, targets
from .jobs import Job, Options, Queue
from .sheet import ITEM, SheetView, Thumbs

SECTIONS = (("posts", "Posts"), ("reels", "Reels"), ("stories", "Stories"),
            ("highlights", "Highlights"), ("reposts", "Reposts"),
            ("tagged", "Tagged posts"), ("avatar", "Profile picture, bio"))
DOING = {"avatar": "the profile picture", "stories": "stories",
         "highlights": "highlights", "posts": "posts", "reels": "reels",
         "tagged": "tagged posts", "reposts": "reposts",
         "saved": "saved posts", "collection": "the collection",
         "single": "", "me": ""}

# What to say when a download fails: message, then the button that helps.
PROBLEMS = {
    "login": ("Instagram wants you to sign in before it shows this.",
              "sign in"),
    "expired": ("Your Instagram sign-in is no longer accepted. "
                "Sign in again to continue.", "sign in"),
    "challenge": ("Instagram wants to confirm that it's you. Open Instagram "
                  "in your browser, complete the check there, then continue "
                  "here.", "open instagram"),
    "rate_limit": ("Instagram is limiting your account's requests. Wait an "
                   "hour or more, then continue from where this stopped.",
                   None),
    "network": ("Couldn't reach Instagram. Check your internet connection, "
                "then continue.", None),
    "server": ("Instagram's servers returned an error. Try again in a few "
               "minutes.", None),
    "disk_full": ("The drive is full. Free some space or choose another "
                  "folder, then continue.", None),
    "disk": ("Couldn't save to this folder. Check that it still exists and "
             "that you can write to it, then continue.", None),
    "private": ("This account is private, and the account you're signed in "
                "with doesn't follow it.", "sign in"),
    "not_found": ("Instagram has nothing at this address. Check the "
                  "spelling, or whether it was deleted.", None),
    "not_found_anon": ("Instagram shows nothing here to people who aren't "
                       "signed in. Sign in, then continue.", "sign in"),
    "no_post": ("Instagram didn't return this post. It may be deleted or "
                "private. If it opens in your browser, update the download "
                "engine.", "update"),
    "engine": ("The download engine couldn't read Instagram's answer. "
               "Instagram has probably changed something, and an engine "
               "update usually fixes it.", "update"),
    "files": ("Several files in a row couldn't be downloaded. Check your "
              "connection, wait a few minutes, then continue.", None),
    "some_files": ("Some files couldn't be downloaded. Continue to try "
                   "those again.", None),
    "crash": ("The download stopped unexpectedly. The log has the details.",
              None),
}


class Elided(QLabel):
    """A one-line label that shortens its text instead of cutting it off."""

    def __init__(self, name, where=Qt.TextElideMode.ElideRight):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Preferred)
        self._where = where

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter,
                         self.fontMetrics().elidedText(
                             self.text(), self._where, self.width()))


def rule():
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


def label(text="", name=None, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def plural(count, one, many=None):
    return f"{count:,} {one if count == 1 else many or one + 's'}"


def duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    return f"{seconds // 60} min {seconds % 60:02} s"


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1180, 780)
        self.setMinimumSize(960, 600)

        self._settings_file = paths.data_dir() / "settings.json"
        self._settings = paths.read_json(self._settings_file, {})
        self._folder = self._settings.get("folder") or self._default_folder()
        self._signed_in = bool(session.load())
        self._updater = self._firefox = None
        self._job = None        # the one being shown
        self._follow = True     # keep the newest file in view

        self.queue = Queue(self)
        self.queue.changed.connect(self._queue_changed)
        self.thumbs = Thumbs(self)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_bench())
        layout.addWidget(self._build_lightbox(), 1)

        self._restore_options()
        self._read_address()
        self._show_account()
        self._queue_changed()

        self._clock = QTimer(self, interval=500)
        self._clock.timeout.connect(self._show_status)
        self._clock.start()
        self.address.setFocus()

    @staticmethod
    def _default_folder():
        pictures = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.PicturesLocation)
        return str(Path(pictures or Path.home()) / "Instagram")

    # ------------------------------------------------------------------
    # Left: what to download

    def _build_bench(self):
        self.address = QLineEdit()
        self.address.setObjectName("address")
        self.address.setPlaceholderText("Paste a link or type a username")
        self.address.setAccessibleName("Instagram link or username")
        self.address.setClearButtonEnabled(True)
        self.address.textChanged.connect(self._read_address)
        self.address.returnPressed.connect(self._download)
        self.understood = label(name="hint", wrap=True)

        form = QWidget()
        form.setObjectName("bench")
        column = QVBoxLayout(form)
        column.setContentsMargins(24, 24, 24, 12)
        column.setSpacing(8)
        column.addWidget(self.address)
        column.addWidget(self.understood)
        mine = QHBoxLayout()
        mine.setSpacing(8)
        for text, phrase in (("My saved posts", targets.MY_SAVED),
                             ("My reposts", targets.MY_REPOSTS)):
            button = QPushButton(text)
            button.clicked.connect(
                lambda _=False, phrase=phrase: self._fill_in(phrase))
            mine.addWidget(button, 1)
        column.addLayout(mine)
        column.addSpacing(10)

        # Only profiles have sections to choose from.
        self.profile_box = QWidget()
        box = QVBoxLayout(self.profile_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        box.addWidget(label("From the profile", "heading"))
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.sections = {}
        for i, (key, text) in enumerate(SECTIONS):
            check = self.sections[key] = QCheckBox(text)
            check.toggled.connect(self._read_address)
            grid.addWidget(check, i // 2, i % 2)
        box.addLayout(grid)
        box.addSpacing(10)
        column.addWidget(self.profile_box)

        # Anything that's a long list can be cut short.
        self.range_box = QWidget()
        box = QVBoxLayout(self.range_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        box.addWidget(label("How far back", "heading"))
        self.range = QComboBox()
        for key, text in (("all", "Everything"),
                          ("new", "Only what's new"),
                          ("latest", "The latest posts"),
                          ("since", "Since a date")):
            self.range.addItem(text, key)
        self.range.currentIndexChanged.connect(self._read_address)
        self.latest = QSpinBox()
        self.latest.setRange(1, 10000)
        self.latest.setSuffix(" posts")
        self.latest.setAccessibleName("Number of posts")
        self.since = QDateEdit()
        self.since.setCalendarPopup(True)
        self.since.setDisplayFormat("d MMM yyyy")
        self.since.setMaximumDate(QDate.currentDate())
        self.since.setAccessibleName("Download posts since")
        row = QHBoxLayout()
        row.addWidget(self.range, 1)
        row.addWidget(self.latest, 1)
        row.addWidget(self.since, 1)
        box.addLayout(row)
        self.range_note = label(name="hint", wrap=True)
        box.addWidget(self.range_note)
        box.addSpacing(10)
        column.addWidget(self.range_box)

        column.addWidget(label("Files", "heading"))
        self.photos = QCheckBox("Photos")
        self.videos = QCheckBox("Videos")
        self.best_video = QCheckBox("Best video quality")
        self.best_video.setToolTip(
            "Downloads the high-resolution video and its sound separately, "
            "then joins them. Files are larger and take longer.")
        self.captions = QCheckBox("Captions as text")
        self.captions.setToolTip("Saves each caption, with the post's link "
                                 "and date, in a .txt file next to it.")
        self.photos.toggled.connect(self._read_address)
        self.videos.toggled.connect(self._read_address)
        self.videos.toggled.connect(self.best_video.setEnabled)
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for i, check in enumerate((self.photos, self.videos, self.captions,
                                   self.best_video)):
            grid.addWidget(check, i // 2, i % 2)
        column.addLayout(grid)
        column.addSpacing(10)

        column.addWidget(label("Save in", "heading"))
        row = QHBoxLayout()
        self.folder_label = Elided("folder", Qt.TextElideMode.ElideMiddle)
        change = QPushButton("Change")
        change.clicked.connect(self._choose_folder)
        row.addWidget(self.folder_label, 1)
        row.addWidget(change)
        column.addLayout(row)
        column.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidget(form)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.go = QPushButton("Download")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._download)

        self.account = label(name="hint")
        self.sign_in_button = QToolButton()
        self.sign_in_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup)
        self.update_button = QPushButton()
        self.update_button.setObjectName("link")
        self.update_button.setToolTip(
            "Instagram changes often. If downloads stop working, an engine "
            "update is the first thing to try.")
        self.update_button.clicked.connect(self._update_engine)
        self._show_engine()

        foot = QVBoxLayout()
        foot.setContentsMargins(24, 12, 24, 16)
        foot.setSpacing(12)
        foot.addWidget(self.go)
        foot.addWidget(rule())
        row = QHBoxLayout()
        row.addWidget(self.account, 1)
        row.addWidget(self.sign_in_button)
        foot.addLayout(row)
        foot.addWidget(self.update_button, 0, Qt.AlignmentFlag.AlignLeft)

        bench = QWidget()
        bench.setObjectName("bench")
        bench.setFixedWidth(348)
        outer = QVBoxLayout(bench)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(scroll, 1)
        outer.addLayout(foot)
        return bench

    def _restore_options(self):
        saved = self._settings.get("options")
        saved = saved if isinstance(saved, dict) else {}
        default = Options("")
        chosen = saved.get("sections", default.sections)
        for key, check in self.sections.items():
            check.setChecked(key in chosen)
        for name in ("photos", "videos", "captions", "best_video"):
            getattr(self, name).setChecked(
                bool(saved.get(name, getattr(default, name))))
        self.best_video.setEnabled(self.videos.isChecked())
        self.range.setCurrentIndex(
            max(0, self.range.findData(saved.get("range", "all"))))
        self.latest.setValue(int(saved.get("latest", default.latest)))
        since = saved.get("since")
        self.since.setDate(
            QDate(datetime.fromtimestamp(since).date()) if since
            else QDate.currentDate().addMonths(-1))
        self._show_folder()

    def _options(self):
        date = self.since.date().toPython()
        return Options(
            folder=self._folder,
            sections=[k for k, c in self.sections.items() if c.isChecked()],
            range=self.range.currentData(),
            latest=self.latest.value(),
            since=int(datetime(date.year, date.month, date.day).timestamp()),
            photos=self.photos.isChecked(), videos=self.videos.isChecked(),
            captions=self.captions.isChecked(),
            best_video=self.best_video.isChecked())

    def _show_range(self, found):
        kind = self.range.currentData()
        self.latest.setVisible(kind == "latest")
        self.since.setVisible(kind == "since")
        others = {t.kind for t in found} & {"saved", "collection", "reposts"}
        note = ""
        if kind == "new":
            note = "Stops once it reaches posts you already have."
        elif kind == "latest" and not others:
            note = "Pinned posts are saved as well."
        elif kind == "since" and others:
            note = "This goes by when a post was published, not by when " \
                   "it was saved or reposted."
        self.range_note.setText(note)
        self.range_note.setVisible(bool(note))

    def _show_folder(self):
        self.folder_label.setText(self._folder)
        self.folder_label.setToolTip(self._folder)

    def _choose_folder(self):
        start = self._folder if Path(self._folder).is_dir() \
            else str(Path(self._folder).parent)
        folder = QFileDialog.getExistingDirectory(
            self, "Where should downloads go?", start)
        if folder:
            self._folder = str(Path(folder))
            self._show_folder()

    def _read_address(self, *_):
        text = self.address.text()
        found, unknown = targets.parse_many(text)
        profile = any(t.kind == "profile" for t in found)
        private = any(t.private for t in found)
        bad = False

        if not text.strip():
            message = "Works with profiles, posts, reels, stories " \
                      "and highlights."
        elif unknown:
            bad = True
            message = f"“{unknown[0][:40]}” isn't an Instagram link " \
                      "or username."
        elif len(found) > 1:
            message = f"{len(found)} downloads, one after another."
        elif profile:
            message = f"The whole profile of @{found[0].name}."
        elif found[0].kind == "saved":
            message = "Everything you've saved on Instagram. Only you can " \
                      "see this list."
        elif found[0].kind == "collection":
            message = f"Your saved collection “{found[0].name}”."
        elif found[0].kind == "reposts":
            message = f"Everything @{found[0].name} has reposted." \
                if found[0].name else "Everything you've reposted."
        else:
            message = {"post": "One post, with all its photos and videos.",
                       "reel": "One reel.", "story": "The current story.",
                       "highlight": "One highlight.",
                       "share": "A shared post, reel or story."}[found[0].kind]

        ready = bool(found) and not unknown
        if ready and not (self.photos.isChecked() or self.videos.isChecked()):
            ready, bad, message = False, True, "Tick Photos, Videos or both."
        elif ready and profile and not any(
                c.isChecked() for c in self.sections.values()):
            ready, bad = False, True
            message = "Tick at least one thing to save from the profile."
        elif ready and private and not self._signed_in:
            message += " You'll be asked to sign in first."
        elif ready and any(t.browsable for t in found) and \
                not self._signed_in:
            message += " Instagram usually asks you to sign in for this."

        self.understood.setText(message)
        self.understood.setProperty("bad", bad)
        self.understood.style().unpolish(self.understood)
        self.understood.style().polish(self.understood)
        self.profile_box.setVisible(profile or not found)
        self.range_box.setVisible(
            not found or any(t.browsable for t in found))
        self._show_range(found)
        self.go.setEnabled(ready)
        self._found = found if ready else []

    def _fill_in(self, phrase):
        self.address.setText(phrase)
        self.address.setFocus()

    def _download(self):
        if not self._found:
            return
        if any(t.private for t in self._found) and not self._signed_in:
            found = self._found
            if not self._sign_in():
                return
            self._found = found
        options = self._options()
        first = None
        for target in self._found:
            job = Job(target, options)
            job.changed.connect(self._job_changed)
            first = first or job
            self.queue.add(job)
        self.address.clear()
        self._show_job(first)

    # ------------------------------------------------------------------
    # Right: the lightbox

    def _build_lightbox(self):
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.currentChanged.connect(self._tab_chosen)

        self.title = Elided("title")
        self.subtitle = Elided("subtitle")
        self.action = QPushButton()
        self.action.clicked.connect(self._act)
        self.open_folder = QPushButton("Open folder")
        self.open_folder.clicked.connect(self._open_folder)
        self.close_job = QPushButton("Remove")
        self.close_job.setToolTip("Takes this off the list. "
                                  "Downloaded files stay where they are.")
        self.close_job.clicked.connect(self._remove_job)

        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addLayout(names, 1)
        for button in (self.action, self.open_folder, self.close_job):
            head.addWidget(button, 0, Qt.AlignmentFlag.AlignBottom)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.status = label()
        self.pace = label(name="hint")
        self.log_button = QPushButton("Show log")
        self.log_button.setObjectName("link")
        self.log_button.clicked.connect(self._toggle_log)
        line = QHBoxLayout()
        line.addWidget(self.status)
        line.addSpacing(8)
        line.addWidget(self.pace, 1)
        line.addWidget(self.log_button)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        inside = QHBoxLayout(self.banner)
        inside.setContentsMargins(14, 10, 10, 10)
        self.banner_text = label(wrap=True)
        self.banner_button = QPushButton()
        self.banner_button.clicked.connect(self._fix_problem)
        inside.addWidget(self.banner_text, 1)
        inside.addWidget(self.banner_button)

        self.sheet = SheetView(self.thumbs)
        self.sheet.activated.connect(self._open_file)
        self.sheet.customContextMenuRequested.connect(self._file_menu)
        self.sheet.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(200)
        self.log.hide()

        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(28, 14, 28, 0)
        column.setSpacing(12)
        column.addLayout(head)
        column.addWidget(self.bar)
        column.addLayout(line)
        column.addWidget(self.banner)
        column.addWidget(self.sheet, 1)
        column.addWidget(self.log)

        empty = QWidget()
        column = QVBoxLayout(empty)
        column.setContentsMargins(60, 0, 60, 40)
        column.addStretch(1)
        invite = label("Your downloads will appear here", "title")
        column.addWidget(invite)
        self.empty_text = label(name="hint", wrap=True)
        self.empty_text.setMaximumWidth(460)
        column.addSpacing(6)
        column.addWidget(self.empty_text)
        column.addStretch(2)

        self.pages = QStackedWidget()
        self.pages.addWidget(empty)
        self.pages.addWidget(page)

        box = QWidget()
        box.setObjectName("lightbox")
        outer = QVBoxLayout(box)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        tabs = QHBoxLayout()
        tabs.setContentsMargins(28, 6, 28, 0)
        tabs.addWidget(self.tabs, 1)
        outer.addLayout(tabs)
        outer.addWidget(self.pages, 1)
        return box

    def _queue_changed(self):
        listed = [self.tabs.tabData(i) for i in range(self.tabs.count())]
        if listed != self.queue.jobs:
            self.tabs.blockSignals(True)
            while self.tabs.count():
                self.tabs.removeTab(0)
            for job in self.queue.jobs:
                i = self.tabs.addTab(job.target.label)
                self.tabs.setTabData(i, job)
            self.tabs.blockSignals(False)
            if self._job not in self.queue.jobs:
                self._job = None
                self._show_job(self.queue.jobs[-1] if self.queue.jobs
                               else None)
            else:
                self.tabs.setCurrentIndex(self.queue.jobs.index(self._job))
        self.tabs.setVisible(len(self.queue.jobs) > 1)
        self._show_status()

    def _tab_chosen(self, index):
        if index >= 0:
            self._show_job(self.tabs.tabData(index))

    def _show_job(self, job):
        self._job = job
        self.pages.setCurrentIndex(1 if job else 0)
        if job:
            self._follow = True
            self.sheet.setModel(job.model)
            self.tabs.setCurrentIndex(self.queue.jobs.index(job))
            self.sheet.scrollToBottom()
        self._show_status()

    def _job_changed(self):
        if self.sender() is self._job:
            self._show_status()
            if self._follow and self._job.state == "running":
                self.sheet.scrollToBottom()

    def _scrolled(self, _value):
        # Scrolling up to look at something stops the view from jumping.
        by_hand = self.sheet.underMouse() or \
            self.sheet.verticalScrollBar().isSliderDown()
        if by_hand and self._job and self._job.state == "running":
            self._follow = self.sheet.at_end()

    def _show_status(self):
        job = self._job
        if not job:
            return
        kind, user = job.target.kind, job.user
        own_title = kind in ("saved", "collection", "reposts")
        self.title.setText("@" + user["username"] if user and not own_title
                           else job.target.label)
        details = [user["name"]] if user.get("name") else []
        if user.get("posts"):
            details.append(plural(user["posts"], "post"))
        if user.get("followers"):
            details.append(plural(user["followers"], "follower"))
        if own_title:
            details = ["@" + user["username"]] if user else []
        elif kind != "profile":
            details = [d for d in (user.get("name"), job.target.label) if d] \
                if user else []
        self.subtitle.setText(", ".join(details))
        self.subtitle.setVisible(bool(details))

        running = job.state == "running"
        self.status.setText(self._status_text(job))
        self.pace.setText(self._pace_text(job) if running else "")
        self.bar.setVisible(running)
        total = job.expected_posts
        if total:
            self.bar.setRange(0, total)
            self.bar.setValue(min(job.posts, total))
        else:
            self.bar.setRange(0, 0)

        action = {"queued": "Start now", "running": "Stop",
                  "stopped": "Continue", "failed": "Continue"}.get(job.state)
        if job.state == "finished":
            action = "Continue" if job.problem else \
                "Get new posts" if job.target.browsable else None
        if job.state == "queued" and self.queue.running:
            action = None
        self.action.setText(action or "")
        self.action.setVisible(bool(action))
        self.close_job.setVisible(not running)
        self.open_folder.setEnabled(job.folder.is_dir())
        self._show_problem(job)

        if self.log.isVisible():
            text = "\n".join(job.log)
            if text != self.log.toPlainText():
                self.log.setPlainText(text)
                bar = self.log.verticalScrollBar()
                bar.setValue(bar.maximum())

    @staticmethod
    def _status_text(job):
        if job.state == "queued":
            return "Waiting for its turn."
        counts = []
        if job.new:
            counts.append(plural(job.new, "new file"))
        if job.old:
            counts.append(f"{job.old:,} already saved")
        counts = ", ".join(counts)

        if job.state == "running":
            what = DOING.get(job.section, "")
            if not job.section or not (counts or job.posts):
                text = "Asking Instagram"
            elif job.catching_up:
                text = "Checking for newer posts"
            else:
                text = "Continuing with" if job.continuing else "Saving"
                text += f" {what or 'files'}"
                if job.expected_posts and job.posts:
                    text += f", {min(job.posts, job.expected_posts):,} of " \
                            f"{job.expected_posts:,}"
            return f"{text}. {counts}." if counts else f"{text}."
        lead = {"stopped": "Stopped.", "failed": "Not finished.",
                "finished": "Done."}[job.state]
        if not counts and job.state == "finished":
            return "Done. There was nothing to save."
        return f"{lead} {counts}." if counts else lead

    @staticmethod
    def _pace_text(job):
        left = job.wait_until - time.monotonic()
        if left > 0:
            if job.wait_reason == "limit":
                return "Instagram asked for a break. Trying again in " \
                       f"{duration(left + 1)}."
            if job.wait_reason == "retry":
                return f"No answer. Trying again in {duration(left + 1)}."
            return f"Next request in {duration(left + 1)}."
        if job.speed:
            return f"{job.speed / 1e6:.1f} MB/s"
        return ""

    def _show_problem(self, job):
        problem = job.problem if job.state in ("failed", "finished") else None
        self.banner.setVisible(bool(problem))
        if not problem:
            return
        text, fix = PROBLEMS.get(problem[0], PROBLEMS["engine"])
        if problem[0] == "private" and not self._signed_in:
            text = "This account is private. Sign in with an account that " \
                   "follows it."
        self.banner_text.setText(text)
        self._fix = fix
        self.banner_button.setVisible(bool(fix))
        if fix:
            self.banner_button.setText(
                {"sign in": "Sign in", "update": "Update engine",
                 "open instagram": "Open Instagram"}[fix])

    def _fix_problem(self):
        if self._fix == "sign in":
            job = self._job
            if self._sign_in() and job in self.queue.jobs:
                self.queue.restart(job)
        elif self._fix == "update":
            self._update_engine()
        else:
            QDesktopServices.openUrl(QUrl(targets.ROOT))

    def _act(self):
        job = self._job
        if job.state == "running":
            job.stop()
        else:
            if job.state == "finished" and not job.problem:
                job.options.range = "new"
            self._follow = True
            self.queue.restart(job)

    def _remove_job(self):
        self.queue.remove(self._job)

    def _toggle_log(self):
        self.log.setVisible(not self.log.isVisible())
        self.log_button.setText("Hide log" if self.log.isVisible()
                                else "Show log")
        self._show_status()

    # -- files ---------------------------------------------------------------

    def _open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._job.folder)))

    def _open_file(self, index):
        item = index.data(ITEM)
        if item:
            QDesktopServices.openUrl(QUrl.fromLocalFile(item.path))

    def _file_menu(self, point):
        index = self.sheet.indexAt(point)
        item = index.data(ITEM) if index.isValid() else None
        if not item:
            return
        menu = QMenu(self)
        menu.addAction("Open", lambda: self._open_file(index))
        menu.addAction("Show in folder", lambda: self._reveal(item.path))
        if item.url:
            menu.addAction("Open on Instagram", lambda:
                           QDesktopServices.openUrl(QUrl(item.url)))
        caption = self._job.captions.get(item.url)
        if caption:
            menu.addAction("Copy caption", lambda:
                           QGuiApplication.clipboard().setText(caption))
        menu.exec(self.sheet.viewport().mapToGlobal(point))

    @staticmethod
    def _reveal(path):
        if paths.WINDOWS:
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(Path(path).parent)))

    # ------------------------------------------------------------------
    # Signing in

    def _show_account(self):
        menu = QMenu(self.sign_in_button)
        if self._signed_in:
            self.account.setText("Signed in to Instagram")
            self.sign_in_button.setText("Account")
            menu.addAction("Switch account", self._sign_in)
            menu.addAction("Sign out", self._sign_out)
        else:
            self.account.setText("Not signed in")
            self.sign_in_button.setText("Sign in")
            menu.addAction("Sign in here", self._sign_in)
            menu.addAction("Use my Firefox sign-in", self._from_firefox)
            menu.addAction("Use a cookies.txt file", self._from_file)
        self.sign_in_button.setMenu(menu)
        self.empty_text.setText(
            "Paste a link to a profile or a single post on the left."
            if self._signed_in else
            "Paste a link to a profile or a single post on the left. For "
            "full profiles, sign in to Instagram first.")
        self._read_address()
        self._show_status()

    def _sign_in(self):
        try:
            from .signin import SignInDialog
        except ImportError as exc:
            QMessageBox.warning(
                self, APP_NAME, "The sign-in window couldn't be opened:\n"
                f"{exc}\n\nUse your Firefox sign-in instead.")
            return False
        dialog = SignInDialog(self)
        dialog.exec()
        cookies = dialog.cookies
        dialog.deleteLater()
        return bool(cookies) and self._keep(cookies)

    def _keep(self, cookies):
        jobs.MEMORY_ONLY.clear()
        if not session.save(cookies):
            jobs.MEMORY_ONLY.update(cookies)
            QMessageBox.information(
                self, APP_NAME, "You're signed in, but the sign-in couldn't "
                "be saved. You'll need to sign in again next time.")
        self._signed_in = True
        self._show_account()
        return True

    def _sign_out(self):
        session.clear()
        jobs.MEMORY_ONLY.clear()
        self._signed_in = False
        self._show_account()

    def _from_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a cookies.txt file", "", "Text files (*.txt)")
        if not path:
            return
        try:
            cookies = session.from_cookies_txt(path)
        except (OSError, ValueError):
            cookies = {}
        if cookies:
            self._keep(cookies)
        else:
            QMessageBox.warning(
                self, APP_NAME, "That file has no Instagram sign-in in it. "
                "Export it again while signed in to instagram.com.")

    def _from_firefox(self):
        if self._firefox:
            return
        process = self._firefox = QProcess(self)
        process.finished.connect(self._firefox_done)
        jobs.start_worker(process, "firefox")

    def _firefox_done(self, *_):
        output = self._firefox.readAllStandardOutput().data()
        self._firefox.deleteLater()
        self._firefox = None
        try:
            cookies = session.pick(json.loads(output)["cookies"])
        except (ValueError, KeyError):
            cookies = {}
        if cookies:
            self._keep(cookies)
        else:
            QMessageBox.warning(
                self, APP_NAME, "Firefox isn't signed in to Instagram on this "
                "PC. Sign in to instagram.com in Firefox, then try again.")

    # ------------------------------------------------------------------
    # Updating the engine

    def _show_engine(self):
        self.update_button.setText(f"Update engine ({engine.version()})")

    def _update_engine(self):
        if self._updater:
            return
        if self.queue.running:
            QMessageBox.information(
                self, APP_NAME, "Stop the running download first, then "
                "update.")
            return
        process = self._updater = QProcess(self)
        process.finished.connect(self._updated)
        jobs.start_worker(process, "update")
        self.update_button.setText("Updating the engine...")
        self.update_button.setEnabled(False)

    def _updated(self, *_):
        output = self._updater.readAllStandardOutput().data()
        self._updater.deleteLater()
        self._updater = None
        self.update_button.setEnabled(True)
        self._show_engine()
        try:
            result = json.loads(output)
        except ValueError:
            result = {"error": "The update stopped unexpectedly."}
        if result["error"]:
            QMessageBox.warning(self, APP_NAME, "The engine couldn't be "
                                f"updated.\n\n{result['error']}")
        elif result["packages"]:
            QMessageBox.information(
                self, APP_NAME, f"Engine updated to {engine.version()}.")
        else:
            QMessageBox.information(
                self, APP_NAME, "The engine is already up to date "
                f"({engine.version()}).")

    # ------------------------------------------------------------------

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Paste):
            self.address.setFocus()
            self.address.paste()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.queue.running:
            answer = QMessageBox.question(
                self, APP_NAME, "A download is still running. Stop it and "
                "close?\n\nYou can continue it later by downloading the same "
                "profile again.")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        options = self._options()
        try:
            paths.write_json(self._settings_file, {
                "folder": self._folder,
                "options": {**vars(options), "folder": None}})
        except OSError:
            pass
        self.queue.shut_down()
        self.thumbs.stop()
        event.accept()
