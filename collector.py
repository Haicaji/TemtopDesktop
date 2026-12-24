"""Read the M10+ notification stream. No settings are written to the device."""

import asyncio
import logging
import sqlite3
import time

from bleak import BleakClient, BleakScanner

from device_history import HistorySync, META, CHUNK, WRITE, CURRENT, request
from i18n import Message
from measurements import NOTIFY, History, Sample, decode

logger = logging.getLogger(__name__)
PLACEHOLDER = "M10+_01234567890123456789"
QUIET_SECONDS = 32
RECOVERY_SECONDS = 38


class MonitorError(Exception):
    pass


def matches(name: str, target: str | None) -> bool:
    if target and target != PLACEHOLDER:
        return name in (target, PLACEHOLDER)
    return name.startswith("M10+_") and len(name) > 5


def verified_name(guid: bytes, target: str | None) -> str:
    # The advertised suffix can revert to a placeholder after disconnection.
    # Verify the stable identity in the checksummed measurement itself.
    if len(guid) != 10 or any(pair > 99 for pair in guid):
        raise MonitorError("设备编号格式异常")
    actual = "M10+_" + "".join(f"{pair:02d}" for pair in guid)
    if target and target != PLACEHOLDER and actual != target:
        raise MonitorError("数据包编号与已记录的仪器不符")
    return actual


class LiveFrames:
    """Accept full readings, or contiguous fragments of one length-prefixed frame."""
    def __init__(self):
        self.partial = b""
        self.started = 0
        self.invalid = 0

    def push(self, packet):
        now = time.monotonic()
        if packet.startswith(b"\xd5\xc8"):
            if self.partial:
                self.dropped()
            self.started = now
        elif self.partial and now - self.started < 2:
            packet = self.partial + packet
        else:
            self.dropped()
            self.partial = b""
            return None
        self.partial = b""
        if len(packet) < 4 or packet[3] not in (CURRENT, 0xe1):
            return None
        expected = packet[2] + 4
        if 36 <= expected <= 47 and len(packet) < expected:
            self.partial = packet
            return None
        reading = decode(packet)
        if reading is None:
            self.dropped()
            return None
        bars = packet[34] if packet[34] <= 4 else None
        return time.time(), reading, packet[4:14], bars

    def dropped(self):
        self.invalid += 1
        if self.invalid == 1 or self.invalid % 20 == 0:
            logger.warning("本次连接丢弃的异常或不完整数据包数=%d", self.invalid)


async def next_event(queue, client, guid, status):
    try:
        return await asyncio.wait_for(queue.get(), QUIET_SECONDS)
    except TimeoutError:
        pass
    if not client.is_connected:
        raise MonitorError("蓝牙链路已断开")
    if guid is not None:
        logger.info("推送间隔超过 %s 秒，尝试读取当前值", QUIET_SECONDS)
        status("waiting", "推送延迟，正在主动读取")
        try:
            await asyncio.wait_for(client.write_gatt_char(
                WRITE, request(CURRENT, guid), response=False), 4)
        except Exception:
            logger.warning("主动读取未完成，继续等候推送", exc_info=True)
    try:
        return await asyncio.wait_for(queue.get(), RECOVERY_SECONDS)
    except TimeoutError:
        raise MonitorError("持续未收到有效数据，重新连接") from None


async def stream(target, status, received, sync: HistorySync | None = None):
    status("scan", "正在搜索 M10+")
    device = await BleakScanner.find_device_by_filter(
        lambda d, ad: matches(ad.local_name or d.name or "", target), timeout=18
    )
    if not device:
        raise MonitorError("未发现设备，请检查电源、距离及手机 App 连接")
    placeholder = device.name == PLACEHOLDER
    logger.info("发现 M10+，广播类型=%s", "临时编号" if placeholder else "常规")
    status("scan", "正在连接 M10+")
    queue = asyncio.Queue()
    frames = LiveFrames()
    def notify(_, data):
        packet = bytes(data)
        if (sync and len(packet) >= 4 and packet.startswith(b"\xd5\xc8")
                and packet[3] in (META, CHUNK)):
            sync.responses.put_nowait(packet)
        elif (event := frames.push(packet)) is not None:
            queue.put_nowait(event)

    async with BleakClient(device, disconnected_callback=lambda _: queue.put_nowait(None),
                           timeout=18) as client:
        status("scan", "已连接，等待传感器数据")
        await client.start_notify(NOTIFY, notify)
        download = None
        guid = None
        name = target
        verified_at = None
        try:
            while True:
                event = await next_event(queue, client, guid, status)
                if event is None:
                    raise MonitorError("Windows 报告蓝牙连接断开")
                at, reading, incoming, bars = event
                if incoming != guid:
                    name = verified_name(incoming, name)
                    guid = incoming
                    verified_at = time.monotonic()
                    logger.info("已核对仪器编号，开始接收实时数据")
                received(Sample(int(at), name, reading, battery=bars))
                if sync and download is None:
                    download = asyncio.create_task(sync.run(client, guid, name))
        finally:
            if verified_at is not None:
                logger.info("本次数据接收结束，持续 %.1f 秒", time.monotonic()-verified_at)
            if download:
                download.cancel()
                await asyncio.gather(download, return_exceptions=True)


async def collect(history: History, status, received, sync=None):
    """Keep trying until cancelled. Remember the device across reconnects."""
    last = history.latest()
    target = last.device if last else None
    saved = last.minute if last else None
    delay = 1

    def on_packet(sample):
        nonlocal target, saved, delay
        target, delay = sample.device, 1
        inserted = False
        if saved != sample.minute:
            try:
                inserted = history.save(sample)
                saved = sample.minute
            except sqlite3.Error:
                logger.exception("无法保存记录")
                status("error", "写入失败，请检查剩余磁盘空间和文件权限")
                received(sample, False)
                return
        status("live", "蓝牙已连接")
        received(sample, inserted)

    while True:
        try:
            await stream(target, status, on_packet, sync)
        except MonitorError as exc:
            reason = str(exc)
            logger.warning("%s，%s 秒后重试", reason, delay)
        except Exception:
            logger.exception("蓝牙异常")
            reason = "连接失败，请检查电脑蓝牙和设备状态"
        status("retry", Message("{}，{} 秒后重试", Message(reason), delay))
        await asyncio.sleep(delay)
        delay = min(5, delay * 2)


if __name__ == "__main__":
    # Console mode for diagnostics without the GUI.
    from datetime import datetime

    def show(sample, inserted):
        timestamp = datetime.fromtimestamp(sample.timestamp)
        print(timestamp, "已保存" if inserted else "实时", sample.reading, flush=True)

    try:
        asyncio.run(collect(History(), lambda _, msg: print(msg, flush=True), show))
    except KeyboardInterrupt:
        pass
