"""Initial Decision Memory schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("slug", sa.String(200), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_slug", "projects", ["slug"])

    op.create_table(
        "documents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("file_format", sa.String(20), nullable=False),
        sa.Column("doc_type", sa.String(100), nullable=True),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("file_path", sa.String(1000), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("doc_date", sa.Date(), nullable=True),
        sa.Column("author", sa.String(200), nullable=True),
        sa.Column("extraction_status", sa.String(40), nullable=False, server_default="ingested"),
        sa.Column("extraction_error", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("content_hash", name="uq_documents_content_hash"),
    )
    op.create_index("ix_documents_project_id", "documents", ["project_id"])
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])
    op.create_index("ix_documents_doc_date", "documents", ["doc_date"])
    op.create_index("ix_documents_extraction_status", "documents", ["extraction_status"])
    op.create_index("ix_documents_project_date", "documents", ["project_id", "doc_date"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(300), nullable=True),
        sa.Column("token_estimate", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("qdrant_point_id", sa.String(64), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("document_id", "chunk_index", name="uq_document_chunk_index"),
    )
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_index("ix_document_chunks_qdrant_point_id", "document_chunks", ["qdrant_point_id"])
    op.create_index("ix_chunks_document_page", "document_chunks", ["document_id", "page_number"])

    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("decision_code", sa.String(64), nullable=False, unique=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(400), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("topic_key", sa.String(200), nullable=True),
        sa.Column("decision_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="accepted"),
        sa.Column("rationale_json", sa.JSON(), nullable=False),
        sa.Column("rationale_available", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("participants_json", sa.JSON(), nullable=False),
        sa.Column("constraints_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("provenance_json", sa.JSON(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("source_section", sa.String(300), nullable=True),
        sa.Column("extraction_method", sa.String(64), nullable=False, server_default="rule_based"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.7"),
        sa.Column("manually_edited", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('proposed', 'accepted', 'rejected', 'reconsidered', 'superseded')",
            name="ck_decision_status",
        ),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_decision_confidence"),
    )
    op.create_index("ix_decisions_decision_code", "decisions", ["decision_code"])
    op.create_index("ix_decisions_project_date", "decisions", ["project_id", "decision_date"])
    op.create_index("ix_decisions_status_date", "decisions", ["status", "decision_date"])
    op.create_index("ix_decisions_topic_key", "decisions", ["topic_key"])

    op.create_table(
        "alternatives",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("decision_id", sa.Integer(), sa.ForeignKey("decisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("is_rejected", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("reason_available", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("is_inferred", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("decision_id", "name", name="uq_alternative_decision_name"),
    )
    op.create_index("ix_alternatives_decision_id", "alternatives", ["decision_id"])

    op.create_table(
        "evidence",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("decision_id", sa.Integer(), sa.ForeignKey("decisions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_id", sa.Integer(), sa.ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("section", sa.String(300), nullable=True),
        sa.Column("evidence_type", sa.String(50), nullable=False, server_default="supporting"),
        sa.Column("is_explicit", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.8"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evidence_decision_id", "evidence", ["decision_id"])
    op.create_index("ix_evidence_document_id", "evidence", ["document_id"])

    op.create_table(
        "decision_relationships",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_decision_id", sa.Integer(), sa.ForeignKey("decisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_decision_id", sa.Integer(), sa.ForeignKey("decisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relationship_type", sa.String(32), nullable=False),
        sa.Column("evidence_text", sa.Text(), nullable=True),
        sa.Column("source_document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("requires_verification", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("verified_by_user", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "relationship_type IN ('INFLUENCED', 'SUPERSEDED', 'CONTRADICTS', 'DEPENDS_ON', 'RECONSIDERED')",
            name="ck_relationship_type",
        ),
        sa.CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_relationship_confidence"),
        sa.CheckConstraint("source_decision_id != target_decision_id", name="ck_relationship_not_self"),
        sa.UniqueConstraint(
            "source_decision_id", "target_decision_id", "relationship_type",
            name="uq_decision_relationship_edge",
        ),
    )
    op.create_index("ix_decision_relationships_source", "decision_relationships", ["source_decision_id"])
    op.create_index("ix_decision_relationships_target", "decision_relationships", ["target_decision_id"])

    op.create_table(
        "drift_alerts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("decision_id", sa.Integer(), sa.ForeignKey("decisions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("trigger_document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("original_assumption", sa.Text(), nullable=False),
        sa.Column("new_information", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("supporting_quote", sa.Text(), nullable=True),
        sa.Column("supporting_page", sa.Integer(), nullable=True),
        sa.Column("severity", sa.String(20), nullable=False, server_default="medium"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.6"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('open', 'reviewed', 'dismissed', 'confirmed')", name="ck_drift_status"),
        sa.CheckConstraint("severity IN ('low', 'medium', 'high')", name="ck_drift_severity"),
    )
    op.create_index("ix_drift_alerts_decision_id", "drift_alerts", ["decision_id"])
    op.create_index("ix_drift_alerts_status", "drift_alerts", ["status"])

    op.create_table(
        "user_feedback",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("feedback_type", sa.String(50), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_user_feedback_entity", "user_feedback", ["entity_type", "entity_id"])


def downgrade() -> None:
    for table in (
        "user_feedback",
        "drift_alerts",
        "decision_relationships",
        "evidence",
        "alternatives",
        "decisions",
        "document_chunks",
        "documents",
        "projects",
    ):
        op.drop_table(table)
