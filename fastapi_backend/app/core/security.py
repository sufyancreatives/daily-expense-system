"""Password hashing (Argon2id), token helpers, CSRF and backup encryption helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config import settings


class PasswordHasherService:
    def __init__(self) -> None:
        self._hasher = PasswordHasher(
            time_cost=max(1, settings.ARGON2_TIME_COST),
            memory_cost=max(8192, settings.ARGON2_MEMORY_COST),
            parallelism=max(1, settings.ARGON2_PARALLELISM),
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(24))

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, stored_hash: str, password: str) -> bool:
        if not stored_hash:
            return False
        try:
            return bool(self._hasher.verify(stored_hash, password))
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, stored_hash: str) -> bool:
        try:
            return bool(self._hasher.check_needs_rehash(stored_hash))
        except (InvalidHashError, ValueError):
            return False

    def dummy_verify(self, password: str) -> None:
        """Spend comparable time when the account does not exist."""
        self.verify(self._dummy_hash, password or "")


password_hasher = PasswordHasherService()


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


# Backwards-compatible alias
generate_session_token = generate_token


def hash_token(token: str) -> str:
    """Only SHA-256 hashes of session / CSRF / verification tokens are stored server-side."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode("utf-8"), (b or "").encode("utf-8"))


def _fernet() -> Fernet:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"homeflow-backup-encryption-v2",
        iterations=200_000,
    )
    key = base64.urlsafe_b64encode(kdf.derive(settings.SECRET_KEY.encode("utf-8")))
    return Fernet(key)


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return _fernet().decrypt(token)
