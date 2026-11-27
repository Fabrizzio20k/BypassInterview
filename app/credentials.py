import ctypes
import sqlite3
import sys
from contextlib import closing
from ctypes import wintypes
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect_windows(data, *, decrypt=False):
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    transform = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    transform.argtypes = (
        ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    )
    transform.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel32.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.addressof(buffer))
    result = DataBlob()
    if not transform(ctypes.byref(source), None, None, None, None, 0x1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


class KeyringUnavailable(OSError):
    pass


def native_keyring():
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring
    else:
        raise KeyringUnavailable("No hay un llavero compatible en este sistema.")
    return Keyring()


def protect(data, *, decrypt=False):
    if sys.platform == "win32":
        return protect_windows(data, decrypt=decrypt)
    try:
        keyring = native_keyring()
        service, account = "BypassInterview", "sqlite-encryption-key"
        key = keyring.get_password(service, account)
        if key is None and not decrypt:
            key = Fernet.generate_key().decode("ascii")
            keyring.set_password(service, account, key)
    except Exception as exc:
        raise KeyringUnavailable("Abre o desbloquea el llavero del sistema para usar tus claves.") from exc
    if key is None:
        raise KeyringUnavailable("Falta la clave de cifrado en el llavero del sistema.")
    try:
        cipher = Fernet(key.encode("ascii"))
        return cipher.decrypt(data) if decrypt else cipher.encrypt(data)
    except (InvalidToken, ValueError) as exc:
        raise KeyringUnavailable("El llavero no pudo descifrar las credenciales de esta instalación.") from exc


class CredentialStore:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=1)
        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS credentials (
                    provider TEXT PRIMARY KEY, model TEXT NOT NULL, effort TEXT NOT NULL,
                    encrypted_key BLOB NOT NULL, active INTEGER NOT NULL
                )
            """)
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def load(self, provider=None):
        with closing(self._connect()) as connection:
            if provider is None:
                row = connection.execute(
                    "SELECT provider, model, effort, encrypted_key FROM credentials WHERE active = 1"
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT provider, model, effort, encrypted_key FROM credentials WHERE provider = ?",
                    (provider,),
                ).fetchone()
        if row is None:
            return None
        provider, model, effort, encrypted_key = row
        return provider, model, effort, protect(encrypted_key, decrypt=True).decode("utf-8")

    def clear_selection(self):
        with closing(self._connect()) as connection, connection:
            connection.execute("UPDATE credentials SET active = 0 WHERE active = 1")

    def save(self, provider, model, effort, api_key):
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            encrypted = protect(api_key.encode("utf-8"))
            connection.execute("UPDATE credentials SET active = 0 WHERE active = 1")
            connection.execute("""
                INSERT INTO credentials VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(provider) DO UPDATE SET model = excluded.model, effort = excluded.effort,
                    encrypted_key = excluded.encrypted_key, active = 1
            """, (provider, model, effort, encrypted))
