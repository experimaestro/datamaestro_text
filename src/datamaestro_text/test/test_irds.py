"""Tests for the ir_datasets integration (no download)"""

from types import SimpleNamespace
from unittest.mock import patch

from ir_datasets.formats import GenericScoredDoc

from datamaestro.context import Context
from datamaestro_text.datasets.irds import Repository
from datamaestro_text.datasets.irds.data import AdhocRun
from datamaestro_text.datasets.irds.datasets import AdhocRunDataset


def test_scoreddocs_prepare():
    """The runs (scoreddocs) can be prepared"""
    repository = Repository(Context.instance())
    ds = AdhocRunDataset(repository, "test/corpus", SimpleNamespace())

    config = ds.prepare(download=False)
    config.__xpm__.validate()
    assert config.irds == "test/corpus"


def test_scoreddocs_get_dict():
    scoreddocs = [
        GenericScoredDoc("q1", "d1", 2.0),
        GenericScoredDoc("q2", "d1", 1.0),
        GenericScoredDoc("q1", "d2", 0.5),
    ]
    irds = SimpleNamespace(scoreddocs_iter=lambda: iter(scoreddocs))
    run = AdhocRun.C(id="irds.test.scoreddocs", irds="test").instance()

    with patch("ir_datasets.load", return_value=irds):
        assert run.get_dict() == {"q1": {"d1": 2.0, "d2": 0.5}, "q2": {"d1": 1.0}}
