---
title: Schema Registry Format
date: 2026-02-11
project: Analytics Platform
type: decision_record
author: Architecture Guild
---

# Schema Registry Format

Decision ID: DEC_029
Title: Schema Registry Format
Decision: Use Protobuf with Confluent-compatible Schema Registry for Kafka topics.
Date: 2026-02-11
Project: Analytics Platform
Topic: schema_registry
Status: accepted
Rationale: Strict backward compatibility checks in CI; Compact wire payload
Alternatives Considered: Protobuf; Avro; Unvalidated JSON
Rejected Alternatives: Unvalidated JSON (Frequent silent consumer breakages)
Participants: Architecture Guild
Depends On: DEC_024
Evidence: "Use Protobuf with Confluent-compatible Schema Registry for Kafka topics. Status recorded as accepted."
