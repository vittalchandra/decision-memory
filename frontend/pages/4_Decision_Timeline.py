"""Decision Archaeology & Timeline: reconstruct history and distinguish revisit vs. reversal."""

from __future__ import annotations

import networkx as nx
import plotly.graph_objects as go
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import STATUS_COLORS, badge_html, inject_custom_css

st.set_page_config(page_title="Decision Timeline · Decision Memory", page_icon="🕰️", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("🕰️ Decision Archaeology & Timeline")
st.caption("Reconstruct the complete lifecycle of any decision, separating reconsideration discussions from actual reversals.")

try:
    decisions = client.list_decisions()
    projects = ["All"] + [p["name"] for p in client.list_projects()]
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

if not decisions:
    st.info("No decisions available yet.")
    st.stop()

tab_arch, tab_graph = st.tabs(["📜 Decision Archaeology", "🕸️ Relationship Graph"])

with tab_arch:
    label_map = {
        f"{d['decision_code']} — {d['title']} ({d['project_name'] or 'Unassigned'}, {d['decision_date'] or 'undated'})": d
        for d in decisions
    }
    chosen_label = st.selectbox("Select a decision to reconstruct", list(label_map.keys()))
    chosen = label_map[chosen_label]

    arch = client.get_archaeology(chosen["decision_code"])
    verdict = arch["lifecycle_verdict"]
    verdict_colors = {
        "active_unchanged": "#16a34a",
        "discussed_again_not_reversed": "#d97706",
        "superseded_reversed": "#7c3aed",
        "contradicted": "#dc2626",
    }
    st.markdown(
        f'<div class="dm-card">'
        f'<strong>Lifecycle Verdict:</strong> {badge_html(verdict.replace("_", " "), verdict_colors.get(verdict))}<br/>'
        f'{arch["verdict_explanation"]}'
        f'</div>',
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Reconsiderations", len(arch["reconsiderations"]))
    k2.metric("Superseding Decisions", len(arch["superseding_decisions"]))
    k3.metric("Supporting Documents", len(arch["supporting_documents"]))
    k4.metric("Drift Alerts", arch["drift_alerts_count"])

    st.subheader("Chronological Timeline")
    kind_icon = {
        "original_decision": "🎯",
        "discussed_again_not_reversed": "🔄",
        "reversed_or_superseded": "⛔",
        "contradiction_flagged": "⚠️",
        "modification_or_followup": "🧩",
        "dependency": "🔗",
        "drift_alert": "🚨",
    }
    for ev in arch["timeline"]:
        icon = kind_icon.get(ev["event_kind"], "📌")
        border = "#6366f1" if ev["is_focal"] else "#d97706" if ev["event_kind"] in {"discussed_again_not_reversed", "drift_alert"} else "#7c3aed" if ev["event_kind"] == "reversed_or_superseded" else "#64748b"
        st.markdown(
            f'<div style="border-left:4px solid {border}; padding:0.7rem 1rem; margin-bottom:0.65rem; background:rgba(15,23,42,0.03); border-radius:0 10px 10px 0;">'
            f'<strong>{icon} {ev["date"]} — {ev["decision_code"] or "DRIFT"}: {ev["title"]}</strong> '
            f'{badge_html(ev["status"])}<br/>'
            f'<small><i>{ev["interpretation"]}</i></small><br/>'
            f'{ev["statement"]}<br/>'
            f'<small>Source: <code>{ev.get("source_document") or "unknown"}</code>'
            + (f' (p.{ev["source_page"]})' if ev.get("source_page") else "")
            + "</small></div>",
            unsafe_allow_html=True,
        )

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Linked Relationships")
        if arch["relationships"]:
            for r in arch["relationships"]:
                vtag = "⚠️ Needs verification" if r["requires_verification"] else "✅ Verified"
                st.markdown(
                    f"- `{r['source_code']}` **{r['relationship_type']}** `{r['target_code']}` "
                    f"(conf `{r['confidence']:.2f}`, {vtag})  \n  *{r.get('evidence_text') or ''}*"
                )
                if r["requires_verification"]:
                    if st.button(f"Verify link #{r['id']}", key=f"ver_{r['id']}"):
                        client.verify_relationship(r["id"], verified=True)
                        st.rerun()
        else:
            st.caption("No linked relationships yet.")

    with c2:
        st.subheader("Supporting Documents")
        for doc in arch["supporting_documents"]:
            st.markdown(f"- **{doc['filename']}** (`{doc.get('doc_date') or 'undated'}`, {doc.get('doc_type') or 'doc'})")

with tab_graph:
    col_g1, col_g2 = st.columns([2, 1])
    g_proj = col_g1.selectbox("Filter graph by project", projects)
    if col_g2.button("🔍 Suggest Unverified Topic Links", use_container_width=True):
        added = client.discover_unverified_links()
        st.info(f"Added {len(added)} candidate link(s) marked as requiring human verification.")
        st.rerun()

    graph_data = client.get_graph(project=g_proj)
    nodes = graph_data["nodes"]
    edges = graph_data["edges"]
    if not nodes:
        st.info("No nodes in graph.")
    else:
        G = nx.DiGraph()
        for n in nodes:
            G.add_node(n["id"], **n)
        for e in edges:
            G.add_edge(e["source"], e["target"], **e)
        pos = nx.spring_layout(G, seed=42, k=1.2)

        edge_x, edge_y = [], []
        annotations = []
        for u, v, data in G.edges(data=True):
            x0, y0 = pos[u]
            x1, y1 = pos[v]
            edge_x.extend([x0, x1, None])
            edge_y.extend([y0, y1, None])
            annotations.append(
                dict(
                    x=(x0 + x1) / 2,
                    y=(y0 + y1) / 2,
                    text=data["type"],
                    showarrow=False,
                    font=dict(size=9, color="#475569"),
                )
            )

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=edge_x,
                y=edge_y,
                line=dict(width=1.6, color="#94a3b8"),
                hoverinfo="none",
                mode="lines",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=[pos[n["id"]][0] for n in nodes],
                y=[pos[n["id"]][1] for n in nodes],
                mode="markers+text",
                text=[n["code"] for n in nodes],
                textposition="top center",
                hovertext=[f"{n['code']}: {n['title']}<br>Status: {n['status']}<br>Date: {n['date']}" for n in nodes],
                hoverinfo="text",
                marker=dict(
                    size=18,
                    color=[STATUS_COLORS.get(n["status"], "#475569") for n in nodes],
                    line=dict(width=2, color="#ffffff"),
                ),
            )
        )
        fig.update_layout(
            height=520,
            showlegend=False,
            annotations=annotations,
            margin=dict(l=10, r=10, t=20, b=10),
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
        )
        st.plotly_chart(fig, use_container_width=True)
