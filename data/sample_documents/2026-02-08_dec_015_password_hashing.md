---
title: Password Hashing Algorithm
date: 2026-02-08
project: Identity & Access
type: decision_record
author: Architecture Guild
---

# Password Hashing Algorithm

Decision ID: DEC_015
Title: Password Hashing Algorithm
Decision: Use Argon2id for all stored user password hashes.
Date: 2026-02-08
Project: Identity & Access
Topic: password_hashing
Status: accepted
Rationale: OWASP recommendation; Memory-hard resistance to GPU cracking
Alternatives Considered: Argon2id; bcrypt; SHA-256
Rejected Alternatives: SHA-256 (Fast hash vulnerable to brute force); bcrypt (Less tunable against memory-hard ASIC attacks)
Participants: Architecture Guild
Evidence: "Use Argon2id for all stored user password hashes. Status recorded as accepted."
