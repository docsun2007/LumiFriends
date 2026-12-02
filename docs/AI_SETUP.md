# AI 设置教程

桌宠支持 **OpenAI Chat Completions 兼容接口**，可以接入 **豆包（火山方舟）、DeepSeek、OpenAI**，也可以连接本机的 **LM Studio、Ollama**。在 **设置 → AI 与数据 → AI 配置** 分别保存各家服务的 **API 地址、模型 ID、API Key**，以后从下拉框切换即可。网页聊天账号的登录密码不填在这里。

这表示兼容相应服务的文本聊天接口，不代表已经用真实密钥逐家验收。仅提供原生 Responses 或 Anthropic Messages 的接口暂不支持；选择同时提供 Chat Completions 的模型和地址。

### 通用设置步骤

1. 到服务商的 API 控制台创建自己的 API Key，并确认账号有可用额度和对应模型权限。本机服务先加载模型并启动服务器。
2. 在 **AI 配置** 点 **新建**，命名为“豆包”“GPT”或“本机模型”等。勾选 **启用 AI**，按下表选择 **服务类型**，填写 **兼容服务地址** 和 **模型 ID**。输入完成后点击其他位置，设置会自动保存到当前配置。
3. 将对应服务的完整 API Key 粘贴到 **新密钥**，保留 **使用 Windows 当前用户加密保存**，点击 **保存密钥**。文本框清空是保存后的正常行为。每个配置单独保管密钥；新建本机配置不会继承远程 Key，没有启用认证时留空即可。
4. 点击 **测试连接**。看到 **真实服务连接成功** 后，双击桌宠打开聊天小窗，或进入左侧 **AI 对话**，发送“你好，介绍一下你自己”。测试连接也会发起一次真实请求，可能计费。
5. **流式回复**表示边生成边显示，**角色语气**让回复带上 Nori／Milo／Sora／Lumi 的人格；**发送当前会话上下文**让它参考当前运行会话中最近最多 20 条用户与 AI 消息。主动问候、提醒与文件等本地任务不进入 AI 上下文。已保存的旧历史仍可查看，重启后不会自动作为上下文发送。

### 保存多组 AI 配置

最多保存 30 组配置，也可以为同一家服务的不同模型分别命名。选择下拉框中的配置即可切换；**重命名**修改名字，**删除**同时移除该配置与它的密钥，至少保留一组配置。升级时原有设置会作为“我的 AI”保留。

切换配置会停止当前生成并清空用于发送的短期上下文，本机聊天记录仍可阅读。更改当前配置的服务类型或服务来源（协议、主机或端口）后，需要重新保存对应密钥，避免把旧 Key 发送给新服务。导出备份包含配置字段，不包含密钥；换电脑后重新保存 Key。

| 服务 | 服务类型 | 兼容服务地址 | 模型 ID 填什么 |
| --- | --- | --- | --- |
| 豆包 / 火山方舟 | 远程兼容服务 | `https://ark.cn-beijing.volces.com/api/v3` | 从方舟控制台复制已开通、支持 Chat Completions 的 **Model ID**，或自己的 **`ep-…` 推理接入点 ID** |
| DeepSeek | 远程兼容服务 | `https://api.deepseek.com/chat/completions` | 例如 `deepseek-flash`，以自己账号当前可用模型为准 |
| OpenAI | 远程兼容服务 | `https://api.openai.com/v1` | 例如 `gpt-5.4-mini`，需要 API 项目有使用权限 |
| LM Studio | 本机兼容服务 | `http://127.0.0.1:1234/v1` | LM Studio 服务器显示的已加载模型 ID；端口以实际配置为准 |
| Ollama（本机） | 本机兼容服务 | `http://127.0.0.1:11434/v1` | `ollama list` 中已经下载的聊天模型名称 |

