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
                })
        else:
            directives.append({
                "action": "Baseline Mechanical Inspection",
                "instruction": "OEM technical manual excerpts unavailable for active query. Perform standard ISO mechanical inspection.",
                "citation": "EVIDENCE_UNAVAILABLE",
            })

        # Add explicit standard procedures based on physical fault signature
        if dominant_feature == "Kurtosis":
            directives.append({
                "action": "Acoustic Stethoscopy & Lubricant Audit",
                "instruction": (
                    f"Perform acoustic high-frequency listening test on {component_id} pillow block housing. "
                    "Extract 50ml grease sample and inspect for metallic micro-particulates and discoloration."
                ),
                "citation": "NSK Industrial Guide (Doc: OEM-NSK-GUIDE-REV4, Page 2)",
            })

        return {
            "maintenance_directives": directives,
            "rag_citations": citations,
            "rag_chunks_retrieved_count": len(retrieved_chunks),
        }
