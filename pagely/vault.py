"""Encryption of secrets at rest (the receipt signing key, MFA secrets) with a master key from the environment.

Set PAGELY_MASTER_KEY to a long random string and keep it OUT of the data directory and backups (a secrets manager, a systemd
credential, a Docker secret). Without it secrets are stored as before (owner-only file permissions, plaintext in the database).
Fernet (AES-128-CBC + HMAC-SHA256) with a key derived by HKDF-SHA256. Values are prefixed `enc1:` so plaintext and encrypted
values can be told apart and migrated in place."""
from __future__ import annotations

import base64
import os

PREFIX = "enc1:"


class VaultError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(os.getenv("PAGELY_MASTER_KEY"))


def is_encrypted(value: str | None) -> bool:
    return bool(value) and value.startswith(PREFIX)


def _fernet():
    master = os.getenv("PAGELY_MASTER_KEY", "")
    if not master:
        return None
    try:
        from cryptography.fernet import Fernet
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    except ImportError as e:
        raise VaultError("PAGELY_MASTER_KEY is set but the 'cryptography' package is not installed.") from e
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"pagely-vault-v1", info=b"secrets-at-rest").derive(master.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(plain: str) -> str:
    f = _fernet()
    return plain if f is None else PREFIX + f.encrypt(plain.encode()).decode()


def decrypt(value: str) -> str:
    if not is_encrypted(value):
        return value                                   # legacy / unencrypted deployment
    f = _fernet()
    if f is None:
        raise VaultError("This workspace's secrets are encrypted. Set PAGELY_MASTER_KEY to the key they were encrypted with.")
    try:
        return f.decrypt(value[len(PREFIX):].encode()).decode()
    except Exception:
        raise VaultError("PAGELY_MASTER_KEY does not match the key these secrets were encrypted with.") from None
