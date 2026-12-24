import asyncio
from datetime import datetime
import csv
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from collector import (matches, collect, stream, MonitorError, LiveFrames, PLACEHOLDER,
                       verified_name, next_event)
from measurements import History, NOTIFY, Reading, Sample, decode
from i18n import EN
from quality import grade, season


class TestQuality(unittest.TestCase):
    def test_seasonal_reference(self):
        for month, key, low, high in [
            (12, "temperature", 16, 24), (1, "humidity", 30, 60),
            (6, "temperature", 22, 28), (8, "humidity", 40, 80),
            (3, "temperature", 20, 26), (11, "humidity", 30, 60),
        ]:
            ts = datetime(2026, month, 1).timestamp()
            self.assertEqual(grade(key, low, ts).label, "范围内")
            self.assertEqual(grade(key, high, ts).label, "范围内")
            self.assertNotEqual(grade(key, low-1, ts).label, "范围内")
            self.assertNotEqual(grade(key, high+1, ts).label, "范围内")
        ts = datetime(2026, 5, 1).timestamp()
        self.assertEqual(grade("temperature", 21, ts).label, "范围内")
        self.assertEqual(grade("humidity", 65, ts, "冬季").label, "偏湿")
        self.assertEqual(grade("temperature", 21, ts, "夏季").label, "偏低")

    def test_full_year_and_manual_override(self):
        for month, expected in enumerate(["冬季"]*2 + ["春秋季"]*3 + ["夏季"]*3
                                         + ["春秋季"]*3 + ["冬季"], 1):
            ts = datetime(2026, month, 1).timestamp()
            self.assertEqual(season(ts), expected)
            self.assertEqual(grade("temperature", 26.1, ts, "春秋季").label, "偏高")
            self.assertEqual(grade("humidity", 29, ts, "春秋季").label, "偏干")
            self.assertEqual(grade("humidity", 61, ts, "春秋季").label, "偏湿")

    def test_m10_plus_table(self):
        for key, values in {
            "pm25": (0, 12, 12.1, 55.4, 55.5, 600),
            "aqi": (0, 50, 51, 150, 151, 500),
            "co2": (400, 1000, 1001, 1500, 1501, 5000),
            "tvoc": (1, 100, 101, 350, 351, 500),
        }.items():
            with self.subTest(key=key):
                self.assertEqual([grade(key, v).label for v in values], list("优优良良差差"))

    def test_non_matching_values(self):
        for key, value in [("tvoc", 0), ("tvoc", 501), ("co2", 399), ("co2", 5001)]:
            self.assertEqual(grade(key, value).label, "未分级")
        self.assertIsNone(grade("temperature", 22))
        self.assertIsNone(grade("humidity", 70))


def packet(payload=None):
    # Sensor bytes from an actual M10+ notification, without its device ID.
    raw = bytearray(47)
    raw[:4] = bytes.fromhex("d5 c8 2b e1")
    raw[22:34] = bytes.fromhex(payload or "018c 0084 003c 006f 01f9 0032")
    raw[-1] = (sum(raw[:-1]) + 0x63) % 256
    return bytes(raw)


class TestMonitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.db = History(self.path)
        self.reading = Reading(39.6, 13.2, 60, 111, 505, 50)

    def test_parse(self):
        self.assertEqual(decode(packet()), self.reading)
        self.assertEqual(decode(packet("0000 ffe1 0025 0000 01ae 0010")).temperature, -3.1)

    def test_reject_corruption(self):
        frame = packet()
        for broken in (b"", frame[:20], frame+frame, frame[:-1]+b"X", b"!" + frame[1:],
                       packet("018c 0084 0065 006f 01f9 0032")):
            self.assertIsNone(decode(broken))

    def test_device_selection(self):
        self.assertFalse(matches("Other", None))
        self.assertTrue(matches("M10+_42", None))
        self.assertFalse(matches("M10+_43", "M10+_42"))

    def test_placeholder_requires_identity_in_packet(self):
        guid = bytes(range(10))
        original = "M10+_00010203040506070809"
        self.assertTrue(matches(PLACEHOLDER, original))
        self.assertEqual(verified_name(guid, original), original)
        self.assertEqual(verified_name(guid, None), original)
        with self.assertRaises(MonitorError):
            verified_name(bytes(reversed(guid)), original)

    def test_fragments_and_snapshot(self):
        frames = LiveFrames()
        b = packet()
        self.assertIsNone(frames.push(b[:23]))
        self.assertEqual(frames.push(b[23:])[1], self.reading)
        self.assertIsNone(frames.push(b[:23]))
        with self.assertLogs("collector", "WARNING"):
            self.assertEqual(frames.push(b)[1], self.reading)
        b = bytearray(b[:36])
        b[2:4] = bytes([32, 0x80])
        b[-1] = sum(b[2:-1]) % 256
        self.assertEqual(frames.push(b)[1], self.reading)

    def test_minute_and_restart(self):
        self.assertIsNone(self.db.latest())
        self.assertIsNone(self.db.first_minute())
        a = Sample(60, "M10+_42", self.reading)
        self.assertTrue(self.db.save(a))
        self.assertFalse(History(self.path).save(a._replace(timestamp=119)))
        self.assertEqual(self.db.latest(), a)
        self.assertTrue(self.db.save(a._replace(timestamp=120)))
        self.assertEqual(self.db.recent(1, 1), [a])
        self.assertEqual(len(self.db.recent(1, 5)), 2)
        self.assertEqual(self.db.first_minute(), 1)
        self.db.save_instrument([a._replace(timestamp=0)])
        self.assertEqual(self.db.first_minute(), 0)

    def test_reopen_retains_each_push_and_first_minute_battery(self):
        stamps = [60, 65, 70, 75, 75, 85, 119, 120]
        samples = [Sample(ts, "test", self.reading._replace(pm25=i), battery=i%5,
                          stream_start=i in (0, 3)) for i, ts in enumerate(stamps)]
        for i, sample in enumerate(samples):
            self.assertEqual(self.db.save(sample), i in (0, 7))
        reopened = History(self.path)
        self.assertEqual(reopened.push_bounds(), (60, samples[-1]))
        self.assertEqual(reopened.pushes(60, 120), samples)
        self.assertEqual(reopened.pushes(75, 75), samples[3:5])
        self.assertEqual([s.battery for s in reopened.recent(1, 2)], [0, 2])
        self.assertEqual([s.reading.pm25 for s in reopened.recent(1, 2)], [0, 7])
        path = self.path.with_suffix(".csv")
        self.assertEqual(reopened.export(path), 2)
        self.assertEqual(reopened.export(path, push_range=(60,119)), 7)
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        self.assertEqual([int(row[-1]) for row in rows], [s.battery for s in samples[:-1]])
        self.assertEqual([float(row[3]) for row in rows], list(range(7)))

    def test_existing_minute_database_has_no_invented_pushes(self):
        old = Sample(60, "test", self.reading, battery=2)
        self.db.save(old)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP TABLE pushes")
        upgraded = History(self.path)
        self.assertEqual(upgraded.push_bounds(), (None, None))
        self.assertEqual(upgraded.latest(), old)
        new = old._replace(timestamp=90, battery=1)
        self.assertFalse(upgraded.save(new))
        self.assertEqual(upgraded.recent(1, 1), [old])
        self.assertEqual(upgraded.pushes(0, 119), [new])

    def test_day_history_and_csv_use_one_row_per_real_reading(self):
        old = Sample(75, "test", self.reading, battery=2)
        self.db.save(old)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP TABLE pushes")  # Simulate a database from the minute-only version.
        history = History(self.path)
        history.save_instrument([old._replace(timestamp=ts) for ts in (0, 60, 120, 180, 240)])
        first = old._replace(timestamp=125, stream_start=True)
        second = first._replace(battery=1, stream_start=False)
        last = second._replace(timestamp=179)
        for packet in (first, second, last):
            history.save(packet)
        rows = history.day_records(60, 239)
        self.assertEqual([r.sample for r in rows[:4]], [old, first, second, last])
        self.assertEqual(rows[-1].sample, old._replace(timestamp=180, source="仪器", battery=None))
        self.assertEqual([r.is_push for r in rows], [False, True, True, True, False])
        path = self.path.with_suffix(".csv")
        self.assertEqual(history.export(path, day_range=(60, 239)), len(rows))
        with path.open(encoding="utf-8-sig", newline="") as f:
            exported = list(csv.reader(f))[1:]
        self.assertEqual([r[2] for r in exported], [r.sample.source for r in rows])
        self.assertEqual([r[-1] for r in exported], ["2", "2", "1", "1", ""])
        self.assertEqual(len(history.instrument()), 5)

    def test_push_and_minute_commit_together(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER fail_sample BEFORE INSERT ON samples
                          BEGIN SELECT RAISE(ABORT, 'test write failed'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.save(Sample(60, "test", self.reading))
        self.assertEqual(self.db.pushes(0, 120), [])
        self.assertIsNone(self.db.latest())

    def test_climate_csv_uses_each_record_date(self):
        path = self.path.with_suffix(".csv")
        for month in (5, 6):
            self.db.save(Sample(int(datetime(2026, month, 1).timestamp()), "test",
                                self.reading._replace(temperature=21.0, humidity=61)))
        self.db.export(path)
        with path.open(encoding="utf-8-sig", newline="") as f:
            header, spring, summer = list(csv.reader(f))
        self.assertEqual(header[13], "温湿度分级季节")
        self.assertEqual(spring[13:16], ["春秋季", "范围内", "偏湿"])
        self.assertEqual(summer[13:16], ["夏季", "偏低", "范围内"])

    def test_english_export_preserves_measurements(self):
        self.db.save(Sample(120, "test", self.reading, battery=3))
        self.db.save_instrument([Sample(60, "test", self.reading)])
        path = self.path.with_suffix(".csv")
        self.db.export(path, mode="冬季", t=EN)
        with path.open(encoding="utf-8-sig", newline="") as f:
            headers, device, pc = list(csv.reader(f))
        self.assertIn("Temperature (°C)", headers)
        self.assertIn("CO₂ rating", headers)
        self.assertEqual([device[2], pc[2]], ["Device", "PC"])
        self.assertEqual(device[3:9], list(map(str, self.reading)))
        self.assertEqual(pc[9:], ["Fair", "Fair", "Good", "Good", "Winter", "Low", "In range", "3"])

    def test_battery_and_legacy_records(self):
        self.db.save(Sample(60, "M10+_42", self.reading))
        for bars in range(5):
            self.db.save(Sample(120+60*bars, "M10+_42", self.reading, battery=bars))
        self.assertEqual(self.db.latest().battery, 4)
        self.assertEqual([s.battery for s in self.db.recent(1, 6)], [None,0,1,2,3,4])

    def test_csv(self):
        path = self.path.with_suffix(".csv")
        for timestamp in (120, 60):
            self.db.save(Sample(timestamp, "M10+_42", self.reading))
        self.assertEqual(self.db.export(path), 2)
        with path.open(encoding="utf-8-sig", newline="") as f:
            header, first, second = list(csv.reader(f))
        self.assertIn("原始值", header[8])
        self.assertLess(first[0], second[0])
        self.assertEqual(first[2], "电脑")
        self.assertEqual(first[3:9], list(map(str, self.reading)))
        self.assertEqual(first[9:13], ["良", "良", "优", "优"])
        self.assertEqual(first[13:], ["冬季", "偏低", "范围内", ""])
        with self.assertRaises(ValueError):
            self.db.export(self.path)


class TestBluetooth(unittest.IsolatedAsyncioTestCase):
    async def test_slow_push_uses_current_without_reconnecting(self):
        events = []
        queue = asyncio.Queue()
        class Link:
            is_connected = True
            async def write_gatt_char(self, _uuid, frame, response):
                events.append((frame[3], response))
                queue.put_nowait("sample")

        with patch("collector.QUIET_SECONDS", 0.005):
            event = await next_event(queue, Link(), bytes(10), lambda *_: None)
        self.assertEqual(event, "sample")
        self.assertEqual(events, [(0x80, False)])

    async def test_notifications_and_disconnect(self):
        events = []
        class FakeClient:
            name = "M10+_123"

            def __init__(self, device, disconnected_callback, timeout):
                self.disconnect = disconnected_callback

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                events.append("exit")

            async def start_notify(self, uuid, receive):
                events.append(uuid)
                receive(None, b"bad")
                receive(None, packet())
                self.disconnect(self)

        with patch("collector.BleakScanner.find_device_by_filter", return_value=FakeClient), \
             patch("collector.BleakClient", FakeClient):
            with self.assertRaises(MonitorError):
                await stream(None, lambda *_: None, lambda s: events.append(s.reading))
        self.assertEqual(events, [NOTIFY, decode(packet()), "exit"])

    async def test_retry_uses_previous_device_and_never_backfills(self):
        seen, changes = [], []
        async def session(target, status, receive, sync):
            seen.append(target)
            if len(seen) == 1:
                for second in (60, 70, 119):
                    receive(Sample(second, "M10+_01", decode(packet())))
                raise MonitorError("disconnect")
            receive(Sample(180, target, decode(packet())))
            raise asyncio.CancelledError

        with tempfile.TemporaryDirectory() as tmp:
            db = History(Path(tmp)/"history.db")
            with patch("collector.stream", session), patch("collector.asyncio.sleep"):
                with self.assertRaises(asyncio.CancelledError):
                    await collect(db, lambda *_: None, lambda s, new: changes.append(new))
            self.assertEqual([s.minute for s in db.recent(0, 3)], [1, 3])
            self.assertEqual([s.timestamp for s in db.pushes(0, 200)], [60, 70, 119, 180])
            self.assertEqual(seen, [None, "M10+_01"])
            self.assertEqual(changes, [True, False, False, True])


if __name__ == "__main__":
    unittest.main()
