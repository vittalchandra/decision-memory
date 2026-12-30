"""Decision Explorer: browse, filter, inspect provenance, and manually correct decisions."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import badge_html, inject_custom_css

st.set_page_config(page_title="Decision Explorer · Decision Memory", page_icon="🗂️", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("🗂️ Decision Explorer")
st.caption("Browse extracted decisions with explicit vs. inferred provenance and inline human-in-the-loop editing.")

try:
    projects = ["All"] + [p["name"] for p in client.list_projects()]
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

f1, f2, f3, f4 = st.columns([2, 1, 1, 1])
query = f1.text_input("Search decisions", placeholder="e.g., PostgreSQL, DEC_001, caching...")
project_filter = f2.selectbox("Project", projects)
status_filter = f3.selectbox("Status", ["All", "proposed", "accepted", "rejected", "reconsidered", "superseded"])
date_from = f4.date_input("From date", value=None)

decisions = client.list_decisions(
    query=query or None,
    project=project_filter,
    status=status_filter,
    date_from=date_from.isoformat() if date_from else None,
)

st.caption(f"Showing **{len(decisions)}** decision record(s).")
if not decisions:
    st.info("No decisions match the current filters.")
    st.stop()

df = pd.DataFrame(
    [
        {
            "Code": d["decision_code"],
            "Date": d["decision_date"] or "undated",
            "Project": d["project_name"] or "Unassigned",
            "Status": d["status"],
            "Title": d["title"],
            "Confidence": f"{d['confidence']:.2f}",
            "Manual Edit": "Yes" if d["manually_edited"] else "No",
            "Source": d["source_document_name"] or "—",
        }
        for d in decisions
    ]
)
st.dataframe(df, use_container_width=True, hide_index=True)

st.markdown("---")
label_map = {f"{d['decision_code']} — {d['title']} ({d['status']})": d for d in decisions}
selected = label_map[st.selectbox("Inspect decision details", list(label_map.keys()))]

st.markdown(
    f"### {selected['decision_code']}: {selected['title']} {badge_html(selected['status'])}",
    unsafe_allow_html=True,
)
st.write(f"**Decision Statement:** {selected['statement']}")

meta_col1, meta_col2, meta_col3, meta_col4 = st.columns(4)
meta_col1.write(f"**Date:** `{selected['decision_date'] or 'unavailable'}`")
meta_col2.write(f"**Project:** `{selected['project_name'] or 'unavailable'}`")
meta_col3.write(f"**Source:** `{selected['source_document_name'] or 'unavailable'}`" + (f" (p.{selected['source_page']})" if selected.get("source_page") else ""))
meta_col4.write(f"**Method:** `{selected['extraction_method']}` · conf `{selected['confidence']:.2f}`")

c_left, c_right = st.columns(2)
with c_left:
    st.markdown("**Rationale**")
    if selected["rationale"]:
        for r in selected["rationale"]:
            st.markdown(f"- {r}")
    else:
        st.warning("Rationale: **unavailable** (not explicitly documented).")

    st.markdown("**Constraints**")
    if selected["constraints"]:
        for c in selected["constraints"]:
            st.markdown(f"- {c}")
    else:
        st.caption("None documented.")

    st.markdown("**Assumptions**")
    if selected["assumptions"]:
        for a in selected["assumptions"]:
            st.markdown(f"- {a}")
    else:
        st.caption("None documented.")

with c_right:
    st.markdown("**Alternatives & Rejected Options**")
    if selected["alternatives"]:
        for alt in selected["alternatives"]:
            kind = "REJECTED" if alt["is_rejected"] else "CONSIDERED"
            reason = alt["rejection_reason"] if alt["reason_available"] else "unavailable"
            inferred_tag = " *(inferred)*" if alt["is_inferred"] else ""
            if alt["is_rejected"]:
                st.markdown(f"- **{alt['name']}** (`{kind}`): {reason}{inferred_tag}")
            else:
                st.markdown(f"- **{alt['name']}** (`{kind}`)")
    else:
        st.caption("No alternatives documented.")

    st.markdown("**Participants**")
    st.write(", ".join(selected["participants"]) if selected["participants"] else "unavailable")

    st.markdown("**Provenance (Explicit vs. Inferred)**")
    prov = selected.get("provenance", {})
    st.caption(
        f"Explicit fields: `{', '.join(prov.get('explicit_fields', [])) or 'none'}`  \n"
        f"Inferred fields: `{', '.join(prov.get('inferred_fields', [])) or 'none'}`"
    )

if selected.get("evidence"):
    st.markdown("**Supporting Verbatim Evidence**")
    for ev in selected["evidence"]:
        st.info(
            f'"{ev["quote"]}" — *{ev.get("document_filename") or "unknown"}'
            + (f", p.{ev['page_number']}" if ev.get("page_number") else "")
            + "*"
        )

with st.expander("✏️ Manually Correct This Decision"):
    with st.form("edit_decision_form"):
        new_title = st.text_input("Title", value=selected["title"])
        new_statement = st.text_area("Decision Statement", value=selected["statement"])
        statuses = ["proposed", "accepted", "rejected", "reconsidered", "superseded"]
        new_status = st.selectbox("Status", statuses, index=statuses.index(selected["status"]))
        new_rationale_txt = st.text_area(
            "Rationale (one item per line)", value="\n".join(selected["rationale"])
        )
        new_assumptions_txt = st.text_area(
            "Assumptions (one item per line)", value="\n".join(selected["assumptions"])
        )
        comment = st.text_input("Correction note", placeholder="Why was this updated?")
        submitted = st.form_submit_button("Save Manual Correction", type="primary")
        if submitted:
            payload = {
                "title": new_title,
                "statement": new_statement,
                "status": new_status,
                "rationale": [x.strip() for x in new_rationale_txt.splitlines() if x.strip()],
                "assumptions": [x.strip() for x in new_assumptions_txt.splitlines() if x.strip()],
                "comment": comment or "Updated via Decision Explorer",
            }
            client.update_decision(selected["id"], payload)
            st.success("Decision updated and marked as manually verified.")
            st.rerun()
