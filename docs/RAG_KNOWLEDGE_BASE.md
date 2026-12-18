# RAG knowledge base: technical references and NASA research

This page describes the documents AutoInfra retrieves from, how they are parsed, chunked and
ranked, and what was measured. Every number below comes from a script run in this repository on
16 Dec 2026; the output files are named next to each table.

## 1. Sources and authority

| Code | Title | Source type | What it is |
|---|---|---|---|
| `REF-REX-ZA2115-R3` | Rexnord ZA-2115 Spherical Roller Bearing Technical Reference | engineering reference | Compiled by AutoInfra; **not a Rexnord publication**. Geometry from the IMS documentation; every other value labelled Illustrative or Unverified. 11 pages. |
| `REF-NSK-INSPECT-R5` | NSK Bearing Inspection and Maintenance Reference | engineering reference | Compiled by AutoInfra from condition-monitoring literature; **not an NSK publication** and quotes no NSK catalogue values. 9 pages. |
| `REF-VIB-ISO10816-R2` | Industrial Vibration and ISO Reference | standards reference | Summarises ISO 10816-3 zone boundaries as reproduced by public secondary sources; does not reproduce the standard. Separates ISO content from AutoInfra site practice. 9 pages. |
| `NASA-…`, `NTRS-…` | 7 NASA technical reports (table below) | NASA research | Downloaded from the NASA Technical Reports Server with their metadata. |

Ranking order for maintenance guidance (`authority_ranks` in `data/manuals/source_registry.json`):
manufacturer documentation (1) > standards reference (2) > engineering reference (3) > NASA
research (4) > AutoInfra illustrative example (5). No manufacturer document is in the corpus: none
is available under a licence that allows redistribution.

Every value in the three references carries one of these labels: **Published**, **ISO (secondary
source)**, **Textbook formula**, **AutoInfra rule**, **Illustrative**, **Unverified**. The old
manuals (`OEM-REX-ZA2115-REV2`, `OEM-NSK-GUIDE-REV4`, `STD-ISO-10816-3-2009`) contained values that
could not be traced to any source, such as a 64,500 N dynamic rating and a 48-hour replacement
rule. They were withdrawn, and the Rexnord reference says so in section 3.1.

### NASA research reports

Selected from NTRS searches for bearing fault diagnosis, bearing damage detection, bearing life,
oil debris and grease degradation. `python -m rag.fetch_research` reads every field from the NTRS
API and keeps a record only if it is PUBLIC, carries a public-use copyright determination, has a PDF
and mentions bearings.

| Code | Title | Authors | Date | Type |
|---|---|---|---|---|
| NASA-TM-2017-219545 | Rolling-Bearing Service Life Based on Probable Cause for Removal: A Tutorial | Zaretsky, E. V.; Branzai, E. V. | 2017-09 | Technical Memorandum |
| NASA-TP-2013-215305-REV1 | Rolling Bearing Life Prediction, Theory, and Application | Zaretsky, E. V. | 2016-11 | Technical Publication |
| NASA-TM-2004-213382 | Transmission Bearing Damage Detection Using Decision Fusion Analysis | Dempsey, P. J.; Lewicki, D. G.; Decker, H. J. | 2004-11 | Technical Memorandum |
| NASA-TM-2006-214380 | Tapered Roller Bearing Damage Detection Using Decision Fusion Analysis | Dempsey, P. J.; Kreider, G.; Fichter, T. | 2006-07 | Technical Memorandum |
| NASA-TM-2011-217117 | Investigation of Bearing Fatigue Damage Life Prediction Using Oil Debris Monitoring | Dempsey, P. J.; Bolander, N.; Haynes, C.; Toms, A. M. | 2011-11 | Technical Memorandum |
| NASA-TM-2005-213597 | Hybrid Bearing Prognostic Test Rig | Dempsey, P. J.; Certo, J. M.; Handschuh, R. F.; Dimofte, F. | 2005-08 | Preprint |
| NTRS-20150002701 | Accelerated Testing of UH-60 Viscous Bearings for Degraded Grease Fault | Dykas, B.; Hood, A.; Krantz, T.; Klemmer, M. | 2015-02 | Conference paper |

