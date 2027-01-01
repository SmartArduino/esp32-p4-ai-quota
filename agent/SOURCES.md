# 实时数据源

在 `agent` 目录执行 `python ai_quota_agent.py --live --once`，可以先在电脑上查看一次结果。使用 `--live` 即允许助手启动本机的 Codex CLI，如已配置 Google Cloud 监控，也会通过官方客户端查询指定项目。只想使用示例或自己的完整面板快照时，选择 [助手说明](README.md) 里的 `--demo` 或 `--file`。

| 来源 | 采集方法 | 屏幕上的数字 |
| --- | --- | --- |
| OpenAI | 已登录的 Codex CLI | Codex 返回的时间窗口用量 |
| Anthropic | Claude Code 状态行 | 5 小时和 7 天窗口中可用的项 |
| Google | 自己的请求汇总，或可选的 Cloud Monitoring 估算 | 每日请求量与自设上限的比值 |
| API 花费 | 自己的月度费用汇总 | 美元金额，有月预算时还显示预算使用比例 |

助手不解析个人登录文件，不保存原始 CLI 响应，不根据账号推测套餐名。读数为**已用百分比**，看板换算成剩余百分比。超过 600 秒未更新的快照显示过期。窗口到达重置时刻后，助手等待新数据，不推算下一周期的用量。

## Windows EXE

Windows 电脑助手内置 Python、Google Cloud Monitoring 客户端及其时区数据，可跳过下方的 Python 依赖安装步骤。Codex CLI、Claude Code 和 Google 授权仍需按实际使用的数据源配置。启动前请确认相应工具可用，在窗口选择“实时采集”即可。

若使用 EXE 导出 Claude Code 状态行，可以将下方 JSON 示例里的 `command` 替换为 `C:/Tools/P4-AI-Quota-Assistant-1.0.0-windows-x64.exe claude`，请按实际位置修改路径。路径含空格时需在 JSON 中转义路径两侧的引号。单文件 EXE 每次都会启动运行环境，频繁更新状态行时可优先使用下方的 Python 脚本。

## 数据目录

默认目录是 Windows 的 `%USERPROFILE%\.p4-ai-quota\` 或 Linux、macOS 的 `~/.p4-ai-quota/`。可通过 `P4_QUOTA_DIR` 指定绝对路径。启用 Claude Code 时，确保状态行脚本和助手使用同一目录。请将这些文件留在本机用户目录中，避免放入仓库。助手不会自动修改任何 CLI 设置。

## Codex

安装并自行登录支持 [Codex App Server](https://developers.openai.com/codex/app-server/) 的 CLI 后，助手默认从 PATH 查找 `codex`。可将环境变量 `P4_QUOTA_CODEX` 设为可信可执行文件的绝对路径。若要关闭此来源，在启动助手的 PowerShell 窗口执行以下命令。

```powershell
$env:P4_QUOTA_CODEX = "off"
```

每次采集都通过 `codex app-server` 标准输入输出依次发送 `initialize`、`initialized` 及 `account/rateLimits/read`，不发起对话。请求超时为 8 秒，随后关闭子进程。优先取 `rateLimitsByLimitId.codex`，兼容 `rateLimits` 返回值。窗口长度和重置时间来自 `windowDurationMins` 与 `resetsAt`。CLI 未安装、未授权、协议不兼容或账号缺少额度字段时，不生成示例读数。

## Claude Code

按照 [Claude Code 状态行文档](https://code.claude.com/docs/en/statusline) 手动配置 `statusLine`。将下例脚本路径改为本机实际的绝对路径。已有自定义状态行时，请在原脚本中将同一份标准输入传给本脚本，并保留原来的输出。直接采用以下配置会改为显示简短的剩余额度。

```json
{
  "statusLine": {
    "type": "command",
    "command": "python \"C:/projects/p4-ai/agent/sources.py\" claude"
  }
}
```

该命令接收状态行 JSON，仅将 `rate_limits` 下 `five_hour` 和 `seven_day` 的 `used_percentage`、`resets_at` 及本机接收时间原子写入 `claude.json`。状态行输入可能包含会话信息，请勿保存或转发原始输入。通常需要支持额度的订阅和首次 API 响应。未提供窗口时显示缺失。状态行触发时间表示脚本最后收到数据的时间，服务端读数可能存在延迟。

## 请求和费用汇总

可在数据目录中创建 `usage.json`。所有来源均可省略。文件采用 UTF-8 编码，最大 64 KiB。以下仅示意格式，时间戳需替换为实际数值。

```json
{
  "google":    {"updated": 1770000000, "used": 176, "limit": 1000, "reset": 1770019200},
  "openai":    {"updated": 1770000000, "usd": 12.4, "budget": 50, "reset": 1772323200},
  "anthropic": {"updated": 1770000000, "usd": 86.12}
}
```

- `updated` 必填，使用实际采集时刻的 Unix 整数秒。请随来源更新数据，避免把旧记录的时间改成当前时间。`reset` 是下一次重置的 Unix 秒，可省略或填 0 表示未知。
- Google 的 `used` 是当天累计请求数，`limit` 是自定正整数上限。助手不会查询 Gemini App 订阅。请求超过上限时保留实际计数，百分比封顶 100%。
- `usd` 是本月 API 花费，`budget` 是可选美元月预算。仅在相应的 Codex 或 Claude Code 窗口有效时追加费用。过期或格式错误的费用会被忽略。卡片更新时间取采用数据中较早的时刻。

## 可选的 Google Cloud Monitoring

只有数据目录存在有效的 `monitoring.json` 时才会加载 Google 客户端。需要具备读取目标项目监控时间序列的权限，并通过 Google 官方的 [Application Default Credentials](https://cloud.google.com/docs/authentication/provide-credentials-adc) 进行授权。请勿将密钥、令牌或凭据文件放入助手目录。安装此模式的依赖，Windows 上的时区数据由 `tzdata` 提供。

```sh
python -m pip install google-cloud-monitoring tzdata
```

`monitoring.json` 只需项目 ID 与**自定的每日请求上限**。

```json
{"project": "my-project-id", "limit": 1000}
```

该模式优先于 `usage.json` 的 Google 数据。配置错误、授权失败或缺少监控样本时会标明错误或缺失，不回退到旧的本地计数。删除或移走此配置文件即可恢复本地汇总。

助手通过 [Cloud Monitoring Python 客户端](https://docs.cloud.google.com/python/docs/reference/monitoring/latest/google.cloud.monitoring_v3.services.metric_service.MetricServiceClient) 查询指定项目的 [consumed_api 资源](https://docs.cloud.google.com/monitoring/api/resources#consumed_api)。只统计 `generativelanguage.googleapis.com` 的 [serviceruntime.googleapis.com/api/request_count](https://docs.cloud.google.com/monitoring/api/metrics_gcp_p_z#serviceruntime) 增量样本，每天按[太平洋时间午夜](https://ai.google.dev/gemini-api/docs/rate-limits)划分。时间取最近一个监控样本的结束时间。

**这个估算涵盖项目下不同模型、方法和响应状态的已完成请求。** 监控可能延迟数分钟，部分服务没有此指标。实际限额会随模型、项目及用量层级变化，请通过 [AI Studio](https://aistudio.google.com/rate-limit) 查看官方限制。

## 离线验证

在 `agent` 目录运行 `python -B -m unittest -v test_sources`。测试使用临时目录、模拟 CLI 和模拟监控数据，不登录账号，不连接云服务。
