"""Record source coverage separately from release acceptance."""
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT.parent/'docs'
REPORT = ROOT/'reports'
MODULES = [
    (10,'app.py, windows.py, packaging/LumiFriends.spec, packaging/LumiFriends.nsi'),
    (24,'pet.py, app.py, windows.py, control.py'),
    (42,'behavior.py, pet.py, scripts/prepare_runtime.py, 原始角色素材'),
    (47,'behavior.py, pet.py, config/easter_eggs.json, app.py'),
    (66,'weather.py, app.py, pet.py, control.py, config/weather_rules.json'),
    (78,'data.py, control.py, app.py, notebook.py'),
    (89,'notebook.py, app.py, control.py, data.py, pet.py, scripts/prepare_runtime.py'),
    (97,'windows.py, media.py, chat.py, control.py, app.py'),
    (105,'control.py, data.py, app.py, windows.py, reports, scripts'),
]
PARTIAL = {
    41:'独立的局部变形与原始帧锚点已用。全动作未完成连续美术验收，原始补间与个别关节过渡还需打磨。',
    43:'4 个自然触发及4个手动预览已用。纸船的逐帧抓握与冰面滑行的细部补间仍需完善。',
    44:'4 个自然触发及4个手动预览已用。用原对比稿仰躺姿势，杯子和爪之间的逐帧过渡仍需完善。',
    45:'4 个自然触发及4个手动预览已用。书页翻卷、护书翅膀与合书的逐帧补间仍需完善。',
    46:'4 个自然触发及4个手动预览已用。围尾及霜印使用已有姿势和局部变形，参考规范中的细部动作仍需完善。',
    66:'四角色和天气表现分支已接通。天气搭配的逐动作锚定与所有边缘情形的美术验收待完成。',
    104:'105 项均对照检查。逐动作美术细化和最终原生 Windows 验收尚未收齐。',
    105:'已提供版本、构建、源码、产物、校验和兼容层证据。原生 Windows 验收证据缺失。',
}
EXTERNAL = {
    92:'需要可上报状态的真实 Windows 媒体会话及播放器。',
    93:'需要真实 Windows WASAPI 播放端点、声卡和设备切换。',
    94:'协议夹具通过。真实提供方需要模型以及服务所要求的密钥。',
    95:'凭据隔离有自动测试。真实服务连接需要可用模型与服务凭据。',
    96:'角色提示词和用户逐次授权上下文已接通。真实提供方验证待配置。',
}
WINE = set(list(range(1,9))+[10,11,12,19,23,25,48,50,62,69,72,79,98,101,105])
LOGIC = {30,37,39,40,42,43,44,45,46,48,49,51,52,53,54,55,56,57,58,59,60,
         61,62,63,64,65,66,67,68,69,70,71,72,73,74,77,80,81,82,84,85,86,
         92,93,94,95,96,97,99,101,102,103}
REAL_WEATHER = {48,49,51,52,53,58,61,63,64,65}


def write_features():
    original = SPEC/'FEATURE_COVERAGE.csv'
    with original.open(encoding='utf-8-sig',newline='') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) == 105
    with (REPORT/'逐项功能矩阵.csv').open('w',encoding='utf-8-sig',newline='') as f:
        dest = csv.writer(f)
        dest.writerow(('功能ID','分类','功能','实现状态','源码或资产位置','限定环境下取得的证据',
                       '原生 Windows 正式验收状态','剩余说明','原始要求','原始验收标准'))
        for row in rows:
            feature = int(row['功能ID'][1:])
            paths = next(label for end,label in MODULES if feature <= end)
            refs = []
            if feature in WINE:
                refs.append('参考 Wine 兼容层运行记录')
            if feature in LOGIC:
                refs.append('参考自动测试和对应渲染／协议夹具')
            if feature in REAL_WEATHER:
                refs.append('Open-Meteo 真实响应与 Linux Qt 链路记录')
            status = 'IMPLEMENTED_PENDING_EXTERNAL' if feature in EXTERNAL else 'NOT_RUN'
            note = PARTIAL.get(feature,EXTERNAL.get(feature,'原生 Windows 最终场景未运行。'))
            dest.writerow((row['功能ID'],row['分类'],row['功能'],
                           '部分实现' if feature in PARTIAL else '已实现',paths,
                           '；'.join(refs) or '参见源码，完整场景尚未执行',status,note,
                           row['明确要求'],row['验收标准']))


