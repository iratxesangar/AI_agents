---
title: Runbook de caída de volumen
source_type: runbook
dataset: all
domain: all
environment: all
incident_type: volume
version: 1.0.0
last_reviewed: 2026-10-24
status: active
trusted: true
---

# Thresholds

Una variación inferior al 10 % suele requerir solo seguimiento. Una caída superior
al 30 % en un dataset crítico requiere investigación P2.

# Investigation Steps

Compara el volumen con el mismo día y ventana de la semana anterior. No atribuyas
causa sin evidencia.
