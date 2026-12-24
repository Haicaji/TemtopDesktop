# Temtop Desktop

[简体中文](README.md) · **English**

Connect a Temtop M10+ to a Windows PC over Bluetooth Low Energy (BLE) to monitor PM2.5, CO₂, AQI, TVOC, temperature, and relative humidity. Scroll through past readings, sync the device’s history, or export records to CSV. Readings stay on your PC. No vendor account, MQTT broker, or Home Assistant setup is required.

[Quick start](#quick-start) · [Timeline](#timeline) · [Device history](#device-history) · [Temperature and humidity](#temperature-and-humidity) · [Troubleshooting](#troubleshooting)

![Light mode with six live readings and a 15-minute PM2.5 trend](docs/screenshots/en/dashboard.png)

*The screenshots in this guide use simulated readings.*

## Quick start

You’ll need Windows 10 or 11, a BLE-capable Bluetooth adapter, a monitor whose Bluetooth name starts with `M10+_`, and Miniconda or Anaconda.

1. On GitHub, select **Code → Download ZIP** and extract the archive, or clone the repository with Git.
2. Turn on Bluetooth and the monitor. Disconnect the mobile app from the monitor. For the first connection, keep only the intended M10+ powered on nearby.
3. Open Anaconda Prompt in the project folder containing `environment.yml` and run the following commands.

```bat
conda env create -f environment.yml
conda activate TemtopDesktop
python -s main.py
```

Temtop Desktop scans automatically and remembers the device ID after receiving a valid reading. You only need to create the environment once. After that, double-click **启动监测.cmd** to start the app or bring its existing window to the front.

After updating, quit any running copy from the tray with **退出程序** (Quit), then double-click **启动监测.cmd** to load the new version.

## Everyday use

Select **EN** in the top-right corner to switch from Simplified Chinese to English. Select **中文** to switch back. Your choice takes effect immediately and is saved for next time.

| Task | How to do it |
| --- | --- |
| View a trend | Select a reading or its small chart to see the trend below. A short vertical line marks the selected sensor. |
| Change the theme | Select the moon in the title bar for dark mode or the sun for light mode. The app remembers your choice. |
| Pause or resume | **暂停采集** (Pause) disconnects Bluetooth. **继续采集** (Resume) reconnects. |
| Export all records | **导出 CSV** (Export CSV) saves the full merged minute history, including source, ratings, season, and battery level. Headers and text labels follow the interface language. Column order and readings stay the same. The file opens in Excel. |
| Move or resize a window | Drag the title bar to move a window. Double-click the main title bar to maximize or restore, or drag an edge to resize. |

## Timeline

Select **How to scroll** beside the chart title for a quick reminder.

1. Select **15 min**. Drag the chart **right** or the slider **left** to see earlier readings. Reverse the motion to see newer readings.
2. Scroll over the chart for small adjustments. Use the buttons beside the slider to move one page at a time. In the 15-minute view, the left button goes back 15 minutes.
3. Select **Go live** or drag the slider all the way to the right to follow new readings. With the slider focused, use the arrow keys for small steps, Home for the oldest readings, or End for the latest.

![Dark mode showing an hour of CO₂ history with the pointer over the 14:22 reading](docs/screenshots/en/timeline.png)

The live CO₂ reading at the top is 809 ppm. The tooltip on the chart shows the earlier reading of 1,048 ppm at 14:22.

The minimum, average, maximum, and count cover only valid readings in the visible interval. Hover over a point to see its timestamp, value, and rating. Switching sensors keeps the selected interval. The latest readings and 15-minute previews remain visible above the chart.

| View | Data shown |
| --- | --- |
| 1 minute | A 60-second window of individual readings. Scroll back to view readings from previous sessions. The chart leaves gaps across restarts and reconnects. |
| 15 minutes, 1 hour, 6 hours, 24 hours, 7 days | Saved minute records. The 15-minute view labels every minute. |

Switching between individual readings and minute summaries returns to the latest readings. When all records fit, a message replaces the slider. Try a shorter interval. If you have less than 15 minutes of saved data, keep recording or sync older device records.

## Review readings by date

Open **History** to see today's readings, newest first. Use the arrows to move one day at a time, pick a date, or select **Today** to return to the current day.

![History with timestamps down to the second and the Export day button in the upper right](docs/screenshots/en/history.png)

- The list shows every individual PC reading. For minutes without individual readings, it shows a saved minute record from an older version or a synced device record, in that order. It skips empty minutes.
- **Double-click a row** to review the reading. Individual readings open the **1 min** chart. Minute records open the **15 min** chart. You can find previous readings here even when the live chart is empty after restarting.
- **Export day** saves the selected date's list as CSV. To save only individual PC readings, choose **More → Export day’s PC readings only**. The main **Export CSV** button still saves minute summaries across all dates.

## System tray and battery

- Minimize sends the window to the taskbar. Select **×** or press **Alt+F4** to choose **收至托盘** (Hide in tray) or **退出程序** (Quit). Hiding preserves the current recording or paused state. Quitting stops recording and releases Bluetooth. Press Esc or click elsewhere to cancel. If the system tray is unavailable, closing the window quits the app.
- Double-click **后台监测.cmd** or run `python -s main.py --tray` to start in the tray. The app runs in the current Windows session and does not configure startup at login. Recording stops while the PC is asleep, signed out, or shut down.
- Click the tray icon or run **启动监测.cmd** again to restore the window. Right-click the icon to show the window (**显示窗口**), pause or resume recording, or quit.
- The title bar and tray tooltip show the 0–4 battery bars reported by the monitor. New PC records include the battery level when available. Missing values appear as a dash in the app and an empty field in CSV. The app does not estimate a percentage or charging status.

## Device history

**Syncing advances the monitor’s read position.** The mobile app may no longer be able to retrieve those records. The monitor may also return the last batch again.

1. Open **History**. Each connection checks how many records are available on the monitor. Look in the lower right for the result.
2. Select **More → Sync device history** and confirm to download the records. The app saves each valid batch and removes duplicates by minute. It leaves the device’s recording interval and stored data unchanged. If a sync is interrupted, start it again.
3. Select **More → Export device history** to save all device records as CSV, including those that overlap PC readings.

The app interprets timestamps in the PC’s local time zone. Device records use the monitor’s own clock. When both sources have a reading for the same minute, charts, the daily list, and the main CSV export use the PC reading. The original device reading remains available separately.

The test unit returned one sample per hour. Actual intervals depend on the monitor. A reported interval of zero can still accompany stored records. Missing minutes stay empty, and the chart leaves gaps in the line.

## M10+ ratings

Select **Ratings** to see the M10+ thresholds. Values outside the listed ranges appear as **Unrated**. Ratings are for display only and do not trigger the buzzer or change the device’s alarm settings.

<details>
<summary>View the rating guide and season selector</summary>

<img src="docs/screenshots/en/ratings.png" width="565" alt="M10+ rating thresholds and seasonal temperature and humidity ranges with Automatic selected">

</details>

| Metric | Green · 优 (Good) | Yellow · 良 (Fair) | Red · 差 (Poor) |
| --- | --- | --- | --- |
| PM2.5 (µg/m³) | ≤12 | 12.1–55.4 | ≥55.5 |
| AQI | ≤50 | 51–150 | ≥151 |
| CO₂ (ppm) | 400–1000 | 1001–1500 | 1501–5000 |
| TVOC (raw) | 1–100 | 101–350 | 351–500 |

## Temperature and humidity

Temperature labels are **偏低** (Low), **范围内** (In range), and **偏高** (High). Relative humidity labels are **偏干** (Dry), **范围内** (In range), and **偏湿** (Humid). Both endpoints are included. These labels compare individual readings with the selected ranges and cannot replace a formal indoor air quality assessment.

| Season | Months in automatic mode | Temperature | Relative humidity |
| --- | --- | --- | --- |
| Winter | December–February | 16–24 °C | 30%–60% |
| Spring and autumn | March–May, September–November | 20–26 °C | 30%–60% |
| Summer | June–August | 22–28 °C | 40%–80% |

[Table 1 of GB/T 18883—2022, Standards for Indoor Air Quality](https://www.ndcpa.gov.cn/doc/ucap/1625444428300685312/document/20230607/ZgwODgwF.pdf#page=6) covers winter and summer only. The app uses residential design ranges from the [Tianjin Eco-City guidelines for ultra-low-energy residential buildings, commentary on §3.1.1](https://www.eco-city.gov.cn/u/cms/www/202009/10152445x0q1.pdf#page=7) for spring and autumn. The month assignments and the use of these ranges in spring and autumn are app defaults.

Open **Ratings → Temperature and humidity → Season**. **Automatic** uses each record’s local month. Choose **Winter**, **Spring / fall**, or **Summer** to use one season for live readings, historical records, chart tooltips, and exports. This leaves raw readings unchanged. The app saves the language, season, and theme in `data/settings.ini`.

## Local data

- The PC saves each valid Bluetooth reading at its actual reception time, including repeated values. The interval depends on the monitor. The app also saves the first reading of each calendar minute as a separate minute summary, without duplicating that summary across restarts or reconnects.
- Records remain in `data/temtop.sqlite3` until you remove them. The app writes diagnostic events to `data/monitor.log`. Quit before backing up the database. Keep the `data/` folder out of public repositories.
- When the PC sleeps, the device disconnects, or the app exits, the PC cannot collect samples. The app leaves missing minutes blank. You can later sync readings that the monitor saved during that time.

## Troubleshooting

- **Monitor not found?** Move the monitor closer to the PC, disconnect the mobile app, and check Bluetooth and device power.
- **Switching to another M10+?** Quit the app, rename the existing `data/` folder to keep a backup, and restart the app with the new monitor nearby.
- **Temporary device name?** Some monitors advertise as `M10+_01234567890123456789`. Before saving readings or querying history, the app verifies the device ID from a validated notification. It discards data if the ID does not match the saved monitor.
- **Updates stopped?** After verifying the device ID, the app requests a current reading after 32 seconds of silence and waits another 38 seconds. If Windows reports a disconnect, the app begins reconnecting immediately. Retry delays grow from 1 to 5 seconds. Check `data/monitor.log` for connections, invalid packets, retries, and manual pauses.

## Development and testing

The app uses Python 3.12, Bleak, PyQt5, and SQLite. Once the environment exists, you can launch it with `conda run -n TemtopDesktop python -s main.py`. To run the offline tests, use the following commands.

```bat
conda activate TemtopDesktop
python -s -m unittest -v
```

To inspect live notifications, quit the desktop app and run `python -s collector.py` in the activated environment. This command saves readings to the same database. Press Ctrl+C to stop.

The app uses the AQI supplied by the monitor and preserves raw TVOC values. Protocol references include [innonate/temtop-m10-mqtt](https://github.com/innonate/temtop-m10-mqtt) for live readings and [er0603/temtop-m10plus-cli](https://github.com/er0603/temtop-m10plus-cli) for history queries and downloads.

## License

The project’s source code is available under the [MIT License](LICENSE). Third-party dependencies retain their own terms. See the [PyQt licensing information](https://www.riverbankcomputing.com/software/pyqt/).
