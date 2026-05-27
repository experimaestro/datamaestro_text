"""Pre-fetched MTEB English benchmark datasets (for offline evaluation).

Three datasets, each a hard-coded list of MTEB task names whose HF datasets are
resolved/snapshotted by
:class:`~datamaestro_text.download.mteb.MTEBBenchmarkDownloader` so the
evaluation can run on an offline node:

* ``org.mteb.eng.v2`` — the full ``MTEB(eng, v2)`` benchmark (41 tasks; tens of
  GB on disk).
* ``org.mteb.eng.smoke`` — a single STS task for pipeline smoke tests.
* ``org.mteb.eng.builtbench`` — the small ``BuiltBench(eng)`` benchmark (4
  construction-industry tasks).

The task lists are **hard-coded** (explicit and self-documenting). Superseded
tasks are resolved to their current variant (e.g. ``ClimateFEVERHardNegatives``
→ ``ClimateFEVERHardNegatives.v2``);
:func:`~datamaestro_text.download.mteb.warn_if_outdated`, called from each
``config()``, warns if mteb's benchmark composition drifts from the pinned list.

Updating a task list — use a *variant*, don't edit in place
-----------------------------------------------------------
Editing a list in place silently changes that cache's identifier, orphaning any
cache/results already prepared (and re-downloading the data). Instead, version
the task set with a datamaestro variant axis so old and new sets stay disjoint
and individually addressable, and existing references keep resolving to the
current default. Sketch::

    from datamaestro.variants import AxesVariants, Axis

    _V2_TASK_LISTS = {"2025-05": [ ... ], "2025-09": [ ... ]}

    @dataset(..., variants=AxesVariants(
        version=Axis(list(_V2_TASK_LISTS), default="2025-05")))
    class V2(Dataset):
        ...  # config() reads the selected ``version`` -> _V2_TASK_LISTS[version]

Then prepare a specific version with the bracketed selector::

    datamaestro prepare 'org.mteb.eng.v2[version=2025-09]'

The fully-defaulted variant collapses to the bare ``org.mteb.eng.v2`` id, so
``prepare_dataset("org.mteb.eng.v2")`` keeps working. See the datamaestro
"Dataset Variants" docs (``AxesVariants`` / ``Axis``). (Not wired yet — there is
one version of each list today; add the axis when a second is needed.)
"""

from datamaestro.definitions import Dataset, dataset, datatags, datatasks

from datamaestro_text.data.text import MTEBBenchmark
from datamaestro_text.download.mteb import MTEBBenchmarkDownloader, warn_if_outdated


# MTEB(eng, v2) — 41 tasks, superseded tasks resolved to their ``.v2`` variant.
_V2_TASKS = [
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

# Single small STS task (mteb/sts12-sts), for pipeline smoke tests.
_SMOKE_TASKS = ["STS12"]

# BuiltBench(eng) — 4 construction-industry tasks (none superseded).
_BUILTBENCH_TASKS = [
    "BuiltBenchClusteringP2P",
    "BuiltBenchClusteringS2S",
    "BuiltBenchRetrieval",
    "BuiltBenchReranking",
]


@datatasks("evaluation", "sentence embeddings", "retrieval")
@datatags("english", "mteb", "benchmark")
@dataset(
    url="https://github.com/embeddings-benchmark/mteb",
    size="tens of GB",
)
class V2(Dataset):
    """Full ``MTEB(eng, v2)`` — the standard 41-task English embedding benchmark.

    Spans classification, clustering, retrieval, reranking, STS,
    pair-classification and summarization. Tens of GB on disk once prepared;
    superseded tasks are pinned to their current ``.v2`` variant.
    """

    DATA = MTEBBenchmarkDownloader.apply("data", task_names=_V2_TASKS)

    def config(self) -> MTEBBenchmark:
        warn_if_outdated(_V2_TASKS, "MTEB(eng, v2)")
        return MTEBBenchmark.C(path=self.DATA.path, task_names=_V2_TASKS)


@datatasks("evaluation", "sentence embeddings", "smoke")
@datatags("english", "mteb", "sts", "smoke")
@dataset(
    url="https://github.com/embeddings-benchmark/mteb",
    size="~few MB",
)
class Smoke(Dataset):
    """A single STS task (STS12, a few MB) for end-to-end pipeline smoke tests.

    Not a meaningful evaluation — just enough to exercise the eval task offline
    without committing to a real benchmark download.
    """

    DATA = MTEBBenchmarkDownloader.apply("data", task_names=_SMOKE_TASKS)

    def config(self) -> MTEBBenchmark:
        return MTEBBenchmark.C(path=self.DATA.path, task_names=_SMOKE_TASKS)


@datatasks("evaluation", "sentence embeddings", "retrieval")
@datatags("english", "mteb", "benchmark", "builtbench")
@dataset(
    url="https://github.com/embeddings-benchmark/mteb",
    size="~few hundred MB",
)
class Builtbench(Dataset):
    """``BuiltBench(eng)`` — 4 tasks (clustering, retrieval, reranking) over
    construction / building-industry text.

    A small, domain-specific MTEB benchmark; a lightweight real eval target,
    cheaper than the full ``MTEB(eng, v2)``.
    """

    DATA = MTEBBenchmarkDownloader.apply("data", task_names=_BUILTBENCH_TASKS)

    def config(self) -> MTEBBenchmark:
        warn_if_outdated(_BUILTBENCH_TASKS, "BuiltBench(eng)")
        return MTEBBenchmark.C(path=self.DATA.path, task_names=_BUILTBENCH_TASKS)
