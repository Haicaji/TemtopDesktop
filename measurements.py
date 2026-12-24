"""Temtop M10+ BLE notifications and local, minute-resolution history."""

import csv
import sqlite3
import struct
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from i18n import ZH
from quality import NAMES, grade, season

DATA = Path(__file__).resolve().parent / "data"
DATABASE = DATA / "temtop.sqlite3"
NOTIFY = "00010203-0405-0607-0809-0a0b0c0d2b10"


class Reading(NamedTuple):
    pm25: float
    temperature: float
    humidity: int
    aqi: int
    co2: int
    tvoc: int


def decode(packet: bytes) -> Reading | None:
    # Protocol reference: https://github.com/innonate/temtop-m10-mqtt
    # Periodic sensor notification or a response to our read-current request.
    if len(packet) < 36 or packet[:2] != b"\xd5\xc8" or packet[2] != len(packet) - 4:
        return None
    if packet[3] not in (0xe1, 0x80) or (packet[3] == 0xe1 and len(packet) != 47):
        return None
    if (sum(packet[:-1]) + 0x63) % 256 != packet[-1]:
        return None
    return decode_values(packet, 22)


def decode_values(packet: bytes, offset: int) -> Reading | None:
    pm, temp, rh, aqi, co2, tvoc = struct.unpack_from(">Hh4H", packet, offset)
    if rh > 100 or not -500 <= temp <= 1000 or 65535 in (pm, aqi, co2, tvoc):
        return None
    return Reading(pm / 10, temp / 10, rh, aqi, co2, tvoc)


class Sample(NamedTuple):
    timestamp: int
    device: str
    reading: Reading
    source: str = "电脑"
    battery: int | None = None

    @property
    def minute(self):
        return self.timestamp // 60


class History:
    def __init__(self, path: Path = DATABASE):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS samples (
                    minute INTEGER PRIMARY KEY, timestamp INTEGER NOT NULL,
                    device TEXT NOT NULL, pm25 REAL, temperature REAL,
                    humidity INTEGER, aqi INTEGER, co2 INTEGER, tvoc INTEGER
                )""")
            # Keep instrument records intact even where a PC sample already exists.
            db.execute("""
                CREATE TABLE IF NOT EXISTS instrument (
                    minute INTEGER PRIMARY KEY, timestamp INTEGER NOT NULL,
                    device TEXT NOT NULL, pm25 REAL, temperature REAL,
                    humidity INTEGER, aqi INTEGER, co2 INTEGER, tvoc INTEGER
                )""")
            db.execute("""
                CREATE VIEW IF NOT EXISTS timeline AS
                SELECT *, '电脑' AS source FROM samples
                UNION ALL
                SELECT *, '仪器' AS source FROM instrument i
                WHERE NOT EXISTS (SELECT 1 FROM samples s WHERE s.minute = i.minute)
                """)
            db.execute("""CREATE TABLE IF NOT EXISTS battery (
                minute INTEGER PRIMARY KEY, bars INTEGER NOT NULL CHECK (bars BETWEEN 0 AND 4)
            )""")

    def save(self, sample: Sample) -> bool:
        # The first valid notification in each minute wins, even after restart.
        with closing(sqlite3.connect(self.path)) as db, db:
            added = db.execute(
                "INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(minute) DO NOTHING",
                (sample.minute, sample.timestamp, sample.device, *sample.reading),
            ).rowcount == 1
            if added and sample.battery is not None:
                db.execute("INSERT INTO battery VALUES (?,?)", (sample.minute, sample.battery))
            return added

    def latest(self) -> Sample | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT samples.*, bars FROM samples LEFT JOIN battery USING(minute) "
                             "ORDER BY samples.minute DESC LIMIT 1").fetchone()
            if row:
                return Sample(row[1], row[2], Reading(*row[3:9]), battery=row[9])
        return None

    def save_instrument(self, records: list[Sample]) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.executemany(
                "INSERT INTO instrument VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(minute) DO NOTHING",
                ((s.minute, s.timestamp, s.device, *s.reading) for s in records),
            ).rowcount

    def instrument(self) -> list[Sample]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT * FROM instrument ORDER BY minute DESC")
            return [Sample(r[1], r[2], Reading(*r[3:]), "仪器") for r in rows]

    def first_minute(self) -> int | None:
        # Hit both primary keys without scanning the full merged timeline.
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("""
                SELECT min(first) FROM (
                    SELECT min(minute) AS first FROM samples
                    UNION ALL SELECT min(minute) FROM instrument
                )
            """).fetchone()[0]

    def recent(self, start_minute: int, end_minute: int) -> list[Sample]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT timeline.*, bars FROM timeline LEFT JOIN battery USING(minute) "
                "WHERE timeline.minute BETWEEN ? AND ? ORDER BY timeline.minute",
                (start_minute, end_minute),
            )
            return [Sample(r[1], r[2], Reading(*r[3:9]), r[9], r[10]) for r in rows]

    def export(self, path: Path, instrument_only=False, mode="自动", t=ZH) -> int:
        if path.suffix.lower() != ".csv":
            raise ValueError("请选择扩展名为 .csv 的文件")
        count = 0
        with closing(sqlite3.connect(self.path)) as db, path.open(
            "w", newline="", encoding="utf-8-sig"
        ) as f:
            writer = csv.writer(f)
            headers = ["本地时间", "设备", "来源", "PM2.5 (µg/m³)", "温度 (°C)",
                       "相对湿度 (%)", "AQI", "CO₂ (ppm)", "TVOC (原始值)",
                       *(t("{} 等级", name) for name in NAMES.values()),
                       "温湿度分级季节", "温度状态", "湿度状态", "电量 (格/4)"]
            writer.writerow(map(t, headers))
            sql = ("SELECT *, '仪器', NULL FROM instrument ORDER BY minute" if instrument_only
                   else "SELECT timeline.*, bars FROM timeline LEFT JOIN battery USING(minute) "
                        "ORDER BY timeline.minute")
            for row in db.execute(sql):
                reading = Reading(*row[3:9])
                levels = [t(grade(key, getattr(reading, key)).label) for key in NAMES]
                writer.writerow([datetime.fromtimestamp(row[1]).isoformat(" "), row[2], t(row[9]),
                                 *reading, *levels, t(season(row[1], mode)),
                                 t(grade("temperature", reading.temperature, row[1], mode).label),
                                 t(grade("humidity", reading.humidity, row[1], mode).label), row[10]])
                count += 1
        return count
