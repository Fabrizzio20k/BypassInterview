import os
import sys
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from uuid import uuid4

from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
from jeepney.io.threading import open_dbus_router
from jeepney.wrappers import DBusErrorResponse, unwrap_msg
from PySide6.QtCore import QTimer


BUS = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
INTERFACE = "org.freedesktop.portal.GlobalShortcuts"
REQUEST = "org.freedesktop.portal.Request"
PORTAL = DBusAddress(PATH, BUS, INTERFACE)
REGISTRY = DBusAddress(PATH, BUS, "org.freedesktop.host.portal.Registry")
APP_ID = "local.bypassinterview.App"
SHORTCUTS = {
    "toggle": (1, "Mostrar u ocultar la ventana", "CTRL+SHIFT+F9"),
    "quit": (2, "Cerrar el asistente", "CTRL+SHIFT+F10"),
}


class WaylandShortcuts:
    def __init__(self, activate, report):
        self.activate = activate
        self.report = report
        self.stop = Event()
        self.events = Queue()
        self.timer = QTimer()
        self.timer.setInterval(60)
        self.timer.timeout.connect(self._deliver)

    def start(self):
        Thread(target=self._listen, daemon=True).start()
        self.timer.start()

    def close(self):
        self.timer.stop()
        self.stop.set()

    def _deliver(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "activate":
                self.activate(*value)
            else:
                self.report(value)

    def _request(self, router, method, signature, body, options):
        token = "bi" + uuid4().hex
        sender = router.conn.unique_name[1:].replace(".", "_")
        expected = f"{PATH}/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface=REQUEST, member="Response", path=expected)
        options["handle_token"] = ("s", token)
        with router.filter(rule) as replies:
            unwrap_msg(router.send_and_get_reply(message_bus.AddMatch(rule), timeout=3))
            try:
                call = new_method_call(PORTAL, method, signature, (*body, options))
                (actual,) = unwrap_msg(router.send_and_get_reply(call, timeout=3))
                if actual != expected:
                    raise OSError("El portal devolvió una ruta inesperada para la solicitud.")
                while not self.stop.is_set():
                    try:
                        response, result = replies.get(timeout=0.25).body
                    except Empty:
                        continue
                    if response != 0:
                        raise OSError("El escritorio no autorizó los atajos globales.")
                    return result
            finally:
                unwrap_msg(router.send_and_get_reply(message_bus.RemoveMatch(rule), timeout=3))
        raise OSError("Se cerró el registro de atajos.")

    def _register_app(self, router):
        if os.environ.get("FLATPAK_ID") or os.environ.get("SNAP_NAME"):
            return
        data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
        entry = data_home / "applications" / f"{APP_ID}.desktop"
        entry.parent.mkdir(parents=True, exist_ok=True)

        def desktop_argument(path):
            value = str(path).replace("\\", "\\\\\\\\").replace("%", "%%")
            for character in ('"', '$', '`'):
                value = value.replace(character, "\\\\" + character)
            return '"' + value.replace("\n", "\\n").replace("\r", "\\r") + '"'

        command = " ".join(map(desktop_argument, (sys.executable, Path(__file__).resolve().parents[1] / "main.py")))
        try:
            with entry.open("x", encoding="utf-8") as file:
                file.write(f"[Desktop Entry]\nType=Application\nName=BypassInterview\nNoDisplay=true\nExec={command}\n")
        except FileExistsError:
            pass
        register = new_method_call(REGISTRY, "Register", "sa{sv}", (APP_ID, {}))
        try:
            unwrap_msg(router.send_and_get_reply(register, timeout=3))
        except DBusErrorResponse as exc:
            if exc.name not in ("org.freedesktop.DBus.Error.UnknownMethod", "org.freedesktop.DBus.Error.UnknownInterface"):
                raise

    def _listen(self):
        try:
            with open_dbus_router() as router:
                self._register_app(router)
                options = {"session_handle_token": ("s", "bi" + uuid4().hex)}
                session = self._request(router, "CreateSession", "a{sv}", (), options)["session_handle"][1]
                rule = MatchRule(type="signal", interface=INTERFACE, member="Activated", path=PATH)
                rule.add_arg_condition(0, session, kind="path")
                shortcuts = [
                    (name, {"description": ("s", label), "preferred_trigger": ("s", keys)})
                    for name, (_, label, keys) in SHORTCUTS.items()
                ]
                with router.filter(rule, bufsize=8) as activations:
                    unwrap_msg(router.send_and_get_reply(message_bus.AddMatch(rule), timeout=3))
                    result = self._request(router, "BindShortcuts", "oa(sa{sv})sa{sv}", (session, shortcuts, ""), {})
                    bound = result.get("shortcuts", ("", []))[1]
                    if not bound:
                        raise OSError("El escritorio no asignó los atajos solicitados.")
                    triggers = [
                        details.get("trigger_description", ("s", name))[1] for name, details in bound
                    ]
                    self.events.put(("status", "Atajos de Wayland: " + ", ".join(triggers)))
                    while not self.stop.is_set():
                        try:
                            _, name, _, options = activations.get(timeout=0.25).body
                        except Empty:
                            continue
                        if name in SHORTCUTS:
                            token = options.get("activation_token", ("s", ""))[1]
                            self.events.put(("activate", (SHORTCUTS[name][0], token)))
        except Exception as exc:
            if not self.stop.is_set():
                self.events.put(("status", f"Atajos de Wayland no disponibles: {exc}"))
