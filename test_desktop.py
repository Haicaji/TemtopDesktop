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

from PyQt5.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt5.QtGui import QFontDatabase, QMouseEvent, QWheelEvent
from PyQt5.QtWidgets import QApplication
from PyQt5.QtTest import QTest

from charts import visible_indices
from desktop import Window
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

    def test_live_buffer_and_theme_persistence(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = History(Path(tmp.name)/"test.db")
        now = int(time.time())
        sample = Sample(now, "test", Reading(23, 25, 65, 60, 490, 50))
        history.save_instrument([sample])
        with patch("desktop.time.time", return_value=now):
            w = self.prepare_window(history)
            w.live_samples.extend(sample._replace(timestamp=now-i) for i in range(180, -1, -10))
            w.ranges.button(1).click()
            w.timeline.setValue(0)
            self.assertEqual(w.chart.start, now-180)
            self.assertEqual(w.chart.samples[-1].timestamp, now-120)
            self.assertEqual(w.theme, LIGHT)
            w.show_records()
            model = w.dialog.model
            cell = model.index(0, 6)
            light_bg = model.data(cell, Qt.BackgroundRole)
            w.theme_button.click()
            self.assertEqual(w.theme, DARK)
            self.assertNotEqual(light_bg, model.data(cell, Qt.BackgroundRole))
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
                self.assertEqual(window.dialog.model.rowCount(), 0)
                window.dialog.mode.setCurrentIndex(1)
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
