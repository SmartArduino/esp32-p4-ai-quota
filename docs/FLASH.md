# ESPP4-A AI 额度看板 v1.0.0 烧录与首测

**测试版，尚未上板。** 适用四博 ESPP4-A DevKit v1.1 配套 5 英寸触摸屏，ST7102、ST7123 兼容触控，16 MB Flash，ESP32-P4 芯片修订版 v3.1 至 v3.99。请勿将本包写入 F101S3 或其他型号的 P4 开发板。原全志 IMG 也不能写入 ESPP4-A。

## 写入前

本包会替换引导、分区表和应用。请先备份已有系统与数据，尤其是使用 PXA、小智或其他分区布局的板子。核对模组、芯片版本和串口，保留可恢复的原版固件。新分区使用 `0xa000` 至 `0xefff` 作为 NVS，旧布局的数据可能与它冲突。本程序不会自动擦除不兼容的 NVS。

1. 从 [GitHub Release](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/tag/v1.0.0) 下载 `ai-quota-espp4a-1.0.0.zip` 和同名 `.sha256` 文件，核对 ZIP 的 SHA-256。解压后保持目录结构。
2. 在 ESP-IDF v5.5.3 命令行中进入**解压目录**，将 `COMxx` 替换成实际串口。下列示例使用 esptool 4.13.0。先运行第一行并核对设备，确认已备份后再运行第二行。

```powershell
python -m esptool --chip esp32p4 --port COMxx chip_id
python -m esptool --chip esp32p4 --port COMxx --baud 460800 write_flash "@flash_args"
```

`flash_args` 已指定 DIO、80 MHz、16 MB，写入下列文件。`ai_quota.bin` 只包含应用，不能单独写到地址 0。使用单个 6 MiB factory 应用分区，本版没有 A/B 切换功能。

| 偏移 | 文件 |
| --- | --- |
| `0x2000` | `bootloader/bootloader.bin` |
| `0x9000` | `partition_table/partition-table.bin` |
| `0x10000` | `ai_quota.bin` |

## 首次运行

1. 在屏幕上点“连接 → 本地演示”，断网时也能查看三张卡片。点卡片检查详情，点电源图标关背光，轻触屏幕唤醒。再点“连接 → 退出本地演示”。
2. 点 Wi-Fi 图标连接可信局域网。电脑也连入该网络，在解压目录下使用 Python 3.10 或更新版本启动助手。

```sh
python agent/ai_quota_agent.py --demo --lan --host-name WORK-PC
```

3. 在屏幕上点“连接”，核对 `WORK-PC` 和 IP 后点“连接发现的电脑”。收不到广播时手动输入电脑的私网 IPv4 地址，端口默认 8765。图中 66%、13%、82% 均为演示数据。
4. 停止助手，检查屏幕在下一轮取数失败后隐藏旧值。重启助手后检查自动恢复。真实来源配置见 [助手说明](https://github.com/SmartArduino/esp32-p4-ai-quota/blob/v1.0.0/agent/SOURCES.md)。压缩包内附 `agent/README.md` 和 `agent/SOURCES.md`。

电脑助手默认仅监听本机。`--lan` 允许同网络的设备读取用量并请求刷新，使用未加密、无认证的 HTTP。请仅在可信网络启用，限制入站访问范围，不要映射到公网。当前 Wi-Fi 凭据与选定的电脑地址保存在未加密的 NVS 中。“清除电脑连接”只清除电脑地址。勿公开整片 Flash 备份。
