from pathlib import Path
from PySide6.QtCore import Qt, QStandardPaths
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QPushButton,QLabel,
    QLineEdit,QComboBox,QSpinBox,QCheckBox,QPlainTextEdit,QListWidget,QListWidgetItem,
    QMessageBox,QFileDialog,QAbstractItemView)
from .memory import CATEGORIES, facts, save
from .documents import FORMATS
from .config import public_name, available_models, ANSWER_LIMITS, OUTPUT, MODEL
from .config import MAX_FILES, CONTEXTS, DEFAULT_CONTEXT


class Panel(QDialog):
    def __init__(self,parent,title):
        super().__init__(parent)
        self.setWindowTitle('Luna · '+title)
        self.resize(610,460)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24,22,24,22)
        self.box.setSpacing(12)
        self.box.addWidget(QLabel(title,objectName='brand'))
        self.actions = QHBoxLayout()
        self.actions.addStretch()

    def action(self,text,slot,primary=False):
        btn = QPushButton(text)
        btn.setAutoDefault(False)
        if primary:
            btn.setObjectName('primary')
        btn.clicked.connect(slot)
        self.actions.addWidget(btn)
        return btn

    def hint(self,text):
        w = QLabel(text,objectName='hint')
        w.setWordWrap(True)
        self.box.addWidget(w)


