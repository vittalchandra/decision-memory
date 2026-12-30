---
title: Ledger Indexing Strategy
date: 2026-02-05
project: Payment Gateway
type: decision_record
author: Vikram Nair, Karan Patel
---

# Ledger Indexing Strategy

Decision ID: DEC_002
Title: Ledger Indexing Strategy
Decision: Add composite B-tree indexes on (merchant_id, created_at) and partial index on pending settlements.
Date: 2026-02-05
Project: Payment Gateway
Topic: indexing_strategy
Status: accepted
Rationale: Accelerate settlement reconciliation queries; Keep dashboard P95 below 150 ms
Alternatives Considered: Composite B-tree; BRIN index
Rejected Alternatives: BRIN index (Merchant queries filter out of insertion order)
Participants: Vikram Nair; Karan Patel
Constraints: Index size under 25% of heap size
Depends On: DEC_001
Evidence: "Add composite B-tree indexes on (merchant_id, created_at) and partial index on pending settlements. Status recorded as accepted."
