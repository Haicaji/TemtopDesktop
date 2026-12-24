"""Selectable sensors, minute history and trend inspection for the Qt window."""

from bisect import bisect_left
from datetime import datetime
import math
from typing import NamedTuple

from PyQt5.QtCore import Qt, QRectF, QPointF, QSignalBlocker, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QAbstractButton, QScrollBar, QWidget
import qtawesome as qta

from i18n import ZH
from measurements import Sample
from quality import grade, legend, season
from theme import LIGHT, theme_for


class Metric(NamedTuple):
    key: str
    title: str
    unit: str
    glyph: str
    color: str
    dark_color: str
    digits: int = 0

    def stroke(self, theme):
        return self.dark_color if theme.dark else self.color

    def value(self, sample):
        return getattr(sample.reading, self.key)

    def text(self, sample):
        return f"{self.value(sample):.{self.digits}f}" if sample else "—"


METRICS = (
    Metric("pm25", "PM2.5", "µg/m³", "circles-three", "#008579", "#58d6bb", 1),
    Metric("co2", "CO₂", "ppm", "cloud", "#3177bf", "#76b6ff"),
    Metric("aqi", "空气质量指数", "AQI", "gauge", "#be701d", "#f5b761"),
    Metric("tvoc", "TVOC", "原始值", "flask", "#8260b5", "#bb9cf6"),
    Metric("temperature", "温度", "°C", "thermometer", "#cd6041", "#ff967d", 1),
    Metric("humidity", "相对湿度", "%", "drop", "#147fa1", "#64c8ee"),
)


def font(size, weight=QFont.Normal, family="Microsoft YaHei UI"):
    result = QFont(family)
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def icon(glyph, color=LIGHT.ink):
    return qta.icon("ph." + glyph, color=color, color_disabled="#94a6ac")


def translucent(color, alpha):
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def clock(timestamp, pattern="%H:%M:%S"):
    return datetime.fromtimestamp(timestamp).strftime(pattern)


def visible_indices(times, values, start, span, width):
    """Keep per-pixel extremes in time order, splitting at missing minutes."""
    if len(times) <= width * 2:
        return range(len(times))
    result = {0, len(times)-1}
    column = low = high = 0
    for i, minute in enumerate(times):
        x = (minute - start) * width // span
        gap = i > 0 and minute > times[i-1] + 1
        if x != column or gap:
            result.update((low, high))
            if gap:
                result.update((i-1, i))
            column, low, high = x, i, i
        elif values[i] < values[low]:
            low = i
        elif values[i] > values[high]:
            high = i
    result.update((low, high))
    return sorted(result)


def plot(p, points, floor, color, miniature=False, gap=1, dots=False, rim="white"):
    """Split at missing minutes so outages stay visible even on flat series."""
    if not points:
        return
    # Filling a dense, jagged path dominates interactive repaint time.
    dense = len(points) > 500
    path = QPainterPath()
    area = None if dense else QPainterPath()
    singles = []
    for i, (minute, point) in enumerate(points):
        start = i == 0 or minute - points[i - 1][0] > gap
        end = i == len(points) - 1 or points[i + 1][0] - minute > gap
        if start:
            path.moveTo(point)
            if area is not None:
                area.moveTo(point.x(), floor)
            if end:
                singles.append(point)
        else:
            path.lineTo(point)
        if area is not None:
            area.lineTo(point)
            if end:
                area.lineTo(point.x(), floor)
                area.closeSubpath()
    if area is not None:
        shade = QLinearGradient(0, min(pt.y() for _, pt in points), 0, floor)
        shade.setColorAt(0, translucent(color, 47))
        shade.setColorAt(1, translucent(color, 2))
        p.fillPath(area, shade)
    p.setBrush(Qt.NoBrush)
    width = 1.7 if miniature else 1.0 if dense else 2.4
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    if dots:
        p.setPen(QPen(QColor(rim), 1.3))
        for _, dot in points:
            p.drawEllipse(dot, 3.6, 3.6)
    else:
        for dot in singles:
            p.drawEllipse(dot, 2.5, 2.5)
    last = points[-1][1]
    if miniature:
        p.drawEllipse(last, 2.7, 2.7)
    else:
        p.setBrush(translucent(color, 34))
        p.drawEllipse(last, 9, 9)
        p.setPen(QPen(QColor(rim), 2))
        p.setBrush(QColor(color))
        p.drawEllipse(last, 5, 5)


