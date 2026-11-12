# Workstream 3: Streamlit Web Dashboard

## Ownership
**Owner:** Teammate 2  
**Target Branch:** `feature/rag-dashboard`  
**Dependencies:** `requirements/dashboard.txt`

## Responsibilities
1. Build the multi-page Streamlit application in `app.py`.
2. Implement the 7 core pages:
   - Page 1: System Overview (KPI metric cards, recent alert feed).
   - Page 2: Machine Monitoring (Rig -> Bearings -> Sensors asset tree).
   - Page 3: Predictive Maintenance (Plotly vibration and reconstruction error timelines).
   - Page 4: Anomaly Details (Deep-dive diagnostic view, feature errors, clipping badge).
   - Page 5: Maintenance Assistance (RAG manual viewer & citations).
   - Page 6: Compliance Assistance (ISO 10816-3 severity calculator).
   - Page 7: Report Generation (Interactive AI report builder & human sign-off form).
3. Connect to `services/db_service.py` and `services/agent_service.py`.

## Running the Dashboard
```bash
streamlit run app.py
```
