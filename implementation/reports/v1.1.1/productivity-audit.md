# 1.1.1 专项验收：时钟、专注、个人资料与聊天操作

本报告对应原始 `docs/FEATURE_COVERAGE.csv` 的 **F067–F089**，并补充聊天创建提醒、待办、专注及长期记忆确认流程。14 组专项回归在 Linux Qt 和 Wine 中的 Windows Python / Qt 各通过一次。这里的“通过”仅表示下表列明的断言及源码 Qt 流程通过，不能代替原生 Windows 全场景验收或连续动画质量验收。

## 环境与复现

- 测试源文件：[test_productivity_acceptance.py](../../tests/test_productivity_acceptance.py)。
- Linux 日志：[productivity-linux.log](productivity-linux.log)：14 / 14 通过，8.719 秒。
- Windows Python / PySide6 经 Wine 运行，Qt 使用 `offscreen`，日志：[productivity-windows-offscreen.log](productivity-windows-offscreen.log)：14 / 14 通过，8.850 秒。
- 每项使用隔离临时目录、真实 Store、Controller、Qt 表单和绘制；用固定的带时区日期、可控墙钟/单调时钟及模拟系统空闲状态覆盖边界。所有资料为合成验收数据。
- Linux 截图：[productivity-qt-linux](productivity-qt-linux/)。Windows Qt 离屏截图：[productivity-qt-windows-offscreen](productivity-qt-windows-offscreen/)。旧 `productivity-qt-windows` 目录是前次运行，最终证据以本段链接为准。
- 生成时刻、各测试方法和源码 SHA-256 见 [productivity-results.json](productivity-results.json)。这些是专项测试时的源码信息，不是最终 EXE 的校验值。

在安装项目依赖的 Python 环境中，从 `implementation` 运行：

```bash
PYTHONPATH=src QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -p 'test_productivity_acceptance.py' -v
```

本次 Windows 路径的复现命令为：

```bash
LUMI_PRODUCTIVITY_EVIDENCE=reports/v1.1.1/productivity-qt-windows-offscreen \
QT_QPA_PLATFORM=offscreen \
/tmp/lumi-wine-up /tmp/lumi-win/python/python.exe -c "import sys,unittest;sys.path[:0]=['src','tests'];suite=unittest.defaultTestLoader.loadTestsFromName('test_productivity_acceptance');result=unittest.TextTestRunner(verbosity=2).run(suite);sys.exit(not result.wasSuccessful())"
```

## 原始功能逐项证据

