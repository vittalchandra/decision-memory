"""Document Summaries page: short, detailed, and section-wise summaries with citations."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import inject_custom_css

st.set_page_config(page_title="Document Summaries · Decision Memory", page_icon="📝", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("📝 Document Summaries")
st.caption("Generate short executive summaries, detailed bullet takeaways, and section-wise summaries with page references.")

try:
    docs = client.list_documents()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

if not docs:
    st.info("No uploaded documents found yet. Upload files on the **Documents** page.")
    st.stop()

doc_map = {
    f"[{d['id']}] {d['filename']} ({d['project_name'] or 'Unassigned'}, {d['doc_date'] or 'undated'})": d
    for d in docs
}
c1, c2 = st.columns([3, 1])
selected_doc = doc_map[c1.selectbox("Select document to summarize", list(doc_map.keys()))]
mode = c2.selectbox("Summary mode", ["all", "short", "detailed", "sections"])

if st.button("Generate Summary", type="primary"):
    with st.spinner(f"Summarizing {selected_doc['filename']}..."):
        try:
            st.session_state["doc_summary_result"] = client.summarize_document(
                selected_doc["id"], mode=mode
            )
        except APIClientError as exc:
            st.error(str(exc))
            st.stop()

res = st.session_state.get("doc_summary_result")
if res and res["document_id"] == selected_doc["id"]:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Pages", res["page_count"])
    m2.metric("Sections", len(res["section_summaries"]))
    m3.metric("Linked Decisions", len(res["linked_decision_codes"]))
    m4.metric("Latency", f"{res['latency_ms']:.1f} ms")
    st.caption(
        f"Mode: `{res['generation_mode']}` · "
        f"Key terms: `{', '.join(res['key_terms'])}` · "
        f"Decisions: `{', '.join(res['linked_decision_codes']) or 'none'}`"
    )

    if res.get("short_summary"):
        st.subheader("Short Summary")
        st.info(res["short_summary"])

    if res.get("detailed_summary"):
        st.subheader("Detailed Summary")
        st.markdown(res["detailed_summary"])

    if res.get("section_summaries"):
        st.subheader("Section-wise Summaries")
        for sec in res["section_summaries"]:
            pg = f"p.{sec['page_number']}" if sec.get("page_number") else "p.?"
            with st.expander(f"§ {sec['section']} ({pg})", expanded=True):
                st.write(sec["summary"])
                if sec.get("key_points"):
                    for pt in sec["key_points"]:
                        st.markdown(f"- {pt}")
