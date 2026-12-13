"""Grounded policy knowledge: documents, retrieval contract and FAQ intent aliases."""

from src.backend.knowledge.knowledge_base import KnowledgeDocument
from src.backend.knowledge.retriever import BaseRetriever, RetrievalResult

__all__ = ["BaseRetriever", "KnowledgeDocument", "RetrievalResult"]
