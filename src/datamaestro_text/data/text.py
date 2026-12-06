from typing import Iterator, Optional
from experimaestro import Param, field
from datamaestro.data import Base, Folder, File
from datamaestro.data.ml import Supervised


class TrainingText(Supervised):
    """ "A dataset used for training with a train and a test"""

    train: Param[Base]
    test: Param[Optional[Base]] = field(default=None, ignore_default=True)
    validation: Param[Optional[Base]] = field(default=None, ignore_default=True)


class TextFolder(Folder):
    "A folder composed of texts"

    pass


class TextFile(File):
    """A file composed of texts"""

    pass


class MTEBBenchmark(Folder):
    """A chosen list of MTEB tasks plus a folder of their pre-fetched data.

    Names the tasks to evaluate (:attr:`task_names`, run via
    :func:`mteb.get_task`) and points at the resource folder where the
    companion :class:`~datamaestro_text.download.mteb.MTEBBenchmarkDownloader`
    resolved/snapshotted their datasets (:attr:`path`), so the evaluation runs
    locally without network access.

    Attributes:
        task_names: List of mteb task names (e.g.
            ``["STS12", "STS13", ...]``) covered by this benchmark.
    """

    task_names: Param[list[str]]


class StreamingTextIterator:
    """A resumable iterator over a streaming corpus's ``"text"`` records.

    Beyond the iterator protocol it exposes :meth:`state_dict` /
    :meth:`load_state_dict` — the contract recognised by torchdata's
    ``StatefulDataLoader`` (a ``runtime_checkable`` *Stateful* protocol).
    When present, the loader restores position from the state instead of
    "naively fast-forwarding" by replaying every consumed record.

    The base class only fixes the *interface*; each
    :class:`StreamingTextDataset` subclass returns the iterator best suited
    to its on-disk layout (see :meth:`StreamingTextDataset.text_iterator`).
    Implementations capture position at **shard granularity**: on resume,
    shards already fully consumed are never reopened — only the
    partially-read shard is re-scanned up to the saved offset, since the
    compressed shards are not randomly seekable mid-file.
    """

    def __iter__(self) -> "StreamingTextIterator":
        return self

    def __next__(self) -> str:
        raise NotImplementedError

    def state_dict(self) -> dict:
        """Return an opaque, picklable snapshot of the read position."""
        raise NotImplementedError

    def load_state_dict(self, state: dict) -> None:
        """Restore a position previously returned by :meth:`state_dict`.

        Must be called before iteration starts (the position is applied
        lazily on the next :meth:`__next__`)."""
        raise NotImplementedError


class StreamingTextDataset(Folder):
    """A text corpus organised for streaming consumption.

    The directory holds one or more ``.jsonl.tar.gz`` shards. Each shard
    decompresses to a JSONL file whose lines are JSON objects with a
    ``"text"`` field carrying a single text record (a document or a
    fixed-length chunk, depending on how the corpus was prepared).

    Subclass and override :meth:`text_iterator` if a different on-disk
    format is needed (see :class:`ParquetStreamingTextDataset` for the
    parquet case used by FineWeb / FineWeb-Edu). The default
    implementation has only stdlib dependencies (``json`` + ``tarfile``).
    """

    def text_iterator(self) -> StreamingTextIterator:
        """Return a resumable iterator over the corpus text records.

        Subclasses override this with the iterator matching their format;
        :meth:`iter_text` is the position-agnostic convenience built on top.
        """
        return _JsonlTarStreamIterator(self.path)

    def iter_text(self) -> Iterator[str]:
        """Stream the ``"text"`` field across all shards (no resume state)."""
        return iter(self.text_iterator())


