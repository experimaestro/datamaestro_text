"""Pre-populated HF datasets cache for the ``MTEB(eng, v2)`` benchmark.

The task list is **hard-coded** (rather than computed from
``mteb.get_benchmark(...)``) so it is explicit and self-documenting. Superseded
tasks are already resolved to their current variant (e.g.
``ClimateFEVERHardNegatives`` → ``ClimateFEVERHardNegatives.v2``).
:func:`~datamaestro_text.download.mteb.warn_if_outdated` (called from
:meth:`Cache.config`) warns if mteb drifts from this list. The full cache can be
tens of GB on disk.

Updating the task list — use a *variant*, don't edit ``_TASK_NAMES`` in place
------------------------------------------------------------------------------
Editing the list in place silently changes this single cache's identifier,
orphaning any cache/results already prepared (and re-downloading tens of GB).
Instead, version the task set with a datamaestro variant axis so old and new
sets stay disjoint and individually addressable, and existing references keep
resolving to the current default. Sketch::

    from datamaestro.variants import AxesVariants, Axis

    _TASK_LISTS = {
        "2025-05": [ ... 41 task names ... ],
        "2025-09": [ ... updated list ... ],
    }

    @dataset(..., variants=AxesVariants(
        version=Axis(list(_TASK_LISTS), default="2025-05")))
    class Cache(Dataset):
        ...  # config() reads the selected ``version`` -> _TASK_LISTS[version]

Then prepare a specific version with the bracketed selector::

    datamaestro prepare 'org.mteb.eng_v2.cache[version=2025-09]'

The fully-defaulted variant collapses to the bare ``org.mteb.eng_v2.cache`` id,
so ``prepare_dataset("org.mteb.eng_v2.cache")`` (e.g. in ``experiments/distill``)
keeps working. See the datamaestro "Dataset Variants" docs (``AxesVariants`` /
``Axis``). (Not wired yet — there is only one version today; add the axis when a
second version is needed.)
"""

from datamaestro.definitions import Dataset, dataset, datatags, datatasks

from datamaestro_text.data.text import MTEBBenchmarkCache
from datamaestro_text.download.mteb import MTEBBenchmarkDownloader, warn_if_outdated


# MTEB(eng, v2) — 41 tasks, superseded tasks resolved to their ``.v2`` variant.
# To change this set, add a variant rather than editing in place (see module
# docstring) so existing prepared caches/results stay addressable.
_TASK_NAMES = [
    "ArguAna",
    "ArXivHierarchicalClusteringP2P",
    "ArXivHierarchicalClusteringS2S",
    "AskUbuntuDupQuestions",
    "BIOSSES",
    "Banking77Classification.v2",
    "BiorxivClusteringP2P.v2",
    "CQADupstackGamingRetrieval",
    "CQADupstackUnixRetrieval",
    "ClimateFEVERHardNegatives.v2",
    "FEVERHardNegatives.v2",
    "FiQA2018",
    "HotpotQAHardNegatives.v2",
    "ImdbClassification",
    "MTOPDomainClassification",
    "MassiveIntentClassification",
    "MassiveScenarioClassification",
    "MedrxivClusteringP2P.v2",
    "MedrxivClusteringS2S.v2",
    "MindSmallReranking",
    "SCIDOCS",
    "SICK-R",
    "STS12",
    "STS13",
    "STS14",
    "STS15",
    "STSBenchmark",
    "SprintDuplicateQuestions",
    "StackExchangeClustering.v2",
    "StackExchangeClusteringP2P.v2",
    "TRECCOVID",
    "Touche2020Retrieval.v3",
    "ToxicConversationsClassification.v2",
    "TweetSentimentExtractionClassification.v2",
    "TwentyNewsgroupsClustering.v2",
    "TwitterSemEval2015",
    "TwitterURLCorpus",
    "SummEvalSummarization.v2",
    "AmazonCounterfactualClassification",
    "STS17",
    "STS22.v2",
]


@datatasks("evaluation", "sentence embeddings", "retrieval")
@datatags("english", "mteb", "benchmark")
@dataset(
    url="https://github.com/embeddings-benchmark/mteb",
    size="tens of GB",
)
class Cache(Dataset):
    """Pre-fetched HF datasets for every task in ``MTEB(eng, v2)``."""

    DATA = MTEBBenchmarkDownloader.apply("data", task_names=_TASK_NAMES)

    def config(self) -> MTEBBenchmarkCache:
        warn_if_outdated(_TASK_NAMES, "MTEB(eng, v2)")
        return MTEBBenchmarkCache.C(path=self.DATA.path, task_names=_TASK_NAMES)
