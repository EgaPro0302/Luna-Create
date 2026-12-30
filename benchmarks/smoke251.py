"""Call the checkout's main entry point. Close only this process's test window."""
from pathlib import Path
import tempfile,os
from PySide6.QtCore import QSettings,QTimer
from luna import ui
from luna.config import MODEL,VERSION,build_id
from luna.qwen35 import PROFILE
from luna.thinking import AUTO,LABELS
from benchmarks.guard251 import Guard,log

target=PROFILE if os.getenv('LUNA_SMOKE_MAX')=='1' else MODEL
original=ui.Window
seen=False
class Smoke(original):
    def __init__(self,folder):
        settings=QSettings(str(folder/'window.ini'),QSettings.IniFormat)
        for k,v in [('model',target),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:
            settings.setValue(k,v)
        settings.sync()
        super().__init__(folder)
        self.check=QTimer(self,interval=100)
        self.check.timeout.connect(self.inspect_ready)
        self.check.start()

    def inspect_ready(self):
        global seen
        if self.job or self.intro:return
        self.check.stop()
        seen=bool(self.isVisible() and self.windowHandle().isExposed() and self.engine.process
                  and self.engine.process.poll() is None and VERSION in self.windowTitle()
                  and build_id()[:12] in self.windowTitle())
        proof=self.engine.proof or {}
        modes=[self.thinking_picker.itemText(i) for i in range(self.thinking_picker.count())]
        seen=bool(seen and proof.get('confirmed') and proof.get('alias')==target
                  and self.thinking_picker.currentData()==self.engine.thinking==AUTO and modes==list(LABELS.values())
                  and self.thinking_picker.isVisible() and self.thinking_picker.isEnabled()
                  and (target!=PROFILE or proof.get('per_request_thinking') and proof.get('thinking_default_off')))
        matched=None
        if expected:=os.environ.get('LUNA_EXPECT_DESKTOP'):
            from luna.file_tools import validate_root
            folder=self.engine.desktop.inventory.root
            matched=(folder==Path(expected)==Path(self.desktop)==Path(self.engine.tool_root)
                     and validate_root(folder)==folder and not self.engine.access.allows(folder,'list_directory'))
            seen=seen and matched
        log(kind='launch',visible=seen,modes=modes,title=self.windowTitle(),proof=getattr(self.engine,'proof',None),
            desktop_path_and_permission_checked=matched)
        self.close()

ui.Window=Smoke
with tempfile.TemporaryDirectory() as root:
    os.environ['XDG_DATA_HOME']=root
    with Guard():
        try:ui.main()
        except SystemExit as exc:
            if exc.code:raise
        assert seen
