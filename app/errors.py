"""Domain error types shared by services, repositories and the UI."""
from __future__ import annotations


class AppError(Exception):
    """Base class for expected, user-presentable application errors."""


class ValidationError(AppError):
    """Input failed a business or format validation rule."""


class AuthenticationError(AppError):
    """Credentials are missing or invalid."""


class AccountLockedError(AuthenticationError):
    """The account is temporarily locked after repeated failed logins."""

    def __init__(self, message: str, locked_until=None):
        super().__init__(message)
        self.locked_until = locked_until


class PermissionDeniedError(AppError):
    """The signed-in user does not hold the permission for the action."""


class NotFoundError(AppError):
    """The requested record does not exist (or was already deleted)."""


class ConflictError(AppError):
    """The action conflicts with existing data."""


class BackupError(AppError):
    """A backup file could not be created, validated or restored."""
