"""Chinese control center for the native pet and local tools."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from uuid import uuid4
from zoneinfo import ZoneInfo

from PySide6.QtCore import QDate, QSignalBlocker, QTimer, Qt
from PySide6.QtGui import QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QFileDialog, QFormLayout, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QKeySequenceEdit, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTabWidget,
    QTableWidget, QTableWidgetItem, QTextEdit, QTimeEdit, QVBoxLayout, QWidget)

from . import __version__
from .behavior import CHARACTERS, EGGS
from .chat_window import ConversationInput, transcript_text
from .ai_profiles import ProfilesWidget
from .data import BUNDLE, config, local_time
from .notebook import EntryList, buttons, daily_sentence
from .weather import CODE_CATEGORY, NAMES, city_label, convert_temp, local_timestamp, measured, provider_day, rows_by_time

STYLE = '''
QWidget { background: #f8fafb; color: #243a47; font-size: 13px; }
QWidget#sidebar { background: #e9f0f4; }
QScrollArea, QStackedWidget, QTabWidget::pane { border: none; }
QLabel#title { color: #183343; font-size: 27px; font-weight: 700; }
QLabel#caption { color: #4d6674; padding-bottom: 6px; }
QLabel#clock { font-size: 39px; font-weight: 700; color: #244c61; }
QLabel#card { background: #eaf3f6; border-radius: 9px; padding: 13px; }
QPushButton { background: #e7eff3; border: 1px solid #cbdce4; border-radius: 6px; padding: 7px 11px; }
QPushButton:hover { background: #d9eaf1; }
QPushButton:pressed { background: #c8e2ed; }
QPushButton:disabled { color: #8496a0; background: #eff3f5; }
QPushButton#primary { background: #245c70; color: white; border: 1px solid #245c70; font-weight: 700; }
QLineEdit, QTextEdit, QSpinBox, QComboBox, QDateEdit, QTimeEdit, QListWidget, QTableWidget {
  background: white; border: 1px solid #ccdbe4; border-radius: 5px; padding: 4px; }
QWidget:focus { outline: none; }
QPushButton:focus, QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus,
QSpinBox:focus, QCheckBox:focus { border: 1px solid #287b9a; }
QListWidget::item { padding: 6px; }
QListWidget::item:selected { background: #d8eaf3; color: #17394c; }
QTabBar::tab { background: #e9f0f4; padding: 7px 13px; margin-right: 2px; }
QTabBar::tab:selected { background: #d7e9f1; color: #17394c; }
QHeaderView::section { background: #e8eff3; border: none; padding: 6px; }
'''
PAGE_NAMES = {
    'home':'桌宠', 'weather':'天气与时钟', 'focus':'专注', 'agenda':'日程与待办',
    'notebook':'便签与书架', 'wardrobe':'装扮与彩蛋', 'media':'系统与音乐',
    'chat':'AI 对话', 'settings':'设置',
}
HATS = [('随主题',''),('无帽饰','none'),('睡帽','sleep_cap'),('庆祝帽','party_hat'),
        ('秋叶','autumn_leaf'),('雪花','snowflake'),('春花','spring'),('小太阳','sun')]
LANG = {'work':'专注','short':'短休息','long':'长休息'}


def label(text='', name=''):
    result = QLabel(text)
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setWordWrap(True)
    result.setObjectName(name)
    return result


def combo(values, current=None):
    w = QComboBox()
    for title,value in values:
        w.addItem(title,value)
    at = w.findData(current)
    if at >= 0:
        w.setCurrentIndex(at)
    return w


def table(columns):
    t = QTableWidget(0,len(columns))
    t.setHorizontalHeaderLabels(columns)
    t.verticalHeader().hide()
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setMinimumHeight(180)
    return t


def fill_table(t, rows):
    t.setRowCount(len(rows))
    for i,row in enumerate(rows):
        for j,value in enumerate(row):
            t.setItem(i,j,QTableWidgetItem(value))


class Center(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.s = controller.store.settings
        self.weather = controller.weather
        self.store = controller.store
        self.focus = controller.focus
        self.chat = controller.chat
        self.setWindowTitle('Lumi & Friends · 控制中心')
        self.setStyleSheet(STYLE)
        self.resize(1020,700)
        self.setMinimumSize(740,500)
        self.pages, self.entries, self.setting_widgets = {}, {}, []
        self.watch = self.s['active_city']
        self.watching_active = True
        self.chat_rows_text = None
        self.outfit_edited = False
        self.test_status = '真实天气模式'
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0,0,0,0)
        sidebar = QFrame(objectName='sidebar')
        sidebar.setFixedWidth(176)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16,26,12,18)
        self.brand = label('Lumi & Friends','title')
        self.brand.setStyleSheet('font-size: 19px;')
        side.addWidget(self.brand)
        nav = QListWidget()
        nav.setStyleSheet('QListWidget { background: transparent; border: none; }')
        for key,name in PAGE_NAMES.items():
            entry = QListWidgetItem(name)
            entry.setData(Qt.ItemDataRole.UserRole,key)
            nav.addItem(entry)
        if controller.developer:
            entry = QListWidgetItem('开发验证')
            entry.setData(Qt.ItemDataRole.UserRole,'debug')
            nav.addItem(entry)
        nav.currentItemChanged.connect(lambda item,_: self.navigate(item.data(Qt.ItemDataRole.UserRole)) if item else None)
        side.addWidget(nav)
        side.addWidget(label('控制中心关闭后可从托盘恢复。','caption'))
        outer.addWidget(sidebar)
        self.nav = nav
        self.stack = QStackedWidget()
        outer.addWidget(self.stack,1)
        self.build_home()
        self.build_weather()
        self.build_focus()
        self.build_agenda()
        self.build_notebook()
        self.build_wardrobe()
        self.build_media()
        self.build_chat()
        self.build_settings()
        if controller.developer:
            self.build_debug()
        self.weather.changed.connect(self.weather_update)
        self.weather.found.connect(self.search_results)
        self.chat.changed.connect(self.chat_update)
        self.chat.chunk.connect(lambda _: self.chat_update())
        self.chat.status_changed.connect(self.chat_status.setText)
        self.nav.setCurrentRow(0)
        self.refresh_settings()

    def page(self, key, heading, sub='', scroll=False):
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22,18,22,18)
        layout.setSpacing(11)
        layout.addWidget(label(heading,'title'))
        if sub:
            layout.addWidget(label(sub,'caption'))
        top = content
        if scroll:
            top = QScrollArea()
            top.setWidgetResizable(True)
            top.setWidget(content)
        self.stack.addWidget(top)
        self.pages[key] = top
        return layout

    def closeEvent(self,event):
        if self.c.exiting:
            event.accept()
            return
        event.ignore()
        if not self.c.tray_available():
            self.showMinimized()
            return
        self.hide()
        self.c.center_hidden()

    def navigate(self, key):
        if key not in self.pages:
            return
        if self.stack.currentWidget() == self.pages.get('wardrobe') and key != 'wardrobe':
            self.c.pet.preview_costume = None
            self.c.pet.update()
            self.outfit_edited = False
        if self.stack.currentWidget() == self.pages.get('debug') and key != 'debug':
            self.weather.set_preview()
            self.preview_label.setText('真实天气模式')
        self.stack.setCurrentWidget(self.pages[key])
        self.tick(True)
        if key == 'weather':
            self.weather_update()
            if self.watch:
                self.weather.refresh(self.watch)
        if key == 'wardrobe':
            self.wardrobe_update()
        if key == 'chat':
            self.chat_update()

    def route(self,key):
        for number in range(self.nav.count()):
            if self.nav.item(number).data(Qt.ItemDataRole.UserRole) == key:
                self.nav.setCurrentRow(number)
                return

    def build_home(self):
        layout = self.page('home','你的桌面伙伴','从这里显示桌宠、切换角色或查看今天的陪伴记录。')
        row = QHBoxLayout()
        self.home_art = QLabel()
        self.home_art.setFixedSize(244,244)
        self.home_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.home_art)
        actions = QVBoxLayout()
        self.home_role = label('', 'title')
        actions.addWidget(self.home_role)
        self.home_state = label('', 'caption')
        actions.addWidget(self.home_state)
        self.home_button = QPushButton('显示桌宠',objectName='primary')
        self.home_button.clicked.connect(self.c.toggle_pet)
        actions.addWidget(self.home_button)
        self.role_select = combo([(r['display_name'],k) for k,r in CHARACTERS.items()])
        self.role_select.currentIndexChanged.connect(lambda: self.c.switch_role(self.role_select.currentData()))
        actions.addWidget(self.role_select)
        buttons(actions,[('找回桌宠',self.c.recover),('新建桌面便签',self.c.quick_note)])
        actions.addStretch(1)
        row.addLayout(actions,1)
        layout.addLayout(row)
        self.growth = label('', 'card')
        layout.addWidget(self.growth)
        self.bonus = QPushButton('预览陪伴小动作')
        self.bonus.clicked.connect(self.c.growth_action)
        layout.addWidget(self.bonus,0,Qt.AlignmentFlag.AlignLeft)
        self.today = label('', 'card')
        layout.addWidget(self.today)
        layout.addStretch(1)

    def build_weather(self):
        layout = self.page('weather','天气与世界时钟',
                           '选择你关注的城市。Open‑Meteo 提供基于气象模型的天气数据。')
        self.city_setup = QFrame()
        self.city_setup.setStyleSheet('QFrame { background: #eaf3f6; border-radius: 9px; }')
        setup = QVBoxLayout(self.city_setup)
        setup.addWidget(label('先选一座城市，让天气陪着你。', 'title'))
        setup.addWidget(label('可以选择青岛、上海，或搜索其他城市。选好后才开始查询天气；也可以稍后再选。'))
        self.suggested_cities = config('app_defaults')['weather']['suggested_cities']
        choices = [(city['name'],lambda checked=False,city=city:self.choose_suggested_city(city))
                   for city in self.suggested_cities]
        buttons(setup, choices + [('搜索其他城市',self.show_city_search)])
        layout.addWidget(self.city_setup)
        self.weather_tabs = tabs = QTabWidget()
        layout.addWidget(tabs,1)
        panel = QWidget()
        p = QVBoxLayout(panel)
        cityrow = QHBoxLayout()
        self.city_combo = combo([])
        self.city_combo.setMinimumWidth(185)
        self.city_combo.currentIndexChanged.connect(self.view_city)
        cityrow.addWidget(self.city_combo,1)
        for text, fn in [('驱动桌宠',self.activate_city),('↑',lambda:self.move_city(-1)),
                         ('↓',lambda:self.move_city(1)),('移除',self.remove_city),('刷新',self.refresh_city)]:
            b = QPushButton(text)
            b.clicked.connect(fn)
            cityrow.addWidget(b)
        p.addLayout(cityrow)
        self.weather_card = label('暂无天气', 'card')
        p.addWidget(self.weather_card)
        table_tabs = QTabWidget()
        self.hour_table = table(['当地时间','天气','温度','降水概率','降水'])
        self.day_table = table(['当地日期','天气','最高／最低','降水概率','降水量','日出／日落'])
        table_tabs.addTab(self.hour_table,'逐小时')
        table_tabs.addTab(self.day_table,'未来七天')
        p.addWidget(table_tabs,1)
        tabs.addTab(panel,'天气详情')

        places = QWidget()
        p2 = QVBoxLayout(places)
        self.search = QLineEdit(placeholderText='城市名称、拼音或英文')
        self.search_timer = QTimer(self,singleShot=True,interval=350)
        self.search_timer.timeout.connect(lambda:self.weather.search(self.search.text()))
        self.search.textChanged.connect(self.schedule_search)
        p2.addWidget(self.search)
        buttons(p2,[(city['name'],lambda checked=False,query=city['query']:self.search.setText(query))
                    for city in config('app_defaults')['clock']['favorite_city_queries']]
                   + [('手动坐标',self.custom_city)])
        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(lambda _: self.add_city())
        self.search_status = label('输入城市名称并选择搜索结果。')
        p2.addWidget(self.results)
        p2.addWidget(self.search_status)
        buttons(p2,[('收藏为天气城市',self.add_city),('加入世界时钟',self.add_clock_result)])
        tabs.addTab(places,'搜索和收藏')

        clockpanel = QWidget()
        p3 = QVBoxLayout(clockpanel)
        self.clocklist = QListWidget()
        p3.addWidget(self.clocklist)
        buttons(p3,[('加入当前查看城市',self.add_clock),('新增时区',self.custom_clock),
                    ('↑',lambda:self.move_clock(-1)),('↓',lambda:self.move_clock(1)),('移除',self.remove_clock)])
        tabs.addTab(clockpanel,'世界时钟')
        if not self.weather.city():
            tabs.setCurrentIndex(1)

    def show_city_search(self):
        self.weather_tabs.setCurrentIndex(1)
        self.search.setFocus()

    def choose_suggested_city(self, city):
        self.weather.add(dict(city))
        self.weather.set_active(city['id'])
        self.watch, self.watching_active = city['id'], True
        self.weather_update()
        self.weather_tabs.setCurrentIndex(0)

    def schedule_search(self, term):
        self.weather.http.cancel('city-search')
        self.results.clear()
        self.search_status.setText('正在搜索…' if len(term.strip()) >= 2 else '请输入至少两个字符。')
        self.search_timer.start()

    def search_results(self, values, error):
        self.results.clear()
        self.search_status.setText(error or f'找到 {len(values)} 个地点。请选择城市与时区。')
        for value in values:
            item = QListWidgetItem(city_label(value))
            item.setData(Qt.ItemDataRole.UserRole,value)
            self.results.addItem(item)

    def selected_result(self):
        item = self.results.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def add_city(self):
        if city := self.selected_result():
            first_choice = not self.weather.city()
            self.weather.add(city)
            self.watch, self.watching_active = city['id'], city['id'] == self.s['active_city']
            self.weather_update()
            self.weather.refresh(self.watch)
            self.search_status.setText(f"已收藏 {city['name']}")
            if first_choice:
                self.weather_tabs.setCurrentIndex(0)

    def custom_city(self):
        fields = [('地点名称',''),('纬度（-90 到 90）',''),('经度（-180 到 180）',''),('IANA 时区','Asia/Shanghai')]
        values = []
        for name,value in fields:
            out, ok = QInputDialog.getText(self,'自定义地点',name,text=value)
            if not ok:
                return
            values.append(out.strip())
        name,lat,lon,zone = values
        try:
            lat,lon = float(lat),float(lon)
            ZoneInfo(zone)
            if not name or not -90 <= lat <= 90 or not -180 <= lon <= 180:
                raise ValueError
        except (ValueError,KeyError):
            QMessageBox.warning(self,'地点格式错误','检查名称、经纬度和 IANA 时区，例如 Asia/Shanghai。')
            return
        city = dict(id='manual-'+uuid4().hex,name=name,lat=lat,lon=lon,timezone=zone)
        first_choice = not self.weather.city()
        self.weather.add(city)
        self.watch,self.watching_active = city['id'],city['id'] == self.s['active_city']
        self.weather_update()
        self.weather.refresh(self.watch)
        if first_choice:
            self.weather_tabs.setCurrentIndex(0)

    def add_clock_result(self):
        if city := self.selected_result():
            self.add_clock_value(city)
            self.search_status.setText(f"已把 {city['name']} 加入世界时钟")

    def add_clock(self):
        if city := self.weather.city(self.watch):
            self.add_clock_value(city)

    def custom_clock(self):
        name, ok = QInputDialog.getText(self,'新增时钟','显示名称')
        if not ok or not name.strip():
            return
        zone, ok = QInputDialog.getText(self,'新增时钟','IANA 时区',text='Asia/Shanghai')
        if not ok:
            return
        try:
            ZoneInfo(zone.strip())
        except (ValueError,KeyError):
            QMessageBox.warning(self,'无效时区','请使用 IANA 时区，例如 Europe/London。')
            return
        self.add_clock_value(dict(id='clock-'+uuid4().hex,name=name.strip(),timezone=zone.strip()))

    def add_clock_value(self,city):
        if not any(x['id'] == city['id'] for x in self.s['clocks']):
            self.s['clocks'].append(dict(city))
            self.store.save()
            self.update_clocks()

    def move_clock(self,step):
        i = self.clocklist.currentRow()
        if i >= 0 and 0 <= i+step < len(self.s['clocks']):
            self.s['clocks'][i],self.s['clocks'][i+step] = self.s['clocks'][i+step],self.s['clocks'][i]
            self.store.save()
            self.update_clocks()
            self.clocklist.setCurrentRow(i+step)

    def remove_clock(self):
        i = self.clocklist.currentRow()
        if i >= 0:
            self.s['clocks'].pop(i)
            self.store.save()
            self.update_clocks()

    def update_clocks(self):
        choice = self.clocklist.currentRow()
        now = datetime.now(timezone.utc)
        host = local_time(self.s,now.timestamp())
        lines = []
        for city in self.s['clocks']:
            zoned = now.astimezone(ZoneInfo(city['timezone']))
            diff = (zoned.utcoffset()-host.utcoffset()).total_seconds()/3600
            diff_label = f'{diff:+g} 小时' if diff else '与作息时区相同'
            data,_,status = self.weather.record(city['id'])
            day = next((row for row in rows_by_time(data.get('daily'))
                        if provider_day(row['time'],data,'%Y-%m-%d') == zoned.date().isoformat()),None) if data else None
            solar = ' · 日出／日落 ' + local_timestamp(day.get('sunrise'),city,'%H:%M') + '／' + local_timestamp(day.get('sunset'),city,'%H:%M') if day else ''
            period = ('深夜' if zoned.hour < 6 else '早晨' if zoned.hour < 10 else
                      '白天' if zoned.hour < 18 else '傍晚' if zoned.hour < 22 else '夜晚')
            lines.append(f"{city['name']}  ·  {zoned:%Y-%m-%d %H:%M:%S %Z}  ·  {period} · {diff_label}{solar}")
        if not lines:
            lines = ['暂无独立时钟。可把天气城市加入时钟，或直接新增 IANA 时区。']
        self.clocklist.clear()
        self.clocklist.addItems(lines)
        self.clocklist.setCurrentRow(choice)

    def refresh_city(self):
        if self.watch and not self.weather.refresh(self.watch,manual=True):
            self.weather_card.setText(self.weather_card.text()+'\n正在请求或刷新间隔未到。')

    def view_city(self):
        if self.city_combo.currentData():
            self.watch = self.city_combo.currentData()
            self.watching_active = self.watch == self.s['active_city']
            self.render_weather()
            self.weather.refresh(self.watch)

    def activate_city(self):
        if self.watch:
            self.watching_active = True
            self.weather.set_active(self.watch)

    def remove_city(self):
        if self.watch:
            self.weather.remove(self.watch)
            if not self.weather.city(self.watch):
                self.watch = self.s['active_city']
            self.weather_update()

    def move_city(self,step):
        if self.watch:
            self.weather.move(self.watch,step)

    def weather_update(self):
        self.city_setup.setVisible(not self.weather.city())
        if self.watching_active or not self.weather.city(self.watch):
            self.watch = self.s['active_city']
        with QSignalBlocker(self.city_combo):
            self.city_combo.clear()
            for city in self.weather.cities():
                suffix = '（桌宠）' if city['id'] == self.s['active_city'] else ''
                self.city_combo.addItem(f"{city['name']}{suffix}",city['id'])
            pos = self.city_combo.findData(self.watch)
            self.city_combo.setCurrentIndex(pos)
        self.render_weather()

    def render_weather(self):
        city = self.weather.city(self.watch)
        data,age,state = self.weather.record(self.watch)
        if not city or not data:
            status = ('请选择或收藏天气城市。' if not city else
                      f"{city['name']} · "+self.weather.error.get(city['id'],'正在获取天气…'))
            self.weather_card.setText(status)
            fill_table(self.hour_table,[])
            fill_table(self.day_table,[])
            return
        c = data['current']
        units = data.get('current_units',{})
        reference = c.get('time',0) if state == 'test' else datetime.now(timezone.utc).timestamp()
        today = datetime.fromtimestamp(reference,ZoneInfo(city['timezone'])).date().isoformat()
        daily = [row for row in rows_by_time(data.get('daily')) if provider_day(row['time'],data,'%Y-%m-%d') >= today]
        d = daily[0] if daily else {}
        temp = lambda value:convert_temp(value,self.s['weather']['temperature_unit'])
        name = NAMES[CODE_CATEGORY.get(c.get('weather_code'),'unknown')]
        source = {'test':'开发天气夹具 · 模拟', 'fresh':'Open‑Meteo · 气象模型',
                  'stale':'Open‑Meteo · 上次成功缓存'}[state]
        wind = measured(c.get('wind_speed_10m'),' '+units.get('wind_speed_10m','m/s'),1)
        forecast = local_timestamp(c.get('time'),city)
        fetched = local_timestamp(self.weather.cache.get(city['id'],{}).get('fetched'),city) if state != 'test' else '模拟'
        solar = local_timestamp(d.get('sunrise'),city,'%H:%M')+'／'+local_timestamp(d.get('sunset'),city,'%H:%M')
        detail = (f"{city_label(city)}\n{name}  {temp(c.get('temperature_2m'))} · 体感 {temp(c.get('apparent_temperature'))}"
                  f" · 高／低 {temp(d.get('temperature_2m_max'))}／{temp(d.get('temperature_2m_min'))}\n"
                  f"湿度 {measured(c.get('relative_humidity_2m'),'%')} · 风 {wind} · "
                  f"阵风 {measured(c.get('wind_gusts_10m'),' '+units.get('wind_gusts_10m','m/s'),1)} · "
                  f"降水 {measured(c.get('precipitation'),' mm',1)} · 日出／日落 {solar}\n"
                  f"{source} · 数据时刻 {forecast} · 获取时间 {fetched}")
        if state == 'stale' and city['id'] in self.weather.error:
            detail += '\n' + self.weather.error[city['id']]
        hourly = [h for h in rows_by_time(data.get('hourly')) if h['time'] >= reference][:24]
        if len(daily) < 7 or not hourly:
            detail += f'\n预报可用范围：未来 {len(daily[:7])} 天、{len(hourly)} 个小时；缺失时段不会用旧预报补齐。'
        self.weather_card.setText(detail)
        fill_table(self.hour_table,[(local_timestamp(h['time'],city,'%m-%d %H:%M %Z'),
                  NAMES[CODE_CATEGORY.get(h.get('weather_code'),'unknown')],temp(h.get('temperature_2m')),
                  measured(h.get('precipitation_probability'),'%'),measured(h.get('precipitation'),' mm',1)) for h in hourly])
        fill_table(self.day_table,[(provider_day(h['time'],data),
                  NAMES[CODE_CATEGORY.get(h.get('weather_code'),'unknown')],
                  temp(h.get('temperature_2m_max'))+' / '+temp(h.get('temperature_2m_min')),
                  measured(h.get('precipitation_probability_max'),'%'),measured(h.get('precipitation_sum'),' mm',1),
                  local_timestamp(h.get('sunrise'),city,'%H:%M')+' / '+local_timestamp(h.get('sunset'),city,'%H:%M')) for h in daily[:7]])

    def build_focus(self):
        lay = self.page('focus','专注时间','计时可在后台继续。专注期间桌宠陪你读书。')
        self.focus_clock = label('', 'clock')
        lay.addWidget(self.focus_clock)
        self.focus_label = label('', 'caption')
        lay.addWidget(self.focus_label)
        self.focus_task = combo([])
        lay.addWidget(self.focus_task)
        buttons(lay,[('开始／继续',lambda:self.c.focus_start(self.focus_task.currentData())),
                     ('暂停',self.focus.pause),('跳过',lambda:self.focus.advance(False)),('停止',self.focus.stop)])
        form = QFormLayout()
        for key,text,mx in [('work_minutes','专注分钟',180),('short_break_minutes','短休息分钟',90),
                            ('long_break_minutes','长休息分钟',180),('rounds_before_long_break','长休息轮数',12)]:
            self.spin(form,text,('focus',key),1,mx)
        self.check(form,'自动开始下一阶段',('focus','auto_start_next'))
        self.check(form,'专注时陪读',('focus','pet_reads_during_focus'))
        self.check(form,'显示桌面计时',('focus_capsule',))
        lay.addLayout(form)
        self.focus_history = QListWidget()
        lay.addWidget(self.focus_history,1)

    def task_choices(self):
        saved = self.focus_task.currentData()
        self.focus_task.clear()
        self.focus_task.addItem('关联待办（可选）','')
        for e in self.store.rows('task'):
            if not e.get('done'):
                self.focus_task.addItem(e['title'],e['id'])
        index = self.focus_task.findData(saved)
        if index >= 0:
            self.focus_task.setCurrentIndex(index)

    def entry_tabs(self,layout,kinds):
        tabs = QTabWidget()
        for kind,name in kinds:
            entry = EntryList(self.store,kind)
            self.entries[kind] = entry
            entry.changed.connect(self.content_changed)
            entry.note_requested.connect(self.c.open_note)
            tabs.addTab(entry,name)
        layout.addWidget(tabs,1)

    def build_agenda(self):
        lay = self.page('agenda','日程与待办','按日期管理任务、倒计时、生日和周年。')
        self.entry_tabs(lay,[('task','待办'),('event','日程与倒计时')])

    def build_notebook(self):
        lay = self.page('notebook','便签与书架')
        self.quote = label('', 'card')
        lay.addWidget(self.quote)
        self.entry_tabs(lay,[('note','桌面便签'),('book','书架'),('quote','摘录'),
                             ('reflection','读书感悟'),('idea','创作灵感')])
        buttons(lay,[('换一句',lambda:self.update_quote(force=True)),
                     ('新建桌面便签',self.c.quick_note),('导出文字',self.export_text)])

    def export_text(self):
        name,_ = QFileDialog.getSaveFileName(self,'导出阅读与灵感','Lumi-阅读与灵感.txt','文本 (*.txt)')
        if name:
            try:
                rows = [r for r in self.store.rows() if r['kind'] in ('note','book','quote','reflection','idea')]
                Path(name).write_text('\n\n'.join(r['title']+'\n'+r.get('body','') for r in rows),encoding='utf-8')
            except OSError as exc:
                self.problem('导出失败',exc)

    def content_changed(self):
        self.task_choices()
        self.update_quote()
        self.c.content_changed()

    def update_quote(self,force=False):
        sentence,by = daily_sentence(self.store,force=force)
        self.quote.setText(f'文学日历 · {local_time(self.s):%m 月 %d 日}\n{sentence}\n{by}')

    def build_wardrobe(self):
        lay = self.page('wardrobe','装扮与彩蛋','各角色分别保存装扮。彩蛋预览随时可用。')
        self.wardrobe_role = combo([(r['display_name'],k) for k,r in CHARACTERS.items()])
        self.wardrobe_role.currentIndexChanged.connect(lambda:self.c.switch_role(self.wardrobe_role.currentData()))
        lay.addWidget(self.wardrobe_role)
        form = QFormLayout()
        self.hats = combo(HATS)
        form.addRow('帽饰',self.hats)
        self.scarves = combo([('原画围巾',''),('莓果色','berry'),('松针色','pine')])
        form.addRow('围巾配色',self.scarves)
        self.hide_cup = QCheckBox('收起杯子')
        form.addRow('Milo 的杯子',self.hide_cup)
        self.outfit_lock = QCheckBox('锁定手动装扮')
        form.addRow(self.outfit_lock)
        for w in (self.hats,self.scarves):
            w.currentIndexChanged.connect(self.preview_outfit)
        self.hide_cup.toggled.connect(self.preview_outfit)
        self.outfit_lock.toggled.connect(self.preview_outfit)
        lay.addLayout(form)
        buttons(lay,[('保存穿戴',self.save_outfit),('恢复该角色默认',self.reset_outfit)])
        self.eggs = QListWidget()
        self.eggs.itemDoubleClicked.connect(lambda _:self.preview_egg())
        for code,egg in EGGS.items():
            item = QListWidgetItem(CHARACTERS[egg['character_id']]['display_name']+'  ·  '+egg['title'])
            item.setToolTip(egg['description'])
            item.setData(Qt.ItemDataRole.UserRole,code)
            self.eggs.addItem(item)
        lay.addWidget(self.eggs,1)
        buttons(lay,[('预览选中彩蛋',self.preview_egg),('预览节日庆祝',self.c.celebrate)])

    def wardrobe_update(self):
        cid = self.c.behavior.character
        current = self.s['appearance'].get(cid,{})
        history = sum(e.get('phase')=='work' for e in self.store.rows('focus'))
        unlocked = len(self.s['days']) >= 3 or history >= 3
        index = self.hats.findData('growth_star')
        with QSignalBlocker(self.hats):
            if unlocked and index < 0:
                self.hats.addItem('陪伴星徽','growth_star')
            elif not unlocked and index >= 0:
                self.hats.removeItem(index)
        with QSignalBlocker(self.wardrobe_role),QSignalBlocker(self.hats),QSignalBlocker(self.outfit_lock),QSignalBlocker(self.scarves),QSignalBlocker(self.hide_cup):
            self.wardrobe_role.setCurrentIndex(self.wardrobe_role.findData(cid))
            self.hats.setCurrentIndex(max(0,self.hats.findData(current.get('hat',''))))
            self.outfit_lock.setChecked(current.get('lock',False))
            self.scarves.setCurrentIndex(max(0,self.scarves.findData(current.get('scarf',''))))
            self.scarves.setEnabled(cid in ('lumi','penguin'))
            self.hide_cup.setChecked(current.get('hide_cup',False))
            self.hide_cup.setEnabled(cid == 'otter')

    def preview_outfit(self):
        self.outfit_edited = True
        self.c.pet.preview_costume = dict(hat=self.hats.currentData(),lock=self.outfit_lock.isChecked(),
                                          scarf=self.scarves.currentData(),hide_cup=self.hide_cup.isChecked())
        self.c.pet.update()

    def save_outfit(self):
        self.preview_outfit()
        self.s['appearance'][self.c.behavior.character] = self.c.pet.preview_costume
        self.c.pet.preview_costume = None
        self.store.save()
        self.c.pet.update()

    def reset_outfit(self):
        self.s['appearance'].pop(self.c.behavior.character,None)
        self.c.pet.preview_costume = None
        self.store.save()
        self.wardrobe_update()
        self.c.pet.update()

    def preview_egg(self):
        item = self.eggs.currentItem()
        if item:
            self.c.preview_egg(item.data(Qt.ItemDataRole.UserRole))

    def build_media(self):
        lay = self.page('media','系统与音乐')
        self.system = label('正在采样本机数据…', 'card')
        lay.addWidget(self.system)
        self.media_status = label('音乐联动未启用', 'card')
        lay.addWidget(self.media_status)
        form = QFormLayout()
        self.check(form,'启用音乐联动',('music','enabled'))
        self.choose(form,'联动方式',('music','mode'),
                    [('跟随系统播放状态','playback_state'),('分析系统输出节奏','loopback_energy_rhythm')])
        self.check(form,'低电量提示',('monitoring','battery_alert_enabled'))
        lay.addLayout(form)
        lay.addWidget(label('回环分析仅处理系统播放输出的短时音量与起音，禁用、隐藏或退出时停止。'))
        lay.addStretch(1)

    def build_chat(self):
        lay = self.page('chat','AI 对话与聊天记录','和聊天小窗共用本机记录，重启后保留。发送内容、启用的会话上下文及你勾选的资料会传给配置的服务。')
        self.chat_status = label('未连接，请在设置配置 AI。','card')
        lay.addWidget(self.chat_status)
        self.transcript = QTextEdit(readOnly=True)
        lay.addWidget(self.transcript,1)
        self.chat_input = ConversationInput(placeholderText='输入消息… Enter 发送，Shift+Enter 换行')
        self.chat_input.submitted.connect(self.chat_send)
        self.chat_input.setMaximumHeight(100)
        lay.addWidget(self.chat_input)
        self.chat_weather = QCheckBox('附带当前天气摘要')
        self.chat_task = QCheckBox('附带今日待办标题')
        self.chat_note = QCheckBox('附带当前选中的便签正文')
        lay.addWidget(self.chat_weather)
        lay.addWidget(self.chat_task)
        lay.addWidget(self.chat_note)
        buttons(lay,[('发送',self.chat_send),('停止生成',self.chat.cancel),
                     ('清空聊天记录',self.clear_chat),('AI 服务设置',self.open_ai_settings)])
        buttons(lay,[('打开聊天小窗',lambda:self.c.open_chat()),('创建桌面文件',lambda:self.c.create_desktop_file_dialog())])
        buttons(lay,[('长期记忆',lambda:self.c.open_memory()),('快捷启动',lambda:self.c.open_shortcuts()),
                     ('处理文字',lambda:self.c.open_selection()),('语音设置',lambda:self.c.open_voice_settings())])

    def chat_send(self):
        text = self.chat_input.toPlainText().strip()
        if not text or self.chat.busy:
            return
        if len(text) > 12000:
            self.chat_status.setText('请输入 12000 字符以内的消息。')
            return
        context = []
        if self.chat_weather.isChecked():
            context.append(self.c.pet.weather_text or '当前暂无天气')
        if self.chat_task.isChecked():
            today = local_time(self.s).date().isoformat()
            context.extend(e['title'] for e in self.store.rows('task') if e.get('day') == today)
        if self.chat_note.isChecked():
            item = self.entries['note'].selected()
            if item:
                context.append(item.get('body',''))
        accepted = self.c.send_chat(text,context='\n'.join(context)[:5000])
        if accepted:
            self.chat_input.clear()

    def chat_update(self):
        text = transcript_text(self.chat,self.c.behavior.character)
        if text != self.chat_rows_text:
            scroll = self.transcript.verticalScrollBar()
            follow = self.chat_rows_text is None or scroll.value() >= scroll.maximum()-5
            old = scroll.value()
            self.chat_rows_text = text
            self.transcript.setPlainText(text)
            scroll.setValue(scroll.maximum() if follow else old)

    def clear_chat(self):
        if QMessageBox.question(self,'清空聊天记录','删除本机保存的全部聊天记录？此操作会同时清空聊天小窗。',
                                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.chat.clear()

    def open_ai_settings(self):
        self.c.open_center('settings')
        self.settings_tabs.setCurrentIndex(3)

    def build_settings(self):
        lay = self.page('settings','设置','更改会保存到当前用户的数据目录。',scroll=True)
        self.settings_tabs = tabs = QTabWidget()
        lay.addWidget(tabs)
        def form_tab(name):
            panel = QWidget()
            form = QFormLayout(panel)
            form.setVerticalSpacing(8)
            tabs.addTab(panel,name)
            return form
        display = form_tab('显示')
        quick_menu = QPushButton('编辑桌宠周围的六个快捷按钮')
        quick_menu.clicked.connect(lambda:self.c.open_quick_menu_settings())
        display.addRow('悬停快捷菜单',quick_menu)
        self.choose(display,'显示方式',('window','mode'),[('始终置顶','always_on_top'),('普通悬浮','floating'),('仅桌面前台显示','desktop')])
        self.spin(display,'角色高度（逻辑像素）',('character','visible_height_dip'),80,300)
        self.choose(display,'活动区域',('activity',),[('固定位置','fixed'),('附近活动','nearby'),
                    ('当前显示器','screen'),('矩形范围','range'),('沿任务栏边缘','edge')])
        self.spin(display,'附近活动半径',('behavior','wander_radius_dip'),30,1400)
        b = QPushButton('设置矩形范围')
        b.clicked.connect(self.set_rectangle)
        display.addRow('矩形活动范围',b)
        for title,path in [('全屏时自动隐藏',('window','fullscreen_auto_hide')),
                           ('普通最大化也隐藏',('window','maximize_auto_hide')),
                           ('鼠标穿透',('window','click_through')),
                           ('启用自主散步',('behavior','automatic_walk')),
                           ('暂停动画',('paused',)),('减少动态',('behavior','reduce_motion')),
                           ('开机登录启动',('startup','autostart')),('显示角色气泡',('bubble',))]:
            self.check(display,title,path)
        self.text_setting(display,'全屏例外 EXE（以逗号分隔）',('maximized_exclusions',),join=',')
        self.hotkey = QKeySequenceEdit()
        self.hotkey.setKeySequence(QKeySequence(self.s['hotkey']))
        self.hotkey.setMaximumSequenceLength(1)
        self.hotkey.editingFinished.connect(self.update_hotkey)
        display.addRow('找回快捷键',self.hotkey)
        display.addRow(label('仅桌面模式在桌面前台时显示。全屏判断针对角色所在显示器。'))
        b = QPushButton('恢复默认大小与位置')
        b.clicked.connect(self.c.reset_position)
        display.addRow(b)

        behavior = form_tab('天气与装扮')
        self.choose(behavior,'温度单位',('weather','temperature_unit'),[('摄氏度','celsius'),('华氏度','fahrenheit')])
        self.spin(behavior,'天气刷新间隔（分钟）',('weather','refresh_seconds'),5,120,scale=60)
        for key,title,lo,hi in [('cold','寒冷体感阈值（°C）',-30,15),('hot','炎热体感阈值（°C）',20,55),
                               ('wind','风速阈值（m/s）',2,35),('gust','阵风阈值（m/s）',3,60)]:
            self.spin(behavior,title,('weather_thresholds',key),lo,hi, fallback={'cold':5,'hot':30,'wind':8,'gust':12}[key])
        for title,path in [('显示桌面天气',('weather_capsule',)),('自动天气道具',('behavior','weather_accessories_enabled')),
                           ('降雨提醒',('weather','rain_reminder_enabled')),('自然彩蛋',('behavior','easter_eggs_enabled')),
                           ('日期临近换装',('celebrations',))]:
            self.check(behavior,title,path)
        self.spin(behavior,'降雨概率阈值（%）',('weather','rain_probability'),10,100)
        self.spin(behavior,'降雨提醒展望（小时）',('weather','rain_hours'),1,12)
        self.choose(behavior,'季节主题',('theme',),[('随月份','auto'),('关闭','off'),('春','spring'),
            ('夏','summer'),('秋','autumn'),('冬','winter'),('节日','party')])
        self.choose(behavior,'季节按地区',('hemisphere',),
                    [('跟随天气城市（未选城市按北半球）','auto'),('北半球','north'),('南半球','south')])
        self.spin(behavior,'空闲后入睡（分钟）',('behavior','idle_sleep_after_seconds'),1,240,scale=60)
        self.text_setting(behavior,'作息 IANA 时区（可留空）',('schedule_zone',),is_zone=True)

        reminders = form_tab('提醒')
        self.check(reminders,'安静模式',('quiet',))
        self.check(reminders,'启用勿扰时段',('reminders','dnd_enabled'))
        self.edit_time(reminders,'勿扰开始',('reminders','dnd_schedule','start'))
        self.edit_time(reminders,'勿扰结束',('reminders','dnd_schedule','end'))
        self.edit_time(reminders,'生活提醒开始',('reminders','active_start'))
        self.edit_time(reminders,'生活提醒结束',('reminders','active_end'))
        self.choose(reminders,'隐藏或勿扰时的计时和日程',('notification_mode',),
                    [('保留已开启的系统通知','retain'),('恢复可见后提醒一次','defer')])
        self.check(reminders,'提醒声音',('behavior','sound_enabled'))
        self.spin(reminders,'音量（%）',('sound_volume',),0,100)
        for key,title in [('hydration','喝水提醒'),('movement','久坐提醒'),('eye_rest','护眼提醒')]:
            self.check(reminders,title,('reminders',key+'_enabled'))
            self.spin(reminders,title+'间隔（分钟）',('reminders',key+'_interval_minutes'),1,240)
        pause = QPushButton('所有生活提醒稍后 15 分钟')
        pause.clicked.connect(self.c.snooze)
        reminders.addRow(pause)
        self.reminder_status = label('暂无待处理提醒。')
        reminders.addRow(self.reminder_status)

        ai = form_tab('AI 与数据')
        self.profiles_widget = ProfilesWidget(self.c)
        ai.addRow(self.profiles_widget)
        self.check(ai,'允许桌宠主动问候',('companion','enabled'))
        self.choose(ai,'主动问候频率',('companion','frequency'),
                    [('适度 · 45–90 分钟','moderate'),('安静 · 2–3 小时','quiet'),('活跃 · 15–30 分钟','lively')])
        ai.addRow(label('主动问候使用角色本地台词；专注、全屏和安静时段暂停，不会自动调用 AI。'))
        guide = QLabel('准备服务商的 API 地址、模型 ID 和 API Key。'
                       '<a href="https://github.com/docsun2007/LumiFriends#ai-设置教程">查看填写教程</a>')
        guide.setWordWrap(True)
        guide.setOpenExternalLinks(True)
        ai.addRow(guide)
        self.check(ai,'启用 AI',('ai','enabled'))
        self.choose(ai,'服务类型',('ai','provider'),[('远程兼容服务','compatible'),('本机兼容服务','local')])
        url = self.text_setting(ai,'兼容服务地址',('ai','base_url',))
        url.setPlaceholderText('API 基础地址或完整的 /chat/completions 地址')
        model = self.text_setting(ai,'模型 ID',('ai','model'))
        model.setPlaceholderText('复制服务商模型列表中的准确 ID')
        self.check(ai,'流式回复',('ai','stream'))
        self.check(ai,'角色语气',('ai','persona'))
        self.check(ai,'发送当前会话上下文',('ai','include_current_conversation'))
        ai.addRow(label('默认只发送每次输入和当前会话中最多 20 条消息。可逐次勾选附带资料。'))
        self.secret = QLineEdit(echoMode=QLineEdit.EchoMode.Password,placeholderText='填写新密钥')
        ai.addRow('新密钥',self.secret)
        self.persist_secret = QCheckBox('使用 Windows 当前用户加密保存')
        self.persist_secret.setChecked(self.c.windows)
        self.persist_secret.setEnabled(self.c.windows)
        ai.addRow(self.persist_secret)
        operations = QHBoxLayout()
        for title,fn in [('保存密钥',self.save_key),('删除密钥',self.delete_key),('测试连接',self.test_ai)]:
            b = QPushButton(title)
            b.clicked.connect(fn)
            operations.addWidget(b)
        ai.addRow(operations)
        self.settings_ai_status = label('未连接')
        self.chat.status_changed.connect(self.settings_ai_status.setText)
        ai.addRow(self.settings_ai_status)
        for title,callback in [('长期记忆',self.c.open_memory),('快捷启动',self.c.open_shortcuts),
                               ('编辑环绕快捷按钮',self.c.open_quick_menu_settings),
                               ('处理选中文字 · Ctrl+Alt+T',self.c.open_selection),
                               ('语音服务设置',self.c.open_voice_settings)]:
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False,fn=callback:fn())
            ai.addRow(button)
        operations = QHBoxLayout()
        for title,fn in [('导出备份',self.export_data),('导入备份',self.import_data),
                         ('诊断日志',self.export_log),('清除成长记录',self.clear_growth)]:
            b = QPushButton(title)
            b.clicked.connect(fn)
            operations.addWidget(b)
        ai.addRow(operations)
        clear = QPushButton('清除本地用户内容')
        clear.clicked.connect(self.clear_content)
        ai.addRow(clear)

        about = form_tab('关于')
        about.addRow(label(f'Lumi & Friends {__version__} · Windows x64'))
        sources = QLabel('<a href="https://open-meteo.com/">天气数据：Open‑Meteo</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> · <a href="https://open-meteo.com/en/terms">服务条款</a>')
        sources.setOpenExternalLinks(True)
        about.addRow(sources)
        about.addRow(label(f'本地数据目录\n{self.store.directory}'))
        about.addRow(label('默认关闭音乐分析、AI、提醒声音和开机启动。角色与道具来自本项目原始交接素材。'))
        lay.addStretch(1)

    def value(self,path,fallback=None):
        cursor = self.s
        for key in path:
            if key not in cursor:
                return fallback
            cursor = cursor[key]
        return cursor

    def assign(self,path,value):
        target = self.s
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        self.store.save()
        self.c.settings_changed(path)

    def check(self,form,title,path):
        w = QCheckBox(title)
        w.setChecked(bool(self.value(path)))
        self.setting_widgets.append((w,path,1,None))
        w.toggled.connect(lambda value:self.assign(path,value))
        form.addRow(w)
        return w

    def spin(self,form,title,path,lo,hi,scale=1,fallback=0):
        w = QSpinBox()
        w.setRange(lo,hi)
        w.setValue(self.value(path,fallback)//scale)
        w.valueChanged.connect(lambda value:self.assign(path,value*scale))
        self.setting_widgets.append((w,path,scale,fallback))
        form.addRow(title,w)
        return w

    def choose(self,form,title,path,choices):
        w = combo(choices,self.value(path))
        w.currentIndexChanged.connect(lambda:self.assign(path,w.currentData()))
        form.addRow(title,w)
        self.setting_widgets.append((w,path,1,None))
        return w

    def text_setting(self,form,title,path,is_zone=False,join=None):
        raw = self.value(path) or ''
        w = QLineEdit(join.join(raw) if join else raw)
        def save():
            value = w.text().strip()
            if is_zone and value:
                try:
                    ZoneInfo(value)
                except (ValueError,KeyError):
                    self.problem('时区无效','请使用有效的 IANA 时区。')
                    w.setText(self.value(path))
                    return
            self.assign(path,[i.strip().lower() for i in value.split(join) if i.strip()] if join else value)
        w.editingFinished.connect(save)
        form.addRow(title,w)
        self.setting_widgets.append((w,path,1,join))
        return w

    def edit_time(self,form,title,path):
        from PySide6.QtCore import QTime
        w = QTimeEdit()
        w.setDisplayFormat('HH:mm')
        w.setTime(QTime.fromString(self.value(path,'08:00'),'HH:mm'))
        w.timeChanged.connect(lambda value:self.assign(path,value.toString('HH:mm')))
        self.setting_widgets.append((w,path,1,'08:00'))
        form.addRow(title,w)

    def refresh_settings(self):
        from PySide6.QtCore import QTime
        for w,path,scale,fallback in self.setting_widgets:
            with QSignalBlocker(w):
                value = self.value(path,fallback)
                if isinstance(w,QCheckBox):
                    w.setChecked(bool(value))
                elif isinstance(w,QSpinBox):
                    w.setValue((value or 0)//scale)
                elif isinstance(w,QComboBox):
                    at = w.findData(value)
                    if at >= 0:
                        w.setCurrentIndex(at)
                elif isinstance(w,QTimeEdit):
                    w.setTime(QTime.fromString(value or fallback,'HH:mm'))
                elif isinstance(w,QLineEdit):
                    w.setText(fallback.join(value) if fallback else value or '')
        with QSignalBlocker(self.hotkey):
            self.hotkey.setKeySequence(QKeySequence(self.s['hotkey']))

    def update_hotkey(self):
        value = self.hotkey.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        if value != self.s['hotkey']:
            if self.c.change_hotkey(value):
                self.assign(('hotkey',),value)
            else:
                self.problem('快捷键不可用','请选择 Ctrl、Alt 或 Win 与字母或数字的组合，并检查是否已被占用。')
                self.refresh_settings()

    def set_rectangle(self):
        from .pet import work_area
        area = work_area(self.c.pet.geometry().center())
        initial = ','.join(str(x) for x in (self.s.get('activity_rect') or [0,0,area.width(),area.height()]))
        out,ok = QInputDialog.getText(self,'矩形活动范围','输入相对当前屏幕工作区的 x,y,宽,高',text=initial)
        if not ok:
            return
        try:
            x,y,w,h = (int(token) for token in out.split(','))
            if min(x,y) < 0 or w < self.c.pet.width() or h < self.c.pet.height() or x+w > area.width() or y+h > area.height():
                raise ValueError
        except ValueError:
            self.problem('矩形无效','范围必须在当前工作区内，并可容纳桌宠。')
            return
        self.assign(('activity_rect',),[x,y,w,h])
        self.assign(('activity',),'range')
        self.refresh_settings()

    def save_key(self):
        value = self.secret.text().strip()
        if not value:
            self.settings_ai_status.setText('请填写新密钥。')
            return
        try:
            self.c.chat.credential.set(value,self.persist_secret.isChecked())
        except OSError as exc:
            self.problem('密钥无法保存',exc)
            return
        self.secret.clear()
        self.settings_ai_status.setText('密钥已保存' if self.persist_secret.isChecked() else '密钥仅用于当前进程')

    def delete_key(self):
        try:
            self.c.chat.credential.delete()
            self.settings_ai_status.setText('密钥已删除')
        except OSError as exc:
            self.problem('密钥删除失败',exc)

    def test_ai(self):
        if self.secret.text().strip():
            self.settings_ai_status.setText('新密钥尚未保存，请先点击“保存密钥”，再测试连接。')
            return
        self.chat.request('',self.c.behavior.character,test=True)

    def problem(self,title,error):
        QMessageBox.warning(self,title,str(error))

    def export_data(self):
        name,_ = QFileDialog.getSaveFileName(self,'导出本地备份','LumiFriends-备份.json','JSON (*.json)')
        if name:
            try:
                self.c.profiles.save_active()
                self.store.export(Path(name))
            except (OSError,ValueError) as exc:
                self.problem('备份导出失败',exc)
            else:
                QMessageBox.information(self,'备份已导出','备份包含本地内容与可迁移设置。')

    def import_data(self):
        name,_ = QFileDialog.getOpenFileName(self,'打开本地备份','','JSON (*.json)')
        if not name:
            return
        try:
            settings,entries = self.store.read_backup(Path(name))
            existing = {e['id'] for e in self.store.rows()}
            added = sum(e['id'] not in existing for e in entries)
            box = QMessageBox(self)
            box.setWindowTitle('预览导入')
            box.setText(f'待导入 {added} 条新内容。保留已有条目及本机凭据。')
            option = QCheckBox('同时恢复备份中的应用设置')
            box.setCheckBox(option)
            box.setStandardButtons(QMessageBox.StandardButton.Ok|QMessageBox.StandardButton.Cancel)
            if box.exec() != QMessageBox.StandardButton.Ok:
                return
            self.store.import_backup(settings,entries,option.isChecked())
            self.refresh_settings()
            for page in self.entries.values():
                page.reload()
            self.content_changed()
            self.c.reload_settings()
            self.weather_update()
        except (OSError,ValueError,TypeError,KeyError) as exc:
            self.problem('无法导入备份',exc)

    def export_log(self):
        name,_ = QFileDialog.getSaveFileName(self,'导出脱敏诊断日志','LumiFriends-诊断.log','日志 (*.log)')
        if name:
            try:
                shutil.copyfile(self.store.directory/'diagnostics.log',name)
            except OSError as exc:
                self.problem('无法导出日志',exc)

    def clear_content(self):
        text = '这会删除本机的待办、日程、便签、书架、摘录、感悟、灵感、聊天记录、长期记忆、快捷启动和快捷菜单中的注意事项。可先导出备份。'
        if QMessageBox.question(self,'清除本地用户内容',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        for note in tuple(self.c.notes.values()):
            note.close()
        for dialog in tuple(self.c.tool_dialogs.values()):
            dialog.close()
        self.c.quick_menu.close_notes()
        if self.c.action_dialog:
            self.c.action_dialog.reject()
        if self.c.file_dialog:
            self.c.file_dialog.reject()
        self.chat.clear()
        self.c.deferred.clear()
        self.s['deferred_notifications'] = {}
        self.c.reminder_text = ''
        self.c.pet.bubble_text = ''
        self.c.pet.update()
        with self.store.db:
            self.store.db.execute("DELETE FROM entry WHERE kind <> 'focus'")
        for slot in self.s.get('quick_menu',{}).get('slots',[]):
            if slot.get('action') == 'note':
                slot.update(target='',body='')
        self.store.save()
        self.c.memory.changed.emit()
        for page in self.entries.values():
            page.reload()
        self.content_changed()

    def clear_growth(self):
        if QMessageBox.question(self,'清空成长记录','清空陪伴日期、专注历史和彩蛋发现？') == QMessageBox.StandardButton.Yes:
            self.c.reset_growth()

    def build_debug(self):
        lay = self.page('debug','开发验证','模拟天气仅用于测试。切换离开本页会回到真实天气。')
        cases = config('weather_test_fixtures')['cases']
        self.fixtures = combo([(c['id'],c) for c in cases])
        lay.addWidget(self.fixtures)
        self.preview_label = label('真实天气模式','card')
        lay.addWidget(self.preview_label)
        buttons(lay,[('应用天气夹具',self.apply_fixture),('恢复真实天气',self.clear_fixture)])
        eggs = combo([(f"{v['title']} · {k}",k) for k,v in EGGS.items()])
        lay.addWidget(eggs)
        buttons(lay,[('精确触发彩蛋',lambda:self.c.preview_egg(eggs.currentData())),
                     ('立即预览天气动作',self.c.preview_weather)])
        lay.addStretch(1)

    def apply_fixture(self):
        import time
        case = self.fixtures.currentData()
        src = case['snapshot']
        c = {'time':int(time.time()),'weather_code':src.get('weather_code'),'is_day':src.get('is_day'),
             'apparent_temperature':src.get('apparent_temperature_c'),'temperature_2m':src.get('temperature_c'),
             'wind_speed_10m':src.get('wind_m_s'),'wind_gusts_10m':src.get('gust_m_s')}
        self.weather.set_preview(dict(current=c,current_units={'wind_speed_10m':'m/s'}))
        self.preview_label.setText('开发模拟 · '+case['id'])
        self.c.preview_weather()

    def clear_fixture(self):
        self.weather.set_preview()
        self.preview_label.setText('真实天气模式')

    def tick(self,refresh=False):
        if not self.isVisible() and not refresh:
            return
        key = next((key for key,widget in self.pages.items() if widget == self.stack.currentWidget()),'home')
        if key == 'home' or refresh:
            cid = self.c.behavior.character
            self.home_role.setText(CHARACTERS[cid]['display_name'])
            with QSignalBlocker(self.role_select):
                self.role_select.setCurrentIndex(self.role_select.findData(cid))
            if getattr(self,'art_id',None) != cid:
                art = QPixmap(str(BUNDLE/CHARACTERS[cid]['poses']['idle']['file']))
                self.home_art.setPixmap(art.scaled(244,244,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
                self.art_id = cid
            self.home_state.setText(self.c.pet_status())
            self.home_button.setText('隐藏桌宠' if not self.c.manual_hidden else '显示桌宠')
            history = [e for e in self.store.rows('focus') if e.get('phase') == 'work']
            days = len(self.s['days'])
            seconds = sum(e.get('total',0) for e in history)
            reward = '已解锁小庆祝动作及成长帽饰' if days >= 3 or len(history) >= 3 else '陪伴满 3 天或完成 3 次专注解锁小庆祝动作及成长帽饰'
            self.growth.setText(f'陪伴 {days} 天 · 专注 {len(history)} 次／{seconds//60:.0f} 分钟 · 发现彩蛋 {len(self.s["discoveries"])} 项\n{reward}')
            self.bonus.setEnabled(days >= 3 or len(history) >= 3)
            today = local_time(self.s).date().isoformat()
            count = sum(1 for e in self.store.rows('task') if e.get('day') == today and not e.get('done'))
            self.today.setText(f'今日还有 {count} 项待办。'+('  '+self.c.pet.weather_text if self.c.pet.weather_text else ''))
        if key == 'focus' or refresh:
            seconds = int(self.focus.remaining()+.999)
            self.focus_clock.setText(f'{seconds//60:02d}:{seconds%60:02d}')
            status = '进行中' if self.focus.running else '已暂停' if self.focus.active else '就绪'
            self.focus_label.setText(f'{LANG[self.focus.phase]} · {status}')
            if refresh:
                self.task_choices()
                self.focus_history.clear()
                self.focus_history.addItems([f"{datetime.fromtimestamp(e['updated']):%m-%d %H:%M} · "
                    f"{LANG[e['phase']]} · {e.get('total',0)//60:.0f} 分钟" for e in self.store.rows('focus')[:30]])
        if key == 'weather':
            self.update_clocks()
        if key == 'notebook' and refresh:
            self.update_quote()
        if key == 'media':
            self.system.setText(self.c.system_text)
            media = self.c.media
            self.media_status.setText(media.status + (' · '+media.title if media.title else ''))
        if key == 'settings':
            self.reminder_status.setText(self.c.reminder_text)
