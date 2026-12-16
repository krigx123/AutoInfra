"""Shared test setup.

Tests assert on the deterministic pipeline, so a developer's `.env` (for example
AUTOINFRA_AGENT_PROVIDER=gemini) must not switch the agents to a live LLM during
`pytest`. Set AUTOINFRA_TEST_LLM=1 to run the suite with your configured provider.
Tests that exercise the LLM path pass their provider explicitly with a local mock.
"""
import os

if not os.environ.get("AUTOINFRA_TEST_LLM"):
    os.environ["AUTOINFRA_AGENT_PROVIDER"] = "deterministic"
