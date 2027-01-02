"""Model lifecycle, integrity checks and workspace diagnostics."""
from pathlib import Path
import shutil
import sqlite3
from PySide6.QtCore import QProcess,QThread,Qt,QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,
    QMessageBox,QPlainTextEdit,QCheckBox)
from .backups import backup
from . import qwen35 as q
from .config import profiles,public_name,ROOT,RUNTIME,MODEL,LARGER_MODEL,LARGER_FILE,LARGER_SHA,FLASH


class Diagnostic(QThread):
    def __init__(self,parent,folder):
        super().__init__(parent)
        self.folder = folder
        self.result = ''

    def run(self):
        try:
            self.result = 'Целостность проверена. Копия сохранена\n'+str(backup(self.folder))
        except (OSError,ValueError,sqlite3.Error) as exc:
            self.result = 'Не удалось создать копию · '+str(exc)


class Control(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.resize(735,510)
        self.setWindowTitle('Luna · Модели и диагностика')
        self.host = parent
        self.engine = parent.engine
        self.worker = None
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(24,22,24,22)
        self.box.addWidget(QLabel('Модели и диагностика',objectName='brand'))
        self.combo = QComboBox()
        for key in (MODEL,LARGER_MODEL,q.PROFILE):
            self.combo.addItem(public_name(key),key)
        self.combo.setCurrentIndex(self.combo.findData(self.engine.model))
        self.box.addWidget(self.combo)
        self.details = QPlainTextEdit(readOnly=True)
        self.box.addWidget(self.details)
        self.resource_label = QLabel()
        self.box.addWidget(self.resource_label)
        self.monitor = QTimer(self,interval=1000)
        self.monitor.timeout.connect(self.update_resources)
        self.update_resources()
        self.monitor.start()
        self.result = QLabel()
        self.result.setTextFormat(Qt.PlainText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.box.addWidget(self.result)
        tracing = QCheckBox('Диагностика маршрутов · последние 40 запросов в памяти')
        dialogue = self.engine.dialogue
        tracing.setChecked(dialogue.tracing)
        log = QPlainTextEdit(readOnly=True)
        log.setMaximumHeight(100)
        log.setPlainText('\n'.join(row.describe() for row in reversed(tuple(dialogue.traces))))
        log.setVisible(tracing.isChecked())
        def toggle(enabled):
            dialogue.tracing = enabled
            if not enabled:
                dialogue.traces.clear()
                log.clear()
            log.setVisible(enabled)
        tracing.toggled.connect(toggle)
        self.box.addWidget(tracing)
        self.box.addWidget(log)
        self.buttons = []
        for items in [[('Загрузить',self.load),('Остановить',self.stop),('Настройки',parent.options),
                       ('Проверить SHA-256',self.verify)],
                      [('Установить Luna Medium',self.install),('Убрать Luna Medium',self.remove),
                       ('Проверить БД и создать копию',self.snapshot),('Закрыть',self.accept)],
                      [('Установить Luna Max',self.install_four)]]:
            line = QHBoxLayout()
            self.box.addLayout(line)
            for title,fn in items:
                b = QPushButton(title)
                b.setAutoDefault(False)
                b.clicked.connect(fn)
                self.buttons.append(b)
                line.addWidget(b)
        self.combo.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def update_resources(self):
        if self.engine.resources:
            self.resource_label.setText(self.engine.resources.summary())

    def refresh(self,*args):
        model = self.combo.currentData()
        larger = model==LARGER_MODEL
        self.path = q.MODEL.path if model==q.PROFILE else LARGER_FILE if larger else RUNTIME/'qwen.gguf'
        size = self.path.stat().st_size/1e9 if self.path.is_file() else 0
        ram = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))/1048576
        e = self.engine
        running = e.process and e.process.poll() is None
        status = 'остановлена'
        if running:
            try:
                line = next(s for s in Path(f'/proc/{e.process.pid}/status').read_text().splitlines() if s.startswith('VmRSS'))
                status = f'PID {e.process.pid}  ·  RSS {int(line.split()[1])/1048576:.2f} ГиБ'
            except (OSError,StopIteration):
                status = 'завершение'
        spec = profiles()[model]
        need = spec.ram
        state = ('нет весов или неверный размер' if not spec.installed else
                 'сервер готов' if running and e.identity and e.identity[0]==model else
                 'недостаточно RAM' if ram and ram<need else 'проверка при запуске')
        from .thinking import LABELS,normalize
        mode=LABELS[normalize(e.thinking)]
        self.details.setPlainText(f'{FLASH}   /   CPU · потоков {e.running_threads if running else e.threads} · Q4_K_M\n\n'
            f'{spec.title} · {state}\nРазмер на диске · {size:.2f} ГБ\n'
            f'Для окна 8192 ориентир {need} ГиБ RAM, доступно {ram:.1f} ГиБ.\n'
            f'На диске свободно {shutil.disk_usage(ROOT).free/2**30:.1f} ГиБ.\n\n'
            f'Активная конфигурация · {public_name(e.model)} · режим «{mode}»\n{status}\n'
            f'Контекст {e.limit} · ответ {e.output} · температура 0,25 / 0,15 с файлами · seed 42\n\n'
            f'Данные · {self.host.folder}')
        if model==q.PROFILE:
            self.details.appendPlainText(f'Luna Max · Apache-2.0\n'
                f'Ревизия {q.REVISION} · Q4_K_M\n'
                'Встроенное рассуждение включается отдельно для каждого ответа.\n'
                f'Ожидаемый SHA-256 {q.MODEL.sha}\n'
                f'Backend · {RUNTIME/"llama-server"}')
        self.buttons[-1].setEnabled(not q.MODEL.path.exists())
        self.buttons[0].setEnabled(spec.installed and not self.host.job)
        self.buttons[1].setEnabled(bool(running and not self.host.job))
        self.buttons[3].setEnabled(bool(size))
        self.buttons[4].setEnabled(not LARGER_FILE.exists())
        self.buttons[5].setEnabled(larger and LARGER_FILE.exists() and e.model!=LARGER_MODEL and
                                   self.host.settings.value('model',MODEL)!=LARGER_MODEL and
                                   (RUNTIME/'qwen.gguf').is_file())

    def busy(self,worker):
        self.worker = worker
        self.combo.setEnabled(False)
        for btn in self.buttons:
            btn.setEnabled(False)
        self.result.setText('Выполняется локальная операция…')
        worker.finished.connect(self.finished_worker)

    def finished_worker(self,*args):
        worker,self.worker = self.worker,None
        if isinstance(worker,Diagnostic):
            result = worker.result
        else:
            result = 'Готово' if worker.exitCode()==0 else 'Ошибка · '+bytes(worker.readAllStandardError()).decode(errors='replace')[-250:]
            if worker.exitCode()==0 and self.move:
                try:
                    if self.engine.model==LARGER_MODEL or self.host.settings.value('model',MODEL)==LARGER_MODEL:
                        raise ValueError('Модель выбрана для запуска')
                    from PySide6.QtCore import QFile
                    if not QFile(str(LARGER_FILE)).moveToTrash():
                        raise ValueError('Корзина недоступна')
                    result = 'Luna Medium перемещена в корзину'
                except (ValueError,OSError) as exc:
                    result = str(exc)
        worker.deleteLater()
        self.combo.setEnabled(True)
        for btn in self.buttons:
            btn.setEnabled(True)
        self.result.setText(result)
        self.refresh()

    def command(self,args,move=False):
        self.move=move
        proc=QProcess(self)
        self.busy(proc)
        proc.setWorkingDirectory(str(ROOT))
        proc.start(args[0],args[1:])

    def verify(self,checked=False,move=False):
        base=(ROOT/'OFFLINE.SHA256SUMS').read_text().splitlines()[1].split()[0]
        path=RUNTIME/'qwen.gguf' if move else self.path
        digest=q.MODEL.sha if path==q.MODEL.path else LARGER_SHA if path==LARGER_FILE else base
        self.command(['sha256sum','-c','-'],move)
        self.worker.write(f'{digest}  {path}\n'.encode())
        self.worker.closeWriteChannel()

    def install_four(self):
        if QMessageBox.question(self,'Luna Max','Скачать Luna Max (3,03 ГБ) с Hugging Face?')==QMessageBox.Yes:
            self.command(['bash','install-4b.sh'])

    def install(self):
        if QMessageBox.question(self,'Установить Luna Medium','Скачать 2,1 ГБ с Hugging Face? Для работы желательно 6 ГиБ свободной памяти.')==QMessageBox.Yes:
            self.command(['bash','install-3b.sh'])

    def remove(self):
        if self.buttons[5].isEnabled() and QMessageBox.question(self,'Модель','Переместить Luna Medium в корзину после проверки Luna Lite?')==QMessageBox.Yes:
            self.verify(move=True)

    def snapshot(self):
        job=Diagnostic(self,self.host.folder)
        self.busy(job)
        job.start()

    def stop(self):
        self.engine.interrupt()
        self.host.state.setText('○   Пауза')
        self.accept()

    def load(self):
        if self.host.job:
            return
        model=self.combo.currentData()
        self.host.settings.setValue('model',model)
        self.host.settings.setValue('route/'+self.host.folder.name,'')
        self.engine.interrupt()
        self.engine.model=model
        self.host.start(None)
        self.accept()

    def reject(self):
        if not self.worker:
            super().reject()
