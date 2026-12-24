import asyncio
import csv
from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from device_history import CHUNK, META, WRITE, HistorySync, parse_chunk, record_count, request
from measurements import History, Sample

GUID = bytes(range(10))
NAME = "M10+_00010203040506070809"
READING = bytes.fromhex("013d 0089 0046 005d 07d6 0028")


def reply(command, data):
    body = bytes([len(data)+11, command]) + GUID + data
    return b"\xd5\xc8" + body + bytes([sum(body) % 256])


def chunk(hour):
    # Two records in the M10+ format with nonidentifying timestamps.
    return reply(CHUNK, b"\x00\x00\x12" + b"".join(
        bytes([7, 232, 12, 23, h, 0]) + READING for h in (hour, hour+1)
    ))


class SyncTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = History(Path(tmp.name)/"test.db")
        self.events = []
        self.sync = HistorySync(self.db, lambda msg, busy: self.events.append((msg, busy)))
        self.commands = []
        self.responses = []

    async def write_gatt_char(self, uuid, msg, response):
        self.assertEqual(uuid, WRITE)
        self.assertFalse(response)
        self.assertEqual(msg, request(msg[3], GUID))
        self.assertEqual(msg[-1], sum(msg[2:-1]) % 256)
        self.commands.append(msg[3])
        self.sync.responses.put_nowait(self.responses.pop(0))

    def test_validation(self):
        with self.assertRaises(ValueError):
            request(0x99, GUID)
        self.assertEqual(record_count(reply(META, b"\0")), 0)
        with self.assertRaises(ValueError):
            record_count(reply(META, b"\1\0\2\0\x10"))
        with self.assertRaises(ValueError):
            parse_chunk(chunk(8)[:-1], NAME)

    async def test_sync_and_overlap(self):
        for _ in range(2):
            self.responses = [reply(META, bytes.fromhex("01 0004 0012")), chunk(8), chunk(10)]
            await self.sync.download(self, GUID, NAME)
        self.assertEqual(self.commands, [META, CHUNK, CHUNK]*2)
        archive = self.db.instrument()
        self.assertEqual(len(archive), 4)
        self.assertEqual(archive[0].reading, (31.7, 13.7, 70, 93, 2006, 40))
        self.assertEqual(datetime.fromtimestamp(archive[0].timestamp).hour, 11)
        self.db.save(Sample(archive[0].timestamp+15, NAME, archive[0].reading._replace(co2=500)))
        merged = self.db.recent(archive[-1].minute, archive[0].minute)
        self.assertEqual([r.source for r in merged], ["仪器"]*3+["电脑"])
        self.assertEqual(merged[-1].reading.co2, 500)
        for only_device, co2 in [(True, "2006"), (False, "500")]:
            dest = self.db.path.with_suffix(".csv")
            self.assertEqual(self.db.export(dest, only_device), 4)
            with dest.open(encoding="utf-8-sig") as f:
                self.assertEqual(list(csv.reader(f))[-1][7], co2)

    async def test_interruption_keeps_complete_chunks(self):
        bad = bytearray(chunk(10))
        bad[-1] ^= 1
        self.responses = [reply(META, bytes.fromhex("01 0004 0012")), chunk(8), bad]
        with self.assertRaises(ValueError):
            await self.sync.download(self, GUID, NAME)
        self.assertEqual(len(self.db.instrument()), 2)

    async def test_only_count_on_connect(self):
        meta = reply(META, bytes.fromhex("01 0002 0012"))
        self.responses = [meta, meta, chunk(8)]
        task = asyncio.create_task(self.sync.run(self, GUID, NAME))
        try:
            async with asyncio.timeout(3):
                while not self.events or self.events[-1][1]:
                    await asyncio.sleep(0.02)
                self.assertEqual(self.commands, [META])
                self.sync.wake.set()
                while not self.db.instrument():
                    await asyncio.sleep(0.02)
                self.assertEqual(self.commands, [META, META, CHUNK])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
