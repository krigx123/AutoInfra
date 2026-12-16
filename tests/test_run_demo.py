"""scripts/run_demo.py runs end-to-end without an LLM key and writes Markdown + JSON."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


def test_demo_writes_cited_report(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    import run_demo

    out = run_demo.main(["--out", str(tmp_path)])
    md = Path(out["markdown"]).read_text(encoding="utf-8")
    data = json.loads(Path(out["json"]).read_text(encoding="utf-8"))
    assert out["fault_code"] == "ADVANCED_SPALLING"
    assert out["level"] in ("HIGH", "CRITICAL")
    assert "Root cause" in md or "root cause" in md.lower()
    assert data["citations"], "report must carry citations"
    assert data["risk_assessment"]["score"] == out["score"]
