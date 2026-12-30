---
title: Ledger Read Replica Routing
date: 2026-03-04
project: Payment Gateway
type: decision_record
author: Architecture Guild
---

# Ledger Read Replica Routing

Decision ID: DEC_006
Title: Ledger Read Replica Routing
Decision: Route merchant statement exports and reporting queries to read replicas.
Date: 2026-03-04
Project: Payment Gateway
Topic: read_replicas
Status: accepted
Rationale: Isolate OLTP writes from heavy CSV exports
Participants: Architecture Guild
Depends On: DEC_001
Evidence: "Route merchant statement exports and reporting queries to read replicas. Status recorded as accepted."