def write_scenarios():
    runs = {
        'T001':'Wine 可见窗口及应用日志', 'T003':'Wine 重复启动及进程窗口句柄',
        'T004':'Wine WM_CLOSE、桌宠隐藏和后台进程保留',
        'T005':'Wine WM_CLOSE、控制中心隐藏和桌宠仍可见',
        'T006':'Wine 可见托盘图标、双击恢复及右键',
        'T007':'Wine 托盘退出及进程、日志检查',
        'T012':'Wine 实际鼠标拖放',
        'T022':'Linux Qt 和 Wine 鼠标拖放',
        'T040':'原画对照及离屏 20 组合渲染',
        'T041':'Qt 形象切换与预览路径抽测',
        'T042':'Win32 兼容层可见窗口，离屏姿势证据',
        'T045':'Qt 计时和读书姿态',
        'T046':'20 个夹具组合的 Qt 渲染',
        'T047':'16 个预览路径及自然规则单测，完整动作验收仍欠',
        'T060':'Open-Meteo 真实地理编码',
        'T061':'Linux Qt 中真实天气与 168 小时／7 天响应',
        'T063':'同源天气分类与 Qt 夹具',
        'T064':'WMO 分类及未知码单测',
        'T065':'本次兼容层真实请求超时，Qt 仍可交互。未覆盖所有故障类型',
        'T066':'缓存回滞和降雨概率单测，未注入所有提醒和断网状态',
        'T067':'真实太阳时刻、时区及昼夜字段',
        'T068':'IANA 夏令时与日期边界单测',
        'T070':'源码启动与开发模式切换抽测',
        'T080':'逻辑时钟跨休眠和重启及 Qt 暂停／读书测试',
        'T081':'年度复现及闰日逻辑测试',
        'T089':'SQLite 持久化和结构化备份自动测试',
        'T104':'AI 默认关闭与本地协议测试',
        'T106':'备份隔离与 Wine 中 DPAPI 加密、解密和删除',
        'T120':'兼容层独立中文路径便携包',
        'T121':'Wine 独立打包运行，未使用原生 Windows 干净系统',
        'T122':'Wine 用户目录安装与安装器令牌声明',
        'T123':'Wine 中文路径安装、直接启动及卸载通过；Wine Shell 从该路径的快捷方式启动失败',
        'T125':'Wine 卸载与用户资料保留',
        'T126':'AMD64 PE 与便携 ZIP 校验及 SHA-256',
        'T127':'Wine 列出已测关键流程，在线快照在 Linux Qt 单独验证',
    }
    with (REPORT/'验收场景矩阵.csv').open('w',encoding='utf-8-sig',newline='') as f:
        dest = csv.writer(f)
        dest.writerow(('场景','名称','原始预期','原生 Windows 正式状态','其他证据或范围'))
        for line in (SPEC/'ACCEPTANCE_CRITERIA.md').read_text(encoding='utf-8').splitlines():
            if not re.match(r'^\| T\d+ \|',line):
                continue
            key,name,expected,*_ = [x.strip() for x in line.split('|')[1:]]
            external = key in ('T101','T102','T105','T109')
            dest.writerow((key,name,expected,'IMPLEMENTED_PENDING_EXTERNAL' if external else 'NOT_RUN',
                           runs.get(key,'对应原生场景尚未运行。')))


if __name__ == '__main__':
    write_features()
    write_scenarios()
