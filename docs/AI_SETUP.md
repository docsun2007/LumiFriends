# AI 设置教程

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

![AI 与数据设置页，API Key 字段为空](images/ai-settings.webp)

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