class Memory(Panel):
    def __init__(self,parent):
        super().__init__(parent,'Память')
        self.db = parent.db
        self.hint('Добавляйте проверенные факты здесь или напишите «Запомни: …» в чате. История разговоров хранится отдельно.')
        self.search = QLineEdit(placeholderText='Поиск по записям и категориям')
        self.box.addWidget(self.search)
        self.rows = QListWidget()
        self.box.addWidget(self.rows)
        self.kind = QComboBox()
        self.kind.addItems(CATEGORIES)
        self.box.addWidget(self.kind)
        self.body = QPlainTextEdit(placeholderText='Например, я предпочитаю короткие ответы')
        self.body.setMaximumHeight(96)
        self.box.addWidget(self.body)
        extra = QHBoxLayout()
        self.box.addLayout(extra)
        for title,fn in [('Источник и изменения',self.log),('Очистить категорию…',self.purge)]:
            btn=QPushButton(title)
            btn.clicked.connect(fn)
            extra.addWidget(btn)
        self.action('Новая',self.clear)
        self.action('Удалить',self.remove)
        self.action('Закрыть',self.reject)
        self.action('Сохранить',self.store,True)
        self.box.addLayout(self.actions)
        self.rows.currentItemChanged.connect(self.choose)
        self.search.textChanged.connect(self.refresh)
        self.refresh()

    def log(self):
        if not self.key:
            return
        rows = self.db.execute('''SELECT created,origin,category,body FROM fact_log
                                  WHERE fact=? ORDER BY id DESC''',(self.key,))
        dialog = Panel(self,'История памяти · UTC')
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText('\n\n'.join('  ·  '.join(row) for row in rows) or 'Источник старой записи неизвестен')
        dialog.box.addWidget(view)
        dialog.exec()

    def purge(self):
        category = self.kind.currentText()
        count = self.db.execute('SELECT count(*) FROM facts WHERE category=?',(category,)).fetchone()[0]
        if count and QMessageBox.question(self,'Очистить память',
                f'Удалить все записи категории «{category}» ({count}) и их историю?',
                QMessageBox.Yes | QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            with self.db:
                self.db.execute('DELETE FROM facts WHERE category=?',(category,))
            self.refresh()

    def refresh(self):
        self.rows.clear()
        self.clear()
        for row in facts(self.db,self.search.text()):
            item = QListWidgetItem(row[1]+'   ·   '+' '.join(row[2].split())[:75])
            item.setData(Qt.UserRole,row)
            self.rows.addItem(item)

    def choose(self,item):
        if item:
            self.key,category,text = item.data(Qt.UserRole)
            self.kind.setCurrentText(category)
            self.body.setPlainText(text)

    def clear(self):
        self.key = None
        self.rows.setCurrentRow(-1)
        self.body.clear()

    def store(self):
        try:
            save(self.db,self.kind.currentText(),self.body.toPlainText(),self.key)
        except ValueError as exc:
            QMessageBox.warning(self,'Память',str(exc))
            return
        self.search.clear()
        self.refresh()

    def remove(self):
        if self.key and QMessageBox.question(self,'Память','Удалить выбранный факт?')==QMessageBox.Yes:
            with self.db:
                self.db.execute('DELETE FROM facts WHERE id=?',(self.key,))
            self.refresh()


class Files(Panel):
    def __init__(self,parent,paths):
        super().__init__(parent,'Рабочий стол')
        self.hint('Выберите до шести документов. Файлы остаются в диалоге до открепления. Первое чтение — при отправке вопроса.')
        self.search = QLineEdit(placeholderText='Найти по имени или расширению')
        self.box.addWidget(self.search)
        self.rows = QListWidget()
        self.rows.setSelectionMode(QAbstractItemView.NoSelection)
        self.box.addWidget(self.rows)
        self.search.textChanged.connect(self.filter)
        self.desktop = Path(QStandardPaths.writableLocation(QStandardPaths.DesktopLocation))
        self.paths = []
        for path in paths:
            self.add(Path(path),True)
        if self.desktop.is_dir() and self.desktop!=Path.home():
            try:
                for p in sorted(self.desktop.iterdir(),key=lambda x:x.name.casefold()):
                    if not p.name.startswith('.') and not p.is_symlink() and p.is_file():
                        self.add(p,False)
            except OSError:
                self.hint('Рабочий стол недоступен. Выберите файл вручную.')
        self.hint('Поддерживаются  '+ '   '.join(FORMATS)+'   ·   PDF до 100 МиБ, TXT до 64 МиБ, остальные до 20 МиБ')
        self.action('Обзор…',self.browse)
        self.action('Снять все',self.reset)
        self.action('Отмена',self.reject)
        self.action('Применить',self.apply,True)
        self.box.addLayout(self.actions)

    def add(self,path,checked):
        if path in self.paths:
            item = self.rows.item(self.paths.index(path))
        else:
            self.paths.append(path)
            item = QListWidgetItem(path.name)
            item.setToolTip(str(path))
            self.rows.addItem(item)
            if path.suffix.lower() not in FORMATS:
                item.setFlags(Qt.NoItemFlags)
                return
            item.setCheckState(Qt.Unchecked)
        if checked and path.suffix.lower() in FORMATS:
            item.setCheckState(Qt.Checked)

    def reset(self):
        for i,p in enumerate(self.paths):
            if p.suffix.lower() in FORMATS:
                self.rows.item(i).setCheckState(Qt.Unchecked)

    def browse(self):
        paths,_ = QFileDialog.getOpenFileNames(self,'Документы',str(self.desktop),
                       'Документы ('+' '.join('*'+s for s in FORMATS)+')')
        self.search.clear()
        for p in paths:
            self.add(Path(p),True)

    def filter(self,text):
        for i,path in enumerate(self.paths):
            self.rows.item(i).setHidden(text.casefold() not in path.name.casefold())

    def apply(self):
        self.selected = [str(p) for i,p in enumerate(self.paths) if self.rows.item(i).checkState()==Qt.Checked]
        if len(self.selected)>MAX_FILES:
            QMessageBox.warning(self,'Файлы',f'Выберите до {MAX_FILES} документов.')
            return
        self.accept()


class Settings(Panel):
    def __init__(self,parent):
        super().__init__(parent,'Настройки')
        from PySide6.QtWidgets import QTabWidget,QWidget
        self.resize(620,590)
        self.preview=False
        tabs=QTabWidget()
        self.box.addWidget(tabs)
        general=QWidget()
        tabs.addTab(general,'Общие')
        container=self.box
        self.box=QVBoxLayout(general)
        motion=QWidget()
        tabs.addTab(motion,'Анимации и звуки')
        layout=QFormLayout(motion)
        layout.setSpacing(14)
        self.inputs={}
        for key,title in [('launch','Анимация запуска'),('launchAudio','Звук запуска'),
                          ('launchVolume','Громкость запуска'),('uiAudio','Звуки интерфейса'),
                          ('uiVolume','Громкость интерфейса'),('reduce','Уменьшение движения'),
                          ('quality','Качество эффектов')]:
            value=parent.effects[key]
            if key=='quality':
                field=QComboBox()
                field.addItems(['Автоматическое','Низкое','Среднее','Высокое','Максимальное'])
                field.setCurrentIndex(value)
            elif key.endswith('Volume'):
                field=QSpinBox()
                field.setRange(0,100)
                field.setSuffix(' %')
                field.setValue(value)
            else:
                field=QCheckBox()
                field.setChecked(value)
            self.inputs[key]=field
            layout.addRow(title,field)
        preview=QPushButton('Предпросмотр заставки')
        preview.setEnabled(not parent.job)
        preview.clicked.connect(self.show_intro)
        layout.addRow(preview)
        layout.addRow(QLabel('Предпросмотр закроет окно без сохранения изменений.',objectName='hint'))
        s = parent.settings
        form = QFormLayout()
        form.setSpacing(16)
        self.size = QSpinBox()
        self.size.setRange(9,24)
        self.size.setValue(s.value('size',12,type=int))
        form.addRow('Шрифт диалога, пт',self.size)
        self.model = QComboBox()
        for key in available_models():
            self.model.addItem(public_name(key),key)
        saved = s.value('model',MODEL)
        if self.model.findData(saved)<0:
            self.model.addItem(public_name(saved)+' · недоступна',saved)
        self.model.setCurrentIndex(self.model.findData(saved))
        form.addRow('Локальная модель',self.model)
        self.route = QComboBox()
        self.route.addItem('По умолчанию','')
        self.route.addItem('Авто · по задаче и памяти','Авто')
        for model in available_models():
            self.route.addItem(public_name(model),model)
        saved = s.value('route/'+parent.folder.name,'')
        if self.route.findData(saved)<0:
            self.route.addItem(public_name(saved)+' · недоступна',saved)
        self.route.setCurrentIndex(self.route.findData(saved))
        form.addRow('В этом проекте',self.route)
        self.output = QComboBox()
        self.output.addItems([str(n) for n in ANSWER_LIMITS])
        self.output.setCurrentText(str(s.value('output',OUTPUT)))
        self.output.setToolTip('Бюджет основного ответа. Для рассуждения Max отдельно резервируются токены в том же окне контекста.')
        form.addRow('Бюджет ответа, токенов',self.output)
        self.context = QComboBox()
        self.context.addItems([str(n) for n in CONTEXTS])
        self.context.setCurrentText(str(s.value('context',DEFAULT_CONTEXT)))
        form.addRow('Окно контекста, токенов',self.context)
        self.internet = QComboBox()
        for title,value in [('Выключен','off'),('По просьбе','ask'),('Автоматически','auto')]:
            self.internet.addItem(title,value)
        self.internet.setCurrentIndex(max(0,self.internet.findData(parent.engine.access.settings().value('internet','ask'))))
        network = QWidget()
        tabs.addTab(network,'Интернет')
        privacy = QFormLayout(network)
        privacy.setSpacing(16)
        privacy.addRow('Доступ',self.internet)
        self.searxng = QLineEdit(parent.engine.access.settings().value('searxng','',type=str))
        self.searxng.setPlaceholderText('https://search.example.org/search')
        privacy.addRow('SearXNG',self.searxng)
        for notice in (
            'Без адреса обычный поиск идёт в русскую Википедию, запрос «изучи пять сайтов» — в Hacker News через Algolia. Для поиска по разным сайтам нужен доверенный публичный сервер SearXNG с поддержкой JSON.',
            'Поставщик получает тему запроса и может передать её поисковикам. Открываемые сайты видят сетевой адрес. Файлы и история не передаются.',
            'Режим «Автоматически» проверяет версию Firefox по данным Mozilla. В режиме «По просьбе» скажи «Найди последнюю стабильную версию Firefox».'):
            label = QLabel(notice)
            label.setWordWrap(True)
            privacy.addRow(label)
        self.box.addLayout(form)
        self.previous = QCheckBox('Разрешить поиск в прошлых диалогах только по явной просьбе')
        self.previous.setChecked(s.value('previous',True,type=bool))
        self.box.addWidget(self.previous)
        for key,title in [('memory','Использовать память и сводки'),('notes','Подбирать заметки и задачи проекта')]:
            check = QCheckBox(title)
            check.setChecked(s.value(key,True,type=bool))
            setattr(self,key,check)
            self.box.addWidget(check)
        self.hint('Бюджет применяется со следующего ответа. Изменение окна контекста перезагружает модель. Чем больше бюджет, тем меньше места для истории и документов.')
        self.hint('Отключение поиска не затрагивает сохранённые факты. Документы и история остаются на компьютере.')
        self.box.addStretch()
        self.box=container
        self.action('Отмена',self.reject)
        self.action('Сохранить',self.accept,True)
        self.box.addLayout(self.actions)

    def accept(self):
        from .web import provider_url
        endpoint = self.searxng.text().strip()
        if endpoint and not provider_url(endpoint):
            QMessageBox.warning(self,'Интернет','Укажи адрес вида https://search.example.org/search без ключей и параметров.')
            return
        super().accept()

    def show_intro(self):
        self.preview=True
        self.reject()

    def values(self):
        return {key:field.currentIndex() if key=='quality' else field.value()
                if key.endswith('Volume') else field.isChecked()
                for key,field in self.inputs.items()}
