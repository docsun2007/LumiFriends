"""Editable local tasks, countdowns, notes and reading collections."""
import base64
from datetime import date, datetime
import hashlib
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PySide6.QtCore import QBuffer, QDate, QIODevice, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QSpinBox, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from .data import event_label, event_occurrence, local_time, validate_wall_clock

FIELDS = {
    'task': [('title','任务','line'),('day','日期','date'),('body','备注','text')],
    'event': [('title','名称','line'),('day','日期','date'),('hour','时刻（留空表示全天）','line'),
              ('zone','IANA 事件时区','line'),('annual','每年重复','check'),
              ('lead','提前提醒（分钟）','spin'),('notify','到时提醒','check'),
              ('symbol','主题','event_type'),('dress','临近时换装','check'),('body','备注','text')],
    'note': [('title','标题','line'),('body','正文','text'),('pinned','桌面窗口置顶','check')],
    'book': [('title','书名','line'),('author','作者','line'),('reading','阅读状态','reading'),
             ('score','评分（0 为未评分）','spin'),('body','感想','text'),('cover','本地封面','cover')],
    'quote': [('title','出处／书名','line'),('author','作者','line'),('page','页码或链接','line'),
              ('book','关联书目','book'),('body','摘录正文','text'),('memo','备注','line')],
    'reflection': [('title','标题','line'),('day','日期','date'),('book','关联书目','book'),
                   ('body','感悟正文','text')],
    'idea': [('title','标题','line'),('day','日期','date'),('body','正文','text')],
}


def buttons(layout, actions):
    bar = QHBoxLayout()
    for label, fn in actions:
        button = QPushButton(label)
        button.clicked.connect(fn)
        bar.addWidget(button)
    bar.addStretch(1)
    layout.addLayout(bar)
    return bar


class EntryEditor(QDialog):
    def __init__(self, kind, entry, store, parent):
        super().__init__(parent)
        self.entry, self.kind, self.store = entry or {}, kind, store
        self.cover = self.entry.get('cover','')
        self.widgets = {}
        self.setWindowTitle('编辑条目' if entry else '新增条目')
        self.resize(480, 360)
        form = QFormLayout(self)
        for key, label, typ in FIELDS[kind]:
            default = local_time(store.settings).date().isoformat() if typ == 'date' else ''
            if key == 'zone':
                default = store.settings['schedule_zone'] or store.settings.get('system_zone', 'Asia/Shanghai')
            if key in ('notify','dress'):
                default = True
            value = self.entry.get(key,default)
            w = self.field(key,typ,value)
            self.widgets[key] = (typ,w)
            form.addRow(label,w)
        if kind == 'event':
            tip = QLabel('精确时刻使用 HH:mm。闰日纪念在非闰年按 2 月 28 日。')
            tip.setWordWrap(True)
            form.addRow(tip)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Ok).setText('保存')
        box.button(QDialogButtonBox.StandardButton.Cancel).setText('取消')
        box.accepted.connect(self.save)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def field(self, key, typ, value):
        if typ == 'text':
            widget = QTextEdit()
            widget.setAcceptRichText(False)
            widget.setPlainText(str(value))
        elif typ == 'date':
            widget = QDateEdit(QDate.fromString(value, Qt.DateFormat.ISODate))
            widget.setCalendarPopup(True)
            widget.setDisplayFormat('yyyy-MM-dd')
        elif typ == 'check':
            widget = QCheckBox()
            widget.setChecked(bool(value))
        elif typ == 'spin':
            widget = QSpinBox()
            widget.setRange(0, 5 if key == 'score' else 10080)
            widget.setValue(int(value or 0))
        elif typ in ('event_type','reading','book'):
            widget = QComboBox()
            if typ == 'event_type':
                for label, code in [('重要日期','event'),('生日','birthday'),('周年','anniversary'),('旅行','travel'),('节日','holiday')]:
                    widget.addItem(label,code)
            elif typ == 'reading':
                for status in ('想读','在读','已读'):
                    widget.addItem(status,status)
            else:
                widget.addItem('无关联','')
                for entry in self.store.rows('book'):
                    widget.addItem(entry['title'],entry['id'])
            index = widget.findData(value)
            if index >= 0:
                widget.setCurrentIndex(index)
        elif typ == 'cover':
            widget = QPushButton('更换或移除封面' if value else '选择图片')
            widget.clicked.connect(self.choose_cover)
        else:
            widget = QLineEdit(str(value))
            widget.setMaxLength(1000)
        return widget

    def choose_cover(self):
        name, _ = QFileDialog.getOpenFileName(self,'选择本地封面（取消可移除）','','图片 (*.png *.jpg *.jpeg *.webp)')
        if name:
            if Path(name).stat().st_size > 20_000_000:
                QMessageBox.warning(self,'图片过大','请选择 20 MB 以内的图片。')
                return
            image = QImage(name)
            if image.isNull():
                QMessageBox.warning(self,'无法读取图片','请选择有效的封面图。')
                return
            image = image.scaled(240,320,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer,'PNG')
            self.cover = base64.b64encode(bytes(buffer.data())).decode()
        elif self.cover and QMessageBox.question(self,'移除封面','移除当前封面？') == QMessageBox.StandardButton.Yes:
            self.cover = ''
        self.widgets['cover'][1].setText('更换或移除封面' if self.cover else '选择图片')

    def save(self):
        out = {key:value for key,value in self.entry.items() if key not in ('id','kind','updated')}
        for key,(typ,w) in self.widgets.items():
            if typ == 'text':
                out[key] = w.toPlainText().strip()
            elif typ == 'date':
                out[key] = w.date().toString(Qt.DateFormat.ISODate)
            elif typ == 'check':
                out[key] = w.isChecked()
            elif typ == 'spin':
                out[key] = w.value()
            elif typ == 'cover':
                out[key] = self.cover
            elif typ in ('event_type','reading','book'):
                out[key] = w.currentData()
            else:
                out[key] = w.text().strip()
        if not out['title'] and self.kind == 'quote':
            out['title'] = '出处未填写'
        if not out['title'] and self.kind in ('note','idea','reflection'):
            out['title'] = (out['body'].splitlines() or [''])[0][:50]
        if not out['title'] or (self.kind == 'quote' and not out['body']):
            QMessageBox.information(self,'请补充内容','填写标题或正文后再保存。')
            return
        if self.kind == 'event':
            try:
                zone = ZoneInfo(out['zone'])
                if out['hour']:
                    out['hour'] = datetime.strptime(out['hour'],'%H:%M').strftime('%H:%M')
                    validate_wall_clock(datetime.fromisoformat(out['day']+'T'+out['hour']).replace(tzinfo=zone))
            except (ValueError, ZoneInfoNotFoundError) as error:
                QMessageBox.warning(self,'日期设置无效','请填写有效的 IANA 时区与 HH:mm 时刻。\n'+str(error))
                return
        self.store.put(self.kind,out,self.entry.get('id'))
        self.accept()


