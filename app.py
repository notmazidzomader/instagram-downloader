"""Start Contact Sheet, or do its background work when asked to."""

import sys
import traceback
from datetime import datetime

from contactsheet import APP_NAME, paths


def log_crash(kind, value, trace):
    """There is no console to print to, so leave errors in a file."""
    try:
        with open(paths.data_dir() / "error.log", "a", encoding="utf-8") as fp:
            fp.write(f"\n{datetime.now():%Y-%m-%d %H:%M:%S}\n")
            traceback.print_exception(kind, value, trace, file=fp)
    except OSError:
        pass
    if sys.stderr:
        sys.__excepthook__(kind, value, trace)


def main():
    sys.excepthook = log_crash
    if "--worker" in sys.argv:
        from contactsheet import worker
        return worker.main(sys.argv[-1])
    return show_window()


def show_window():
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from contactsheet import theme
    from contactsheet.window import Window

    if sys.platform == "win32":
        # Give the taskbar our icon instead of Python's.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "ContactSheet.Downloader")

    # The sign-in browser is only loaded when needed, and requires this.
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(theme.ASSETS / "icon.ico")))
    theme.load_font(app)
    theme.apply(app)
    app.styleHints().colorSchemeChanged.connect(lambda _: theme.apply(app))

    window = Window()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
