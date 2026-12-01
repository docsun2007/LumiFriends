# 技术核实来源

查阅日期：2026-12-01（Asia/Shanghai）。以下为官方文档或项目维护者的一手资料。链接用于核实能力和边界；本包提出的产品默认值、资源目标、事件优先级和交互方案属于项目设计决定，不是来源对本项目完成度的保证。

## Windows 与 Qt

### S1 — Qt QWidget：透明顶层窗口

- 标题：PySide6.QtWidgets.QWidget
- https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QWidget.html
- 相关位置：Creating Translucent Windows。
- 用途：确认透明顶层 QWidget 的属性要求及 Windows 无边框要求；本机仍需验证透明绘制和输入行为。

### S2 — Qt 托盘

- 标题：PySide6.QtWidgets.QSystemTrayIcon
- https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSystemTrayIcon.html
- 用途：托盘图标、菜单、点击信号、可用性检查及托盘恢复。通知是否显示受系统设置影响，因此不能把气泡当唯一提示渠道。

### S3 — 最后一个窗口关闭后的进程行为

- 标题：PySide6.QtGui.QGuiApplication
- https://doc.qt.io/qtforpython-6/PySide6/QtGui/QGuiApplication.html
- 相关位置：`quitOnLastWindowClosed`。
- 用途：明确“关闭窗口”和“退出进程”的实现区别。

### S4 — Qt 高 DPI

- 标题：High DPI
- https://doc.qt.io/qt-6/highdpi.html
- 用途：Qt逻辑坐标、像素比例、原始图像像素和混合DPI多屏几何的区别。

### S5 — Windows 分层窗口与透明命中

- 标题：Window Features
- https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features
- 相关位置：Layered Windows。
- 用途：完全透明像素的鼠标穿透和分层窗口整体输入透明行为；不能仅靠 Qt 子控件事件属性推断跨进程穿透。

### S6 — Qt 窗口标志

- 标题：PySide6.QtCore.Qt
- https://doc.qt.io/qtforpython-6/PySide6/QtCore/Qt.html
- 相关项目：`WindowTransparentForInput`、`WindowStaysOnTopHint`、`WA_TranslucentBackground`。
- 用途：窗口置顶、输出专用窗口和透明属性的语义。

### S7 — Windows 托盘重建通知

- 标题：The Taskbar
- https://learn.microsoft.com/en-us/windows/win32/shell/taskbar
- 相关位置：Taskbar Creation Notification、`TaskbarCreated`。
- 用途：Shell 重建后图标恢复；不要把被 Windows 收进折叠区误判成应用没有注册托盘图标。

### S11 — Windows 前台窗口

- 标题：GetForegroundWindow function
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getforegroundwindow
- 用途：全屏/仅桌面策略的前台信息；可能临时无有效前台句柄，需要去抖与容错。

### S12 — Windows 窗口边界与 DPI

- 标题：GetWindowRect function
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getwindowrect
- 用途：理解 GetWindowRect 的 DPI 虚拟化、不可见边框，以及 DWM 扩展边界的坐标差异。

### S18 — 会话输入空闲

- 标题：GetLastInputInfo function
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getlastinputinfo
- 用途：根据会话空闲时间休眠/唤醒；不需要采集用户键入文本，不能跨会话臆测用户活动。

### S19 — Qt / PySide 许可

- 标题：Qt for Python；Qt Licensing
- https://doc.qt.io/qtforpython-6/
- https://doc.qt.io/qt-6/licensing.html
- 用途：确认许可存在不同方案，具体模块可能不同；分发应保留实际依赖许可与所需说明。

### S20 — Qt 支持平台

- 标题：Supported Platforms
- https://doc.qt.io/qt-6/supported-platforms.html
- 用途：构建时核对选用 Qt 版本的 Windows 和架构支持；动态文档可能随版本更新，最终报告保存实际依赖版本与验证环境。

### S21 — Windows 用户凭据保护

- 标题：CryptProtectData function
- https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata
- 用途：API 密钥的当前用户保护；加密数据迁移到其他账户或机器并不保证可解密。

### S22 — 全局热键

- 标题：RegisterHotKey function
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-registerhotkey
- 用途：桌宠找回热键应处理注册冲突并在退出时释放，不覆盖系统或其它软件的必要快捷键。

## 天气与时间

### S8 — Open-Meteo Forecast API

- 标题：Weather Forecast API
- https://open-meteo.com/en/docs
- 用途：当前/小时/每日字段、单位、天气代码、时区、时间格式、日出落。
- 本次核实的关键边界：当前条件基于模型数据；代码表包含 97；时间区间内 DST 处理需要应用使用 IANA 时区，而不是只重复使用一个固定 offset。

### S9 — Open-Meteo 使用条款与定价

- 标题：Terms & Privacy；Pricing
- https://open-meteo.com/en/terms
- https://open-meteo.com/en/pricing
- 用途：免费服务的非商业限制、调用频率、署名和商业配置边界。条款可能改变，正式分发时复核。

### S10 — Python IANA 时区

- 标题：zoneinfo — IANA time zone support
- https://docs.python.org/3/library/zoneinfo.html
- 用途：跨城市时间和夏令时；Windows 分发应包含 `tzdata`，避免依赖不存在的系统 IANA 数据。

### S17 — 城市检索

- 标题：Geocoding API
- https://open-meteo.com/en/docs/geocoding-api
- 用途：中文/多语言搜索、同名城市过滤、地点ID、经纬度、国家/行政区和 IANA 时区；结果有些字段可能为空。

## 音频与构建

### S13 — Windows 播放端点音频回环

- 标题：Loopback Recording
- https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording
- 用途：WASAPI loopback 分析系统正在播放的声音；共享模式、输出设备及受保护内容的能力边界。项目仅保留内存中的能量/起音特征。

### S14 — Python 回环音频适配器候选

- 标题：s0d3s/PyAudioWPatch
- https://github.com/s0d3s/PyAudioWPatch
- 用途：维护者文档说明其 WASAPI loopback 接口；实际采用前核对当前 wheel、许可、Python 兼容和真机设备行为。

### S23 — Windows 系统媒体播放会话

- 标题：GlobalSystemMediaTransportControlsSessionManager Class
- https://learn.microsoft.com/en-us/uwp/api/windows.media.control.globalsystemmediatransportcontrolssessionmanager
- 用途：读取接入 SystemMediaTransportControls 的播放会话；并不保证任意播放器都提供状态。实现需核实桌面进程的 Windows Runtime 绑定、能力与设备可用性，和真实音频节奏分析分开。

### S15 — PyInstaller 打包模型

- 标题：PyInstaller Manual；What PyInstaller Does and How It Does It
- https://pyinstaller.org/en/stable/
- https://pyinstaller.org/en/stable/operating-mode.html
- 用途：打包解释器与依赖、目录/单文件形式、系统与位数相关性；Windows 成品应在 Windows 构建并实际运行验证。

### S16 — Inno Setup 普通用户安装

- 标题：[Setup]: PrivilegesRequired
- https://jrsoftware.org/inno-setup/documentation/topic_setup_privilegesrequired.htm
- 用途：`lowest` 的非管理员安装语义；安装脚本还须确保路径与操作确实兼容普通用户。

## 说明

本文件保留短摘要和原始来源链接，未复制完整官方文档。生产依赖、接口与条款在 Codex 开始开发时应再次按需要核实；不得把文档示例里的版本号、城市坐标或返回天气直接作为用户的真实配置。