All seven are from NASA Glenn Research Center. The registry also holds each report's NTRS id and
URL, report numbers, NTRS copyright determination, download date and why it was included.
One candidate was left out: NTRS 20090028815, a vibration-analysis paper whose PDF is a scan with a
garbled text layer. No NASA dataset was downloaded or used.

The PDFs are not committed (`data/manuals/research/` is git-ignored); the fetcher downloads them
again. Their chunks are labelled `Research finding`, and the answer prompt says a research passage
describes one experiment and is not a maintenance limit.

## 2. Parsing and chunking (`rag/chunker.py`)

- **Parsing:** PyMuPDF reads each line with its font size and weight. The running header and
  footer, the table of contents and figure labels are dropped. Table rows come out as
  `Header: cell; Header: cell`, so a row stays one readable unit.
- **Sections:** a numbered heading (`8.1 Outer race spalling`) opens a section, and its path
  (`8 Bearing failure modes > 8.1 Outer race spalling`) is kept. Research reports use unnumbered
  headings: their cover, report-series boilerplate, References, Acknowledgments and the
  documentation page are dropped.
- **Chunks:** a chunk never crosses a section. A long section is split into balanced pieces of
  at most 1000 characters, each starting with the section heading. Each Rexnord failure mode
  (symptoms, root cause, corrective action) is a single chunk. Pieces with fewer than 12 words are
  dropped.
- **Metadata on every chunk:** document title and code, section title and path, first and last
  page, equipment and bearing type, technical topic, fault categories, source type and name,
  authority rank, document URL, publication date, verification status, value labels found in the
  passage and provenance.
- **Embedding:** the embedded text is the document title, the section path and the content, so a
  passage carries its context.
- **Corpus:** 398 chunks. The references contribute 37, 31 and 28; the NASA reports 15 to 110 each.

## 3. Retrieval (`services/rag_service.py`)

- **Hybrid score.** `similarity_score` = 0.65 × cosine similarity + 0.35 × IDF-weighted share of
  the question's words found in the passage. Exact technical terms (BPFO, saturation, kurtosis)
  now count even when the embedding ranks a passage low. Bibliography chunks get no keyword
  credit, because they repeat every keyword without answering anything.
- **Off-topic guard.** A passage sharing less than 20 % of the question's weighted words must have
  a cosine of at least 0.5 to be returned.
- **Source-aware ordering.** Reference passages come first, sorted by score. NASA passages fill
  free slots, or take one slot when they score higher than every reference passage.
- **Defaults:** the agents (`retrieve_evidence`) leave NASA research out unless asked.
  `/evidence` and `/ask` include it, and `include_research=false` turns it off.
- **API:**
  - `/evidence` results keep all original fields and add `source_type`, `source_name`,
    `document_url`, `publication_date`, `authority_rank`, `verification_status`, `section_path`,
    `page_end`, `technical_topic`, `fault_category`, `equipment_type` and `bearing_type`.
  - `/ask` citations add `source_type`, `verification_status` and `document_url`.
- **Database:** migration `e2b8d4a61c35` adds nullable provenance columns to `technical_documents`
  and `page_end` plus `chunk_metadata` (JSONB) to `document_chunks`. No other table changes.
- **Agent contract.** The compliance and RCA agents read the manuals' wording, so the new
  references keep it:
  - **Compliance agent:** ISO-document chunks containing `mm/s`, `LOTO` / `14 days` and `DAQ` /
    `saturation`.
  - **RCA agent:** the `Root Cause:` / `Corrective Action:` labels under each `8.x` heading.

## 4. Results

Embedding engine for every result below: the offline hashed fallback. MiniLM cannot be downloaded
in this sandbox; your laptop uses MiniLM, so re-run the commands in section 5 there.

**Retrieval on 20 labelled questions** (`evaluation/rag_questions.json`, relabelled for the new
references; NASA passages are not labelled and not scored):

| Retrieval | hit@1 | hit@3 | precision@3 | recall@5 | MRR | median latency |
|---|---|---|---|---|---|---|
| Dense only (keyword weight 0) | 0.70 | 0.85 | 0.43 | 0.39 | 0.78 | 0.96 ms |
| Hybrid (this change) | 0.75 | 1.00 | 0.57 | 0.42 | 0.88 | 1.49 ms |

