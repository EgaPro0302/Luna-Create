"""Controls hosted by the existing Tasks and Access dialogs."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,
                               QPushButton,QListWidget,QPlainTextEdit,QMessageBox)
from .access import CATEGORIES,FILE_GROUPS

def matrix(host,tabs):
    access=host.engine.access
    page=QWidget()
    tabs.addTab(page,'Правила')
    box=QVBoxLayout(page)
    info=QLabel('Правила действуют сразу. Запрет важнее разрешений. Для файлов нужна точная папка. '
                'Разрешение не отменяет отдельные запросы Firefox, KDE и подтверждения изменений.')
    info.setWordWrap(True)
    box.addWidget(info)
    line=QHBoxLayout()
    box.addLayout(line)
    category=QComboBox()
    for code,title in zip(CATEGORIES,('Имена','Содержимое','Запись','Браузер','Плеер','Управление','Захват','Сеть')):
        category.addItem(title,code)
    app=QLineEdit('*')
    app.setPlaceholderText('Приложение или *')
    app.setToolTip('Например, firefox, luna или * для всех')
    scope=QLineEdit(host.engine.tool_root or '*')
    scope.setPlaceholderText('Папка')
    mode=QComboBox()
    labels=dict(deny='Запретить',once='Один раз',task='На следующую задачу',allow='Постоянно',remove='Убрать правило')
    for key,name in labels.items():
        mode.addItem(name,key)
    def sync():
        files=category.currentData() in FILE_GROUPS
        scope.setText((host.engine.tool_root or '*') if files else '*')
        scope.setEnabled(files)
        app.setText('luna' if files else '*')
    category.currentIndexChanged.connect(sync)
    sync()
    for widget in (category,app,scope,mode):
        line.addWidget(widget)
    rows=QListWidget()
    box.addWidget(rows)
    def refresh():
        rows.clear()
        for rule in access.rules():
            rows.addItem(' · '.join([rule['category'],rule['app'],rule['scope'],labels[rule['mode']]]))
    def pick(i):
        if i<0:
            return
        rules=access.rules()
        if i>=len(rules):
            return
        row=rules[i]
        category.setCurrentIndex(category.findData(row['category']))
        app.setText(row['app'])
        scope.setText(row['scope'])
        mode.setCurrentIndex(mode.findData('remove'))
    rows.currentRowChanged.connect(pick)
    def apply():
        try:
            access.set_rule(category.currentData(),mode.currentData(),app.text(),scope.text(),'next')
            if category.currentData()=='screen' and access.decision('screen','luna') is False:
                host.engine.screen.stop()
            refresh()
        except (OSError,ValueError) as exc:
            QMessageBox.warning(page,'Правило',str(exc))
    for title,fn in [('Применить правило',apply),('Очистить журнал',access.clear_journal)]:
        btn=QPushButton(title)
        btn.clicked.connect(fn)
        box.addWidget(btn)
    from . import hotkey26
    hot=QPushButton('Настроить глобальный Стоп в KDE')
    hot.clicked.connect(lambda:hotkey26.start(host))
    box.addWidget(hot)
    disable=QPushButton('Отключить глобальное сочетание')
    disable.clicked.connect(lambda:hotkey26.stop(host))
    box.addWidget(disable)
    refresh()

def controls(host,layout):
    line=QHBoxLayout()
    layout.addLayout(line)
    history=QPlainTextEdit(readOnly=True)
    history.setMaximumHeight(155)
    layout.addWidget(history)
    def trigger(text):
        if text=='Стоп':
            host.emergency()
        elif text=='Изменить':
            if host.job:
                host.emergency()
            host.input.setFocus()
            host.tasks_dialog.close()
            host.notice.setText('Введи новое поручение. Сделанные изменения сохранены.')
        elif text in ('Пауза','Продолжить') and host.job and host.job.args:
            host.pause_task(text=='Пауза')
        elif not host.job and not host.input.toPlainText().strip() and not host.paths():
            host.input.setPlainText(text)
            host.send()
    for label in ('Пауза','Продолжить','Стоп','Повтори','Отмени изменения','Изменить'):
        button=QPushButton(label)
        button.clicked.connect(lambda _,t=label:trigger(t))
        line.addWidget(button)
    def refresh():
        state=host.engine.dialogue.by_chat.get((host.folder,host.chat,host.engine.tool_root),{})
        turn=state.get('current')
        labels={'ok':'Готово','error':'Ошибка','running':'В работе','waiting':'Жду ответа',
                'sent':'Передано','cancelled':'Остановлено','forbidden':'Нет прав','unknown':'Нужна сверка',
                'partial':'Частично','unavailable':'Недоступно','not_found':'Не найдено'}
        lines=[f'{rid[:6]} · {labels.get(out,out)} · {dt:.2f} с' for rid,out,dt in list(state.get('events',()))[-5:]]
        if turn:
            lines.extend(f'{dt:.1f} с · {phase}' for dt,phase in list(turn.attempts)[-8:])
        value='\n'.join(lines)
        if history.toPlainText()!=value:
            history.setPlainText(value)
    return refresh


def demo_bar(host):
    """A window-bound indicator. Sampling occurs only on an explicit click."""
    from PySide6.QtWidgets import QDialog
    key=host.folder,host.chat,host.engine.tool_root
    state=host.engine.dialogue.by_chat.get(key,{})
    demo=state.get('demo')
    if not demo:
        if hasattr(host,'demo'):
            host.demo.hide()
        return
    if not hasattr(host,'demo'):
        class Indicator(QDialog):
            def reject(self):
                for current in host.engine.dialogue.by_chat.values():
                    current.pop('demo',None)
                super().reject()
        panel=host.demo=Indicator(host,Qt.Tool|Qt.WindowStaysOnTopHint)
        panel.setAttribute(Qt.WA_ShowWithoutActivating)
        panel.setWindowTitle('Luna · Демонстрация')
        box=QVBoxLayout(panel)
        host.demo_label=QLabel()
        host.demo_label.setTextFormat(Qt.PlainText)
        box.addWidget(host.demo_label)
        actions=QHBoxLayout()
        box.addLayout(actions)
        def submit(text):
            if host.job or host.paths() or host.input.toPlainText().strip():
                host.notice.setText('Сначала заверши запрос и освободи поле ввода.')
                return
            host.input.setPlainText(text)
            host.send()
        for title,command in [('Записать шаг','Запиши шаг демонстрации'),('Пауза','Пауза демонстрации'),
                              ('Продолжить','Продолжи демонстрацию'),('Завершить','Заверши демонстрацию')]:
            button=QPushButton(title)
            button.clicked.connect(lambda _,t=command:submit(t))
            actions.addWidget(button)
    host.demo_label.setText(('Ⅱ Пауза' if demo['paused'] else '● Демонстрация')+
                            ' · '+demo['target']['app']+' · шагов '+str(len(demo['steps'])))
    host.demo.show()


def preferences(host,tabs):
    from .choices26 import read,save,remember,describe,forget_music
    from .executive import resolve
    access=host.engine.access
    page=QWidget()
    tabs.addTab(page,'Выбор')
    box=QVBoxLayout(page)
    note=QLabel('Предпочтения профиля не дают прав на управление. Выбери запись, чтобы подтвердить, изменить или удалить её.')
    note.setWordWrap(True)
    box.addWidget(note)
    records=QListWidget()
    box.addWidget(records)
    source=QComboBox()
    source.addItem('Лайки в SoundCloud через браузер',['soundcloud','likes','browser'])
    source.addItem('Музыка ВК через браузер',['vk','music','browser'])
    app=QLineEdit()
    box.addWidget(source)
    box.addWidget(app)
    status=QLabel()
    status.setTextFormat(Qt.PlainText)
    line=QHBoxLayout()
    box.addLayout(line)
    box.addWidget(status)
    keys=[]
    def select(index):
        source.hide()
        app.hide()
        if 0<=index<len(keys):
            key=keys[index]
            entry=read(access).get(key)
            if not entry:
                return
            if key=='music':
                source.setCurrentIndex(source.findData(entry['value']))
                source.show()
            else:
                app.setText(entry['value'][0])
                app.show()
    def refresh():
        keys.clear()
        records.clear()
        for key,row in read(access).items():
            keys.append(key)
            records.addItem(' · '.join([describe(key,row['value']),
                          'Подтверждено' if row['confirmed'] else 'Предложение',row['date'][:10]]))
        records.setCurrentRow(0)
        select(records.currentRow())
    records.currentRowChanged.connect(select)
    def commit(remove):
        index=records.currentRow()
        if not 0<=index<len(keys):
            status.setText('Сначала выбери запись.')
            return
        key=keys[index]
        rows=read(access)
        if remove:
            if QMessageBox.question(page,'Удалить предпочтение?',records.currentItem().text(),
                     QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return
            rows.pop(key,None)
            save(access,rows)
        else:
            if key=='music':
                value=source.currentData()
                if not value:
                    return
            else:
                value=[app.text().strip()]
                if resolve(value[0]) in (None,'?'):
                    status.setText('Укажи одно установленное приложение.')
                    return
            remember(access,key,value,True)
        if key=='music':
            forget_music(host.engine)
        for state in host.engine.dialogue.by_chat.values():
            state.pop('offer',None)
        status.setText('Запись удалена.' if remove else 'Предпочтение подтверждено.')
        refresh()
    for title,remove in [('Подтвердить выбор',False),('Удалить',True)]:
        button=QPushButton(title)
        button.clicked.connect(lambda _,delete=remove:commit(delete))
        line.addWidget(button)
    refresh()
