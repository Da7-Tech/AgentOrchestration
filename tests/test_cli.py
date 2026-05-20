from io import StringIO

from src.cli.main import cli, handle_deploy


class UnreachableDeployClient:
    def deploy_agent(self, manifest_path):
        raise ConnectionError("orchestrator unavailable")


class ErrorDeployClient:
    def deploy_agent(self, manifest_path):
        return {"error": 503, "message": "service unavailable"}


class SuccessfulDeployClient:
    def deploy_agent(self, manifest_path):
        return {"deployment_id": "dep-123"}


def test_deploy_handler_returns_nonzero_when_backend_unreachable(tmp_path):
    manifest = tmp_path / "agent.yaml"
    manifest.write_text("name: demo\n")
    out = StringIO()
    err = StringIO()

    code = handle_deploy(
        type("Args", (), {"manifest": str(manifest)})(),
        out,
        err,
        client_factory=UnreachableDeployClient,
    )

    assert code == 1
    assert out.getvalue() == ""
    assert "orchestrator unavailable" in err.getvalue()


def test_deploy_handler_returns_nonzero_on_backend_error(tmp_path):
    manifest = tmp_path / "agent.yaml"
    manifest.write_text("name: demo\n")
    out = StringIO()
    err = StringIO()

    code = handle_deploy(
        type("Args", (), {"manifest": str(manifest)})(),
        out,
        err,
        client_factory=ErrorDeployClient,
    )

    assert code == 1
    assert "service unavailable" in err.getvalue()


def test_deploy_handler_returns_two_for_missing_manifest(tmp_path):
    out = StringIO()
    err = StringIO()

    code = handle_deploy(
        type("Args", (), {"manifest": str(tmp_path / "missing.yaml")})(),
        out,
        err,
        client_factory=SuccessfulDeployClient,
    )

    assert code == 2
    assert "manifest not found" in err.getvalue()


def test_cli_propagates_deploy_failure_exit_code(tmp_path):
    manifest = tmp_path / "agent.yaml"
    manifest.write_text("name: demo\n")
    out = StringIO()
    err = StringIO()

    code = cli(
        ["deploy", str(manifest)],
        out=out,
        err=err,
        client_factory=UnreachableDeployClient,
    )

    assert code == 1
    assert "orchestrator unavailable" in err.getvalue()
