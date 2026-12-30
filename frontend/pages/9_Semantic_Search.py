"""Semantic Search page: cross-document vector, lexical, and hybrid search."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import badge_html, inject_custom_css

st.set_page_config(page_title="Semantic Search · Decision Memory", page_icon="🔎", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("🔎 Semantic Search Across Documents")
st.caption("Search across all uploaded PDF, DOCX, TXT, and Markdown documents using Qdrant vector similarity, BM25 lexical matching, or hybrid RRF fusion.")

try:
    projects = ["All"] + [p["name"] for p in client.list_projects()]
    docs = client.list_documents()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

doc_types = ["All"] + sorted({d["doc_type"] for d in docs if d.get("doc_type")})
formats = ["All"] + sorted({d["file_format"] for d in docs if d.get("file_format")})

query = st.text_input(
    "Search query",
    placeholder="e.g., write amplification bottleneck, GDPR anonymization, caching split-brain...",
)
f1, f2, f3, f4, f5 = st.columns([1.2, 1.2, 1, 1, 1])
mode = f1.selectbox("Search mode", ["hybrid", "semantic", "lexical"])
project = f2.selectbox("Project", projects)
doc_type = f3.selectbox("Document type", doc_types)
file_format = f4.selectbox("Format", formats)
top_k = f5.slider("Results", 3, 25, 10)

if st.button("Search Documents", type="primary", disabled=not query.strip()):
    payload = {
        "query": query.strip(),
        "mode": mode,
        "top_k": top_k,
        "project": None if project == "All" else project,
        "doc_type": None if doc_type == "All" else doc_type,
        "file_format": None if file_format == "All" else file_format,
    }
    with st.spinner("Searching Qdrant & document index..."):
        try:
            st.session_state["semantic_search_result"] = client.semantic_search(payload)
        except APIClientError as exc:
            st.error(str(exc))
            st.stop()

res = st.session_state.get("semantic_search_result")
if res:
    st.caption(
        f"Found **{res['total_hits']}** passage(s) using `{res['mode']}` mode "
        f"(`{res['embedding_backend']}`) in `{res['latency_ms']:.1f} ms`."
    )
    if not res["hits"]:
        st.info("No matching passages found. Try broadening your filters or query.")
    for i, hit in enumerate(res["hits"], start=1):
        pg = f", p.{hit['page_number']}" if hit.get("page_number") else ""
        sec = f" · § {hit['section']}" if hit.get("section") else ""
        st.markdown(
            f'<div class="dm-card">'
            f'<strong>[{i}] {hit["filename"]}{pg}</strong>{sec} '
            f'{badge_html((hit.get("file_format") or "doc").upper(), "#334155")} '
            f'<span style="opacity:0.75; font-size:0.82rem;">'
            f'vec={hit["vector_score"]:.3f} · bm25={hit["bm25_score"]:.2f} · fused={hit["fused_score"]:.4f}</span><br/>'
            f'<small>Project: <b>{hit.get("project") or "Unassigned"}</b> · Date: <code>{hit.get("doc_date") or "undated"}</code></small>'
            f'<p style="margin:0.45rem 0 0 0;">{hit["snippet"]}</p>'
            f'</div>',
            unsafe_allow_html=True,
        )
        with st.expander(f"View full chunk text — {hit['filename']}{pg}"):
            st.text(hit["full_text"])
