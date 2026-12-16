"""
AutoInfra: LLM client for any OpenAI-compatible chat-completions API
====================================================================

One small HTTP client (httpx, no vendor SDK) that works with:

  provider   base URL (default)                                         key variable
  openai     https://api.openai.com/v1                                  OPENAI_API_KEY
  gemini     https://generativelanguage.googleapis.com/v1beta/openai   GEMINI_API_KEY
  groq       https://api.groq.com/openai/v1                             GROQ_API_KEY
  ollama     http://localhost:11434/v1  (local, free, no key)           -
  custom     AUTOINFRA_LLM_BASE_URL                                     AUTOINFRA_LLM_API_KEY

Select with AUTOINFRA_AGENT_PROVIDER (deterministic | openai | gemini | groq | ollama | custom).
Model: AUTOINFRA_LLM_MODEL, or the provider's own variable (OPENAI_MODEL, GEMINI_MODEL, ...).
AUTOINFRA_LLM_BASE_URL overrides the base URL of any provider.

Every function returns None instead of raising when no provider is configured or the call fails,
so callers always have a deterministic fallback.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("AutoInfra.LLM")

PROVIDERS = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "GEMINI_MODEL", "gemini-2.5-flash"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL", "llama-3.1-8b-instant"),
    "ollama": ("http://localhost:11434/v1", None, "OLLAMA_MODEL", "llama3.2"),
    "custom": (None, "AUTOINFRA_LLM_API_KEY", "AUTOINFRA_LLM_MODEL", None),
}


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    base_url: str
    api_key: Optional[str]
    model: str


_ENV_LOADED = False


def _load_env_file() -> None:
    """Read the project's .env once (without overriding variables already set)."""
    global _ENV_LOADED
    if not _ENV_LOADED:
        _ENV_LOADED = True
        try:
            from pathlib import Path

            from dotenv import load_dotenv

            load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
        except Exception:
            pass


def resolve_config(provider: Optional[str] = None) -> Optional[LLMConfig]:
    """The configured provider, or None if it is 'deterministic', unknown or missing a key/URL."""
    _load_env_file()
    name = (provider or os.getenv("AUTOINFRA_AGENT_PROVIDER", "deterministic")).lower().strip()
    if name in ("", "deterministic") or name not in PROVIDERS:
        return None
    base, key_var, model_var, default_model = PROVIDERS[name]
    base = os.getenv("AUTOINFRA_LLM_BASE_URL") or base
    key = os.getenv(key_var) if key_var else None
    model = os.getenv("AUTOINFRA_LLM_MODEL") or os.getenv(model_var or "") or default_model
    if not base or not model or (key_var and name != "custom" and not key):
        return None
    return LLMConfig(name, base.rstrip("/"), key, model)


def missing_config(provider: Optional[str] = None) -> str:
    """Plain reason why resolve_config() returned None, naming the variable to set."""
    _load_env_file()
    name = (provider or os.getenv("AUTOINFRA_AGENT_PROVIDER", "deterministic")).lower().strip()
    if name in ("", "deterministic"):
        return "deterministic mode (AUTOINFRA_AGENT_PROVIDER not set)"
    if name not in PROVIDERS:
        return f"unknown provider '{name}' (use one of: {', '.join(PROVIDERS)})"
    base, key_var, _, _ = PROVIDERS[name]
    if not (os.getenv("AUTOINFRA_LLM_BASE_URL") or base):
        return "AUTOINFRA_LLM_BASE_URL not set"
    if key_var and name != "custom" and not os.getenv(key_var):
        return f"{key_var} not set"
    return "configuration incomplete"


@dataclass(frozen=True)
class LLMReply:
    text: str
    model: str
    provider: str
    latency_ms: float


def chat(prompt: str, system: Optional[str] = None, provider: Optional[str] = None, max_tokens: int = 400,
         temperature: float = 0.0, timeout_s: float = 60.0) -> Optional[LLMReply]:
    cfg = resolve_config(provider)
    if cfg is None:
        return None
    import httpx

    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"
    t0 = time.perf_counter()
    try:
        r = httpx.post(f"{cfg.base_url}/chat/completions", headers=headers, timeout=timeout_s,
                       json={"model": cfg.model, "messages": messages, "max_tokens": max_tokens,
                             "temperature": temperature})
        r.raise_for_status()
        text = (r.json()["choices"][0]["message"]["content"] or "").strip()
    except Exception as exc:
        logger.warning("LLM call failed (%s %s): %s", cfg.provider, cfg.model, exc)
        return None
    if not text:
        return None
    return LLMReply(text, cfg.model, cfg.provider, round((time.perf_counter() - t0) * 1000, 1))
