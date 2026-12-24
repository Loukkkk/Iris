"""
Iris - Eye protection app (20-20-20 rule)
"""
import sys
import ctypes
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt, QTimer, QCoreApplication
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from app import APP_VERSION
from app.tray import SystemTray
from app.startup import auto_update_startup_path
from app.icon_cache import build_qicon, get_ico_path
from app.settings import Settings
from app.timer_engine import TimerEngine

IPC_SERVER_NAME = "IrisSingleInstanceIPC"


def _launched_at_startup():
    return "--startup" in sys.argv


def _single_instance():
    try:
        ctypes.windll.kernel32.CreateMutexW(None, True, "IrisSingleInstanceMutex")
        return ctypes.windll.kernel32.GetLastError() != 183
    except Exception:
        return True


def _set_taskbar_icon(hwnd):
    try:
        path = get_ico_path()
        LR_LOADFROMFILE = 0x10; IMAGE_ICON = 1
        hl = ctypes.windll.user32.LoadImageW(None, path, IMAGE_ICON, 256, 256, LR_LOADFROMFILE)
        hs = ctypes.windll.user32.LoadImageW(None, path, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 0, hs)
        ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 1, hl)
    except Exception:
        pass


def _notify_running_instance():
    """Ask the running Iris instance to show its main window via Qt IPC."""
    if _launched_at_startup():
        return
    try:
        _core_app = QCoreApplication.instance() or QCoreApplication(sys.argv)
        sock = QLocalSocket()
        sock.connectToServer(IPC_SERVER_NAME)
        if sock.waitForConnected(500):
            sock.write(b"SHOW")
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
                sock.waitForDisconnected(200)
    except Exception:
        pass


def main():
    if not _single_instance():
        _notify_running_instance()
        sys.exit(0)

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("iris.eyeprotection.app.1")
    except Exception:
        pass

    
    # If launched from Iris_app.exe (extracted by the launcher), record the
    # launcher path passed via --launcher-path so startup registry stays correct.
    launcher_path = None
    for i, arg in enumerate(sys.argv):
        if arg == "--launcher-path" and i + 1 < len(sys.argv):
            launcher_path = sys.argv[i + 1]
            break
    if launcher_path and getattr(sys, "frozen", False):
        from app.settings import Settings as _S
        _s = _S(); _s.set("launcher_path", launcher_path)

    auto_update_startup_path()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Iris")
    app.setApplicationVersion(APP_VERSION.lstrip("v"))

    icon = build_qicon()
    app.setWindowIcon(icon)

    settings = Settings()
    engine = TimerEngine(settings)
    engine.start()

    state = {"window": None, "tray": None}

    def _init_window_and_tray(show_immediately: bool):
        try:
            from app.main_window import MainWindow
            window = MainWindow(settings)
            window.setWindowIcon(icon)
            window.set_engine(engine)

            tray = SystemTray(settings, window, engine, app)
            tray.setIcon(icon)
            window.set_tray_ref(tray)
            engine.set_tray(tray)
            engine.set_main_window(window)
            tray.show()

            state["window"] = window
            state["tray"] = tray

            if show_immediately:
                window.show_window()
                try:
                    _set_taskbar_icon(int(window.winId()))
                except Exception:
                    pass
        except Exception as e:
            try:
                ctypes.windll.user32.MessageBoxW(0, f"Erreur d'affichage d'Iris :\n{e}", "Iris — Erreur", 0x10)
            except Exception:
                pass

    # Start local IPC server so relaunching Iris cleanly shows the Qt window
    QLocalServer.removeServer(IPC_SERVER_NAME)
    ipc_server = QLocalServer(app)

    def _on_ipc_connection():
        while ipc_server.hasPendingConnections():
            client = ipc_server.nextPendingConnection()
            if not client:
                continue
            def _handle_client(sock=client):
                data = bytes(sock.readAll())
                if b"SHOW" in data:
                    try:
                        sock.readyRead.disconnect(_handle_client)
                    except Exception:
                        pass
                    sock.close()
                    sock.deleteLater()
                    if state["window"] is not None:
                        state["window"].show_window()
                        try:
                            _set_taskbar_icon(int(state["window"].winId()))
                        except Exception:
                            pass
            if client.bytesAvailable():
                _handle_client()
            else:
                client.readyRead.connect(_handle_client)

    ipc_server.newConnection.connect(_on_ipc_connection)
    ipc_server.listen(IPC_SERVER_NAME)

    start_hidden = _launched_at_startup() and settings.get("start_minimized") and settings.get("start_with_windows")
    if start_hidden:
        _init_window_and_tray(show_immediately=False)
    else:
        QTimer.singleShot(0, lambda: _init_window_and_tray(show_immediately=True))

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
