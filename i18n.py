"""Translate at the display boundary. Stored readings and settings keep stable keys."""

from dataclasses import dataclass


class Message:
    """A formatted status that can be rendered again after a language change."""

    def __init__(self, source, *args):
        self.source = source
        self.args = args

    def __str__(self):
        return ZH(self)


@dataclass(frozen=True)
class Translator:
    code: str = "zh"

    def __call__(self, source, *args):
        if isinstance(source, Message):
            args = source.args
            source = source.source
        text = ENGLISH.get(source, source) if self.code == "en" else source
        if not args:
            return text
        return text.format(*(self(a) if isinstance(a, Message) else a for a in args))


ZH = Translator()
EN = Translator("en")


def language(settings):
    return EN if settings.value("language") == "en" else ZH


TIMELINE_HELP = (
    "看更早的记录：向右拖动曲线，或向左拖动下方滑块。\n"
    "在图上滚动滚轮微调，点击左右箭头翻页。\n"
    "点「回到最新」或将滑块拖到最右侧，恢复自动跟随。\n"
    "选中滑块后可用方向键微调、Home 到最早、End 到最新。\n"
    "1 分钟图逐条显示推送。打开「历史记录 → 逐条推送」，双击一行可回看。"
)

ENGLISH = {
    "Temtop M10+  ·  空气质量监测": "Temtop M10+  ·  Air quality monitor",
    "逐条保存推送": "Logs each reading",
    "切换到浅色模式": "Switch to light mode",
    "切换到暗色模式": "Switch to dark mode",
    "实时读数": "Live readings", "上次读数": "Last readings",
    "分级标准": "Ratings", "历史记录": "History",
    "暂停采集": "Pause", "继续采集": "Resume",
    "导出 CSV": "Export CSV",
    "导出电脑与仪器合并的分钟记录": "Export all minute records from the PC and monitor",
    "最小化": "Minimize", "最大化": "Maximize", "还原": "Restore", "关闭": "Close",
    "收至托盘或退出程序": "Hide in tray or quit",
    "收至托盘": "Hide in tray", "退出程序": "Quit", "显示窗口": "Show window",
    "空气质量指数": "Air quality", "原始值": "raw",
    "温度": "Temperature", "相对湿度": "Humidity",
    "优": "Good", "良": "Fair", "差": "Poor", "未分级": "Unrated",
    "范围内": "In range", "偏低": "Low", "偏高": "High", "偏干": "Dry", "偏湿": "Humid",
    "查看{}历史趋势 · 小图显示最近 15 分钟": "View {} history · Preview shows the last 15 minutes",
    "1 分钟": "1 min", "15 分钟": "15 min", "1 小时": "1 h", "6 小时": "6 h",
    "24 小时": "24 h", "7 天": "7 d",
    "滑动时间轴": "Timeline", "操作说明": "How to scroll",
    "上一时段": "Previous interval", "下一时段": "Next interval",
    "已到最新": "Latest", "回到最新": "Go live",
    "最低": "Min", "平均": "Avg", "最高": "Max",
    "回看": "history", "实时": "live", "趋势": "trend",
    "这段时间还没有记录": "No readings in this interval",
    "这一分钟没有推送，可在「历史记录 → 逐条推送」回看":
        "No readings in this minute. Browse History → All readings.",
    "等待设备推送": "Waiting for live readings",
    "已显示全部推送": "All readings are visible",
    "已显示全部记录，试试更短的时段": "All records fit. Try a shorter interval.",
    "已显示全部分钟记录": "All minute records are visible",
    "暂无记录": "No records", "正在回看": "Viewing history",
    "上次记录  {}": "Last saved  {}",
    "设备推送": "Readings", "分钟记录": "Minute records", "{} {:,} 条": "{}  {:,}",
    "读取历史记录失败": "Could not load history",
    TIMELINE_HELP: (
        "For older readings, drag the chart right or the slider left.\n"
        "Scroll over the chart for smaller steps. Use the arrows to page.\n"
        "Select Go live or drag the slider all the way right to follow new readings.\n"
        "Focus the slider for arrow keys, Home (oldest) and End (latest).\n"
        "1 min shows individual readings. Double-click a row in History → All readings to review it."
    ),

    # Rating guide and seasons
    "M10+ 指标分级": "M10+ rating guide",
    "M10+ 三色指示灯": "M10+ indicator lights", "指标": "Metric",
    "TVOC 使用仪器原始值。超出表中范围时显示“未分级”。":
        "TVOC uses the raw device value. Readings outside the table are unrated.",
    "温湿度分级": "Temperature and humidity", "适用季节": "Season",
    "温湿度分级季节": "Season for temperature and humidity",
    "季节": "Season", "自动匹配月份": "Auto months",
    "自动": "Automatic", "冬季": "Winter", "春秋季": "Spring / fall", "夏季": "Summer",
    "12–2 月": "Dec–Feb", "3–5 月、9–11 月": "Mar–May, Sep–Nov", "6–8 月": "Jun–Aug",
    "区间含两端。温度分为偏低、范围内、偏高，湿度分为偏干、范围内、偏湿。":
        "Both limits are included. Values outside the range are marked low or high "
        "for temperature and dry or humid for humidity.",
    "冬夏按 GB/T 18883—2022 表 1。春秋默认值借鉴天津生态城住宅设计导则。":
        "Winter and summer follow GB/T 18883–2022, Table 1. Spring and fall defaults "
        "use the Tianjin Eco-City residential design guidelines.",
    "自动模式按记录月份分级。手动选择会同时更新历史与导出标注，原始读数不变。":
        "Automatic uses the month of each reading. A manual season also changes the labels "
        "in history and exports. Raw values stay the same.",

    # Records and exports
    "历史记录  ·  Temtop M10+": "History  ·  Temtop M10+",
    "仪器历史": "Device history", "逐分钟明细": "Minute details",
    "逐条推送": "All readings", "导出当天推送": "Export day's readings",
    "当天共 {:,} 条推送。双击任一行，在 1 分钟曲线中回看该时刻。":
        "Readings for this day: {:,}. Double-click a row to see it on the 1-minute chart.",
    "当天没有逐条推送。升级前的记录请在「逐分钟明细」查看。":
        "No individual readings for this date. Check Minute details for records from older versions.",
    "立即同步": "Sync now", "导出仪器记录": "Export device records",
    "导出全部记录": "Export all records", "CSV 文件 (*.csv)": "CSV files (*.csv)",
    "仪器可能不再向手机 App 提供已同步的记录。重复时间只保存一次。":
        "Synced records may no longer be available to the mobile app. Duplicate minutes are saved only once.",
    "连接仪器后可同步，已保存的历史仍可查看。":
        "Connect the monitor to sync. Saved history is still available.",
    "已保存 {:,} 条仪器记录，时间来自仪器时钟。":
        "Saved device records: {:,}. Timestamps use the monitor’s clock.",
    "当天共 {:,} 分钟有记录。同一分钟优先使用电脑采样，缺失时使用仪器记录。":
        "Minutes recorded: {:,}. Device records fill gaps in the PC history.",
    "本地时间": "Local time", "设备": "Device ID", "来源": "Source",
    "仪器": "Device", "电脑": "PC", "无记录": "No data",
    "TVOC\n原始值": "TVOC\nraw", "温度\n°C": "Temp.\n°C",
    "湿度\n%": "Humidity\n%", "电量\n格": "Battery\nbars",
    "温度 (°C)": "Temperature (°C)", "相对湿度 (%)": "Relative humidity (%)",
    "TVOC (原始值)": "TVOC (raw)", "{} 等级": "{} rating",
    "温度状态": "Temperature status", "湿度状态": "Humidity status",
    "电量 (格/4)": "Battery (bars/4)",
    "请选择扩展名为 .csv 的文件": "Choose a file with a .csv extension.",
    "导出失败": "Export failed", "导出完成": "Export complete",
    "已导出 {:,} 条记录到\n{}": "Records exported: {:,}\n{}",

    # Device state, retries and history transfers
    "正在启动": "Starting", "连接中": "Connecting", "已连接": "Connected",
    "等待重连": "Reconnecting", "等待读数": "Waiting for data", "已暂停": "Paused",
    "断开中": "Disconnecting", "采集异常": "Recording error", "数据超时": "Data timeout",
    "蓝牙已连接": "Connected", "正在等待新数据": "Waiting for new readings",
    "{}  更新": "Updated  {}", "{}/4 格": "{}/4 bars",
    "等待仪器报告电量": "Waiting for a battery reading",
    "检测仪电量，最多四格": "Monitor battery, up to four bars", "检测仪电量": "Battery",
    "正在等待蓝牙连接": "Waiting for Bluetooth",
    "等待查询仪器历史": "Waiting to check device history",
    "正在释放蓝牙连接": "Disconnecting Bluetooth",
    "采集已暂停，蓝牙已断开": "Recording paused, Bluetooth disconnected",
    "无法开始采集，请检查数据库或日志": "Could not start recording. Check the database or log.",
    "设备编号格式异常": "Invalid device ID",
    "数据包编号与已记录的仪器不符": "Device ID does not match the saved monitor",
    "蓝牙链路已断开": "Bluetooth disconnected",
    "推送延迟，正在主动读取": "Updates delayed. Requesting a reading",
    "持续未收到有效数据，重新连接": "No valid readings received",
    "正在搜索 M10+": "Searching for M10+",
    "未发现设备，请检查电源、距离及手机 App 连接": "Monitor not found. Check power, range and the mobile app",
    "正在连接 M10+": "Connecting to M10+",
    "已连接，等待传感器数据": "Connected. Waiting for sensor data",
    "Windows 报告蓝牙连接断开": "Windows reported a Bluetooth disconnect",
    "写入失败，请检查剩余磁盘空间和文件权限": "Could not save readings. Check disk space and permissions.",
    "连接失败，请检查电脑蓝牙和设备状态": "Connection failed. Check Bluetooth and the monitor",
    "{}，{} 秒后重试": "{}. Retrying in {} s",
    "正在同步…": "Syncing…", "正在查询仪器历史…": "Checking device history…",
    "仪器历史目录无效": "Invalid history directory",
    "仪器历史目录不完整": "Incomplete history directory",
    "仪器记录长度为 {}，无法识别": "Unsupported record length of {} bytes",
    "仪器历史记录不完整": "Incomplete device record",
    "仪器历史时间或数值异常，请检查仪器时钟": "Invalid timestamp or reading. Check the device clock.",
    "仪器标识或历史数据校验失败": "Device ID or record validation failed",
    "仪器未返回历史记录，已保留本地数据": "No records returned. Local history is unchanged.",
    "仪器重复返回同一批记录": "The monitor returned the same batch twice",
    "仪器目录与实际条数不符": "Record count differs from the device directory",
    "正在读取仪器历史  {} / {}": "Reading device history  {} / {}",
    "仪器返回 {} 条，本次新增 {} 条": "Received {} records, added {}",
    "仪器有 {} 条记录可同步": "Records available to sync: {}",
    "仪器暂无可同步记录": "No new records on the monitor",
    "仪器历史查询超时，可重新同步": "History request timed out. Try syncing again.",
    "历史同步失败，{}": "Sync failed. {}",
    "同步未完成，请稍后重试": "Sync incomplete. Try again later.",
    "程序正在启动，或数据目录无法写入。": "The app is starting, or the data folder is not writable.",
    "Temtop 启动失败": "Temtop startup failed",
}
