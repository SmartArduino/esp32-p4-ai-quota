# P4-A AI 额度看板电脑助手

电脑负责汇总额度，屏幕只接收显示用的数字和短文字。助手使用 Python 3.10 或更高版本，演示和文件模式只需标准库。配置真实数据源可能需要相应的命令行工具或可选的 Google Cloud Monitoring 依赖，详见 [数据源说明](SOURCES.md)。

## 快速试用

在项目的 `agent` 目录打开终端，先看一份演示快照，再启动仅本机可用的服务。

```sh
python ai_quota_agent.py --demo --once
python ai_quota_agent.py --demo
```

用浏览器访问 [本机看板数据](http://127.0.0.1:8765/board)。`demo` 应为 `true`，三个首项的已用百分比分别为 34、87、18，屏幕显示剩余 66%、13%、82%。按 Ctrl+C 停止服务。

屏幕和电脑连到同一个可信局域网后，运行下面的命令并在屏幕上选择 `WORK-PC`。

```sh
python ai_quota_agent.py --demo --lan --host-name WORK-PC
```

`--lan` 会监听所有 IPv4 网卡并发送局域网广播。HTTP 未加密、没有登录验证，能访问端口的设备可以查看用量和费用，也可以请求刷新。请仅在可信网络开启，将防火墙入站 TCP 规则限制在本地子网，勿将端口转发到公网。

如果路由器禁止广播，可在屏幕上手动输入电脑的局域网 IPv4 地址和 HTTP 端口，例如 `192.168.1.25:8765`。固件只接受 `10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16` 三个私网地址段。访客网络的客户端隔离可能同时拦截两种连接方式。

## 选择数据源

每次启动只选一种模式。

| 参数 | 数据来源 |
| --- | --- |
| `--demo` | 内置三家示例，完全离线，不读取本机账号 |
| `--live` | 调用 [sources.py](sources.py) 采集已配置的本机数据 |
| `--file PATH` | 读取用户提供的汇总文件，不调用 CLI |

首次使用真实数据建议先检查本机一次性输出，确认只含适合在局域网显示的内容。

```sh
python ai_quota_agent.py --live --once
python ai_quota_agent.py --live --lan --host-name WORK-PC
```

`--live` 默认尝试使用本机的 Codex CLI。设置环境变量 `P4_QUOTA_CODEX=off` 可以关闭该来源。Claude Code 需配置状态行导出，Gemini 需提供汇总数据或配置相应的监控来源。请参照 [数据源说明](SOURCES.md) 逐项设置，未配置的服务会显示缺失。

可选 `--port 8765` 修改 HTTP 端口。`--host-name` 默认使用 `P4-PC`，允许 1 到 31 个英文字母、数字或 `._-`。`--once` 输出一行 UTF-8 JSON 后退出，不开启监听或广播。服务默认绑定 `127.0.0.1`。

## 导入自己的汇总

将下方示例保存为 UTF-8 编码的 `quota.json`。`updated` 请使用**数据源实际采集时刻**的 Unix 秒数，示例时间仅演示格式。文件重新写入时保持原有数据的采集时间，只有取得新数据时才推进时间戳。推荐先写临时文件再用 `os.replace` 原子替换。

```json
{
  "providers": [
    {
      "id": "google",
      "plan": "Gemini API",
      "status": "live",
      "updated": 1770000000,
      "message": "项目每日请求数",
      "meters": [
        {"label": "今日请求", "used": 18, "reset": 0, "value": "176 / 1000"}
      ]
    }
  ]
}
```

```sh
python ai_quota_agent.py --file quota.json --once
python ai_quota_agent.py --file quota.json --lan
```

文件上限 64 KiB。`demo=true` 的快照禁止导入，演示请使用 `--demo`。只提供汇总数据，避免将账号、密钥、原始命令输出、聊天内容或其他隐私信息放进文件。助手会过滤未定义字段，合法的显示字段会直接发送到屏幕。

## 刷新与协议

这是本项目自定义的 P4-AIQ/1 协议，未验证与 F101 助手互通。

* 开启 `--lan` 后，每 5 秒向 IPv4 广播地址的 UDP 8766 端口发送 ASCII 报文 `P4-AIQ/1 8765 WORK-PC`。屏幕以报文源 IP 和报文中的端口连接电脑。
* `GET /board` 返回当前缓存。`GET /refresh` 请求后台重新采集，立即返回可用缓存，屏幕在后续轮询中获得新值。自动采集间隔为上一次完成后 60 秒。手动采集至少间隔 15 秒，已有采集进行时忽略重复请求。
* 两个接口均返回最多 4096 字节的 UTF-8 JSON，顶层字段为 `version`（整数 1）、`host`、`now`（电脑当前 Unix 秒）、`demo`（布尔值）和 `providers`（数组）。HTTP 请求不会修改采集时间。
* `providers` 顺序为 `openai`、`anthropic`、`google`。每家最多 3 个 `meters`。`status` 可取 `live`、`stale`、`missing` 或 `error`。未提供的来源自动补为 `missing`，重复或格式错误的来源标为 `error`。缺失或错误时清空该来源的数值。
* `live` 和 `stale` 需要至少一个有效格式的计量项，以及大于 0 且不晚于电脑当前时间的 `updated`。数据超过 600 秒或所有计量项的重置时间均已到达时，状态转为 `stale`，保留原时间。`reset` 是 Unix 秒，0 表示未指定。显示端应隐藏已到重置时间的单项。
* `used` 为已用百分比整数 0 到 100。没有百分比时填 -1 并提供非空 `value`。`plan`、`message`、`label`、`value` 的 UTF-8 字节上限依次为 47、95、39、47，`label` 必填。建议使用简短的单行文字。

## 离线测试

```sh
python -B -m unittest -v test_agent
```

测试使用临时汇总文件、模拟采集器和本机回环 HTTP 服务，不发送局域网广播，也不访问真实账号。