本程序接受 API 基础地址或完整的 `/chat/completions` 地址，使用基础地址时会补全接口路径。请保留服务商规定的 `/v1` 或 `/api/v3`，不要填写普通聊天网页地址。DeepSeek 示例于 2026-12-01 核对，其他示例于 2026-12-02 核对官方文档；具体模型和权限以服务商控制台为准。

### 豆包：用火山方舟接入

这里接入的是 **火山方舟提供的豆包模型 API**。豆包 App／网页版的登录、会员和聊天页面地址，不能直接作为桌宠的 API 配置。

1. 打开 [火山方舟控制台](https://ark.volcengine.com/)，按控制台要求完成账号开通。在目标项目下开通想用的豆包文本聊天模型，并查看调用额度。
2. 进入 [API Key 管理](https://ark.volcengine.com/region:cn-beijing/apikey)，选择相应项目，创建或取得完整的 **方舟 API Key**。确认该 Key 对目标模型或推理接入点有权限。
3. 在模型详情或调用示例中复制 **Model ID**；使用自定义推理接入点时，复制该接入点的 **Endpoint ID（`ep-…`）**。不要只填“豆包”或模型的中文展示名称。
4. 回到桌宠，新建名为“豆包”的 **AI 配置**，勾选 **启用 AI**，选择 **远程兼容服务**；地址填 `https://ark.cn-beijing.volces.com/api/v3`，模型 ID 填上一步复制的值。将方舟 Key 粘贴到 **新密钥**，点 **保存密钥 → 测试连接**。以后从配置下拉框选择“豆包”即可使用。

以上地址用于方舟常规模型 API。Coding Plan 等订阅方案有自己的接入地址和使用规则，不要把方案专用配置直接套在这里。[官方快速入门](https://docs.volcengine.com/docs/ark/quick-start?lang=zh) · [API Key 与项目权限](https://docs.volcengine.com/docs/ark/manage-api-keys?lang=zh) · [OpenAI 兼容工具配置](https://docs.volcengine.com/docs/ark/ai-tools-other-tools?lang=zh) · [Base URL 与鉴权](https://docs.volcengine.com/docs/ark/base-url-and-authentication?lang=zh)

### OpenAI、DeepSeek 与本机模型

**OpenAI：**模型 ID 应填具体标识，不能只填 `chatgpt`。[GPT-5.4 mini 官方说明](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

密钥在 [OpenAI API Keys 页面](https://platform.openai.com/api-keys) 点 **Create new secret key** 创建，并在弹窗中复制完整 **Secret Key**。列表里的 `key_…` **Tracking ID** 用于标识记录，`sk-…` 的省略预览也不是完整密钥。完整密钥仅在创建时展示；忘记保存时需要重新创建。粘贴到桌宠后必须点击 **保存密钥**，再测试连接。[官方密钥说明](https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key)

ChatGPT 与 OpenAI API 分别管理账单和额度。请以 API 控制台显示的可用额度为准。[OpenAI 官方账单说明](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform)

**DeepSeek：**在 [DeepSeek API 控制台](https://platform.deepseek.com/) 创建密钥，再填写表中的地址和可用模型 ID。网页聊天登录密码不能代替 API Key。[DeepSeek 官方接入文档](https://api-docs.deepseek.com/zh-cn/)

**LM Studio：**先下载并加载聊天模型，在应用中启动 OpenAI 兼容服务器，再填写服务器地址和模型 ID。默认端口示例为 1234；没有启用认证时不需要 Key，启用认证则保存服务器要求的 Key。[LM Studio 官方兼容接口说明](https://lmstudio.ai/docs/developer/openai-compat)

**Ollama：**安装并启动 Ollama，先下载适合自己电脑的聊天模型；用 `ollama list` 查看其准确名称。新建独立配置，地址填 `http://127.0.0.1:11434/v1`，服务类型选 **本机兼容服务**。标准本机服务器不要求 API Key，密钥留空；不会复用其他配置的 Key。这里使用的是 Ollama 的 `/v1/chat/completions` 兼容接口。[Ollama 官方 OpenAI 兼容说明](https://docs.ollama.com/api/openai-compatibility)

![1.0.2 的 AI 设置基础字段，API Key 字段为空；1.1.0 另增加 AI 配置切换与主动问候设置](images/ai-settings.webp)

### 语音输入与朗读怎么设置

语音默认关闭，使用**独立的语音服务和 Key**。聊天能接入豆包或其他模型，并不表示同一个地址也支持语音；服务需要兼容 `/audio/transcriptions` 与 `/audio/speech`，并支持 WAV。

1. 打开 **语音设置**，勾选 **启用语音输入和朗读**，填写服务的基础地址、转写模型和朗读模型。
2. 例如使用有相应权限的 OpenAI API 时，可填基础地址 `https://api.openai.com/v1`、转写模型 `whisper-1`、朗读模型 `tts-1`。这是兼容填写示例，其他服务以其文档和账号实际可用模型为准。
3. 在该窗口填写语音服务自己的完整 Key，点击 **保存语音密钥**，再保存语音设置。它与聊天配置的密钥分开管理；修改服务来源后重新保存相应 Key。
4. 用 **按住试录音** 检查识别，或点 **试听当前角色** 检查朗读。首次使用需允许 Windows 麦克风访问并选好系统默认输入设备。
5. 聊天时按住说话、松开转写，每段最多 60 秒。识别文字先放进输入框，检查或修改后再点击发送，不会自动提交对话。

四位角色的默认音色示例分别为 **Nori `nova`、Milo `alloy`、Sora `echo`、Lumi `shimmer`**，均可改成语音服务支持的音色 ID。**自动朗读 AI 回复**另有开关，默认关闭；开启后将回复文字交给语音服务合成，单次最多前 4,000 个字符。点击 **停止语音**可中止。

录音只在主动操作时采集并上传用于转写，不在本机保存音频文件。转写与朗读可能分别计费。麦克风、扬声器和真实语音账号的实际效果需在你的 Windows 设备上确认；协议模拟测试不代表已经通过真实语音服务验收。

<details>
<summary>连接失败时怎么检查</summary>

| 提示或现象 | 检查方法 |
| --- | --- |
| 仍显示未连接 | 检查“启用 AI”、模型 ID，以及粘贴 Key 后是否点了“保存密钥”。 |
| HTTP 401 | 地址和 Key 必须属于同一家服务；重新保存完整、有效的 API Key。不要填写 Tracking ID、带省略号的预览或登录密码。豆包应使用方舟 API Key，并核对对应项目与模型权限。 |
| HTTP 403 | 检查服务商给账号、模型、项目和地区设置的访问权限；如果设置了 IP 白名单，也需核对。 |
| HTTP 402 / 429 | 查看服务商账单、余额、配额和速率限制；不同服务商的错误码含义可能不同。 |
| HTTP 404 / 无法识别对话数据 | 核对 API 地址和模型 ID；服务需兼容 Chat Completions，不要填网页版聊天地址或仅支持 Responses／Anthropic 的接口。 |
| 超时 / HTTP 5xx | 查看网络及服务商状态，稍后重试；本机服务需确认已启动并加载模型。“测试连接”约 20 秒超时。 |
| 测试成功但聊天失败 | 可先关闭“流式回复”再试；若模型不接受角色提示，可关闭“角色语气”。 |

</details>

聊天记录、长期记忆和配置字段保存在本机，并包含在导出备份中；密钥不随备份导出。聊天记录可从 AI 对话页清空。关闭上下文开关后不会发送会话历史；长期记忆由自己的总开关与逐条勾选控制，天气和便签则由对话页的附带选项控制。语音使用独立配置，录音与朗读有明确操作和开关。还没配置 AI 时，天气、计时、提醒、待办、文件任务和角色互动照常可用。
