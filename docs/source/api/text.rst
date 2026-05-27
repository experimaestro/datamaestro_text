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

An HF ``datasets`` cache pre-populated for a chosen list of MTEB tasks, so the
evaluation runs fully offline.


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
