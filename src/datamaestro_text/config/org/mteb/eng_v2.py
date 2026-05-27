"""Pre-populated HF datasets cache for the ``MTEB(eng, v2)`` benchmark.

The task list is **hard-coded** (rather than computed from
``mteb.get_benchmark(...)``) so it is explicit and self-documenting: editing it
is a deliberate change that updates the cache identifier. Superseded tasks are
already resolved to their current variant (e.g. ``ClimateFEVERHardNegatives``
→ ``ClimateFEVERHardNegatives.v2``). The full cache can be tens of GB on disk.
"""

from datamaestro.definitions import Dataset, dataset, datatags, datatasks

from datamaestro_text.data.text import MTEBBenchmarkCache
from datamaestro_text.download.mteb import MTEBBenchmarkDownloader, warn_if_outdated


# MTEB(eng, v2) — 41 tasks, superseded tasks resolved to their ``.v2`` variant.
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
