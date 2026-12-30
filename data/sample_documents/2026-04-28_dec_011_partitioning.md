---
title: Table Partitioning for Settlement Logs
date: 2026-04-28
project: Payment Gateway
type: decision_record
author: Architecture Guild
---

# Table Partitioning for Settlement Logs

Decision ID: DEC_011
Title: Table Partitioning for Settlement Logs
Decision: Partition ledger_events table monthly by created_at to speed up vacuum and archival.
Date: 2026-04-28
Project: Payment Gateway
Topic: partitioning
Status: accepted
Rationale: Reduce autovacuum bloat; Enable cheaper cold archival to S3
Participants: Architecture Guild
Depends On: DEC_001
Influenced By: DEC_007
Evidence: "Partition ledger_events table monthly by created_at to speed up vacuum and archival. Status recorded as accepted."
