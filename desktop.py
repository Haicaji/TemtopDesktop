"""Windows desktop monitor. Bluetooth work stays off the Qt GUI thread."""

import asyncio
from bisect import bisect_left, bisect_right
import logging
from pathlib import Path
import sqlite3
import time

from PyQt5.QtCore import Qt, QThread, QTimer, QSize, QSettings, QPoint, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QSystemTrayIcon, QToolTip, QVBoxLayout, QWidget, QSizePolicy,
)

from charts import METRICS, SensorCard, TimeAxis, Trend, clock, font, icon
from collector import collect
from device_history import HistorySync
from i18n import EN, ZH, TIMELINE_HELP, language
from measurements import History
from records import RecordsDialog
from quality import CLIMATE, MODES, MONTHS, GRADES, NAMES, RANGES, format_range, season
from theme import DARK, LIGHT
from window_frame import CompactMenu, TitleBar

logger = logging.getLogger(__name__)


class Radio(QThread):
    status = pyqtSignal(str, object)
    received = pyqtSignal(object, bool)
    sync_state = pyqtSignal(object, bool)

    def run(self):
        try:
            asyncio.run(self.monitor())
        except asyncio.CancelledError:
            pass
        except Exception:
            logging.exception("监测中断")
            self.status.emit("error", "无法开始采集，请检查数据库或日志")

    async def monitor(self):
        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.sync = HistorySync(self.history, self.sync_state.emit)
        if not self.isInterruptionRequested():
            await collect(self.history, self.status.emit, self.received.emit, self.sync)

    def stop(self):
        if self.isInterruptionRequested():
            return
        self.requestInterruption()
        try:
            self.loop.call_soon_threadsafe(self.task.cancel)
        except (AttributeError, RuntimeError):
            # Starting up or already disconnected.
            pass


def label(text="", size=13, role="", bold=False):
    widget = QLabel(text)
    if text:
        widget.setProperty("sourceText", text)
    widget.setTextFormat(Qt.PlainText)
    widget.setFont(font(size, 63 if bold else 50))
    if role:
        widget.setObjectName(role)
    return widget


def line(height=20):
    bar = QFrame()
    bar.setFixedSize(1, height)
    bar.setObjectName("separator")
    return bar


def button(text, glyph, callback, primary=False):
    btn = QPushButton(" " + text if text else "")
    if text:
        btn.setProperty("sourceText", text)
    btn.setProperty("glyph", glyph)
    btn.setIconSize(QSize(18, 18))
    btn.setFixedHeight(36)
    btn.setCursor(Qt.PointingHandCursor)
    btn.clicked.connect(callback)
    if primary:
        btn.setObjectName("primary")
    return btn


