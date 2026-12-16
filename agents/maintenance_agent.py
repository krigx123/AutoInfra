"""
AutoInfra Agent 2: Maintenance Knowledge Agent
==============================================

Retrieves maintenance procedures from the indexed manuals and returns them as directives, each
citing the chunk it came from.

The retrieval query is built from the incident, as the implementation plan (section 10.2) asks:
asset type (component_type from the asset register) + suspected fault (the Diagnostic agent's
hypothesis) + abnormal signal (the feature the autoencoder reconstructed worst) + the task
("maintenance procedure"). Nothing about a particular bearing or manual is fixed here: a different
asset type, fault or corpus gives a different query and different passages.

When no passage passes the similarity cut-off, the agent says so ("Insufficient evidence") rather
than producing a generic instruction.
"""

from typing import Any, Dict, List, Optional

from agents.base_agent import BaseAgent
from services.rag_service import get_rag_engine

INSUFFICIENT = "Insufficient evidence"

# Plain-language description of each abnormal feature, used only to phrase the query.
FEATURE_TERMS = {
    "Kurtosis": "high kurtosis impulsive impacts",
    "RMS": "high RMS vibration energy",
    "Peak-to-Peak": "high peak-to-peak amplitude",
}
FAULT_TASKS = {
    "SIGNAL_LOSS": "sensor signal validity data acquisition check",
    "NOMINAL": "routine condition monitoring interval",
}


def asset_type_for(component_id: str) -> Optional[str]:
    """component_type from the asset register, or None when the database is unavailable."""
    try:
        from database.connection import get_session
        from database.models.models import Component

        with get_session() as s:
            comp = s.get(Component, component_id)
            return comp.component_type if comp is not None else None
    except Exception:
        return None


def build_query(asset_type: Optional[str], fault_text: Optional[str], fault_code: Optional[str],
                dominant_feature: Optional[str], clipping: bool) -> str:
    """Retrieval query: suspected fault + abnormal signal + task. The asset type is applied as a
    re-ranking preference (see `rerank_for_asset`) rather than as query text, because a model name
    in the query pulls the manual's general-specification page instead of its procedures."""
    parts: List[str] = []
    if fault_text:
        parts.append(fault_text)
    if dominant_feature:
        parts.append(FEATURE_TERMS.get(dominant_feature, dominant_feature))
    if clipping:
        parts.append("sensor saturation voltage clipping severe vibration")
    parts.append(FAULT_TASKS.get(fault_code or "", "maintenance procedure inspection corrective action"))
    return " ".join(parts)


def _asset_tokens(asset_type: Optional[str]) -> List[str]:
    import re

    return [t.lower() for t in re.findall(r"[A-Za-z]*\d[\w-]*|[A-Za-z]{4,}", asset_type or "")]


def rerank_for_asset(chunks, asset_type: Optional[str], bonus: float = 0.05):
    """Prefer passages from documents about this asset type: a small similarity bonus when the
    document title or code shares a model number or name with the asset's component_type."""
    tokens = _asset_tokens(asset_type)
    model_tokens = [t for t in tokens if any(ch.isdigit() for ch in t)]

    def score(c):
        doc = f"{c.document_title} {c.document_code}".lower()
        hit = any(t in doc for t in model_tokens) or any(t in doc for t in tokens if t not in ("bearing", "double", "roller"))
        return c.similarity_score + (bonus if hit else 0.0)

    return sorted(chunks, key=score, reverse=True)


class MaintenanceKnowledgeAgent(BaseAgent):
    """Retrieves manual procedures for the diagnosed fault and attaches chunk citations."""

    def __init__(self, retriever=None, asset_lookup=None, top_k: int = 3, min_similarity: float = 0.25):
        super().__init__(name="Maintenance Knowledge Agent", role="Technical Manual & Troubleshooting Specialist")
        self._retriever = retriever
        self._asset_lookup = asset_lookup or asset_type_for
        self.top_k = top_k
        self.min_similarity = min_similarity  # same cut-off the agent used before; see services/rag_service.py

    def _retrieve(self, query: str, k: int):
        if self._retriever is not None:
            return self._retriever(query, k)
        engine = get_rag_engine()
        return engine.query_knowledge_base(query, top_k=k, min_similarity=self.min_similarity)

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Context inputs: component_id, dominant_feature (interpretation agent), clipping_flag,
        diagnosis (DiagnosisPayload, optional), asset_type (optional; looked up if missing).
        """
        component_id = context.get("component_id")
        diagnosis = context.get("diagnosis")
        asset_type = context.get("asset_type") or (self._asset_lookup(component_id) if component_id else None)
        query = build_query(
            asset_type,
            getattr(diagnosis, "fault_hypothesis", None),
            getattr(diagnosis, "fault_code", None),
            context.get("dominant_feature"),
            bool(context.get("clipping_flag", False)),
        )
        retrieved_chunks = rerank_for_asset(self._retrieve(query, self.top_k * 2), asset_type)[: self.top_k]

        directives: List[Dict[str, str]] = []
        citations: List[Dict[str, Any]] = []
        for chunk in retrieved_chunks:
            citations.append({
                "chunk_id": chunk.chunk_id, "document_code": chunk.document_code,
                "document_title": chunk.document_title, "section": chunk.section_title,
                "page": chunk.page_number, "similarity": chunk.similarity_score,
            })
            text = chunk.content.replace("\n", " ").strip()
            directives.append({
                "action": f"Procedure from {chunk.document_code}, page {chunk.page_number}",
                "instruction": text if len(text) <= 220 else text[:220] + "...",
                "citation": f"{chunk.document_title} (Doc: {chunk.document_code}, Page {chunk.page_number})",
                "chunk_id": chunk.chunk_id,
            })
        if not directives:
            directives.append({
                "action": INSUFFICIENT,
                "instruction": ("No manual passage matched this incident well enough. Do not act on this report "
                                "alone: consult the equipment manufacturer's documentation and inspect the asset."),
                "citation": "EVIDENCE_UNAVAILABLE",
            })

        return {
            "maintenance_directives": directives,
            "rag_citations": citations,
            "rag_chunks_retrieved_count": len(retrieved_chunks),
            "maintenance_query": query,
            "asset_type": asset_type,
            "evidence_sufficient": bool(retrieved_chunks),
        }
