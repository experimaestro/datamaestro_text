"""Pre-populated HF datasets cache for the ``BuiltBench(eng)`` benchmark.

The smallest English MTEB benchmark — 4 tasks. Useful as a fast eval
target before committing to the full ``MTEB(eng, v2)`` cache.
"""

from datamaestro.definitions import Dataset, dataset, datatags, datatasks

from datamaestro_text.data.text import MTEBBenchmarkCache
from datamaestro_text.download.mteb import MTEBBenchmarkDownloader, warn_if_outdated


# Hard-coded task list (BuiltBench(eng), 4 tasks — none superseded). To change
# this set, add a datamaestro variant rather than editing in place (so existing
# prepared caches/results stay addressable) — see eng_v2.py's docstring for the
# pattern. config()'s warn_if_outdated flags drift from the live mteb benchmark.
_TASK_NAMES = [
    "BuiltBenchClusteringP2P",
    "BuiltBenchClusteringS2S",
    "BuiltBenchRetrieval",
    "BuiltBenchReranking",
]


@datatasks("evaluation", "sentence embeddings", "retrieval")
@datatags("english", "mteb", "benchmark", "builtbench")
@dataset(
    url="https://github.com/embeddings-benchmark/mteb",
    size="~few hundred MB",
)
class Cache(Dataset):
    """Pre-fetched HF datasets for every task in ``BuiltBench(eng)``."""

    DATA = MTEBBenchmarkDownloader.apply("data", task_names=_TASK_NAMES)

    def config(self) -> MTEBBenchmarkCache:
        warn_if_outdated(_TASK_NAMES, "BuiltBench(eng)")
        return MTEBBenchmarkCache.C(path=self.DATA.path, task_names=_TASK_NAMES)
