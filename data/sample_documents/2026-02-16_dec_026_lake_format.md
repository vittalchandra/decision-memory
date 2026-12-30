---
title: Data Lake File Format
date: 2026-02-16
project: Analytics Platform
type: decision_record
author: Architecture Guild
---

# Data Lake File Format

Decision ID: DEC_026
Title: Data Lake File Format
Decision: Store raw historical events in Apache Iceberg tables backed by Parquet files on S3.
Date: 2026-02-16
Project: Analytics Platform
Topic: lake_format
Status: accepted
Rationale: Schema evolution safety; Time-travel snapshots for reproducible ML features
Alternatives Considered: Apache Iceberg + Parquet; Raw CSV dumps
Rejected Alternatives: Raw CSV dumps (Poor compression and no ACID table metadata)
Participants: Architecture Guild
Evidence: "Store raw historical events in Apache Iceberg tables backed by Parquet files on S3. Status recorded as accepted."
