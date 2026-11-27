from itertools import combinations

from PySide6.QtCore import QSocketNotifier
from Xlib import X, XK, display, error

from .window_shortcuts import EXIT_APPLICATION, TOGGLE_WINDOW


class X11Shortcuts:
    def __init__(self, activate):
        self.activate = activate
        self.display = None
        self.notifier = None
        self.keys = {}
        self.release = None

    def start(self):
        try:
            self.display = display.Display()
            root = self.display.screen().root
            modmap = self.display.get_modifier_mapping()
            lock_codes = {
                self.display.keysym_to_keycode(XK.string_to_keysym(name))
                for name in ("Caps_Lock", "Num_Lock", "Scroll_Lock")
            } - {0}
            locks = [1 << index for index, codes in enumerate(modmap) if lock_codes.intersection(codes)]
            modifiers = {
                (X.ControlMask | X.ShiftMask) | sum(locked)
                for size in range(len(locks) + 1)
                for locked in combinations(locks, size)
            }
            errors = error.CatchError(error.BadAccess)
            for action, name in ((TOGGLE_WINDOW, "F9"), (EXIT_APPLICATION, "F10")):
                code = self.display.keysym_to_keycode(XK.string_to_keysym(name))
                if not code:
                    raise OSError(f"El teclado X11 no tiene un código para {name}.")
                self.keys[code] = action
                for mask in modifiers:
                    root.grab_key(code, mask, False, X.GrabModeAsync, X.GrabModeAsync, onerror=errors)
            self.display.sync()
            if errors.get_error():
                raise OSError("Ctrl+Shift+F9 o Ctrl+Shift+F10 ya está registrado en X11.")
            self.notifier = QSocketNotifier(self.display.fileno(), QSocketNotifier.Type.Read)
            self.notifier.activated.connect(self._read)
        except (error.DisplayError, error.XError) as exc:
            self.close()
            raise OSError("No se pudieron registrar Ctrl+Shift+F9 y Ctrl+Shift+F10 en X11.") from exc
        except OSError:
            self.close()
            raise

    def _read(self):
        while self.display.pending_events():
            event = self.display.next_event()
            if event.type == X.KeyRelease:
                self.release = (event.detail, event.time)
            elif event.type == X.KeyPress:
                if event.detail in self.keys and self.release != (event.detail, event.time):
                    self.activate(self.keys[event.detail])
                self.release = None

    def close(self):
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier = None
        if self.display is not None:
            self.display.close()
            self.display = None
