# F001–F024 与本机任务专项核对

此报告记录自动测试子集。`PASS` 仅表示所列步骤在其标注环境中通过，不表示完整 F 项或原生 Windows 10/11 验收全部通过。原生系统、最终安装包、托盘和桌面交互的主验收由总报告分别汇总。

## 本轮实际修复

- F005/F007：仅桌面模式隐藏时，托盘点击和重复启动曾不能显示桌宠；root 已统一加入临时桌面显示覆盖。真实跨进程 IPC 连续启动三次已验证。
- F024：角色气泡现在有独立关闭按钮。点击后不打开聊天、不隐藏桌宠；Qt 事件实测通过。
- 桌面文件：Windows 写入期间逐层持有目录句柄，拒绝 reparse point，并通过不共享删除防止原生 Windows 目录被替换。独占创建、扩展名、保留名、路径穿越、UTF-8 上限仍有效。
- 选区：读取期间剪贴板序号再次变化时，不再把这次内容作为选区提交，也不覆盖新复制的内容。
- F010/T125：卸载保留用户资料的默认行为和明确可选清除界面由 root 补充，安装器最终验证见总报告。

## 功能逐项结果

| 功能 | 自动子集 | 证据 |
|---|---|---|
| F001 Windows 桌面应用 | Windows source and packaged architecture reviewed; target Windows 10/11 real machine unavailable. | source review only; final build validation delegated |
| F002 双击 EXE 启动 | PyInstaller console=False and full resource collection reviewed; final 1.1.1 EXE check delegated to root. | source review only; final build validation delegated |
| F003 控制中心启动按钮 | PASS: real button hides/shows same controller | lifecycle-source.json; lifecycle-source.log |
| F004 关闭后留在托盘 | PASS: closing Qt windows preserves controller/focus; tray availability simulated | lifecycle-source.json; lifecycle-source.log |
| F005 完整托盘菜单 | PASS: required menu actions, four real role actions, tray Trigger desktop-only recovery; native icon pending | lifecycle-source.json; lifecycle-source.log |
| F006 明确退出 | PASS: shutdown stops timers/IPC/services and visible windows | lifecycle-source.json; lifecycle-source.log |
| F007 单实例与重复启动 | PASS: 3 actual child processes use primary lock/IPC, wake and exit | lifecycle-source.json; lifecycle-source.log |
| F008 位置与个性化记忆 | PASS: role/size/activity/position/settings reopen from disk; hotplug pending | lifecycle-source.json; lifecycle-source.log |
| F009 可选开机启动 | PASS: injected HKCU adapter checks quoted executable path, only owned Run value removal, idempotent disable | native-adapter-contracts-linux.log |
| F010 完整安装及便携交付 | Installer/portable source reviewed; explicit opt-in uninstall data removal added by root; final installer verification delegated to root. | source review only; final build validation delegated |
| F011 透明无边框 | PASS: Qt transparency/borderless flags; real wallpaper compositing pending | lifecycle-source.json; lifecycle-source.log |
| F012 自由拖动 | PASS: actual Qt click/drag/release events; drag does not produce tap or chat | companion-flow/result.json; companion-flow.log |
| F013 多显示器与缩放 | PASS: negative monitor clamp math; physical multi-monitor/DPI/hotplug NOT_RUN | lifecycle-source.json; lifecycle-source.log |
| F014 大小可调 | PASS: 80/160/300 actual rendered character frames; native DPI quality pending | lifecycle-source.json; lifecycle-source.log |
| F015 始终置顶 | PASS: topmost flag; external window stacking pending | lifecycle-source.json; lifecycle-source.log |
| F016 普通悬浮 | PASS: floating flag; external window stacking pending | lifecycle-source.json; lifecycle-source.log |
| F017 仅桌面显示 | PASS: injected foreground transition/debounce; Explorer/Win+D pending | lifecycle-source.json; lifecycle-source.log |
| F018 鼠标穿透 | PASS: flag/recovery; Windows QPA/Wine actual cross-process transparent/body clicks and same-process button | lifecycle-source.json; pet-hit-audit.md; pet-hit-after-mask/result.json |
| F019 找回桌宠 | PASS: recover hidden/offscreen/click-through and reset default size | lifecycle-source.json; lifecycle-source.log |
| F020 活动范围与边缘约束 | PASS: rectangle/nearby bounds and edge turn; drag checked in companion flow | lifecycle-source.json; lifecycle-source.log |
| F021 任务栏边缘散步 | PASS: all four simulated taskbar edges; real auto-hide pending | lifecycle-source.json; lifecycle-source.log |
| F022 全屏智能隐藏 | PASS: fullscreen/maximized/manual-hidden/excluded app adapters | lifecycle-source.json; lifecycle-source.log |
| F023 右键菜单与功能面板 | PASS: right-click opens real menu, requested routes present; native IME/edge menus pending | companion-flow/result.json; lifecycle-source.json |
| F024 低打扰交互 | PASS: nonactivating/no-focus flags and separate bubble dismissal; editor focus/native IME pending | lifecycle-source.json; lifecycle-source.log |

## 本机任务与隐私边界

- `desktop-tasks-linux.log`：7 项，6 通过，Windows 专属目录句柄测试跳过；真实 POSIX 符号链接及目录越界拒绝通过。
- `desktop-tasks-wine.log`：7 项，5 通过，2 跳过。Wine 未实际创建测试符号链接；也不遵循本测试所需的目录 no-delete-share 重命名语义，故不把兼容层当作 Windows 原生锁定验证。
- `productivity-boundaries-linux.log` / `productivity-boundaries-wine.log`：各 13 项通过，覆盖快捷入口白名单/无 shell/删除或修改后的旧预览拒绝、剪贴板富格式恢复、并发复制保护、异进程来源拒绝、11,000 字符预览上限、发送失败保留编辑。
- `companion-flow/result.json`：Qt 集成验证创建前预览、取消不写文件、创建成功、共享记录及重启恢复。外部 AI 用明确标注的本地 HTTP 夹具，不是真实付费提供方。

## 明确的环境缺口

原生 Windows 10/11、干净 Windows 普通用户双击启动、Explorer 重建、登录自启动、真实双屏/负坐标/混合 DPI/拔插、真实任务栏自动隐藏、第三方窗口穿透命中、中文 IME、最终安装/卸载均不能由本报告的源码/离屏测试替代。最终 EXE 的 Wine 证据也必须单列。

Windows 目录竞争测试曾在 Wine 中尝试重命名被 no-delete-share 打开的临时目录：Wine 允许该动作，随后原路径创建失败且未写入文件。该观察是兼容层语义缺口，不是原生 Windows 安全验证通过。原生测试 `test_windows_parent_is_pinned_during_write_and_released_afterward` 保留待实机执行。

源码快照校验见 `desktop-audit-source-hashes.json`。

补充：本报告起草后，已在 Windows QPA/Wine 的独立 Win32 接收进程验证透明点/完整穿透实体点收到真实鼠标消息，并修复普通模式透明空白拦截；见 [透明输入专项](pet-hit-audit.md)。该补充更新 F018 的有限环境证据，不替代原生 Windows 与最终 EXE 验收。
