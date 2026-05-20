import pytest

from src.api.auth import AuthorizationError, CredentialStore
from src.api.task_monitor import TaskMonitor


def make_monitor():
    credentials = CredentialStore()
    monitor = TaskMonitor(credentials)
    monitor.register_task(
        "workspace-a",
        "task-1",
        "running",
        {"safe": True},
    )
    return credentials, monitor


def issue_api_key(credentials, token="api-token", **overrides):
    options = {
        "principal_id": "user-1",
        "scopes": {"task_monitor:read"},
        "workspace_roles": {"workspace-a": "viewer"},
    }
    options.update(overrides)
    credentials.issue_api_key(token, **options)
    return {"Authorization": f"Bearer {token}"}


def issue_session(credentials, session_id="session-1", **overrides):
    options = {
        "principal_id": "browser-user",
        "scopes": {"task_monitor:read"},
        "workspace_roles": {"workspace-a": "operator"},
    }
    options.update(overrides)
    credentials.issue_session(session_id, **options)
    return {"session_id": session_id}


def assert_denied_without_read(monitor, reason, *args, **kwargs):
    before = monitor.protected_read_count()
    with pytest.raises(AuthorizationError, match=reason) as exc_info:
        monitor.poll(*args, **kwargs)
    assert exc_info.value.reason == reason
    assert monitor.protected_read_count() == before


def test_task_monitor_allows_authorized_api_key():
    credentials, monitor = make_monitor()
    headers = issue_api_key(credentials)

    result = monitor.poll("workspace-a", "task-1", headers=headers)

    assert result["status"] == "ok"
    assert result["principal_id"] == "user-1"
    assert result["state"] == "running"
    assert monitor.protected_read_count() == 1


def test_task_monitor_allows_authorized_browser_session():
    credentials, monitor = make_monitor()
    cookies = issue_session(credentials)

    result = monitor.poll("workspace-a", "task-1", cookies=cookies)

    assert result["status"] == "ok"
    assert result["principal_id"] == "browser-user"
    assert monitor.protected_read_count() == 1


def test_task_monitor_revalidates_revoked_api_key_on_each_poll():
    credentials, monitor = make_monitor()
    headers = issue_api_key(credentials)

    first_poll = monitor.poll("workspace-a", "task-1", headers=headers)
    assert first_poll["status"] == "ok"
    assert credentials.revoke_api_key("api-token")

    assert_denied_without_read(
        monitor,
        "revoked",
        "workspace-a",
        "task-1",
        headers=headers,
    )


def test_task_monitor_denies_expired_browser_session_before_task_read():
    credentials, monitor = make_monitor()
    cookies = issue_session(credentials, expires_at=100.0)

    assert_denied_without_read(
        monitor,
        "expired",
        "workspace-a",
        "task-1",
        cookies=cookies,
        now=101.0,
    )


def test_task_monitor_denies_disabled_principal_before_task_read():
    credentials, monitor = make_monitor()
    headers = issue_api_key(credentials, disabled=True)

    assert_denied_without_read(
        monitor,
        "disabled",
        "workspace-a",
        "task-1",
        headers=headers,
    )


def test_task_monitor_denies_anonymous_and_malformed_credentials():
    credentials, monitor = make_monitor()
    issue_api_key(credentials)

    assert_denied_without_read(
        monitor,
        "anonymous",
        "workspace-a",
        "task-1",
    )
    assert_denied_without_read(
        monitor,
        "malformed_credentials",
        "workspace-a",
        "task-1",
        headers={"Authorization": "Basic api-token"},
    )


def test_task_monitor_denies_insufficient_scope_before_task_read():
    credentials, monitor = make_monitor()
    headers = issue_api_key(credentials, scopes={"tasks:write"})

    assert_denied_without_read(
        monitor,
        "insufficient_scope",
        "workspace-a",
        "task-1",
        headers=headers,
    )


def test_task_monitor_denies_wrong_workspace_role_before_task_read():
    credentials, monitor = make_monitor()
    headers = issue_api_key(
        credentials,
        workspace_roles={"workspace-b": "viewer"},
    )

    assert_denied_without_read(
        monitor,
        "insufficient_workspace_role",
        "workspace-a",
        "task-1",
        headers=headers,
    )
