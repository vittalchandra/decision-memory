"""Decision Analytics: visual insights on decisions, alternatives, relationships, and drift."""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import inject_custom_css

st.set_page_config(page_title="Decision Analytics · Decision Memory", page_icon="📊", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("📊 Decision Analytics")
st.caption("Quantitative view of decision velocity, statuses, rejected alternatives, relationship topology, and epistemic completeness.")

try:
    an = client.analytics()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

kpis = an["kpis"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Decisions", kpis["total_decisions"])
c2.metric("Missing Rationale", kpis["missing_rationale_count"])
c3.metric("Rejected Alternatives", kpis["rejected_alternatives_count"])
c4.metric("Unverified Links", kpis["unverified_relationships"])

r1c1, r1c2 = st.columns(2)
with r1c1:
    st.subheader("Decision Status Distribution")
    if an["status_distribution"]:
        fig = px.pie(
            names=list(an["status_distribution"].keys()),
            values=list(an["status_distribution"].values()),
            hole=0.45,
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No data yet.")

with r1c2:
    st.subheader("Decisions by Project")
    if an["decisions_by_project"]:
        fig = px.bar(
            x=list(an["decisions_by_project"].keys()),
            y=list(an["decisions_by_project"].values()),
            labels={"x": "Project", "y": "Decisions"},
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No data yet.")

r2c1, r2c2 = st.columns(2)
with r2c1:
    st.subheader("Decision Evolution Over Time (Monthly)")
    if an["decisions_by_month"]:
        fig = px.line(
            x=list(an["decisions_by_month"].keys()),
            y=list(an["decisions_by_month"].values()),
            markers=True,
            labels={"x": "Month", "y": "Decisions Recorded"},
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No dated decisions yet.")

with r2c2:
    st.subheader("Most Frequently Rejected Alternatives")
    if an["top_rejected_alternatives"]:
        fig = px.bar(
            x=list(an["top_rejected_alternatives"].values()),
            y=list(an["top_rejected_alternatives"].keys()),
            orientation="h",
            labels={"x": "Times Rejected", "y": "Alternative"},
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10), yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No rejected alternatives recorded yet.")

r3c1, r3c2 = st.columns(2)
with r3c1:
    st.subheader("Decision Relationship Types")
    if an["relationship_types"]:
        fig = px.bar(
            x=list(an["relationship_types"].keys()),
            y=list(an["relationship_types"].values()),
            labels={"x": "Relationship Type", "y": "Count"},
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No relationships recorded yet.")

with r3c2:
    st.subheader("Drift Alerts by Severity")
    if an["drift_by_severity"]:
        fig = px.pie(
            names=list(an["drift_by_severity"].keys()),
            values=list(an["drift_by_severity"].values()),
            hole=0.45,
        )
        fig.update_layout(margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No drift alerts recorded yet.")
