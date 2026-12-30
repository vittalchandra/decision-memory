---
title: Currency Precision Standardization
date: 2026-01-19
project: Payment Gateway
type: decision_record
author: Architecture Guild
---

# Currency Precision Standardization

Decision ID: DEC_012
Title: Currency Precision Standardization
Decision: Store all monetary amounts as BIGINT minor currency units instead of floating-point types.
Date: 2026-01-19
Project: Payment Gateway
Topic: currency_precision
Status: accepted
Rationale: Eliminate IEEE 754 rounding errors in financial reconciliation
Alternatives Considered: BIGINT minor units; FLOAT64
Rejected Alternatives: FLOAT64 (Rounding discrepancies unacceptable in accounting)
Participants: Architecture Guild
Evidence: "Store all monetary amounts as BIGINT minor currency units instead of floating-point types. Status recorded as accepted."
