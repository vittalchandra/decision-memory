---
title: Synchronous Fraud Scoring Timeout
date: 2026-05-02
project: Payment Gateway
type: decision_record
author: Architecture Guild
---

# Synchronous Fraud Scoring Timeout

Decision ID: DEC_009
Title: Synchronous Fraud Scoring Timeout
Decision: Set synchronous fraud scoring RPC timeout to 350 ms with fail-open fallback for trusted merchants.
Date: 2026-05-02
Project: Payment Gateway
Topic: fraud_timeout
Status: accepted
Rationale: Protect checkout conversion rate during ML service latency spikes
Participants: Architecture Guild
Constraints: Chargeback ratio below 0.5%
Evidence: "Set synchronous fraud scoring RPC timeout to 350 ms with fail-open fallback for trusted merchants. Status recorded as accepted."
