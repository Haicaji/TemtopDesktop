"""Inspect the M10+ archive or one local calendar day at minute resolution."""

from datetime import datetime, time as day_time, timedelta
import time

from PyQt5.QtCore import QAbstractTableModel, QDate, Qt
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (QComboBox, QDateEdit, QDialog, QHeaderView, QHBoxLayout,
                             QLabel, QPushButton, QTableView, QVBoxLayout)

from charts import METRICS, clock, icon
from quality import grade, legend
from theme import LIGHT
from window_frame import TitleBar


class RecordsModel(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.columns = ["本地时间", "来源", "PM2.5\nµg/m³", "CO₂\nppm", "AQI",
                        "TVOC\n原始值", "温度\n°C", "湿度\n%", "电量\n格"]
        self.rows = []
        self.climate_mode = "自动"
        self.theme = LIGHT

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(self.columns)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.columns[section]

    def data(self, index, role):
        if not index.isValid():
            return None
        ts, sample = self.rows[index.row()]
        col = index.column()
        metric = METRICS[col-2] if 2 <= col < 8 else None
        level = (self.theme.grade(grade(metric.key, metric.value(sample), ts, self.climate_mode))
                 if metric and sample else None)
        if role == Qt.TextAlignmentRole:
            return Qt.AlignCenter
        if level:
            if role == Qt.BackgroundRole:
                return QColor(level.tint)
            if role == Qt.ForegroundRole:
                return QColor(level.ink)
            if role == Qt.ToolTipRole:
                return legend(metric.key, ts, self.climate_mode)
        if role == Qt.ForegroundRole:
            if not sample:
                return QColor(self.theme.disabled)
            if col == 1:
                return QColor(self.theme.accent if sample.source == "仪器" else self.theme.muted)
        if role == Qt.DisplayRole:
            if col == 0:
                return clock(ts, "%Y-%m-%d %H:%M")
            if col == 1:
                return sample.source if sample else "无记录"
            if col == 8:
                return f"{sample.battery}/4" if sample and sample.battery is not None else "—"
            return metric.text(sample) + (f"  {level.label}" if level else "")


class RecordsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("历史记录  ·  Temtop M10+")
        self.resize(955, 630)
        self.setMinimumSize(830, 400)
        self.setObjectName("records")
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 4, 18, 18)
        box.setSpacing(12)
        self.bar = TitleBar(self)
        box.addWidget(self.bar)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["仪器历史", "逐分钟明细"])
        self.day = QDateEdit(QDate.currentDate())
        self.day.setDisplayFormat("yyyy-MM-dd")
        self.day.setCalendarPopup(True)
        self.day.setMaximumDate(QDate.currentDate())
        self.sync = QPushButton(icon("arrows-clockwise", "white"), " 立即同步")
        self.sync.setObjectName("primary")
        self.sync.setFixedHeight(34)
        self.sync.clicked.connect(window.sync_history)
        self.export = QPushButton(" 导出仪器记录")
        self.export.setFixedHeight(34)
        self.export.clicked.connect(lambda: window.save_csv(instrument_only=True))
        controls.addWidget(self.mode)
        controls.addWidget(self.day)
        controls.addStretch()
        controls.addWidget(self.export)
        controls.addWidget(self.sync)
        box.addLayout(controls)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        box.addWidget(self.status)
        warning = QLabel("仪器可能不再向手机 App 提供已同步的记录。重复时间只保存一次。")
        warning.setObjectName("warning")
        box.addWidget(warning)
        self.table = QTableView()
        self.model = RecordsModel(self)
        self.table.setModel(self.model)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Stretch)
        head.setSectionResizeMode(0, QHeaderView.Fixed)
        head.resizeSection(0, 158)
        head.setFixedHeight(48)
        box.addWidget(self.table, 1)
        self.note = QLabel()
        self.note.setObjectName("muted")
        box.addWidget(self.note)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.day.dateChanged.connect(self.refresh)
        self.apply_theme(window.theme)
        self.refresh()

    def apply_theme(self, theme):
        self.setPalette(theme.palette())
        self.export.setIcon(icon("download-simple", theme.ink))
        self.model.theme = theme
        self.table.viewport().update()

    def update_status(self):
        online = self.window.state == "live" and self.window.active
        self.sync.setEnabled(online and not self.window.syncing)
        self.status.setText(self.window.sync_message if online else "连接仪器后可同步，已保存的历史仍可查看。")

    def refresh(self):
        self.update_status()
        self.model.climate_mode = self.window.climate_mode
        device = self.mode.currentIndex() == 0
        self.table.setColumnHidden(8, device)
        self.day.setVisible(not device)
        self.export.setVisible(device)
        if device:
            rows = self.window.history.instrument()
            self.model.set_rows([(s.timestamp, s) for s in rows])
            self.export.setEnabled(bool(rows))
            self.note.setText(f"已保存 {len(rows):,} 条仪器记录，时间来自仪器时钟。")
        else:
            self.day.setMaximumDate(QDate.currentDate())
            day = self.day.date().toPyDate()
            start = datetime.combine(day, day_time.min)
            first = int(start.timestamp()) // 60
            last = min(int((start + timedelta(days=1)).timestamp()) // 60 - 1,
                       int(time.time()) // 60)
            records = {s.minute: s for s in self.window.history.recent(first, last)}
            self.model.set_rows([(m*60, records.get(m)) for m in range(last, first-1, -1)])
            self.note.setText(f"当天共 {len(records):,} 分钟有记录。同一分钟优先使用电脑采样，缺失时使用仪器记录。")
