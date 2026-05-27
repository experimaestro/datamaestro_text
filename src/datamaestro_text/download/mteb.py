"""MTEB benchmark cache resolver/downloader (offline-friendly).

MTEB tasks load their data internally via ``datasets.load_dataset`` — and, for
retrieval tasks, ``get_dataset_config_names`` — keyed by an HF *repo id*; calls
we cannot intercept. To run an MTEB evaluation on an **offline** compute node
(e.g. an air-gapped SLURM node), every dataset must already be present locally,
and *all resolution/downloading must happen earlier, on a frontend node that
has network*.

This module makes each task **self-contained**: the frontend records, in
``resolution.json``, a concrete local directory for every dataset, so the
offline node needs nothing but the resource folder — no HF cache, no
``HF_HOME``, no ``DATAMAESTRO_HF_DATASETS_CACHE``, no env vars at all.

* On the **frontend**, during experiment setup, :class:`MTEBBenchmarkDownloader`
  resolves each task's dataset:

  1. If it is in the local ``DATAMAESTRO_HF_DATASETS_CACHE`` mirror (layout
     ``<root>/<repo_id>/``, via :func:`redirect_to_mirror`), record that
     (absolute) directory.
  2. Otherwise ``snapshot_download`` the repo (pinned revision) **into the
     resource folder** and record the path *relative* to it (so it survives the
     transient→final move datamaestro performs). A snapshot is enough — the
     node's ``get_dataset_config_names`` + load read the repo straight from this
     directory.

* On the **node**, the evaluation reads ``resolution.json`` and replays it with
  :func:`apply_resolution`: every task's dataset path is rewritten to its local
  directory (mirror, or ``<resource>/<repo_id>``), so mteb loads from disk,
  offline. No re-resolution, no network, no cache lookup.

Where ``resolution.json`` lives / how it reaches the node:

  ``_download`` writes it (and the snapshots) into the resource folder — the
  dataset's ``path`` (e.g. ``<datamaestro-data>/text/org/mteb/<bench>/cache/data``).
  It reaches the node through the ``benchmark_cache: Param[MTEBBenchmarkCache]``
  dependency, **not** via env vars: ``MTEBBenchmarkCache.path`` is that absolute
  shared-filesystem path (recorded in the task's ``params.json``), and relative
  entries in ``resolution.json`` are resolved against it. experimaestro's
  dependency ordering guarantees the prepare ran before the task executes.

Requirements (the load-bearing assumptions):

* The datamaestro **data dir is on a filesystem shared** between the frontend
  and the compute node (so the resource folder — snapshots + ``resolution.json``
  — is readable on the node). This is the only sharing requirement.
* The frontend prepare runs **where there is network** (it downloads anything
  not already mirrored). With datamaestro datasets being ``Prepare``
  configurations, this happens in the driver during ``run-experiment`` /
  ``--run-mode prepare``.

See also the "HF Hub mirroring" section of the datamaestro download docs for
the generic ``hf_resolver`` mechanism this builds on.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Callable, Iterable, TypeVar

from datamaestro.download import FolderResource

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


def _transient_retry_after(exc: BaseException) -> float | None:
    """If ``exc`` is a transient HF Hub / network error, return the seconds to
    wait (``Retry-After`` header when present, else ``0.0``); otherwise ``None``.

    The HF Hub rate-limits resolve requests (e.g. 5000 / 5 min), which a
    file-heavy dataset snapshot trips. ``snapshot_download`` may surface that
    either as :class:`HfHubHTTPError` (429/5xx) directly, or — once a per-file
    HEAD is rate-limited and the file isn't cached — as
    :class:`LocalEntryNotFoundError`; both are treated as transient, as are raw
    connection/timeout errors.
    """
    from huggingface_hub.errors import HfHubHTTPError, LocalEntryNotFoundError

    if isinstance(exc, LocalEntryNotFoundError):
        return 0.0
    if isinstance(exc, HfHubHTTPError):
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
        if status == 429 or (status is not None and 500 <= status < 600):
            header = (
                response.headers.get("Retry-After") if response is not None else None
            )
            return float(header) if header and header.isdigit() else 0.0
        return None
    try:
        import requests

        if isinstance(
            exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)
        ):
            return 0.0
    except ModuleNotFoundError:  # pragma: no cover
        pass
    return None


def _with_retries(
    operation: Callable[[], _T],
    *,
    what: str,
    retries: int = 10,
    base_delay: float = 30.0,
    max_delay: float = 600.0,
    sleep: Callable[[float], None] = time.sleep,
) -> _T:
    """Run ``operation``, retrying transient HF Hub / network errors.

    Waits (``Retry-After`` when present, else exponential backoff capped at
    ``max_delay``) and retries up to ``retries`` times — a resumed snapshot
    skips already-downloaded files, and the rate-limit window resets while we
    wait, so progress accumulates. Non-transient errors, and a transient error
    after the last attempt, are re-raised — the caller must *not* swallow them
    (an incomplete prepare has to fail, not silently produce a broken cache).
    Authenticating (``HF_TOKEN`` / ``huggingface-cli login``) raises the rate
    limit and is the real fix for file-heavy datasets.
    """
    delay = base_delay
    for attempt in range(1, retries + 1):
        try:
            return operation()
        except Exception as e:  # noqa: BLE001
            retry_after = _transient_retry_after(e)
            if retry_after is None or attempt == retries:
                raise
            wait = retry_after if retry_after > 0 else delay
            logger.warning(
                "transient error for %s (%s) — attempt %d/%d, waiting %.0fs "
                "then retrying (consider HF_TOKEN for higher rate limits)",
                what,
                type(e).__name__,
                attempt,
                retries,
                wait,
            )
            sleep(wait)
            delay = min(delay * 2, max_delay)
    raise AssertionError("unreachable")  # pragma: no cover


RESOLUTION_FILENAME = "resolution.json"
"""Name of the per-benchmark file recording each task's resolved dataset
directory (absolute for a mirror, or relative to the resource folder for a
snapshot downloaded there)."""


def benchmark_task_names(benchmark_name: str) -> list[str]:
    """Task names of an mteb benchmark, with superseded tasks resolved forward.

    mteb marks some tasks as superseded by a newer version
    (``task.metadata.superseded_by`` — e.g. ``ClimateFEVERHardNegatives`` →
    ``ClimateFEVERHardNegatives.v2``); we follow that pointer (chained) so the
    result names the current variants. Used by :func:`warn_if_outdated` to check
    a hard-coded cache task list against the live benchmark.
    """
    import mteb

    resolved: list[str] = []
    for task in mteb.get_benchmark(benchmark_name).tasks:
        name = task.metadata.name
        nxt = getattr(task.metadata, "superseded_by", None)
        seen: set[str] = set()
        while nxt and nxt not in seen and nxt != name:
            seen.add(name)
            name = nxt
            try:
                nxt = getattr(mteb.get_task(name).metadata, "superseded_by", None)
            except Exception:  # noqa: BLE001
                nxt = None
        resolved.append(name)
    return resolved


def warn_if_outdated(task_names: Iterable[str], benchmark_name: str) -> None:
    """Warn (at WARNING level) if a hard-coded task list has drifted from mteb.

    The cache task lists are hard-coded so the identifier is under explicit
    control; this only *flags* when mteb has since added/removed tasks or
    introduced a new supersession, so the list can be updated deliberately (its
    identifier will change accordingly). Best-effort: any error checking against
    mteb is logged at DEBUG and ignored.
    """
    try:
        current = set(benchmark_task_names(benchmark_name))
    except Exception:  # noqa: BLE001
        logger.debug(
            "could not check %r task-list freshness", benchmark_name, exc_info=True
        )
        return
    pinned = set(task_names)
    if current != pinned:
        logger.warning(
            "Hard-coded %r task list is out of date vs mteb — missing %s, extra %s; "
            "update it (the cache identifier will change accordingly).",
            benchmark_name,
            sorted(current - pinned) or "none",
            sorted(pinned - current) or "none",
        )


def redirect_to_mirror(task) -> bool:
    """Point an MTEB task at a local dataset mirror when one is available.

    mteb loads a task's data internally keyed by the repo id recorded in
    ``task.metadata.dataset["path"]``. To make it read from a local mirror
    instead (an ``DATAMAESTRO_HF_DATASETS_CACHE`` directory laid out as
    ``<root>/<repo_id>/``), we rewrite that recorded path to the directory a
    registered ``hf_resolver`` returns; mteb's own
    ``load_dataset(<mirror_dir>, ...)`` then reads it locally and offline.

    Returns ``True`` if the task was redirected to a mirror, ``False`` if no
    resolver served it (the repo id is left untouched). Mutates ``task`` in
    place. Used on the frontend by :class:`MTEBBenchmarkDownloader`; the offline
    node replays the recorded decision via :func:`apply_resolution` rather than
    calling this again.
    """
    from datamaestro.helpers import get_helpers

    ds = getattr(task.metadata, "dataset", None)
    if not isinstance(ds, dict):
        return False
    repo_id = ds.get("path")
    if not repo_id:
        return False
    config = ds.get("name")
    for resolver in get_helpers("hf_resolver"):
        try:
            mirror = resolver.find_dataset(repo_id, config, None)
        except Exception:  # noqa: BLE001
            logger.exception(
                "hf_resolver %s.find_dataset raised; skipping",
                type(resolver).__name__,
            )
            continue
        if mirror is not None:
            # Rewrite only the path; keep ``revision`` — datasets ignores it for
            # a local-directory load, and mteb still reports it (TaskResult
            # requires a string ``dataset_revision``).
            ds["path"] = str(mirror)
            logger.info(
                "[mteb] %r resolved via local mirror (%s): %s",
                repo_id,
                type(resolver).__name__,
                mirror,
            )
            return True
    logger.debug("[mteb] %r: no hf_resolver mirror", repo_id)
    return False


def apply_resolution(task, resolution: dict, base=None) -> None:
    """Replay a frontend-recorded resolution onto a freshly-loaded task.

    ``resolution`` maps task name → its dataset directory. Entries are absolute
    (a mirror directory) or relative to the resource folder (a snapshot
    downloaded there) — relative ones are resolved against ``base`` (the
    ``MTEBBenchmarkCache.path``). We rewrite only the task's dataset path to that
    local directory so mteb reads it from disk, offline; ``revision`` is kept
    (datasets ignores it for a local-directory load, and mteb still reports it).
    Needs no network, no cache lookup, no ``hf_resolver``.
    """
    entry = resolution.get(task.metadata.name)
    if not entry:
        return
    path = Path(entry)
    if not path.is_absolute() and base is not None:
        path = Path(base) / path
    ds = getattr(task.metadata, "dataset", None)
    if isinstance(ds, dict):
        ds["path"] = str(path)


class MTEBBenchmarkDownloader(FolderResource):
    """Resolve the HF datasets backing a list of MTEB task names (frontend).

    Runs during experiment setup on a frontend node with network. For each task
    it either finds the dataset in the ``DATAMAESTRO_HF_DATASETS_CACHE`` mirror
    or ``snapshot_download``\\ s the repo (at its pinned revision — the whole
    repo, so a retrieval task such as ArguAna gets its ``corpus`` / ``queries``
    / qrels, not just the default config) **into the resource folder**. The
    resolved directory for each task is written to ``resolution.json`` so the
    offline evaluation replays it (see module docstring / :func:`apply_resolution`).

    The resource folder therefore holds the snapshots plus ``resolution.json``;
    the offline node needs nothing else.

    Concrete dataset definitions typically compute the name list from a
    benchmark identifier at module-load time, e.g.::

        import mteb
        _TASKS = [t.metadata.name for t in mteb.get_benchmark("MTEB(eng, v2)").tasks]

        @dataset(...)
        class Cache(Dataset):
            DATA = MTEBBenchmarkDownloader.apply("data", task_names=_TASKS)
            def config(self) -> MTEBBenchmarkCache:
                return MTEBBenchmarkCache.C(path=self.DATA.path, task_names=_TASKS)
    """

    def __init__(
        self,
        varname: str,
        task_names: Iterable[str],
        *,
        transient: bool = False,
    ):
        super().__init__(varname=varname, transient=transient)
        self.task_names = list(task_names)

    @property
    def can_recover(self) -> bool:
        # Keep the partial download on failure (datamaestro leaves transient_path
        # in place as PARTIAL) so a re-run resumes — snapshot_download skips
        # already-downloaded files. Essential for rate-limited, file-heavy
        # datasets that may need several passes to complete, and so one failed
        # dataset doesn't discard the snapshots already fetched for the others.
        return True

    def _download(self, destination: Path) -> None:
        try:
            import mteb
        except ModuleNotFoundError:
            logger.error("the mteb library is not installed")
            raise
        try:
            from huggingface_hub import snapshot_download
            from huggingface_hub.utils import (
                are_progress_bars_disabled,
                disable_progress_bars,
                enable_progress_bars,
            )
        except ModuleNotFoundError:
            logger.error("the huggingface_hub library is not installed")
            raise

        destination.mkdir(parents=True, exist_ok=True)

        # Frontend resolution → make every task self-contained under this
        # folder, recording its local directory in resolution.json. Mirror hits
        # are recorded as their absolute path; everything else is snapshotted
        # into the folder and recorded *relative* to it (so the path survives
        # the transient→final move datamaestro performs on the resource).
        resolution: dict[str, str] = {}
        logger.info(
            "Resolving %d MTEB task datasets into %s",
            len(self.task_names),
            destination,
        )
        # Per-task logging is enough; suppress huggingface_hub's per-file
        # progress bars (a file-heavy dataset prints thousands of them).
        progress_was_disabled = are_progress_bars_disabled()
        disable_progress_bars()
        try:
            # Fail loudly on any unresolved dataset: a silently-incomplete
            # resolution.json would only blow up later on the offline node.
            for name in self.task_names:
                try:
                    task = mteb.get_task(name)
                except Exception as e:  # noqa: BLE001
                    raise RuntimeError(f"Cannot resolve MTEB task {name!r}") from e
                if redirect_to_mirror(task):
                    resolution[name] = task.metadata.dataset["path"]  # absolute
                    continue
                ds = task.metadata.dataset
                repo_id = ds.get("path") if isinstance(ds, dict) else None
                revision = ds.get("revision") if isinstance(ds, dict) else None
                if not repo_id:
                    raise RuntimeError(f"MTEB task {name!r} has no dataset path")
                target = destination / repo_id
                logger.info("Downloading %s (%s) into %s", name, repo_id, target)
                _with_retries(
                    lambda repo_id=repo_id,
                    revision=revision,
                    target=target: snapshot_download(
                        repo_id=repo_id,
                        repo_type="dataset",
                        revision=revision,
                        local_dir=str(target),
                    ),
                    what=f"snapshot of {repo_id}",
                )
                resolution[name] = repo_id  # relative to the resource folder

            (destination / RESOLUTION_FILENAME).write_text(
                json.dumps(resolution, indent=2)
            )
            logger.info(
                "Wrote %s for %d/%d tasks",
                destination / RESOLUTION_FILENAME,
                len(resolution),
                len(self.task_names),
            )
        finally:
            if not progress_was_disabled:
                enable_progress_bars()
