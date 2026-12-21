"""One writer and one model process per local profile."""
from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer,QLocalSocket


class Instance:
    def __init__(self,folder):
        self.lock = QLockFile(str(folder/'luna.lock'))
        self.lock.setStaleLockTime(0)
        self.name = str(folder/'activate.sock')
        self.server = QLocalServer()

    def acquire(self):
        if not self.lock.tryLock(0):
            peer = QLocalSocket()
            peer.connectToServer(self.name)
            if not peer.waitForConnected(1000):
                raise RuntimeError('Профиль занят. Если Luna запускается, дождитесь появления окна.')
            peer.disconnectFromServer()
            return False
        # Only the lock owner may clean up a socket left by an interrupted launch.
        QLocalServer.removeServer(self.name)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        if not self.server.listen(self.name):
            self.lock.unlock()
            raise RuntimeError('Не удалось открыть локальный канал Luna.')
        return True

    def bind(self,window):
        def activate():
            while self.server.hasPendingConnections():
                self.server.nextPendingConnection().deleteLater()
            if not window.closing:
                if window.isMinimized():
                    window.showNormal()
                window.raise_()
                window.activateWindow()
        self.server.newConnection.connect(activate)
        if self.server.hasPendingConnections():
            activate()

    def close(self):
        self.server.close()
        self.lock.unlock()
