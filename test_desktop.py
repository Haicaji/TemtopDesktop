"""Run the Qt controls and worker without connecting to Bluetooth."""
import asyncio
from datetime import datetime
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt5.QtCore import QDate, QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QFontDatabase, QMouseEvent, QWheelEvent
from PyQt5.QtWidgets import QApplication, QComboBox, QMessageBox
from PyQt5.QtTest import QTest

from charts import visible_indices
from desktop import Window
from i18n import EN, ZH, Message
from measurements import History, Sample, Reading
from theme import DARK, LIGHT


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisb.ttf"):
            QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + name)

    def wait_for(self, condition):
        for _ in range(150):
            QTest.qWait(20)
            if condition():
                return
        self.fail("window did not reach expected state")

    def prepare_window(self, history):
        window = Window(history)
        window.show()
        self.app.processEvents()
        self.addCleanup(window.exit_app)
        return window

    def test_picker_arrows_open_the_native_popups(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = self.prepare_window(History(Path(tmp.name) / "test.db"))
        w.guide_button.click()
        mode = w.guide.mode
        QTest.mouseClick(mode, Qt.LeftButton, pos=QPoint(mode.width()-12, mode.height()//2))
        self.assertTrue(mode.view().isVisible())
        QTest.keyClick(mode.view(), Qt.Key_Escape)
        w.guide.close()
        w.show_records()
        day = w.dialog.day
        QTest.mouseClick(day, Qt.LeftButton, pos=QPoint(day.width()-12, day.height()//2))
        self.assertTrue(day.calendarWidget().isVisible())
        QTest.keyClick(day.calendarWidget(), Qt.Key_Escape)

    def test_scroll_history_and_follow(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name) / "test.db")
        now = int(datetime(2026, 5, 2, 0, 5).timestamp())
        reading = Reading(0, 19, 65, 60, 490, 50)
        history.save_instrument([Sample(now-60*i, "test", reading._replace(pm25=i))
                                 for i in range(71)])
        with patch("desktop.time.time", return_value=now) as timer:
            w = self.prepare_window(history)
            self.assertTrue(w.timeline.following)
            self.assertIn("05/01", w.interval.text())
            self.assertIn("05/02", w.interval.text())
            self.assertEqual(w.summary[1].text(), "7.0")
            w.previous.click()
            self.assertEqual(w.summary[1].text(), "22.0")
            end = w.chart.end
            self.assertEqual(end, now//60-15)
            timer.return_value += 60
            packet = Sample(now+60, "test", reading._replace(pm25=90))
            w.on_packet(packet, history.save(packet))
            self.assertEqual(w.chart.end, end)
            self.assertEqual(w.summary[1].text(), "22.0")
            self.assertEqual(w.cards[0].values[-1], (now//60+1, 90))
            w.cards[4].click()
            self.assertEqual(w.chart.end, end)
            self.assertEqual(w.cards[4].grade.label, "偏低")
            self.assertIn("春秋季", w.cards[4].toolTip())
            QTest.keyClick(w.timeline, Qt.Key_Home)
            self.assertFalse(w.previous.isEnabled())
            self.assertEqual(w.chart.start, now//60-70)
            w.latest.click()
            self.assertTrue(w.timeline.following)
            self.assertEqual(w.chart.end, now//60+1)
            timer.return_value += 60
            w.tick()
            self.assertEqual(w.chart.end, now//60+2)
            self.assertFalse(w.next.isEnabled())

    def test_drag_and_wheel_through_empty_interval(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name)/"test.db")
        now = int(time.time())
        packet = Sample(now, "test", Reading(5, 23, 50, 60, 490, 50))
        with patch("desktop.time.time", return_value=now):
            w = self.prepare_window(history)
            self.assertFalse(w.timeline.isEnabled())
            history.save_instrument([packet._replace(timestamp=now-7200)])
            w.on_packet(packet, history.save(packet))
            w.previous.click()
            self.assertFalse(w.chart.samples)
            self.assertEqual(w.summary[0].text(), "—")
            before = w.chart.end
            pos = w.chart.rect().center()
            QTest.mousePress(w.chart, Qt.LeftButton, pos=pos)
            shift = round(w.chart.plot_frame().width()/2)
            dest = pos + QPoint(shift, 0)
            self.app.sendEvent(w.chart, QMouseEvent(QEvent.MouseMove, QPointF(dest),
                                                    Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
            QTest.mouseRelease(w.chart, Qt.LeftButton, pos=dest)
            self.assertEqual(w.chart.end, before-7)
            event = QWheelEvent(QPointF(pos), QPointF(w.chart.mapToGlobal(pos)), QPoint(),
                                QPoint(0, 120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            self.app.sendEvent(w.chart, event)
            self.assertEqual(w.chart.end, before-9)
            w.ranges.button(60).click()
            self.assertEqual(w.chart.end, before-9)
            QTest.keyClick(w.timeline, Qt.Key_End)
            self.assertTrue(w.timeline.following)
            self.assertEqual(w.chart.samples, [packet])

    def test_saved_pushes_and_theme_persistence(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name)/"test.db")
        now = int(time.time())
        sample = Sample(now, "test", Reading(23, 25, 65, 60, 490, 50))
        history.save_instrument([sample])
        for offset in range(180, -1, -10):
            history.save(sample._replace(timestamp=now-offset))
        with patch("desktop.time.time", return_value=now):
            w = self.prepare_window(history)
            w.ranges.button(1).click()
            w.timeline.setValue(0)
            self.assertEqual(w.chart.start, now-180)
            self.assertEqual(w.chart.samples[-1].timestamp, now-120)
            self.assertEqual(w.theme, LIGHT)
            w.show_records()
            model = w.dialog.model
            cell = model.index(0, 6)
            light_text = model.data(cell, Qt.ForegroundRole)
            w.theme_button.click()
            self.assertEqual(w.theme, DARK)
            self.assertNotEqual(light_text, model.data(cell, Qt.ForegroundRole))
            self.assertEqual(w.chart.end, now-120)
            self.assertFalse(w.dialog.grab().isNull())
            w.dialog.close()
            w.guide.mode.setCurrentText("春秋季")
            self.assertEqual(model.data(model.index(0, 6), Qt.DisplayRole), "25.0  范围内")
            self.assertIn("春秋季", model.data(model.index(0, 6), Qt.ToolTipRole))
            w.hide()
            reopened = self.prepare_window(history)
            self.assertEqual(reopened.theme, DARK)
            self.assertEqual(reopened.climate_mode, "春秋季")
            reopened.theme_button.click()
            self.assertEqual(reopened.theme, LIGHT)

    def test_dense_chart_keeps_peaks_and_gaps(self):
        times = [*range(51), *range(52, 100)]
        values = [1] * len(times)
        values[12], values[13] = 10, 0
        indices = visible_indices(times, values, 0, 99, 4)
        self.assertTrue({0, 12, 13, 50, 51, 98}.issubset(indices))
        self.assertLess(len(indices), 15)

    def test_reopen_one_minute_chart_and_review_old_readings(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.db"
        history = History(path)
        base = int(datetime(2026, 5, 1, 23, 59).timestamp())
        packets = [Sample(base+i, "test", Reading(20+i, 22, 65, 60, 490, 50),
                          battery=3, stream_start=(i == 0)) for i in range(0, 60, 5)]
        for packet in packets:
            history.save(packet)
        with patch("desktop.time.time", return_value=base+58) as timer:
            w = self.prepare_window(History(path))
            self.assertEqual(w.current, packets[-1])
            self.assertEqual(w.chart.samples[0].timestamp, base)
            w.ranges.button(1).click()
            self.assertEqual(w.chart.samples, packets)
            self.assertIn("23:59:55", w.saved.text())
            self.assertEqual([s.text() for s in w.summary], ["20.0", "47.5", "75.0"])
            timer.return_value = base+7200
            w.tick()
            self.assertFalse(w.chart.samples)
            w.show_records()
            d = w.dialog
            self.assertFalse(d.findChildren(QComboBox))
            d.day.setDate(QDate(2026, 5, 2))
            self.assertEqual(d.model.rowCount(), 0)
            d.day.setDate(QDate(2026, 5, 1))
            self.assertEqual(d.model.rowCount(), 12)
            self.assertEqual(d.model.data(d.model.index(0, 0), Qt.DisplayRole), "23:59:55")
            destination = path.with_suffix(".csv")
            with patch("desktop.QFileDialog.getSaveFileName", return_value=(str(destination), "")), \
                 patch("desktop.QMessageBox.information"):
                d.export.click()
            self.assertEqual(len(destination.read_text(encoding="utf-8-sig").splitlines()), 13)
            w.language_button.click()
            self.assertEqual(d.export.text().strip(), "Export day")
            self.assertEqual(d.day.date(), QDate(2026, 5, 1))
            d.table.doubleClicked.emit(d.model.index(5, 0))
            self.assertEqual(w.chart.samples, packets)
            self.assertFalse(w.timeline.following)
            new = packets[0]._replace(timestamp=base+7200)
            w.on_packet(new, w.history.save(new))
            self.assertEqual(w.chart.samples, packets)
            w.latest.click()
            self.assertEqual(w.chart.samples, [new])
            w.show_records()
            d.day.setDate(QDate(2026, 5, 2))
            timer.return_value += 5
            second = new._replace(timestamp=base+7205, stream_start=False)
            w.on_packet(second, w.history.save(second))
            self.assertEqual(d.model.rowCount(), 2)
            self.assertEqual(w.chart.samples, [new, second])
            self.assertEqual(len(w.history.recent(new.minute, new.minute)), 1)

    def test_daily_history_navigation_live_updates_and_replay(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name) / "test.db")
        today = QDate.currentDate()
        noon = int(datetime.combine(today.toPyDate(), datetime.min.time()).timestamp()) + 43200
        current = Sample(noon, "test", Reading(11, 20, 65, 45, 800, 30))
        past = current._replace(timestamp=noon - 86400, source="仪器")
        history.save_instrument([past, current])
        with patch("desktop.time.time", return_value=noon+40):
            w = self.prepare_window(history)
            w.show_records()
            d = w.dialog
            self.assertEqual(d.day.date(), today)
            self.assertFalse(d.next.isEnabled())
            self.assertFalse(d.export_pushes.isEnabled())
            self.assertTrue(d.export.isEnabled())
            self.assertFalse(d.sync.isEnabled())
            self.assertEqual(d.model.rowCount(), 1)
            packet = current._replace(timestamp=noon+5)
            w.on_packet(packet, history.save(packet))
            self.assertEqual(d.model.rowCount(), 1)
            self.assertEqual(d.model.rows[0].sample, packet)
            self.assertTrue(d.export_pushes.isEnabled())
            d.table.selectRow(0)
            for seconds in (5, 10):
                new = packet._replace(timestamp=noon+seconds)
                w.on_packet(new, history.save(new))
            d.on_push(new)  # A queued signal for an already loaded packet.
            self.assertEqual(d.model.rowCount(), 3)
            self.assertEqual(d.table.currentIndex().row(), 2)
            d.previous.click()
            self.assertEqual(d.day.date(), today.addDays(-1))
            self.assertEqual(d.model.rows[0].sample, past)
            d.previous.click()
            self.assertTrue(d.empty.isVisible())
            self.assertFalse(d.export.isEnabled())
            d.next.click()
            w.ranges.button(1).click()
            d.table.doubleClicked.emit(d.model.index(0, 0))
            self.assertEqual(w.minutes, 15)
            self.assertIn(past, w.chart.samples)
            w.show_records()
            d.today.click()
            self.assertEqual(d.model.rowCount(), 3)
            self.assertFalse(d.empty.isVisible())
            with patch.object(w, "save_csv") as save:
                d.export_device.trigger()
                save.assert_called_once_with(instrument_only=True)
                d.export_pushes.trigger()
                save.assert_called_with(push_range=d.day_range())
            w.active = True
            w.on_status("live", "蓝牙已连接")
            with patch.object(w, "sync_history") as sync, patch("records.QMessageBox.question") as ask:
                ask.return_value = QMessageBox.No
                d.sync.trigger()
                sync.assert_not_called()
                ask.return_value = QMessageBox.Yes
                d.sync.trigger()
                sync.assert_called_once()
            history.save_instrument([current._replace(timestamp=noon-3600)])
            w.on_sync("仪器暂无可同步记录", False)
            self.assertEqual(d.model.rowCount(), 4)
            self.assertEqual(d.model.rows[-1].sample.source, "仪器")

    def test_language_switch_preserves_view_and_settings(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name) / "test.db")
        now = int(time.time())
        sample = Sample(now, "test", Reading(3, 21.3, 65, 50, 600, 43), battery=2)
        history.save(sample)
        history.save_instrument([sample._replace(timestamp=now-7200)])
        with patch("desktop.time.time", return_value=now), patch("desktop.QSystemTrayIcon") as tray:
            tray.isSystemTrayAvailable.return_value = True
            w = self.prepare_window(history)
            w.on_status("live", "蓝牙已连接")
            w.guide.mode.setCurrentText("春秋季")
            w.cards[4].click()
            w.previous.click()
            before = w.chart.end
            w.show_records()
            w.on_sync(Message("正在读取仪器历史  {} / {}", 2, 4), True)
            w.language_button.click()
            self.assertEqual(w.t, EN)
            self.assertEqual(w.chart.end, before)
            self.assertEqual(w.chart_title.text(), "Temperature history")
            self.assertEqual(w.power.text(), "2/4 bars")
            self.assertIn("In range", w.cards[4].accessibleDescription())
            self.assertIn("Spring / fall", w.cards[4].toolTip())
            self.assertEqual(w.guide.mode.currentData(), "春秋季")
            self.assertEqual(w.guide.mode.currentText(), "Spring / fall")
            self.assertEqual(w.dialog.sync.text(), "Sync device history")
            self.assertEqual(w.dialog.status.text(), "Reading device history  2 / 4")
            model = w.dialog.model
            self.assertEqual(model.headerData(0, Qt.Horizontal, Qt.DisplayRole), "Local time")
            self.assertEqual(model.data(model.index(0, 1), Qt.DisplayRole), "PC")
            self.assertIn("Humid", model.data(model.index(0, 7), Qt.DisplayRole))
            self.assertEqual(w.tray_action.text(), "Pause")
            self.assertEqual(w.close_menu.actions()[0].text(), "Hide in tray")
            w.dialog.close()
            w.on_status("retry", Message("{}，{} 秒后重试", Message("蓝牙链路已断开"), 2))
            self.assertEqual(w.connection.toolTip(), "Bluetooth disconnected. Retrying in 2 s")
            w.hide()
            reopened = self.prepare_window(history)
            self.assertEqual(reopened.t, EN)
            self.assertEqual(reopened.climate_mode, "春秋季")
            reopened.guide.mode.setCurrentText("Summer")
            self.assertEqual(reopened.climate_mode, "夏季")
            reopened.language_button.click()
            self.assertEqual(reopened.t, ZH)
            self.assertEqual(reopened.guide.mode.currentText(), "夏季")
            self.assertEqual(reopened.cards[4].grade.label, "偏低")

    def test_timeline_help_and_unavailable_intervals(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name) / "test.db")
        now = int(time.time())
        with patch("desktop.time.time", return_value=now):
            w = self.prepare_window(history)
            self.assertTrue(w.timeline_hint.isVisible())
            self.assertEqual(w.timeline_hint.text(), "暂无记录")
            w.ranges.button(1).click()
            self.assertEqual(w.timeline_hint.text(), "等待设备推送")
            sample = Sample(now-1800, "test", Reading(5, 20, 60, 50, 600, 10))
            history.save_instrument([sample])
            w.refresh()
            w.ranges.button(60).click()
            self.assertIn("更短", w.timeline_hint.text())
            w.language_button.click()
            self.assertIn("shorter", w.timeline_hint.text())
            w.ranges.button(15).click()
            self.assertTrue(w.timeline.isVisible())
            self.assertFalse(w.timeline_hint.isVisible())
            with patch("desktop.QToolTip.showText") as show:
                w.chart_help.click()
                self.assertIn("drag the chart right", show.call_args.args[1])

    def test_desktop(self):
        async def simulate(history, status, received, sync):
            sample = Sample(int(time.time()), "M10+_012", Reading(18.9, 23.4, 65, 60, 490, 50),
                            battery=3)
            status("live", "已连接")
            received(sample, history.save(sample))
            await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp, patch("desktop.collect", simulate):
            root = Path(tmp)
            history = History(root / "test.db")
            window = Window(history)
            self.assertFalse(window.export.isEnabled())
            window.show()
            window.start()
            try:
                self.wait_for(lambda: window.current is not None)
                self.assertTrue(window.windowFlags() & Qt.FramelessWindowHint)
                self.assertEqual(window.power.text(), "3/4 格")
                window.bar.maximum.click()
                QTest.qWait(60)
                self.assertTrue(window.isMaximized())
                window.bar.maximum.click()
                window.bar.minimum.click()
                self.assertTrue(window.isMinimized())
                window.restore()
                self.assertFalse(window.isMinimized())
                window.guide_button.click()
                window.guide.mode.setCurrentText("夏季")
                self.assertEqual(window.cards[5].grade.label, "范围内")
                window.guide.mode.setCurrentText("冬季")
                window.guide.bar.dismiss.click()
                window.resize(830, 585)
                self.assertEqual([c.grade.label if c.grade else "" for c in window.cards],
                                 ["良", "优", "良", "优", "范围内", "偏湿"])
                for card in window.cards:
                    card.click()
                    self.assertEqual(window.chart.metric, card.metric)
                    self.assertFalse(window.grab().isNull())
                window.ranges.button(1).click()
                self.assertTrue(window.chart.seconds)
                self.assertEqual(window.chart.end - window.chart.start, 60)
                self.assertEqual(len(window.chart.samples), 1)
                self.assertFalse(window.grab().isNull())
                for minutes in (15, 60, 360, 1440, 10080):
                    window.ranges.button(minutes).click()
                    self.assertEqual(window.chart.end-window.chart.start+1, minutes)
                self.assertEqual(window.summary[0].text(), "65")
                window.toggle.click()
                self.wait_for(lambda: window.state == "paused")
                window.toggle.click()
                self.wait_for(lambda: window.state == "live")
                with patch("desktop.QFileDialog.getSaveFileName", return_value=(str(root/"a.csv"), "")), \
                     patch("desktop.QMessageBox.information"):
                    window.export.click()
                self.assertTrue((root/"a.csv").exists())
                self.assertIn("分钟记录", window.saved.text())
                window.records_button.click()
                self.assertGreaterEqual(window.dialog.model.rowCount(), 1)
                self.assertFalse(window.dialog.grab().isNull())
                window.dialog.close()
            finally:
                window.exit_app()
                self.wait_for(lambda: window.worker is None)

    def test_close_choices_and_tray(self):
        with tempfile.TemporaryDirectory() as tmp, patch("desktop.QSystemTrayIcon") as tray:
            tray.isSystemTrayAvailable.return_value = True
            window = Window(History(Path(tmp)/"test.db"))
            window.show()
            self.assertFalse(hasattr(window.bar, "more"))
            self.assertEqual([a.text() for a in window.close_menu.actions()],
                             ["收至托盘", "退出程序"])
            window.bar.dismiss.click()
            self.wait_for(window.close_menu.isVisible)
            QTest.keyClick(window.close_menu, Qt.Key_Escape)
            self.assertTrue(window.isVisible())
            window.bar.dismiss.click()
            QTest.keyClick(window.close_menu, Qt.Key_Down)
            QTest.keyClick(window.close_menu, Qt.Key_Return)
            self.wait_for(lambda: not window.isVisible())
            self.assertFalse(window.quitting)
            self.assertTrue(window.active)
            window.tray_menu.actions()[0].trigger()
            self.assertTrue(window.isVisible())
            self.assertLessEqual(window.tray_menu.sizeHint().height(), 104)
            window.close_menu.actions()[-1].trigger()
            self.assertTrue(window.quitting)
