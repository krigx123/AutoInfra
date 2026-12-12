"""
AutoInfra: Agent Provider Abstraction
Provides deterministic rule-based synthesis as the default provider, with optional
environment-configured LLM narrative enhancement (OpenAI or Google GenAI) and
graceful fallback when credentials or client libraries are unavailable.
"""

from dataclasses import dataclass
import logging
import os
import re
from typing import Iterable, List, Optional

from integration.contracts.interfaces import AgentReportPayload

logger = logging.getLogger("AutoInfra.AgentProvider")


@dataclass(frozen=True)
class ProviderResult:
    provider_used: str
    summary_text: str
    fallback_reason: Optional[str] = None


_NUM_RE = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:[.,]\d+)?")


def _numbers(text: str) -> List[str]:
    out = []
    for m in _NUM_RE.findall(text or ""):
        v = m.replace(",", "").lstrip("+")
        try:
            out.append(f"{float(v):.6g}")
        except ValueError:
            continue
    return out


def ungrounded_numbers(text: str, sources: Iterable[str]) -> List[str]:
    """
    Numbers in `text` that appear in none of the `sources` (compared after float normalisation,
    also allowing values rounded to 0-2 decimals). Used to reject LLM narratives that invent
    thresholds, limits or measurements.
    """
    allowed = set()
    for src in sources:
        for n in _numbers(src):
            f = float(n)
            allowed.add(n)
            for d in (0, 1, 2):
                allowed.add(f"{round(f, d):.6g}")
    return [n for n in _numbers(text) if n not in allowed]


def build_grounding_text(report: AgentReportPayload) -> str:
    """Everything an LLM narrative may legitimately mention."""
    parts = [report.incident_summary, str(report.telemetry_evidence), str(report.diagnostic_hypotheses),
             str(report.missing_evidence), str(report.maintenance_directives), str(report.compliance_checklist)]
    if report.diagnosis is not None:
        parts += [report.diagnosis.rationale, report.diagnosis.fault_hypothesis]
    if report.risk_assessment is not None:
        parts += [report.risk_assessment.summary] + [f.explanation for f in report.risk_assessment.factors]
        parts.append(str(report.risk_assessment.score))
    for c in getattr(report, "citations", []) or []:
        parts += [c.claim, c.excerpt or "", c.document_code or "", str(c.page_number or "")]
    return "\n".join(parts)


def build_llm_prompt(report: AgentReportPayload) -> str:
    risk_line = ""
    if report.risk_assessment is not None:
        r = report.risk_assessment
        risk_line = (f"Deterministic risk score (computed by the risk engine; explain it, do NOT change it): "
                     f"{r.score}/100 {r.level}. Factors: " + "; ".join(f"{f.name}={f.contribution} pts ({f.explanation})" for f in r.factors))
    diag_line = ""
    if report.diagnosis is not None:
        d = report.diagnosis
        diag_line = f"Diagnosis: {d.fault_hypothesis} (confidence {d.confidence}). Rationale: {d.rationale}"
    return (
        "You are writing the narrative summary of a verified industrial bearing incident report.\n"
        "Rules: use ONLY the facts below; do not add standards, limits, thresholds or measurements; "
        "do not change any number; if evidence is missing, say it is unavailable; keep it under 150 words.\n"
        f"Summary: {report.incident_summary}\n{diag_line}\n{risk_line}\n"
        f"Hypotheses: {report.diagnostic_hypotheses}\nMissing evidence: {report.missing_evidence}"
    )


def guard_llm_text(text: str, report: AgentReportPayload, model_label: str) -> "ProviderResult":
    """Accept LLM text only if every number in it is grounded in the deterministic report."""
    bad = ungrounded_numbers(text, [build_grounding_text(report)])
    if bad:
        return ProviderResult(
            provider_used="deterministic",
            summary_text=report.incident_summary,
            fallback_reason=f"{model_label} narrative rejected: ungrounded numbers {bad[:5]}",
        )
    return ProviderResult(provider_used=model_label, summary_text=f"[LLM Summary — {model_label}] {text}")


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
                prompt = build_llm_prompt(report)
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=220,
                    temperature=0.0,
                )
                text = (resp.choices[0].message.content or "").strip()
                if text:
                    return guard_llm_text(text, report, f"openai:{model}")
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
                prompt = build_llm_prompt(report)
                resp = client.models.generate_content(model=model, contents=prompt)
                text = (getattr(resp, "text", "") or "").strip()
                if text:
                    return guard_llm_text(text, report, f"gemini:{model}")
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


def llm_complete(prompt: str, backend: Optional[str] = None, max_tokens: int = 300) -> Optional[str]:
    """
    Raw single-turn completion used by the evaluation scripts (LLM-only vs LLM+RAG comparison).
    Returns None when no backend/key is configured or the call fails, so callers can fall back.
    """
    name = (backend or os.getenv("AUTOINFRA_AGENT_PROVIDER", "")).lower().strip()
    if not name:
        name = "openai" if os.getenv("OPENAI_API_KEY") else ("gemini" if os.getenv("GEMINI_API_KEY") else "")
    try:
        if name == "openai" and os.getenv("OPENAI_API_KEY"):
            from openai import OpenAI  # type: ignore

            resp = OpenAI(api_key=os.getenv("OPENAI_API_KEY")).chat.completions.create(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), messages=[{"role": "user", "content": prompt}],
                max_tokens=max_tokens, temperature=0.0)
            return (resp.choices[0].message.content or "").strip() or None
        if name == "gemini" and os.getenv("GEMINI_API_KEY"):
            from google import genai  # type: ignore

            resp = genai.Client(api_key=os.getenv("GEMINI_API_KEY")).models.generate_content(
                model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"), contents=prompt)
            return (getattr(resp, "text", "") or "").strip() or None
    except Exception as exc:  # pragma: no cover - network path
        logger.warning("llm_complete failed (%s): %s", name, exc)
    return None
