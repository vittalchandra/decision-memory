---
title: Authorization Model Selection
date: 2026-02-14
project: Identity & Access
type: decision_record
author: Architecture Guild
---

# Authorization Model Selection

Decision ID: DEC_016
Title: Authorization Model Selection
Decision: Start with Role-Based Access Control (RBAC) with fixed organization roles.
Date: 2026-02-14
Project: Identity & Access
Topic: authz_model
Status: accepted
Rationale: Simple mental model for Phase 1 admins; Lower latency policy evaluation
Alternatives Considered: RBAC; ABAC; ReBAC
Rejected Alternatives: ABAC (Policy authoring UI too complex for MVP)
Participants: Architecture Guild
Assumptions: Enterprise customers require fewer than 10 custom permission roles.
Evidence: "Start with Role-Based Access Control (RBAC) with fixed organization roles. Status recorded as accepted."
