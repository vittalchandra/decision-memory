---
title: Embedding Backbone Model
date: 2026-02-07
project: ML Recommendation Engine
type: decision_record
author: Architecture Guild
---

# Embedding Backbone Model

Decision ID: DEC_036
Title: Embedding Backbone Model
Decision: Select all-MiniLM-L6-v2 for fast initial semantic indexing of product catalogs.
Date: 2026-02-07
Project: ML Recommendation Engine
Topic: embedding_model
Status: accepted
Rationale: 384-dim compact vectors reduce RAM footprint; Fast GPU & CPU inference
Alternatives Considered: all-MiniLM-L6-v2; bge-large-en-v1.5
Rejected Alternatives: bge-large-en-v1.5 (3x memory footprint and slower CPU fallback)
Participants: Architecture Guild
Depends On: DEC_035
Evidence: "Select all-MiniLM-L6-v2 for fast initial semantic indexing of product catalogs. Status recorded as accepted."
