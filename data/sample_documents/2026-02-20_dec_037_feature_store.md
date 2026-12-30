---
title: Online Feature Store
date: 2026-02-20
project: ML Recommendation Engine
type: decision_record
author: Architecture Guild
---

# Online Feature Store

Decision ID: DEC_037
Title: Online Feature Store
Decision: Use Redis Cluster for low-latency online user interaction features.
Date: 2026-02-20
Project: ML Recommendation Engine
Topic: feature_store
Status: accepted
Rationale: Sub-5 ms p99 key-value lookups during ranking
Alternatives Considered: Redis Cluster; DynamoDB
Rejected Alternatives: DynamoDB (Tail latency jitter during cold partitions)
Participants: Architecture Guild
Evidence: "Use Redis Cluster for low-latency online user interaction features. Status recorded as accepted."