| 功能 | 本次通过的具体检查 | 证据及范围边界 |
|---|---|---|
| F067 世界时钟 | 青岛、温哥华、伦敦添加、独立排序、删除及持久化；与天气城市列表分离；日期、当地时间和日夜标签显示。 | `test_F067_F068_*`；[时钟截图](productivity-qt-windows-offscreen/F067-world-clocks-dst.png)。钟表使用本地 IANA 数据计算，测试不依赖网络；未执行物理断网操作。日夜文字是当地小时段提示。 |
| F068 时区与夏令时 | 温哥华春季 PST → PDT 跳时、伦敦秋季 BST → GMT 重复时刻；日期事件不被 UTC 转日；纽约不存在/重复的精确时刻在实际编辑表单中拒绝，日期事件仍可保存。 | `test_F067_F068_*`、`test_F068_calendar_*`、`test_F073_F074_F078_*`。天气逐小时/日出日落不属于本专项的断言。 |
| F069 番茄钟 | 自定义工作/短休/长休及轮数；开始、暂停、继续、跳过、停止，短休与长休分支；可选自动开始下一阶段。 | `test_F069_F071_F072_F077_*`，实际 FocusTimer 与 Store。 |
| F070 陪伴学习 | 四角色专注时均选中 `read` 状态且帧可渲染；胶囊显示阶段；隐藏胶囊/桌宠后计时继续；暂停后退出学习状态。 | `test_F070_*`；[Nori](productivity-qt-windows-offscreen/F070-reading-penguin.png)、[Milo](productivity-qt-windows-offscreen/F070-reading-otter.png)、[Sora](productivity-qt-windows-offscreen/F070-reading-dragon.png)、[Lumi](productivity-qt-windows-offscreen/F070-reading-lumi.png)。只证明状态联动和静态帧，不能证明连续读书动画的自然程度。 |
| F071 专注结束 | 隐藏状态下完成仍写一条专注记录，完成回调重复调用不再写入/通知；切换休息阶段。 | `test_F069_F071_F072_F077_*`。通知调用被记录，未证明真实 Windows 气泡/声音或合书动作观感。 |
| F072 计时恢复 | 暂停状态关闭 Store 后重开剩余时间不变；模拟休眠墙钟前进、单调时钟不前进后完成；运行中计时保存、跨午夜重开只完成一次。 | 同上。属于受控时间与持久化恢复，未做物理睡眠/唤醒，也未杀进程。 |
| F073 自定义倒计时 | 实际表单创建、编辑、删除；全天与精确时刻，上海/温哥华时区；跨日标签“今天”和已过日期标签。 | `test_F073_F074_F078_*`；[日程截图](productivity-qt-windows-offscreen/F073-calendar-event.png)。 |
| F074 重复生日/周年 | 每年发生日、12 月到次年 1 月、2 月 29 日在平年取 2 月 28 日/闰年取原日期；一次性旧事件显示已过。 | `test_F073_F074_F078_*`。重复规则不预填任何用户生日。 |
| F075 临近日期装扮 | 提前量到期只通知一次，删事件后不再通知；旅行返回 travel 主题；已锁定秋叶不被庆祝帽覆盖。 | `test_F075_F078_*`。验证主题选择和绘制分支；不同旅行/生日装扮的完整动作观感由美术专项评估。 |
| F076 今日待办 | 实际表单中文多行创建/编辑；完成/撤销；当天筛选与全部列表；持久化重开；确认删除。 | `test_F076_*`；[待办截图](productivity-qt-windows-offscreen/F076-task-list.png)。中文通过 Qt 字段设值，不是 Windows 输入法交互。 |
| F077 待办关联专注 | 开始时保存关联任务 ID，完成记录包含时长；结束不自动完成任务；任务删除后仍能读取历史并刷新任务选择器。 | `test_F069_F071_F072_F077_*`。 |
| F078 日程入口/提醒 | 实际日程列表刷新及删除；精确事件去重；同时两条延期提醒不覆盖，队列在 Controller 重启后保留，恢复时只发一次合并通知。 | `test_F073_F074_F078_*`、`test_F075_F078_*`、`test_F078_F086_*`。托盘原生交互不在本专项。离线补发边界见后文。 |
| F079 桌面便签 | 中文、多行、特殊字符；自动保存状态；置顶设置保存；关闭前未等定时器的文本也立即保存；重开无损；已删条目不会被旧便签窗口复活。 | `test_F079_*`；[便签截图](productivity-qt-windows-offscreen/F079-note-autosave.png)。未验证原生窗口层级/输入法。 |
| F080 书架 | 实际书目表单保存书名、作者、阅读状态、评分和多行感想；选择合成本地封面缩放至不超过 240 × 320 并持久化；搜索作者；关联感悟可查。 | `test_F080_F081_F082_F083_*`；[书目截图](productivity-qt-windows-offscreen/F080-book-links.png)。文件选择器返回路径用固定夹具，图片解码/缩放/保存是真实执行。 |
| F081 文学摘录 | 保存作者/出处/页码/备注/书目关联；空作者、出处明确显示“未填写”；编辑当前摘录后每日一句立即读到新正文。 | 同上；[摘录截图](productivity-qt-windows-offscreen/F081-quote-metadata.png)。没有生成或补造作者。 |
| F082 每日一句 | 同日重复读取稳定；手动 `force=True` 换下一条后保留新选择；编辑所选条目后显示新版本。 | 同上。本轮已补手动换句参数，控制中心按钮由根控制器回归覆盖；本专项不把按钮点击算作已测。 |
| F083 感悟与灵感 | 关联书目的带日期感悟与独立灵感并存；导出 JSON 再导入后书目、摘录、感悟、灵感每条字段完全一致；删书后笔记不丢。 | 同上。JSON 无损迁移已测；纯文本导出未在此测试，其实现输出标题/正文，不宣称全部元数据以文本保存。 |
| F084 久坐 | 间隔到期、关闭、稍后提醒与勿扰；空闲达到阈值后重置活动累计，避免回到电脑立即提醒。 | `test_F084_F085_F086_*`。系统空闲时长为夹具，未验证原生 Windows 空闲检测。 |
| F085 喝水 | 开关、间隔、稍后提醒与其他提醒共用冷却；三个提醒同时满足时只发一个。 | 同上。活动时间段配置参与测试，但跨活动时段边界未由此专项独立覆盖。 |
| F086 休息/护眼 | 勿扰抑制、单一调度冷却、关闭后活动计数清零；用户日程延期不被另一条覆盖，恢复时合并。 | 同上及 `test_F078_F086_*`。Windows 通知外观由其他专项验证。 |
| F087 陪伴成长 | 重复日期只算一次；三个有效日期解锁星徽和额外动作；状态重开保留；清空成长不删除便签，16 个核心彩蛋定义仍在。 | `test_F087_F088_F089_*`。额外动作检查触发状态，不以此证明动画全部帧质量。 |
| F088 衣柜 | 四角色独立装扮保存、重开恢复、重置当前角色不影响其余；所有帽饰图像可读或有实际绘制；四角色 × 八项静态渲染。 | `test_F087_F088_F089_*`、`test_F088_all_hat_*`；[静态接触表](productivity-qt-windows-offscreen/F088-wardrobe-render-contact-sheet.png)，[行列说明](productivity-qt-windows-offscreen/F088-wardrobe-layout.json)。已目检各角色和配件有实际图像；运动时锚点/遮挡连续质量不由静态图证明。 |
| F089 季节/节日 | 明确北半球/南半球十二月分别为冬/夏；自动模式根据悉尼纬度为夏；温哥华采用城市当地二月而非 UTC 三月；关闭主题生效。 | `test_F087_F088_F089_*`。四角色季节饰物静态图见 F088；未声称全球节日规则完备。 |