class SensorCard(QAbstractButton):
    def __init__(self, metric: Metric):
        super().__init__()
        self.metric = metric
        self.t = ZH
        self.value = "—"
        self.grade = None
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(218, 90)
        self.setAccessibleName(metric.title)
        self.icons = {dark: icon(metric.glyph, color) for dark, color in
                      [(False, metric.color), (True, metric.dark_color)]}
        self.on_icon = icon(metric.glyph, "#99f3db")
        self.values = []
        self.end = 0

    def set_reading(self, sample, mode="自动", t=ZH):
        self.t = t
        self.setAccessibleName(t(self.metric.title))
        self.value = self.metric.text(sample)
        self.grade = grade(self.metric.key, self.metric.value(sample), sample.timestamp, mode) if sample else None
        quality = t(self.grade.label) if self.grade else ""
        self.setAccessibleDescription(f"{self.value} {t(self.metric.unit)} {quality}")
        self.setToolTip(t("查看{}历史趋势 · 小图显示最近 15 分钟", t(self.metric.title)) + "\n"
                        + legend(self.metric.key, sample.timestamp if sample else None, mode, t))
        self.update()

    def set_series(self, samples, end):
        self.end = end
        self.values = [(s.minute, self.metric.value(s)) for s in samples if s.minute > end-15]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        active = self.isChecked()
        theme = theme_for(self)
        w, h = r.width(), r.height()
        border = theme.accent if self.underMouse() else theme.border
        if active:
            bg = QLinearGradient(0, 0, w, h)
            bg.setColorAt(0, QColor("#123f43" if theme.dark else "#064f50"))
            bg.setColorAt(1, QColor("#125e57" if theme.dark else "#00786b"))
            p.setBrush(bg)
            p.setPen(QPen(QColor("#35897e"), 1) if theme.dark else Qt.NoPen)
        else:
            p.setBrush(QColor(theme.surface))
            p.setPen(QPen(QColor(border), 1))
        p.drawRoundedRect(r, 15, 15)
        if self.hasFocus() and self.focusPolicy() != Qt.NoFocus and self.window().focusWidget() is self:
            if self.property("keyboardFocus"):
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#42baa5"), 2))
                p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 12, 12)

        pad = 19 if w >= 270 else 15
        top = int((h - 72) / 2)
        (self.on_icon if active else self.icons[theme.dark]).paint(p, pad, top, 21, 21)
        p.setPen(QColor("#dffff8" if active else theme.muted))
        title = self.t(self.metric.title)
        p.setFont(font(14 if w < 270 else 15, QFont.DemiBold))
        p.drawText(QRectF(pad+28, top-2, w-55, 25), Qt.AlignVCenter, title)
        if self.grade:
            level = theme.grade(self.grade)
            p.setFont(font(13, QFont.DemiBold))
            rating = self.t(level.label)
            width = 33 + p.fontMetrics().horizontalAdvance(rating)
            badge = QRectF(w-pad-width+2, top-2, width, 25)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(level.tint))
            p.drawRoundedRect(badge, 9, 9)
            p.setBrush(QColor(level.light))
            p.drawEllipse(QPointF(badge.left()+12, badge.center().y()), 4.6, 4.6)
            p.setPen(QColor(level.ink))
            p.drawText(badge.adjusted(21, -1, -5, 0), Qt.AlignVCenter, rating)
        p.setFont(font(36 if h >= 100 else 32, QFont.DemiBold, "Segoe UI"))
        p.setPen(QColor("white" if active else theme.ink))
        base = top + 66
        p.drawText(pad, base, self.value)
        unit_x = pad + p.fontMetrics().horizontalAdvance(self.value) + 8
        p.setFont(font(13, QFont.Medium))
        p.setPen(QColor("#b7e4de" if active else theme.muted))
        unit = self.t(self.metric.unit)
        p.drawText(unit_x, base - 1, unit)
        left = max(unit_x + p.fontMetrics().horizontalAdvance(unit) + 12, w * 0.57)
        if self.values and w - left > 58:
            lo = min(v for _, v in self.values)
            hi = max(v for _, v in self.values)
            def y(v):
                return base-15 if hi == lo else base - 3 - (v-lo)/(hi-lo)*27
            pts = [(m, QPointF(w-pad - (self.end-m)*(w-pad-left)/14, y(v)))
                   for m, v in self.values]
            plot(p, pts, base+3, "#87f3ce" if active else self.metric.stroke(theme), True)

    def focusInEvent(self, event):
        self.setProperty("keyboardFocus", event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason))
        super().focusInEvent(event)


