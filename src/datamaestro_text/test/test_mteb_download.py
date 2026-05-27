"""Tests for :func:`datamaestro_text.download.mteb.redirect_to_mirror`.

Hermetic: drives the built-in env-var ``hf_resolver`` via
``DATAMAESTRO_HF_DATASETS_CACHE`` and a fake task object — no mteb / network.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from datamaestro_text.download.mteb import apply_resolution, redirect_to_mirror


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

    # Path rewritten to the mirror directory; revision nulled (meaningless for
    # a local path) but kept, since mteb reads dataset["revision"].
    assert task.metadata.dataset["path"] == str(mirror_root / "mteb" / "arguana")
    assert task.metadata.dataset["revision"] is None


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
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {"ArguAna": "/mirror/mteb/arguana"}, base="/resource")
    assert task.metadata.dataset["path"] == "/mirror/mteb/arguana"
    assert task.metadata.dataset["revision"] is None


def test_apply_resolution_relative_path_joined_to_base():
    # A relative entry (a snapshot in the resource folder) resolves against base.
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {"ArguAna": "mteb/arguana"}, base="/resource/cache/data")
    assert task.metadata.dataset["path"] == "/resource/cache/data/mteb/arguana"
    assert task.metadata.dataset["revision"] is None


def test_apply_resolution_missing_entry_left_untouched():
    task = _task("mteb/arguana", name="ArguAna")
    apply_resolution(task, {}, base="/resource")  # task absent from resolution
    assert task.metadata.dataset["path"] == "mteb/arguana"
    assert task.metadata.dataset["revision"] == "abc123"
