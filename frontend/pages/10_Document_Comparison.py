"""Multi-Document Comparison page: consolidated summaries, similarity matrix, and conflicts."""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import SEVERITY_COLORS, badge_html, inject_custom_css

st.set_page_config(page_title="Document Comparison · Decision Memory", page_icon="⚖️", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("⚖️ Multi-Document Comparison & Consolidated Summary")
st.caption("Select 2 to 10 documents to compare side-by-side, compute semantic similarity, synthesize a consolidated summary, and flag conflicting claims.")

try:
    docs = client.list_documents()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

if len(docs) < 2:
    st.info("Upload at least 2 documents to use multi-document comparison.")
    st.stop()

label_map = {
    f"[{d['id']}] {d['filename']} ({d['project_name'] or 'Unassigned'}, {d['doc_date'] or 'undated'})": d["id"]
    for d in docs
}
default_labels = list(label_map.keys())[: min(3, len(label_map))]
chosen_labels = st.multiselect(
    "Select documents to compare (2–10)",
    list(label_map.keys()),
    default=default_labels,
    max_selections=10,
)
focus_query = st.text_input("Optional comparison focus", placeholder="e.g., scalability assumptions, database choice, security trade-offs")

if st.button("Compare Selected Documents", type="primary", disabled=len(chosen_labels) < 2):
    doc_ids = [label_map[lbl] for lbl in chosen_labels]
    with st.spinner("Comparing documents and checking for conflicts..."):
        try:
            st.session_state["doc_compare_result"] = client.compare_documents(doc_ids, focus_query)
        except APIClientError as exc:
            st.error(str(exc))
            st.stop()

res = st.session_state.get("doc_compare_result")
if res:
    st.subheader("Consolidated Summary")
    st.info(res["consolidated_summary"])
    st.caption(f"Generation mode: `{res['generation_mode']}` · Latency: `{res['latency_ms']:.1f} ms`")

    c1, c2 = st.columns([1.3, 1])
    with c1:
        st.subheader("Shared Topics")
        if res["shared_topics"]:
            st.write(", ".join(f"`{t}`" for t in res["shared_topics"]))
        else:
            st.caption("No strong shared vocabulary terms detected.")
    with c2:
        st.subheader("Pairwise Semantic Similarity")
        names = [d["filename"][:22] for d in res["documents"]]
        fig = px.imshow(
            res["similarity_matrix"],
            x=names,
            y=names,
            zmin=0.0,
            zmax=1.0,
            text_auto=True,
            color_continuous_scale="Blues",
        )
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("Side-by-Side Document Profiles")
    cols = st.columns(min(len(res["documents"]), 3))
    for idx, prof in enumerate(res["documents"]):
        with cols[idx % len(cols)]:
            with st.container(border=True):
                st.markdown(f"**{prof['filename']}**")
                st.caption(
                    f"`{prof.get('doc_date') or 'undated'}` · `{prof.get('project_name') or 'Unassigned'}` · "
                    f"{prof['page_count']} p."
                )
                st.write(prof["short_summary"])
                st.caption(f"Unique terms: `{', '.join(prof['unique_topics']) or 'none'}`")
                if prof["linked_decisions"]:
                    st.caption(f"Decisions: `{', '.join(prof['linked_decisions'])}`")

    st.subheader(f"Conflicts & Divergences Detected ({len(res['conflicts'])})")
    if not res["conflicts"]:
        st.success("No direct conflicts or divergences flagged between the selected documents.")
    for cf in res["conflicts"]:
        sev_col = SEVERITY_COLORS.get(cf["severity"], "#475569")
        with st.container(border=True):
            st.markdown(
                f"{badge_html(cf['severity'], sev_col)} {badge_html(cf['conflict_type'].replace('_', ' '), '#475569')} "
                f"conf `{cf['confidence']:.2f}` — {cf['summary']}",
                unsafe_allow_html=True,
            )
            a_col, b_col = st.columns(2)
            pg_a = f", p.{cf['doc_a_page']}" if cf.get("doc_a_page") else ""
            pg_b = f", p.{cf['doc_b_page']}" if cf.get("doc_b_page") else ""
            a_col.markdown(f"**{cf['doc_a_filename']}{pg_a}** (`{cf.get('doc_a_date') or 'undated'}`)\n> {cf['doc_a_quote']}")
            b_col.markdown(f"**{cf['doc_b_filename']}{pg_b}** (`{cf.get('doc_b_date') or 'undated'}`)\n> {cf['doc_b_quote']}")
