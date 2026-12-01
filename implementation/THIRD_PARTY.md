# 第三方与素材

- CPython 3.12.10 遵循随附 Python 许可证。便携包使用 PyInstaller 6.13.0 打包，其许可证含应用分发例外。
- PySide6 Essentials、Shiboken 和使用的 Qt Core、GUI、Widgets、Network 等动态链接组件按 Qt for Python／Qt 对应模块的条款分发。随附许可证与声明。替换适用 LGPL 条款的兼容动态组件，可在 `_internal` 目录操作。软件自有代码与 Qt 组件保持分离。相应源码在 Qt 官方源码仓库、PyPI 源分发以及 Qt 6.8.3 源码公开归档获取。Qt 模块各自随附声明适用于相应模块。
- psutil、tzdata、PyAudioWPatch 与 PortAudio、PyWinRT、typing_extensions 的声明随对应版本许可证或项目源分发提供。实际版本见 requirements-runtime.txt。Windows 安装程序由 NSIS 3.11 编译。
- 天气地理编码、气象模型与预报来自 Open‑Meteo。天气数据采用 CC BY 4.0，默认免费 API 用于个人非商业用途。服务条款 https://open-meteo.com/en/terms ；许可 https://creativecommons.org/licenses/by/4.0/ 。
- 原画、56 帧角色 PNG、道具、图标及美术来源记录保存在原始交接目录。运行时动作通过原图裁切、锚点、局部变形及效果叠加派生。附带的原创文学示例由本项目编写。
- 暂未为应用源码或原画选定面向第三方的公开再许可。

## 对应版本的 Qt 源码

- Windows 发行包中的 Qt Core、GUI、Widgets 与 Network 库可从 QtBase 6.8.3 标签取得对应源码。[QtBase v6.8.3](https://github.com/qt/qtbase/tree/v6.8.3)
- Qt SVG 库使用 Qt SVG 6.8.3。[Qt SVG v6.8.3](https://github.com/qt/qtsvg/tree/v6.8.3)
- PySide6 Essentials 与 Shiboken 的绑定代码可从 Qt for Python 6.8.3 标签取得。[PySide6 与 Shiboken v6.8.3](https://github.com/pyside/pyside-setup/tree/v6.8.3)

随附许可文本位于 [licenses](licenses/)。便携版和安装版的许可证位于 `_internal/licenses`。构建和依赖版本见 [构建记录](reports/BUILD_INFO.md)。
