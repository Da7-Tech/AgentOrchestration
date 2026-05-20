import pytest

from src.common.webhook_logs import (
    REDACTED,
    WebhookFailureLogger,
    WebhookLogError,
    redact_webhook_data,
)


def test_webhook_failure_log_redacts_secrets_and_internal_fields():
    logger = WebhookFailureLogger()
    logger.register_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://example.com/hook?token=endpoint-secret&keep=ok",
    )

    record = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {
            "Authorization": "Bearer secret-token",
            "nested": {
                "api_key": "key-123",
                "_internal_trace": "trace-secret",
                "url": "https://service.test/callback?signature=sig&ok=1",
            },
            "safe": "value",
        },
        {
            "message": "failed",
            "cookie": "session=secret",
            "internal_debug": "debug-secret",
        },
        idempotency_key="idem-1",
    )

    assert record["payload"]["Authorization"] == REDACTED
    assert record["payload"]["nested"]["api_key"] == REDACTED
    assert "signature=%5BREDACTED%5D" in record["payload"]["nested"]["url"]
    assert record["payload"]["safe"] == "value"
    assert record["error"]["cookie"] == REDACTED
    assert "trace-secret" not in str(record)
    assert "debug-secret" not in str(record)
    assert "endpoint-secret" not in str(record)


def test_webhook_rejected_foreign_workspace_does_not_expose_owner_or_payload():
    logger = WebhookFailureLogger()
    logger.register_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://example.com/hook",
    )

    record = logger.record_failure(
        "workspace-b",
        "endpoint-1",
        "event-1",
        {"token": "foreign-secret"},
        {"message": "failed"},
        idempotency_key="idem-foreign",
    )

    assert record["status"] == "rejected"
    assert record["reason"] == "endpoint_not_found"
    assert record["payload"] == {}
    assert "workspace-a" not in str(record)
    assert "foreign-secret" not in str(record)


def test_webhook_retry_log_is_idempotent_and_not_replaced_by_secret_payload():
    logger = WebhookFailureLogger()
    logger.register_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://example.com/hook",
    )

    first = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {"safe": "first"},
        {"message": "timeout"},
        idempotency_key="retry-key",
    )
    retry = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {"token": "later-secret"},
        {"message": "timeout", "Authorization": "Bearer later-secret"},
        idempotency_key="retry-key",
    )

    assert retry == first
    assert "later-secret" not in str(retry)


def test_webhook_disabled_endpoint_rejects_failure_log_without_payload():
    logger = WebhookFailureLogger()
    logger.register_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://example.com/hook",
    )
    assert logger.disable_endpoint("workspace-a", "endpoint-1")

    record = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {"password": "blocked-secret"},
        {"message": "failed"},
        idempotency_key="idem-disabled",
    )

    assert record["status"] == "rejected"
    assert record["reason"] == "endpoint_disabled"
    assert record["payload"] == {}
    assert "blocked-secret" not in str(record)


def test_webhook_rotated_endpoint_rejects_stale_failure_log():
    logger = WebhookFailureLogger()
    endpoint = logger.register_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://old.example.com/hook",
    )
    assert logger.rotate_endpoint(
        "workspace-a",
        "endpoint-1",
        "https://new.example.com/hook",
    )

    record = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {"secret": "stale-secret"},
        {"message": "failed"},
        idempotency_key="idem-rotated",
        endpoint_version=1,
    )

    assert endpoint["enabled"] is True
    assert record["status"] == "rejected"
    assert record["reason"] == "endpoint_rotated"
    assert record["payload"] == {}
    assert "stale-secret" not in str(record)


def test_callback_payload_removes_internal_fields_recursively():
    payload = {
        "delivery_id": "delivery-1",
        "_internal": {"trace": "trace-secret"},
        "metadata": {
            "request_token": "request-secret",
            "url": "https://example.com?password=secret&status=failed",
        },
    }

    shaped = redact_webhook_data(payload)

    assert "_internal" not in shaped
    assert shaped["metadata"]["request_token"] == REDACTED
    assert "password=%5BREDACTED%5D" in shaped["metadata"]["url"]
    assert "trace-secret" not in str(shaped)
    assert "request-secret" not in str(shaped)


def test_webhook_registration_rejects_invalid_url_before_storage():
    logger = WebhookFailureLogger()

    with pytest.raises(WebhookLogError, match="absolute http"):
        logger.register_endpoint(
            "workspace-a",
            "endpoint-1",
            "file:///tmp/hook?token=secret",
        )

    record = logger.record_failure(
        "workspace-a",
        "endpoint-1",
        "event-1",
        {"safe": "value"},
        {"message": "failed"},
        idempotency_key="idem-missing",
    )

    assert record["reason"] == "endpoint_not_found"
