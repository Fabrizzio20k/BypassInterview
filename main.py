import ctypes
import os
import signal
import sys
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMessageBox

from app.controller import InterviewController
from app.credentials import CredentialStore
from app.window_shortcuts import EXIT_APPLICATION, TOGGLE_WINDOW, WindowShortcuts, toggle_window


ROOT = Path(__file__).resolve().parent


def exclude_from_capture(window):
    if sys.platform != "win32" or sys.getwindowsversion().build < 19041:
        raise OSError("Se requiere Windows 10 versión 2004 o posterior.")

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    set_affinity = user32.SetWindowDisplayAffinity
    set_affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
    set_affinity.restype = wintypes.BOOL
    if not set_affinity(window.winId(), 0x11):
        raise ctypes.WinError(ctypes.get_last_error())


def desktop_shortcuts(application, window):
    def show_with_token(token):
        if not token or window.isVisible():
            toggle_window(window)
            return
        previous = os.environ.get("XDG_ACTIVATION_TOKEN")
        os.environ["XDG_ACTIVATION_TOKEN"] = token
        try:
            toggle_window(window)
        finally:
            if previous is None:
                os.environ.pop("XDG_ACTIVATION_TOKEN", None)
            else:
                os.environ["XDG_ACTIVATION_TOKEN"] = previous

    def activate(action, token=""):
        if action == TOGGLE_WINDOW:
            QTimer.singleShot(0, lambda: show_with_token(token))
        elif action == EXIT_APPLICATION:
            QTimer.singleShot(0, application.quit)

    if sys.platform == "darwin":
        from app.macos_shortcuts import MacShortcuts

        return MacShortcuts(activate), "Control+Opción+F9 muestra u oculta. Control+Opción+F10 sale."
    if sys.platform.startswith("linux"):
        platform = application.platformName()
        if platform.startswith("wayland") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
            from app.wayland_shortcuts import APP_ID, WaylandShortcuts

            application.setDesktopFileName(APP_ID)
            portal = WaylandShortcuts(activate, lambda status: window.setProperty("shortcutStatus", status))
            return portal, "Wayland puede pedir autorización para asignar los atajos globales."
        if platform == "xcb":
            from app.x11_shortcuts import X11Shortcuts

            return X11Shortcuts(activate), "Ctrl+Shift+F9 muestra u oculta. Ctrl+Shift+F10 sale."
    return None, "Atajos globales no disponibles en esta sesión."


def main():
    application = QApplication([arg for arg in sys.argv if arg != "--sin-barra"])
    application.setApplicationName("BypassInterview")
    windows = sys.platform == "win32"
    application.setQuitOnLastWindowClosed(not windows)
    QQuickStyle.setStyle("FluentWinUI3" if windows else "Fusion")
    data_path = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    backend = InterviewController(
        CredentialStore(data_path / "credentials.sqlite3"), QSettings("BypassInterview", "BypassInterview")
    )
    application.aboutToQuit.connect(backend.close)

    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend, "captureExclusion": windows})
    engine.load(QUrl.fromLocalFile(str(ROOT / "app" / "ui" / "Main.qml")))
    if not engine.rootObjects():
        return 1

    window = engine.rootObjects()[0]
    if not windows:
        shortcuts = None
        try:
            shortcuts, status = desktop_shortcuts(application, window)
            if shortcuts is not None:
                shortcuts.start()
        except (OSError, ImportError, AttributeError) as exc:
            status = f"Atajos globales no disponibles: {exc}"
        window.setProperty("shortcutStatus", status)
        window.show()
    else:
        window.setFlags(
            Qt.WindowType.Tool | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.closing.connect(application.quit)
        try:
            exclude_from_capture(window)
        except OSError as exc:
            QMessageBox.critical(application.activeWindow(), "Exclusión de captura", str(exc))
            return 1

        shortcuts = WindowShortcuts(application, window)
        try:
            shortcuts.start()
        except OSError as exc:
            QMessageBox.critical(None, "Atajos del asistente", str(exc))
            return 1

        if sys.stdout is not None:
            print("Asistente en segundo plano. Ctrl+Alt+F9 muestra u oculta. Ctrl+Alt+F10 sale.", flush=True)
    previous_handler = signal.signal(signal.SIGINT, lambda *_: application.quit())
    try:
        return application.exec()
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        if shortcuts is not None:
            shortcuts.close()


if __name__ == "__main__":
    sys.exit(main())
