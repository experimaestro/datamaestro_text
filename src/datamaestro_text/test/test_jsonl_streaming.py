"""Tests for :class:`datamaestro_text.data.text.StreamingTextDataset`
(``.jsonl.tar.gz``) including its resumable :meth:`text_iterator`.
"""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

from datamaestro_text.data.text import StreamingTextDataset


def _write_shard(path: Path, texts: list[str]) -> None:
    """Write a ``.jsonl.tar.gz`` shard holding one JSONL member."""
    payload = ("\n".join(json.dumps({"text": t}) for t in texts) + "\n").encode()
    with tarfile.open(path, "w:gz") as tar:
        info = tarfile.TarInfo(name="data.jsonl")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))


def _ds(tmp_path: Path, ds_id: str) -> StreamingTextDataset:
    return StreamingTextDataset.C(id=ds_id, path=tmp_path).instance()


def test_iter_text_concatenates_shards_in_sorted_order(tmp_path: Path):
    _write_shard(tmp_path / "b.jsonl.tar.gz", ["beta-1", "beta-2"])
    _write_shard(tmp_path / "a.jsonl.tar.gz", ["alpha-1", "alpha-2"])

    ds = _ds(tmp_path, "test.jsonl.order")
    assert list(ds.iter_text()) == ["alpha-1", "alpha-2", "beta-1", "beta-2"]


def test_empty_and_malformed_records_skipped(tmp_path: Path):
    payload = b'{"text": "hello"}\nnot-json\n{"text": ""}\n{"text": "world"}\n'
    with tarfile.open(tmp_path / "s.jsonl.tar.gz", "w:gz") as tar:
        info = tarfile.TarInfo("data.jsonl")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    ds = _ds(tmp_path, "test.jsonl.skip")
    assert list(ds.iter_text()) == ["hello", "world"]


def test_resume_matches_uninterrupted(tmp_path: Path):
    _write_shard(tmp_path / "a.jsonl.tar.gz", [f"a{i}" for i in range(5)])
    _write_shard(tmp_path / "b.jsonl.tar.gz", [f"b{i}" for i in range(5)])
    ds = _ds(tmp_path, "test.jsonl.resume")
    full = list(ds.iter_text())

    # Snapshot at several points: mid-first-shard, exact shard boundary,
    # mid-second-shard. Resuming a fresh iterator from the snapshot must
    # reproduce the exact remaining stream.
    for cut in (1, 3, 5, 7):
        it = ds.text_iterator()
        head = [next(it) for _ in range(cut)]
        state = it.state_dict()

        it2 = ds.text_iterator()
        it2.load_state_dict(state)
        assert head + list(it2) == full, f"cut={cut}"


def test_consumed_shards_not_reopened(tmp_path: Path):
    """Once iteration is at least one record into shard *b*, resuming must
    not reopen the fully-consumed shard *a* — that's the whole point of
    shard-granular state."""
    _write_shard(tmp_path / "a.jsonl.tar.gz", ["a0", "a1", "a2"])
    _write_shard(tmp_path / "b.jsonl.tar.gz", ["b0", "b1", "b2"])
    ds = _ds(tmp_path, "test.jsonl.noreopen")

    it = ds.text_iterator()
    assert [next(it) for _ in range(4)] == ["a0", "a1", "a2", "b0"]
    state = it.state_dict()  # shard=1 (b), offset=1

    # Corrupt the consumed first shard *in place* (same filename, so the
    # sorted shard list / indices are unchanged). A correct resume skips
    # shard 0 entirely and never opens this corrupted file.
    (tmp_path / "a.jsonl.tar.gz").write_bytes(b"not a tarball")

    it2 = ds.text_iterator()
    it2.load_state_dict(state)
    assert list(it2) == ["b1", "b2"]
