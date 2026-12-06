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

For large corpora (e.g. for language model pre-training), read as a stream of
text records with ``iter_text()``:

.. autoxpmconfig:: datamaestro_text.data.text.StreamingTextDataset

A corpus stored as ``.jsonl.tar.gz`` shards (one JSON object with a ``"text"``
field per line).

.. autoxpmconfig:: datamaestro_text.data.text.ParquetStreamingTextDataset

A corpus stored as parquet shards (e.g. FineWeb-Edu). Reading it requires
``pyarrow``.


Benchmark Caches
----------------

.. autoxpmconfig:: datamaestro_text.data.text.MTEBBenchmarkCache

A Hugging Face ``datasets`` cache, populated for a list of MTEB tasks.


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
