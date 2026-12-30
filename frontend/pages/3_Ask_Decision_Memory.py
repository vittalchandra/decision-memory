"""Ask Decision Memory: conversational Hybrid RAG with evidence citations."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import inject_custom_css, render_citation_list

st.set_page_config(page_title="Ask Decision Memory", page_icon="💬", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("💬 Ask Decision Memory")
st.caption("Hybrid RAG combining Qdrant semantic search, BM25 lexical search, structured SQL decisions, and relationship graph expansion.")

try:
    projects = ["All"] + [p["name"] for p in client.list_projects()]
    all_docs = client.list_documents()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

with st.sidebar:
    st.markdown("### Retrieval Filters")
    proj_filter = st.selectbox("Project scope", projects)
    doc_label_map = {f"[{d['id']}] {d['filename']}": d["id"] for d in all_docs}
    selected_doc_labels = st.multiselect(
        "Scope to specific documents (optional)",
        list(doc_label_map.keys()),
    )
    scoped_doc_ids = [doc_label_map[l] for l in selected_doc_labels] or None
    use_followup_ctx = st.checkbox("Use conversation history for follow-ups", value=True)
    if st.button("🧹 Clear Conversation", use_container_width=True):
        st.session_state["chat_history"] = []
        st.rerun()
    d_from = st.date_input("From date", value=None, key="chat_d_from")
    d_to = st.date_input("To date", value=None, key="chat_d_to")
    top_k = st.slider("Top-K chunks", min_value=2, max_value=12, value=6)
    st.markdown("### Example Questions")
    examples = [
        "Why was PostgreSQL originally selected and why was MongoDB rejected?",
        "Was it later reconsidered or reversed?",
        "What changed after the original Payment Gateway database decision?",
        "Why was Kafka chosen for event streaming?",
        "What Kubernetes GPU autoscaler did we select for satellite telemetry?",
    ]
    for ex in examples:
        if st.button(ex, use_container_width=True):
            st.session_state["pending_question"] = ex

if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

for msg in st.session_state["chat_history"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg["role"] == "assistant" and msg.get("meta"):
            meta = msg["meta"]
            if not meta["sufficient_evidence"]:
                st.warning("Insufficient evidence in uploaded documents.")
            st.caption(
                f"Confidence: `{meta['confidence']:.2f}` · "
                f"Latency: `{meta['latency_ms']:.1f} ms` · "
                f"Provider: `{meta['llm_provider']}` · "
                f"Breakdown: `{meta['retrieval_breakdown']}`"
            )
            if meta.get("citations"):
                with st.expander(f"📚 Source Citations ({len(meta['citations'])})", expanded=True):
                    render_citation_list(meta["citations"])
            if meta.get("relationships_used"):
                with st.expander(f"🔗 Relationships Used ({len(meta['relationships_used'])})"):
                    for r in meta["relationships_used"]:
                        vflag = " *(needs verification)*" if r["requires_verification"] else ""
                        st.markdown(
                            f"- `{r['source_code']}` **{r['relationship_type']}** `{r['target_code']}`{vflag}: "
                            f"{r.get('evidence_text') or ''}"
                        )

prompt = st.chat_input("Ask about organizational decisions, rationale, alternatives, or history...")
if "pending_question" in st.session_state:
    prompt = st.session_state.pop("pending_question")

if prompt:
    st.session_state["chat_history"].append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Searching decision graph, Qdrant, and evidence..."):
            try:
                if use_followup_ctx or scoped_doc_ids:
                    prior_turns = [
                        {"role": m["role"], "content": m["content"]}
                        for m in st.session_state["chat_history"][:-1][-8:]
                    ]
                    res = client.conversational_qa(
                        prompt,
                        history=prior_turns if use_followup_ctx else [],
                        project=proj_filter,
                        document_ids=scoped_doc_ids,
                        date_from=d_from.isoformat() if d_from else None,
                        date_to=d_to.isoformat() if d_to else None,
                        top_k=top_k,
                    )
                else:
                    res = client.chat(
                        prompt,
                        project=proj_filter,
                        date_from=d_from.isoformat() if d_from else None,
                        date_to=d_to.isoformat() if d_to else None,
                        top_k=top_k,
                    )
            except APIClientError as exc:
                st.error(str(exc))
                st.stop()
        if res.get("is_follow_up"):
            st.caption(f"↪ Follow-up resolved query: `{res.get('resolved_query')}`")
        st.markdown(res["answer"])
        if not res["sufficient_evidence"]:
            st.warning("Insufficient evidence in uploaded documents.")
        st.caption(
            f"Confidence: `{res['confidence']:.2f}` · "
            f"Latency: `{res['latency_ms']:.1f} ms` · "
            f"Provider: `{res['llm_provider']}` · "
            f"Breakdown: `{res['retrieval_breakdown']}`"
        )
        if res.get("citations"):
            with st.expander(f"📚 Source Citations ({len(res['citations'])})", expanded=True):
                render_citation_list(res["citations"])
        st.session_state["chat_history"].append(
            {"role": "assistant", "content": res["answer"], "meta": res}
        )
