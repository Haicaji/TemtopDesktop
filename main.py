import logging
from logging.handlers import RotatingFileHandler
import sys

from PyQt5.QtCore import Qt, QLockFile, QSettings
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication, QMessageBox

from charts import font
from desktop import Window
from i18n import language
from measurements import DATA, History


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setApplicationName("Temtop M10+")
    app.setFont(font(13))
    app.setQuitOnLastWindowClosed(False)
    t = language(QSettings(str(DATA / "settings.ini"), QSettings.IniFormat))
    try:
        DATA.mkdir(exist_ok=True)
        lock = QLockFile(str(DATA / "desktop.lock"))
        if not lock.tryLock(150):
            if "--tray" in sys.argv:
                return 0
            socket = QLocalSocket()
            socket.connectToServer("TemtopDesktop-M10-" + DATA.parent.name)
            if socket.waitForConnected(1000):
                socket.disconnectFromServer()
            else:
                QMessageBox.information(None, "Temtop", t("程序正在启动，或数据目录无法写入。"))
            return 0
        logging.basicConfig(level=logging.WARNING, handlers=[
            RotatingFileHandler(DATA / "monitor.log", maxBytes=512000, backupCount=2,
                                encoding="utf-8")
        ], format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger("collector").setLevel(logging.INFO)
        logging.getLogger("desktop").setLevel(logging.INFO)
        window = Window(History())
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.UserAccessOption)
        def show_window():
            client = server.nextPendingConnection()
            if client:
                client.deleteLater()
            window.restore()
        server.newConnection.connect(show_window)
        server.listen("TemtopDesktop-M10-" + DATA.parent.name)
        if "--tray" not in sys.argv or not window.tray:
            window.show()
        window.start()
        return app.exec_()
    except Exception as exc:
        logging.exception("启动失败")
        QMessageBox.critical(None, t("Temtop 启动失败"), t(str(exc)))
        return 1


if __name__ == "__main__":
    sys.exit(main())