## 新增聊天功能集成

`test_new_chat_action_confirmation_and_memory_opt_in_integration` 实际打开操作确认窗并点击按钮：取消新增待办没有写入；确认后才写入；AI 未启用也能识别明确的本地提醒、待办与专注意图。提醒在两小时后检查只补发一次，再检查不重复；开始 25 分钟专注进入运行状态。独立的 `tests/test_conversation_actions.py` 还覆盖精确标题完成待办、重名拒绝、焦点计时保护和提醒持久化等解析/执行边界。

长期记忆先成为未保存草稿，点击保存后才写入。默认不发送记忆；用户启用后上下文才包含所选记忆；关闭时清空可上传短期上下文而保留本地历史。证据：[操作确认](productivity-qt-windows-offscreen/new-action-confirmation.png)、[记忆授权](productivity-qt-windows-offscreen/new-memory-consent.png)。这是本地集成测试，没有用真实 AI 服务账户发送请求。

## 本轮修复与明确保留的边界

本专项发现并推动修复了：摘录缺失出处不明确、没有手动换句、精确日程未拒绝 DST 缺口/重叠、同时延期日程互相覆盖、延期队列重启丢失、世界时钟缺少日夜文字、季节未自动跟随所选城市纬度。修复后的相关断言已在上述两种运行环境通过。

普通日程与聊天提醒的补发规则不同，**不能把二者都称为无限离线补发**：

- 聊天创建的提醒持久化到事件记录，长期离线后仍能检查未送达项，允许提醒时合并发送并去重。
- 普通日程在程序运行时遇到隐藏/勿扰，可进入持久化延期队列；多条提醒分别保存，恢复后合并一次；队列有效期为两小时，过期不再刷屏，也不随备份迁移。
- 普通日程若在程序完全关闭期间到期且未进入延期队列，当前调度只有约三分钟补发窗口。更久之后重开不会补发该条普通日程。此边界本轮保留，不能标记为完整的长期离线提醒验收通过。

与原始验收场景的关系：T068、T080–T089 的上述数据/调度/Qt 分支有可重复证据，但完整场景还包含其他专项内容。**T090 未做突然断电、杀进程或异常退出**；这里的重启均为受控关闭 Store/Controller 后重新打开。**T031 未做真实 Windows 中文输入法操作**。物理睡眠、Windows 托盘/通知/窗口层级、屏幕缩放、多屏、连续动画、真实语音硬件与外部 AI 账号均不能从本报告推定为已验证。
