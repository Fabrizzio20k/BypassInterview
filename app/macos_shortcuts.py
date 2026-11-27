import ctypes as C

from .window_shortcuts import EXIT_APPLICATION, TOGGLE_WINDOW


class HotKeyID(C.Structure):
    _fields_ = [("signature", C.c_uint32), ("id", C.c_uint32)]


class EventType(C.Structure):
    _fields_ = [("event_class", C.c_uint32), ("kind", C.c_uint32)]


class MacShortcuts:
    def __init__(self, activate):
        self.activate = activate
        self.handler = C.c_void_p()
        self.registered = []
        self.carbon = C.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        pointer, uint = C.c_void_p, C.c_uint32
        callback = C.CFUNCTYPE(C.c_int32, pointer, pointer, pointer)
        self.callback = callback(self._dispatch)
        self.carbon.GetApplicationEventTarget.argtypes = ()
        self.carbon.GetApplicationEventTarget.restype = pointer
        self.carbon.InstallEventHandler.argtypes = (
            pointer, callback, uint, C.POINTER(EventType), pointer, C.POINTER(pointer),
        )
        self.carbon.RegisterEventHotKey.argtypes = (uint, uint, HotKeyID, pointer, uint, C.POINTER(pointer))
        self.carbon.GetEventParameter.argtypes = (
            pointer, uint, uint, pointer, uint, pointer, C.POINTER(HotKeyID),
        )
        self.carbon.RemoveEventHandler.argtypes = (pointer,)
        self.carbon.UnregisterEventHotKey.argtypes = (pointer,)

    def start(self):
        target = self.carbon.GetApplicationEventTarget()
        keyboard_pressed = EventType(int.from_bytes(b"keyb"), 5)
        status = self.carbon.InstallEventHandler(
            target, self.callback, 1, C.byref(keyboard_pressed), None, C.byref(self.handler),
        )
        if status:
            raise OSError(f"No se pudo instalar el controlador de atajos de macOS ({status}).")
        for identity, code, label in ((TOGGLE_WINDOW, 0x65, "F9"), (EXIT_APPLICATION, 0x6D, "F10")):
            reference = C.c_void_p()
            hotkey = HotKeyID(int.from_bytes(b"BIHK"), identity)
            control_option = (1 << 12) | (1 << 11)
            status = self.carbon.RegisterEventHotKey(code, control_option, hotkey, target, 0, C.byref(reference))
            if status:
                self.close()
                raise OSError(f"No se pudo registrar Control+Opción+{label} ({status}).")
            self.registered.append(reference)

    def _dispatch(self, _handler, event, _data):
        hotkey = HotKeyID()
        status = self.carbon.GetEventParameter(
            event, int.from_bytes(b"----"), int.from_bytes(b"hkid"),
            None, C.sizeof(hotkey), None, C.byref(hotkey),
        )
        if status or hotkey.signature != int.from_bytes(b"BIHK"):
            return -9874  # eventNotHandledErr
        self.activate(hotkey.id)
        return 0

    def close(self):
        for reference in self.registered:
            self.carbon.UnregisterEventHotKey(reference)
        self.registered.clear()
        if self.handler:
            self.carbon.RemoveEventHandler(self.handler)
            self.handler = C.c_void_p()
