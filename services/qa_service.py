"""
AutoInfra: grounded question answering over the manuals (implementation plan sections 10.2-10.3)
================================================================================================

answer_question(q) retrieves passages, then answers in one of three modes:

  llm          an LLM (agents/llm_client.py) answers from the passages only. The answer is accepted
               only if (a) every number in it appears in the passages and (b) every [CODE p.N]
               citation it gives names a retrieved passage. Otherwise it is rejected and the
               extractive answer is returned with the rejection reason.
  extractive   no LLM configured (or it was rejected): the sentences of the retrieved passages that
               share the most words with the question, each with its citation.
  insufficient no passage passes the similarity cut-off, or the LLM itself replies "Insufficient
               evidence": the answer says so and gives nothing else.

Nothing in the answer comes from outside the retrieved passages.
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

from agents.provider import ungrounded_numbers

INSUFFICIENT = "Insufficient evidence"
STOP = set("a an and are as at be by can do does for from how i if in is it its of on or should the this to "
           "what when where which who why with within".split())

SYSTEM_PROMPT = (
    "You answer maintenance and safety questions for industrial bearings using ONLY the numbered context "
    "passages. Rules: every sentence must end with the citation of the passage it uses, written exactly as "
    "[CODE p.PAGE]; copy numbers and units exactly as written; never add limits, procedures or numbers that "
    f"are not in the passages; if the passages do not answer the question, reply exactly '{INSUFFICIENT}'. "
    "Keep the answer under 120 words."
)


@dataclass
class Citation:
    document_code: str
    page_number: int
    section_title: str
    chunk_id: str
    similarity_score: float


@dataclass
class Answer:
    question: str
    answer: str
    mode: str                        # llm | extractive | insufficient
    citations: List[Citation] = field(default_factory=list)
    model: Optional[str] = None
    rejected_reason: Optional[str] = None
    llm_text: Optional[str] = None   # the LLM's own answer, kept even when the check rejected it
    retrieval_ms: float = 0.0
    generation_ms: float = 0.0

    def to_dict(self):
        return asdict(self)


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text.lower()) if w not in STOP}


_HEADING_RE = re.compile(r"^\d+(?:\.\d+)+\s+\S.*:$")  # "2.2 Severity Zone Definitions for Group 1 Machines:"


def _sentences(text: str) -> List[tuple]:
    """(sentence, section heading) pairs: bullets and lines of a passage, PDF line wraps re-joined,
    page banners dropped. Numbered headings are not answers themselves; they give the sentences
    under them their context (e.g. which machine group a list of limits belongs to)."""
    # A wrapped line continues the previous one, unless it starts a numbered heading like "2.2 ".
    text = re.sub(r"\n\s*(?=[a-z(]|\d(?![\d.]*\.\d+\s))", " ", text)
    out, heading = [], None
    for line in re.split(r"\n|\s-\s(?=[A-Z])", text):
        s = re.sub(r"\s+", " ", line).strip().lstrip("- ").strip()
        if _HEADING_RE.match(s):
            heading = s.rstrip(":").strip()
            continue
        if len(s) < 25 or s.isupper() or re.match(r"^(SECTION \d|DOCUMENT CODE|.*\(PAGE \d+\).*$)", s):
            continue
        out.append((s if len(s) <= 320 else s[:317].rsplit(" ", 1)[0] + "...", heading))
    return out


def extractive_answer(question: str, chunks, max_sentences: int = 3) -> str:
    """Sentences ranked by IDF-weighted overlap with the question (rarer shared words count more)."""
    import math

    q = _words(question)
    cands = [(s, h, rank, c) for rank, c in enumerate(chunks) for s, h in _sentences(c.content)]
    if not cands:
        return INSUFFICIENT
    df = {}
    for s, h, _, _ in cands:
        for w in _words(s + " " + (h or "")):
            df[w] = df.get(w, 0) + 1
    n = len(cands)
    scored = []
    for s, h, rank, c in cands:
        shared = q & _words(s + " " + (h or ""))
        score = sum(math.log(1 + n / df[w]) for w in shared)
        if score > 0:
            scored.append((score, -rank, (s, h), c))
    if not scored:
        return INSUFFICIENT
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    out, seen, last_heading = [], set(), None
    for _, _, (s, h), c in scored:
        if s in seen:
            continue
        seen.add(s)
        prefix = f"{h}: " if h and h != last_heading else ""
        last_heading = h
        out.append(f"{prefix}{s} [{c.document_code} p.{c.page_number}]")
        if len(out) == max_sentences:
            break
    return " ".join(out)


_CITE_RE = re.compile(r"\[([A-Z][A-Z0-9-]+)\s+p\.?\s*(\d+)\]")


def is_insufficient(text: str) -> bool:
    """The model declined: 'Insufficient evidence', possibly followed by the passages it looked at."""
    return (text or "").strip().lower().startswith(INSUFFICIENT.lower())


def check_llm_answer(text: str, chunks) -> Optional[str]:
    """Reason to reject an LLM answer, or None if it is grounded in the passages."""
    if is_insufficient(text):
        return None
    bad = ungrounded_numbers(_CITE_RE.sub(" ", text), [c.content for c in chunks])  # citations are checked below
    if bad:
        return f"numbers not in the retrieved passages: {bad[:5]}"
    valid = {(c.document_code, int(c.page_number)) for c in chunks}
    cites = [(d, int(p)) for d, p in _CITE_RE.findall(text)]
    if not cites:
        return "no [CODE p.N] citation"
    wrong = [f"{d} p.{p}" for d, p in cites if (d, p) not in valid]
    if wrong:
        return f"cites passages that were not retrieved: {wrong[:3]}"
    return None


def answer_question(question: str, top_k: int = 4, min_similarity: Optional[float] = None,
                    retriever: Optional[Callable] = None, provider: Optional[str] = None) -> Answer:
    from agents.llm_client import chat

    question = (question or "").strip()
    t0 = time.perf_counter()
    if retriever is None:
        from services.rag_service import retrieve_evidence

        chunks = retrieve_evidence(question, top_k=top_k, min_similarity=min_similarity) if question else []
    else:
        chunks = retriever(question, top_k)
    retrieval_ms = round((time.perf_counter() - t0) * 1000, 2)
    cites = [Citation(c.document_code, int(c.page_number), c.section_title, c.chunk_id, c.similarity_score) for c in chunks]
    if not chunks:
        return Answer(question, INSUFFICIENT, "insufficient", [], retrieval_ms=retrieval_ms)

    context = "\n\n".join("[%s p.%d] %s" % (c.document_code, int(c.page_number), re.sub(r"\s+", " ", c.content))
                            for c in chunks)
    t1 = time.perf_counter()
    reply = chat(f"Context passages:\n{context}\n\nQuestion: {question}", system=SYSTEM_PROMPT, provider=provider)
    gen_ms = round((time.perf_counter() - t1) * 1000, 1)
    rejected = None
    if reply is not None:
        rejected = check_llm_answer(reply.text, chunks)
        if rejected is None:
            if is_insufficient(reply.text):
                return Answer(question, INSUFFICIENT, "insufficient", cites, model=f"{reply.provider}:{reply.model}",
                              retrieval_ms=retrieval_ms, generation_ms=gen_ms)
            return Answer(question, reply.text, "llm", cites, model=f"{reply.provider}:{reply.model}",
                          llm_text=reply.text, retrieval_ms=retrieval_ms, generation_ms=gen_ms)
    text = extractive_answer(question, chunks)
    return Answer(question, text, "insufficient" if text == INSUFFICIENT else "extractive", cites,
                  model=(f"{reply.provider}:{reply.model}" if reply else None), rejected_reason=rejected,
                  llm_text=reply.text if reply else None,
                  retrieval_ms=retrieval_ms, generation_ms=gen_ms if reply else 0.0)
