import ctypes
import sys
import unittest
from ctypes import wintypes
from unittest.mock import Mock, patch

from app.macos_shortcuts import HotKeyID, MacShortcuts
from app.window_shortcuts import EXIT_APPLICATION, TOGGLE_WINDOW, WM_HOTKEY, WindowShortcuts


@unittest.skipUnless(sys.platform == "win32", "Windows native hotkeys")
class WindowShortcutsTest(unittest.TestCase):
    def test_handles_only_hotkeys_addressed_to_the_overlay(self):
        application = Mock()
        window = Mock()
        window.winId.return_value = 100
        shortcuts = WindowShortcuts(application, window)
        event_type = b"windows_generic_MSG"
        message = wintypes.MSG(hWnd=200, message=WM_HOTKEY, wParam=TOGGLE_WINDOW)

        with patch("app.window_shortcuts.QTimer.singleShot") as enqueue:
            self.assertEqual(shortcuts.nativeEventFilter(event_type, ctypes.addressof(message)), (False, 0))
            enqueue.assert_not_called()

            message.hWnd = 100
            self.assertEqual(shortcuts.nativeEventFilter(event_type, ctypes.addressof(message)), (True, 0))
            enqueue.assert_called_once_with(0, shortcuts._toggle_window)

            message.wParam = EXIT_APPLICATION
            self.assertEqual(shortcuts.nativeEventFilter(event_type, ctypes.addressof(message)), (True, 0))
            enqueue.assert_called_with(0, application.quit)


class MacShortcutsTest(unittest.TestCase):
    def test_dispatch_and_cleanup_after_partial_registration_failure(self):
        carbon, activate = Mock(), Mock()
        carbon.InstallEventHandler.return_value = 0
        carbon.RegisterEventHotKey.side_effect = [0, -9878]

        def get_hotkey(*args):
            hotkey = ctypes.cast(args[-1], ctypes.POINTER(HotKeyID)).contents
            hotkey.signature = int.from_bytes(b"BIHK")
            hotkey.id = TOGGLE_WINDOW
            return 0

        carbon.GetEventParameter.side_effect = get_hotkey
        with patch("app.macos_shortcuts.C.CDLL", return_value=carbon):
            shortcuts = MacShortcuts(activate)
            with self.assertRaises(OSError):
                shortcuts.start()
            carbon.UnregisterEventHotKey.assert_called_once()
            self.assertEqual(shortcuts._dispatch(None, None, None), 0)
            activate.assert_called_once_with(TOGGLE_WINDOW)
