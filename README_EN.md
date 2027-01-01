# ESPP4-A AI Quota Dashboard

[中文说明](README.md) · [Firmware and companion](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/tag/v1.0.0) · [Setup and flashing](docs/FLASH.md) · [Data sources](agent/SOURCES.md)

A Chinese-language 854×480 touchscreen dashboard for the SmartArduino ESPP4-A DevKit v1.1 with its 5-inch display, ST7102 LCD, ST7123-compatible touch and 16 MB flash. A Python companion collects usage on a computer. The display reads aggregates over a trusted LAN.

![LVGL rendering using synthetic demonstration data](docs/dashboard.png)

**v1.0.0 is a pre-release.** The screenshot shows demo values. The ESP-IDF build, local HTTP parser tests and LVGL simulated touch tests have passed. Physical hardware and live accounts have not been tested.

## Quick start

Back up the board before flashing. The release replaces the bootloader, partition table and app. It targets ESP32-P4 silicon revisions v3.1 to v3.99 with a single 6 MiB factory partition. Use the release ZIP with the matching ESPP4-A module only. Extract all files, verify the ZIP checksum and follow [the flash instructions](docs/FLASH.md).

- Choose **连接 → 本地演示** for a self-contained demo. Tap a card for details or the power icon to turn off the backlight. Tap the display to wake it.
- For a LAN demo, exit local demo mode and connect Wi-Fi. From the extracted directory, run the companion with Python 3.10+.

```sh
python agent/ai_quota_agent.py --demo --lan --host-name WORK-PC
```

- Choose **连接** on the display. Confirm the advertised host name and address before pairing. You can also enter a private IPv4 address and optional port. Press Ctrl+C to stop the demo.
- For real readings, configure the [sources](agent/SOURCES.md). Try `--live --once` locally before using `--live --lan`. Codex uses the signed-in CLI, Claude Code requires a status line exporter, and Google shows supplied counts or a Cloud Monitoring project estimate against a user-defined limit. Gemini App subscription balances are unavailable. Monthly API costs require user-supplied aggregates.

The companion binds to loopback by default. **Use `--lan` on a trusted network only.** HTTP on TCP 8765 is unauthenticated and unencrypted. Anyone with access can read usage and request refreshes. UDP 8766 advertises the host. Wi-Fi credentials and the paired address reside in unencrypted NVS on the board.

## Build

Use ESP-IDF v5.5.3 with the ESP32-P4 toolchain. The board support package is a pinned Git submodule. To fetch it and build the firmware, run the following in an activated IDF shell.

```sh
git clone --recurse-submodules https://github.com/SmartArduino/esp32-p4-ai-quota.git
cd esp32-p4-ai-quota
idf.py build
python tools/package.py
python -B -m unittest discover -s agent -v
```

The Linux host tests in `test/protocol.sh` and `test/preview.sh` use the IDF cJSON source and the managed LVGL dependency. See the [Chinese README](README.md) for prerequisites.

This is an independent ESP-IDF implementation inspired by the [F101S3 dashboard](https://ksdiy.top/f101/releases/#ai_quota). The original Allwinner image is excluded. Compatibility with the original desktop companion is unverified. Use the bundled P4-AIQ/1 companion.

See [LICENSE](LICENSE) and [NOTICE](NOTICE). The proprietary [p4_wireless driver](https://github.com/SmartArduino/ESPP4-A/blob/6a5090f5a6b6cb0c6c97238dc179451954e53a46/components/p4_wireless/LICENSE) is restricted to authorized ESPP4-A hardware.
