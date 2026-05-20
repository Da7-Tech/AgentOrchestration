"""Webhook delivery-log redaction and idempotent failure records."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


REDACTED = "[REDACTED]"
SENSITIVE_PARTS = (
    "authorization",
    "cookie",
    "token",
    "secret",
    "password",
    "signature",
    "api_key",
    "apikey",
    "private",
)
INTERNAL_PREFIXES = ("_", "internal_")


class WebhookLogError(ValueError):
    """Raised when webhook delivery-log input is invalid."""


@dataclass
class WebhookLogEndpoint:
    endpoint_id: str
    workspace_id: str
    url: str
    enabled: bool = True
    version: int = 1
    updated_at: float = field(default_factory=time.time)


@dataclass(frozen=True)
class WebhookFailureRecord:
    delivery_id: str
    workspace_id: str
    endpoint_id: str
    event_id: str
    idempotency_key: str
    status: str
    reason: str
    payload: Dict[str, Any]
    error: Dict[str, Any]
    created_at: float = field(default_factory=time.time)

    def public_view(self) -> Dict[str, Any]:
        return {
            "delivery_id": self.delivery_id,
            "workspace_id": self.workspace_id,
            "endpoint_id": self.endpoint_id,
            "event_id": self.event_id,
            "idempotency_key": self.idempotency_key,
            "status": self.status,
            "reason": self.reason,
            "payload": self.payload,
            "error": self.error,
            "created_at": self.created_at,
        }


class WebhookFailureLogger:
    def __init__(self):
        self._endpoints: Dict[Tuple[str, str], WebhookLogEndpoint] = {}
        self._records: Dict[
            Tuple[str, str, str, str],
            WebhookFailureRecord,
        ] = {}

    def register_endpoint(
        self,
        workspace_id: str,
        endpoint_id: str,
        url: str,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        self._validate_scope(workspace_id, endpoint_id)
        self._validate_url(url)
        key = self._endpoint_key(workspace_id, endpoint_id)
        existing = self._endpoints.get(key)
        endpoint = WebhookLogEndpoint(
            endpoint_id=endpoint_id,
            workspace_id=workspace_id,
            url=url,
            enabled=enabled,
            version=existing.version + 1 if existing else 1,
        )
        self._endpoints[key] = endpoint
        return self._endpoint_view(endpoint)

    def disable_endpoint(self, workspace_id: str, endpoint_id: str) -> bool:
        endpoint = self._endpoints.get(
            self._endpoint_key(workspace_id, endpoint_id)
        )
        if not endpoint:
            return False
        endpoint.enabled = False
        endpoint.version += 1
        endpoint.updated_at = time.time()
        return True

    def rotate_endpoint(
        self,
        workspace_id: str,
        endpoint_id: str,
        url: str,
    ) -> bool:
        endpoint = self._endpoints.get(
            self._endpoint_key(workspace_id, endpoint_id)
        )
        if not endpoint:
            return False
        self._validate_url(url)
        endpoint.url = url
        endpoint.version += 1
        endpoint.updated_at = time.time()
        return True

    def record_failure(
        self,
        workspace_id: str,
        endpoint_id: str,
        event_id: str,
        payload: Dict[str, Any],
        error: Dict[str, Any],
        idempotency_key: Optional[str] = None,
        endpoint_version: Optional[int] = None,
    ) -> Dict[str, Any]:
        self._validate_scope(workspace_id, endpoint_id)
        if not event_id:
            raise WebhookLogError("event_id is required")

        key = idempotency_key or event_id
        record_key = (workspace_id, endpoint_id, event_id, key)
        existing = self._records.get(record_key)
        if existing:
            return existing.public_view()

        endpoint = self._endpoints.get(
            self._endpoint_key(workspace_id, endpoint_id)
        )
        if not endpoint:
            return self._store_rejection(
                record_key,
                workspace_id,
                endpoint_id,
                event_id,
                key,
                "endpoint_not_found",
            )
        if not endpoint.enabled:
            return self._store_rejection(
                record_key,
                workspace_id,
                endpoint_id,
                event_id,
                key,
                "endpoint_disabled",
            )
        if (
            endpoint_version is not None
            and endpoint_version != endpoint.version
        ):
            return self._store_rejection(
                record_key,
                workspace_id,
                endpoint_id,
                event_id,
                key,
                "endpoint_rotated",
            )

        record = WebhookFailureRecord(
            delivery_id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            endpoint_id=endpoint_id,
            event_id=event_id,
            idempotency_key=key,
            status="failed",
            reason="delivery_failed",
            payload=redact_webhook_data(payload),
            error=redact_webhook_data(error),
        )
        self._records[record_key] = record
        return record.public_view()

    def callback_payload(
        self,
        delivery_record: Dict[str, Any],
    ) -> Dict[str, Any]:
        return redact_webhook_data(delivery_record)

    def _store_rejection(
        self,
        record_key: Tuple[str, str, str, str],
        workspace_id: str,
        endpoint_id: str,
        event_id: str,
        idempotency_key: str,
        reason: str,
    ) -> Dict[str, Any]:
        record = WebhookFailureRecord(
            delivery_id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            endpoint_id=endpoint_id,
            event_id=event_id,
            idempotency_key=idempotency_key,
            status="rejected",
            reason=reason,
            payload={},
            error={"message": reason},
        )
        self._records[record_key] = record
        return record.public_view()

    def _endpoint_view(self, endpoint: WebhookLogEndpoint) -> Dict[str, Any]:
        return {
            "endpoint_id": endpoint.endpoint_id,
            "workspace_id": endpoint.workspace_id,
            "url": redact_url(endpoint.url),
            "enabled": endpoint.enabled,
        }

    def _endpoint_key(
        self,
        workspace_id: str,
        endpoint_id: str,
    ) -> Tuple[str, str]:
        return (workspace_id, endpoint_id)

    def _validate_scope(self, workspace_id: str, endpoint_id: str) -> None:
        if not workspace_id:
            raise WebhookLogError("workspace_id is required")
        if not endpoint_id:
            raise WebhookLogError("endpoint_id is required")

    def _validate_url(self, url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise WebhookLogError("endpoint url must be absolute http(s)")


def redact_webhook_data(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: Dict[str, Any] = {}
        for key, item in value.items():
            normalized = str(key).lower()
            if _is_internal_field(normalized):
                continue
            if _is_sensitive_field(normalized):
                redacted[key] = REDACTED
            else:
                redacted[key] = redact_webhook_data(item)
        return redacted
    if isinstance(value, list):
        return [redact_webhook_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_webhook_data(item) for item in value]
    if isinstance(value, str):
        return redact_url(value)
    return value


def redact_url(value: str) -> str:
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc or not parsed.query:
        return value
    query = []
    for key, item in parse_qsl(parsed.query, keep_blank_values=True):
        value = REDACTED if _is_sensitive_field(key.lower()) else item
        query.append((key, value))
    return urlunparse(parsed._replace(query=urlencode(query)))


def _is_sensitive_field(name: str) -> bool:
    return any(part in name for part in SENSITIVE_PARTS)


def _is_internal_field(name: str) -> bool:
    return name.startswith(INTERNAL_PREFIXES) or ".internal" in name
