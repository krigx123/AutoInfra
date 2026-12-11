"""
AutoInfra Agent 2: Maintenance Knowledge Agent
Queries dense semantic RAG service over OEM manuals (Rexnord ZA-2115, NSK Guides),
extracting verified troubleshooting actions, lubrication protocols, and clearance limits with citations.
"""

from typing import Dict, Any, List
from agents.base_agent import BaseAgent
from services.rag_service import get_rag_engine


class MaintenanceKnowledgeAgent(BaseAgent):
    """Retrieves verified OEM maintenance procedures and attaches strict technical citations."""

    def __init__(self):
        super().__init__(
            name="Maintenance Knowledge Agent",
            role="OEM Technical Manual & Troubleshooting Specialist",
        )

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Context inputs:
        - component_id, dominant_feature, diagnostic_hypotheses, clipping_flag
        """
        component_id = context.get("component_id", "BRG-01")
        dominant_feature = context.get("dominant_feature", "Kurtosis")
        clipping_flag = context.get("clipping_flag", False)

        # Formulate targeted semantic query
        if clipping_flag:
            query = "voltage clipping severe vibration danger shutdown peak to peak limits"
        elif dominant_feature == "Kurtosis":
            query = "outer ring fatigue flaking spalling kurtosis lubrication replacement"
        elif dominant_feature == "RMS":
            query = "unbalance misalignment continuous vibration lubrication intervals"
        else:
            query = "radial internal clearance bearing troubleshooting inspection"

        # Query RAG Engine
        rag_engine = get_rag_engine()
        retrieved_chunks = rag_engine.query_knowledge_base(query, top_k=3, min_similarity=0.25)

        directives: List[Dict[str, str]] = []
        citations: List[Dict[str, Any]] = []

        if retrieved_chunks:
            for chunk in retrieved_chunks:
                citations.append({
                    "chunk_id": chunk.chunk_id,
                    "document_code": chunk.document_code,
                    "document_title": chunk.document_title,
                    "section": chunk.section_title,
                    "page": chunk.page_number,
                    "similarity": chunk.similarity_score,
                })

                # Synthesize concrete directive from chunk content
                directive_text = chunk.content.replace("\n", " ").strip()
                if len(directive_text) > 220:
                    directive_text = directive_text[:220] + "..."

                directives.append({
                    "action": f"OEM Procedure [{chunk.document_code} Sec {chunk.page_number}]",
                    "instruction": directive_text,
                    "citation": f"{chunk.document_title} (Doc: {chunk.document_code}, Page {chunk.page_number})",
                    "chunk_id": chunk.chunk_id,
                })
        else:
            directives.append({
                "action": "Baseline Mechanical Inspection",
                "instruction": "OEM technical manual excerpts unavailable for active query. Perform standard ISO mechanical inspection.",
                "citation": "EVIDENCE_UNAVAILABLE",
            })

        # Inspection step for impulsive (kurtosis-driven) signatures. Previously this was a hard-coded
        # directive with a fixed citation; it is now only added when a retrieved chunk supports it,
        # and it cites that chunk.
        if dominant_feature == "Kurtosis" and not clipping_flag:
            support = [
                c for c in rag_engine.query_knowledge_base(
                    "acoustic stethoscopy inspect lubricant samples particulate wear metals", top_k=3, min_similarity=0.2
                )
                if "stethoscopy" in c.content.lower()
            ]
            if support:
                c = support[0]
                directives.append({
                    "action": "Acoustic Stethoscopy & Lubricant Audit",
                    "instruction": (
                        f"Perform acoustic stethoscopy on the {component_id} pillow block housing and inspect "
                        "lubricant samples for particulate wear metals (per cited guidance)."
                    ),
                    "citation": f"{c.document_title} (Doc: {c.document_code}, Page {c.page_number})",
                    "chunk_id": c.chunk_id,
                })

        return {
            "maintenance_directives": directives,
            "rag_citations": citations,
            "rag_chunks_retrieved_count": len(retrieved_chunks),
        }
