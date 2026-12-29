"""Semantic join: keep the pairs of rows for which a condition holds.

``core`` holds ``sem_join``, which validates the input and picks a physical
strategy. Each strategy lives in its own module:

- ``nested``: one True/False request per (left, right) pair.
- ``classify``: one request per image, which judges every candidate label.
- ``image_caption``: one request per image to caption it, then a text join.
"""

from aidm_semantic_query.sem_ops.sem_join.core import JoinStrategy, sem_join

__all__ = ["JoinStrategy", "sem_join"]
