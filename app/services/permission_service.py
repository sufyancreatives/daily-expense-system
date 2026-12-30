"""Role-based authorization enforced in the service layer."""
from __future__ import annotations

from app.errors import AuthenticationError, PermissionDeniedError
from app.models.user import CurrentUser


class PermissionService:
    def require(self, actor: CurrentUser | None, *permission_keys: str) -> CurrentUser:
        """Ensure the actor is authenticated and holds every listed permission."""
        if actor is None:
            raise AuthenticationError("You must be signed in to perform this action.")
        for key in permission_keys:
            if key not in actor.permissions:
                raise PermissionDeniedError(
                    f"Your role ({actor.role_name}) is not allowed to perform this action ({key})."
                )
        return actor

    @staticmethod
    def has(actor: CurrentUser | None, permission_key: str) -> bool:
        return actor is not None and permission_key in actor.permissions
