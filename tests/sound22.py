"""Silent disposable player, no hardware or real user session."""
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import QCoreApplication,QProcess
from luna.audio import Sound,Voice

app=QCoreApplication([])
with TemporaryDirectory() as tmp:
    player=Path(tmp)/'player'
    player.write_text('#!/bin/sh\nexec /usr/bin/sleep 3\n')
    player.chmod(0o700)
    audio=Sound(app)
    audio.player=str(player)
    audio.cues={'test':bytes(19200)}
    try:
        for i in range(10):
            audio.play('test',10)
        voices=audio.findChildren(Voice)
        print('voices',len(voices))
        assert 0<len(voices)<=3
    finally:
        audio.shutdown()
    assert all(v.state()==QProcess.NotRunning for v in voices)
    audio.play('test',10)
    assert len(audio.findChildren(Voice))==len(voices)