class _JsonlTarStreamIterator(StreamingTextIterator):
    """``.jsonl.tar.gz`` implementation of :class:`StreamingTextIterator`.

    State is ``{"shard": i, "offset": n}``: ``shard`` indexes the sorted
    shard list and ``offset`` counts the ``"text"`` records already yielded
    from that shard. Resuming skips shards ``< shard`` entirely (never
    opened) and replays the first ``offset`` records of shard ``shard``
    (gzip/tar are not seekable mid-file, so that one shard is re-scanned).
    """

    def __init__(self, path):
        self._shards = sorted(path.glob("**/*.jsonl.tar.gz"))
        self._shard = 0
        self._offset = 0
        self._gen = None

    def __next__(self) -> str:
        if self._gen is None:
            self._gen = self._scan(self._shard, self._offset)
        return next(self._gen)

    def _scan(self, start_shard: int, start_offset: int):
        import json
        import tarfile

        for si in range(start_shard, len(self._shards)):
            self._shard = si
            skip = start_offset if si == start_shard else 0
            self._offset = skip
            seen = 0
            with tarfile.open(self._shards[si], "r:gz") as tar:
                for member in tar:
                    if not member.isfile():
                        continue
                    fobj = tar.extractfile(member)
                    if fobj is None:
                        continue
                    for line in fobj:
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        text = record.get("text")
                        if not text:
                            continue
                        if seen < skip:
                            seen += 1  # replay (skip) a consumed record
                            continue
                        seen += 1
                        self._offset = seen
                        yield text

    def state_dict(self) -> dict:
        return {"shard": self._shard, "offset": self._offset}

    def load_state_dict(self, state: dict) -> None:
        self._shard = int(state.get("shard", 0))
        self._offset = int(state.get("offset", 0))
        self._gen = None  # re-scan from the restored position on next __next__


class ParquetStreamingTextDataset(StreamingTextDataset):
    """Streaming text corpus stored as parquet shards.

    Used by web-scale corpora that ship as parquet — most notably
    FineWeb / FineWeb-Edu. Each parquet file has a column (default
    ``"text"``) holding one text record per row.

    Streaming reads happen in row-batches via :mod:`pyarrow.parquet`,
    so memory usage is bounded by the batch size regardless of total
    file size.

    Attributes:
        text_column: Name of the parquet column carrying the text.
            Default ``"text"`` — matches FineWeb / FineWeb-Edu.
        batch_size: Rows per parquet batch (memory/throughput knob).
    """

    text_column: Param[str] = field(default="text", ignore_default=True)
    batch_size: Param[int] = field(default=10_000, ignore_default=True)

    def text_iterator(self) -> StreamingTextIterator:
        return _ParquetStreamIterator(self.path, self.text_column, self.batch_size)


class _ParquetStreamIterator(StreamingTextIterator):
    """Parquet implementation of :class:`StreamingTextIterator`.

    Same ``{"shard", "offset"}`` state as the jsonl iterator: consumed
    shards are skipped wholesale and the resume shard is re-read up to
    ``offset`` rows. (A finer optimisation would seek by parquet row group;
    skipping whole shards already avoids the bulk of the work.)
    """

    def __init__(self, path, text_column: str, batch_size: int):
        self._shards = sorted(path.glob("**/*.parquet"))
        self._text_column = text_column
        self._batch_size = batch_size
        self._shard = 0
        self._offset = 0
        self._gen = None

    def __next__(self) -> str:
        if self._gen is None:
            self._gen = self._scan(self._shard, self._offset)
        return next(self._gen)

    def _scan(self, start_shard: int, start_offset: int):
        import pyarrow.parquet as pq

        for si in range(start_shard, len(self._shards)):
            self._shard = si
            skip = start_offset if si == start_shard else 0
            self._offset = skip
            seen = 0
            pf = pq.ParquetFile(self._shards[si])
            for batch in pf.iter_batches(
                batch_size=self._batch_size,
                columns=[self._text_column],
            ):
                for text in batch.column(self._text_column).to_pylist():
                    if not text:
                        continue
                    if seen < skip:
                        seen += 1
                        continue
                    seen += 1
                    self._offset = seen
                    yield text

    def state_dict(self) -> dict:
        return {"shard": self._shard, "offset": self._offset}

    def load_state_dict(self, state: dict) -> None:
        self._shard = int(state.get("shard", 0))
        self._offset = int(state.get("offset", 0))
        self._gen = None
