import hashlib
import json

import pytest

from src.common.artifact_cache import ArtifactCacheError, ArtifactDownloadCache


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_cache_hit_verifies_digest_before_reuse(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)
    content = b"approved artifact"
    calls = []

    first = cache.get_or_download(
        "model.tar",
        f"sha256:{digest(content)}",
        lambda path: path.write_bytes(content),
    )
    second = cache.get_or_download(
        "model.tar",
        digest(content),
        lambda path: calls.append(path) or path.write_bytes(b"unexpected"),
    )

    assert first.cache_hit is False
    assert second.cache_hit is True
    assert first.path == second.path
    assert second.path.read_bytes() == content
    assert calls == []


def test_partial_cache_file_is_evicted_and_redownloaded(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)
    content = b"complete artifact payload"
    first = cache.get_or_download(
        "model.tar",
        digest(content),
        lambda path: path.write_bytes(content),
    )
    first.path.write_bytes(content[:8])
    calls = []

    repaired = cache.get_or_download(
        "model.tar",
        digest(content),
        lambda path: calls.append(path) or path.write_bytes(content),
    )

    assert repaired.cache_hit is False
    assert repaired.path == first.path
    assert repaired.path.read_bytes() == content
    assert len(calls) == 1


def test_digest_mismatch_is_evicted_and_redownloaded(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)
    old_content = b"old artifact"
    new_content = b"new artifact"
    old = cache.get_or_download(
        "model.tar",
        digest(old_content),
        lambda path: path.write_bytes(old_content),
    )
    old.path.write_bytes(b"tampered artifact")

    repaired = cache.get_or_download(
        "model.tar",
        digest(new_content),
        lambda path: path.write_bytes(new_content),
    )

    assert repaired.cache_hit is False
    assert repaired.path == old.path
    assert repaired.path.read_bytes() == new_content


def test_metadata_digest_mismatch_is_redownloaded(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)
    content = b"artifact payload"
    first = cache.get_or_download(
        "model.tar",
        digest(content),
        lambda path: path.write_bytes(content),
    )
    metadata_path = next(
        path for path in tmp_path.iterdir() if path.suffix == ".json"
    )
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["digest"] = digest(b"other")
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    calls = []

    repaired = cache.get_or_download(
        "model.tar",
        digest(content),
        lambda path: calls.append(path) or path.write_bytes(content),
    )

    assert repaired.cache_hit is False
    assert repaired.path == first.path
    assert len(calls) == 1


def test_bad_redownload_digest_leaves_no_cache_entry(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)

    with pytest.raises(ArtifactCacheError, match="digest mismatch"):
        cache.get_or_download(
            "model.tar",
            digest(b"expected"),
            lambda path: path.write_bytes(b"wrong"),
        )

    assert list(tmp_path.iterdir()) == []


def test_downloader_exception_cleans_temporary_file(tmp_path):
    cache = ArtifactDownloadCache(tmp_path)

    def fail(path):
        path.write_bytes(b"partial")
        raise RuntimeError("download failed")

    with pytest.raises(RuntimeError, match="download failed"):
        cache.get_or_download("model.tar", digest(b"expected"), fail)

    assert list(tmp_path.iterdir()) == []
