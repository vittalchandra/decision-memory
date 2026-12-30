"""Document Management page: upload, inspect, reprocess, and delete documents."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from api_client import APIClientError, DecisionMemoryClient
from components.ui_helpers import inject_custom_css

st.set_page_config(page_title="Documents · Decision Memory", page_icon="📄", layout="wide")
inject_custom_css()
client = DecisionMemoryClient()

st.title("📄 Document Management")
st.caption("Upload PDF, DOCX, TXT, or Markdown files. Duplicates are automatically detected via SHA-256 hashing.")

with st.expander("Upload New Document(s)", expanded=True):
    col1, col2 = st.columns([2, 1])
    with col1:
        uploaded_files = st.file_uploader(
            "Select organizational documents",
            type=["pdf", "docx", "txt", "md", "markdown"],
            accept_multiple_files=True,
        )
    with col2:
        project_override = st.text_input("Project Name (optional override)", placeholder="e.g., Payment Gateway")
        auto_extract = st.checkbox("Auto-extract decisions & index vectors", value=True)

    if st.button("Ingest Uploaded Documents", type="primary", disabled=not uploaded_files):
        for uf in uploaded_files or []:
            with st.spinner(f"Processing {uf.name}..."):
                try:
                    res = client.upload_document(
                        filename=uf.name,
                        content=uf.getvalue(),
                        content_type=uf.type or "application/octet-stream",
                        project=project_override.strip() or None,
                        auto_extract=auto_extract,
                    )
                    if res["is_duplicate"]:
                        st.warning(res["message"])
                    else:
                        st.success(res["message"])
                except APIClientError as exc:
                    st.error(f"Failed to upload {uf.name}: {exc}")
        st.rerun()

st.markdown("---")
st.subheader("Uploaded Documents Repository")

try:
    docs = client.list_documents()
except APIClientError as exc:
    st.error(str(exc))
    st.stop()

if not docs:
    st.info("No documents ingested yet.")
    st.stop()

rows = [
    {
        "ID": d["id"],
        "Filename": d["filename"],
        "Format": d["file_format"].upper(),
        "Type": d["doc_type"] or "general",
        "Project": d["project_name"] or "Unassigned",
        "Date": d["doc_date"] or "undated",
        "Pages": d["page_count"],
        "Chunks": d["chunk_count"],
        "Decisions": d["decision_count"],
        "Status": d["extraction_status"],
    }
    for d in docs
]
st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

st.markdown("### Manage Document")
doc_map = {f"[{d['id']}] {d['filename']} ({d['extraction_status']})": d for d in docs}
selected_label = st.selectbox("Select a document", list(doc_map.keys()))
selected_doc = doc_map[selected_label]

m1, m2, m3 = st.columns([2, 1, 1])
with m1:
    st.caption(
        f"Hash: `{selected_doc['content_hash'][:16]}...` · "
        f"Size: `{selected_doc['file_size_bytes']:,} bytes` · "
        f"Author: `{selected_doc['author'] or 'unavailable'}`"
    )
    if selected_doc.get("extraction_error"):
        st.error(selected_doc["extraction_error"])
with m2:
    if st.button("🔄 Reprocess Document", use_container_width=True):
        with st.spinner("Reprocessing decisions, Qdrant vectors, and drift scan..."):
            res = client.reprocess_document(selected_doc["id"])
        st.success(
            f"Extracted {res['extracted_decisions']} decision(s), "
            f"re-indexed {res['indexed_chunks']} chunk(s)."
        )
        st.rerun()
with m3:
    if st.button("🗑️ Delete Document", use_container_width=True):
        client.delete_document(selected_doc["id"])
        st.success(f"Deleted {selected_doc['filename']}.")
        st.rerun()
