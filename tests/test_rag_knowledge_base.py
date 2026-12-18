"""
Tests for the technical-manual and RAG knowledge-base upgrade:
manual generation (data/manuals/generate_manuals.py + manualgen/), section-aware parsing and
chunking (rag/chunker.py), the source registry, NASA research provenance (rag/fetch_research.py),
source-aware hybrid retrieval (services/rag_service.py) and the retrieval API contract.

Retrieval tests use the committed FAISS index (outputs/faiss_index), like test_rag_service.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MANUALS = ROOT / "data" / "manuals"
sys.path.insert(0, str(MANUALS))

import generate_manuals  # noqa: E402
from manualgen import model  # noqa: E402

CODES = {"REF-REX-ZA2115-R3", "REF-NSK-INSPECT-R5", "REF-VIB-ISO10816-R2"}


# --------------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------------
def _walk_sections(sections):
    for s in sections:
        yield s
        yield from _walk_sections(s.subsections)


def _strings(doc):
    """Every piece of text the renderer will draw for one document (markup removed)."""
    out = [doc.title, doc.subtitle, doc.disclaimer, doc.footer_note]
    for sec in _walk_sections(doc.sections):
        out.append(sec.title)
        for b in sec.blocks:
            if isinstance(b, model.P):
                out.append(b.text)
            elif isinstance(b, model.Bullets):
                out.extend(b.items)
            elif isinstance(b, model.Table):
                out.extend(b.header)
                out.extend(c for row in b.rows for c in row)
                out.append(b.caption or "")
            elif isinstance(b, model.Callout):
                out.extend([b.title, b.text])
            elif isinstance(b, model.Formula):
                out.extend(b.lines)
                out.append(b.where or "")
            elif isinstance(b, model.Figure):
                out.append(b.caption)
    out.extend(t for pair in doc.glossary for t in pair)
    out.extend(doc.references)
    return [re.sub(r"<[^>]+>", "", s).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">") for s in out if s]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _body_text(pdf) -> str:
    """Text of all pages without the running header and footer, so a paragraph that continues
    across a page break reads as one string."""
    import pymupdf

    out = []
    for page in pdf:
        r = page.rect
        out.append(page.get_text(clip=pymupdf.Rect(r.x0, r.y0 + r.height * 0.065, r.x1, r.y1 - r.height * 0.065)))
    return " ".join(out)


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("manuals")
    paths = generate_manuals.generate(out)
    return {p.name: p for p in paths}


@pytest.fixture(scope="module")
def docs():
    return {d.filename: d for d in generate_manuals.documents()}


# --------------------------------------------------------------------------------------------
# 1-6: PDF generation, structure, glyphs, truncation, extraction and metadata
# --------------------------------------------------------------------------------------------
def test_three_pdfs_generate_with_cover_toc_and_page_numbers(generated, docs):
    import pymupdf

    assert set(generated) == set(docs) and len(generated) == 3
    for name, path in generated.items():
        with pymupdf.open(path) as pdf:
            assert 6 <= pdf.page_count <= 16, (name, pdf.page_count)   # comprehensive, no filler
            cover = pdf[0].get_text()
            assert docs[name].code in cover and "DOCUMENT CODE:" in cover
            assert "Contents" in pdf[1].get_text()
            for i, page in enumerate(pdf, 1):
                if i > 1:
                    assert f"Page {i} of {pdf.page_count}" in page.get_text(), (name, i)
            assert pdf.get_toc(), "PDF outline (bookmarks) missing"


def test_every_section_and_requested_topic_is_present(generated, docs):
    import pymupdf

    for name, doc in docs.items():
        with pymupdf.open(generated[name]) as pdf:
            text = _norm(" ".join(p.get_text() for p in pdf))
        for sec in _walk_sections(doc.sections):
            assert _norm(f"{sec.number} {sec.title}") in text, (name, sec.number, sec.title)
        assert _norm("Glossary") in text and _norm("References") in text
    rex = _norm(" ".join(s.title for s in _walk_sections(docs["rexnord_za2115_bearing_manual.pdf"].sections)))
    for topic in ("outer race spalling", "inner race damage", "roller skidding", "cage damage", "lubrication failure",
                  "contamination", "root cause analysis", "troubleshooting", "safety precautions", "radial internal clearance"):
        assert _norm(topic) in rex, topic
    nsk = _norm(" ".join(s.title for s in _walk_sections(docs["nsk_bearing_maintenance_guide.pdf"].sections)))
    for topic in ("kurtosis and crest factor", "FFT analysis", "BPFO, BPFI, BSF and FTF", "defect frequency calculations",
                  "acoustic inspection", "replacement criteria", "LOTO"):
        assert _norm(topic) in nsk, topic
    iso = _norm(" ".join(s.title for s in _walk_sections(docs["iso_10816_3_vibration_severity.pdf"].sections)))
    for topic in ("machine classifications", "rigid and flexible supports", "measurement directions", "RMS velocity",
                  "severity zones", "ALARM and TRIP", "signal clipping and saturation", "compliance reporting"):
        assert _norm(topic) in iso, topic


def test_every_character_has_a_glyph_in_the_embedded_font(docs):
    import os

    from reportlab.pdfbase.ttfonts import TTFontFile

    from manualgen import render

    for fn in ("Vera.ttf", "VeraBd.ttf", "VeraIt.ttf"):
        cmap = TTFontFile(os.path.join(render._FONT_DIR, fn)).charToGlyph
        for doc in docs.values():
            missing = {ch for s in _strings(doc) for ch in s if ord(ch) not in cmap and ch not in "\n\t"}
            assert not missing, (fn, doc.code, sorted(missing))


def test_no_text_is_truncated_or_overflows_the_page(generated, docs):
    import pymupdf

    for name, doc in docs.items():
        with pymupdf.open(generated[name]) as pdf:
            text = _norm(" ".join(p.get_text() for p in pdf) + " " + _body_text(pdf))
            for page in pdf:
                w = page.rect.width
                for x0, y0, x1, y1, *_ in page.get_text("blocks"):
                    assert x0 >= 0 and x1 <= w + 0.5, (name, page.number + 1, x0, x1)
        for s in _strings(doc):
            if len(_norm(s)) >= 4:
                assert _norm(s) in text, (name, s[:80])


def test_pdfs_are_searchable_and_metadata_is_read_back(generated):
    from rag.chunker import detect_document_metadata, extract_pages_from_pdf

    for name, path in generated.items():
        pages = extract_pages_from_pdf(path)
        assert len(pages) >= 6 and all(p["text"].strip() for p in pages)
        meta = detect_document_metadata(pages[0]["text"], path.stem)
        assert meta["document_code"] in CODES
        assert meta["revision"] and meta["document_code"].endswith(f"-R{meta['revision']}")


def test_registry_describes_every_manual_and_ranks_sources():
    from rag.chunker import load_registry

    reg = load_registry(MANUALS)
    for rel in ("rexnord_za2115_bearing_manual.pdf", "nsk_bearing_maintenance_guide.pdf", "iso_10816_3_vibration_severity.pdf"):
        e = reg[rel]
        assert e["document_code"] in CODES
        assert e["source_type"] in ("engineering_reference", "standards_reference")
        assert "not a" in e["source_name"].lower() or e["source_type"] == "standards_reference"
        for key in ("document_title", "verification_status", "provenance", "authority_rank", "equipment_type"):
            assert e.get(key), (rel, key)
    data = json.loads((MANUALS / "source_registry.json").read_text(encoding="utf-8"))
    ranks = data["authority_ranks"]
    assert ranks["manufacturer_documentation"] < ranks["standards_reference"] < ranks["engineering_reference"] \
        < ranks["nasa_research"] < ranks["autoinfra_illustrative"]
    for e in data["documents"]:
        if e["source_type"] == "nasa_research":
            p = e["provenance"]
            assert e["document_url"].startswith("https://ntrs.nasa.gov/citations/")
            assert p["authors"] and p["ntrs_id"] and p["downloaded_on"] and p["copyright_determination"]
            assert e["publication_date"] and e["document_type"] and p["source_organization"].startswith("National Aeronautics")
            assert e["file"].startswith("research/")


# --------------------------------------------------------------------------------------------
# 7: chunking respects section boundaries
# --------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def manual_chunks(generated):
    from rag.chunker import DEFAULT_CHUNK_SIZE, chunk_pdf_document, load_registry

    reg = load_registry(MANUALS)
    return {name: chunk_pdf_document(path, chunk_size=DEFAULT_CHUNK_SIZE, registry_entry=reg[name])
            for name, path in generated.items()}


def test_chunks_stay_inside_one_section_and_carry_provenance(manual_chunks, docs):
    from rag.chunker import DEFAULT_CHUNK_SIZE

    for name, chunks in manual_chunks.items():
        doc = docs[name]
        headings = [f"{s.number} {s.title}" for s in _walk_sections(doc.sections)]
        assert chunks
        for c in chunks:
            assert len(c["content"]) <= DEFAULT_CHUNK_SIZE + 120, (c["section_title"], len(c["content"]))
            assert c["content"].startswith(c["section_title"])
            others = [h for h in headings if h != c["section_title"] and re.search(rf"(?m)^{re.escape(h)}$", c["content"])]
            assert not others, (c["section_title"], others)
            for key in ("document_title", "document_code", "section_title", "section_path", "page_number", "page_end",
                        "equipment_type", "technical_topic", "source_type", "source_name", "authority_rank",
                        "verification_status", "provenance"):
                assert c.get(key) not in (None, ""), (name, key)
            assert c["document_code"] == doc.code
        # no cover or table-of-contents chunks
        assert not any("Contents" == c["section_title"] or "DOCUMENT CODE:" in c["content"] for c in chunks)


def test_failure_modes_keep_diagnosis_with_corrective_action(manual_chunks):
    chunks = manual_chunks["rexnord_za2115_bearing_manual.pdf"]
    for sub in ("8.1", "8.2", "8.3", "8.4", "8.5", "8.6"):
        mine = [c for c in chunks if c["section_title"].startswith(sub + " ")]
        assert len(mine) == 1, sub   # one passage answers the whole failure mode
        text = mine[0]["content"]
        assert "Symptoms." in text and "Root Cause:" in text and "Corrective Action:" in text, sub


def test_unverified_and_illustrative_values_are_labelled_on_chunks(manual_chunks):
    all_chunks = [c for cs in manual_chunks.values() for c in cs]
    unverified = [c for c in all_chunks if "UNVERIFIED:" in c["content"]]
    illustrative = [c for c in all_chunks if "ILLUSTRATIVE:" in c["content"]]
    assert unverified and illustrative
    assert all("Unverified" in c["value_status_labels"] for c in unverified)
    assert all("Illustrative" in c["value_status_labels"] for c in illustrative)


def test_research_reports_drop_cover_boilerplate_and_reference_lists(tmp_path):
    from rag.chunker import _sections

    def h(t):
        return {"kind": "heading", "number": "", "title": t, "text": t, "page": 1}

    def t(x):
        return {"kind": "text", "text": x, "page": 1}

    units = [h("General Information"), t("The NASA STI Program Office ..."), h("Abstract"), t("We tested bearings."),
             h("Results"), t("Spalls grew."), h("2 KM_ +NW"), t("noise"), h("References"), t("1. Someone, 1999.")]
    secs = _sections(units, drop_front_matter=True)
    assert [s["title"] for s in secs] == ["Abstract", "Results"]
    assert "noise" in " ".join(u["text"] for u in secs[-1]["units"])   # OCR-noise heading merged, not a section


# --------------------------------------------------------------------------------------------
# 8-11: retrieval quality, source awareness, citations
# --------------------------------------------------------------------------------------------
REPRESENTATIVE = [
    ("What causes outer race spalling?", "REF-REX-ZA2115-R3", "8.1 Outer race spalling"),
    ("What is the difference between BPFO and BPFI?", "REF-NSK-INSPECT-R5", "6.1 BPFO, BPFI, BSF and FTF"),
    ("What does elevated kurtosis with normal RMS indicate?", "REF-NSK-INSPECT-R5", None),
    ("What causes bearing overheating?", "REF-NSK-INSPECT-R5", "9.1 Causes of bearing overheating"),
    ("What are the possible symptoms of lubrication starvation?", "REF-NSK-INSPECT-R5", "8.1 Symptoms of lubrication starvation"),
    ("How should bearing contamination be investigated?", "REF-NSK-INSPECT-R5", "11.1 How to investigate bearing contamination"),
    ("What does sensor saturation mean?", "REF-VIB-ISO10816-R2", "13 Signal clipping and saturation"),
    ("Which technical reference supports a maintenance recommendation?", None, None),
]


@pytest.mark.parametrize("question,code,section", REPRESENTATIVE)
def test_representative_questions_retrieve_the_answering_section(question, code, section):
    from services.rag_service import retrieve_evidence

    hits = retrieve_evidence(question, top_k=4)
    assert hits, question
    assert all(h.document_code in CODES for h in hits)          # research excluded by default
    if section:
        assert any(h.document_code == code and h.section_title == section for h in hits), \
            [(h.document_code, h.section_title) for h in hits]
    elif code:
        assert hits[0].document_code == code and "kurtosis" in hits[0].content.lower()


def test_off_topic_question_returns_nothing():
    from services.rag_service import retrieve_evidence

    assert retrieve_evidence("What is the boiling point of mercury in kelvin?", top_k=4, include_research=True) == []


def test_research_is_opt_in_and_ranked_after_references():
    from services.rag_service import get_rag_engine

    eng = get_rag_engine()
    assert eng._ensure_initialized()
    if not any(m.get("source_type") == "nasa_research" for m in eng._metadata.values()):
        pytest.skip("No NASA reports indexed (run python -m rag.fetch_research, then python -m rag.ingest_docs)")
    q = "oil debris monitoring of bearing fatigue damage to predict remaining useful life"
    plain = eng.query_knowledge_base(q, top_k=6, min_similarity=0.0)
    assert all(eng.chunk_metadata(h.chunk_id)["source_type"] != "nasa_research" for h in plain)
    mixed = eng.query_knowledge_base(q, top_k=6, min_similarity=0.0, include_research=True)
    kinds = [eng.chunk_metadata(h.chunk_id)["source_type"] == "nasa_research" for h in mixed]
    assert any(kinds)
    first_research = kinds.index(True)
    assert all(kinds[first_research:]), "a reference passage was ranked below a research passage"
    only = eng.query_knowledge_base(q, top_k=3, min_similarity=0.0, source_types=["nasa_research"])
    assert only and all(h.document_code.startswith(("NASA", "NTRS")) for h in only)


def test_evidence_endpoint_keeps_contract_and_adds_provenance():
    from fastapi.testclient import TestClient

    from api.main import app

    r = TestClient(app).get("/evidence", params={"q": "What does sensor saturation mean?", "top_k": 3})
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"query", "top_k", "embedding_engine", "latency_ms", "results"}
    assert body["results"]
    for res in body["results"]:
        assert set(res) >= {"chunk_id", "document_title", "document_code", "section_title", "page_number",
                            "similarity_score", "content"}
        assert res["source_type"] and res["verification_status"] and res["section_path"]
    r2 = TestClient(app).get("/evidence", params={"q": "bearing", "top_k": 3, "include_research": "false"})
    assert r2.status_code == 200
    assert all(x["source_type"] != "nasa_research" for x in r2.json()["results"])


def test_answers_cite_document_and_page_with_source_type():
    from services.qa_service import answer_question

    a = answer_question("What are the possible symptoms of lubrication starvation?", provider="deterministic")
    assert a.mode in ("extractive", "llm")
    assert re.search(r"\[REF-[A-Z0-9-]+ p\.\d+\]", a.answer)
    assert a.citations and all(c.source_type for c in a.citations)
    assert all(re.match(r"^\d", c.section_title) for c in a.citations)


def test_llm_context_labels_research_and_unverified_values(monkeypatch):
    from integration.contracts.interfaces import RAGChunkPayload
    from services import qa_service

    seen = {}

    def fake_chat(prompt, system=None, provider=None, **kw):
        seen["prompt"], seen["system"] = prompt, system
        return None

    chunk = RAGChunkPayload(chunk_id="c1", document_title="T", document_code="NASA-TM-2011-217117", section_title="Results",
                            page_number=4, similarity_score=0.6, content="Spall growth was detected by oil debris mass.")
    monkeypatch.setattr("agents.llm_client.chat", fake_chat)
    monkeypatch.setattr(qa_service, "_provenance", lambda cid: {"source_type": "nasa_research",
                                                                "verification_status": "Research finding"})
    ans = qa_service.answer_question("How was spall growth detected?", retriever=lambda q, k: [chunk])
    assert "[NASA-TM-2011-217117 p.4] (NASA research (experimental finding); values: Research finding)" in seen["prompt"]
    assert "not present it as a maintenance limit" in seen["system"] or "never present it as a maintenance limit" in seen["system"]
    assert ans.citations[0].source_type == "nasa_research"


# --------------------------------------------------------------------------------------------
# NASA fetcher (no network: NTRS responses are faked)
# --------------------------------------------------------------------------------------------
def _ntrs_record(i, title="Bearing damage detection", copyright_type="PUBLIC_USE_PERMITTED", distribution="PUBLIC"):
    return {"id": int(i), "title": title, "abstract": "Rolling element bearing tests.", "distribution": distribution,
            "stiType": "TECHNICAL_MEMORANDUM", "stiTypeDetails": "Technical Memorandum (TM)",
            "copyright": {"determinationType": copyright_type},
            "center": {"name": "Glenn Research Center"},
            "publications": [{"publicationDate": "2011-11-01T00:00:00"}],
            "otherReportNumbers": ["E-1", "NASA/TM-2011-217117"],
            "authorAffiliations": [{"sequence": 1, "meta": {"author": {"name": "B"}}},
                                   {"sequence": 0, "meta": {"author": {"name": "A"}}}],
            "downloads": [{"links": {"pdf": f"/api/citations/{i}/downloads/{i}.pdf"}}]}


def test_fetch_research_records_provenance_and_filters(tmp_path, monkeypatch):
    from rag import fetch_research as fr

    registry = tmp_path / "source_registry.json"
    registry.write_text(json.dumps({"authority_ranks": {}, "documents": []}), encoding="utf-8")
    records = {"1": _ntrs_record("1"),
               "2": _ntrs_record("2", copyright_type="MAY_INCLUDE_COPYRIGHT_MATERIAL"),
               "3": _ntrs_record("3", title="Composite panel testing") | {"abstract": "Panels."},
               "4": _ntrs_record("4", distribution="LIMITED")}

    def fake_get(url, timeout=90):
        if url.endswith(".pdf"):
            return b"%PDF-1.4 test"
        return json.dumps(records[url.rsplit("/", 1)[-1]]).encode()

    monkeypatch.setattr(fr, "_get", fake_get)
    rep = fr.fetch(["1", "2", "3", "4"], out_dir=tmp_path / "research", registry_path=registry)
    assert [r["id"] for r in rep["added"]] == ["1"]
    reasons = {r["id"]: r["reason"] for r in rep["skipped"]}
    assert "copyright" in reasons["2"] and "bearing" in reasons["3"] and "distribution" in reasons["4"]
    entry = json.loads(registry.read_text(encoding="utf-8"))["documents"][0]
    assert entry["document_code"] == "NASA-TM-2011-217117"
    assert entry["source_type"] == "nasa_research" and entry["verification_status"] == "Research finding"
    assert entry["provenance"]["authors"] == ["A", "B"]
    assert entry["publication_date"] == "2011-11-01"
    assert entry["document_url"] == "https://ntrs.nasa.gov/citations/1"
    assert entry["provenance"]["downloaded_on"] and "not manufacturer" in entry["provenance"]["note"]
    assert (tmp_path / "research" / "1.pdf").read_bytes().startswith(b"%PDF")
    # second run updates in place, no duplicate
    rep2 = fr.fetch(["1"], out_dir=tmp_path / "research", registry_path=registry)
    assert rep2["updated"] and len(json.loads(registry.read_text(encoding="utf-8"))["documents"]) == 1


def test_research_folder_is_git_ignored():
    assert "data/manuals/research/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
