"""Wraps the vendored W9B deterministic NL-to-Cypher mapper."""
from .w9b_mapper.errors import UnsupportedQueryError  # re-export
from .w9b_mapper.mapper import map_question


def wrap_kg_query(question: str):
    return map_question(question)