Files: `outputs/evaluation_phase6/rag_kb_v2/` and `outputs/evaluation_phase6/rag_kb_v2_dense_only/`.

`python -m evaluation.calibrate_similarity` with hybrid scoring:
- **Relevant questions:** 20 of 20 found an expected page in the top 8, with scores from 0.386
  (minimum) to 0.587 (median).
- **Off-topic questions:** 8 questions scored at most 0.234.
- **Suggested cut-off:** 0.33.
- **Default cut-off:** 0.25, so all 20 relevant questions are still answerable
  (`answerable_with_production_cutoff` = 1.0).

**The eight representative questions** (top hit with NASA research included; file
`rag_kb_v2/representative_queries_retrieval.json`):

| Question | Top passage |
|---|---|
| What causes outer race spalling? | REF-REX-ZA2115-R3 p.7, 8.1 Outer race spalling |
| What is the difference between BPFO and BPFI? | REF-NSK-INSPECT-R5 p.5, 6.1 BPFO, BPFI, BSF and FTF |
| What does elevated kurtosis with normal RMS indicate? | REF-NSK-INSPECT-R5 p.6, 7 Bearing fault identification |
| What causes bearing overheating? | REF-REX-ZA2115-R3 p.7, 8 Bearing failure modes (NSK 9.1 Causes of bearing overheating is 2nd) |
| What are the possible symptoms of lubrication starvation? | REF-NSK-INSPECT-R5 p.6, 8.1 Symptoms of lubrication starvation |
| How should bearing contamination be investigated? | REF-NSK-INSPECT-R5 p.7, 11.1 How to investigate bearing contamination |
| What does sensor saturation mean? | REF-VIB-ISO10816-R2 p.7, 13 Signal clipping and saturation |
| Which technical reference supports a maintenance recommendation? | REF-NSK-INSPECT-R5 p.3, 3.1 Preventive maintenance |

Before the hybrid score, "What does sensor saturation mean?" returned nothing above the cut-off.

**Answers** (`/ask` logic, files `representative_queries_answers_extractive.json` and
`…_gemini.json`):
- **Without an LLM:** all 8 return cited sentences. "What is the boiling point of mercury in
  kelvin?" returns "Insufficient evidence".
- **With Gemini (`gemini-3.5-flash-lite`):** all 8 answers cite `[CODE p.N]` and passed the
  grounding check (no rejection), and the mercury question was refused. Example: "Bearing
  overheating can be caused by over-greasing, lubricant starvation, or the wrong viscosity
  [REF-NSK-INSPECT-R5 p.7]…".
- **Weak answer:** for "Which technical reference supports a maintenance recommendation?" Gemini
  answered with one sentence citing REF-REX-ZA2115-R3 p.3. The question is broad, and the answer is
  thin.

**Tests:** `tests/test_rag_knowledge_base.py` has 25 tests: generation, sections, glyphs, truncation
and overflow, metadata, section-bounded chunks, labels, the 8 queries, the off-topic refusal,
research ordering, the API contract, citations and the NTRS fetcher without network. The full
suite gives 194 passed, 0 failed.

## 5. Commands

```bash
python data/manuals/generate_manuals.py   # rebuild the three PDFs
python -m rag.fetch_research               # download the NASA reports + record provenance
python -m rag.ingest_docs                  # re-index FAISS + PostgreSQL (prunes withdrawn documents)
python -m evaluation.eval_rag --sub rag_kb_v2
python -m evaluation.calibrate_similarity
```

`alembic upgrade head` first, for the new provenance columns.

## 6. Limitations

- **Untested on MiniLM:** all scores come from the hashed fallback embedder; MiniLM rankings and
  scores will differ.
- **Earlier evaluation results:** `docs/EVALUATION.md`, the IEEE paper and the pitch quote RAG and
  LLM-comparison figures measured on the withdrawn manuals and the previous question set. They have
  not been re-run or edited.
- **Compliance agent label:** the agent still prints the fixed label "DAQ Integrity Clause (ISO
  10816-3 Sec 3.2)". The new ISO reference describes that rule as an AutoInfra rule in its section
  13, not as an ISO clause. Changing the label is outside this task's scope.
- **Unlabelled NASA retrieval:** retrieval of the NASA reports is not scored, because they have no
  labelled questions yet.
