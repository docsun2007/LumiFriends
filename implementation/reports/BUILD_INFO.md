# 1.1.2 构建补充

修复版沿用下述构建工具链。最新[源码快照](v1.1.2/source-sha256.json)、[发行校验](v1.1.2/distribution.json)、[专项报告](1.1.2-修复报告.md)。

以下是1.1.1的历史构建记录。

# 构建记录

| 项目 | 值 |
| --- | --- |
| 应用 | Lumi & Friends 1.1.1 |
| 目标 | Windows 10 1809+、Windows 11 x64 |
| 解释器 | 官方 Windows CPython 3.12.10 AMD64 嵌入发行件 |
| Qt 与绑定 | Qt 6.8.3 / PySide6 Essentials 6.8.3 / Shiboken 6.8.3 |
| 冻结 | PyInstaller 6.13.0，真实 Windows AMD64 GUI bootloader，onedir |
| 安装器 | NSIS 3.11 AMD64 Unicode，简体中文，当前用户权限 |
| 构建环境 | Debian 13 + Wine 10.0 的 Windows Python；NSIS 在 Linux 编译 |
| 本轮冻结源码 | [28 个源码/打包文件 SHA-256](v1.1.1/build-source-sha256.json)，构建前后逐个核对一致 |
| 构建证据 | [PyInstaller](v1.1.1/pyinstaller-windows.log)、[NSIS](v1.1.1/nsis.log)、[发行结构/PE/CRC/文件校验](v1.1.1/distribution.json) |
| 测试 | [1.1.1 验收报告](1.1.1-验收报告.md)，181 项自动测试：Linux 180 通过 / 1 跳过；Windows Python/Wine 179 通过 / 2 跳过 |
| 签名 | unsigned |

公开发行标签指向与源码 ZIP 一致的主分支提交；下载文件位于独立的 `v1.1.1-downloads` 标签，随附 SHA256SUMS.txt。源码 ZIP 包含原始美术资料、需求、源码、构建脚本、锁定依赖、第三方许可和真实报告，运行时派生图像可由 prepare_runtime.py 重建。

复现使用 64 位 CPython 3.12.10、NSIS 3.11、PowerShell，保留仓库目录结构：

```powershell
cd implementation
.\scripts\build-windows.ps1 -Compiler 'C:\Program Files (x86)\NSIS\makensis.exe'
```

产物在 `implementation\dist`，可运行 `scripts\verify_distribution.py` 验证 AMD64 类型、完整 ZIP 文件列表、CRC 与 SHA-256。PE/ZIP 时间戳会随构建改变，不宣称字节完全可复现。源码重建过程不需要用户的 AI 密钥。

安装默认 `%LOCALAPPDATA%\Programs\LumiFriends`，用户资料 `%LOCALAPPDATA%\LumiFriends`，便携与安装版共用用户资料。升级前必须明确退出；安装器检测同会话运行锁。卸载默认保留资料，只有交互时明确勾选并确认才删除；静默卸载保留。
