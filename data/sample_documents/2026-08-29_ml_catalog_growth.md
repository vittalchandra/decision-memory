---
title: Recommendation Catalog Scaling Audit
date: 2026-08-29
project: ML Recommendation Engine
type: review_report
author: ML Platform Team
---

# Embedding Index Scaling

Active catalog embedding count grew to 6M vectors after international storefront onboarding, exceeding the initial 2M assumption.
Memory saturation risks were flagged on the single-shard Qdrant instance during peak reindexing.
