"""Tests that the IR datasets (and only them) are marked as deprecated"""

import warnings

import pytest
from datamaestro.context import Context, get_dataset
from experimaestro import Config

import datamaestro_text
import datamaestro_text.data.ir as ir
from datamaestro_text import deprecation
from datamaestro_text.data.conversation.base import ConversationDataset
from datamaestro_text.datasets.irds import Repository as IRDSRepository
from datamaestro_text.deprecation import DEPRECATED_TAG, IRDeprecationWarning

IR_TYPES = (
    ir.Documents,
    ir.Topics,
    ir.AdhocAssessments,
    ir.AdhocRun,
    ir.Adhoc,
    ir.TrainingTriplets,
    ConversationDataset,
)

# IR datasets that cannot be recognized from their type
IR_FOLDERS = {"com.microsoft.msmarco.passage.collection.etc"}


def has_ir_data(config: Config) -> bool:
    """Whether a configuration is (or contains) some IR data"""
    return isinstance(config, IR_TYPES) or any(
        has_ir_data(value)
        for value in config.__xpm__.values.values()
        if isinstance(value, Config)
    )


@pytest.fixture(autouse=True)
def no_previous_warning(monkeypatch):
    monkeypatch.setattr(deprecation, "_warned", set())


def test_text_datasets_marked():
    """All the IR datasets are marked, and only them"""
    expected, marked = set(), set()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", IRDeprecationWarning)
        for dataset in datamaestro_text.Repository(Context.instance()):
            if DEPRECATED_TAG in dataset.tags:
                marked.add(dataset.id)
            if dataset.id in IR_FOLDERS or has_ir_data(dataset.prepare()):
                expected.add(dataset.id)

    assert len(expected) > 0
    assert marked == expected


def test_listing_does_not_warn():
    with warnings.catch_warnings():
        warnings.simplefilter("error", IRDeprecationWarning)
        assert len(list(datamaestro_text.Repository(Context.instance()))) > 0

        datasets = list(IRDSRepository(Context.instance()))
        assert len(datasets) > 0
        assert all(DEPRECATED_TAG in dataset.tags for dataset in datasets)


@pytest.mark.parametrize(
    "dataset_id, expected",
    [
        ("gov.nist.trec.adhoc.1", "has the same ID"),
        (
            "com.microsoft.msmarco.passage.collection",
            "is com.microsoft.msmarco.passage.documents$",
        ),
        ("com.github.apple.ml-qrecc.content", r"\(pip install datamaestro-ir\)$"),
        ("irds.beir.arguana", "is org.beir.arguana$"),
        ("irds.vaswani", r"\(pip install datamaestro-ir\)$"),
    ],
)
def test_prepare_warns_once(dataset_id, expected):
    with pytest.warns(IRDeprecationWarning, match=expected) as record:
        get_dataset(dataset_id)
        get_dataset(dataset_id)

    messages = [w for w in record if w.category is IRDeprecationWarning]
    assert len(messages) == 1
    assert f"The dataset {dataset_id} " in str(messages[0].message)


def test_other_datasets_do_not_warn():
    with warnings.catch_warnings():
        warnings.simplefilter("error", IRDeprecationWarning)
        get_dataset("edu.stanford.glove.6b.50")
