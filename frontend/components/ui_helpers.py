"""Shared styling and reusable UI helpers for the Streamlit dashboard."""

from __future__ import annotations

import streamlit as st

STATUS_COLORS = {
    "accepted": "#16a34a",
    "proposed": "#2563eb",
    "rejected": "#dc2626",
    "reconsidered": "#d97706",
    "superseded": "#7c3aed",
    "open": "#dc2626",
    "reviewed": "#2563eb",
    "confirmed": "#d97706",
    "dismissed": "#64748b",
}

SEVERITY_COLORS = {
    "high": "#dc2626",
    "medium": "#d97706",
    "low": "#2563eb",
}


def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .dm-hero {
            padding: 1.2rem 1.5rem;
            border-radius: 14px;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 60%, #312e81 100%);
            color: #f8fafc;
            margin-bottom: 1.2rem;
            border: 1px solid rgba(148, 163, 184, 0.2);
        }
        .dm-hero h1 { margin: 0; font-size: 1.85rem; color: #f8fafc; }
        .dm-hero p { margin: 0.35rem 0 0 0; color: #cbd5e1; font-size: 0.98rem; }
        .dm-badge {
            display: inline-block;
            padding: 0.16rem 0.55rem;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 600;
            color: #ffffff;
            letter-spacing: 0.02em;
            margin-right: 0.3rem;
        }
        .dm-card {
            padding: 1rem 1.15rem;
            border-radius: 12px;
            border: 1px solid rgba(148, 163, 184, 0.28);
            background: rgba(15, 23, 42, 0.03);
            margin-bottom: 0.8rem;
        }
        .dm-fact-box {
            padding: 1rem 1.2rem;
            border-radius: 12px;
            border: 1.5px solid #2563eb;
            background: rgba(37, 99, 235, 0.06);
        }
        .dm-hypo-box {
            padding: 1rem 1.2rem;
            border-radius: 12px;
            border: 2px dashed #d97706;
            background: rgba(217, 119, 6, 0.09);
        }
        .dm-citation {
            padding: 0.65rem 0.9rem;
            border-left: 3px solid #6366f1;
            background: rgba(99, 102, 241, 0.06);
            border-radius: 0 8px 8px 0;
            margin-bottom: 0.5rem;
            font-size: 0.88rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def badge_html(label: str, color: str | None = None) -> str:
    c = color or STATUS_COLORS.get(label.lower(), "#475569")
    return f'<span class="dm-badge" style="background:{c};">{label.upper()}</span>'


def render_citation_list(citations: list[dict]) -> None:
    if not citations:
        st.caption("No citations attached.")
        return
    for i, c in enumerate(citations, start=1):
        loc = c.get("filename", "unknown")
        if c.get("page_number"):
            loc += f", p.{c['page_number']}"
        if c.get("section"):
            loc += f" · {c['section']}"
        code_tag = f" <code>{c['decision_code']}</code>" if c.get("decision_code") else ""
        quote = (c.get("quote") or "").replace("<", "&lt;").replace(">", "&gt;")
        st.markdown(
            f'<div class="dm-citation"><strong>[{i}] {loc}</strong>{code_tag}'
            f' <span style="opacity:0.7;">({c.get("source_type", "chunk")}, score={c.get("score", 0):.3f})</span>'
            f'<br/><em>"{quote}"</em></div>',
            unsafe_allow_html=True,
        )
