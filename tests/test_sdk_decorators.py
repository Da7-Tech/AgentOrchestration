import pytest

from src.sdk.decorators import agent


def test_agent_accepts_semantic_version_metadata():
    @agent(
        name="billing-worker",
        version="2.4.1-alpha.1+build.7",
        description="Processes billing events",
    )
    class BillingWorker:
        pass

    assert BillingWorker.__agent_config__ == {
        "name": "billing-worker",
        "version": "2.4.1-alpha.1+build.7",
        "description": "Processes billing events",
    }


@pytest.mark.parametrize(
    "version",
    [
        "1",
        "1.0",
        "1.0.0.0",
        "01.0.0",
        "1.02.0",
        "1.0.beta",
        "latest",
        "",
    ],
)
def test_agent_rejects_malformed_version_metadata(version):
    with pytest.raises(ValueError, match="MAJOR.MINOR.PATCH"):
        agent(name="bad-worker", version=version)


def test_agent_rejects_non_string_version_metadata():
    with pytest.raises(ValueError, match="must be a string"):
        agent(name="bad-worker", version=1)
