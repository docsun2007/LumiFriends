<h1 align="center">
  <img src="docs/images/lumi-friends-hero.webp" alt="Lumi &amp; Friends，四位会看天气的桌面伙伴" width="100%">
</h1>

<p align="center">
  <strong>把桌宠拖到顺手的位置，让它陪你专注、记事和阅读。</strong>
</p>

<p align="center">
  <a href="https://github.com/docsun2007/LumiFriends/releases/tag/v1.0.1"><strong>下载 Windows 预览版</strong></a>
  · <a href="implementation/用户说明.md">中文使用说明</a>
  · <a href="implementation/reports/1.0.1-验收报告.md">验收报告</a>
</p>

## 下载和上手

| 版本 | 启动方式 |
| --- | --- |
| [Windows x64 安装版](https://raw.githubusercontent.com/docsun2007/LumiFriends/refs/tags/v1.0.1-downloads/LumiFriends-Setup-1.0.1.exe) | 双击安装程序。从开始菜单启动，或在安装时选择创建桌面快捷方式。 |
| [Windows x64 便携版](https://raw.githubusercontent.com/docsun2007/LumiFriends/refs/tags/v1.0.1-downloads/LumiFriends-Portable-1.0.1-win-x64.zip) | 解压整个 ZIP，进入 `LumiFriends` 文件夹，双击 `LumiFriends.exe`。保留旁边的 `_internal` 文件夹。 |

[全部下载文件与校验值](https://github.com/docsun2007/LumiFriends/tree/v1.0.1-downloads) · [更新记录](CHANGELOG.md)

**当前版本 1.0.1**，角色名字已统一更新。升级时先从托盘选择“退出程序”，再安装新版或把便携版解压到新文件夹；原有待办、书架、设置和角色选择会继续保留。

首次启动会显示 **Nori 小企鹅**。按住角色即可拖动，右键角色或系统托盘图标可以打开控制中心、切换角色、开始专注。

点 **×** 只隐藏对应窗口，桌宠仍驻留在系统托盘，正在运行的计时会继续。通过托盘或默认快捷键 <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>L</kbd> 找回桌宠。要结束进程，在菜单中选 **退出程序**。

## 四位桌面伙伴

| Nori · 小企鹅 · 默认 | Milo · 小水獭 | Sora · 小龙 | Lumi · 北极狐 |
| :---: | :---: | :---: | :---: |
| <img src="docs/images/penguin.webp" alt="Nori，戴黄色围巾、迈步的小企鹅" width="185"> | <img src="docs/images/otter.webp" alt="Milo，仰躺休息的小水獭" width="185"> | <img src="docs/images/dragon.webp" alt="Sora，捧着书的小龙" width="185"> | <img src="docs/images/lumi.webp" alt="Lumi，戴蓝色围巾、眨眼的白色北极狐" width="185"> |
| 戴着围巾散步，偶尔玩小纸船 | 捧杯子，也会仰躺休息 | 专注时翻开小书陪你读 | 会在夜里遇见幻想极光 |

**Nori** 喜欢围巾和雪，**Milo** 爱捧着杯子收集小石头，**Sora** 是耐心的读书伙伴，**Lumi** 会陪你看夜空。

在 **装扮与彩蛋** 里切换角色、试穿配饰，或手动预览 16 个角色彩蛋。四位角色共用待办、计时和书架，每位角色独立保存装扮。桌宠支持置顶、调整大小、鼠标穿透和减少动态。

## 天气会出现在桌面上

在 **天气与时钟** 选择城市，再点 **驱动桌宠**。程序通过 [Open‑Meteo](https://open-meteo.com/) 获取当前天气、逐小时预报、未来七天和日出日落。天气会驱动角色旁的晴天、雨伞、雪花、夜间等效果。收藏城市可以和独立世界时钟一起使用。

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

## 界面实拍

![在 Wine 中实际运行的 Windows 版控制中心。Nori 小企鹅显示在窗口内和桌面右下角。](docs/images/control-center.webp)

*控制中心，截取自 1.0.1 Windows 构建在 Wine 中的实际运行画面。*

<details>
<summary>展开天气页和托盘菜单截图</summary>

![天气与世界时钟页，显示高密的实际气象模型数据、日出日落和逐小时预报。](docs/images/weather-panel.webp)

*天气页面，来自 Linux Qt 实际请求 Open‑Meteo 时的截图。*

![Windows 构建在 Wine 中显示的托盘菜单，可切换角色、打开控制中心以及退出程序。](docs/images/tray-menu.webp)

*托盘右键菜单，截取自 1.0.1 Windows 构建在 Wine 中的实际运行画面。*

</details>

## 构建与测试状态

目标平台为 Windows 10（1809 或更高版本）及 Windows 11 x64。1.0.1 是未签名的预览版。1.0.0 的 Windows 构建已在 Wine 中测试启动、拖动、托盘恢复和安装卸载。1.0.1 的角色命名、包完整性和启动复测单独记录。真实天气有成功响应记录，交付复测时也观察到天气服务返回 HTTP 503。原生 Windows 多屏和混合 DPI、音频设备、真实 AI 服务及部分动画过渡仍有未验收项。[验收报告](implementation/reports/1.0.1-验收报告.md) · [105 项功能矩阵](implementation/reports/逐项功能矩阵.csv)

项目使用 Python、PySide6 和 SQLite。Windows 打包需要 **CPython 3.12.10 x64** 和 **NSIS 3.11**。在仓库根目录执行以下 PowerShell 命令。

```powershell
cd implementation
.\scripts\build-windows.ps1
```

构建脚本生成角色运行时图像、便携 ZIP 和安装程序。相关版本、构建参数与校验方法见 [构建记录](implementation/reports/BUILD_INFO.md)。

公开仓库提供应用源码和角色素材供查看。应用源码和角色原画尚未指定开源许可证。第三方组件与天气数据沿用各自的许可。[第三方与素材说明](implementation/THIRD_PARTY.md) · [角色素材来源](research/ART_PROVENANCE.json)
