import pytest

from src.common.image_publish import (
    ContainerImageReference,
    DigestPublishGate,
    ImagePublishError,
    ScanApprovalRegistry,
)


def test_rejects_tag_only_references_before_signing():
    approvals = ScanApprovalRegistry()
    signed = []
    gate = DigestPublishGate(approvals, signer=signed.append)

    with pytest.raises(ImagePublishError):
        gate.sign("registry.example.com/team/agent:latest")

    assert signed == []


def test_refuses_to_sign_unapproved_digest():
    approvals = ScanApprovalRegistry()
    signed = []
    gate = DigestPublishGate(approvals, signer=signed.append)

    with pytest.raises(ImagePublishError):
        gate.sign("registry.example.com/team/agent@sha256:abc123")

    assert signed == []


def test_signs_only_digest_reference_after_scan_approval():
    approvals = ScanApprovalRegistry()
    approvals.approve("registry.example.com/team/agent@sha256:abc123")
    signed = []
    gate = DigestPublishGate(
        approvals,
        signer=lambda digest_reference: (
            signed.append(digest_reference) or "sig"
        ),
    )

    signature = gate.sign(
        "registry.example.com/team/agent:release@sha256:abc123"
    )

    assert (
        signature.digest_reference
        == "registry.example.com/team/agent@sha256:abc123"
    )
    assert signature.signature == "sig"
    assert signed == ["registry.example.com/team/agent@sha256:abc123"]


def test_promotion_fails_without_scan_approval():
    approvals = ScanApprovalRegistry()
    promoted = []
    gate = DigestPublishGate(
        approvals,
        signer=lambda digest_reference: f"sig:{digest_reference}",
        promoter=lambda digest_reference, tag: promoted.append(
            (digest_reference, tag)
        ),
    )

    with pytest.raises(ImagePublishError):
        gate.promote("registry.example.com/team/agent@sha256:abc123", "stable")

    assert promoted == []


def test_promotion_signs_approved_digest_before_publishing_tag():
    approvals = ScanApprovalRegistry()
    approvals.approve(
        "registry.example.com/team/agent:scan-candidate@sha256:abc123"
    )
    calls = []
    gate = DigestPublishGate(
        approvals,
        signer=lambda digest_reference: calls.append(
            ("sign", digest_reference)
        ) or "sig",
        promoter=lambda digest_reference, tag: calls.append(
            ("promote", digest_reference, tag)
        ),
    )

    promoted_digest = gate.promote(
        "registry.example.com/team/agent:latest@sha256:abc123",
        "stable",
    )

    assert promoted_digest == "registry.example.com/team/agent@sha256:abc123"
    assert calls == [
        ("sign", "registry.example.com/team/agent@sha256:abc123"),
        (
            "promote",
            "registry.example.com/team/agent@sha256:abc123",
            "stable",
        ),
    ]


def test_changed_retry_tag_cannot_change_the_signed_subject():
    approvals = ScanApprovalRegistry()
    approvals.approve(
        "registry.example.com/team/agent:retry-one@sha256:abc123"
    )
    signed = []
    gate = DigestPublishGate(
        approvals,
        signer=lambda digest_reference: (
            signed.append(digest_reference) or "sig"
        ),
    )

    gate.sign("registry.example.com/team/agent:retry-two@sha256:abc123")

    assert signed == ["registry.example.com/team/agent@sha256:abc123"]


def test_preserves_registry_ports_when_normalizing_references():
    image = ContainerImageReference.parse(
        "registry.example.com:5000/team/agent:canary@sha256:abc123"
    )

    assert image.repository == "registry.example.com:5000/team/agent"
    assert image.tag == "canary"
    assert (
        image.digest_reference
        == "registry.example.com:5000/team/agent@sha256:abc123"
    )
