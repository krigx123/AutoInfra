# Workstream 3: AI Agent Orchestration Engine

## Ownership
**Owner:** Teammate 2  
**Target Branch:** `feature/rag-dashboard`  
**Dependencies:** `requirements/rag.txt`, `requirements/integration.txt`

## Responsibilities
1. Implement the deterministic 4-agent state machine DAG:
   - **Agent 1: Anomaly Interpretation Agent** (Physical telemetry interpretation, uncertainty bound).
   - **Agent 2: Maintenance Knowledge Agent** (RAG query formulation & OEM troubleshooting extraction).
   - **Agent 3: Compliance Documentation Agent** (ISO 10816-3 severity check & audit logs).
   - **Agent 4: Report Generation Agent** (Synthesized report with human sign-off block).
2. Connect to the LLM client (e.g. OpenAI / Google GenAI API).
3. Enforce strict citation requirements and prevent hallucinated standards.
