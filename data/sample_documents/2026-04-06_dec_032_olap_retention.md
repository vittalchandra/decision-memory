---
title: Data Retention Window in ClickHouse
date: 2026-04-06
project: Analytics Platform
type: decision_record
author: Architecture Guild
---

# Data Retention Window in ClickHouse

Decision ID: DEC_032
Title: Data Retention Window in ClickHouse
Decision: Keep 13 months of hot aggregated data in ClickHouse and tier older data to S3 Iceberg.
Date: 2026-04-06
Project: Analytics Platform
Topic: olap_retention
Status: accepted
Rationale: Balance YoY dashboard queries against SSD storage spend
Participants: Architecture Guild
Depends On: DEC_025, DEC_026
Evidence: "Keep 13 months of hot aggregated data in ClickHouse and tier older data to S3 Iceberg. Status recorded as accepted."
