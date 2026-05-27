"""Tests for :func:`datamaestro_text.download.mteb.redirect_to_mirror`.

Hermetic: drives the built-in env-var ``hf_resolver`` via
``DATAMAESTRO_HF_DATASETS_CACHE`` and a fake task object — no mteb / network.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from datamaestro_text.download.mteb import (
    _with_retries,
    apply_resolution,
    redirect_to_mirror,
)


def _task(repo_id: str, revision: str | None = "abc123", name: str = "Task"):
    dataset = {"path": repo_id}
    if revision is not None:
        dataset["revision"] = revision
    return SimpleNamespace(metadata=SimpleNamespace(name=name, dataset=dataset))


def test_redirects_to_mirror_when_present(tmp_path: Path, monkeypatch):
    mirror_root = tmp_path / "hf_datasets"
    (mirror_root / "mteb" / "arguana").mkdir(parents=True)
    monkeypatch.setenv("DATAMAESTRO_HF_DATASETS_CACHE", str(mirror_root))

    task = _task("mteb/arguana")
    assert redirect_to_mirror(task) is True

    # Only the path is rewritten to the mirror directory; the revision is kept
    # (datasets ignores it for a local load, and mteb still reports it).
    assert task.metadata.dataset["path"] == str(mirror_root / "mteb" / "arguana")
    assert task.metadata.dataset["revision"] == "abc123"


def test_no_redirect_when_absent(tmp_path: Path, monkeypatch):
    # Mirror configured but does not contain the requested repo.
    monkeypatch.setenv("DATAMAESTRO_HF_DATASETS_CACHE", str(tmp_path / "empty"))

    task = _task("mteb/arguana")
    assert redirect_to_mirror(task) is False
    # Untouched → normal HF resolution by repo id.
    assert task.metadata.dataset["path"] == "mteb/arguana"
    assert task.metadata.dataset["revision"] == "abc123"


def test_no_redirect_when_env_unset(monkeypatch):
    monkeypatch.delenv("DATAMAESTRO_HF_DATASETS_CACHE", raising=False)

    task = _task("mteb/sts12-sts")
    assert redirect_to_mirror(task) is False
    assert task.metadata.dataset["path"] == "mteb/sts12-sts"


def test_apply_resolution_absolute_mirror_path_used_as_is():
    # An absolute entry (a mirror directory) is used verbatim; base ignored.
    # Revision is preserved (mteb's TaskResult requires a string revision).
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {"ArguAna": "/mirror/mteb/arguana"}, base="/resource")
    assert task.metadata.dataset["path"] == "/mirror/mteb/arguana"
    assert task.metadata.dataset["revision"] == "abc123"


def test_apply_resolution_relative_path_joined_to_base():
    # A relative entry (a snapshot in the resource folder) resolves against base.
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {"ArguAna": "mteb/arguana"}, base="/resource/cache/data")
    assert task.metadata.dataset["path"] == "/resource/cache/data/mteb/arguana"
    assert task.metadata.dataset["revision"] == "abc123"


def test_apply_resolution_missing_entry_left_untouched():
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {}, base="/resource")  # task absent from resolution
    assert task.metadata.dataset["path"] == "mteb/arguana"
    assert task.metadata.dataset["revision"] == "abc123"


def _http_error(status: int):
    from huggingface_hub.errors import HfHubHTTPError

    response = SimpleNamespace(status_code=status, headers={}, request=None)
    return HfHubHTTPError("boom", response=response)


def test_with_retries_succeeds_after_transient_429():
    calls = {"n": 0}
    waited: list[float] = []

    def op():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _http_error(429)
        return "ok"

    out = _with_retries(op, what="x", base_delay=1.0, sleep=waited.append)
    assert out == "ok"
    assert calls["n"] == 3
    assert waited == [1.0, 2.0]  # exponential backoff between the 3 attempts


def test_with_retries_reraises_non_transient():
    def op():
        raise _http_error(404)

    with pytest.raises(Exception):
        _with_retries(op, what="x", sleep=lambda _s: None)


def test_with_retries_gives_up_after_last_attempt():
    def op():
        raise _http_error(429)

    with pytest.raises(Exception):
        _with_retries(op, what="x", retries=2, base_delay=0.0, sleep=lambda _s: None)


def test_warn_if_outdated(caplog):
    import logging

    pytest.importorskip("mteb")
    from datamaestro_text.download.mteb import benchmark_task_names, warn_if_outdated

    current = benchmark_task_names("MTEB(eng, v2)")
    # The current (resolved) list is up to date → no warning.
    with caplog.at_level(logging.WARNING, logger="datamaestro_text.download.mteb"):
        warn_if_outdated(current, "MTEB(eng, v2)")
    assert "out of date" not in caplog.text
    # A drifted list (a task missing) → warning.
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="datamaestro_text.download.mteb"):
        warn_if_outdated(current[:-1], "MTEB(eng, v2)")
    assert "out of date" in caplog.text


def test_with_retries_retries_local_entry_not_found():
    # snapshot_download collapses a per-file 429 into LocalEntryNotFoundError;
    # it must be treated as transient.
    from huggingface_hub.errors import LocalEntryNotFoundError

    calls = {"n": 0}

    def op():
        calls["n"] += 1
        if calls["n"] < 2:
            raise LocalEntryNotFoundError("rate limited HEAD")
        return "ok"

    assert _with_retries(op, what="x", base_delay=0.0, sleep=lambda _s: None) == "ok"
    assert calls["n"] == 2
