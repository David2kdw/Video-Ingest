# ChatGPT 接入和盲测

1. 在 [Platform 的 Tunnels](https://platform.openai.com/settings/organization/tunnels) 创建或选择专用隧道，确认关联了目标 ChatGPT 账户或工作区。给独立 Restricted Key 授予 **Tunnels Read + Use**。创建与管理隧道才需 Manage。不要复用其他服务的 ID、配置或凭据。见 [OpenAI 官方指南](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。
2. 运行 Install.cmd，接着运行 Set-Key.cmd，或在 Start.cmd 的「本机配置」中填写 ID 和密钥。Windows 当前账户加密保存。密钥只交给本机客户端。不要在聊天、命令参数、截图或表单描述里填入。打开管理器并保持运行，首次长轮询完成可能要几十秒。
3. 登录 [ChatGPT 插件目录](https://chatgpt.com/plugins)，选择「添加 → 添加自定义 MCP 服务器」，名称填 Video-Ingest，连接选择「隧道」，输入相同 Tunnel ID。身份验证选「无需身份验证」，表示隧道内 stdio 后端不再要求 OAuth。公网没有 Video-Ingest 入站服务。阅读信任提示后仅为自己的账户创建插件，不共享。若看不到入口，请确认自定义 MCP、工作区与开发者权限。
4. 连接后查看是否列出 11 项工具。版本更新后在插件管理页刷新工具列表。不要默认放开所有写操作。配套 [SKILL.md](../plugin/skills/video-ingest/SKILL.md) 可作为项目指令或附加工作流，单独添加 MCP 不会自动安装本地文件。本次私人部署已将该技能附到插件。
5. 在新对话明确选择 Video-Ingest。先不发送视频，分次使用下列盲测。每次使用新挑战，记录客户端、模式和模型。先让模型回答，自己再到「查看盲测答案」核对相同 probe_id。不要把答案传给模型。有效期 30 分钟。

> 请只调用 Video-Ingest 的 probe_media，kind 选 text。原样输出随机字符串和 probe_id。
>
> 请只调用一次 probe_media，kind 选 images。按顺序给出三张图的毫秒时间戳、六位数字、英文单词、颜色和形状，附 probe_id。看不到像素就直说，禁止猜测。
>
> 请分别调用 probe_media 的 audio、video 和 file。能实际听到才数提示音，能实际看视频才读出按先后出现的三组数字，能实际读取文件才给出其中的随机文本。逐项保留 probe_id。不要根据文件大小推断。

图片答案仅在 PNG 像素与本机私有真值中。音频是 AudioContent，视频和文件是 ResourceLink，需要客户端支持资源读取。音频时长固定，有随机 2–5 声，单次猜中概率较大，建议重复测试。按钮、链接、工具成功和 Tunnel ready 均不足以证明模型感知。

正式验收时选择自己有权访问的视频，让模型描述指定时间的画面，再搜索一句解说，核对音画时间差。再测试全片概览与追问。若只返回图像元数据，停止声称能看到画面，保留客户端版本和失败现象。

## 全片工作流

私人插件 v1.2.0 优先通读转录和全片拼图，再按兴趣回看。一条带时间参数的链接是关注线索。只看某段时可直接说“只看这一分钟”。长视频按时间段衔接，原声、画面和转录分开核对。Skill 更新不要求重装。服务端增加了 read_transcript 的 format 参数，旧工具列表只需在私人应用设置中刷新一次。已打开的聊天可能保留旧工具定义，建议新建聊天验证。

## 排查

- doctor 只检查配置和部分本地条件。stdio 的 mcp_server_reachable 可以是 SKIP。控制面 ok 表示轮询正常，MCP not_observed 表示还未观察到 MCP 请求。
- 控制面持续失败时检查账户关联、Key 权限、网络和时间。管理器只展示白名单检查结果。工具不更新时先刷新插件，后重启管理器。
- 画面工具先要求 video 或 visual_index 已就绪。若响应过大就降低 radius、缩短范围或每次取一张。使用资源与使用图片分别测试。
- 单独运行上游 probe 时，HTTP 也必须配置至少 32 字符的 VIDEO_INGEST_TOKEN。正式连接已内置 probe_media，无需来回切换。
