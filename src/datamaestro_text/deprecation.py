"""Deprecation of the Information Retrieval datasets

The IR datasets (and the ``irds`` repository) moved to `datamaestro-ir
<https://github.com/xpmir/datamaestro_ir>`_. They still work, with the same
identifiers, but have the ``deprecated`` tag and warn when they are prepared.
"""

import json
import sys
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache, wraps
from pathlib import Path

from datamaestro.context import Datasets
from datamaestro.definitions import AbstractDataset

DEPRECATED_TAG = "deprecated"

_warned: set[str] = set()
"""IDs of the datasets for which the warning was already emitted"""

_preparing: ContextVar[bool] = ContextVar("preparing", default=False)
"""Whether a deprecated dataset is being prepared (no warning for its parts)"""


class IRDeprecationWarning(FutureWarning):
    """The dataset moved to datamaestro-ir

    This is a `FutureWarning` since a `DeprecationWarning` is hidden by default
    """


@cache
def _replacements() -> dict[str, str]:
    path = Path(__file__).with_name("ir_replacements.json")
    return json.loads(path.read_text(encoding="utf-8"))


def ir_replacement(dataset_id: str) -> str | None:
    """Returns the ID of the same dataset in datamaestro-ir (if known)"""
    return _replacements().get(dataset_id)


def deprecation_message(dataset_id: str) -> str:
    message = (
        f"The dataset {dataset_id} of datamaestro-text is deprecated: "
        "IR datasets moved to datamaestro-ir (pip install datamaestro-ir)"
    )
    match ir_replacement(dataset_id):
        case None:
            return message
        case new_id if new_id == dataset_id:
            return f"{message}, where this one has the same ID"
        case new_id:
            return f"{message}, where this one is {new_id}"


@contextmanager
def preparing_deprecated(dataset_id: str):
    """Warns (once per dataset) that a deprecated dataset is prepared"""
    if not _preparing.get() and dataset_id not in _warned:
        _warned.add(dataset_id)
        warnings.warn(
            deprecation_message(dataset_id), IRDeprecationWarning, stacklevel=4
        )

    token = _preparing.set(True)
    try:
        yield
    finally:
        _preparing.reset(token)


def _deprecate(dataset: AbstractDataset):
    dataset.tags.add(DEPRECATED_TAG)
    prepare = dataset.prepare

    @wraps(prepare)
    def prepare_deprecated(*args, **kwargs):
        with preparing_deprecated(dataset.id):
            return prepare(*args, **kwargs)

    dataset.prepare = prepare_deprecated


def deprecate_ir_datasets(module_name: str):
    """Marks all the datasets of a module as deprecated

    To be called at the end of the module
    """
    for dataset in Datasets(sys.modules[module_name]):
        _deprecate(dataset)
