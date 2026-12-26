"""Colours, type and widget styling.

The look borrows from a photographer's contact sheet: a pale workbench on the
left, a lit lightbox on the right, and a yellow grease pencil for marks.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

ASSETS = Path(__file__).parent / "assets"

LIGHT = {
    "bench": "#E6EBED", "light": "#FBFCFC", "field": "#FFFFFF",
    "ink": "#1B2A31", "slate": "#526169", "rule": "#C6D0D4",
    "petrol": "#0B5563", "petrol_down": "#083F4A", "on_petrol": "#FFFFFF",
    "pencil": "#F0AC00", "frame": "#DCE4E7", "alert": "#8E2F1B",
    "alert_bg": "#F8E6E1",
}
DARK = {
    "bench": "#202C33", "light": "#162026", "field": "#2B3940",
    "ink": "#E7EDEF", "slate": "#A3B3BA", "rule": "#3B4B53",
    "petrol": "#5DB9CA", "petrol_down": "#86CFDC", "on_petrol": "#0B2A31",
    "pencil": "#FFC02E", "frame": "#25333A", "alert": "#F2A48F",
    "alert_bg": "#3D2823",
}

current = dict(LIGHT)


def load_font(app):
    for file in sorted(ASSETS.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(file))
    font = QFont("Schibsted Grotesk")
    font.setPixelSize(14)
    app.setFont(font)


def color(name):
    return QColor(current[name])


def apply(app):
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    current.clear()
    current.update(DARK if dark else LIGHT)

    palette = QPalette()
    role = QPalette.ColorRole
    for target, name in (
            (role.Window, "bench"), (role.WindowText, "ink"),
            (role.Base, "field"), (role.AlternateBase, "bench"),
            (role.Text, "ink"), (role.Button, "field"),
            (role.ButtonText, "ink"), (role.PlaceholderText, "slate"),
            (role.Highlight, "petrol"), (role.HighlightedText, "on_petrol"),
            (role.Accent, "petrol"), (role.Link, "petrol"),
            (role.ToolTipBase, "ink"), (role.ToolTipText, "bench")):
        palette.setColor(target, color(name))
    for target in (role.WindowText, role.Text, role.ButtonText):
        faded = color("slate")
        faded.setAlpha(150)
        palette.setColor(QPalette.ColorGroup.Disabled, target, faded)
    app.setPalette(palette)
    images = {name: (ASSETS / f"{name}-{'dark' if dark else 'light'}.svg"
                     ).as_posix() for name in ("arrow", "tick")}
    app.setStyleSheet(_SHEET % {**current, **images})


_SHEET = """
QMenu, QToolTip, QMessageBox QLabel, QMessageBox QPushButton {
    font-family: "Schibsted Grotesk"; font-size: 14px; }

QWidget#bench { background: %(bench)s; }
QWidget#lightbox, QWidget#lightbox QScrollArea { background: %(light)s; }
QListView#sheet { background: %(light)s; border: none; outline: none; }

QLabel#heading { font-size: 14px; font-weight: 600; }
QLabel#title { font-size: 28px; font-weight: 700; }
QLabel#hint, QLabel#subtitle { color: %(slate)s; }
QLabel#hint[bad="true"] { color: %(alert)s; }
QLabel#folder { color: %(slate)s; }

QLineEdit#address {
    background: %(field)s; border: 1px solid %(rule)s; border-radius: 3px;
    padding: 0 12px; min-height: 46px; font-size: 16px;
}
QLineEdit#address:focus { border: 2px solid %(petrol)s; padding: 0 11px; }

QPushButton, QToolButton {
    background: transparent; border: 1px solid %(rule)s; border-radius: 3px;
    padding: 6px 12px; color: %(ink)s;
}
QPushButton:hover, QToolButton:hover { border-color: %(slate)s; }
QPushButton:focus, QToolButton:focus { border-color: %(petrol)s; }
QPushButton:disabled { color: %(slate)s; }
QToolButton::menu-indicator { image: none; width: 0; }
QPushButton#primary {
    background: %(petrol)s; color: %(on_petrol)s; border: 2px solid %(petrol)s;
    min-height: 34px; font-size: 16px; font-weight: 600;
}
QPushButton#primary:hover { background: %(petrol_down)s;
    border-color: %(petrol_down)s; }
QPushButton#primary:focus { border-color: %(pencil)s; }
QPushButton#primary:disabled { background: %(rule)s; border-color: %(rule)s;
    color: %(slate)s; }
QPushButton#link { border: none; padding: 2px 0; color: %(petrol)s;
    text-align: left; }
QPushButton#link:hover, QPushButton#link:focus { text-decoration: underline; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 14px; height: 14px; border-radius: 2px;
    border: 1px solid %(slate)s; background: %(field)s; }
QCheckBox::indicator:checked { background: %(petrol)s;
    border-color: %(petrol)s; image: url("%(tick)s"); }
QCheckBox::indicator:focus, QCheckBox::indicator:hover {
    border-color: %(pencil)s; }
QCheckBox:disabled { color: %(slate)s; }
QCheckBox::indicator:disabled { border-color: %(rule)s;
    background: %(rule)s; }

QComboBox, QSpinBox, QDateEdit {
    background: %(field)s; border: 1px solid %(rule)s; border-radius: 3px;
    padding: 6px 8px; min-height: 20px;
}
QComboBox:focus, QSpinBox:focus, QDateEdit:focus {
    border-color: %(petrol)s; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 26px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("%(arrow)s");
    width: 10px; height: 10px; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; border: none; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(rule)s; min-height: 40px;
    margin: 0 0 0 5px; }
QScrollBar::handle:vertical:hover { background: %(slate)s; }
QScrollBar[idle="true"]::handle:vertical { background: transparent; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent; }

QFrame#rule { background: %(rule)s; border: none; max-height: 1px; }

QTabBar { background: %(light)s; }
QTabBar::tab {
    background: transparent; color: %(slate)s; padding: 10px 6px 8px 6px;
    margin: 0 10px 0 0; border: none; border-bottom: 3px solid transparent;
}
QTabBar::tab:selected { color: %(ink)s; border-bottom-color: %(pencil)s; }
QTabBar::tab:focus { color: %(petrol)s; }

QProgressBar { background: %(frame)s; border: none; max-height: 4px; }
QProgressBar::chunk { background: %(pencil)s; }

QFrame#banner { background: %(alert_bg)s; border: none;
    border-left: 4px solid %(alert)s; }
QFrame#banner QLabel { color: %(ink)s; }

QPlainTextEdit#log { background: %(bench)s; border: none; padding: 8px;
    color: %(ink)s; font-size: 12px; }
"""
