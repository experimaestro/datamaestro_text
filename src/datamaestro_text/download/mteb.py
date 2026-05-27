"""MTEB benchmark cache downloader.

Materialises an HF datasets cache populated with the underlying HF
datasets for an explicit list of MTEB task names, so downstream
evaluation can run offline by pointing ``HF_DATASETS_CACHE`` at the
resulting directory.

The download (and the offline eval) are mirror-aware via
:func:`redirect_to_mirror`: when a host's ``DATAMAESTRO_HF_DATASETS_CACHE``
mirror holds a task's dataset, the data is read from the mirror instead of the
network; otherwise ``datasets`` downloads and caches it. See the
"HF Hub mirroring" section of the datamaestro download docs.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable

from datamaestro.download import FolderResource

logger = logging.getLogger(__name__)


def redirect_to_mirror(task) -> bool:
    """Point an MTEB task at a local dataset mirror when one is available.

    mteb loads a task's data internally via ``datasets.load_dataset`` keyed by
    the repo id recorded in ``task.metadata.dataset["path"]``, and we cannot
    intercept those calls. To make it read from a local mirror instead (e.g. an
    air-gapped cluster's ``DATAMAESTRO_HF_DATASETS_CACHE``), we rewrite that
    recorded path to the directory a registered ``hf_resolver`` returns. mteb's
    own ``load_dataset(<mirror_dir>, ...)`` then reads the raw data locally and
    builds the arrow cache into the (writable) ``HF_DATASETS_CACHE``.

    Both the download step and the offline eval call this on a freshly resolved
    task, so they load from the *same* source and therefore share one
    arrow-cache entry.

    Returns ``True`` if the task was redirected to a mirror, ``False`` if no
    resolver served it (the repo id is left untouched → normal HF resolution).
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
                "[mteb] dataset %r resolved via local mirror (%s): %s",
                repo_id,
                type(resolver).__name__,
                mirror,
            )
            return True
    logger.info(
        "[mteb] dataset %r: no hf_resolver mirror "
        "(DATAMAESTRO_HF_DATASETS_CACHE=%r) — falling back to HF datasets "
        "cache / Hub by repo id",
        repo_id,
        os.environ.get("DATAMAESTRO_HF_DATASETS_CACHE"),
    )
    return False


class MTEBBenchmarkDownloader(FolderResource):
    """Download the HF datasets backing a list of MTEB task names.

    Each name is resolved via :func:`mteb.get_task` and prepared through the
    task's own ``load_data()`` — the same call the evaluation makes — so every
    config a task needs is fetched (e.g. ``corpus`` / ``queries`` / qrels for a
    retrieval task such as ArguAna, not just the default config). Only the
    listed tasks are fetched, so a single-task cache downloads only its subpart.

    The data is built into the resource folder (a writable ``HF_DATASETS_CACHE``);
    :func:`redirect_to_mirror` first points each task at a local mirror when one
    is available, falling back to a normal network download + cache otherwise.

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

        destination.mkdir(parents=True, exist_ok=True)

        # Build into the resource folder, which we own and can write to. mteb's
        # load_data() reads HF_DATASETS_CACHE (it takes no cache_dir argument),
        # so set it for the duration and restore it afterwards.
        previous = os.environ.get("HF_DATASETS_CACHE")
        os.environ["HF_DATASETS_CACHE"] = str(destination)
        try:
            logger.info(
                "Preparing %d MTEB task datasets into %s",
                len(self.task_names),
                destination,
            )
            for name in self.task_names:
                try:
                    task = mteb.get_task(name)
                except Exception:  # noqa: BLE001
                    logger.exception("Cannot resolve mteb task %r; skipping", name)
                    continue
                redirect_to_mirror(task)
                logger.info("Loading data for task %s", name)
                try:
                    task.load_data()
                except Exception:  # noqa: BLE001
                    logger.exception("Failed to load data for %s; continuing", name)
        finally:
            if previous is None:
                os.environ.pop("HF_DATASETS_CACHE", None)
            else:
                os.environ["HF_DATASETS_CACHE"] = previous
