---
title: Analytics Ingestion Growth Report
date: 2026-07-18
project: Analytics Platform
type: review_report
author: Data Platform Team
---

# Event Ingestion Scaling Review

Peak event ingestion exceeded original sizing and grew to 65k events per second after mobile telemetry launched.
Kafka consumer lag bottleneck caused rebalancing spikes across self-managed brokers.
