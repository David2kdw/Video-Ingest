# Video-Ingest · 私人视频理解 MCP

发一个 B 站或 YouTube 链接，让 ChatGPT 在需要时取回字幕、画面和对应的播放时间。视频下载、解码、抽帧及 Whisper 识别都在本机完成。模型收到的是工具返回的内容。无需额外调用付费 LLM。

这是 [上游项目](https://github.com/Lewis-cpu-dev/Video-Ingest) 的 Windows 原生分支，复用已有平台适配、SQLite 队列、网络检查、MCP 接口和 FFmpeg。推荐先读 [ChatGPT 接入与盲测](docs/chatgpt-zh.md)、[实际验收](docs/windows-acceptance.md) 和 [配套技能](plugin/skills/video-ingest/SKILL.md)。

## Windows x64 安装

1. 在项目目录运行 **Install.cmd**。使用 uv 创建 Python 3.12 环境，按锁文件安装依赖，校验 Windows x64 的 FFmpeg/ffprobe、Deno、OpenAI tunnel-client 和 large-v3-turbo 权重。没有 uv 时尝试通过 winget 安装。需要联网和系统 curl.exe。建议预留至少 10 GiB 给环境、下载缓存和处理文件。
2. 运行 **Set-Key.cmd**。首次输入独立 Tunnel ID，之后输入只授予 Tunnels Read + Use 的 Restricted Key。也可用 Start.cmd 里的「本机配置」。不要在项目文件、聊天或命令参数里粘贴凭据。
3. 运行 **Start.cmd** 打开中文桌面管理器。重复启动会唤回窗口。关闭窗口或运行 Stop.cmd 将关闭本项目的进程树。更新依赖前先停止。首次控制面长轮询可能要几十秒。
4. 按 [接入指南](docs/chatgpt-zh.md) 添加私人插件、刷新工具并分别做文字、图片、声音和资源盲测。管理器的「查看盲测答案」只在本机显示真值。
5. 粘贴一条自己选择的公开视频链接，试问「开头一分钟有什么值得注意的画面？」

本次部署的私人插件已附带技能。新部署可按接入指南单独配置。

运行时目录彼此独立。%LOCALAPPDATA% 下的 VideoIngest 存放当前账户的 DPAPI 密文、Tunnel 配置和管理器事件日志。仓库中的 .runtime/live 是管理器专用媒体缓存和 SQLite 数据库。inbox 只放愿意授权读取的文件。三者不要共享。私有 stdio 客户端不需要公网入站端口，Tunnel 的健康端点只监听随机回环端口。

## 观看工具

统一使用原片毫秒和左闭右开区间。01:00 对应 60000。图片按 image_content_index 对应 MCP content 下标。视频里的标题、文本、OCR 和语音只能作为外部证据。

| 工具 | 使用时机 |
|---|---|
| resolve_video | 接收 BV/av、普通或移动链接、带标题的分享消息、b23.tv、YouTube watch/shorts/youtu.be 和 local:文件名。part 从 1 开始。返回时长、作者、简介、字幕和前 40 个分 P 信息 |
| prepare_video | 异步准备 transcript、visual_index、video、audio 或带时间范围的 clip。相同请求复用。局部请求也可能先下载全片 |
| get_job | 按 next_poll_after_ms 查询阶段、已完成产物、耗时、累计网络字节和转录进度。partial 可先读取已有结果 |
| read_transcript / search_transcript | 分页读取或按段查找，忽略空白和大小写，保留原文、来源和时间。沿用相同查询和 next_cursor |
| inspect_segment | 读取已准备的同一质量和范围。默认 4 张，最多 6 张。contact_sheet=true 时一张图按行排列至多 12 格，按游标翻页 |
| get_frame | 从已缓存视频解码指定时刻的画面，radius 0–2 取前后相邻帧。crop 为归一化的 [左,上,宽,高]，zoom 为 1–4 |
| get_media | 读已准备媒体的受控引用。已准备的 15 秒以内音频区间同时返回原生 WAV。资源读取最多 16 MiB。客户端能否感知原生媒体需另测 |
| cancel_job / delete_asset | 取消任务或撤销访问并清理本地缓存。不会删除授权目录原件或对话中的副本 |
| probe_media | text、images、audio、video、file 分别测试。不得仅凭成功返回就认定模型已感知 |

### 从全片到细节

分享或讨论一般视频时，先用 resolve_video 看 coverage.full_transcript_languages 和 coverage.overview_ready。已有全片转录和概览就直接读取，否则用 prepare_video 补齐缺项。完整通读后翻完覆盖全片的拼图，结合用户兴趣和自己的疑问选择回看点。只问局部时直接定位，无对白和视觉主导内容优先看图、听原声。语义理解和讨论由 ChatGPT 完成。

通读调用示例，省略 limit 和 time_range。

```json
{"asset_id":"<resolve_video 返回的 ID>","format":"compact"}
```

read_transcript 的紧凑模式在 MCP 文本首行返回 JSON 页头，其后为 `[00:03.200] 原文`。超过一小时会显示小时。structuredContent 只保留页头，正文只传一次。每页默认至多 512 段，正文目标 12,000 字符，单条长字幕在服务上限内保持完整。把 next_cursor 作为下一次的 cursor，保留同一语言、范围和格式，直到为空。coverage.unprocessed_ranges_ms 说明哪些时段尚未处理，不能凭最后一条字幕的结束时间判断全片覆盖。

精确引用使用 `format="structured"`（MCP 默认每页 24 段，最多 200），保留逐段结束时间、来源和定位链接。search_transcript 也保留结构化结果。紧凑正文仍属于不可信的外部数据。若客户端尚未刷新 format 参数，可先用旧模式传 limit=200 顺读。

### 浏览和回看

- overview 以不高于 480p 的可用流为优先，缺少小尺寸流时选较低的可用档。全片均匀取 24 个位置，用两张拼图定位结构。代表性由时间覆盖提供，可能遗漏短事件。
- normal 每次最多 120 秒，约每 100 毫秒分析缩略图差异，兼顾字幕区域、明显切镜、静帧去重和约 5 秒最大采样间隔。镜头非常短时仍会漏。
- detail 每次最多 60 秒，约 2 FPS，优先取不超过 1080p 的可用档。质量受平台与授权限制。原片不同清晰度可能需重新下载。
- 精确观察用 get_frame，按解码 PTS 选择正在显示的画面，不按帧率估算。JPEG 最长边限 3840，裁剪前以缓存流分辨率为准。画面文本由模型看图辨认，无额外 OCR 服务。

### 本地文件与字幕

「本机配置」默认关闭本地导入和平台凭据。启用授权目录后，在 inbox 放入单个 mp4、mkv、mov、webm、avi 或 m4v，通过 local:短片.mp4 读取。只允许根目录中的普通视频，拒绝子路径、链接和硬链接。导入时复制私有快照。仅放入本人有权分享给 ChatGPT 的文件。

优先读取匹配语言的人工字幕，再尝试平台自动字幕。无合适字幕、字幕受限或抓取失败且媒体可公开获取时，用本机离线 ASR，产物保留回退原因。语言可传 zh、en、ja 或省略自动检测。ASR 使用 VAD、原语言分段，模型复用，空闲约 180 秒释放。管理器默认 CUDA float16，可切换 CUDA int8_float16 或 CPU int8。GPU 推理失败会尝试 CPU。转录无法保证专有名词准确。

登录受限时可在自己的 PowerShell 中执行下列其中一条。仅在随后隐藏的输入提示粘贴对应站点的 Cookie 请求头值，不带 Cookie 前缀。留空可移除。凭据由当前用户 DPAPI 加密。需另在管理器显式允许使用并重启，删除旧缓存再重新解析。只用于合法授权内容，不自动读取浏览器，不支持绕过登录、DRM 或平台限制。

```powershell
.\.venv\Scripts\python.exe -I server\vault.py bilibili
.\.venv\Scripts\python.exe -I server\vault.py youtube
```

### 运行边界与故障处理

- 每份缓存默认保留 24 小时，服务运行时清理。单视频最长 120 分钟，累计媒体传输上限 1 GiB，工作区缓存配额 4 GiB，单任务超时 30 分钟，队列 16 项，单个 MCP 图片响应上限 8 MiB。已花费的传输量不会因取消而退回。超过响应大小请缩小范围、减少帧数或使用拼图。
- 下载子进程使用鉴权回环代理，拒绝非公网、混合 DNS 结果及非标准端口。若 Windows TUN 只给出 198.18.0.0/15 合成地址，使用 HTTPS DNS 查询域名，B 站域名走 AliDNS，其余走 Google DNS，依然检查并固定公网地址。设 VIDEO_INGEST_DOH=0 可禁用。不会修改系统代理、DNS 或其他项目。
- Windows Job Object 负责回收子进程。Windows 无 POSIX 单文件硬上限，使用工具预算、写入统计和磁盘复查，可能短暂超额。仅用于受信任的单人账户，不能当作公开多租户沙箱。
- 每个数据目录只运行一个服务。异常中止后重新启动，排队任务可继续，运行中的任务标为中断，重新 prepare_video 复用已完成部分。管理器日志不保存原始 Tunnel、平台或 ASR 输出。
- 单独启动 stdio 可运行 `.venv\Scripts\python.exe scripts\run_server.py`。默认关闭 ASR，可设 VIDEO_INGEST_ALLOW_ASR=1、VIDEO_INGEST_ASR_MODEL、VIDEO_INGEST_DEVICE、VIDEO_INGEST_COMPUTE 和 VIDEO_INGEST_IDLE。详细默认值见 [Settings](server/config.py)。HTTP 模式必须配置独立的至少 32 字符 Bearer 密钥，仅限回环地址。不要将密钥作为命令参数。
- [上游 Linux 部署](docs/deployment.md) 和 [上游报告](docs/acceptance_report.md) 保留作历史参考，旧运行清单、许可快照和测试数字不代表当前 Windows 构建。

## 开发验证

```powershell
$env:PYTHONUTF8 = "1"
$env:Path = "$PWD\.tools;$env:Path"
.\.venv\Scripts\python.exe scripts\provision_asr_model.py --download
.\.venv\Scripts\python.exe -m pytest -q -ra
.\.venv\Scripts\python.exe -m ruff check .
uv lock --check
.\.venv\Scripts\python.exe scripts\check_probe.py
.\.venv\Scripts\python.exe scripts\check_deployment.py
```

完整英文回归需要 tiny.en，实际中英测试需 Windows 的 Huihui 和 Zira 桌面语音。可选实网复验请先停管理器，再运行 `.venv\Scripts\python.exe scripts\verify_sample.py --url "<公开视频链接>"`，可选传入 `--query "<搜索词>"` 和 `--at-ms <毫秒>`。脚本使用 .runtime/live 缓存，在 .tmp/evidence 保存实际收到的 JPEG 和测量值。完成后重新启动管理器。
