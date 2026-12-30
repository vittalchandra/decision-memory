"""Counterfactual Decision Explorer: strict separation of Historical Facts vs. Hypothetical Analysis."""

from __future__ import annotations

import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import badge_html, inject_custom_css

st.set_page_config(page_title="Counterfactual Explorer · Decision Memory", page_icon="🔀", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("🔀 Counterfactual Decision Explorer")
st.caption("Compare what actually happened (Historical Facts) against clearly labeled hypothetical what-if exploration.")

try:
    decisions = client.list_decisions()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

if not decisions:
    st.info("No decisions available yet.")
    st.stop()

label_map = {f"{d['decision_code']} — {d['title']} ({d['project_name'] or 'Unassigned'})": d for d in decisions}
selected = label_map[st.selectbox("Select a decision", list(label_map.keys()))]
overview = client.get_counterfactual(selected["decision_code"])
facts = overview["historical_facts"]

col_fact, col_hypo = st.columns(2)

with col_fact:
    st.markdown(
        f'<div class="dm-fact-box">'
        f'{badge_html("HISTORICAL FACT", "#2563eb")} '
        f'<h3 style="margin-top:0.4rem;">{facts["decision_code"]}: {facts["title"]}</h3>'
        f'<p><strong>Selected Decision:</strong> {facts["selected_decision"]}</p>'
        f'<p><strong>Date:</strong> <code>{facts.get("decision_date") or "unavailable"}</code> · '
        f'<strong>Status:</strong> <code>{facts["status"]}</code></p>'
        f'<p><strong>Source:</strong> <code>{facts.get("source_document") or "unknown"}</code></p>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.markdown("#### Rejected Alternatives (Documented)")
    if facts["rejected_alternatives"]:
        for alt in facts["rejected_alternatives"]:
            reason = alt["rejection_reason"] if alt["reason_available"] else "unavailable (not documented)"
            st.markdown(f"- **{alt['name']}**: {reason}")
    else:
        st.caption("No rejected alternatives documented for this decision.")

    st.markdown("#### Constraints")
    for c in facts["constraints"] or ["None documented."]:
        st.markdown(f"- {c}")

    if facts["downstream_decisions"]:
        st.markdown("#### Downstream Linked Decisions")
        for dd in facts["downstream_decisions"]:
            st.markdown(f"- `{dd['decision_code']}` ({dd['title']}) — `{dd['relationship_type']}`")

with col_hypo:
    rejected_names = [r["name"] for r in facts["rejected_alternatives"]]
    options = rejected_names + ["Custom hypothetical option..."]
    picked = st.selectbox("Explore hypothetical alternative", options)
    if picked == "Custom hypothetical option...":
        alt_name = st.text_input("Enter hypothetical alternative name", placeholder="e.g., DynamoDB")
    else:
        alt_name = picked
    scenario_note = st.text_area(
        "Optional hypothetical assumption",
        placeholder="e.g., What if transactional joins were not required?",
    )
    if st.button("Run Hypothetical Exploration", type="primary", disabled=not alt_name.strip()):
        result = client.explore_counterfactual(selected["id"], alt_name.strip(), scenario_note)
        st.session_state["cf_result"] = result

    cf_res = st.session_state.get("cf_result")
    if cf_res and cf_res["historical_facts"]["decision_id"] == selected["id"]:
        hypo = cf_res["hypothetical_analysis"]
        st.markdown(
            f'<div class="dm-hypo-box">'
            f'{badge_html("HYPOTHETICAL — NOT HISTORICAL", "#d97706")}'
            f'<h4 style="margin-top:0.5rem;">What if we had chosen: {hypo["alternative_explored"]}?</h4>'
            f'<p><small>{hypo["disclaimer"]}</small></p>'
            f'</div>',
            unsafe_allow_html=True,
        )
        st.markdown("**Documented Barriers**")
        for b in hypo["documented_barriers"]:
            st.markdown(f"- {b}")
        st.markdown("**Constraints Requiring Revalidation**")
        for c in hypo["constraints_requiring_revalidation"]:
            st.markdown(f"- {c}")
        st.markdown("**Potentially Impacted Downstream Decisions**")
        for imp in hypo["potentially_impacted_downstream_decisions"] or ["No downstream linked decisions documented."]:
            st.markdown(f"- {imp}")
        st.markdown("**Analytical Notes (Hypothetical)**")
        for n in hypo["analytical_notes"]:
            st.markdown(f"- {n}")
