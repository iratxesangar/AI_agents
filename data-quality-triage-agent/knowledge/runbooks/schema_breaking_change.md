---
title: Runbook de cambio de esquema incompatible
source_type: runbook
dataset: all
domain: all
environment: all
incident_type: schema
version: 1.3.0
last_reviewed: 2026-10-18
status: active
trusted: true
---

# Severity

Una regresión de esquema que rompe consumidores es P2. Si un flujo crítico queda
indisponible, se escala como P1.

# Investigation Steps

Compara el contrato registrado con el esquema observado y revisa el historial de
despliegues. La coincidencia temporal no demuestra causalidad.