class QualityGuide(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("guide")
        self.setFixedWidth(565)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 4, 22, 18)
        box.setSpacing(9)
        self.bar = TitleBar(self, resizable=False)
        box.addWidget(self.bar)
        box.addWidget(label("M10+ 三色指示灯", 15, bold=True))
        grid = QGridLayout()
        grid.setSpacing(7)
        grid.addWidget(label("指标", 14, "muted"), 0, 0)
        self.levels = []
        for col, level in enumerate(GRADES, 1):
            text = label(level.label, 14, bold=True)
            text.setAlignment(Qt.AlignCenter)
            text.setMinimumHeight(34)
            self.levels.append(text)
            grid.addWidget(text, 0, col)
            grid.setColumnStretch(col, 1)
        for row, (key, name) in enumerate(NAMES.items(), 1):
            unit = {"pm25": " (µg/m³)", "co2": " (ppm)"}.get(key, "")
            grid.addWidget(label(name + unit, 14, bold=True), row, 0)
            for col, bounds in enumerate(RANGES[key], 1):
                text = label(format_range(*bounds), 14)
                text.setAlignment(Qt.AlignCenter)
                text.setMinimumHeight(30)
                grid.addWidget(text, row, col)
        box.addLayout(grid)
        box.addWidget(label("TVOC 使用仪器原始值。超出表中范围时显示“未分级”。", 13, "muted"))
        row = QHBoxLayout()
        row.addWidget(label("温湿度分级", 15, bold=True))
        row.addStretch()
        row.addWidget(label("适用季节", 13, "muted"))
        self.mode = QComboBox()
        for mode in MODES:
            self.mode.addItem(mode, mode)
        self.mode.setCurrentIndex(self.mode.findData(parent.climate_mode))
        self.mode.setFixedSize(130, 32)
        self.mode.currentIndexChanged.connect(lambda: parent.change_mode(self.mode.currentData()))
        row.addWidget(self.mode)
        box.addLayout(row)
        climate = QGridLayout()
        for col, title in enumerate(("季节", "自动匹配月份", "温度", "相对湿度")):
            climate.addWidget(label(title, 13, "muted"), 0, col)
        for i, (name, limits) in enumerate(CLIMATE.items(), 1):
            cells = (name, MONTHS[name], format_range(*limits["temperature"]) + " °C",
                     format_range(*limits["humidity"]) + "%")
            for col, cell in enumerate(cells):
                climate.addWidget(label(cell, 14, bold=col == 0), i, col)
        box.addLayout(climate)
        box.addWidget(label("区间含两端。温度分为偏低、范围内、偏高，湿度分为偏干、范围内、偏湿。"))
        box.addWidget(label("冬夏按 GB/T 18883—2022 表 1。春秋默认值借鉴天津生态城住宅设计导则。", 12, "muted"))
        box.addWidget(label("自动模式按记录月份分级。手动选择会同时更新历史与导出标注，原始读数不变。", 12, "muted"))
        for note in self.findChildren(QLabel):
            if len(note.text()) > 20:
                note.setWordWrap(True)

    def retranslate(self, t):
        self.setWindowTitle(t("M10+ 指标分级"))
        self.bar.retranslate(t)
        self.mode.setAccessibleName(t("温湿度分级季节"))
        for i, mode in enumerate(MODES):
            self.mode.setItemText(i, t(mode))
        layout = self.layout()
        layout.invalidate()
        self.setFixedHeight(layout.totalHeightForWidth(self.width()))

    def apply_theme(self, theme):
        self.setPalette(theme.palette())
        for text, grade in zip(self.levels, GRADES):
            level = theme.grade(grade)
            text.setStyleSheet(f"color: {level.ink}; background: {level.tint};"
                               f"border-bottom: 3px solid {level.light}; padding: 5px;")


