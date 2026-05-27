Text API
========

This module provides data types for raw text datasets.

These types are used for datasets that provide text content without additional
structure (as opposed to IR datasets which have documents, topics, etc.).

Text Storage
------------

Basic containers for text data:

.. autoxpmconfig:: datamaestro_text.data.text.TextFolder

A folder containing text files. Access the path via the ``path`` attribute.

.. autoxpmconfig:: datamaestro_text.data.text.TextFile

A single file containing text content. Access the path via the ``path`` attribute.


Streaming Corpora
-----------------

For large corpora consumed as a stream of text records (e.g. language-model
pre-training / distillation). Records are read shard-by-shard via
:meth:`~datamaestro_text.data.text.StreamingTextDataset.text_iterator`, whose
iterator exposes ``state_dict`` / ``load_state_dict`` so a ``StatefulDataLoader``
can resume the read position without replaying consumed records.

.. autoxpmconfig:: datamaestro_text.data.text.StreamingTextDataset

A corpus stored as ``.jsonl.tar.gz`` shards (one ``"text"`` field per JSON line).

.. autoxpmconfig:: datamaestro_text.data.text.ParquetStreamingTextDataset

A streaming corpus stored as parquet shards (used by FineWeb / FineWeb-Edu).


Benchmark Caches
----------------

.. autoxpmconfig:: datamaestro_text.data.text.MTEBBenchmarkCache

A handle for a chosen list of MTEB tasks whose datasets have been resolved so
that the evaluation can run **offline** on an air-gapped compute node. The
companion :class:`~datamaestro_text.download.mteb.MTEBBenchmarkDownloader`
resource does the work; the design is built around the fact that mteb loads its
data internally by HF *repo id* (calls we cannot intercept), so everything must
be made available *before* the offline run.

Resolve-on-the-frontend flow
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

All resolution/downloading happens during experiment setup, on a frontend node
with network; the offline node only reads. Every task is made **self-contained**
— resolved to a concrete local directory recorded in ``resolution.json`` — so
the node needs nothing but the resource folder. For each task,
``MTEBBenchmarkDownloader._download`` (frontend):

1. If the dataset is in the local ``DATAMAESTRO_HF_DATASETS_CACHE`` mirror
   (``<root>/<repo_id>/``; see the "HF Hub mirroring" section of the datamaestro
   download docs), record that (absolute) directory.
2. Otherwise ``snapshot_download`` the repo (pinned revision — the whole repo,
   so a retrieval task such as ArguAna gets its ``corpus`` / ``queries`` / qrels,
   which the loader inspects via ``get_dataset_config_names``, not just the
   default config) **into the resource folder**, and record the path *relative*
   to it (so it survives the transient→final move datamaestro performs).

The per-task directory is written to ``resolution.json`` in the resource folder,
alongside the downloaded snapshots.

Replay-on-the-node
~~~~~~~~~~~~~~~~~~~

The evaluation reads ``resolution.json`` from ``benchmark_cache.path`` (an
absolute, shared-filesystem path carried by the ``Param`` dependency — no env
vars involved) and replays it with
:func:`~datamaestro_text.download.mteb.apply_resolution`: **every** task's
dataset path is rewritten to its local directory (a mirror, or
``<resource>/<repo_id>``; relative entries are joined to ``benchmark_cache.path``),
so mteb loads from disk with ``HF_DATASETS_OFFLINE`` / ``HF_HUB_OFFLINE`` set.
No re-resolution, no network, no HF cache, no ``HF_HOME`` and no
``DATAMAESTRO_HF_DATASETS_CACHE`` on the node. Arrow is rebuilt from the local
snapshots into a task-local writable cache. If ``resolution.json`` is missing
the eval fails fast, telling you to (re-)run prepare.

Requirements
~~~~~~~~~~~~~

* The datamaestro **data dir is on a filesystem shared** between frontend and
  compute node (so the resource folder — snapshots + ``resolution.json`` — is
  readable on the node). This is the only sharing requirement.
* The frontend prepare runs **where there is network**. Because datamaestro
  datasets are ``Prepare`` configurations, this happens in the driver during
  ``run-experiment`` (or ``--run-mode prepare``).

.. autofunction:: datamaestro_text.download.mteb.redirect_to_mirror

.. autofunction:: datamaestro_text.download.mteb.apply_resolution

.. autoclass:: datamaestro_text.download.mteb.MTEBBenchmarkDownloader


Training Datasets
-----------------

For machine learning tasks with train/test splits:

.. autoxpmconfig:: datamaestro_text.data.text.TrainingText

A supervised learning dataset with train, test, and optional validation splits.

Example usage:

.. code-block:: python

   from datamaestro import prepare_dataset

   # Load a text training dataset
   dataset = prepare_dataset("org.allenai.bookcorpus")

   # Access the training data
   train_data = dataset.train
   test_data = dataset.test  # may be None
   validation_data = dataset.validation  # may be None
