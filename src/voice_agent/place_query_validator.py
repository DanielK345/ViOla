"""Compatibility shim: the implementation moved to ``src.core.nlu.place_query``."""

from src.core.nlu.place_query import *  # noqa: F403
from src.core.nlu.place_query import is_valid_place_query, is_valid_single_word_place_query

__all__ = ["is_valid_place_query", "is_valid_single_word_place_query"]
