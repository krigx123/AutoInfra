"""
Dashboard Page 5: Maintenance Assistance (RAG)
Dense semantic vector retrieval over OEM maintenance manuals and equipment guides.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

st.title("📚 Maintenance Knowledge Assistant (RAG)")
st.markdown("Semantic search across verified OEM technical manuals (Rexnord, NSK) and ISO standards.")

# Initialize or import RAG engine
rag_engine = None
try:
    from services.rag_service import get_rag_engine
    rag_engine = get_rag_engine()
except Exception as e:
    st.warning(f"RAG Service initializing or unavailable: {e}")

# Search Interface
preset_queries = [
    "Custom Query...",
    "Rexnord ZA-2115 outer ring fatigue flaking and kurtosis threshold",
    "NSK lubrication intervals and grease selection for continuous duty",
    "Permissible radial internal clearance and shaft runout limits",
    "ISO 10816-3 vibration severity zones and mandatory lockout actions",
]

col_q1, col_q2 = st.columns([1, 2])
with col_q1:
    selected_preset = st.selectbox("Sample OEM Queries:", preset_queries)
with col_q2:
    default_text = "" if selected_preset == "Custom Query..." else selected_preset
    user_query = st.text_input("Enter Diagnostic or Maintenance Query:", value=default_text)

col_f1, col_f2 = st.columns(2)
with col_f1:
    top_k = st.slider("Top Chunks (k):", min_value=1, max_value=8, value=4)
with col_f2:
    min_similarity = st.slider("Similarity Cutoff (Cosine):", min_value=0.1, max_value=0.9, value=0.3, step=0.05)

if st.button("🔍 Search Technical Manuals", type="primary") and user_query:
    if rag_engine is None:
        st.error("RAG Engine not loaded. Ensure 'python -m rag.ingest_docs' has been run.")
    else:
        with st.spinner("Searching dense vector index..."):
            results = rag_engine.query_knowledge_base(
                query=user_query,
                top_k=top_k,
                min_similarity=min_similarity,
            )

        if not results:
            st.warning(f"No technical excerpts found matching query with similarity >= {min_similarity:.2f}.")
        else:
            st.success(f"Retrieved {len(results)} verified documentation chunks:")

            for i, chunk in enumerate(results, 1):
                header = (
                    f"#{i} — {chunk.document_title} [{chunk.document_code}] "
                    f"| Page {chunk.page_number} | Sim: {chunk.similarity_score:.4f}"
                )
                with st.expander(header, expanded=(i == 1)):
                    st.markdown(f"**Section:** `{chunk.section_title}`")
                    st.markdown(f"**Document Code:** `{chunk.document_code}` | **Page:** `{chunk.page_number}`")
                    st.markdown(f"**Cosine Similarity Score:** `{chunk.similarity_score:.4f}`")
                    st.markdown("---")
                    st.markdown(chunk.content)
