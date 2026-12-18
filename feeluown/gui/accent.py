"""Accent colors and generated QSS overrides for the built-in themes."""

from string import Template

from PyQt6.QtGui import QColor

ACCENTS = {
    "blue": {"light": "#4f7ee8", "dark": "#5b8def"},
    "teal": {"light": "#1b9e8a", "dark": "#35c2ab"},
    "violet": {"light": "#7c5cd6", "dark": "#a38bf0"},
    "orange": {"light": "#d97a2b", "dark": "#f0a04b"},
    "rose": {"light": "#cf4f7e", "dark": "#ee80a8"},
}
DEFAULT_ACCENT = "blue"
ACCENT_LABEL_KEYS = {
    "blue": "accent-blue",
    "teal": "accent-teal",
    "violet": "accent-violet",
    "orange": "accent-orange",
    "rose": "accent-rose",
}

_ACCENT_QSS = Template("""
/* Accent color overlay generated from the selected accent. */
QLineEdit, QComboBox, QTimeEdit, QDateEdit, QSpinBox, QPlainTextEdit,
QTextEdit, MagicBox {
    selection-background-color: $accent_soft2;
    selection-color: $accent_selection_text;
}
QLineEdit:focus, QComboBox:focus, QTimeEdit:focus, QDateEdit:focus,
QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus, MagicBox:focus {
    border: 1px solid $accent_focus;
}
QPushButton#primaryButton {
    background-color: $accent;
    border: 1px solid $accent;
}
QPushButton#primaryButton:hover {
    background-color: $accent_hover;
    border-color: $accent_hover;
}
QPushButton#primaryButton:pressed {
    background-color: $accent_pressed;
}
QPushButton#primaryButton:disabled {
    background-color: $accent_disabled_bg;
    border-color: $accent_disabled_bg;
}
QPushButton#secondaryButton {
    color: $accent_text;
    border: 1px solid $accent_border;
}
QPushButton#secondaryButton:hover {
    background-color: $accent_soft;
    border-color: $accent_border_hover;
}
QPushButton#linkButton {
    color: $accent_text;
}
QPushButton#linkButton:hover {
    color: $accent_text_hover;
}
QListView, QTableView, QTreeView {
    selection-background-color: $accent_soft2;
    selection-color: $accent_selection_text;
}
QListView::item:selected, QTableView::item:selected {
    background: $accent_soft2;
    color: $accent_selection_text;
}
QListView::item:hover, QTableView::item:hover {
    background: $accent_soft;
}
QComboBox QAbstractItemView {
    selection-background-color: $accent_soft2;
    selection-color: $accent_selection_text;
}
QListWidget#recognitionHistory::item:selected {
    background: $accent_soft2;
    color: $accent_selection_text;
}
QTabBar::tab:selected {
    color: $accent_text;
    border-bottom: 2px solid $accent;
}
QTabBar::tab:hover {
    color: $accent_text;
    background: $accent_soft;
}
QSlider::sub-page:horizontal {
    background: $accent;
}
QSlider::handle:horizontal {
    border: 2px solid $accent;
}
QSlider::handle:horizontal:hover {
    background: $accent_soft;
}
QMenu::item:selected {
    background: $accent_soft2;
    color: $accent_selection_text;
}
QFrame#modernWelcome {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 $welcome_start, stop: 1 $welcome_end
    );
    border: 1px solid $welcome_border;
}
QLabel#modernEyebrow {
    color: $accent_text;
}
QPushButton#modernAction {
    background: $accent_soft;
    color: $accent_text;
    border: 1px solid $accent_border;
}
QPushButton#modernAction:hover {
    background: $accent_soft2;
    border-color: $accent_border_hover;
}
QPushButton#modernAction:pressed {
    background: $accent_border;
}
QPushButton#modernRecent {
    color: $accent_text;
}
QPushButton#modernRecent:hover {
    color: $accent_text_hover;
}
""")


def _is_dark(theme: str) -> bool:
    return theme in ("dark", "macos_dark")


def _mix(first: QColor, second: QColor, first_weight: float) -> QColor:
    weight = max(0.0, min(1.0, first_weight))
    return QColor(
        round(first.red() * weight + second.red() * (1 - weight)),
        round(first.green() * weight + second.green() * (1 - weight)),
        round(first.blue() * weight + second.blue() * (1 - weight)),
    )


def accent_colors(theme: str, accent: str) -> dict:
    """Return derived hex colors for the effective *theme* and *accent*."""
    if accent not in ACCENTS:
        accent = DEFAULT_ACCENT
    dark = _is_dark(theme)
    base = QColor(ACCENTS[accent]["dark" if dark else "light"])
    if dark:
        background = QColor("#141821")
        values = {
            "accent": base,
            "accent_hover": base.lighter(110),
            "accent_pressed": base.darker(115),
            "accent_disabled_bg": _mix(base, background, 0.35),
            "accent_soft": _mix(base, background, 0.15),
            "accent_soft2": _mix(base, background, 0.28),
            "accent_border": _mix(base, background, 0.42),
            "accent_border_hover": _mix(base, background, 0.55),
            "accent_focus": base.lighter(105),
            "accent_text": base.lighter(130),
            "accent_text_hover": base.lighter(150),
            "accent_selection_text": base.lighter(145),
            "welcome_start": _mix(base, background, 0.18),
            "welcome_end": _mix(base, background, 0.06),
            "welcome_border": _mix(base, background, 0.28),
        }
    else:
        white = QColor("#ffffff")
        values = {
            "accent": base,
            "accent_hover": base.darker(112),
            "accent_pressed": base.darker(128),
            "accent_disabled_bg": _mix(base, white, 0.35),
            "accent_soft": _mix(base, white, 0.10),
            "accent_soft2": _mix(base, white, 0.16),
            "accent_border": _mix(base, white, 0.35),
            "accent_border_hover": _mix(base, white, 0.50),
            "accent_focus": base.lighter(110),
            "accent_text": base.darker(115),
            "accent_text_hover": base.darker(140),
            "accent_selection_text": base.darker(140),
            "welcome_start": _mix(base, white, 0.13),
            "welcome_end": _mix(base, white, 0.04),
            "welcome_border": _mix(base, white, 0.25),
        }
    return {key: value.name() for key, value in values.items()}


def accent_palette(theme: str, accent: str) -> dict:
    values = accent_colors(theme, accent)
    return {
        "Highlight": values["accent_soft2"],
        "HighlightedText": values["accent_selection_text"],
        "Link": values["accent_text"],
    }


def build_accent_qss(theme: str, accent: str) -> str:
    if accent == DEFAULT_ACCENT:
        return ""
    return _ACCENT_QSS.substitute(accent_colors(theme, accent))