class EntryList(QWidget):
    changed = Signal()
    note_requested = Signal(object)

    def __init__(self, store, kind, parent=None):
        super().__init__(parent)
        self.store, self.kind = store, kind
        main = QVBoxLayout(self)
        self.search = QLineEdit(placeholderText='搜索标题或内容')
        self.search.textChanged.connect(self.reload)
        main.addWidget(self.search)
        self.only_today = QCheckBox('仅显示今天的任务')
        self.only_today.setChecked(True)
        self.only_today.toggled.connect(self.reload)
        if kind == 'task':
            main.addWidget(self.only_today)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.edit())
        self.list.currentItemChanged.connect(lambda *_: self.show_details())
        main.addWidget(self.list,2)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        main.addWidget(self.summary)
        self.cover = QLabel()
        self.cover.hide()
        main.addWidget(self.cover)
        self.detail = QTextEdit(readOnly=True)
        self.detail.setMinimumHeight(92)
        main.addWidget(self.detail,1)
        options = [('新增',self.add),('编辑',self.edit),('删除',self.remove)]
        if kind == 'task':
            options.append(('完成／撤销',self.toggle))
        if kind == 'note':
            options.append(('打开桌面便签',self.open_note))
        buttons(main,options)
        self.reload()

    def selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def reload(self, *_):
        item = self.selected()
        selected = item['id'] if item else None
        search = self.search.text().strip().casefold()
        today = local_time(self.store.settings).date().isoformat()
        now = local_time(self.store.settings)
        entries = self.store.rows(self.kind)
        if self.kind == 'task':
            entries.sort(key=lambda e:(e.get('done',False),e.get('day',today),e['title']))
            if self.only_today.isChecked():
                entries = [e for e in entries if e.get('day',today) == today]
        if self.kind == 'event':
            entries.sort(key=lambda e: (event_occurrence(e,now).timestamp()<now.timestamp()-86400,
                                        event_occurrence(e,now).timestamp()))
        self.list.clear()
        for e in entries:
            hay = ' '.join(str(e.get(key,'')) for key in ('title','body','author','memo','page')).casefold()
            if search and search not in hay:
                continue
            title = e['title']
            if self.kind == 'task':
                title = ('✓  ' if e.get('done') else '○  ') + title + '  ·  ' + e.get('day',today)
            if self.kind == 'event':
                title += '  ·  ' + event_label(e,now)
            if self.kind == 'book':
                title += '  ·  ' + e.get('reading','')
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole,e)
            self.list.addItem(item)
            if selected == e['id']:
                self.list.setCurrentItem(item)
        if not self.list.currentItem() and self.list.count():
            self.list.setCurrentRow(0)
        self.show_details()

    def show_details(self):
        e = self.selected()
        self.cover.hide()
        if not e:
            self.summary.setText('暂无条目' if not self.search.text() else '没有匹配条目')
            self.detail.clear()
            return
        meta = [(e.get('author','')),e.get('page',''),e.get('memo','')]
        if self.kind == 'quote':
            meta = [e.get('author') or '作者未填写',
                    e.get('title') or '出处未填写',e.get('page',''),e.get('memo','')]
        if self.kind == 'event':
            now = local_time(self.store.settings)
            when = event_occurrence(e,now)
            meta = [when.strftime('%Y-%m-%d %H:%M' if e.get('hour') else '%Y-%m-%d'),
                    e['zone'], '每年重复' if e.get('annual') else '一次性',
                    f"提前 {e.get('lead',0)} 分钟" if e.get('notify') else '提醒关闭']
        elif self.kind == 'task':
            history = sum(item.get('total',0) for item in self.store.rows('focus') if item.get('task') == e['id'])
            meta = [f'已记录专注 {history//60:.0f} 分钟', '已完成' if e.get('done') else '待完成']
        elif self.kind == 'book':
            meta.append(f"评分 {e['score']}/5" if e.get('score') else '未评分')
            linked = [x['title'] for kind in ('quote','reflection') for x in self.store.rows(kind)
                      if x.get('book') == e['id']]
            if linked:
                meta.append('关联条目 '+ '、'.join(linked[:6]))
            if e.get('cover'):
                try:
                    pix = QPixmap()
                    pix.loadFromData(base64.b64decode(e['cover']))
                    self.cover.setPixmap(pix.scaledToHeight(105,Qt.TransformationMode.SmoothTransformation))
                    self.cover.show()
                except (ValueError,TypeError):
                    pass
        self.summary.setText(' · '.join(str(x) for x in meta if x))
        self.detail.setPlainText(e.get('body',''))

    def changed_locally(self):
        self.reload()
        self.changed.emit()

    def add(self):
        if EntryEditor(self.kind,None,self.store,self).exec():
            self.changed_locally()

    def edit(self):
        item = self.selected()
        if item and EntryEditor(self.kind,item,self.store,self).exec():
            self.changed_locally()

    def remove(self):
        item = self.selected()
        if item and QMessageBox.question(self,'删除条目','删除选中的条目？') == QMessageBox.StandardButton.Yes:
            self.store.delete(item['id'])
            self.changed_locally()

    def toggle(self):
        item = self.selected()
        if item:
            item['done'] = not item.get('done')
            self.store.put(self.kind,item,item['id'])
            self.changed_locally()

    def open_note(self):
        if self.selected():
            self.note_requested.emit(self.selected())


