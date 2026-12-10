# Workstream 3: AI Agent Orchestration Engine

## Overview
Coordinates the 4-stage diagnostic pipeline in [`services/agent_service.py`](../services/agent_service.py):
1. **Agent 1 (`agents/interpretation_agent.py`)**: Decomposes reconstruction MSE (`rms`, `kurtosis`, `peak_to_peak`), flags DAQ `±5.0 V` clipping, and bounds physical failure hypotheses.
2. **Agent 2 (`agents/maintenance_agent.py`)**: Queries the FAISS RAG knowledge base (`services/rag_service.py`) and attaches traceable OEM citations (`OEM-REX-ZA2115-REV2`, `OEM-NSK-GUIDE-REV4`).
3. **Agent 3 (`agents/compliance_agent.py`)**: Evaluates ISO 10816-3 vibration severity zones (A–D) and compliance checklists.
4. **Agent 4 (`agents/report_agent.py`)**: Synthesizes a typed `AgentReportPayload` with human technician sign-off required.

## Provider Abstraction (`agents/provider.py`)
- **Default (`AUTOINFRA_AGENT_PROVIDER=deterministic`)**: Runs purely deterministically with zero paid API dependency.
- **Optional LLM (`openai` or `gemini`)**: Reads `OPENAI_API_KEY` or `GEMINI_API_KEY` from environment variables only; automatically falls back to deterministic synthesis and records `provider_fallback_reason` if credentials or client packages are unavailable.
