"""M10+ indicator thresholds from the user's two model-specific charts."""

from datetime import datetime
from typing import NamedTuple

from i18n import ZH


class Grade(NamedTuple):
    label: str
    light: str
    ink: str
    tint: str


GOOD = Grade("优", "#82b521", "#3b6412", "#eef8db")
FAIR = Grade("良", "#f3ca09", "#805300", "#fff5c5")
POOR = Grade("差", "#db303b", "#aa202e", "#ffe7e8")
UNRATED = Grade("未分级", "#87979c", "#536872", "#eef2f4")

# Each column is inclusive. The M10+ reports PM2.5 in tenths and the others
# as integers. Leave observations outside the supplied ranges unclassified.
RANGES = {
    "pm25": ((0, 12), (12.1, 55.4), (55.5, None)),
    "aqi":  ((0, 50), (51, 150), (151, None)),
    "co2":  ((400, 1000), (1001, 1500), (1501, 5000)),
    "tvoc": ((1, 100), (101, 350), (351, 500)),
}
GRADES = (GOOD, FAIR, POOR)
NAMES = {"pm25": "PM2.5", "aqi": "AQI", "co2": "CO₂", "tvoc": "TVOC"}

# GB/T 18883-2022 Table 1 only specifies winter and summer. For spring
# and autumn the app borrows the residential design range cited in README.
CLIMATE = {
    "冬季": {"temperature": (16, 24), "humidity": (30, 60)},
    "春秋季": {"temperature": (20, 26), "humidity": (30, 60)},
    "夏季": {"temperature": (22, 28), "humidity": (40, 80)},
}
MONTHS = {"冬季": "12–2 月", "春秋季": "3–5 月、9–11 月", "夏季": "6–8 月"}
MODES = ("自动", *CLIMATE)
NORMAL = GOOD._replace(label="范围内")
LOW = Grade("偏低", "#4395d3", "#175482", "#e3f3ff")
HIGH = Grade("偏高", "#e79420", "#874900", "#fff0d4")


def season(timestamp, mode="自动"):
    if mode in CLIMATE:
        return mode
    month = datetime.fromtimestamp(timestamp).month
    if month in (12, 1, 2):
        return "冬季"
    if month in (6, 7, 8):
        return "夏季"
    return "春秋季"


def grade(key: str, value: float, timestamp=None, mode="自动") -> Grade | None:
    if key in ("temperature", "humidity") and timestamp is not None:
        low, high = CLIMATE[season(timestamp, mode)][key]
        if value < low:
            return LOW if key == "temperature" else LOW._replace(label="偏干")
        if value > high:
            return HIGH if key == "temperature" else HIGH._replace(label="偏湿")
        return NORMAL
    if key not in RANGES:
        return None
    for (low, high), level in zip(RANGES[key], GRADES):
        if value >= low and (high is None or value <= high):
            return level
    return UNRATED


def format_range(low, high):
    if high is None:
        return f"≥{low}"
    if low == 0:
        return f"≤{high}"
    return f"{low}–{high}"


def legend(key, timestamp=None, mode="自动", t=ZH):
    if key in ("temperature", "humidity"):
        suffix = " °C" if key == "temperature" else "%"
        names = [season(timestamp, mode)] if timestamp is not None else CLIMATE
        return "    ".join(f"{t(name)} {format_range(*CLIMATE[name][key])}{suffix}"
                           for name in names)
    return "    ".join(f"{t(level.label)} {format_range(*bounds)}"
                       for level, bounds in zip(GRADES, RANGES.get(key, ())))
