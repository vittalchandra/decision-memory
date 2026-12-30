---
title: CDC Replication Connector
date: 2026-03-22
project: Analytics Platform
type: decision_record
author: Architecture Guild
---

# CDC Replication Connector

Decision ID: DEC_031
Title: CDC Replication Connector
Decision: Adopt Debezium for PostgreSQL change-data-capture streaming into Kafka.
Date: 2026-03-22
Project: Analytics Platform
Topic: cdc_pipeline
Status: accepted
Rationale: Near real-time replication without polling load on OLTP primary
Participants: Architecture Guild
Depends On: DEC_001, DEC_024
Evidence: "Adopt Debezium for PostgreSQL change-data-capture streaming into Kafka. Status recorded as accepted."
