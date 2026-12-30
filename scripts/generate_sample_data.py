"""Generate a realistic multi-project synthetic organizational dataset (54 decisions).

Outputs:
  - data/sample_documents/*  (PDF, DOCX, TXT, MD documents + drift/load reports)
  - data/ground_truth/decisions_ground_truth.json
  - data/ground_truth/qa_benchmark.json
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "data" / "sample_documents"
GT_DIR = ROOT / "data" / "ground_truth"


def _make_decision(
    code: str,
    title: str,
    decision: str,
    date_str: str,
    project: str,
    topic: str,
    status: str = "accepted",
    rationale: list[str] | None = None,
    alternatives: list[str] | None = None,
    rejected: list[tuple[str, str | None]] | None = None,
    participants: list[str] | None = None,
    constraints: list[str] | None = None,
    assumptions: list[str] | None = None,
    supersedes: list[str] | None = None,
    reconsiders: list[str] | None = None,
    depends_on: list[str] | None = None,
    influenced_by: list[str] | None = None,
    contradicts: list[str] | None = None,
    doc_format: str = "md",
    filename: str | None = None,
    evidence: str | None = None,
) -> dict[str, Any]:
    fname = filename or f"{date_str}_{code.lower()}_{topic}.{doc_format}"
    return {
        "decision_id": code,
        "title": title,
        "decision": decision,
        "date": date_str,
        "project": project,
        "topic": topic,
        "status": status,
        "rationale": rationale if rationale is not None else [],
        "alternatives": alternatives if alternatives is not None else [],
        "rejected": rejected if rejected is not None else [],
        "participants": participants if participants is not None else ["Architecture Guild"],
        "constraints": constraints if constraints is not None else [],
        "assumptions": assumptions if assumptions is not None else [],
        "supersedes": supersedes or [],
        "reconsiders": reconsiders or [],
        "depends_on": depends_on or [],
        "influenced_by": influenced_by or [],
        "contradicts": contradicts or [],
        "doc_format": doc_format,
        "filename": fname,
        "evidence": evidence or f"{decision} Status recorded as {status}.",
    }


def build_decisions() -> list[dict[str, Any]]:
    d = _make_decision
    return [
        # ---------------- PROJECT 1: Payment Gateway (12 decisions) ----------------
        d("DEC_001", "Primary Transactional Database Selection",
          "Use PostgreSQL single-node primary with streaming replica for the Payment Gateway ledger.",
          "2026-01-12", "Payment Gateway", "database_selection", "accepted",
          rationale=["Transactional consistency (ACID)", "Relational data model for double-entry ledger", "Strong SQL audit tooling"],
          alternatives=["PostgreSQL", "MongoDB", "CockroachDB"],
          rejected=[("MongoDB", "Relational data model and strict multi-row transactions were preferred"), ("CockroachDB", None)],
          participants=["Asha Rao", "Vikram Nair", "Priya Menon"],
          constraints=["ACID compliance", "PCI-DSS auditability", "P99 write latency under 100 ms"],
          assumptions=["Daily payment database write volume stays below 150k transactions during Year 1."],
          doc_format="pdf", filename="2026-01-12_payment_db_meeting.pdf",
          evidence="PostgreSQL was selected instead of MongoDB because of relational data requirements and transactional consistency."),
        d("DEC_002", "Ledger Indexing Strategy",
          "Add composite B-tree indexes on (merchant_id, created_at) and partial index on pending settlements.",
          "2026-02-05", "Payment Gateway", "indexing_strategy", "accepted",
          rationale=["Accelerate settlement reconciliation queries", "Keep dashboard P95 below 150 ms"],
          alternatives=["Composite B-tree", "BRIN index"],
          rejected=[("BRIN index", "Merchant queries filter out of insertion order")],
          participants=["Vikram Nair", "Karan Patel"],
          constraints=["Index size under 25% of heap size"],
          depends_on=["DEC_001"],
          doc_format="md"),
        d("DEC_003", "Payment API Idempotency Keys",
          "Enforce client-generated UUID idempotency keys persisted in PostgreSQL with 48-hour TTL.",
          "2026-02-18", "Payment Gateway", "idempotency", "accepted",
          rationale=["Prevent duplicate charges on network retries", "Atomic check inside ledger transaction"],
          alternatives=["PostgreSQL unique constraint", "Redis SETNX"],
          rejected=[("Redis SETNX", "Risk of split-brain state loss relative to ledger commits")],
          depends_on=["DEC_001"], doc_format="docx"),
        d("DEC_004", "Stripe as Primary Card Processor",
          "Adopt Stripe as the primary card acquiring gateway for initial North America launch.",
          "2026-01-24", "Payment Gateway", "card_processor", "accepted",
          rationale=["Fastest developer SDK integration", "Built-in PCI Level 1 tokenization"],
          alternatives=["Stripe", "Adyen", "Braintree"],
          rejected=[("Adyen", "Higher minimum monthly volume commitment"), ("Braintree", None)],
          constraints=["PCI-DSS SAQ-A scope"],
          assumptions=["Monthly card transaction volume remains under 2M USD during H1."],
          doc_format="md"),
        d("DEC_005", "Asynchronous Webhook Delivery Queue",
          "Use Amazon SQS FIFO queues for outbound merchant payment webhooks.",
          "2026-02-26", "Payment Gateway", "webhook_queue", "accepted",
          rationale=["Ordered delivery per merchant", "Minimal operational overhead"],
          alternatives=["SQS FIFO", "Self-managed RabbitMQ"],
          rejected=[("Self-managed RabbitMQ", "Small SRE team cannot maintain clustered brokers")],
          doc_format="txt"),
        d("DEC_006", "Ledger Read Replica Routing",
          "Route merchant statement exports and reporting queries to read replicas.",
          "2026-03-04", "Payment Gateway", "read_replicas", "accepted",
          rationale=["Isolate OLTP writes from heavy CSV exports"],
          depends_on=["DEC_001"], doc_format="md"),
        d("DEC_007", "Reconsider Single-Node PostgreSQL Deployment",
          "Reconsider PostgreSQL single-node primary sizing and benchmark Citus horizontal sharding.",
          "2026-04-10", "Payment Gateway", "database_selection", "reconsidered",
          rationale=["Write amplification exceeded Q1 forecast", "P99 commit latency reached 420 ms during flash sales"],
          alternatives=["Citus sharding", "Amazon Aurora Limitless", "Partitioned single-node PostgreSQL"],
          reconsiders=["DEC_001"],
          participants=["Asha Rao", "Vikram Nair", "SRE Lead"],
          doc_format="docx", filename="2026-04-10_db_reconsideration_review.docx",
          evidence="Due to write amplification and 420 ms P99 latency, the team reconsidered DEC_001 without formally reversing PostgreSQL yet."),
        d("DEC_008", "Adopt Adyen for Multi-Currency Expansion",
          "Replace Stripe with Adyen as primary card processor for EU and APAC multi-currency acquiring.",
          "2026-06-15", "Payment Gateway", "card_processor", "superseded",
          rationale=["Lower cross-border interchange fees", "Stronger local payment method coverage"],
          alternatives=["Adyen", "Stripe"],
          rejected=[("Stripe", "Higher FX spread on EU/APAC settlement volume")],
          supersedes=["DEC_004"], doc_format="pdf",
          evidence="Adyen formally supersedes DEC_004 for multi-currency card acquiring."),
        d("DEC_009", "Synchronous Fraud Scoring Timeout",
          "Set synchronous fraud scoring RPC timeout to 350 ms with fail-open fallback for trusted merchants.",
          "2026-05-02", "Payment Gateway", "fraud_timeout", "accepted",
          rationale=["Protect checkout conversion rate during ML service latency spikes"],
          constraints=["Chargeback ratio below 0.5%"], doc_format="md"),
        d("DEC_010", "Zero-Timeout Strict Fraud Gate Proposal",
          "Proposed blocking all transactions unconditionally if fraud scoring service is unreachable.",
          "2026-05-20", "Payment Gateway", "fraud_timeout", "rejected",
          rationale=["Compliance team requested zero unscreened transactions"],
          contradicts=["DEC_009"],
          participants=["Risk Committee"], doc_format="txt"),
        d("DEC_011", "Table Partitioning for Settlement Logs",
          "Partition ledger_events table monthly by created_at to speed up vacuum and archival.",
          "2026-04-28", "Payment Gateway", "partitioning", "accepted",
          rationale=["Reduce autovacuum bloat", "Enable cheaper cold archival to S3"],
          influenced_by=["DEC_007"], depends_on=["DEC_001"], doc_format="md"),
        d("DEC_012", "Currency Precision Standardization",
          "Store all monetary amounts as BIGINT minor currency units instead of floating-point types.",
          "2026-01-19", "Payment Gateway", "currency_precision", "accepted",
          rationale=["Eliminate IEEE 754 rounding errors in financial reconciliation"],
          alternatives=["BIGINT minor units", "FLOAT64"],
          rejected=[("FLOAT64", "Rounding discrepancies unacceptable in accounting")],
          doc_format="md"),

        # ---------------- PROJECT 2: Identity & Access (11 decisions) ----------------
        d("DEC_013", "Identity Protocol Selection",
          "Adopt OAuth 2.0 Authorization Code flow with PKCE and OpenID Connect.",
          "2026-01-16", "Identity & Access", "auth_protocol", "accepted",
          rationale=["Industry standard SSO compatibility", "Eliminates implicit flow token leakage"],
          alternatives=["OIDC + PKCE", "Custom HMAC token scheme"],
          rejected=[("Custom HMAC token scheme", "High security audit burden and poor enterprise SSO support")],
          participants=["Meera Joshi", "DevSecOps Team"], doc_format="md"),
        d("DEC_014", "Session Token Format",
          "Use short-lived RS256 JWT access tokens (15 min) paired with rotated opaque refresh tokens.",
          "2026-01-29", "Identity & Access", "token_format", "accepted",
          rationale=["Stateless edge verification at API gateway", "Immediate revocation via refresh token store"],
          alternatives=["JWT + opaque refresh", "Server-side sticky sessions"],
          rejected=[("Server-side sticky sessions", "Complicates horizontal microservice scaling")],
          depends_on=["DEC_013"], doc_format="docx"),
        d("DEC_015", "Password Hashing Algorithm",
          "Use Argon2id for all stored user password hashes.",
          "2026-02-08", "Identity & Access", "password_hashing", "accepted",
          rationale=["OWASP recommendation", "Memory-hard resistance to GPU cracking"],
          alternatives=["Argon2id", "bcrypt", "SHA-256"],
          rejected=[("SHA-256", "Fast hash vulnerable to brute force"), ("bcrypt", "Less tunable against memory-hard ASIC attacks")],
          doc_format="md"),
        d("DEC_016", "Authorization Model Selection",
          "Start with Role-Based Access Control (RBAC) with fixed organization roles.",
          "2026-02-14", "Identity & Access", "authz_model", "accepted",
          rationale=["Simple mental model for Phase 1 admins", "Lower latency policy evaluation"],
          alternatives=["RBAC", "ABAC", "ReBAC"],
          rejected=[("ABAC", "Policy authoring UI too complex for MVP")],
          assumptions=["Enterprise customers require fewer than 10 custom permission roles."],
          doc_format="md"),
        d("DEC_017", "Reconsider RBAC for Enterprise Attributes",
          "Reconsider pure RBAC model and evaluate OPA-based hybrid ABAC attributes.",
          "2026-07-09", "Identity & Access", "authz_model", "reconsidered",
          rationale=["Enterprise RFPs requested region and IP-range conditional access"],
          reconsiders=["DEC_016"], doc_format="pdf"),
        d("DEC_018", "Secrets Management Platform",
          "Deploy HashiCorp Vault for dynamic database credentials and API keys.",
          "2026-02-22", "Identity & Access", "secrets_mgmt", "accepted",
          rationale=["Automated credential rotation", "Detailed access audit logs"],
          alternatives=["HashiCorp Vault", "Encrypted Git secrets"],
          rejected=[("Encrypted Git secrets", "No dynamic lease rotation")],
          doc_format="txt"),
        d("DEC_019", "Mandatory MFA for Privileged Roles",
          "Enforce WebAuthn/TOTP MFA for all admin and billing roles.",
          "2026-03-11", "Identity & Access", "mfa_policy", "accepted",
          rationale=["SOC 2 Type II requirement", "Phishing resistance with WebAuthn"],
          alternatives=["WebAuthn/TOTP", "SMS OTP"],
          rejected=[("SMS OTP", "Vulnerable to SIM-swapping attacks")],
          doc_format="md"),
        d("DEC_020", "Enterprise SAML Connector",
          "Use Keycloak federation bridge instead of building a bespoke SAML parser.",
          "2026-03-27", "Identity & Access", "saml_bridge", "accepted",
          rationale=["Avoid XML signature vulnerabilities in custom code"],
          depends_on=["DEC_013"], doc_format="md"),
        d("DEC_021", "Audit Log Retention Policy",
          "Retain immutable authentication audit logs for 7 years in S3 Object Lock.",
          "2026-04-03", "Identity & Access", "audit_retention", "accepted",
          rationale=[],  # Intentionally missing rationale to test unavailable honesty!
          constraints=["Tamper-evident compliance storage"], doc_format="txt"),
        d("DEC_022", "API Key Prefix Format",
          "Prefix all public API keys with dm_live_ or dm_test_ for secret-scanner detection.",
          "2026-04-19", "Identity & Access", "api_key_format", "accepted",
          rationale=["Enables automated GitHub push protection scanning"], doc_format="md"),
        d("DEC_023", "Session Cookie Security Flags",
          "Enforce HttpOnly, Secure, and SameSite=Lax on browser refresh cookies.",
          "2026-01-30", "Identity & Access", "cookie_flags", "accepted",
          rationale=["Mitigate XSS token theft and CSRF attacks"],
          depends_on=["DEC_014"], doc_format="md"),

        # ---------------- PROJECT 3: Analytics Platform (11 decisions) ----------------
        d("DEC_024", "Event Streaming Backbone",
          "Adopt Apache Kafka for cross-service domain event streaming.",
          "2026-01-20", "Analytics Platform", "event_streaming", "accepted",
          rationale=["Durable replayable event log", "High throughput partitioning for analytics consumers"],
          alternatives=["Apache Kafka", "RabbitMQ", "NATS"],
          rejected=[("RabbitMQ", "Lacks long-term event replay semantics"), ("NATS", None)],
          assumptions=["Peak event ingestion remains under 20k events per second."],
          doc_format="pdf"),
        d("DEC_025", "OLAP Analytics Warehouse",
          "Select ClickHouse for real-time product and merchant analytics queries.",
          "2026-02-02", "Analytics Platform", "olap_warehouse", "accepted",
          rationale=["Sub-second columnar aggregations", "Predictable self-hosted infrastructure cost"],
          alternatives=["ClickHouse", "Elasticsearch", "Snowflake"],
          rejected=[("Elasticsearch", "High storage cost for numeric aggregations"), ("Snowflake", "Per-query cost unpredictable for customer-facing dashboards")],
          depends_on=["DEC_024"], doc_format="docx"),
        d("DEC_026", "Data Lake File Format",
          "Store raw historical events in Apache Iceberg tables backed by Parquet files on S3.",
          "2026-02-16", "Analytics Platform", "lake_format", "accepted",
          rationale=["Schema evolution safety", "Time-travel snapshots for reproducible ML features"],
          alternatives=["Apache Iceberg + Parquet", "Raw CSV dumps"],
          rejected=[("Raw CSV dumps", "Poor compression and no ACID table metadata")],
          doc_format="md"),
        d("DEC_027", "Transformation Orchestration Tool",
          "Standardize SQL data transformations on dbt Core managed inside Git.",
          "2026-03-01", "Analytics Platform", "data_transforms", "accepted",
          rationale=["Version-controlled lineage DAG", "Built-in schema & freshness tests"],
          depends_on=["DEC_025"], doc_format="md"),
        d("DEC_028", "Internal BI Visualization Layer",
          "Deploy Apache Superset for internal executive and operations dashboards.",
          "2026-03-14", "Analytics Platform", "bi_tool", "accepted",
          rationale=["Open-source SQL-native integration with ClickHouse"],
          alternatives=["Apache Superset", "Tableau"],
          rejected=[("Tableau", "License cost prohibitive for 120 internal viewers")],
          depends_on=["DEC_025"], doc_format="md"),
        d("DEC_029", "Schema Registry Format",
          "Use Protobuf with Confluent-compatible Schema Registry for Kafka topics.",
          "2026-02-11", "Analytics Platform", "schema_registry", "accepted",
          rationale=["Strict backward compatibility checks in CI", "Compact wire payload"],
          alternatives=["Protobuf", "Avro", "Unvalidated JSON"],
          rejected=[("Unvalidated JSON", "Frequent silent consumer breakages")],
          depends_on=["DEC_024"], doc_format="md"),
        d("DEC_030", "Re-evaluate Managed Kafka Hosting",
          "Reconsider self-managed Kafka on EC2 and evaluate Amazon MSK Serverless.",
          "2026-08-03", "Analytics Platform", "event_streaming", "reconsidered",
          rationale=["On-call burden grew after broker rebalancing incidents"],
          reconsiders=["DEC_024"], doc_format="txt"),
        d("DEC_031", "CDC Replication Connector",
          "Adopt Debezium for PostgreSQL change-data-capture streaming into Kafka.",
          "2026-03-22", "Analytics Platform", "cdc_pipeline", "accepted",
          rationale=["Near real-time replication without polling load on OLTP primary"],
          depends_on=["DEC_001", "DEC_024"], doc_format="md"),
        d("DEC_032", "Data Retention Window in ClickHouse",
          "Keep 13 months of hot aggregated data in ClickHouse and tier older data to S3 Iceberg.",
          "2026-04-06", "Analytics Platform", "olap_retention", "accepted",
          rationale=["Balance YoY dashboard queries against SSD storage spend"],
          depends_on=["DEC_025", "DEC_026"], doc_format="md"),
        d("DEC_033", "PII Anonymization Before Warehouse Load",
          "Tokenize customer emails and phone numbers prior to writing into analytics tables.",
          "2026-03-29", "Analytics Platform", "pii_masking", "accepted",
          rationale=["GDPR minimization compliance"], doc_format="md"),
        d("DEC_034", "Deprecated Nightly ETL Batch Job",
          "Supersede legacy nightly cron ETL script with continuous Debezium + dbt incremental models.",
          "2026-05-12", "Analytics Platform", "etl_mode", "superseded",
          rationale=["24-hour reporting lag blocked fraud ops team"],
          influenced_by=["DEC_031"], doc_format="md"),

        # ---------------- PROJECT 4: ML Recommendation Engine (10 decisions) ----------------
        d("DEC_035", "Vector Database Selection",
          "Use Qdrant for dense item and user embedding retrieval.",
          "2026-01-27", "ML Recommendation Engine", "vector_db", "accepted",
          rationale=["Strong metadata payload filtering", "Rust performance and self-hostable Docker image"],
          alternatives=["Qdrant", "Pinecone", "pgvector"],
          rejected=[("Pinecone", "Vendor lock-in and data residency restrictions"), ("pgvector", "Lower recall/latency headroom at multi-million scale")],
          assumptions=["Catalog embedding count remains under 2M vectors in Year 1."],
          doc_format="docx"),
        d("DEC_036", "Embedding Backbone Model",
          "Select all-MiniLM-L6-v2 for fast initial semantic indexing of product catalogs.",
          "2026-02-07", "ML Recommendation Engine", "embedding_model", "accepted",
          rationale=["384-dim compact vectors reduce RAM footprint", "Fast GPU & CPU inference"],
          alternatives=["all-MiniLM-L6-v2", "bge-large-en-v1.5"],
          rejected=[("bge-large-en-v1.5", "3x memory footprint and slower CPU fallback")],
          depends_on=["DEC_035"], doc_format="md"),
        d("DEC_037", "Online Feature Store",
          "Use Redis Cluster for low-latency online user interaction features.",
          "2026-02-20", "ML Recommendation Engine", "feature_store", "accepted",
          rationale=["Sub-5 ms p99 key-value lookups during ranking"],
          alternatives=["Redis Cluster", "DynamoDB"],
          rejected=[("DynamoDB", "Tail latency jitter during cold partitions")],
          doc_format="md"),
        d("DEC_038", "Deep Learning Training Framework",
          "Standardize ranking model training on PyTorch 2.x.",
          "2026-01-15", "ML Recommendation Engine", "ml_framework", "accepted",
          rationale=["Team familiarity", "Mature HuggingFace and CUDA ecosystem"],
          alternatives=["PyTorch", "JAX"],
          rejected=[("JAX", "Steeper onboarding curve for product ML engineers")],
          doc_format="txt"),
        d("DEC_039", "Experiment Tracking & Model Registry",
          "Use MLflow for tracking runs, metrics, and model stage promotions.",
          "2026-02-28", "ML Recommendation Engine", "ml_tracking", "accepted",
          rationale=["Open-source self-hosted compliance", "Native artifact storage on S3"],
          doc_format="md"),
        d("DEC_040", "Shadow Deployment Before Traffic Cutover",
          "Require 7-day shadow traffic evaluation before promoting any new ranker to 100%.",
          "2026-03-19", "ML Recommendation Engine", "release_policy", "accepted",
          rationale=["Catch offline/online feature skew before hurting conversion"],
          doc_format="md"),
        d("DEC_041", "Hybrid BM25 + Dense Retrieval",
          "Combine dense Qdrant cosine similarity with BM25 lexical matching using Reciprocal Rank Fusion.",
          "2026-04-14", "ML Recommendation Engine", "retrieval_fusion", "accepted",
          rationale=["Improves exact SKU and brand-name recall by capturing lexical signals"],
          depends_on=["DEC_035", "DEC_036"], doc_format="pdf"),
        d("DEC_042", "Upgrade Embedding Model Evaluation",
          "Reconsider all-MiniLM-L6-v2 and benchmark multilingual BGE-M3 embeddings.",
          "2026-09-02", "ML Recommendation Engine", "embedding_model", "reconsidered",
          rationale=["Catalog expanded to German, French, and Hindi storefronts"],
          reconsiders=["DEC_036"], doc_format="md"),
        d("DEC_043", "Cold-Start Fallback Heuristic",
          "Serve category popularity ranking when user history has fewer than 3 interactions.",
          "2026-03-25", "ML Recommendation Engine", "cold_start", "accepted",
          rationale=[],  # Intentionally missing rationale!
          doc_format="txt"),
        d("DEC_044", "Automated Embedding Drift Monitor",
          "Run weekly KS-test distribution checks on live query vs. catalog embeddings.",
          "2026-05-09", "ML Recommendation Engine", "embedding_drift", "accepted",
          rationale=["Detect seasonal vocabulary shifts early"],
          depends_on=["DEC_036"], doc_format="md"),

        # ---------------- PROJECT 5: Cloud Infrastructure (10 decisions) ----------------
        d("DEC_045", "Container Orchestration Platform",
          "Adopt managed Kubernetes (AWS EKS) for core backend microservices.",
          "2026-01-14", "Cloud Infrastructure", "orchestration", "accepted",
          rationale=["Cloud portability", "Rich Helm/GitOps ecosystem and autoscaling"],
          alternatives=["AWS EKS", "AWS ECS", "Bare EC2"],
          rejected=[("Bare EC2", "Poor deployment reproducibility"), ("AWS ECS", "Less portable if multi-cloud becomes required")],
          constraints=["99.95% uptime SLA"], doc_format="pdf"),
        d("DEC_046", "Infrastructure as Code Tooling",
          "Standardize infrastructure provisioning on Terraform modules.",
          "2026-01-22", "Cloud Infrastructure", "iac_tool", "accepted",
          rationale=["Broad provider ecosystem", "Predictable plan/apply review flow in PRs"],
          alternatives=["Terraform", "Pulumi", "Manual console changes"],
          rejected=[("Manual console changes", "Configuration drift and zero audit trail"), ("Pulumi", None)],
          doc_format="md"),
        d("DEC_047", "CI/CD Pipeline Platform",
          "Migrate build, test, and container release workflows to GitHub Actions.",
          "2026-02-04", "Cloud Infrastructure", "cicd_platform", "accepted",
          rationale=["Tight integration with repository PR checks and OIDC AWS roles"],
          alternatives=["GitHub Actions", "Jenkins"],
          rejected=[("Jenkins", "High plugin maintenance and patching overhead")],
          doc_format="md"),
        d("DEC_048", "Observability & Distributed Tracing",
          "Standardize logs, metrics, and traces on OpenTelemetry exporting to Grafana stack.",
          "2026-02-19", "Cloud Infrastructure", "observability", "accepted",
          rationale=["Vendor-neutral instrumentation", "Correlated trace IDs across services"],
          alternatives=["OpenTelemetry + Grafana", "Datadog"],
          rejected=[("Datadog", "Projected annual spend 3x over budget")],
          depends_on=["DEC_045"], doc_format="docx"),
        d("DEC_049", "GitOps Continuous Delivery",
          "Deploy ArgoCD for declarative Kubernetes sync from Git.",
          "2026-03-08", "Cloud Infrastructure", "gitops", "accepted",
          rationale=["Automated drift reconciliation and instant rollback"],
          depends_on=["DEC_045", "DEC_047"], doc_format="md"),
        d("DEC_050", "Compute Cost Optimization with Spot Nodes",
          "Run stateless batch and ML workers on EC2 Spot instances with on-demand fallback.",
          "2026-03-21", "Cloud Infrastructure", "spot_nodes", "accepted",
          rationale=["~65% compute cost savings for interruptible workloads"],
          depends_on=["DEC_045"], doc_format="md"),
        d("DEC_051", "Multi-Region Active-Passive Failover",
          "Maintain warm standby DR region in eu-central-1 with 30-minute RTO target.",
          "2026-04-22", "Cloud Infrastructure", "disaster_recovery", "accepted",
          rationale=["Enterprise SLA commitment for regional outage resilience"],
          constraints=["RPO under 5 minutes", "RTO under 30 minutes"], doc_format="md"),
        d("DEC_052", "Replace Manual Release Freeze with Feature Flags",
          "Adopt progressive feature flags instead of weekly manual release freezes.",
          "2026-05-18", "Cloud Infrastructure", "release_flags", "accepted",
          rationale=["Faster incident rollback without redeployment"], doc_format="txt"),
        d("DEC_053", "Edge WAF & DDoS Protection",
          "Place Cloudflare WAF in front of public API ingress endpoints.",
          "2026-06-05", "Cloud Infrastructure", "edge_waf", "accepted",
          rationale=["Managed OWASP rule sets and L7 bot mitigation"], doc_format="md"),
        d("DEC_054", "Proposed Self-Managed Control Plane",
          "Proposed migrating off AWS EKS to self-managed kubeadm cluster on bare metal.",
          "2026-09-14", "Cloud Infrastructure", "orchestration", "rejected",
          rationale=["Attempt to trim managed control-plane fee"],
          rejected=[("kubeadm bare metal", "SRE capacity too small to absorb etcd upgrades and HA patching")],
          contradicts=["DEC_045"], doc_format="md"),
    ]


def _render_markdown(item: dict[str, Any]) -> str:
    lines = [
        "---",
        f"title: {item['title']}",
        f"date: {item['date']}",
        f"project: {item['project']}",
        f"type: decision_record",
        f"author: {', '.join(item['participants'])}",
        "---",
        "",
        f"# {item['title']}",
        "",
        f"Decision ID: {item['decision_id']}",
        f"Title: {item['title']}",
        f"Decision: {item['decision']}",
        f"Date: {item['date']}",
        f"Project: {item['project']}",
        f"Topic: {item['topic']}",
        f"Status: {item['status']}",
    ]
    if item["rationale"]:
        lines.append(f"Rationale: {'; '.join(item['rationale'])}")
    if item["alternatives"]:
        lines.append(f"Alternatives Considered: {'; '.join(item['alternatives'])}")
    if item["rejected"]:
        rej_strs = [f"{n} ({r})" if r else n for n, r in item["rejected"]]
        lines.append(f"Rejected Alternatives: {'; '.join(rej_strs)}")
    if item["participants"]:
        lines.append(f"Participants: {'; '.join(item['participants'])}")
    if item["constraints"]:
        lines.append(f"Constraints: {'; '.join(item['constraints'])}")
    if item["assumptions"]:
        lines.append(f"Assumptions: {'; '.join(item['assumptions'])}")
    for field, label in (
        ("supersedes", "Supersedes"),
        ("reconsiders", "Reconsiders"),
        ("depends_on", "Depends On"),
        ("influenced_by", "Influenced By"),
        ("contradicts", "Contradicts"),
    ):
        if item[field]:
            lines.append(f"{label}: {', '.join(item[field])}")
    lines.append(f"Evidence: \"{item['evidence']}\"")
    return "\n".join(lines) + "\n"


def _write_doc(item: dict[str, Any]) -> Path:
    path = SAMPLE_DIR / item["filename"]
    body = _render_markdown(item)
    fmt = item["doc_format"]

    if fmt in {"md", "txt"}:
        if fmt == "txt":
            body = body.replace("---\n", "").replace("# ", "")
        path.write_text(body, encoding="utf-8")
    elif fmt == "docx":
        doc = DocxDocument()
        doc.core_properties.title = item["title"]
        doc.core_properties.author = ", ".join(item["participants"])
        doc.add_heading(item["title"], level=1)
        for line in body.splitlines():
            if line.startswith("---") or line.startswith("# "):
                continue
            if line.strip():
                doc.add_paragraph(line.strip())
        doc.save(str(path))
    elif fmt == "pdf":
        pdf = pymupdf.open()
        page = pdf.new_page()
        page.insert_text((50, 56), item["title"], fontsize=16)
        y = 90
        for line in body.splitlines():
            if line.startswith("---") or line.startswith("# "):
                continue
            if not line.strip():
                y += 6
                continue
            # Wrap long lines nicely for PyMuPDF
            text = line.strip()
            while text:
                chunk = text[:92]
                text = text[92:]
                if y > 770:
                    page = pdf.new_page()
                    y = 56
                page.insert_text((50, y), chunk, fontsize=10)
                y += 14
        pdf.set_metadata({"title": item["title"], "author": ", ".join(item["participants"])})
        pdf.save(str(path))
        pdf.close()
    return path


def _write_drift_reports() -> list[str]:
    """Create newer operational/growth reports that naturally trigger drift alerts."""
    reports = [
        (
            "2026-03-28_payment_load_report.md",
            """---
