"""Decision Drift Detection: review potential changes in underlying assumptions."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import SEVERITY_COLORS, STATUS_COLORS, badge_html, inject_custom_css

st.set_page_config(page_title="Decision Drift · Decision Memory", page_icon="🚨", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("🚨 Decision Drift Detection")
st.info(
    "Drift alerts are **recommendations for human review only**. "
    "Decision Memory never automatically reverses or supersedes an organizational decision."
)

try:
    projects = ["All"] + [p["name"] for p in client.list_projects()]
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

c1, c2, c3 = st.columns([1, 1, 1])
status_filter = c1.selectbox("Alert Status", ["All", "open", "confirmed", "reviewed", "dismissed"])
project_filter = c2.selectbox("Project", projects)
if c3.button("🔎 Run Drift Scan Now", type="primary", use_container_width=True):
    with st.spinner("Scanning newer documents against decision assumptions..."):
        res = client.scan_drift()
    st.success(f"Scan complete: {res['new_alerts']} new drift alert(s) created.")
    st.rerun()

alerts = client.list_drift_alerts(status=status_filter, project=project_filter)
st.caption(f"Displaying **{len(alerts)}** drift alert(s).")

if not alerts:
    st.success("No drift alerts match the current filter.")
    st.stop()

for alert in alerts:
    sev_color = SEVERITY_COLORS.get(alert["severity"], "#475569")
    st_color = STATUS_COLORS.get(alert["status"], "#475569")
    with st.container(border=True):
        top_l, top_r = st.columns([3, 1])
        with top_l:
            st.markdown(
                f"{badge_html(alert['severity'], sev_color)} {badge_html(alert['status'], st_color)} "
                f"**{alert['decision_code']} — {alert['decision_title']}** ({alert.get('project_name') or 'Unassigned'})",
                unsafe_allow_html=True,
            )
        with top_r:
            st.caption(f"Confidence: `{alert['confidence']:.2f}`")

        st.markdown(f"**Original Assumption:** {alert['original_assumption']}")
        st.markdown(f"**New Information:** {alert['new_information']}")
        st.markdown(f"**Reason for Flagging:** {alert['reason']}")
        st.caption(
            f"Trigger Document: `{alert.get('trigger_document_name') or 'unknown'}`"
            + (f" (p.{alert['supporting_page']})" if alert.get("supporting_page") else "")
        )

        b1, b2, b3, b4 = st.columns([1, 1, 1, 2])
        note = b4.text_input("Review note", key=f"note_{alert['id']}", placeholder="Optional reviewer comment")
        if b1.button("✅ Confirm", key=f"conf_{alert['id']}", use_container_width=True):
            client.review_drift(alert["id"], "confirmed", note)
            st.rerun()
        if b2.button("👁️ Mark Reviewed", key=f"rev_{alert['id']}", use_container_width=True):
            client.review_drift(alert["id"], "reviewed", note)
            st.rerun()
        if b3.button("Dismiss", key=f"dis_{alert['id']}", use_container_width=True):
            client.review_drift(alert["id"], "dismissed", note)
            st.rerun()