class Note(QWidget):
    updated = Signal()
    closing = Signal(str)

    def __init__(self, entry, store):
        super().__init__(None,Qt.WindowType.Window)
        self.id, self.store = entry['id'], store
        self.entry = dict(entry)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Lumi & Friends · 便签')
        self.resize(340,290)
        layout = QVBoxLayout(self)
        self.title = QLineEdit(entry['title'])
        layout.addWidget(self.title)
        self.body = QTextEdit(plainText=entry.get('body',''), acceptRichText=False)
        layout.addWidget(self.body)
        self.pin = QCheckBox('窗口置顶', checked=entry.get('pinned',False))
        layout.addWidget(self.pin)
        self.status = QLabel('已保存')
        layout.addWidget(self.status)
        self.timer = QTimer(self,singleShot=True,interval=450)
        self.timer.timeout.connect(self.save)
        self.title.textChanged.connect(self.schedule)
        self.body.textChanged.connect(self.schedule)
        self.pin.toggled.connect(self.repin)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.pin.isChecked())

    def repin(self, enabled):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,enabled)
        self.show()
        self.schedule()

    def schedule(self,*_):
        self.status.setText('正在保存…')
        self.timer.start()

    def save(self):
        if any(row['id'] == self.id for row in self.store.rows('note')):
            self.entry.update(title=self.title.text().strip() or '桌面便签',
                              body=self.body.toPlainText(),pinned=self.pin.isChecked())
            self.store.put('note',self.entry,self.id)
            self.status.setText('已保存')
            self.updated.emit()

    def closeEvent(self,event):
        if self.timer.isActive():
            self.timer.stop()
            self.save()
        self.closing.emit(self.id)
        super().closeEvent(event)


def daily_sentence(store, force=False):
    today = local_time(store.settings).date().isoformat()
    rows = sorted(store.rows('quote'),key=lambda e:e['id'])
    if rows:
        cache = store.settings.get('daily_quote',{})
        chosen = next((x for x in rows if cache.get('date') == today and x['id'] == cache.get('id')),None)
        if force and chosen and len(rows) > 1:
            chosen = rows[(rows.index(chosen)+1) % len(rows)]
            store.settings['daily_quote'] = dict(date=today,id=chosen['id'])
            store.save()
        elif not chosen:
            offset = int.from_bytes(hashlib.sha256(today.encode()).digest()[:4],'big') % len(rows)
            chosen = rows[offset]
            store.settings['daily_quote'] = dict(date=today,id=chosen['id'])
            store.save()
        description = ' · '.join((chosen.get('author') or '作者未填写',
                                  chosen.get('title') or '出处未填写'))
        return chosen['body'], description
    return '把今天写成一页，留一行给还没发生的事。','Lumi & Friends 原创示例'
