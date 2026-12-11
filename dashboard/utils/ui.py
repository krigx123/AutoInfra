"""
AutoInfra dashboard UI kit: theme injection and shared components so every page looks the same.

Visual direction ("annunciator HMI"): graphite surfaces, colour reserved for equipment state —
normal (sage), advisory (amber), critical (red), indeterminate (lilac grey, e.g. signal loss);
steel blue only for selection/interaction. Typeface: Barlow Semi Condensed (display, figures)
and Barlow (body), both with tabular numerals.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import streamlit as st

CSS_PATH = Path(__file__).resolve().parent.parent / "assets" / "autoinfra.css"

STATE_COLORS = {
    "normal": "#7FA89B",
    "advisory": "#D9A441",
    "critical": "#E0524F",
    "indeterminate": "#9A8FBF",
    "info": "#6F9FD8",
}

# Map domain levels/zones to a visual state.
_LEVEL_TO_STATE = {
    "LOW": "normal", "MEDIUM": "advisory", "HIGH": "critical", "CRITICAL": "critical",
    "Zone A": "normal", "Zone B": "normal", "Zone C": "advisory", "Zone D": "critical",
    "Indeterminate": "indeterminate", "NORMAL": "normal", "POTENTIAL_ANOMALY": "critical",
    "SIGNAL_LOSS": "indeterminate", "OK": "normal", "DAQ_CLIPPED": "critical",
}


def state_for(level: str) -> str:
    return _LEVEL_TO_STATE.get(str(level), "info")


def color_for(level: str) -> str:
    return STATE_COLORS[state_for(level)]


def humanize(value: str) -> str:
    """'POTENTIAL_ANOMALY' -> 'Potential anomaly' (sentence case for display)."""
    s = str(value).replace("_", " ").strip()
    return s[:1].upper() + s[1:].lower() if s.isupper() else s


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def inject_theme() -> None:
    try:
        css = CSS_PATH.read_text(encoding="utf-8")
    except OSError:
        css = ""
    html(f"<style>{css}</style>")


def page_header(title: str, purpose: str, context: Optional[Dict[str, str]] = None) -> None:
    """Theme + page title, one-line purpose, and optional right-aligned context facts."""
    inject_theme()
    ctx = ""
    if context:
        ctx = "<div class='ai-context'>" + "".join(
            f"<div><b>{escape(str(v))}</b>{escape(k)}</div>" for k, v in context.items()
        ) + "</div>"
    html(f"<div class='ai-header'><div><h1>{escape(title)}</h1><p class='ai-purpose'>{escape(purpose)}</p></div>{ctx}</div>")


def section(title: str, caption: Optional[str] = None) -> None:
    cap = f"<p>{escape(caption)}</p>" if caption else ""
    html(f"<div class='ai-section'><h2>{escape(title)}</h2>{cap}</div>")


def badge(level: str, text: Optional[str] = None) -> str:
    return f"<span class='ai-badge {state_for(level)}'>{escape(text or humanize(level))}</span>"


def kpi_strip(items: Sequence[Dict[str, str]]) -> None:
    """items: {label, value, note?, state?} — plain figures separated by rules."""
    cells = []
    for it in items:
        state = it.get("state", "")
        note = f"<div class='n'>{escape(str(it['note']))}</div>" if it.get("note") else ""
        cells.append(f"<div class='ai-kpi {state}'><div class='v'>{escape(str(it['value']))}</div>"
                     f"<div class='l'>{escape(str(it['label']))}</div>{note}</div>")
    html(f"<div class='ai-kpis'>{''.join(cells)}</div>")


def annunciator(tiles: Iterable[Dict[str, object]]) -> None:
    """tiles: {id, name, state (normal/advisory/critical/indeterminate), state_text, facts: [str]}"""
    out = []
    for t in tiles:
        facts = "<br>".join(escape(str(f)) for f in t.get("facts", []))  # type: ignore[union-attr]
        out.append(
            f"<div class='ai-tile {t.get('state', 'normal')}' role='status' aria-label='{escape(str(t['id']))}: {escape(str(t.get('state_text', '')))}'>"
            f"<span class='lamp'></span><div class='id'>{escape(str(t['id']))}</div>"
            f"<div class='name'>{escape(str(t.get('name', '')))}</div>"
            f"<div class='state'>{escape(str(t.get('state_text', '')))}</div>"
            f"<div class='facts'>{facts}</div></div>"
        )
    html(f"<div class='ai-annunciator'>{''.join(out)}</div>")


def callout(text: str, kind: str = "info") -> None:
    html(f"<div class='ai-callout {kind}'>{text}</div>")


def facts_panel(rows: List[tuple]) -> None:
    body = "".join(f"<dt>{escape(str(k))}</dt><dd>{v}</dd>" for k, v in rows)
    html(f"<div class='ai-panel'><dl>{body}</dl></div>")


def meter(fraction: float, color: Optional[str] = None) -> str:
    pct = max(0.0, min(1.0, float(fraction))) * 100
    style = f"width:{pct:.0f}%;" + (f"background:{color};" if color else "")
    return f"<div class='ai-meter' role='meter' aria-valuenow='{pct:.0f}' aria-valuemin='0' aria-valuemax='100'><span style='{style}'></span></div>"
