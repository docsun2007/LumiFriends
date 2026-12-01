<h1 align="center">
  <img src="docs/images/lumi-friends-hero.webp" alt="Lumi &amp; Friends，四位会看天气的桌面伙伴" width="100%">
</h1>

<p align="center">
  <strong>把桌宠拖到顺手的位置，让它陪你专注、记事和阅读。</strong>
</p>

<p align="center">
  <a href="https://github.com/docsun2007/LumiFriends/releases/tag/v1.0.2"><strong>下载 Windows 预览版</strong></a>
  · <a href="implementation/用户说明.md">中文使用说明</a>
  · <a href="implementation/reports/1.0.2-验收报告.md">验收报告</a>
</p>

Lumi & Friends — Nori、Milo、Sora 与 Lumi 四位 Windows 桌面伙伴，支持真实天气联动、专注计时、便签书架、16 个角色彩蛋与可选 AI 对话。

## 下载和上手

| 版本 | 启动方式 |
| --- | --- |
| [Windows x64 安装版](https://raw.githubusercontent.com/docsun2007/LumiFriends/refs/tags/v1.0.2-downloads/LumiFriends-Setup-1.0.2.exe) | 双击安装程序。从开始菜单启动，或在安装时选择创建桌面快捷方式。 |
| [Windows x64 便携版](https://raw.githubusercontent.com/docsun2007/LumiFriends/refs/tags/v1.0.2-downloads/LumiFriends-Portable-1.0.2-win-x64.zip) | 解压整个 ZIP，进入 `LumiFriends` 文件夹，双击 `LumiFriends.exe`。保留旁边的 `_internal` 文件夹。 |

[全部下载文件与校验值](https://github.com/docsun2007/LumiFriends/tree/v1.0.2-downloads) · [更新记录](CHANGELOG.md)

**当前版本 1.0.2**，首次启动先选择天气城市，并提供完整 AI 填写教程。升级时先从托盘选择“退出程序”，再安装新版或把便携版解压到新文件夹；原有待办、书架、设置和角色选择会继续保留。

首次启动会显示 **Nori 小企鹅**，并打开城市选择界面。可以点击 **青岛**、**上海**，也可以搜索其他城市；选择后开始查询真实天气。按住角色即可拖动，右键角色或系统托盘图标可以打开控制中心、切换角色、开始专注。

点 **×** 只隐藏对应窗口，桌宠仍驻留在系统托盘，正在运行的计时会继续。通过托盘或默认快捷键 <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>L</kbd> 找回桌宠。要结束进程，在菜单中选 **退出程序**。

## 四位桌面伙伴

| Nori · 小企鹅 · 默认 | Milo · 小水獭 | Sora · 小龙 | Lumi · 北极狐 |
| :---: | :---: | :---: | :---: |
| <img src="docs/images/penguin.webp" alt="Nori，戴黄色围巾、迈步的小企鹅" width="185"> | <img src="docs/images/otter.webp" alt="Milo，仰躺休息的小水獭" width="185"> | <img src="docs/images/dragon.webp" alt="Sora，捧着书的小龙" width="185"> | <img src="docs/images/lumi.webp" alt="Lumi，戴蓝色围巾、眨眼的白色北极狐" width="185"> |
| 戴着围巾散步，偶尔玩小纸船 | 捧杯子，也会仰躺休息 | 专注时翻开小书陪你读 | 会在夜里遇见幻想极光 |

**Nori** 喜欢围巾和雪，**Milo** 爱捧着杯子收集小石头，**Sora** 是耐心的读书伙伴，**Lumi** 会陪你看夜空。

在 **装扮与彩蛋** 里切换角色、试穿配饰，或手动预览 16 个角色彩蛋。四位角色共用待办、计时和书架，每位角色独立保存装扮。桌宠支持置顶、调整大小、鼠标穿透和减少动态。

## 天气会出现在桌面上

首次启动先选择城市，程序会记住你的选择。之后在 **天气与时钟** 添加其他城市，再点 **驱动桌宠** 切换天气联动。程序通过 [Open‑Meteo](https://open-meteo.com/) 获取当前天气、逐小时预报、未来七天和日出日落。天气会驱动角色旁的晴天、雨伞、雪花、夜间等效果。收藏城市可以和独立世界时钟一起使用。

![晴天 Nori、雨天 Milo、雪天 Lumi 和夜晚 Sora。四张画面来自天气测试夹具。](docs/images/weather-scenes.webp)

*图中四种外观来自天气测试夹具。实际运行时以选定城市的天气数据为准。*

## 一起专注，随手记下

| 你想做的事 | 在哪里做 |
| --- | --- |
| 专注一会儿 | 自定义番茄钟的专注、短休息、长休息和轮数，可以关联一条待办。专注时角色会翻书陪读。 |
| 安排接下来的事 | 管理待办、日期和时间倒计时、重复日程，以及喝水、活动和护眼提醒。 |
| 留下一句话 | 用桌面便签记录想法。书架可以保存书目、摘录、感悟与灵感，文学日历优先展示个人摘录。 |
| 看看电脑状态 | 查看 CPU、内存与电池。可按需打开播放器状态、系统音频节奏联动或兼容模型的 AI 对话。 |

音乐和 AI 默认关闭。待办、便签、书架和设置保存在本地，可在 **设置 → AI 与数据** 导出备份。启用 AI 需要自行配置兼容服务，附带天气或便签时由你选择发送的内容。[数据与可选功能说明](implementation/用户说明.md)

## AI 设置教程

桌宠的 AI 使用你选择的服务商。准备好 **API 地址、模型 ID、API Key**，在 **设置 → AI 与数据** 中填写。服务类型选择“远程兼容服务”；网页聊天账号的登录密码不填在这里。

1. 到服务商的 API 控制台创建自己的 API Key，并确认账号有可用额度和对应模型权限。
2. 勾选 **启用 AI**，填写下表中的 **兼容服务地址** 和 **模型 ID**。输入完成后点击其他位置，设置会自动保存。
3. 把 API Key 粘贴到 **新密钥**，保留 **使用 Windows 当前用户加密保存**，点击 **保存密钥**。文本框清空是保存后的正常行为。
4. 点击 **测试连接**。看到 **真实服务连接成功** 后，进入左侧 **AI 对话**，发送“你好，介绍一下你自己”。测试连接也会发起一次真实请求，可能计费。
5. **流式回复**表示边生成边显示，**角色语气**让回复带上 Nori／Milo／Sora／Lumi 的人格；**发送当前会话上下文**让它参考最近最多 20 条会话消息。先保留默认勾选即可。

| 字段 | DeepSeek 示例 | OpenAI API 模板 |
| --- | --- | --- |
| 服务类型 | 远程兼容服务 | 远程兼容服务 |
| 兼容服务地址 | `https://api.deepseek.com/chat/completions` | `https://api.openai.com/v1` |
| 模型 ID | `deepseek-flash` | 从你的 API 控制台复制支持 Chat Completions 的可用模型 ID |
| 新密钥 | 在 DeepSeek API 控制台生成的 Key | 在 OpenAI API 控制台生成的 Key |

DeepSeek 示例的地址和模型 ID 已于 2026-12-01 核对官方文档；后续以服务商的当前模型列表为准。本程序支持填写 API 基础地址或完整的 `/chat/completions` 地址。服务商使用 `/v1` 时请保留该部分，不要填写普通聊天网页地址。[DeepSeek 官方接入文档](https://api-docs.deepseek.com/zh-cn/) · [DeepSeek 控制台](https://platform.deepseek.com/) · [OpenAI API 控制台](https://platform.openai.com/)

ChatGPT 与 OpenAI API 分别管理账单和额度。请以 API 控制台显示的可用额度为准。[OpenAI 官方账单说明](https://help.openai.com/en/articles/8156019)

![AI 与数据设置页，API Key 字段为空](docs/images/ai-settings.webp)

<details>
<summary>连接失败时怎么检查，以及如何连接本机服务</summary>

| 提示或现象 | 检查方法 |
| --- | --- |
| 仍显示未连接 | 检查“启用 AI”、模型 ID，以及粘贴 Key 后是否点了“保存密钥”。 |
| HTTP 401 / 403 | 核对 Key 是否有效、是否属于所填服务，以及模型和地区访问权限。 |
| HTTP 402 / 429 | 查看服务商账单、余额、配额和速率限制；不同服务商的错误码含义可能不同。 |
| HTTP 404 / 无法识别对话数据 | 核对 API 地址和模型 ID；服务需兼容 Chat Completions，不要填网页版聊天地址或仅支持 Responses／Anthropic 的接口。 |
| 超时 / HTTP 5xx | 查看网络及服务商状态，稍后重试；“测试连接”约 20 秒超时。 |
| 测试成功但聊天失败 | 可先关闭“流式回复”再试；若模型不接受角色提示，可关闭“角色语气”。 |

使用 LM Studio 等本机服务时，先在该软件中加载模型并启动兼容服务器，再选“本机兼容服务”。例如服务端口是 1234 时，地址填 `http://127.0.0.1:1234/v1`，模型 ID 填服务端显示的实际标识。服务未启用认证时不需要 Key；启用了认证则填写它要求的 Key。切换服务时先删除旧服务密钥，避免向新服务发送旧 Key。[LM Studio 官方兼容接口说明](https://lmstudio.ai/docs/developer/openai-compat)

</details>

密钥只填进程序并加密保存在 Windows 当前用户下，不要贴到 GitHub、截图或聊天里。关闭上下文开关后不会发送会话历史；天气和便签只有在对话页主动勾选附带时才发送。还没配置 AI 时，天气、计时、便签和角色互动照常可用。

## 界面实拍

![在 Wine 中实际运行的 Windows 版控制中心。Nori 小企鹅显示在窗口内和桌面右下角。](docs/images/control-center.webp)

*控制中心，截取自 1.0.2 Windows 构建在 Wine 中的实际运行画面。*

<details>
<summary>展开天气页和托盘菜单截图</summary>

![首次城市选择界面，提供青岛、上海和搜索其他城市入口。](docs/images/weather-panel.webp)

*首次城市选择界面，截取自 1.0.2 Windows 构建在 Wine 中的实际运行画面。*

![Windows 构建在 Wine 中显示的托盘菜单，可切换角色、打开控制中心以及退出程序。](docs/images/tray-menu.webp)

*托盘右键菜单，截取自 1.0.2 Windows 构建在 Wine 中的实际运行画面。*

</details>

## 构建与测试状态

目标平台为 Windows 10（1809 或更高版本）及 Windows 11 x64。1.0.2 是未签名的预览版。16 项逻辑测试和 Qt 集成测试通过；最终 Windows EXE 在 Wine 中验证了首次选城、上海真实天气、重启记忆、关窗驻留、托盘恢复和显式退出，安装版的 1,263 个文件与便携版逐字节一致。原生 Windows 多屏和混合 DPI、音频设备、真实 AI 服务及部分动画过渡仍有未验收项。[验收报告](implementation/reports/1.0.2-验收报告.md) · [105 项功能矩阵](implementation/reports/逐项功能矩阵.csv)

项目使用 Python、PySide6 和 SQLite。Windows 打包需要 **CPython 3.12.10 x64** 和 **NSIS 3.11**。在仓库根目录执行以下 PowerShell 命令。

```powershell
cd implementation
.\scripts\build-windows.ps1
```

构建脚本生成角色运行时图像、便携 ZIP 和安装程序。相关版本、构建参数与校验方法见 [构建记录](implementation/reports/BUILD_INFO.md)。

公开仓库提供应用源码和角色素材供查看。应用源码和角色原画尚未指定开源许可证。第三方组件与天气数据沿用各自的许可。[第三方与素材说明](implementation/THIRD_PARTY.md) · [角色素材来源](research/ART_PROVENANCE.json)
