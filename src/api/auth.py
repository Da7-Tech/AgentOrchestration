"""Credential and permission revalidation for protected API paths."""

import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, Optional, Set


class AuthorizationError(PermissionError):
    def __init__(self, reason: str, status_code: int = 401):
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


@dataclass
class Principal:
    principal_id: str
    scopes: Set[str]
    workspace_roles: Dict[str, str]
    disabled: bool = False
    expires_at: Optional[float] = None
    revoked: bool = False
    issued_at: float = field(default_factory=time.time)


class CredentialStore:
    def __init__(self):
        self._api_keys: Dict[str, Principal] = {}
        self._sessions: Dict[str, Principal] = {}

    def issue_api_key(
        self,
        token: str,
        principal_id: str,
        scopes: Iterable[str],
        workspace_roles: Dict[str, str],
        disabled: bool = False,
        expires_at: Optional[float] = None,
    ) -> None:
        self._api_keys[token] = Principal(
            principal_id=principal_id,
            scopes=set(scopes),
            workspace_roles=dict(workspace_roles),
            disabled=disabled,
            expires_at=expires_at,
        )

    def issue_session(
        self,
        session_id: str,
        principal_id: str,
        scopes: Iterable[str],
        workspace_roles: Dict[str, str],
        disabled: bool = False,
        expires_at: Optional[float] = None,
    ) -> None:
        self._sessions[session_id] = Principal(
            principal_id=principal_id,
            scopes=set(scopes),
            workspace_roles=dict(workspace_roles),
            disabled=disabled,
            expires_at=expires_at,
        )

    def revoke_api_key(self, token: str) -> bool:
        principal = self._api_keys.get(token)
        if not principal:
            return False
        principal.revoked = True
        return True

    def revoke_session(self, session_id: str) -> bool:
        principal = self._sessions.get(session_id)
        if not principal:
            return False
        principal.revoked = True
        return True

    def revalidate(
        self,
        headers: Optional[Dict[str, str]],
        cookies: Optional[Dict[str, str]],
        workspace_id: str,
        required_scope: str,
        allowed_roles: Set[str],
        now: Optional[float] = None,
    ) -> Principal:
        if not workspace_id:
            raise AuthorizationError("workspace_required", 400)

        principal = self._resolve_principal(headers or {}, cookies or {})
        self._check_active(principal, now if now is not None else time.time())
        self._check_scope(principal, required_scope)
        self._check_workspace_role(principal, workspace_id, allowed_roles)
        return principal

    def _resolve_principal(
        self,
        headers: Dict[str, str],
        cookies: Dict[str, str],
    ) -> Principal:
        authorization = (
            headers.get("authorization") or headers.get("Authorization")
        )
        if authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token:
                raise AuthorizationError("malformed_credentials")
            principal = self._api_keys.get(token)
            if not principal:
                raise AuthorizationError("anonymous")
            return principal

        session_id = cookies.get("session_id")
        if session_id:
            principal = self._sessions.get(session_id)
            if not principal:
                raise AuthorizationError("anonymous")
            return principal

        raise AuthorizationError("anonymous")

    def _check_active(self, principal: Principal, now: float) -> None:
        if principal.revoked:
            raise AuthorizationError("revoked")
        if principal.disabled:
            raise AuthorizationError("disabled", 403)
        if principal.expires_at is not None and principal.expires_at <= now:
            raise AuthorizationError("expired")

    def _check_scope(self, principal: Principal, required_scope: str) -> None:
        if required_scope not in principal.scopes:
            raise AuthorizationError("insufficient_scope", 403)

    def _check_workspace_role(
        self,
        principal: Principal,
        workspace_id: str,
        allowed_roles: Set[str],
    ) -> None:
        role = principal.workspace_roles.get(workspace_id)
        if role not in allowed_roles:
            raise AuthorizationError("insufficient_workspace_role", 403)
