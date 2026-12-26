"""A small browser window for signing in to Instagram."""

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

from . import session

LOGIN_URL = "https://www.instagram.com/accounts/login/"


class _View(QWebEngineView):
    """Opens pop-ups (such as Log in with Facebook) in a window of their own."""

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.popups = []
        self.setPage(QWebEnginePage(profile, self))

    def createWindow(self, _kind):
        window = QDialog(self)
        window.setWindowTitle("Sign in")
        window.resize(520, 640)
        view = _View(self.profile, window)
        layout = QVBoxLayout(window)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(view)
        view.page().windowCloseRequested.connect(window.close)
        self.popups.append(window)
        window.show()
        return view


class SignInDialog(QDialog):
    """After exec(), ``cookies`` holds the session, or {} if there is none."""

    def __init__(self, parent=None, url=LOGIN_URL):
        super().__init__(parent)
        self.setWindowTitle("Sign in to Instagram")
        self.resize(520, 760)
        self.cookies = {}
        self._seen = {}

        # No storage name: this browser keeps nothing on disk.
        self._profile = QWebEngineProfile(self)
        self._profile.cookieStore().cookieAdded.connect(self._on_cookie)
        self._view = _View(self._profile, self)
        self._view.urlChanged.connect(self._on_url)
        self._view.loadFinished.connect(self._on_loaded)

        note = QLabel("Sign in as you would in a browser. Your password goes "
                      "to Instagram only. This app keeps the sign-in cookie, "
                      "encrypted on this PC.")
        note.setWordWrap(True)
        self._address = QLabel()
        self._address.setObjectName("hint")
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)

        top = QVBoxLayout()
        top.setContentsMargins(16, 14, 16, 12)
        top.addWidget(note)
        row = QHBoxLayout()
        row.addWidget(self._address, 1)
        row.addWidget(cancel)
        top.addLayout(row)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(top)
        layout.addWidget(self._view, 1)

        self._settle = QTimer(self, singleShot=True, interval=1500)
        self._settle.timeout.connect(self._finish)
        self._view.load(QUrl(url))

    def _on_url(self, url):
        self._address.setText(f"{url.scheme()}://{url.host()}")

    def _on_loaded(self, ok):
        if not ok and not self._seen:
            self._address.setText(
                "Instagram didn't load. Check your connection, then try again.")

    def _on_cookie(self, cookie):
        if not cookie.domain().lstrip(".").endswith("instagram.com"):
            return
        name = bytes(cookie.name()).decode("ascii", "replace")
        self._seen[name] = bytes(cookie.value()).decode("ascii", "replace")
        if name == "sessionid" and self._seen[name].strip('"'):
            self._settle.start()   # let the cookies that belong to it arrive

    def _finish(self):
        self.cookies = session.pick(self._seen)
        if self.cookies:
            self.accept()

    def done(self, result):
        self._settle.stop()
        for popup in self._view.popups:
            popup.close()
        page = self._view.page()
        self._view.setPage(None)
        page.deleteLater()     # pages have to go before their profile
        super().done(result)
