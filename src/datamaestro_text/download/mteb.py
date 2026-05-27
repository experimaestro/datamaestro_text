"""MTEB benchmark cache resolver/downloader (offline-friendly).

MTEB tasks load their data internally via ``datasets.load_dataset`` — and, for
retrieval tasks, ``get_dataset_config_names`` — keyed by an HF *repo id*; calls
we cannot intercept. To run an MTEB evaluation on an **offline** compute node
(e.g. an air-gapped SLURM node), every dataset must already be present locally,
and *all resolution/downloading must happen earlier, on a frontend node that
has network*.

This module implements that split:

* On the **frontend**, during experiment setup, :class:`MTEBBenchmarkDownloader`
  resolves each task's dataset and records the decision in
  ``resolution.json`` (next to the resource):

  1. If the dataset is in the local ``DATAMAESTRO_HF_DATASETS_CACHE`` mirror
     (layout ``<root>/<repo_id>/``, looked up via :func:`redirect_to_mirror`),
     record that directory.
  2. Otherwise ``snapshot_download`` the dataset repo (at its pinned revision)
     into the shared HF cache — a no-op when already cached — and record "load
     by repo id". A snapshot is enough: the offline node's
     ``get_dataset_config_names`` + load read the repo from the hub cache, so we
     avoid loading corpora / building arrow on the frontend.

* On the **node**, the evaluation reads ``resolution.json`` and replays it with
  :func:`apply_resolution` (no re-resolution, so the node needs neither network
  nor ``DATAMAESTRO_HF_DATASETS_CACHE``): mirror datasets are pointed at their
  local directory; the rest load by repo id from the shared HF cache, offline.

Where ``resolution.json`` lives / how it reaches the node:

  ``_download`` writes it into the resource folder — the dataset's ``path``
  (e.g. ``<datamaestro-data>/text/org/mteb/<benchmark>/cache/data/``). It
  reaches the node through the ``benchmark_cache: Param[MTEBBenchmarkCache]``
  dependency, **not** via env vars: ``MTEBBenchmarkCache.path`` is that absolute
  shared-filesystem path (recorded in the task's ``params.json``), so the eval
  reads ``benchmark_cache.path / "resolution.json"`` straight off the shared
  filesystem. experimaestro's dependency ordering guarantees the prepare ran
  (and wrote the file) before the task executes.

Requirements (the load-bearing assumptions):

* The datamaestro **data dir is on a filesystem shared** between the frontend
  and the compute node (so the resource folder + ``resolution.json`` are
  readable on the node) — the usual condition for consuming any datamaestro
  dataset on a node.
* The frontend and the node **share the HF cache** — i.e. ``HF_HOME`` resolves
  to the same shared filesystem path in both — and likewise the mirror
  filesystem. The frontend writes; the node only reads.
* The frontend prepare runs **where there is network** (it downloads anything
  not already mirrored/cached). With datamaestro datasets being ``Prepare``
  configurations, this happens in the driver during ``run-experiment`` /
  ``--run-mode prepare``.

See also the "HF Hub mirroring" section of the datamaestro download docs for
the generic ``hf_resolver`` mechanism this builds on.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Iterable

from datamaestro.download import FolderResource

logger = logging.getLogger(__name__)

RESOLUTION_FILENAME = "resolution.json"
"""Name of the per-benchmark file recording each task's frontend resolution
(task name → local mirror directory, or ``None`` to load by repo id)."""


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
    place. Used on the frontend by :class:`MTEBBenchmarkDownloader`; the
    offline node replays the recorded decision via :func:`apply_resolution`
    rather than calling this again.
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
            ds["path"] = str(mirror)
            # A revision is meaningless once we load from a local directory —
            # but mteb reads ``dataset["revision"]`` unconditionally, so keep
            # the key and null it rather than deleting it.
            if "revision" in ds:
                ds["revision"] = None
            logger.info(
                "[mteb] %r resolved via local mirror (%s): %s",
                repo_id,
                type(resolver).__name__,
                mirror,
            )
            return True
    logger.debug("[mteb] %r: no hf_resolver mirror", repo_id)
    return False


def apply_resolution(task, resolution: dict) -> None:
    """Replay a frontend-recorded resolution onto a freshly-loaded task.

    ``resolution`` maps task name → local mirror directory (or ``None`` to load
    by repo id from the shared HF cache). For a mirror entry we rewrite the
    task's dataset path to that directory (and null the now-meaningless
    revision) so mteb reads it locally and offline; non-mirror tasks are left
    untouched. This needs no network and no ``hf_resolver`` lookup on the node.
    """
    path = resolution.get(task.metadata.name)
    if not path:
        return
    ds = getattr(task.metadata, "dataset", None)
    if isinstance(ds, dict):
        ds["path"] = str(path)
        if "revision" in ds:
            ds["revision"] = None


class MTEBBenchmarkDownloader(FolderResource):
    """Resolve the HF datasets backing a list of MTEB task names (frontend).

    Runs during experiment setup on a frontend node with network. For each
    task it either finds the dataset in the ``DATAMAESTRO_HF_DATASETS_CACHE``
    mirror or ensures its repo is in the shared HF cache via ``snapshot_download``
    at the task's pinned revision (the whole repo, so a retrieval task such as
    ArguAna gets its ``corpus`` / ``queries`` / qrels, not just the default
    config). The per-task decision is written to ``resolution.json`` so the
    offline evaluation can replay it (see module docstring and
    :func:`apply_resolution`).

    The resource folder itself holds only ``resolution.json``; the actual data
    lives in the mirror or the shared HF cache.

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

    def _download(self, destination: Path) -> None:
        try:
            import mteb
        except ModuleNotFoundError:
            logger.error("the mteb library is not installed")
            raise
        try:
            from huggingface_hub import snapshot_download
        except ModuleNotFoundError:
            logger.error("the huggingface_hub library is not installed")
            raise

        destination.mkdir(parents=True, exist_ok=True)

        # Frontend resolution: for each task, prefer the local mirror, else make
        # sure the dataset's repo is present in the shared HF cache. We use a
        # lightweight snapshot_download (a no-op when already cached) rather than
        # task.load_data() — fetching the raw repo at its pinned revision is all
        # the offline node needs (its get_dataset_config_names + load read it
        # from the hub cache); we avoid loading corpora / building arrow here.
        # Record the per-task decision; the offline node replays it
        # (apply_resolution) without re-resolving or touching the network.
        resolution: dict[str, str | None] = {}
        logger.info(
            "Resolving %d MTEB task datasets (recording into %s/%s)",
            len(self.task_names),
            destination,
            RESOLUTION_FILENAME,
        )
        for name in self.task_names:
            try:
                task = mteb.get_task(name)
            except Exception:  # noqa: BLE001
                logger.exception("Cannot resolve mteb task %r; skipping", name)
                continue
            if redirect_to_mirror(task):
                # In the DATAMAESTRO_HF_DATASETS_CACHE mirror — record its path.
                resolution[name] = task.metadata.dataset["path"]
            else:
                # Not mirrored — ensure the repo is in the (shared) HF cache so
                # the offline node can load it by repo id.
                ds = task.metadata.dataset
                repo_id = ds.get("path") if isinstance(ds, dict) else None
                revision = ds.get("revision") if isinstance(ds, dict) else None
                if not repo_id:
                    logger.warning("task %s has no dataset path; skipping", name)
                    continue
                logger.info("Ensuring %s (%s) is in the HF cache", name, repo_id)
                try:
                    snapshot_download(
                        repo_id=repo_id, repo_type="dataset", revision=revision
                    )
                    resolution[name] = None
                except Exception:  # noqa: BLE001
                    logger.exception("Failed to fetch %s; continuing", name)

        (destination / RESOLUTION_FILENAME).write_text(
            json.dumps(resolution, indent=2)
        )
        logger.info(
            "Wrote %s (%d mirror, %d HF-cache)",
            destination / RESOLUTION_FILENAME,
            sum(1 for v in resolution.values() if v),
            sum(1 for v in resolution.values() if not v),
        )
