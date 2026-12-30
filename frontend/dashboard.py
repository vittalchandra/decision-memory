"""Decision Memory — Streamlit Dashboard Entrypoint."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import SEVERITY_COLORS, badge_html, inject_custom_css

st.set_page_config(
    page_title="Decision Memory",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)
inject_custom_css()

client = DecisionMemoryClient()

st.markdown(
    """
    <div class="dm-hero">
      <h1>🧠 Decision Memory</h1>
      <p>Evidence-Based Organizational Decision Reconstruction, Archaeology, Drift Detection & Hybrid RAG Intelligence</p>
    </div>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("### System Status")
    try:
        health = client.health()
        st.success(f"API Online · v{health['version']}")
        st.caption(
            f"DB: `{health['database_backend']}` · "
            f"Vector: `{health['qdrant_mode']}` · "
            f"LLM: `{health['llm_provider']}`"
        )
        st.caption(f"Embeddings: `{health['embedding_model']}`")
    except APIClientError as exc:
        st.error("FastAPI Backend Offline")
        st.caption(str(exc))
        st.code("uvicorn app.main:app --reload", language="bash")
        st.stop()

try:
    analytics = client.analytics()
    drift_alerts = client.list_drift_alerts(status="open")
except APIClientError as exc:
    st.error(f"Failed to load dashboard data: {exc}")
    st.stop()

kpis = analytics["kpis"]
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Uploaded Documents", kpis["total_documents"])
c2.metric("Extracted Decisions", kpis["total_decisions"])
c3.metric("Projects", kpis["total_projects"])
c4.metric("Linked Relationships", kpis["linked_relationships"])
c5.metric("Open Drift Alerts", kpis["open_drift_alerts"])

st.markdown("---")

left, right = st.columns([3, 2])
with left:
    st.subheader("Recent Organizational Decisions")
    recent = analytics.get("recent_decisions", [])
    if recent:
        df = pd.DataFrame(recent)
        st.dataframe(
            df[["decision_code", "decision_date", "project", "status", "title", "source_document"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No decisions extracted yet. Go to **Documents** to upload files or run the seed script.")

with right:
    st.subheader("Potential Decision Drift Alerts")
    if drift_alerts:
        for alert in drift_alerts[:5]:
            sev = alert["severity"]
            st.markdown(
                f'<div class="dm-card">'
                f'{badge_html(sev, SEVERITY_COLORS.get(sev))} '
                f'<strong>{alert["decision_code"]}</strong> · {alert["decision_title"]}<br/>'
                f'<small><b>Assumption:</b> {alert["original_assumption"][:140]}</small><br/>'
                f'<small><b>New evidence:</b> {alert["new_information"][:160]}</small>'
                f'</div>',
                unsafe_allow_html=True,
            )
    else:
        st.success("No open assumption drift alerts.")

st.markdown("---")
st.subheader("Document Intelligence Suite")
d1, d2, d3, d4 = st.columns(4)
d1.info("📝 **Document Summaries**\nShort, detailed & section-wise summaries with page references.")
d2.info("🔎 **Semantic Search**\nHybrid Qdrant + BM25 passage search across all uploaded formats.")
d3.info("⚖️ **Document Comparison**\nConsolidated multi-doc summaries, similarity matrix & differences.")
d4.info("⚡ **Conflict Detector**\nCross-document numeric, stance & decision contradictions with quotes.")

st.markdown("---")
st.markdown(
    "**Quick Epistemic Health:** "
    f"`{kpis['missing_rationale_count']}` decisions marked rationale *unavailable* · "
    f"`{kpis['missing_rejection_reason_count']}` rejected alternatives with *unavailable* reason · "
    f"`{kpis['unverified_relationships']}` relationships awaiting human verification · "
    f"`{kpis['manually_edited_count']}` manually verified/edited decisions."
)
