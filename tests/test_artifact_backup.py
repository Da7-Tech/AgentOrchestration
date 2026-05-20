import gzip

from src.storage.artifacts import (
    sha256_digest,
    validate_compressed_artifact_backups,
)


def compressed_record(artifact_id, payload):
    return {
        "artifact_id": artifact_id,
        "compression": "gzip",
        "compressed_payload": gzip.compress(payload),
        "digest": sha256_digest(payload),
    }


def test_validate_compressed_artifact_restore_matches_metadata_digest():
    result = validate_compressed_artifact_backups([
        compressed_record("task-log", b"restored task log"),
    ])

    assert result.passed is True
    assert result.sampled == 1
    assert result.restored == 1
    assert result.failures == []


def test_decompression_failure_marks_backup_validation_failed():
    result = validate_compressed_artifact_backups([
        {
            "artifact_id": "corrupt",
            "compression": "gzip",
            "compressed_payload": b"not gzip",
            "digest": sha256_digest(b"expected"),
        }
    ])

    assert result.passed is False
    assert result.restored == 0
    assert result.failures[0].artifact_id == "corrupt"
    assert result.failures[0].reason == "restore_failed"


def test_digest_mismatch_marks_sample_failed():
    record = compressed_record("mismatch", b"actual")
    record["digest"] = sha256_digest(b"expected")

    result = validate_compressed_artifact_backups([record])

    assert result.passed is False
    assert result.restored == 1
    assert result.failures[0].reason == "digest_mismatch"


def test_downloaded_sample_is_restored_before_digest_comparison():
    payload = b"downloaded artifact"
    record = {
        "artifact_id": "remote",
        "compression": "gzip",
        "storage_key": "backups/remote.gz",
        "digest": sha256_digest(payload),
    }

    result = validate_compressed_artifact_backups(
        [record],
        downloader=lambda _: gzip.compress(payload),
    )

    assert result.passed is True
    assert result.restored == 1


def test_sample_size_limits_restore_checks():
    records = [
        compressed_record("first", b"first"),
        {
            "artifact_id": "second",
            "compression": "gzip",
            "compressed_payload": b"bad",
            "digest": sha256_digest(b"second"),
        },
    ]

    result = validate_compressed_artifact_backups(records, sample_size=1)

    assert result.passed is True
    assert result.sampled == 1
