# Workstream 3: Streamlit Web Dashboard

## Overview
Multi-page industrial monitoring console (`dashboard/app.py`) wired to live PostgreSQL via `dashboard/utils/data_provider.py` and `services/db_service.py`.

## Pages
1. `dashboard/pages/1_system_overview.py` — Fleet KPIs, component status matrix, recent alert feed.
2. `dashboard/pages/2_machine_monitoring.py` — Factory → Machine → Bearing → Sensor asset hierarchy.
3. `dashboard/pages/3_predictive_maintenance.py` — Chronological vibration metrics & autoencoder MSE vs. Q99 threshold.
4. `dashboard/pages/4_anomaly_details.py` — Feature error attribution & DAQ `±5.0 V` saturation badge.
5. `dashboard/pages/5_maintenance_assistance.py` — Semantic search across OEM/ISO PDF manuals (`services/rag_service.py`).
6. `dashboard/pages/6_compliance_assistance.py` — Interactive ISO 10816-3 zone gauge and regulatory citations.
7. `dashboard/pages/7_report_generation.py` — 4-agent incident report builder, Markdown export, and PostgreSQL technician sign-off (`maintenance_records`).

## Database & Opt-In Demo Mode
- Default backend: live PostgreSQL (`services/db_service.py`).
- If PostgreSQL is unavailable, the UI displays connection diagnostics and offers an **opt-in** sidebar toggle (`Enable DEMO DATA fallback (CSV)`) clearly labeled as **DEMO DATA**.

## Running the Dashboard
```bash
.venv/bin/streamlit run dashboard/app.py
```
