from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from luna.engine import Engine
from luna.access import Access
from luna.desktop import DesktopAgent as Desktop
with TemporaryDirectory() as tmp, patch('luna.engine.Engine.start',side_effect=AssertionError),patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as tool:
    e=Engine()
    root=Path(tmp)/'Desktop'
    root.mkdir()
    for i in range(1,41): (root/f'item{i}.txt').touch()
    e.access=Access(tmp)
    e.access.grant(root)
    e.tool_root=str(root)
    e.desktop=Desktop(e)
    e.desktop.inventory.root=root
    for chat,verb in enumerate(('открой','назови'),1):
        tool.reset_mock()
        for q in (f'Луна, {verb} седьмой файл на рабочем столе','по имени'):
            out=[]
            source=e.answer([],q,[],(chat,False),out.append,print,lambda:False)
            print(verb,source,e.outcome,out,tool.call_args_list)
        assert out and e.receipts[(e.folder,chat,e.tool_root)].path=="item7.txt"
        if chat==1:
            tool.assert_called_once_with("/usr/bin/xdg-open",[str(root/"item7.txt")])
            assert e.outcome=="sent"
        else: tool.assert_not_called()
