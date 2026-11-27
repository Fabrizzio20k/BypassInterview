import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer


WM_HOTKEY = 0x0312
MOD_CTRL_ALT_NOREPEAT = 0x4003
TOGGLE_WINDOW = 1
EXIT_APPLICATION = 2
HOTKEYS = {
    TOGGLE_WINDOW: (0x78, "Ctrl+Alt+F9"),
    EXIT_APPLICATION: (0x79, "Ctrl+Alt+F10"),
}


def toggle_window(window):
    if window.isVisible():
        window.hide()
    else:
        window.show()
        window.raise_()
        window.requestActivate()


class WindowShortcuts(QAbstractNativeEventFilter):
    def __init__(self, application, window):
        super().__init__()
        self.application = application
        self.window = window
        self.hwnd = window.winId()
        self.registered = []

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._register = user32.RegisterHotKey
        self._register.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
        self._register.restype = wintypes.BOOL
        self._unregister = user32.UnregisterHotKey
        self._unregister.argtypes = (wintypes.HWND, ctypes.c_int)
        self._unregister.restype = wintypes.BOOL

    def start(self):
        self.application.installNativeEventFilter(self)
        for identifier, (key, name) in HOTKEYS.items():
            if not self._register(self.hwnd, identifier, MOD_CTRL_ALT_NOREPEAT, key):
                error = ctypes.WinError(ctypes.get_last_error())
                self.close()
                raise OSError(
                    f"No se pudo registrar {name}. Comprueba si otra instancia o aplicación lo está usando."
                ) from error
            self.registered.append(identifier)

    def close(self):
        self.application.removeNativeEventFilter(self)
        for identifier in self.registered:
            self._unregister(self.hwnd, identifier)
        self.registered.clear()

    def nativeEventFilter(self, event_type, message):
        if bytes(event_type) not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0
        event = wintypes.MSG.from_address(int(message))
        if event.message != WM_HOTKEY or event.hWnd != self.hwnd:
            return False, 0
        if event.wParam == TOGGLE_WINDOW:
            QTimer.singleShot(0, self._toggle_window)
        elif event.wParam == EXIT_APPLICATION:
            QTimer.singleShot(0, self.application.quit)
        else:
            return False, 0
        return True, 0

    def _toggle_window(self):
        toggle_window(self.window)
