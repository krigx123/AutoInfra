"""
AutoInfra: Agent Provider Abstraction
Provides deterministic rule-based synthesis as the default provider, with optional
environment-configured LLM narrative enhancement (OpenAI or Google GenAI) and
graceful fallback when credentials or client libraries are unavailable.
"""

from dataclasses import dataclass
import logging
import os
from typing import Optional

from integration.contracts.interfaces import AgentReportPayload

logger = logging.getLogger("AutoInfra.AgentProvider")


@dataclass(frozen=True)
class ProviderResult:
    provider_used: str
    summary_text: str
    fallback_reason: Optional[str] = None


class AgentProvider:
    """Base interface for post-DAG narrative synthesis / provider metadata."""

    name: str = "deterministic"

    def enhance_summary(self, report: AgentReportPayload) -> ProviderResult:
        return ProviderResult(
            provider_used="deterministic",
            summary_text=report.incident_summary,
            fallback_reason=None,
        )


class OptionalLLMProvider(AgentProvider):
    """
    Optional LLM summary enhancer.
    Never required for core operation; falls back cleanly to deterministic mode
    when API keys or SDK packages are missing or calls fail.
    """

    def __init__(self, backend: str):
        self.name = backend.lower().strip()

    def enhance_summary(self, report: AgentReportPayload) -> ProviderResult:
        if self.name == "openai":
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                return ProviderResult(
                    provider_used="deterministic",
                    summary_text=report.incident_summary,
                    fallback_reason="OPENAI_API_KEY not configured",
                )
            try:
                from openai import OpenAI  # type: ignore

                client = OpenAI(api_key=api_key)
                model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
                prompt = (
                    "Summarize this verified industrial bearing incident report concisely "
                    "without adding unverified standards or measurements:\n"
                    f"Summary: {report.incident_summary}\n"
                    f"Hypotheses: {report.diagnostic_hypotheses}\n"
                    f"Missing evidence: {report.missing_evidence}"
                )
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=220,
                    temperature=0.0,
                )
                text = (resp.choices[0].message.content or "").strip()
                if text:
                    return ProviderResult(
                        provider_used=f"openai:{model}",
                        summary_text=f"[LLM Summary — {model}] {text}",
                    )
            except Exception as exc:
                logger.warning("OpenAI provider fallback to deterministic: %s", exc)
                return ProviderResult(
                    provider_used="deterministic",
                    summary_text=report.incident_summary,
                    fallback_reason=f"OpenAI unavailable: {exc}",
                )

        if self.name == "gemini":
            api_key = os.getenv("GEMINI_API_KEY")
            if not api_key:
                return ProviderResult(
                    provider_used="deterministic",
                    summary_text=report.incident_summary,
                    fallback_reason="GEMINI_API_KEY not configured",
                )
            try:
                from google import genai  # type: ignore

                client = genai.Client(api_key=api_key)
                model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
                prompt = (
                    "Summarize this verified industrial bearing incident report concisely "
                    "without adding unverified standards or measurements:\n"
                    f"Summary: {report.incident_summary}\n"
                    f"Hypotheses: {report.diagnostic_hypotheses}\n"
                    f"Missing evidence: {report.missing_evidence}"
                )
                resp = client.models.generate_content(model=model, contents=prompt)
                text = (getattr(resp, "text", "") or "").strip()
                if text:
                    return ProviderResult(
                        provider_used=f"gemini:{model}",
                        summary_text=f"[LLM Summary — {model}] {text}",
                    )
            except Exception as exc:
                logger.warning("Gemini provider fallback to deterministic: %s", exc)
                return ProviderResult(
                    provider_used="deterministic",
                    summary_text=report.incident_summary,
                    fallback_reason=f"Gemini unavailable: {exc}",
                )

        return ProviderResult(
            provider_used="deterministic",
            summary_text=report.incident_summary,
            fallback_reason=f"Unsupported provider '{self.name}'; using deterministic default",
        )


def resolve_agent_provider(provider_name: Optional[str] = None) -> AgentProvider:
    """Resolve active agent provider from argument or AUTOINFRA_AGENT_PROVIDER env var."""
    selected = (provider_name or os.getenv("AUTOINFRA_AGENT_PROVIDER", "deterministic")).lower().strip()
    if selected in ("", "deterministic"):
        return AgentProvider()
    return OptionalLLMProvider(selected)
