# 透明区域真实输入回归（1.1.1）

本轮发现并修复了普通模式下透明空白拦住后方窗口的问题。源码修复后的 Windows Qt / Wine 可见窗口测试通过，**尚不是原生 Windows 10/11 或最终 EXE 验收**。

## 原因与修复

透明绘制只改变外观；在 Qt 鼠标处理内 `event.ignore()` 不能保证系统重新向另一进程派发鼠标事件，`HTTRANSPARENT` 也不能作为跨进程穿透保证。原窗口仍占据完整矩形输入区域，因此能出现看得见后方按钮却点不到的情况。

现在从实际整窗合成图生成原生窗口区域 `QRegion` / `QWidget.setMask`：ARGB 为零的像素不属于窗口，非零 alpha 的角色、气泡、装饰和阴影保留。测试从操作系统输入入口送出真实鼠标事件，不将直接调用 Qt 控件或仅断言命中返回值当作跨进程证据。

## 本轮实测

测试代码：[check_pet_hit_windows.py](../../tests/check_pet_hit_windows.py)。一个进程创建真实 `Pet`，另一个独立 Win32 进程创建后方接收窗口，并记录实际收到的 `WM_LBUTTONDOWN`；报告记录双方 PID 与 `WindowFromPoint` 结果。临时测试状态与用户资料隔离。

| 检查 | 禁用 mask 的机制对照 | 应用新 mask |
|---|---|---|
| 窗口内三个 alpha=0 点 | 后方接收数各为 0，重现拦截 | 后方接收数各增加 1 |
| alpha=247 的角色实体点 | 角色收到单击，后方未收到 | 角色收到单击，后方未收到 |
| 启用完整穿透后点击实体点 | 后方收到 1 次 | 后方收到 1 次 |
| 同进程真实 Qt 后方按钮 | 点击数 0 | 点击数 1 |

- [机制对照结果](pet-hit-before-mask-control/result.json) / [标注目标截图](pet-hit-before-mask-control/cross-process-targets.png)：`PASS` 仅表示成功重现预期阻挡，**不表示功能通过，也不表示测试了旧 EXE**。旧最终包的实际缺陷由主流程另行观察。
- [修复后跨进程结果](pet-hit-after-mask/result.json) / [跨进程目标截图](pet-hit-after-mask/cross-process-targets.png) / [同进程按钮截图](pet-hit-after-mask/same-process-button-targets.png)。截图红圈是透明测试点，绿圈是实体点；白色矩形是独立接收进程自己的窗口，并非桌宠背景。
- 掩码修改后再次运行 [快捷环实际手势回归](quick-menu-wine-qt/result.json)：四角色截图、单击、双击打开聊天、右键菜单、拖动、聊天/工具窗口抑制和明确退出全部通过。该回归使用 Win32 鼠标事件，QPA=windows。
- [结束清场检查](post-mask-tests-exit.log)：桌宠、控制中心、聊天、托盘测试实例均不存在。保留宿主截图背景及合成器。
- [对应源码 SHA256](pet-hit-source-sha256.json)。

## 环境与边界

执行平台是 Windows CPython + Windows Qt QPA，经 Wine 兼容层运行，当前屏幕 DPR=1。真实不同进程输入已在此有限环境验证；原生 Windows 10/11、最终 EXE、多显示器及实际 125%/150%/200% 系统 DPI 仍需分别验收。DPR 注入和离屏几何单测不能替代这些实机条件。完整穿透恢复按钮另有生命周期集成测试，但本脚本没有按实际全局恢复热键，也未把整个 T023 场景标为原生通过。

```text
python -X utf8 tests/check_pet_hit_windows.py --disable-mask --expect-blank blocked --evidence reports/v1.1.1/pet-hit-before-mask-control
python -X utf8 tests/check_pet_hit_windows.py --evidence reports/v1.1.1/pet-hit-after-mask
```
