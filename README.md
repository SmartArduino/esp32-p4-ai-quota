# ESPP4-A AI 额度看板

[Windows x64 电脑助手 EXE](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe) · [固件下载](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/tag/v1.0.0) · [烧录指南](docs/FLASH.md) · [数据源配置](agent/SOURCES.md) · [F101S3 固件分析](docs/F101.md) · [English](README_EN.md)

用一块 ESPP4-A 触摸屏查看 Codex、Claude Code 和 Gemini API 的用量。电脑助手在本机汇总数据，屏幕通过局域网读取。点任意卡片可以查看已用比例、剩余额度和重置倒计时。

![LVGL 实际渲染的 AI 额度看板，三家剩余 66%、13%、82%，均为演示数字](docs/dashboard.png)

**v1.0.0 是待上板验证的预发布版。** 上图是 LVGL 9.2.2 软件渲染结果，使用电脑助手的演示快照。套餐、费用和额度都是示例。已完成 ESP-IDF 编译、镜像检查、电脑本机回环协议测试和模拟触摸测试，尚未接入实体开发板或真实账号。

**开发板资料站：** [网页烧录这个固件（测试版）](https://p4a.doit.am/flash/?app=quota) · [项目介绍](https://p4a.doit.am/apps/quota/) · [接线和上手教程](https://p4a.doit.am/docs/)

## Windows 电脑助手

[下载独立 EXE](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe) · [SHA-256](https://github.com/SmartArduino/esp32-p4-ai-quota/releases/download/v1.0.0/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe.sha256) · [使用说明](agent/README.md)

双击即可运行，无需安装 Python。打开后默认显示模拟值，尚未启动服务。要连接 P4-A，请先将屏幕和电脑连到同一可信局域网，勾选“允许 P4-A 通过局域网连接”，点击“启动服务”，然后在屏幕“连接”页选择 `P4-PC`。切换来源前请先停止服务。Windows 版未签名，下载后请核对摘要。

![Windows 电脑助手的演示界面](docs/windows-assistant.png)

## 先跑起来

1. 下载 Release 中的 `ai-quota-espp4a-1.0.0.zip`，按[烧录指南](docs/FLASH.md)备份并写入配套的 **ESPP4-A DevKit v1.1、5 英寸屏、16 MB Flash**。只想看界面时，在屏幕点“连接 → 本地演示”，不需要电脑。
2. 若要连接电脑，先退出本地演示，点右上角 Wi-Fi 图标，让屏幕与电脑进入同一个可信局域网。使用上面的 EXE 即可。选择 Python 版时，在解压目录用 Python 3.10+ 运行下方命令。

```sh
python agent/ai_quota_agent.py --demo --lan --host-name WORK-PC
```

3. 点“连接”，核对电脑名与 IP，点“连接发现的电脑”。如果收不到 UDP 广播，输入电脑的私网 IPv4 地址，例如 `192.168.1.20:8765`。不写端口时默认 8765。
4. 确认屏幕显示“演示”后，点击“停止服务”或用 Ctrl+C 停止命令行助手。按[数据源配置](agent/SOURCES.md)设置所需来源，在 Windows 版选择“实时采集”并重新启动服务。命令行版执行以下命令。第一行只在本机查看，第二行在局域网提供数据。

```sh
python agent/ai_quota_agent.py --live --once
python agent/ai_quota_agent.py --live --lan --host-name WORK-PC
```

## 三张卡片的数据来自哪里

| 卡片 | 实际来源 | 使用限制 |
| --- | --- | --- |
| OpenAI | 已登录的本机 Codex CLI，通过 App Server 读取额度窗口 | 需要 CLI 及账号提供对应字段。不能反映所有 ChatGPT 功能的额度 |
| Anthropic | Claude Code 的 `statusLine` 输出 | 需先配置导出脚本。缺少窗口或长期无更新时会隐藏数值 |
| Google | 自己提供的请求汇总，或可选的 Cloud Monitoring 项目请求计数 | 按自定每日上限估算，不读取 Gemini App 订阅余额 |
| 月度费用 | 自己提供的费用与可选预算 | 不自动查询账单。缺少金额时不展示费用 |

也可以用 `--file` 导入自有的汇总 JSON，详见[电脑助手和协议说明](agent/README.md)。助手只向屏幕发送显示用的数字和短文本，请勿在自定义字段中放入隐私信息。

- 大圆环和进度条显示**剩余**比例。请求数和费用同时显示实际用量。到达某个窗口的重置时间后隐藏该项，其他有效窗口继续显示。超过 10 分钟未更新的来源隐藏全部旧读数。
- 屏幕大约每 10 秒读取一次助手缓存。点“刷新”请求重新采集，2 秒后复查。助手通常每分钟自动采集，手动刷新至少间隔 15 秒。电脑离线后隐藏数值，约每 5 秒重试。
- 电源键只关闭背光，轻触屏幕唤醒。重启保留已选电脑地址和成功连接的 Wi-Fi。点“连接 → 清除电脑连接”解除绑定。
- **只在可信局域网使用。** `--lan` 开放明文 HTTP，默认 TCP 8765，UDP 8766 用于发现。能访问端口的设备可以查看用量并请求刷新。请限制防火墙范围，勿映射公网。板端 NVS 没有加密。

## 与 F101S3 的关系

参考 [KSDIY AI 额度看板 1.0.1](https://ksdiy.top/f101/releases/#ai_quota) 的操作和显示方式，在 ESP-IDF 上重新实现。原版为全志 IMAGEWTY 镜像，含两个相同的 RTOS 包，不适用于 ESP32-P4。P4-A 使用独立的引导与单应用分区、ST7102 显示和 ST7123 兼容触摸，横屏 854×480。

原版样本可确认电脑助手、发现信标和两个 HTTP 路径等线索，但未确认完整报文格式。请使用随包提供的 P4-AIQ/1 助手。仓库不包含原版 IMG，未验证与 F101 电脑助手互通。[分析记录及复核方法](docs/F101.md)

## 从源码构建

推荐 ESP-IDF v5.5.3，目标芯片 ESP32-P4 v3.1 至 v3.99。请使用递归克隆取得板级子模块。GitHub 自动生成的源码 ZIP 不包含子模块内容。第一次构建需要联网解析 ESP 组件依赖。

```sh
git clone --recurse-submodules https://github.com/SmartArduino/esp32-p4-ai-quota.git
cd esp32-p4-ai-quota
idf.py build
python tools/package.py
```

如果已经克隆，运行 `git submodule update --init --recursive`。`sdkconfig.defaults` 指定了目标和屏幕配置。打包脚本核对芯片、镜像摘要和分区大小后，将烧录文件、助手、说明、许可和 SHA-256 校验清单放入 `dist/`。

| 目录或文件 | 用途 |
| --- | --- |
| `main/board.c`、`net.c`、`wifi_ui.c` | 屏幕、背光、触摸和配网 |
| `main/client.c`、`quota.c`、`ui.c` | 发现、轮询、时间判断、协议解析与 LVGL 看板 |
| `agent/` | Python 助手、采集器和离线测试 |
| `tools/`、`test/` | 打包、字体、样本复核、协议和触摸测试 |
| `third_party/ESPP4-A` | 固定版本的板级支持与匹配模组的无线驱动 |

## 复核测试

```sh
python -B -m unittest discover -s agent -v
python tools/generate_font.py --check
```

在 Linux 或 WSL 下运行以下脚本。需要已包含 cJSON 的 ESP-IDF v5.5.3、Python 3.10+、GCC、glibc 2.38+、CMake、Ninja 和 libpng 开发包。先执行 `idf.py build` 获取 LVGL。可将 ESP-IDF 目录作为脚本第一个参数或设置 `IDF_PATH`。

```sh
bash test/protocol.sh
bash test/preview.sh
```

协议测试通过本机 HTTP 读取两条接口，用固件的 C 解析器检查返回值并运行 ASan 和 UBSan。预览测试使用真实 LVGL、字体和界面代码，模拟网络、背光和触摸输入，生成 `docs/dashboard.png` 与 `logs/` 下的状态图。实际屏幕时序、无线链路、触摸方向和账号读数仍需实测。

## 相关项目

同一块 ESPP4-A 开发板上的其他开源项目。应用类项目大多刚编译通过，还没有上板测试，状态以各仓库说明为准。

- [ESPP4-A](https://github.com/SmartArduino/ESPP4-A)：开发板资料、驱动和示例
- [esp32-p4-cast](https://github.com/SmartArduino/esp32-p4-cast)：无线投屏接收器，支持安卓手机镜像、浏览器共享电脑屏幕、照片，以及隔空播放和 DLNA 音乐
- [esp32-p4-bambu-panel](https://github.com/SmartArduino/esp32-p4-bambu-panel)：拓竹无线屏，查看和控制多台打印机
- [esp32-p4-mijia-panel](https://github.com/SmartArduino/esp32-p4-mijia-panel)：米家中控屏，米家 App 扫码登录
- [esp32-p4-matter-panel](https://github.com/SmartArduino/esp32-p4-matter-panel)：Matter 中控屏，用板上的摄像头扫码添加设备，在局域网内控制灯、窗帘、空调、门锁和传感器
- [esp32-p4-home-hub](https://github.com/SmartArduino/esp32-p4-home-hub)：智能家居中枢，内置 MQTT 服务器和自动化
- [esp32-p4-ha-panel](https://github.com/SmartArduino/esp32-p4-ha-panel)：Home Assistant 触摸面板，带摄像头推流
- [esp32-p4-music-player](https://github.com/SmartArduino/esp32-p4-music-player)：触摸屏音乐终端
- [esp32-p4-live-voice](https://github.com/SmartArduino/esp32-p4-live-voice)：用 OpenAI Live API 实时语音和画面对话
- [xiaozhi-esp32-p4-a](https://github.com/SmartArduino/xiaozhi-esp32-p4-a)：小智 AI 语音助手
- [esp32-p4-airscope](https://github.com/SmartArduino/esp32-p4-airscope)：双频 Wi-Fi 分析仪和 BLE 扫描
- [tessera-deck](https://github.com/SmartArduino/tessera-deck/tree/espp4-a)：电脑的触摸快捷键面板，用 USB 连接
- [PXA](https://github.com/SmartArduino/pxa-workspace)：给 ESP32 设备用的应用系统
- [awesome-esp32-p4](https://github.com/SmartArduino/awesome-esp32-p4)：ESP32-P4 开源项目清单

## 来源和许可

本项目代码按 [Apache-2.0](LICENSE) 发布，例外见 [NOTICE](NOTICE)。板级和配网代码沿用 [SmartArduino ESPP4-A 中控工程](https://github.com/SmartArduino/esp32-p4-mijia-panel) 的实现。板级子模块来自 [SmartArduino/ESPP4-A](https://github.com/SmartArduino/ESPP4-A/tree/6a5090f5a6b6cb0c6c97238dc179451954e53a46)，[无线组件许可](https://github.com/SmartArduino/ESPP4-A/blob/6a5090f5a6b6cb0c6c97238dc179451954e53a46/components/p4_wireless/LICENSE)限制其仅用于授权的 ESPP4-A 模组。中文字体为思源黑体子集，见 [SIL OFL](main/font_cn.LICENSE.txt)。
