"""
Dashboard Page 5: Manual search (RAG)
Semantic search over the reference manuals, every result shown with document, page and score.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from html import escape

import streamlit as st

from dashboard.utils.api_client import mode_label, search_evidence
from dashboard.utils.ui import callout, html, meter, page_header, section

page_header(
    "Manual search",
    "Ask a maintenance question and get the exact manual passages, with page references.",
    {"Library": "3 reference manuals", "Source": mode_label()},
)
callout("The manuals in <code>data/manuals/</code> are project-generated reference documents modelled on OEM and ISO "
        "material, not vendor originals.", "indeterminate")

examples = [
    "Outer ring fatigue flaking and kurtosis",
    "Grease selection and relubrication interval",
    "Radial internal clearance and shaft runout limits",
    "ISO 10816-3 zones and mandatory lockout",
]
pick = st.pills("Examples", examples, default=None, key="rag_example")
query = st.text_input("Question", value=pick or "", placeholder="e.g. what does high kurtosis with normal RMS indicate?")
c1, c2 = st.columns(2)
with c1:
    top_k = st.slider("Passages to return", 1, 8, 4)
with c2:
    min_sim = st.slider("Minimum similarity", 0.0, 0.9, 0.25, 0.05,
                        help="Cosine similarity between your question and a passage. Lower shows more, less relevant results.")

if st.button("Search manuals", type="primary", disabled=not query):
    with st.spinner("Searching"):
        results = search_evidence(query, top_k=top_k, min_similarity=min_sim)
    if not results:
        callout(f"No passage scored at least {min_sim:.2f}. Lower the minimum similarity or rephrase the question.", "advisory")
    else:
        section(f"{len(results)} passage{'s' if len(results) > 1 else ''} found")
        for c in results:
            with st.container(border=True):
                html(f"<div style='display:flex;justify-content:space-between;gap:1rem'><div><b>{escape(c.document_title.title())}</b>"
                     f"<div style='color:#8995A1;font-size:0.88rem'>{escape(c.document_code)}, page {c.page_number}, "
                     f"{escape(c.section_title.title())}</div></div>"
                     f"<div style='min-width:140px;color:#8995A1;font-size:0.85rem'>Similarity {c.similarity_score:.2f}"
                     f"{meter(c.similarity_score)}</div></div>")
                st.markdown(c.content)
