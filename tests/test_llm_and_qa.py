"""LLM path and grounded Q&A, exercised over real HTTP against a local OpenAI-compatible server.

No API key is needed: a tiny server on 127.0.0.1 speaks the /v1/chat/completions protocol, so the
client, the prompt (does it carry the retrieved passages?), the grounding checks and the fallbacks
all run exactly as they would against OpenAI, Gemini, Groq or Ollama.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agents.llm_client import chat, resolve_config
from integration.contracts.interfaces import RAGChunkPayload
from services.qa_service import INSUFFICIENT, answer_question, check_llm_answer

ISO_P3 = RAGChunkPayload(
    chunk_id="c-iso-3", document_title="ISO 10816-3", document_code="STD-ISO-10816-3-2009",
    section_title="SECTION 3", page_number=3, similarity_score=0.71,
    content="- Zone C: Mandatory notification of plant maintenance supervisor. Corrective action within 14 days.\n"
            "- Zone D: MANDATORY SAFETY LOCKOUT. Immediate electrical isolation (LOTO). Physical inspection before restarting.",
)
NSK_P3 = RAGChunkPayload(
    chunk_id="c-nsk-3", document_title="NSK guide", document_code="OEM-NSK-GUIDE-REV4",
    section_title="SECTION 3", page_number=3, similarity_score=0.55,
    content="Symptom: High Kurtosis (> 4.0), Normal RMS -> Diagnostic: Early micro-spalling on race; Action: Lubricate & monitor.",
)


class _LLM(BaseHTTPRequestHandler):
    reply = ""
    requests = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).requests.append({"body": body, "auth": self.headers.get("Authorization"), "path": self.path})
        out = json.dumps({"choices": [{"message": {"role": "assistant", "content": type(self).reply}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture()
def llm(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _LLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _LLM.requests = []
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("AUTOINFRA_AGENT_PROVIDER", "custom")
    monkeypatch.setenv("AUTOINFRA_LLM_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    monkeypatch.setenv("AUTOINFRA_LLM_MODEL", "mock-model")
    monkeypatch.setenv("AUTOINFRA_LLM_API_KEY", "test-key")
    yield _LLM
    srv.shutdown()


def _retriever(chunks):
    return lambda q, k: chunks[:k]


def test_no_provider_means_no_llm(monkeypatch):
    monkeypatch.setenv("AUTOINFRA_AGENT_PROVIDER", "deterministic")
    assert resolve_config() is None and chat("hi") is None
    monkeypatch.setenv("AUTOINFRA_AGENT_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert resolve_config() is None  # a provider without its key is not used


def test_client_speaks_the_openai_protocol(llm):
    llm.reply = "OK"
    r = chat("ping", system="be brief")
    assert r.text == "OK" and r.model == "mock-model" and r.provider == "custom"
    req = llm.requests[-1]
    assert req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer test-key"
    assert req["body"]["messages"][0] == {"role": "system", "content": "be brief"}
    assert req["body"]["temperature"] == 0.0


def test_grounded_llm_answer_is_accepted_and_prompt_carries_the_passages(llm):
    llm.reply = ("Zone D requires a mandatory safety lockout with immediate electrical isolation (LOTO) "
                 "[STD-ISO-10816-3-2009 p.3].")
    a = answer_question("What to do in zone D?", retriever=_retriever([ISO_P3, NSK_P3]))
    assert a.mode == "llm" and a.answer == llm.reply and a.model == "custom:mock-model"
    sent = llm.requests[-1]["body"]["messages"]
    assert "MANDATORY SAFETY LOCKOUT" in sent[1]["content"] and "[STD-ISO-10816-3-2009 p.3]" in sent[1]["content"]
    assert "ONLY" in sent[0]["content"] and INSUFFICIENT in sent[0]["content"]


def test_llm_answer_with_invented_number_is_rejected(llm):
    llm.reply = "Stop the machine above 11.7 mm/s and act within 14 days [STD-ISO-10816-3-2009 p.3]."
    a = answer_question("What to do in zone D?", retriever=_retriever([ISO_P3]))
    assert a.mode == "extractive" and "11.7" in a.rejected_reason
    assert "11.7" not in a.answer and "[STD-ISO-10816-3-2009 p.3]" in a.answer


def test_llm_answer_citing_a_passage_that_was_not_retrieved_is_rejected(llm):
    llm.reply = "Lock out the machine [OEM-REX-ZA2115-REV2 p.4]."
    a = answer_question("What to do in zone D?", retriever=_retriever([ISO_P3]))
    assert a.mode == "extractive" and "not retrieved" in a.rejected_reason


def test_llm_answer_without_citation_is_rejected(llm):
    llm.reply = "Lock out the machine."
    a = answer_question("What to do in zone D?", retriever=_retriever([ISO_P3]))
    assert a.mode == "extractive" and "citation" in a.rejected_reason


def test_llm_can_say_insufficient_evidence(llm):
    llm.reply = "Insufficient evidence."
    a = answer_question("What grease brand should I buy?", retriever=_retriever([NSK_P3]))
    assert a.mode == "insufficient" and a.answer == INSUFFICIENT


def test_nothing_retrieved_means_insufficient_and_no_llm_call(llm):
    llm.reply = "should never be used"
    a = answer_question("capital of France?", retriever=_retriever([]))
    assert a.mode == "insufficient" and a.answer == INSUFFICIENT and llm.requests == []


def test_failed_llm_call_falls_back_to_extractive(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("AUTOINFRA_AGENT_PROVIDER", "custom")
    monkeypatch.setenv("AUTOINFRA_LLM_BASE_URL", "http://127.0.0.1:9/v1")  # nothing listens here
    monkeypatch.setenv("AUTOINFRA_LLM_MODEL", "x")
    a = answer_question("high kurtosis normal RMS", retriever=_retriever([NSK_P3]))
    assert a.mode == "extractive" and "micro-spalling" in a.answer and "[OEM-NSK-GUIDE-REV4 p.3]" in a.answer


def test_extractive_answer_depends_on_the_question():
    r = _retriever([ISO_P3, NSK_P3])
    a1 = answer_question("lockout zone D", retriever=r, provider="deterministic")
    a2 = answer_question("kurtosis micro-spalling", retriever=r, provider="deterministic")
    assert a1.mode == a2.mode == "extractive"
    assert a1.answer.startswith("Zone D") and a2.answer.startswith("Symptom: High Kurtosis")


def test_check_llm_answer_rules():
    assert check_llm_answer("Isolate the drive (LOTO) [STD-ISO-10816-3-2009 p.3].", [ISO_P3]) is None
    assert "numbers" in check_llm_answer("Act within 7 days [STD-ISO-10816-3-2009 p.3].", [ISO_P3])


def test_report_narrative_goes_through_the_llm_and_its_guard(llm):
    from agents.graph import IncidentWorkflow
    from tests.test_graph_workflow import LATE_EVENT

    llm.reply = "Bearing BRG-01 shows advanced spalling; inspect it before restart."
    rep = IncidentWorkflow(provider_name="custom").run(LATE_EVENT)
    assert rep.telemetry_evidence["agent_provider"] == "custom:mock-model"
    assert "inspect it before restart" in rep.incident_summary
    prompt = llm.requests[-1]["body"]["messages"][-1]["content"]
    assert "do NOT change it" in prompt and str(rep.risk_assessment.score) in prompt

    llm.reply = "Risk is 99/100 and the bearing will fail in 3 hours."
    rep2 = IncidentWorkflow(provider_name="custom").run(LATE_EVENT)
    assert rep2.telemetry_evidence["agent_provider"] == "deterministic"
    assert "ungrounded" in rep2.telemetry_evidence["provider_fallback_reason"]
    assert "99/100" not in rep2.incident_summary
    assert rep2.telemetry_evidence["rejected_llm_text"] == llm.reply  # kept for audit, not shown as the summary


def test_extractive_answer_keeps_the_section_heading():
    """Limits quoted from a list keep the heading that says which machine group they belong to."""
    from types import SimpleNamespace

    from services.qa_service import extractive_answer

    text = ("2.1 Zone Definitions for Group 2 Machines on Rigid Supports:\n- Zone D (Dangerous): RMS velocity > 4.5 mm/s.\n"
            "2.2 Zone Definitions for Group 1 Machines or Flexible Foundations:\n- Zone D: greater than 7.1 mm/s for these machines.")
    chunk = SimpleNamespace(content=text, document_code="STD-X", page_number=2)
    ans = extractive_answer("Zone D velocity for group 1 machines", [chunk], max_sentences=2)
    assert "Group 1 Machines or Flexible Foundations: Zone D: greater than 7.1" in ans
    assert "Group 2 Machines on Rigid Supports: Zone D (Dangerous)" in ans


def test_insufficient_with_trailing_citations_counts_as_declined():
    from services.qa_service import is_insufficient

    assert is_insufficient("Insufficient evidence [STD-ISO-10816-3-2009 p.2].")
    assert is_insufficient("insufficient evidence")
    assert not is_insufficient("Zone D means insufficient evidence of safety [X p.1]")


def test_narrative_may_quote_risk_factor_points():
    """Found by the real-LLM run: a narrative quoting 'trend (4.54 pts)' was wrongly rejected."""
    from agents.graph import IncidentWorkflow
    from agents.provider import build_grounding_text, ungrounded_numbers

    from tests.test_graph_workflow import LATE_EVENT

    rep = IncidentWorkflow(provider_name="deterministic").run(LATE_EVENT)
    text = " ".join(f"{f.name} {f.contribution} pts" for f in rep.risk_assessment.factors)
    assert ungrounded_numbers(text, [build_grounding_text(rep)]) == []
