"""Frameless Qt windows. The OS still handles dragging and resizing."""

from PyQt5.QtCore import QEvent, QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QMenu, QWidget

from charts import font, icon
from i18n import ZH
from theme import theme_for


class CompactMenu(QMenu):
    """Use Qt's action handling for pointer, keyboard and screen-edge placement."""
    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoMouseReplay)
        self.setFixedWidth(121)
        self.setFont(font(12))
        self.setStyleSheet("""
            QMenu { background: transparent; border: none; padding: 4px; }
            QMenu::item { font-size: 12px; padding: 4px 9px 4px 26px; }
            QMenu::separator { height: 5px; }
        """)

    def entry(self, glyph, text, handler, *, danger=False):
        action = self.addAction(text, handler)
        action.setData((glyph, danger))
        action.setProperty("source", text)
        return action

    def retranslate(self, t):
        for action in self.actions():
            if not action.isSeparator():
                action.setText(t(action.property("source")))
        self.setFixedWidth(max(121, self.sizeHint().width()))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        theme = theme_for(self)
        p.setBrush(QColor(theme.surface))
        p.setPen(QColor(theme.border))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
        p.setFont(font(12))
        for action in self.actions():
            if not action.isVisible():
                continue
            r = self.actionGeometry(action)
            cy = r.center().y()
            if action.isSeparator():
                p.setPen(QColor(theme.border))
                p.drawLine(11, cy, self.width()-11, cy)
                continue
            glyph, danger = action.data()
            hover = self.activeAction() == action and action.isEnabled()
            if hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.danger_bg if danger else theme.hover))
                p.drawRoundedRect(QRectF(4, r.y(), self.width()-8, r.height()), 5, 5)
            color = theme.danger if danger else theme.accent if hover else theme.ink
            if not action.isEnabled():
                color = theme.disabled
            icon(glyph, color).paint(p, 13, cy-7, 15, 15)
            p.setPen(QColor(color))
            p.drawText(QRectF(36, r.y(), self.width()-41, r.height()),
                       Qt.AlignVCenter | Qt.AlignLeft, action.text())


class CaptionButton(QAbstractButton):
    def __init__(self, action, title, callback):
        super().__init__()
        self.action = action
        self.setFixedSize(37, 32)
        self.setFocusPolicy(Qt.TabFocus)
        self.describe(title)
        self.clicked.connect(callback)

    def describe(self, title):
        self.setToolTip(title)
        self.setAccessibleName(title)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hover = self.underMouse() or self.isDown()
        theme = theme_for(self)
        close = self.action == "close"
        if hover:
            bg = ("#b52636" if self.isDown() else "#d63c49") if close else (
                theme.selected if self.isDown() else theme.hover)
            p.setBrush(QColor(bg))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 0, -1, 0), 8, 8)
        elif self.hasFocus() and self.property("viaTab"):
            p.setPen(QPen(QColor("#68bdad"), 1.4))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 1, -2, -1), 8, 8)
        p.translate(self.width()/2, self.height()/2 + (1 if self.isDown() else 0))
        p.setPen(QPen(QColor("white" if close and hover else theme.ink), 1.45,
                      Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if close:
            p.drawLine(-5, -5, 5, 5)
            p.drawLine(-5, 5, 5, -5)
        elif self.action == "minimize":
            p.drawLine(-6, 2, 6, 2)
        elif self.action == "maximize" and self.window().isMaximized():
            p.drawRoundedRect(QRectF(-6, -3, 9, 9), 1.5, 1.5)
            p.drawLine(-3, -6, 6, -6)
            p.drawLine(6, -6, 6, 3)
        elif self.action == "maximize":
            p.drawRoundedRect(QRectF(-5.5, -5.5, 11, 11), 1.5, 1.5)

    def focusInEvent(self, event):
        self.setProperty("viaTab", event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason))
        super().focusInEvent(event)


class Grip(QWidget):
    def __init__(self, parent, edges, cursor):
        super().__init__(parent)
        self.edges = edges
        self.setCursor(cursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemResize(Qt.Edges(self.edges))


class TitleBar(QWidget):
    def __init__(self, owner, main=False, resizable=True):
        super().__init__(owner)
        owner.setWindowFlags(owner.windowFlags() | Qt.FramelessWindowHint)
        self.main = main
        self.t = ZH
        self.setObjectName("header")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedHeight(56 if main else 44)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(22 if main else 0, 0, 11 if main else 0, 0)
        self.row.setSpacing(7)
        self.grips = []
        if resizable:
            left, right, top, bottom = Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge
            self.grips = [Grip(owner, e, c) for e, c in (
                (left, Qt.SizeHorCursor), (right, Qt.SizeHorCursor),
                (top, Qt.SizeVerCursor), (bottom, Qt.SizeVerCursor),
                (left | top, Qt.SizeFDiagCursor), (right | top, Qt.SizeBDiagCursor),
                (left | bottom, Qt.SizeBDiagCursor), (right | bottom, Qt.SizeFDiagCursor))]
        owner.installEventFilter(self)
        if not main:
            title = QLabel(owner.windowTitle())
            owner.windowTitleChanged.connect(title.setText)
            title.setFont(font(16, 63))
            self.row.addWidget(title)
            self.row.addStretch()
            self.add_controls()

    def add_controls(self):
        controls = QHBoxLayout()
        controls.setSpacing(1)
        owner = self.window()
        if self.main:
            self.minimum = CaptionButton("minimize", "最小化", owner.showMinimized)
            self.maximum = CaptionButton("maximize", "最大化", self.maximize)
            controls.addWidget(self.minimum)
            controls.addWidget(self.maximum)
        self.dismiss = CaptionButton("close", "关闭", owner.close)
        controls.addWidget(self.dismiss)
        self.row.addLayout(controls)

    def retranslate(self, t, tray=False):
        self.t = t
        if self.main:
            self.minimum.describe(t("最小化"))
            self.maximum.describe(t("还原" if self.window().isMaximized() else "最大化"))
        self.dismiss.describe(t("收至托盘或退出程序" if tray else "关闭"))

    def maximize(self):
        w = self.window()
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if self.main and event.button() == Qt.LeftButton:
            self.maximize()

    def eventFilter(self, owner, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.WindowStateChange):
            if self.main and hasattr(self, "maximum"):
                self.maximum.describe(self.t("还原" if owner.isMaximized() else "最大化"))
                self.maximum.update()
            w, h, e, c = owner.width(), owner.height(), 5, 9
            regions = [(0,c,e,h-2*c), (w-e,c,e,h-2*c), (c,0,w-2*c,e), (c,h-e,w-2*c,e),
                       (0,0,c,c), (w-c,0,c,c), (0,h-c,c,c), (w-c,h-c,c,c)]
            for grip, region in zip(self.grips, regions):
                grip.setGeometry(*region)
                grip.setVisible(not owner.isMaximized())
                grip.raise_()
        return False
