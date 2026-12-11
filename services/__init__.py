"""
AutoInfra Services Layer
Integration services for RAG technical document retrieval, deterministic AI agent orchestration,
database querying, feature lookup, ISO estimation, asset history and risk scoring.

Exports are resolved lazily (PEP 562) so that importing a leaf module such as
`services.iso_estimator` does not pull in the agent package (avoids import cycles).
"""

from importlib import import_module

__all__ = ["RAGEngine", "get_rag_engine", "retrieve_evidence", "AgentOrchestrator", "get_asset_history"]

_LAZY = {
    "RAGEngine": "services.rag_service",
    "get_rag_engine": "services.rag_service",
    "retrieve_evidence": "services.rag_service",
    "AgentOrchestrator": "services.agent_service",
    "get_asset_history": "services.history_service",
}


def __getattr__(name):
    if name in _LAZY:
        return getattr(import_module(_LAZY[name]), name)
    raise AttributeError(f"module 'services' has no attribute {name!r}")