title: Q1 Payment Gateway Load & Capacity Report
date: 2026-03-28
project: Payment Gateway
type: review_report
author: Platform SRE Team
---

# Database Write Load Observations

During Q1 peak retail campaigns, daily payment database write volume exceeded forecast and grew to 480k transactions per day.
Significant write amplification bottleneck observed on the single-node PostgreSQL ledger during evening settlement windows.
""",
        ),
        (
            "2026-06-22_card_volume_report.txt",
            """title: H1 Card Volume Growth Report
date: 2026-06-22
project: Payment Gateway
type: review_report
author: Finance Ops

Card Volume Review
Monthly card transaction volume exceeded original projections and surged to 8M USD per month in Europe and APAC.
FX settlement fees increased sharply under the initial acquiring setup.
""",
        ),
        (
            "2026-07-18_kafka_throughput_report.md",
            """---
title: Analytics Ingestion Growth Report
date: 2026-07-18
project: Analytics Platform
type: review_report
author: Data Platform Team
---

# Event Ingestion Scaling Review

Peak event ingestion exceeded original sizing and grew to 65k events per second after mobile telemetry launched.
Kafka consumer lag bottleneck caused rebalancing spikes across self-managed brokers.
""",
        ),
        (
            "2026-08-29_ml_catalog_growth.md",
            """---
