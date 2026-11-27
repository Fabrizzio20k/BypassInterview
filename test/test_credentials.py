import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.credentials import CredentialStore, KeyringUnavailable


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class CredentialStoreTest(unittest.TestCase):
    def test_encrypts_and_round_trips_keys_and_tracks_one_active_model(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "credentials.sqlite3"
            store = CredentialStore(path)
            first = ("deepseek", "deepseek-flash", "low", "sensitive-deepseek-test-value")
            second = ("chatgpt", "gpt-5-mini", "high", "sensitive-chatgpt-test-value")
            self.assertIsNone(store.load())
            store.save(*first)
            store.save(*second)
            reopened = CredentialStore(path)
            self.assertEqual(reopened.load(), second)
            self.assertEqual(reopened.load("deepseek"), first)
            for credential in (first, second):
                self.assertNotIn(credential[-1].encode(), path.read_bytes())
            reopened.clear_selection()
            self.assertIsNone(store.load())
            self.assertEqual(store.load("chatgpt"), second)


class KeyringCredentialStoreTest(unittest.TestCase):
    def test_encryption_round_trip_and_unavailable_system_keyring(self):
        config = ("claude", "claude-haiku-5-5", "low", "sensitive-claude-test-value")
        for platform in ("darwin", "linux"):
            with self.subTest(platform=platform), TemporaryDirectory() as temporary:
                path = Path(temporary) / "credentials.sqlite3"
                store = CredentialStore(path)
                keyring = Mock()
                keyring.get_password.return_value = None

                def save_key(service, account, key):
                    keyring.get_password.return_value = key

                keyring.set_password.side_effect = save_key
                with (
                    patch("app.credentials.sys", SimpleNamespace(platform=platform)),
                    patch("app.credentials.native_keyring", return_value=keyring),
                ):
                    store.save(*config)
                    self.assertEqual(CredentialStore(path).load(), config)
                    self.assertNotIn(config[-1].encode(), path.read_bytes())
                    self.assertNotIn(keyring.get_password.return_value.encode(), path.read_bytes())
                    keyring.get_password.side_effect = RuntimeError("Locked")
                    with self.assertRaises(KeyringUnavailable):
                        store.save(*config[:3], "replacement")
                    keyring.get_password.side_effect = None
                    self.assertEqual(store.load(), config)
                    keyring.set_password.assert_called_once()
