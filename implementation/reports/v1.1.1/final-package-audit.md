# 1.1.1 最终 Windows 包检查

本报告对应 `distribution.json` 中的最终包：EXE SHA-256 为 `5a556778ea1a879985f77038a92788d529d422b1e314475f6b1020b52439a394`。28 个源码及打包文件在构建前后校验一致，便携 ZIP 解压至含中文和空格的独立目录。没有从源码启动来代替最终 EXE 启动。

环境是 Windows 程序经 Wine 10.0、Windows Qt 后端运行，单屏 1440×900 / 100% 缩放。这里的实际鼠标与 Win32 窗口证据不等于原生 Windows 10/11 终验。所有内容来自隔离测试资料。

## 最终 EXE 实际交互

- `final-portable-restart.json`：恢复 Nori、上海、位置和此前的示例待办/聊天/便签；宠物、控制中心和托盘消息窗口属于同一进程。
- `final-portable-drag.json`：真实 Win32 鼠标按下、移动、松开，窗口位置发生改变。
- `final-portable-transparent-click.json/png`：宠物窗口覆盖在控制中心上方，点击其透明留白后，后方“新建桌面便签”成功打开便签窗口。修复前相同位置被阻挡；独立进程接收点击另见 `pet-hit-audit.md`。
- `final-portable-doubleclick-chat.json`、`final-portable-shared-history.json`：实际双击角色打开聊天小窗，输入待办指令出现确认窗口，本次取消；点击完整记录进入控制中心，关闭小窗后控制中心仍存在。没有调用 AI。
- 实际依次切换四个角色；上海天气正常显示；新建并编辑示例便签，开始专注进入读书状态，停止后恢复。对外宣传截图来自最终 EXE；截图时没有重新绘制控件、字体或回复。
- `final-portable-hidden-tray.json`：关闭控制中心、聊天和宠物后，窗口对象隐藏、同一进程及托盘消息窗口保留。

`portable-*`（没有 `final-` 前缀）的首启选城、首次本地待办确认和退出记录来自本轮较早的 1.1.1 构建：它们帮助发现透明留白问题，不能误当成当前 EXE 哈希的证据。最终包使用该隔离资料再次验证恢复和上述流程。源码专项与最终包抽查互为补充，不表示全部场景都在最终 EXE 上重复执行。

- `final-portable-tray-restore.json`：真正双击 Wine 通知区图标，隐藏的角色恢复。
- `final-portable-three-launches.json`：同一资料目录连续再次启动三次 EXE，调用均返回，窗口仍属于原 PID。
- `final-portable-explicit-exit.json`、`final-portable-shell-exit.json`：菜单实际鼠标选择“退出程序”，所有应用窗口及托盘消息窗口消失，原启动进程返回。
- `final-portable-shell-open.json`：通过 Windows `ShellExecuteW` 文件打开动作直接启动 EXE，不依赖源码入口；没有把这一动作描述成资源管理器物理双击。

## 最终安装器与卸载

安装器 SHA-256 为 `7ef9afc7373dd8fe723d337331aa3c61f6ab7078893847d0c8b5fda233a989e5`。最后只修正了 NSIS 说明文字的换行转义并重新编译安装器，EXE 和便携 ZIP 字节未变。以下流程使用这个最终安装器重新完成，见 `installer-final.json`。

1. 在同一隔离 Wine 用户目录先安装公开的 1.1.0，再运行最终 1.1.1 `/S` 升级。数据库字节保持，发行目录的 1,263 个文件与安装目录逐个 SHA-256 匹配。
2. 开始菜单 `.lnk` 实际通过 `ShellExecuteW` 启动，见 `final-installed-shortcut-launch.json`。运行中再次安装返回 2、原安装 EXE 不变，见 `installer-running-guard.json`；明确从托盘退出，见 `final-installed-exit.json`。
3. 最终卸载器 `/S` 删除程序和开始菜单快捷方式，但保留数据库和专用测试标记；重新安装后测试资料仍在。
4. 交互卸载页的永久清理框默认未勾选，读取 Win32 控件状态确认；换行已是实际 CRLF，见 `uninstall-defaults.json`、`uninstall-data-controls.json` 与截图。
5. 勾选清理并点击卸载后出现第二次确认，默认选“否”。实际点击“否”后程序及测试资料都保留；再次点击卸载并明确选择“Yes”，程序和本次隔离用户资料才被删除。确认控件与画面见 `uninstall-confirm-controls.json/png`。
6. 测试结束后恢复原隔离环境的数据目录，未清理用户真实电脑内容。未进行原生 Windows UAC、真实桌面快捷方式双击或无 Python 的干净 Windows 验收。

## 资源测量的边界

`packaged-performance/visible.csv` 与 `hidden.csv` 是对最终 EXE 的每两秒进程采样，各持续五分钟。可见段之前已浏览聊天、天气、专注、便签及角色切换；因此记录的是使用后的驻留内存，不是冷启动最小值。后台使用真实天气，不调用 AI 或语音。采样中未持续读取每一帧的行为状态，不能仅凭窗口可见就宣称全程普通待机。

Wine 返回的句柄计数为 0，属于不可用指标，不能解释为没有句柄。低 CPU 读数受计数精度及未变画面不重绘影响；它不表示绝对不消耗 CPU，也不能预测原生 Windows 表现。内存高于 250 MiB 目标时明确判为目标未达标；缓存预热是可能因素，尚未量化根因，不直接断言泄漏或无泄漏。

另有 `stability-windows/result.json` / `stability-assessment.json` 的 20 分钟混合操作，但它加载的是修复前的源码快照，不能代替最终 EXE 的 20 分钟稳定性验收。