title: Recommendation Catalog Scaling Audit
date: 2026-08-29
project: ML Recommendation Engine
type: review_report
author: ML Platform Team
---

# Embedding Index Scaling

Active catalog embedding count grew to 6M vectors after international storefront onboarding, exceeding the initial 2M assumption.
Memory saturation risks were flagged on the single-shard Qdrant instance during peak reindexing.
""",
        ),
    ]
    names: list[str] = []
    for fname, content in reports:
        (SAMPLE_DIR / fname).write_text(content, encoding="utf-8")
        names.append(fname)
    return names


def build_qa_benchmark() -> list[dict[str, Any]]:
    return [
        {"id": "Q01", "category": "rationale_retrieval", "question": "Why was PostgreSQL originally selected for the Payment Gateway?", "expected_decisions": ["DEC_001"], "expected_docs": ["2026-01-12_payment_db_meeting.pdf"], "expected_keywords": ["transactional consistency", "relational"], "is_supported": True},
        {"id": "Q02", "category": "rejected_alternative", "question": "Why was MongoDB rejected for the Payment Gateway database?", "expected_decisions": ["DEC_001"], "expected_docs": ["2026-01-12_payment_db_meeting.pdf"], "expected_keywords": ["mongodb", "relational"], "is_supported": True},
        {"id": "Q03", "category": "reconsideration_vs_reversal", "question": "Was the PostgreSQL single-node decision later reconsidered?", "expected_decisions": ["DEC_007", "DEC_001"], "expected_docs": ["2026-04-10_db_reconsideration_review.docx"], "expected_keywords": ["reconsidered", "not yet reversed"], "is_supported": True},
        {"id": "Q04", "category": "decision_history", "question": "What happened after the Stripe card processor decision DEC_004?", "expected_decisions": ["DEC_004", "DEC_008"], "expected_docs": ["2026-06-15_dec_008_card_processor.pdf"], "expected_keywords": ["adyen", "superseded"], "is_supported": True},
        {"id": "Q05", "category": "alternative_identification", "question": "What alternatives were considered when selecting the Payment Gateway database?", "expected_decisions": ["DEC_001"], "expected_docs": ["2026-01-12_payment_db_meeting.pdf"], "expected_keywords": ["mongodb", "cockroachdb"], "is_supported": True},
        {"id": "Q06", "category": "decision_retrieval", "question": "Why was Argon2id selected for password hashing?", "expected_decisions": ["DEC_015"], "expected_docs": ["2026-02-08_dec_015_password_hashing.md"], "expected_keywords": ["owasp", "memory-hard"], "is_supported": True},
        {"id": "Q07", "category": "rejected_alternative", "question": "Why was SMS OTP rejected for privileged MFA?", "expected_decisions": ["DEC_019"], "expected_docs": ["2026-03-11_dec_019_mfa_policy.md"], "expected_keywords": ["sim-swapping"], "is_supported": True},
        {"id": "Q08", "category": "reconsideration_vs_reversal", "question": "Was the RBAC authorization model DEC_016 reconsidered?", "expected_decisions": ["DEC_017", "DEC_016"], "expected_docs": ["2026-07-09_dec_017_authz_model.pdf"], "expected_keywords": ["reconsidered", "abac"], "is_supported": True},
        {"id": "Q09", "category": "rationale_retrieval", "question": "Why was Apache Kafka adopted for event streaming?", "expected_decisions": ["DEC_024"], "expected_docs": ["2026-01-20_dec_024_event_streaming.pdf"], "expected_keywords": ["replayable", "partitioning"], "is_supported": True},
        {"id": "Q10", "category": "rejected_alternative", "question": "Why was Elasticsearch rejected for OLAP analytics warehouse?", "expected_decisions": ["DEC_025"], "expected_docs": ["2026-02-02_dec_025_olap_warehouse.docx"], "expected_keywords": ["storage cost", "aggregations"], "is_supported": True},
        {"id": "Q11", "category": "decision_retrieval", "question": "Which vector database was selected for the ML Recommendation Engine?", "expected_decisions": ["DEC_035"], "expected_docs": ["2026-01-27_dec_035_vector_db.docx"], "expected_keywords": ["qdrant", "filtering"], "is_supported": True},
        {"id": "Q12", "category": "rejected_alternative", "question": "Why was Pinecone rejected for the recommendation vector database?", "expected_decisions": ["DEC_035"], "expected_docs": ["2026-01-27_dec_035_vector_db.docx"], "expected_keywords": ["vendor lock-in", "data residency"], "is_supported": True},
        {"id": "Q13", "category": "reconsideration_vs_reversal", "question": "Why was all-MiniLM-L6-v2 reconsidered in DEC_042?", "expected_decisions": ["DEC_042", "DEC_036"], "expected_docs": ["2026-09-02_dec_042_embedding_model.md"], "expected_keywords": ["multilingual", "bge-m3"], "is_supported": True},
        {"id": "Q14", "category": "decision_retrieval", "question": "Why did Cloud Infrastructure choose AWS EKS over bare EC2?", "expected_decisions": ["DEC_045"], "expected_docs": ["2026-01-14_dec_045_orchestration.pdf"], "expected_keywords": ["portability", "autoscaling"], "is_supported": True},
        {"id": "Q15", "category": "rejected_alternative", "question": "Why was Datadog rejected for observability?", "expected_decisions": ["DEC_048"], "expected_docs": ["2026-02-19_dec_048_observability.docx"], "expected_keywords": ["budget", "3x"], "is_supported": True},
        {"id": "Q16", "category": "conflicting_evidence", "question": "Was there a conflicting proposal against the synchronous fraud scoring timeout DEC_009?", "expected_decisions": ["DEC_009", "DEC_010"], "expected_docs": ["2026-05-20_dec_010_fraud_timeout.txt"], "expected_keywords": ["contradicts", "blocking"], "is_supported": True},
        {"id": "Q17", "category": "decision_relationships", "question": "Which decisions depend on the PostgreSQL ledger decision DEC_001?", "expected_decisions": ["DEC_001", "DEC_002"], "expected_docs": ["2026-02-05_dec_002_indexing_strategy.md"], "expected_keywords": ["depends_on"], "is_supported": True},
        {"id": "Q18", "category": "conflicting_evidence", "question": "Was the proposal to migrate off AWS EKS to kubeadm bare metal approved or rejected?", "expected_decisions": ["DEC_054", "DEC_045"], "expected_docs": ["2026-09-14_dec_054_orchestration.md"], "expected_keywords": ["rejected", "contradicts"], "is_supported": True},
        {"id": "Q19", "category": "missing_rationale", "question": "What is the documented rationale for the 7-year audit log retention decision DEC_021?", "expected_decisions": ["DEC_021"], "expected_docs": ["2026-04-03_dec_021_audit_retention.txt"], "expected_keywords": ["unavailable"], "is_supported": True},
        {"id": "Q20", "category": "decision_retrieval", "question": "Why are monetary amounts stored as BIGINT minor units instead of FLOAT64?", "expected_decisions": ["DEC_012"], "expected_docs": ["2026-01-19_dec_012_currency_precision.md"], "expected_keywords": ["rounding"], "is_supported": True},
        {"id": "Q21", "category": "unsupported_question", "question": "What blockchain protocol did we choose for NFT loyalty tokens?", "expected_decisions": [], "expected_docs": [], "expected_keywords": ["do not contain sufficient evidence"], "is_supported": False},
        {"id": "Q22", "category": "unsupported_question", "question": "Which quantum encryption hardware vendor was selected for lunar satellites?", "expected_decisions": [], "expected_docs": [], "expected_keywords": ["do not contain sufficient evidence"], "is_supported": False},
        {"id": "Q23", "category": "unsupported_question", "question": "What mobile game engine was approved for the VR headset launch?", "expected_decisions": [], "expected_docs": [], "expected_keywords": ["do not contain sufficient evidence"], "is_supported": False},
        {"id": "Q24", "category": "unsupported_question", "question": "Why did HR reject the Tokyo office relocation lease?", "expected_decisions": [], "expected_docs": [], "expected_keywords": ["do not contain sufficient evidence"], "is_supported": False},
    ]


def main() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    GT_DIR.mkdir(parents=True, exist_ok=True)

    # Clear previously generated sample documents
    for old in SAMPLE_DIR.iterdir():
        if old.is_file():
            old.unlink()

    decisions = build_decisions()
    for item in decisions:
        _write_doc(item)
    drift_files = _write_drift_reports()

    gt_path = GT_DIR / "decisions_ground_truth.json"
    gt_path.write_text(json.dumps(decisions, indent=2), encoding="utf-8")

    qa_path = GT_DIR / "qa_benchmark.json"
    qa_path.write_text(json.dumps(build_qa_benchmark(), indent=2), encoding="utf-8")

    fmt_counts: dict[str, int] = {}
    for item in decisions:
        fmt_counts[item["doc_format"]] = fmt_counts.get(item["doc_format"], 0) + 1

    print(
        f"Generated {len(decisions)} decision documents ({fmt_counts}) "
        f"+ {len(drift_files)} drift/load reports in {SAMPLE_DIR}"
    )
    print(f"Wrote ground truth to {gt_path} and {qa_path}")


if __name__ == "__main__":
    main()
