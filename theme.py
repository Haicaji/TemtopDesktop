"""Shared colours for Qt controls, custom painting and table cells."""

from dataclasses import dataclass
from string import Template

from PyQt5.QtGui import QColor, QPalette

from quality import FAIR, GOOD, HIGH, LOW, POOR, UNRATED


@dataclass(frozen=True)
class Theme:
    dark: bool
    canvas: str
    surface: str
    inset: str
    border: str
    ink: str
    muted: str
    accent: str
    hover: str
    primary: str
    pressed: str
    warning: str
    danger: str
    danger_bg: str
    disabled: str
    handle: str
    selected: str
    tooltip: str

    def grade(self, level):
        if not self.dark or not level:
            return level
        # Several labels share the same indicator, e.g. 偏低 and 偏干.
        light, ink, tint = DARK_GRADES[level.light]
        return level._replace(light=light, ink=ink, tint=tint)

    def palette(self):
        palette = QPalette()
        for role, color in (
            (QPalette.Window, self.canvas), (QPalette.WindowText, self.ink),
            (QPalette.Base, self.surface), (QPalette.AlternateBase, self.inset),
            (QPalette.Text, self.ink), (QPalette.Button, self.surface),
            (QPalette.ButtonText, self.ink), (QPalette.Highlight, self.primary),
            (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, self.tooltip),
            (QPalette.ToolTipText, "#ffffff"),
        ):
            palette.setColor(role, QColor(color))
        for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
            palette.setColor(QPalette.Disabled, role, QColor(self.disabled))
        return palette

    def stylesheet(self):
        return STYLE.substitute(vars(self))


LIGHT = Theme(
    dark=False, canvas="#f3f7f8", surface="#ffffff", inset="#edf3f4",
    border="#dbe5e7", ink="#152e36", muted="#526c76",
    accent="#007469", hover="#e5f3ef", primary="#006f65", pressed="#005d56",
    warning="#995314", danger="#af2939", danger_bg="#feecec", disabled="#738990",
    handle="#779c9d", selected="#d7f0ed", tooltip="#18353d",
)
DARK = Theme(
    dark=True, canvas="#0f161d", surface="#19232d", inset="#212f3b",
    border="#30404c", ink="#e3eef4", muted="#a4b9c6",
    accent="#62dec5", hover="#243f43", primary="#087869", pressed="#006659",
    warning="#f4b976", danger="#ff939f", danger_bg="#502b37", disabled="#8399a8",
    handle="#7c9ca8", selected="#214b50", tooltip="#314854",
)
DARK_GRADES = {
    GOOD.light: ("#a0d66c", "#c2ed97", "#253f32"),
    FAIR.light: ("#f5cd59", "#ffe492", "#463c21"),
    POOR.light: ("#ff747e", "#ffb2b8", "#502933"),
    LOW.light: ("#69bbff", "#a9d8ff", "#203d57"),
    HIGH.light: ("#ffac55", "#ffce99", "#49331f"),
    UNRATED.light: ("#98b1bf", "#d1dfe6", "#32414c"),
}


def theme_for(widget):
    while widget.parentWidget() is not None:
        widget = widget.parentWidget()
    return getattr(widget, "theme", LIGHT)


STYLE = Template("""
QWidget#window { background: $canvas; }
QDialog { background: $canvas; border: 1px solid $border; }
QDialog#guide { background: $surface; }
QWidget#window > QWidget#header { background: $surface; }
QLabel { background: transparent; color: $ink; }
QLabel#muted { color: $muted; }
QWidget#history { background: $surface; border-radius: 15px; }
QPushButton { background: transparent; color: $ink; border: 1px solid transparent;
              border-radius: 8px; padding: 0 10px; font-size: 13px; }
QPushButton:hover { background: $hover; color: $accent; }
QPushButton:disabled { color: $disabled; }
QPushButton#primary { background: $primary; color: white; padding: 0 13px; }
QPushButton#primary:hover { background: $pressed; }
QPushButton#primary:disabled { background: $inset; color: $disabled; }
QPushButton#flat { padding: 0 4px; }
QPushButton#period { color: $muted; padding: 0 12px; }
QPushButton#period:checked { background: $selected; color: $accent; font-weight: bold; }
QPushButton#flat:disabled { color: $muted; }
QPushButton:focus, QComboBox:focus, QDateEdit:focus { background: $selected; }
QPushButton#period:checked:focus { border-color: $accent; }
QPushButton#primary:focus { border-color: $ink; }
QPushButton:pressed { padding-top: 2px; }
QToolTip { color: white; background: $tooltip; padding: 5px; border: none; }
QTableView { color: $ink; background: $surface; alternate-background-color: $inset;
             border: none; selection-background-color: $selected; selection-color: $ink; }
QHeaderView::section { background: $inset; color: $muted; border: none; }
QComboBox, QDateEdit { padding: 5px 8px; background: $inset; color: $ink;
                       border: 1px solid transparent; border-radius: 7px; }
QComboBox:hover, QDateEdit:hover { background: $hover; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView, QCalendarWidget QMenu { background: $surface; color: $ink;
              selection-color: $ink; selection-background-color: $selected; }
QCalendarWidget QWidget#qt_calendar_navigationbar, QCalendarWidget QToolButton {
    background: $inset; color: $ink; }
QCalendarWidget QToolButton:hover { background: $hover; }
QCalendarWidget QAbstractItemView { background: $surface; color: $ink; }
QScrollBar:vertical { background: $inset; width: 12px; }
QScrollBar::handle:vertical { background: $handle; border-radius: 5px; min-height: 25px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar#timeline:horizontal { background: $inset; height: 10px; border-radius: 5px; }
QScrollBar#timeline::handle:horizontal { background: $handle; min-width: 30px; border-radius: 5px; }
QScrollBar#timeline::handle:horizontal:hover, QScrollBar#timeline::handle:horizontal:pressed,
QScrollBar#timeline::handle:horizontal:focus { background: $accent; }
QScrollBar#timeline::handle:horizontal:disabled { background: $border; }
QScrollBar#timeline::add-line:horizontal, QScrollBar#timeline::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""")