class TimeAxis(QScrollBar):
    """A fixed-width time window. Only the rightmost position follows now."""

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setObjectName("timeline")
        self.setAccessibleName("滑动时间轴")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setRange(0, 0)
        self.origin = 0

    @property
    def following(self):
        return self.value() == self.maximum()

    @property
    def end(self):
        return self.origin + self.value()

    def seek(self, end):
        self.setValue(end - self.origin)

    def configure(self, first, now, span, reset=False):
        target = now if reset or self.following else self.end
        with QSignalBlocker(self):
            self.origin = min(now, first + span) if first is not None else now
            self.setRange(0, now - self.origin)
            self.setPageStep(span + 1)
            self.seek(target)
            self.setEnabled(self.maximum() > 0)


class Trend(QWidget):
    seek = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(112)
        self.cursor_x = None
        self.drag = None
        self.can_pan = False
        self.wheel_delta = 0
        self.samples = []
        self.metric = METRICS[0]
        self.start, self.end = 0, 14
        self.seconds = False
        self.mode = "自动"
        self.t = ZH

    def set_series(self, metric, samples: list[Sample], start, end, seconds=False, can_pan=False):
        self.metric, self.samples = metric, samples
        self.times = [s.timestamp if seconds else s.minute for s in samples]
        self.values = [metric.value(s) for s in samples]
        self.start, self.end = start, end
        self.seconds = seconds
        self.can_pan = can_pan
        if self.drag is None:
            self.setCursor(Qt.OpenHandCursor if can_pan else
                           Qt.CrossCursor if samples else Qt.ArrowCursor)
        self.update()

    def plot_frame(self):
        return QRectF(51, 14, self.width()-85, self.height()-48)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.can_pan:
            self.drag = (event.x(), self.end)
            self.cursor_x = None
            self.setCursor(Qt.ClosedHandCursor)
            self.update()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            start_x, end = self.drag
            delta = (start_x - event.x()) / self.plot_frame().width()
            self.seek.emit(end + round(delta * (self.end - self.start)))
            return
        self.cursor_x = event.x()
        self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and event.button() == Qt.LeftButton:
            self.drag = None
            self.setCursor(Qt.OpenHandCursor)
            self.update()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if not self.can_pan:
            event.ignore()
            return
        delta = event.angleDelta()
        self.wheel_delta += delta.y() or delta.x()
        steps = int(self.wheel_delta / 120)
        self.wheel_delta -= 120 * steps
        if steps:
            self.seek.emit(self.end - steps * max(1, round((self.end-self.start)/8)))
        event.accept()

    def leaveEvent(self, event):
        self.cursor_x = None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        theme = theme_for(self)
        frame = self.plot_frame()
        span = self.end-self.start

        def x(m):
            return frame.left() + (m-self.start) / span * frame.width()

        p.setPen(QColor(theme.muted))
        p.setFont(font(12, QFont.Normal, "Segoe UI"))
        ticks = 6 if self.seconds else 14 if span == 14 else 5
        for i in range(ticks+1):
            m = self.start + round(span * i / ticks)
            label = (clock(m, "%H:%M:%S") if self.seconds else
                     clock(m*60, "%m/%d" if span > 1440 else "%H:%M"))
            p.drawText(QRectF(x(m)-32, frame.bottom()+10, 64, 20), Qt.AlignCenter, label)
        if not self.samples:
            p.setFont(font(14))
            empty = ("这一分钟没有推送，可在「历史记录 → 逐条推送」回看"
                     if self.seconds else "这段时间还没有记录")
            p.drawText(frame, Qt.AlignCenter, self.t(empty))
            return
        metric = self.metric
        color = metric.stroke(theme)
        values = self.values
        low, high = min(values), max(values)
        divisions = 4 if self.height() >= 195 else 3
        raw = max(10 ** -metric.digits, (high-low) / (divisions - 1))
        power = 10 ** math.floor(math.log10(raw))
        step = next(n*power for n in (1, 2, 5, 10) if n*power >= raw)
        bottom = math.floor(((low+high)/step-divisions)/2 + 0.5)*step
        if low >= 0:
            bottom = max(0, bottom)
        top = bottom + step * divisions
        def y(v):
            return frame.bottom() - (v-bottom)/(top-bottom) * frame.height()
        for i in range(divisions+1):
            v = bottom + i*step
            p.setPen(QPen(QColor(theme.border), 1, Qt.DashLine))
            p.drawLine(QPointF(frame.left(), y(v)), QPointF(frame.right(), y(v)))
            p.setPen(QColor(theme.muted))
            p.drawText(QRectF(0, y(v)-11, 40, 22), Qt.AlignRight | Qt.AlignVCenter,
                       f"{v:.{metric.digits}f}")
        times = self.times
        indices = visible_indices(times, values, self.start, span, int(frame.width()))
        # minute - original index stays constant within a continuous run,
        # even when intermediate points have been omitted from the drawing.
        points = []
        run = 0
        for i in indices:
            if self.seconds:
                if i and (self.samples[i].stream_start or times[i] - times[i-1] > 40):
                    run += 1
            else:
                run = times[i] - i
            points.append((run, QPointF(x(times[i]), y(values[i]))))
        plot(p, points, frame.bottom(), color, rim=theme.surface, gap=0,
             dots=self.seconds or span <= 59)
        if self.cursor_x is None:
            return
        target = self.start + (self.cursor_x-frame.left()) * span / frame.width()
        index = min(bisect_left(times, target), len(times)-1)
        if index and target-times[index-1] <= times[index]-target:
            index -= 1
        point = QPointF(x(times[index]), y(values[index]))
        if abs(self.cursor_x-point.x()) > max(10, frame.width()/span * 0.65):
            return
        p.setPen(QPen(QColor(color), 1, Qt.DashLine))
        p.drawLine(QPointF(point.x(), frame.top()), QPointF(point.x(), frame.bottom()))
        p.setPen(QPen(QColor(theme.surface), 2))
        p.setBrush(QColor(color))
        p.drawEllipse(point, 5, 5)
        sample = self.samples[index]
        text = f"{clock(sample.timestamp, '%m/%d %H:%M:%S')}    {metric.text(sample)} {self.t(metric.unit)}"
        level = grade(metric.key, metric.value(sample), sample.timestamp, self.mode)
        if level:
            text += "  " + self.t(level.label)
            if metric.key in ("temperature", "humidity"):
                text += " · " + self.t(season(sample.timestamp, self.mode))
        if not self.seconds:
            text += "    " + self.t(sample.source)
        p.setFont(font(13, QFont.Medium))
        width = p.fontMetrics().horizontalAdvance(text) + 26
        left = min(max(0, point.x()-width/2), self.width()-width)
        box = QRectF(left, point.y()+12 if point.y() < 54 else point.y()-48, width, 35)
        p.setBrush(QColor(theme.tooltip))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(box, 7, 7)
        p.setPen(Qt.white)
        p.drawText(box, Qt.AlignCenter, text)
