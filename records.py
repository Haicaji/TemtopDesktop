"""One date-based list of saved readings and their chart positions."""

from datetime import datetime, time as day_time, timedelta

from PyQt5.QtCore import QAbstractTableModel, QDate, QLocale, QModelIndex, QPoint, Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QDateEdit, QDialog, QHeaderView, QHBoxLayout, QLabel,
                             QMessageBox, QPushButton, QTableView, QVBoxLayout)

from charts import METRICS, clock, icon, setup_picker
from i18n import EN, ZH
from measurements import HistoryRow
from quality import grade, legend
from theme import LIGHT
from window_frame import CompactMenu, TitleBar


class RecordsModel(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.columns = ["本地时间", "来源", "PM2.5\nµg/m³", "CO₂\nppm", "AQI",
                        "TVOC\n原始值", "温度\n°C", "湿度\n%", "电量\n格"]
        self.rows = []
        self.climate_mode = "自动"
        self.theme = LIGHT
        self.t = ZH
        self.two_lines = False

    def retranslate(self, t):
        self.t = t
        self.headerDataChanged.emit(Qt.Horizontal, 0, len(self.columns)-1)
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows)-1, len(self.columns)-1))

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def prepend_push(self, sample):
        row = HistoryRow(sample, True)
        if self.rows and not self.rows[0].is_push and self.rows[0].sample.minute == sample.minute:
            self.rows[0] = row
            self.dataChanged.emit(self.index(0, 0), self.index(0, len(self.columns)-1))
            return
        self.beginInsertRows(QModelIndex(), 0, 0)
        self.rows.insert(0, row)
        self.endInsertRows()

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(self.columns)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.t(self.columns[section])

    def data(self, index, role):
        if not index.isValid():
            return None
        sample, is_push = self.rows[index.row()]
        ts = sample.timestamp
        col = index.column()
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if role == Qt.ToolTipRole and col == 0:
            return clock(ts, "%Y-%m-%d %H:%M:%S") + "  ·  " + self.t("1 分钟" if is_push else "15 分钟")
        metric = METRICS[col-2] if 2 <= col < 8 else None
        level = (self.theme.grade(grade(metric.key, metric.value(sample), ts, self.climate_mode))
                 if metric else None)
        if level:
            if role == Qt.ForegroundRole:
                return QColor(level.ink)
            if role == Qt.ToolTipRole:
                return legend(metric.key, ts, self.climate_mode, self.t)
        if role == Qt.ForegroundRole and col == 1:
            return QColor(self.theme.accent if sample.source == "仪器" else self.theme.muted)
        if role == Qt.DisplayRole:
            if col == 0:
                return clock(ts, "%H:%M" if sample.source == "仪器" else "%H:%M:%S")
            if col == 1:
                return self.t(sample.source)
            if col == 8:
                return f"{sample.battery}/4" if sample.battery is not None else "—"
            separator = "\n" if self.two_lines else "  "
            return metric.text(sample) + (separator + self.t(level.label) if level else "")


class RecordsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.resize(955, 630)
        self.setMinimumSize(830, 400)
        self.setObjectName("records")
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 4, 18, 18)
        box.setSpacing(12)
        self.bar = TitleBar(self)
        box.addWidget(self.bar)
        controls = QHBoxLayout()
        controls.setSpacing(7)
        self.previous = QPushButton()
        self.next = QPushButton()
        self.day = QDateEdit(QDate.currentDate())
        self.day.setDisplayFormat("yyyy-MM-dd")
        self.day.setCalendarPopup(True)
        self.day.setMinimumDate(QDate(2000, 1, 1))
        self.day.setMaximumDate(QDate.currentDate())
        setup_picker(self.day)
        self.today = QPushButton()
        self.previous.clicked.connect(lambda: self.day.setDate(self.day.date().addDays(-1)))
        self.next.clicked.connect(lambda: self.day.setDate(self.day.date().addDays(1)))
        self.today.clicked.connect(lambda: self.day.setDate(QDate.currentDate()))
        self.export = QPushButton()
        self.export.clicked.connect(lambda: window.save_csv(day_range=self.day_range()))
        self.more = QPushButton()
        self.more.clicked.connect(self.show_menu)
        self.menu = CompactMenu(self)
        self.sync = self.menu.entry("arrows-clockwise", "同步仪器记录", self.confirm_sync)
        self.menu.addSeparator()
        self.export_device = self.menu.entry("download-simple", "导出仪器记录",
                                             lambda: window.save_csv(instrument_only=True))
        self.export_pushes = self.menu.entry("download-simple", "仅导出当天推送",
                                             lambda: window.save_csv(push_range=self.day_range()))
        for button in (self.previous, self.next, self.today, self.export, self.more):
            button.setFixedHeight(34)
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
        for button in (self.previous, self.next):
            button.setObjectName("flat")
            button.setFixedWidth(32)
        controls.addWidget(self.previous)
        controls.addWidget(self.day)
        controls.addWidget(self.next)
        controls.addWidget(self.today)
        controls.addStretch()
        controls.addWidget(self.export)
        controls.addWidget(self.more)
        box.addLayout(controls)

        self.table = QTableView()
        self.model = RecordsModel(self)
        self.table.setModel(self.model)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.doubleClicked.connect(self.review_row)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Stretch)
        for col, width in ((0, 95), (1, 68), (8, 68)):
            head.setSectionResizeMode(col, QHeaderView.Fixed)
            head.resizeSection(col, width)
        head.setFixedHeight(48)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("muted")
        empty_layout = QVBoxLayout(self.table.viewport())
        empty_layout.addWidget(self.empty)
        box.addWidget(self.table, 1)

        footer = QHBoxLayout()
        self.note = QLabel()
        self.status = QLabel()
        for label in (self.note, self.status):
            label.setObjectName("muted")
            label.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        footer.addWidget(self.note)
        footer.addWidget(self.status, 1)
        box.addLayout(footer)
        self.has_pushes = False
        self.day.dateChanged.connect(self.change_date)
        self.apply_theme(window.theme)
        self.retranslate()

    def retranslate(self):
        t = self.window.t
        self.setWindowTitle(t("历史记录  ·  Temtop M10+"))
        self.bar.retranslate(t)
        locale = QLocale("en_US" if t == EN else "zh_CN")
        self.day.setLocale(locale)
        self.day.calendarWidget().setLocale(locale)
        self.day.setAccessibleName(t("选择日期"))
        for arrow, text in ((self.previous, "前一天"), (self.next, "后一天")):
            arrow.setAccessibleName(t(text))
            arrow.setToolTip(t(text))
        self.today.setText(t("今天"))
        self.export.setText(" " + t("导出当天"))
        self.more.setText(" " + t("更多"))
        self.menu.retranslate(t)
        self.empty.setText(t("这一天没有记录，试试其他日期。"))
        self.model.retranslate(t)
        self.fit_ratings()
        self.update_status()
        self.update_note()

    def fit_ratings(self):
        compact = self.table.width() < (990 if self.window.t == EN else 825)
        self.model.two_lines = compact
        self.table.verticalHeader().setDefaultSectionSize(46 if compact else 34)
        self.table.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_ratings()

    def apply_theme(self, theme):
        self.setPalette(theme.palette())
        self.previous.setIcon(icon("caret-left", theme.ink))
        self.next.setIcon(icon("caret-right", theme.ink))
        self.export.setIcon(icon("download-simple", theme.ink))
        self.more.setIcon(icon("dots-three-bold", theme.ink))
        self.model.theme = theme
        self.table.viewport().update()

    def show_menu(self):
        self.menu.popup(self.more.mapToGlobal(
            QPoint(self.more.width() - self.menu.width(), self.more.height() + 3)))

    def confirm_sync(self):
        t = self.window.t
        answer = QMessageBox.question(
            self, t("同步仪器记录"), t("同步后，手机 App 可能无法再读取这些记录。继续同步吗？"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.window.sync_history()

    def update_status(self):
        online = self.window.state == "live" and self.window.active
        self.sync.setEnabled(online and not self.window.syncing)
        self.status.setText(self.window.t(self.window.sync_message if online else
                                          "连接仪器后可同步"))

    def update_note(self):
        count = self.model.rowCount()
        self.export.setEnabled(bool(count))
        self.export_pushes.setEnabled(self.has_pushes)
        self.empty.setVisible(not count)
        self.note.setText(self.window.t("共 {:,} 条  ·  双击记录回看曲线", count) if count else "")

    def day_range(self):
        start = datetime.combine(self.day.date().toPyDate(), day_time.min)
        return int(start.timestamp()), int((start + timedelta(days=1)).timestamp()) - 1

    def review_row(self, index):
        if index.isValid():
            sample, is_push = self.model.rows[index.row()]
            self.hide()
            self.window.review_record(sample.timestamp, is_push)

    def on_push(self, sample):
        if self.update_calendar():
            return  # The date change already loaded the new day's readings.
        start, end = self.day_range()
        ts = sample.timestamp
        if not start <= ts <= end:
            return
        rows = self.model.rows
        if rows and ts < rows[0].sample.timestamp:
            self.refresh()
            return
        if rows and ts == rows[0].sample.timestamp:
            # A date change may have loaded packets before their Qt signals.
            # Reconcile just this second without losing the user's selection.
            shown = 0
            for row in rows:
                if not row.is_push or row.sample.timestamp != ts:
                    break
                shown += 1
            for packet in self.window.history.pushes(ts, ts)[shown:]:
                self.model.prepend_push(packet)
        else:
            self.model.prepend_push(sample)
        self.has_pushes = True
        self.update_note()

    def update_calendar(self):
        today = QDate.currentDate()
        if self.day.maximumDate() == today:
            return False
        follow = self.day.date() == self.day.maximumDate()
        self.day.setMaximumDate(today)
        if follow:
            self.day.setDate(today)
        return follow

    def on_history_changed(self):
        if self.model.climate_mode != self.window.climate_mode:
            self.model.climate_mode = self.window.climate_mode
            self.table.viewport().update()
        if self.isVisible():
            self.update_calendar()

    def change_date(self):
        self.refresh()
        self.table.scrollToTop()

    def refresh(self):
        if self.update_calendar():
            return
        self.update_status()
        self.model.climate_mode = self.window.climate_mode
        self.previous.setEnabled(self.day.date() > self.day.minimumDate())
        self.next.setEnabled(self.day.date() < self.day.maximumDate())
        self.today.setEnabled(self.next.isEnabled())
        rows = self.window.history.day_records(*self.day_range())
        rows.reverse()
        self.model.set_rows(rows)
        self.has_pushes = any(row.is_push for row in rows)
        self.update_note()
