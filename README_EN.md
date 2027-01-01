# ESPP4-A AI Quota Dashboard

[中文说明](README.md) · [Windows x64 EXE](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe) · [Firmware and companion](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/tag/v1.0.0) · [Setup and flashing](docs/FLASH.md) · [Data sources](agent/SOURCES.md)

A Chinese-language 854×480 touchscreen dashboard for the SmartArduino ESPP4-A DevKit v1.1 with its 5-inch display, ST7102 LCD, ST7123-compatible touch and 16 MB flash. A Python companion collects usage on a computer. The display reads aggregates over a trusted LAN.

![LVGL rendering using synthetic demonstration data](docs/dashboard.png)

**v1.0.0 is a pre-release.** The screenshot shows demo values. The ESP-IDF build, local HTTP parser tests and LVGL simulated touch tests have passed. Physical hardware and live accounts have not been tested.

**Board site:** [flash this firmware from the browser (beta)](https://p4a.doit.am/en/flash/?app=quota) · [project page](https://p4a.doit.am/en/apps/quota/) · [wiring and tutorials](https://p4a.doit.am/en/docs/)

## Windows desktop assistant

[Download the standalone x64 EXE](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe) and verify the [SHA-256 checksum](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe.sha256). This build is unsigned. It includes Python and the optional Google monitoring client. The interface is in Chinese. Start it without arguments to preview demo values. It opens no listener until you click **启动服务** (start service). To connect a board, check **允许 P4-A 通过局域网连接** on a trusted LAN first. Select the advertised computer in **连接** on the display. Stop the service before changing data sources. Closing the window stops the service.

## Quick start

Back up the board before flashing. The release replaces the bootloader, partition table and app. It targets ESP32-P4 silicon revisions v3.1 to v3.99 with a single 6 MiB factory partition. Use the release ZIP with the matching ESPP4-A module only. Extract all files, verify the ZIP checksum and follow [the flash instructions](docs/FLASH.md).

- Choose **连接 → 本地演示** for a self-contained demo. Tap a card for details or the power icon to turn off the backlight. Tap the display to wake it.
- For a LAN demo, exit local demo mode and connect Wi-Fi. Use the EXE above or run the Python 3.10+ companion from the extracted directory.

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

## Related projects

Other open-source projects for the same ESPP4-A board. Most of the applications build but have not been tested on a board yet. Each README states its status.

- [ESPP4-A](https://github.com/SmartArduino/ESPP4-A): board documents, drivers and examples
- [esp32-p4-cast](https://github.com/SmartArduino/esp32-p4-cast): wireless display for Android phone mirroring, a PC screen shared from the browser, photos, and AirPlay and DLNA music
- [esp32-p4-bambu-panel](https://github.com/SmartArduino/esp32-p4-bambu-panel): touch panel for several Bambu Lab printers
- [esp32-p4-mijia-panel](https://github.com/SmartArduino/esp32-p4-mijia-panel): Mi Home wall panel, signed in with a QR code
- [esp32-p4-matter-panel](https://github.com/SmartArduino/esp32-p4-matter-panel): Matter controller with a touch screen: scan a device's QR code with the camera, then control lights, blinds, climate, locks and sensors over the local network
- [esp32-p4-home-hub](https://github.com/SmartArduino/esp32-p4-home-hub): smart-home hub with a built-in MQTT broker and automations
- [esp32-p4-ha-panel](https://github.com/SmartArduino/esp32-p4-ha-panel): Home Assistant touch panel with camera streaming
- [esp32-p4-music-player](https://github.com/SmartArduino/esp32-p4-music-player): touch-screen music terminal
- [esp32-p4-live-voice](https://github.com/SmartArduino/esp32-p4-live-voice): live voice and video conversation with the OpenAI Live API
- [xiaozhi-esp32-p4-a](https://github.com/SmartArduino/xiaozhi-esp32-p4-a): XiaoZhi AI voice assistant
- [esp32-p4-airscope](https://github.com/SmartArduino/esp32-p4-airscope): dual-band Wi-Fi analyzer and BLE scanner
- [tessera-deck](https://github.com/SmartArduino/tessera-deck/tree/espp4-a): touch macro panel for a PC, connected over USB
- [PXA](https://github.com/SmartArduino/pxa-workspace/blob/master/README.en.md): an app system for ESP32 devices
- [awesome-esp32-p4](https://github.com/SmartArduino/awesome-esp32-p4): list of open-source ESP32-P4 projects