class Window(QWidget):
    def __init__(self, history: History):
        super().__init__()
        self.setObjectName("window")
        self.setMinimumSize(830, 585)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(screen.width()-54, 1060), min(screen.height()-70, 738))
        self.history = history
        self.settings = QSettings(str(history.path.with_name("settings.ini")), QSettings.IniFormat)
        self.t = language(self.settings)
        self.theme = DARK if self.settings.value("dark", False, type=bool) else LIGHT
        self.climate_mode = self.settings.value("climate", "自动")
        if self.climate_mode not in MODES:
            self.climate_mode = "自动"
        self.dialog = None
        self.syncing = False
        self.sync_message = "正在等待蓝牙连接"
        self.last_saved = self.history.latest()
        self.first_push, self.last_push = self.history.push_bounds()
        self.current = self.last_push or self.last_saved
        self.active = True
        self.quitting = False
        self.worker = None
        self.state, self.message = "scan", "正在启动"
        self.minutes = 15
        self.earliest = None
        self.minute_cache = None
        self.metric = METRICS[0]
        self.tray = None
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        root.addWidget(self.header())
        body = QVBoxLayout()
        body.setContentsMargins(26, 16, 26, 20)
        body.setSpacing(12)
        root.addLayout(body, 1)
        summary = QHBoxLayout()
        self.title = label("", 17, bold=True)
        summary.addWidget(self.title)
        summary.addSpacing(8)
        self.updated = label("", 13, "muted")
        self.updated.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        summary.addWidget(self.updated, 1)
        self.guide = QualityGuide(self)
        self.guide_button = button("分级标准", "info", self.guide.open)
        self.guide_button.setObjectName("flat")
        summary.addWidget(self.guide_button)
        self.records_button = button("历史记录", "clock-counter-clockwise", self.show_records)
        self.toggle = button("暂停采集", "pause-fill", self.toggle_active)
        self.export = button("导出 CSV", "download-simple-bold", lambda: self.save_csv(), True)
        summary.addWidget(self.records_button)
        summary.addWidget(self.toggle)
        summary.addWidget(self.export)
        body.addLayout(summary)
        cards = QGridLayout()
        cards.setSpacing(11)
        self.cards = []
        self.sensors = QButtonGroup(self)
        for i, metric in enumerate(METRICS):
            card = SensorCard(metric)
            card.setMaximumHeight(124)
            cards.addWidget(card, i//3, i%3)
            cards.setColumnStretch(i % 3, 1)
            self.sensors.addButton(card, i)
            self.cards.append(card)
        self.sensors.idClicked.connect(self.select)
        self.cards[0].setChecked(True)
        body.addLayout(cards, 5)
        body.addWidget(self.history_panel(), 7)
        self.apply_theme()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.setup_tray()
        self.apply_language()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.tick()

    def header(self):
        self.bar = TitleBar(self, main=True)
        row = self.bar.row
        mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setStyleSheet("background: #006f65; border-radius: 9px")
        mark.setPixmap(icon("wind-bold", "#ffffff").pixmap(23, 23))
        mark.setAlignment(Qt.AlignCenter)
        row.addWidget(mark)
        brand = label("Temtop")
        brand.setFont(font(21, 75, "Segoe UI"))
        row.addWidget(brand)
        model = label("M10+", role="muted")
        model.setFont(font(16, 63, "Segoe UI"))
        row.addWidget(model)
        row.addSpacing(8)
        row.addWidget(line(23))
        row.addSpacing(4)
        self.bt = QLabel()
        row.addWidget(self.bt)
        self.connection = label()
        row.addWidget(self.connection)
        row.addSpacing(10)
        self.power_icon = QLabel()
        self.power = label("", 13, "muted")
        row.addWidget(self.power_icon)
        row.addWidget(self.power)
        row.addStretch()
        self.clock_icon = QLabel()
        row.addWidget(self.clock_icon)
        row.addWidget(label("逐条保存推送", 13, "muted"))
        row.addSpacing(5)
        self.language_button = button("", "translate", self.toggle_language)
        self.language_button.setObjectName("flat")
        self.language_button.setFixedSize(69, 32)
        row.addWidget(self.language_button)
        self.theme_button = button("", "moon", self.toggle_theme)
        self.theme_button.setFixedSize(34, 32)
        self.theme_button.setObjectName("flat")
        row.addWidget(self.theme_button)
        row.addWidget(line(18))
        self.bar.add_controls()
        return self.bar

    def apply_theme(self):
        theme = self.theme
        self.setPalette(theme.palette())
        self.setStyleSheet(theme.stylesheet())
        self.setWindowIcon(icon("wind-bold", theme.accent))
        self.clock_icon.setPixmap(icon("clock", theme.muted).pixmap(17, 17))
        self.bt.setProperty("status", None)
        self.power.clear()
        self.theme_button.setProperty("glyph", "sun" if theme.dark else "moon")
        self.describe_theme()
        for btn in self.findChildren(QPushButton):
            glyph = btn.property("glyph")
            if glyph:
                color = "white" if btn.objectName() == "primary" else theme.ink
                btn.setIcon(icon(glyph, color))
        self.guide.apply_theme(theme)
        if self.dialog:
            self.dialog.apply_theme(theme)
        if self.tray:
            self.tray.setIcon(self.windowIcon())

    def describe_theme(self):
        title = self.t("切换到浅色模式" if self.theme.dark else "切换到暗色模式")
        self.theme_button.setToolTip(title)
        self.theme_button.setAccessibleName(title)

    def apply_language(self):
        t = self.t
        self.setWindowTitle(t("Temtop M10+  ·  空气质量监测"))
        self.language_button.setText(" 中文" if t == EN else " EN")
        target = "切换到简体中文" if t == EN else "Switch to English"
        self.language_button.setToolTip(target)
        self.language_button.setAccessibleName(target)
        self.describe_theme()
        self.bar.retranslate(t, bool(self.tray))
        for widget in self.findChildren((QLabel, QPushButton)):
            source = widget.property("sourceText")
            if source:
                space = " " if widget.property("glyph") else ""
                widget.setText(space + t(source))
        self.guide.retranslate(t)
        self.chart.t = t
        self.timeline.setAccessibleName(t("滑动时间轴"))
        self.timeline.setToolTip(t(TIMELINE_HELP))
        self.chart_help.setToolTip(t(TIMELINE_HELP))
        for arrow, title in ((self.previous, "上一时段"), (self.next, "下一时段")):
            arrow.setAccessibleName(t(title))
            arrow.setToolTip(t(title))
        self.export.setToolTip(t("导出电脑与仪器合并的分钟记录"))
        self.records_button.setToolTip(t(self.sync_message))
        if self.tray:
            self.close_menu.retranslate(t)
            self.tray_menu.retranslate(t)
        if self.dialog:
            self.dialog.retranslate()
        self.power.clear()
        self.sync_actions()
        self.render_reading()

    def toggle_language(self):
        self.t = ZH if self.t == EN else EN
        self.settings.setValue("language", self.t.code)
        self.settings.sync()
        self.apply_language()
        self.draw_window()
        self.tick()

    def toggle_theme(self):
        self.theme = LIGHT if self.theme.dark else DARK
        self.settings.setValue("dark", self.theme.dark)
        self.settings.sync()
        self.apply_theme()
        self.tick()

    def history_panel(self):
        panel = QWidget()
        panel.setObjectName("history")
        box = QVBoxLayout(panel)
        box.setContentsMargins(21, 13, 21, 12)
        box.setSpacing(6)
        top = QHBoxLayout()
        self.chart_title = label("", 17, bold=True)
        self.unit = label("", 13, "muted")
        top.addWidget(self.chart_title)
        top.addSpacing(4)
        top.addWidget(self.unit)
        self.chart_help = button("操作说明", "question", self.show_timeline_help)
        self.chart_help.setObjectName("flat")
        self.chart_help.setFixedHeight(28)
        self.chart_help.setIconSize(QSize(16, 16))
        top.addWidget(self.chart_help)
        top.addStretch()
        selector = QWidget()
        selector.setObjectName("range")
        buttons = QHBoxLayout(selector)
        buttons.setContentsMargins(3, 3, 3, 3)
        buttons.setSpacing(2)
        self.ranges = QButtonGroup(self)
        for n, title in [(1, "1 分钟"), (15, "15 分钟"), (60, "1 小时"), (360, "6 小时"),
                         (1440, "24 小时"), (10080, "7 天")]:
            btn = QPushButton(title)
            btn.setProperty("sourceText", title)
            btn.setObjectName("period")
            btn.setCheckable(True)
            btn.setChecked(n == self.minutes)
            btn.setFixedHeight(29)
            btn.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(btn)
            self.ranges.addButton(btn, n)
        self.ranges.idClicked.connect(self.set_period)
        top.addWidget(selector)
        box.addLayout(top)
        self.chart = Trend()
        box.addWidget(self.chart, 1)
        nav = QHBoxLayout()
        self.interval = label("", 13, "muted")
        self.interval.setMinimumWidth(185)
        nav.addWidget(self.interval)
        self.timeline = TimeAxis()
        self.timeline_hint = label("", 12, "muted")
        self.timeline_hint.setAlignment(Qt.AlignCenter)
        self.timeline.valueChanged.connect(self.draw_window)
        self.chart.seek.connect(self.timeline.seek)
        self.previous = button("", "caret-left", lambda: self.shift_page(-1))
        self.next = button("", "caret-right", lambda: self.shift_page(1))
        for arrow in (self.previous, self.next):
            arrow.setObjectName("flat")
            arrow.setFixedSize(28, 26)
            arrow.setIconSize(QSize(15, 15))
        nav.addWidget(self.previous)
        nav.addWidget(self.timeline, 1)
        nav.addWidget(self.timeline_hint, 1)
        nav.addWidget(self.next)
        self.latest = button("回到最新", "skip-forward", lambda: self.timeline.setValue(self.timeline.maximum()))
        self.latest.setObjectName("flat")
        self.latest.setFixedSize(94, 26)
        self.latest.setIconSize(QSize(16, 16))
        nav.addWidget(self.latest)
        box.addLayout(nav)
        stats = QHBoxLayout()
        stats.setSpacing(9)
        self.summary = []
        for title in ["最低", "平均", "最高"]:
            stats.addWidget(label(title, 13, "muted"))
            value = label("", 15, bold=True)
            self.summary.append(value)
            stats.addWidget(value)
            stats.addSpacing(16)
        stats.addStretch()
        self.saved = label("", 13, "muted")
        stats.addWidget(self.saved)
        box.addLayout(stats)
        return panel

    def show_timeline_help(self):
        btn = self.chart_help
        QToolTip.showText(btn.mapToGlobal(QPoint(0, btn.height())), self.t(TIMELINE_HELP), btn)

    def setup_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.close_menu = CompactMenu(self)
        self.close_menu.entry("tray", "收至托盘", self.to_tray)
        self.close_menu.entry("power", "退出程序", self.exit_app, danger=True)
        self.tray_menu = CompactMenu(self)
        self.tray_menu.entry("app-window", "显示窗口", self.restore)
        self.tray_action = self.tray_menu.entry("pause", "暂停采集", self.toggle_active)
        self.tray_menu.addSeparator()
        self.tray_menu.entry("power", "退出程序", self.exit_app, danger=True)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_click)
        self.tray.show()

    def to_tray(self):
        if self.dialog:
            self.dialog.hide()
        self.guide.hide()
        self.hide()
        logger.info("已收至托盘，采集状态=%s", self.state)

    def tray_click(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.restore()

    def restore(self):
        if self.quitting:
            return
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def change_mode(self, selection):
        self.climate_mode = selection
        self.settings.setValue("climate", selection)
        self.settings.sync()
        self.render_reading()
        self.refresh()

    def select(self, index):
        self.metric = METRICS[index]
        self.draw_window()

    def set_period(self, minutes):
        reset = (self.minutes == 1) != (minutes == 1)
        self.minutes = minutes
        self.configure_axis(reset)

    def review_record(self, timestamp, is_push):
        minutes = 1 if is_push else 15
        self.ranges.button(minutes).setChecked(True)
        self.set_period(minutes)
        self.timeline.seek(timestamp + 30 if is_push else timestamp // 60 + 7)
        self.restore()

    def shift_page(self, direction):
        self.timeline.setValue(self.timeline.value() + direction * self.timeline.pageStep())

    def refresh(self):
        self.end = int(time.time()) // 60
        self.minute_cache = None
        try:
            self.earliest = self.history.first_minute()
            rows = self.history.recent(self.end - 14, self.end)
        except sqlite3.Error:
            logging.exception("读取历史记录失败")
            self.saved.setText(self.t("读取历史记录失败"))
            return
        for card in self.cards:
            card.set_series(rows, self.end)
        self.export.setEnabled(self.earliest is not None)
        if self.dialog:
            self.dialog.on_history_changed()
        self.configure_axis()

    def minute_window(self, start, end):
        # Prefetch nearby minutes for dragging. Every data refresh invalidates
        # the cache, including a sync that fills holes in the chart.
        cache = self.minute_cache
        if cache is None or start < cache[0] or end > cache[1]:
            margin = max(60, self.minutes // 2)
            left, right = start - margin, min(end + margin, self.end)
            rows = self.history.recent(left, right)
            self.minute_cache = left, right, [s.minute for s in rows], rows
        _, _, times, rows = self.minute_cache
        return rows[bisect_left(times, start):bisect_right(times, end)]

    def configure_axis(self, reset=False):
        if self.minutes == 1:
            self.timeline.configure(self.first_push, int(time.time()), 60, reset)
        else:
            self.timeline.configure(self.earliest, self.end, self.minutes - 1, reset)
        self.draw_window()

    def draw_window(self):
        axis = self.timeline
        t = self.t
        seconds = self.minutes == 1
        end = axis.end
        start = end - (60 if seconds else self.minutes - 1)
        self.previous.setEnabled(axis.value() > 0)
        self.next.setEnabled(not axis.following)
        self.latest.setEnabled(not axis.following)
        self.latest.setText(" " + t("已到最新" if axis.following else "回到最新"))
        axis.setVisible(axis.isEnabled())
        self.timeline_hint.setVisible(not axis.isEnabled())
        if not axis.isEnabled():
            if seconds:
                hint = "已显示全部推送" if self.last_push else "等待设备推送"
            elif self.earliest is None:
                hint = "暂无记录"
            elif self.minutes > 15 and self.end - self.earliest >= 15:
                hint = "已显示全部记录，试试更短的时段"
            else:
                hint = "已显示全部分钟记录"
            self.timeline_hint.setText(t(hint))
        a, b = (start, end) if seconds else (start*60, end*60)
        fmt = "%H:%M:%S" if seconds else "%H:%M"
        same_day = clock(a, "%x") == clock(b, "%x")
        self.interval.setText(clock(a, "%m/%d " + fmt) + " – "
                              + clock(b, fmt if same_day else "%m/%d " + fmt))
        self.interval.setToolTip(clock(a, "%Y/%m/%d " + fmt) + " – " + clock(b, "%Y/%m/%d " + fmt))
        try:
            rows = self.history.pushes(start, end) if seconds else self.minute_window(start, end)
        except sqlite3.Error:
            logging.exception("读取曲线失败")
            self.chart.set_series(self.metric, [], start, end, seconds, axis.isEnabled())
            for value in self.summary:
                value.setText("—")
            self.saved.setText(t("读取历史记录失败"))
            return
        metric = self.metric
        view = "回看" if not axis.following else "实时" if seconds else "趋势"
        self.chart_title.setText(t(metric.title) + " " + t(view))
        self.unit.setText(t(metric.unit))
        self.chart.mode = self.climate_mode
        self.chart.set_series(metric, rows, start, end, seconds, axis.isEnabled())
        values = [metric.value(row) for row in rows]
        stats = ["—"] * 3
        if values:
            stats = [metric.text(min(rows, key=metric.value)),
                     f"{sum(values)/len(values):.1f}", metric.text(max(rows, key=metric.value))]
        for widget, value in zip(self.summary, stats):
            widget.setText(value)
        recent = t("暂无记录")
        last = self.last_push if seconds else self.last_saved
        if not axis.following:
            recent = t("正在回看")
        elif last:
            fmt = "%H:%M:%S" if self.end - last.minute < 1440 else "%m/%d %H:%M"
            recent = t("上次记录  {}", clock(last.timestamp, fmt))
        scope = t("设备推送" if seconds else "分钟记录")
        self.saved.setText(t("{} {:,} 条", scope, len(rows)) + "   ·   " + recent)

    def tick(self):
        t = self.t
        now = time.time()
        if int(now)//60 != self.end:
            self.refresh()
        elif self.minutes == 1 and self.isVisible() and not self.isMinimized():
            self.configure_axis()
        live = self.state == "live" and self.current and now-self.current.timestamp < 40
        self.title.setText(t("实时读数" if live or not self.current else "上次读数"))
        updated = ""
        if self.current:
            ts = self.current.timestamp
            fmt = "%H:%M:%S" if clock(ts, "%x") == clock(now, "%x") else "%m/%d %H:%M:%S"
            updated = t("{}  更新", clock(ts, fmt))
        captions = {"retry": "等待重连", "scan": "连接中", "waiting": "等待读数", "paused": "已暂停",
                    "stopping": "断开中", "error": "采集异常"}
        if live:
            caption = "蓝牙已连接"
        else:
            caption = captions.get(self.state, "数据超时")
        caption = t(caption)
        color = self.theme.accent if live else (
            self.theme.warning if self.state in ("retry", "error") else self.theme.muted)
        self.connection.setText(caption)
        self.connection.setStyleSheet(f"color: {color}")
        glyph = "bluetooth-connected-bold" if live else "bluetooth"
        if self.bt.property("status") != caption:
            self.bt.setPixmap(icon(glyph, color).pixmap(20, 20))
            self.bt.setProperty("status", caption)
        self.connection.setToolTip(self.current.device if live else t(self.message))
        if not live and self.state != "paused":
            detail = t(self.message if self.state != "live" else "正在等待新数据")
            updated = "   ·   ".join(part for part in (updated, detail) if part)
        self.updated.setToolTip(updated)
        self.updated.setText(self.updated.fontMetrics().elidedText(
            updated, Qt.ElideRight, max(self.updated.width(), 100)))
        bars = self.current.battery if self.current and live else None
        power = "—" if bars is None else t("{}/4 格", bars)
        if self.power.text() != power:
            self.power.setText(power)
            color = self.theme.muted if bars is None else self.theme.danger if bars <= 1 else self.theme.accent
            glyph = ("empty", "low", "medium", "high", "full")[bars or 0]
            self.power_icon.setPixmap(icon("battery-" + glyph, color).pixmap(23, 23))
            self.power.setToolTip(t("等待仪器报告电量" if bars is None else "检测仪电量，最多四格"))
        if self.tray:
            text = "Temtop M10+ · " + caption
            if self.current:
                r = self.current.reading
                text += f"\nPM2.5  {r.pm25} µg/m³    CO₂  {r.co2} ppm"
                text += f"\n{r.temperature} °C    {r.humidity}%    {clock(self.current.timestamp)}"
                if bars is not None:
                    text += "\n" + t("检测仪电量") + "  " + power
            self.tray.setToolTip(text)

    def render_reading(self):
        stamp = self.current.timestamp if self.current else time.time()
        self.guide_button.setText(" " + self.t("分级标准") + " · " + self.t(season(stamp, self.climate_mode)))
        for card in self.cards:
            card.set_reading(self.current, self.climate_mode, self.t)

    def on_status(self, state, message):
        if self.active and not self.quitting:
            if state not in ("live", "waiting"):
                self.syncing = False
                self.sync_message = "等待查询仪器历史"
            self.state, self.message = state, message
            if self.dialog:
                self.dialog.update_status()
            self.tick()

    def on_packet(self, sample, inserted):
        self.current = sample
        if self.state != "error":
            self.last_push = sample
            if self.first_push is None or sample.timestamp < self.first_push:
                self.first_push = sample.timestamp
            if self.dialog and self.dialog.isVisible():
                self.dialog.on_push(sample)
        self.render_reading()
        if inserted:
            self.last_saved = sample
            self.refresh()
        self.tick()

    def start(self):
        logger.info("启动采集")
        self.active = True
        self.worker = Radio(self)
        self.worker.history = self.history
        self.worker.status.connect(self.on_status)
        self.worker.received.connect(self.on_packet)
        self.worker.sync_state.connect(self.on_sync)
        self.worker.finished.connect(self.stopped)
        self.worker.start()
        self.on_status("scan", "正在搜索 M10+")

    def toggle_active(self):
        if not self.active:
            self.start()
        else:
            logger.info("用户暂停采集")
            self.active = False
            self.state, self.message = "stopping", "正在释放蓝牙连接"
            self.worker.stop()
            self.tick()
        self.sync_actions()

    def sync_actions(self):
        if self.dialog:
            self.dialog.update_status()
        text = "暂停采集" if self.active else "继续采集"
        glyph = "pause-fill" if self.active else "play-fill"
        self.toggle.setProperty("glyph", glyph)
        self.toggle.setIcon(icon(glyph, self.theme.ink))
        self.toggle.setText(" " + self.t(text))
        self.toggle.setEnabled(self.state != "stopping")
        if self.tray:
            self.tray_action.setText(self.t(text))
            self.tray_action.setData(("pause" if self.active else "play", False))
            self.tray_action.setEnabled(self.toggle.isEnabled())

    def stopped(self):
        self.worker.deleteLater()
        self.worker = None
        if self.quitting:
            self.close()
            return
        if not self.active:
            self.state, self.message = "paused", "采集已暂停，蓝牙已断开"
        self.active = False
        self.sync_actions()
        self.tick()

    def closeEvent(self, event):
        if self.tray and not self.quitting and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            btn = self.bar.dismiss
            self.close_menu.popup(btn.mapToGlobal(
                QPoint(btn.width()-self.close_menu.width(), btn.height()+3)))
            return
        self.quitting = True
        self.timer.stop()
        if self.worker:
            self.worker.stop()
            event.ignore()
            self.hide()
        else:
            if self.tray:
                self.tray.hide()
            event.accept()
            QApplication.quit()

    def exit_app(self):
        logger.info("用户退出程序")
        self.quitting = True
        self.close()

    def show_records(self):
        if self.dialog is None:
            self.dialog = RecordsDialog(self)
        self.dialog.refresh()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def sync_history(self):
        if not self.worker or not self.active or self.state != "live" or self.syncing:
            return
        self.on_sync("正在同步…", True)
        self.worker.loop.call_soon_threadsafe(self.worker.sync.wake.set)

    def on_sync(self, message, busy):
        self.sync_message, self.syncing = message, busy
        self.records_button.setToolTip(self.t(message))
        if not busy:
            self.refresh()
            if self.dialog and self.dialog.isVisible():
                self.dialog.refresh()
        elif self.dialog:
            self.dialog.update_status()

    def save_csv(self, instrument_only=False, *, push_range=None, day_range=None):
        t = self.t
        if day_range is not None:
            prefix = "Temtop_" + t("历史记录") + "_" + clock(day_range[0], "%Y%m%d") + "_"
            title = t("导出当天")
        elif push_range is not None:
            prefix = "Temtop_" + t("设备推送") + "_" + clock(push_range[0], "%Y%m%d") + "_"
            title = t("仅导出当天推送")
        else:
            prefix = "Temtop_" + t("仪器") + "_" if instrument_only else "Temtop_"
            title = t("导出仪器记录" if instrument_only else "导出全部记录")
        name = prefix + clock(time.time(), "%Y%m%d_%H%M%S") + ".csv"
        parent = self.dialog if instrument_only or push_range or day_range else self
        filename, _ = QFileDialog.getSaveFileName(
            parent, title,
            str(Path.home() / "Desktop" / name), t("CSV 文件 (*.csv)")
        )
        if filename:
            try:
                count = self.history.export(Path(filename), instrument_only, self.climate_mode, t,
                                            push_range=push_range, day_range=day_range)
            except (OSError, ValueError, sqlite3.Error) as exc:
                QMessageBox.warning(parent, t("导出失败"), t(str(exc)))
            else:
                QMessageBox.information(parent, t("导出完成"), t("已导出 {:,} 条记录到\n{}", count, filename))
