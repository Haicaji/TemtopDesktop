"""M10+ history queries, using the existing live BLE connection.

Frame layout: https://github.com/er0603/temtop-m10plus-cli/blob/main/docs/protocol.md
"""

import asyncio
from datetime import datetime
import logging
import struct
import time

from i18n import Message
from measurements import Sample, decode_values

WRITE = "00010203-0405-0607-0809-0a0b0c0d2b11"
CURRENT, META, CHUNK = 0x80, 0x87, 0x88
RECORD_SIZE = 18
logger = logging.getLogger(__name__)


def request(command: int, guid: bytes) -> bytes:
    if command not in (CURRENT, META, CHUNK) or len(guid) != 10:
        raise ValueError("只支持读取仪器数据")
    body = bytes([12, command]) + guid + b"\x01"
    return b"\x5a\xa5" + body + bytes([sum(body) % 256])


def record_count(frame: bytes) -> int:
    if len(frame) < 16 or frame[14] not in (0, 1):
        raise ValueError("仪器历史目录无效")
    if not frame[14]:
        return 0
    if len(frame) < 20:
        raise ValueError("仪器历史目录不完整")
    count, size = struct.unpack_from(">HH", frame, 15)
    if size != RECORD_SIZE:
        raise ValueError(Message("仪器记录长度为 {}，无法识别", size))
    return count


def parse_chunk(frame: bytes, device: str) -> list[Sample]:
    payload = frame[17:-1]
    if not payload or len(payload) % RECORD_SIZE:
        raise ValueError("仪器历史记录不完整")
    records = []
    for offset in range(0, len(payload), RECORD_SIZE):
        fields = struct.unpack_from(">H4B", payload, offset)
        timestamp = int(datetime(*fields).timestamp())
        values = decode_values(payload, offset + 6)
        if fields[0] < 2000 or timestamp > time.time() + 60 or values is None:
            raise ValueError("仪器历史时间或数值异常，请检查仪器时钟")
        records.append(Sample(timestamp, device, values, "仪器"))
    return records


class HistorySync:
    def __init__(self, history, report):
        self.history = history
        self.report = report
        self.wake = asyncio.Event()
        self.responses = asyncio.Queue()

    async def query(self, client, guid, command):
        # Only one request may be in flight. Never retry a chunk in place:
        # the device advances an internal cursor on each request.
        async with asyncio.timeout(8):
            await client.write_gatt_char(WRITE, request(command, guid), response=False)
            while True:
                frame = await self.responses.get()
                if len(frame) < 15 or frame[:2] != b"\xd5\xc8" or frame[3] != command:
                    continue
                if frame[4:14] != guid or sum(frame[2:-1]) % 256 != frame[-1]:
                    raise ValueError("仪器标识或历史数据校验失败")
                return frame

    async def download(self, client, guid, name):
        count = record_count(await self.query(client, guid, META))
        if not count:
            return "仪器未返回历史记录，已保留本地数据"
        total = added = 0
        previous = None
        while total < count:
            frame = await self.query(client, guid, CHUNK)
            if frame == previous:
                raise ValueError("仪器重复返回同一批记录")
            previous = frame
            records = parse_chunk(frame, name)
            total += len(records)
            if total > count:
                raise ValueError("仪器目录与实际条数不符")
            # On our unit, the next session only offered the remaining records.
            # Commit every chunk before advancing the device's history cursor.
            added += self.history.save_instrument(records)
            if total == count or total % 20 == 0:
                self.report(Message("正在读取仪器历史  {} / {}", total, count), True)
        return Message("仪器返回 {} 条，本次新增 {} 条", count, added)

    async def run(self, client, guid, name):
        self.responses = asyncio.Queue()
        self.wake.clear()
        initial = True
        while True:
            if not initial:
                await self.wake.wait()
                self.wake.clear()
            self.report("正在查询仪器历史…", True)
            try:
                if initial:
                    await asyncio.sleep(0.35)
                    count = record_count(await self.query(client, guid, META))
                    message = Message("仪器有 {} 条记录可同步", count) if count else "仪器暂无可同步记录"
                else:
                    message = await self.download(client, guid, name)
            except TimeoutError:
                message = "仪器历史查询超时，可重新同步"
            except (ValueError, OverflowError) as exc:
                reason = exc.args[0] if exc.args and isinstance(exc.args[0], Message) else Message(str(exc))
                message = Message("历史同步失败，{}", reason)
            except Exception:
                logger.exception("同步仪器历史失败")
                message = "同步未完成，请稍后重试"
            initial = False
            self.report(message, False)
