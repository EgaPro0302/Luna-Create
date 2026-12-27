"""Revisioned checkpoints. The UI owns chat creation and deletion."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import time
from uuid import uuid4

from .metrics import current

SUCCESS = 'CONFIRMED_SUCCESS'
FAILURE = 'CONFIRMED_FAILURE'
UNKNOWN = 'UNKNOWN'


class Checkpoint:
    def __init__(self,engine,chat,kind):
        self.engine = engine
        self.key = (engine.folder,chat,kind)
        self.path = Path(engine.folder)/'history.sqlite3' if engine.folder else None
        self.durable = False
        self.revision = 0
        self.data = {}
        if self.path and self.path.exists():
            with closing(self.connect()) as db:
                self.durable = bool(db.execute('SELECT 1 FROM chats WHERE id=?',(chat,)).fetchone())
                row = db.execute('SELECT revision,state FROM task_state WHERE chat=? AND kind=?',(chat,kind)).fetchone()
                if row:
                    self.revision,self.data = row[0],json.loads(row[1])
                    self.original_id=self.data.get("task_id")
        if not self.durable:
            # Standalone Engine calls without a history chat have session scope.
            self.data = json.loads(engine.checkpoints.get(self.key,'{}'))
        if self.data and self.data.get('version')!=1:
            raise ValueError('Неизвестная версия задачи. Продолжение остановлено.')

    def connect(self):
        db=sqlite3.connect(self.path,timeout=3)
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA synchronous=FULL')
        return db

    def start(self,goal,**fields):
        self.data=dict(version=1,plan=1,task_id=uuid4().hex,goal=goal,created=time(),steps=[],**fields)
        self.save('running')

    def save(self,status,**changes):
        self.data.update(status=status,**changes)
        text=json.dumps(self.data,ensure_ascii=False)
        if len(text)>32768:
            raise ValueError('Достигнут предел журнала задачи.')
        if not self.durable:
            self.engine.checkpoints[self.key]=text
            return
        try:
            with closing(self.connect()) as db,db:
                if self.revision:
                    updated=db.execute('''UPDATE task_state SET revision=revision+1,state=?,updated=CURRENT_TIMESTAMP
                        WHERE chat=? AND kind=? AND revision=? AND json_extract(state,'$.task_id')=?''',
                        (text,*self.key[1:],self.revision,self.original_id))
                    if not updated.rowcount:
                        raise ValueError('Диалог удалён или задача изменилась.')
                else:
                    db.execute('INSERT INTO task_state(chat,kind,revision,state) VALUES(?,?,1,?)',(*self.key[1:],text))
            self.revision+=1
            self.original_id=self.data['task_id']
        except sqlite3.Error as exc:
            raise ValueError('Не удалось зафиксировать шаг. Проверь состояние задачи.') from exc

    def begin(self,name,effect,**target):
        steps=self.data['steps']
        if len(steps)>=32:
            raise ValueError('Достигнут лимит шагов. Начни новую задачу.')
        op=dict(step_id=str(len(steps)+1),operation_id=uuid4().hex,tool=name,effect=effect,
                outcome=UNKNOWN,target=target,attempt=1)
        steps.append(op)
        self.save('running')
        if trace:=current.get():
            trace.task_id=self.data['task_id']
            trace.step_id=op['step_id']
            trace.operation_id=op['operation_id']
        return op

    def finish(self,outcome,status,**evidence):
        self.data['steps'][-1].update(outcome=outcome,evidence=evidence)
        self.save(status)
        if trace:=current.get():
            step=self.data['steps'][-1]
            trace.operations.append(dict(id=step['operation_id'],effect=step['effect'],outcome=outcome))
