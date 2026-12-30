---
title: Session Cookie Security Flags
date: 2026-01-30
project: Identity & Access
type: decision_record
author: Architecture Guild
---

# Session Cookie Security Flags

Decision ID: DEC_023
Title: Session Cookie Security Flags
Decision: Enforce HttpOnly, Secure, and SameSite=Lax on browser refresh cookies.
Date: 2026-01-30
Project: Identity & Access
Topic: cookie_flags
Status: accepted
Rationale: Mitigate XSS token theft and CSRF attacks
Participants: Architecture Guild
Depends On: DEC_014
Evidence: "Enforce HttpOnly, Secure, and SameSite=Lax on browser refresh cookies. Status recorded as accepted."
