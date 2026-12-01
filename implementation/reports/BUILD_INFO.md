# 构建记录

| 项目 | 值 |
| --- | --- |
| 应用 | Lumi & Friends 1.0.0 |
| 目标 | Windows 10 1809 或更高版本及 Windows 11，x64 |
| 解释器 | 官方 Windows CPython 3.12.10 AMD64 嵌入发行件 |
| Qt 与绑定 | Qt 6.8.3，PySide6 Essentials 6.8.3，Shiboken 6.8.3 |
| 冻结工具 | PyInstaller 6.13.0，Windows x64 GUI bootloader，onedir |
| 安装器 | NSIS 3.11，AMD64 Unicode，简体中文，当前用户权限 |
| 当次冻结 | Debian 13 x64 工作区，Wine 10.0 Windows 兼容层下的 Windows Python |
| 当次安装器编译 | Debian 13 x64 上的 NSIS 3.11 |
| 构建时区 | 记录日期 2026-12-01，上海时间 |
| 代码签名 | unsigned |
| 独立重复构建 | `implementation/scripts/build-windows.ps1`，依赖为 implementation 中两份锁定文件 |
| 原画和引用 | 公开源码包含原画、可复现的资源处理脚本与 `research/ART_PROVENANCE.json` |
| QA 日志 | `pyinstaller-windows.log`、`nsis.log`、`distribution.json`、`core-tests.log`、`evidence` |

当前用户安装路径默认为 `%LOCALAPPDATA%\Programs\LumiFriends`。便携版与安装版共用 `%LOCALAPPDATA%\LumiFriends`，便于从便携使用迁移到安装版。便携运行所需 Windows Python 和 Qt 库在 `_internal` 中。安装器会在程序运行时阻止同一会话的升级或卸载，卸载会保留本地用户资料。

复现时，用 64 位 CPython 3.12.10、NSIS 3.11 和 PowerShell 运行以下命令。克隆仓库或解压源码 ZIP，保留仓库根目录和 `implementation` 的相对位置。

```powershell
cd implementation
.\scripts\build-windows.ps1 -Compiler 'C:\Program Files (x86)\NSIS\makensis.exe'
```

生成物位于 `implementation\dist`。可用 `scripts\verify_distribution.py` 验证 PE 架构和便携包结构。代码未签名，PE 构建和 ZIP 时间戳会因构建而异。
