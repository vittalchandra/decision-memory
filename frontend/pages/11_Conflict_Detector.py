"""Cross-Document Conflict Detector page: scan projects for conflicting information."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import SEVERITY_COLORS, badge_html, inject_custom_css

st.set_page_config(page_title="Conflict Detector · Decision Memory", page_icon="⚡", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("⚡ Cross-Document Conflict Detector")
st.info(
    "Detects numeric threshold divergences, stance contradictions, and explicit `CONTRADICTS` / `SUPERSEDED` "
    "decision edges across uploaded documents. Every alert requires human review and shows verbatim evidence from both sources."
)

try:
    projects = ["All"] + [p["name"] for p in client.list_projects()]
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

c1, c2, c3 = st.columns([1.5, 1, 1])
project = c1.selectbox("Project scope", projects)
min_conf = c2.slider("Minimum confidence", 0.4, 0.95, 0.55, 0.05)
if c3.button("🔎 Scan for Conflicts", type="primary", use_container_width=True):
    with st.spinner("Scanning documents for conflicting claims..."):
        try:
            st.session_state["conflict_scan_result"] = client.scan_conflicts(
                project=project, min_confidence=min_conf
            )
        except APIClientError as exc:
            st.error(str(exc))
            st.stop()

res = st.session_state.get("conflict_scan_result")
if res:
    k1, k2, k3 = st.columns(3)
    k1.metric("Documents Scanned", res["documents_scanned"])
    k2.metric("Conflicts Flagged", res["total_conflicts"])
    k3.metric("Scan Latency", f"{res['latency_ms']:.1f} ms")

    type_filter = st.selectbox(
        "Filter by conflict type",
        ["All", "numeric_threshold", "stance_contradiction", "decision_relationship", "temporal_shift"],
    )
    items = [
        c for c in res["conflicts"]
        if type_filter == "All" or c["conflict_type"] == type_filter
    ]
    if not items:
        st.success("No conflicts match the current filter.")
    for cf in items:
        sev_col = SEVERITY_COLORS.get(cf["severity"], "#475569")
        with st.container(border=True):
            st.markdown(
                f"{badge_html(cf['severity'], sev_col)} {badge_html(cf['conflict_type'].replace('_', ' '), '#475569')} "
                f"conf `{cf['confidence']:.2f}` · {cf['summary']}",
                unsafe_allow_html=True,
            )
            a_col, b_col = st.columns(2)
            pg_a = f", p.{cf['doc_a_page']}" if cf.get("doc_a_page") else ""
            pg_b = f", p.{cf['doc_b_page']}" if cf.get("doc_b_page") else ""
            a_col.markdown(f"**Source A: {cf['doc_a_filename']}{pg_a}** (`{cf.get('doc_a_date') or 'undated'}`)\n> {cf['doc_a_quote']}")
            b_col.markdown(f"**Source B: {cf['doc_b_filename']}{pg_b}** (`{cf.get('doc_b_date') or 'undated'}`)\n> {cf['doc_b_quote']}")
            if cf.get("topic_terms"):
                st.caption(f"Shared terms: `{', '.join(cf['topic_terms'])}`")
