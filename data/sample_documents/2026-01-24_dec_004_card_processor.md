---
title: Stripe as Primary Card Processor
date: 2026-01-24
project: Payment Gateway
type: decision_record
author: Architecture Guild
---

# Stripe as Primary Card Processor

Decision ID: DEC_004
Title: Stripe as Primary Card Processor
Decision: Adopt Stripe as the primary card acquiring gateway for initial North America launch.
Date: 2026-01-24
Project: Payment Gateway
Topic: card_processor
Status: accepted
Rationale: Fastest developer SDK integration; Built-in PCI Level 1 tokenization
Alternatives Considered: Stripe; Adyen; Braintree
Rejected Alternatives: Adyen (Higher minimum monthly volume commitment); Braintree
Participants: Architecture Guild
Constraints: PCI-DSS SAQ-A scope
Assumptions: Monthly card transaction volume remains under 2M USD during H1.
Evidence: "Adopt Stripe as the primary card acquiring gateway for initial North America launch. Status recorded as accepted."
