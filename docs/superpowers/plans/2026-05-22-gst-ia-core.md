# GST-IA Core — Master Implementation Workflow

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a production-grade Python library + infrastructure that automates Indian GST compliance — reconciling purchase registers vs GSTR-2B, scoring vendor reliability, computing ITC at risk in INR, drafting GST notice responses, and delivering proactive intelligence to CA firms.

**Architecture:** LangGraph pipeline (InputValidator → Planner → Extractor → Reconciler|Drafter → Analyst → BuildResult) wrapping a pure-Python library (`gst_ia_core`), served via FastAPI + Celery workers backed by PostgreSQL 15 (with pgvector and RLS CDC triggers), Redis 7, and S3/MinIO, all orchestrated via Docker Compose.

**Tech Stack:** Python 3.11+, LangGraph 0.2.x, FastAPI, Celery + Celery Beat, PostgreSQL 15 + pgvector, Redis 7, MinIO (S3), Pydantic v2, openpyxl, pdfplumber + pytesseract, rapidfuzz, Gemini 2.5 Pro/Flash/Flash-Lite + Ollama Qwen2.5, structlog, prometheus-client, Docker Compose.

**PRD Location:** `GST-IA Core PRD.md` in project root (v3.0, 3884 lines)

---

## Token Reset Estimation Strategy

Each token reset represents one context window exhaustion (~200k tokens). Complex implementation sessions consume context through: reading existing files, writing new code, running tests, iterating on failures. Each session realistically handles **1–2 phases** of implementation below.

---

## Phase Map with Token Reset Estimates

| # | Phase | Files / Complexity | Days (PRD) | Est. Resets |
|---|-------|--------------------|------------|-------------|
| 1 | Foundation — all Pydantic models | ~15 model files + tests | 1–5 | **1** |
| 2 | GSTIN validator + Normaliser | 2 files + 200+ GSTIN tests | 6–9 | **0.5** |
| 3 | GSTR-2B Parser (3 schemas) | 1 complex parser + ITC field tests | 10–14 | **1** |
| 4 | PR Parser (8 source systems) | 1 parser, 8 detectors, 60+ fixtures | 15–27 | **3** |
| 5 | Notice PDF Parser (6 types + OCR) | 1 parser + OCR fallback + type tests | 28–37 | **2** |
| 6 | GSTR-1 + GSTR-3B Parsers | 2 parsers + supply type tests | 38–40 | **0.5** |
| 7 | Matching Engine (3-pass, 13 statuses) | 6 files + 14 scenario tests | 41–47 | **2** |
| 8 | Security + Upload validation | 3 files + 13 sub-reason tests | 48–51 | **1** |
| 9 | LLM Router (Redis-backed, 4 tiers) | 1 file + cooldown tests | 52–54 | **0.5** |
| 10 | All 9 Agents + prompts + vector store | 9 agents, 15 prompts, embedding | 55–66 | **4** |
| 11 | LangGraph graph wiring | graph.py + all conditional edges | 67–70 | **1** |
| 12 | Idempotency (hash-based, 24h window) | idempotency.py + 3 scenario tests | 71–73 | **0.5** |
| 13 | Webhooks (delivery, retry, HMAC) | webhook_delivery.py + router + tests | 74–77 | **1** |
| 14 | Audit Log (append-only, 15 event types) | audit_logger.py + router + migration | 78–80 | **1** |
| 15 | CDC trigger + pgvector notice embeddings | SQL trigger + vector_store.py + tests | 81–85 | **1** |
| 16 | Feature Flags + 5 MCP integrations | feature_flags.py + 5 MCP files + tests | 86–91 | **2** |
| 17 | Background Jobs (4 Celery Beat tasks) | background_jobs.py + schedule tests | 92–95 | **1** |
| 18 | API + Worker + DB + Docker Compose | main.py, auth, tasks, DB models, docker | 96–100 | **3** |
| 19 | Security layer (JWT, RLS, encryption) | JWT middleware, field encryption, isolation tests | 101–104 | **2** |
| 20 | Observability (structlog, Prometheus, Grafana) | metrics, alerts, dashboards | 105–107 | **1** |
| 21 | Hardening (load test, accuracy test) | Locust scripts, 100-file accuracy run | 108–110 | **1** |

**Total estimated token resets: ~30** (range: 25–35 depending on debugging overhead)

---

## Session-Start Protocol (every new context window)

When starting a new session after a token reset, always:

1. Read `docs/superpowers/plans/2026-05-22-gst-ia-core.md` (this file) — find the last completed checkbox
2. Read `PROGRESS.md` in project root — see exact last completed step and any blockers
3. Read the PRD section relevant to the current phase before writing any code
4. Continue from the first unchecked `- [ ]` item

---

## Implementation Phases — Detailed Tasks

### Phase 1: Foundation — All Pydantic Models
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_core/models/request.py`
- `src/gst_ia_core/models/response.py` (discriminated union — 9 task result types)
- `src/gst_ia_core/models/invoice.py` (InvoiceRecord, InvoiceRecordRef, MatchResult, MatchStatus)
- `src/gst_ia_core/models/notice.py` (NoticeRecord, NoticeType, NoticeDiscrepancy)
- `src/gst_ia_core/models/vendor.py` (VendorRiskResult, VendorRiskScore)
- `src/gst_ia_core/models/webhook.py` (WebhookEvent, WebhookEventType)
- `src/gst_ia_core/models/audit.py` (AuditEvent)
- `src/gst_ia_core/models/task_results.py` (9 typed result models + discriminated union)
- `src/gst_ia_core/config.py` (GSTIASettings with pydantic-settings)
- `src/gst_ia_core/__init__.py`
- `tests/unit/test_models.py`
- `pyproject.toml`
- `.env.example`
- `docker-compose.yml` (stub — services defined, not yet functional)
- `Makefile`

**Key constraints from PRD:**
- `task_result` is NEVER a dict — always typed Pydantic model with discriminator
- All INR fields: `Decimal`, never `float`
- `TaskResultUnion` uses `Field(discriminator='task_type')`
- 9 task types: GSTR2B_RECONCILE, VENDOR_RISK_SCORE, CASH_FLOW_IMPACT, NOTICE_RESPONSE_DRAFT, FILING_CONSISTENCY_CHECK, PURCHASE_REGISTER_AUDIT, MULTI_PERIOD_TREND, RCM_LIABILITY_CHECK, ISD_DISTRIBUTION_CHECK
- 13 unsupported sub-reasons as enum
- 29 error codes as enum
- `AnalysisResult` must include accuracy fields: `confidence_breakdown`, `requires_ca_review`, `layer1_validation_passed`, `layer2_consistency_score`, `layer3_review_passed`, `disclaimer` (hardcoded), `low_confidence_warning`

- [ ] **Step 1:** Create `pyproject.toml` with all dependencies
- [ ] **Step 2:** Create `src/gst_ia_core/models/invoice.py` — InvoiceRecord (17 fields), MatchStatus (13 variants), MatchResult, InvoiceRecordRef
- [ ] **Step 3:** Write tests for InvoiceRecord — Decimal enforcement, all MatchStatus variants importable
- [ ] **Step 4:** Create `src/gst_ia_core/models/notice.py` — NoticeType (6), NoticeRecord, NoticeDiscrepancy
- [ ] **Step 5:** Create `src/gst_ia_core/models/task_results.py` — all 9 typed results + TaskResultUnion discriminated union
- [ ] **Step 6:** Create `src/gst_ia_core/models/response.py` — AnalysisResult with all accuracy fields + MANDATORY_DISCLAIMER constant
- [ ] **Step 7:** Create `src/gst_ia_core/models/request.py` — AnalysisRequest (frozen=True)
- [ ] **Step 8:** Create `src/gst_ia_core/models/webhook.py` and `audit.py`
- [ ] **Step 9:** Create `src/gst_ia_core/models/vendor.py`
- [ ] **Step 10:** Create `src/gst_ia_core/config.py` — GSTIASettings (all settings from PRD Section 23)
- [ ] **Step 11:** Create `src/gst_ia_core/__init__.py` — exports `run_analysis`, `AnalysisRequest`
- [ ] **Step 12:** Run `pytest tests/unit/test_models.py -v` — all pass
- [ ] **Step 13:** Commit: `feat: add all Pydantic models and discriminated union (Phase 1)`

---

### Phase 2: GSTIN Validator + Normaliser
**Target resets: 0.5** *(combine with Phase 3 in one session)*

**Files to Create:**
- `src/gst_ia_core/matching/gstin_validator.py`
- `src/gst_ia_core/matching/normaliser.py`
- `tests/unit/matching/test_gstin_validator.py` (200+ tests)
- `tests/unit/matching/test_normaliser.py`

**Key constraints from PRD:**
- 37 state codes including Ladakh (38 added 2020)
- GSTIN checksum validation (Mod-36 algorithm)
- Normaliser: all Indian date formats + Excel serial dates (`python-dateutil` + custom serial parser)
- Invoice number normalisation: strip slashes, leading zeros, separators for fuzzy comparison

- [ ] **Step 1:** Create `gstin_validator.py` with `VALID_STATE_CODES` dict (all 37), checksum function, `validate_gstin()` returning `(is_valid, error_reason)`
- [ ] **Step 2:** Write 200+ GSTIN tests — valid GSTINs for all 37 states, invalid checksum, invalid state code, wrong length
- [ ] **Step 3:** Create `normaliser.py` — `normalise_invoice_number()`, `normalise_date()` (handles DD/MM/YYYY, YYYY-MM-DD, Excel serial int, DD-MMM-YYYY), `normalise_gstin()`
- [ ] **Step 4:** Write normaliser tests — all Indian date formats, BOM stripping, Excel serial 44927 → 2023-01-01
- [ ] **Step 5:** Run tests — all pass
- [ ] **Step 6:** Commit: `feat: add GSTIN validator (37 states) and normaliser (Phase 2)`

---

### Phase 3: GSTR-2B Parser
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_core/parsers/base.py`
- `src/gst_ia_core/parsers/gstr2b_parser.py`
- `tests/unit/parsers/test_gstr2b_parser.py`
- `tests/fixtures/gstr2b/v1_sample.json`
- `tests/fixtures/gstr2b/v2_sample.json`
- `tests/fixtures/gstr2b/v3_sample.json`

**Key constraints from PRD:**
- 3 schema versions: v1, v2, v3 — auto-detected from JSON structure
- All 7 supply types: B2B, B2BA, CDNR, CDNA, ISD, IMPG, IMPGSEZ
- All 4 ITC fields: `itc_available` (itcavl=='Y'), `itc_eligible_amount` (elgblitc), `is_reverse_charge` (rchrg=='Y'), `diff_percent` (diffprcnt)
- `raw_source_key` pattern: after parse, raw row → Redis (zlib compressed, TTL=3600), InvoiceRecord holds key only
- Streaming parse not required for JSON (only for Excel)
- Returns `list[InvoiceRecord]`

- [ ] **Step 1:** Create fixture files `v1_sample.json`, `v2_sample.json`, `v3_sample.json` with 5 invoices each covering all supply types
- [ ] **Step 2:** Create `parsers/base.py` — `BaseParser` abstract class with `parse()` → `list[InvoiceRecord]`
- [ ] **Step 3:** Create `gstr2b_parser.py` — schema version detection, B2B/B2BA/CDNR/CDNA/ISD/IMPG/IMPGSEZ extraction, all 4 ITC fields, `raw_source_key` generation (format: `raw:{tenant_id}:{job_id}:{record_id}`)
- [ ] **Step 4:** Write tests — v1/v2/v3 parse correctly, rchrg=Y → is_reverse_charge=True, itcavl=N → itc_available=False, elgblitc captured as Decimal, MALFORMED_GSTR_JSON error raised on bad JSON
- [ ] **Step 5:** Run tests — all pass
- [ ] **Step 6:** Commit: `feat: add GSTR-2B parser (3 schemas, all ITC fields) (Phase 3)`

---

### Phase 4: Purchase Register Parser (8 Source Systems)
**Target resets: 3** *(most complex parsing phase)*

**Files to Create:**
- `src/gst_ia_core/parsers/pr_parser.py` (main orchestrator + 8 system detectors)
- `tests/unit/parsers/test_pr_parser.py`
- `tests/fixtures/purchase_registers/tally_erp9.xlsx`
- `tests/fixtures/purchase_registers/tally_prime.xlsx`
- `tests/fixtures/purchase_registers/busy_accounting.xlsx`
- `tests/fixtures/purchase_registers/zoho_books.xlsx`
- `tests/fixtures/purchase_registers/quickbooks_india.xlsx`
- `tests/fixtures/purchase_registers/marg_erp.xlsx`
- `tests/fixtures/purchase_registers/manual_excel.xlsx`
- `tests/fixtures/purchase_registers/csv_generic.csv` (with BOM)

**Key constraints from PRD:**
- Detection signals per system (see PRD Section 5.3)
- Streaming parse: `openpyxl read_only=True` — 50MB file peak RAM ~8MB (not ~80MB)
- BOM stripping (EF BB BF) for Tally CSV exports
- Multi-row headers, merged cells, running totals (Tally ERP 9)
- Summary rows at end of vendor group (Busy)
- ISO dates + currency symbols (Zoho)
- Fuzzy column matching for Manual Excel variant
- Returns `list[InvoiceRecord]` with `source='purchase_register'`

- [ ] **Step 1:** Create minimal fixtures for all 8 system types (synthetic data, ~10 invoices each)
- [ ] **Step 2:** Create `pr_parser.py` — `detect_source_system()` function trying each detector in order
- [ ] **Step 3:** Implement Tally ERP 9 parser — handle multi-row headers, skip running total rows
- [ ] **Step 4:** Implement Tally Prime parser — different column names from ERP 9
- [ ] **Step 5:** Implement Busy Accounting parser — skip vendor group summary rows
- [ ] **Step 6:** Implement Zoho Books parser — handle ISO date strings, strip ₹ symbols
- [ ] **Step 7:** Implement QuickBooks India + Marg ERP parsers
- [ ] **Step 8:** Implement Manual Excel fuzzy column detection (rapidfuzz match against known column name variants)
- [ ] **Step 9:** Implement CSV Generic with BOM stripping
- [ ] **Step 10:** Write tests — all 8 systems detect correctly, streaming confirmed (read_only=True), BOM stripped, PR_FORMAT_UNRECOGNISED raised on unknown format
- [ ] **Step 11:** Run tests — all 8 systems pass happy path
- [ ] **Step 12:** Commit: `feat: add PR parser (8 source systems, streaming Excel) (Phase 4)`

---

### Phase 5: Notice PDF Parser (6 Types + OCR Fallback)
**Target resets: 2**

**Files to Create:**
- `src/gst_ia_core/parsers/notice_pdf_parser.py`
- `tests/unit/parsers/test_notice_pdf_parser.py`
- `tests/fixtures/notices/asmt10_sample.pdf`
- `tests/fixtures/notices/drc01_sample.pdf`
- `tests/fixtures/notices/drc03_sample.pdf`
- `tests/fixtures/notices/drc07_sample.pdf`
- `tests/fixtures/notices/reg03_sample.pdf`
- `tests/fixtures/notices/adj01_sample.pdf`
- `tests/fixtures/notices/scanned_asmt10.pdf` (for OCR path)

**Key constraints from PRD:**
- 6 notice types with specific reference number regex patterns (see PRD Section 5.4)
- OCR fallback: pdfplumber first, then pytesseract + opencv-python if pdfplumber yields <50 chars
- `was_ocr_processed: bool` and `ocr_confidence: Optional[float]` on NoticeRecord
- Required response sections per notice type
- `NOTICE_PDF_UNREADABLE`, `NOTICE_TYPE_UNRECOGNISED`, `NOTICE_OCR_FAILED`, `NOTICE_FIELDS_INCOMPLETE` error codes

- [ ] **Step 1:** Create synthetic PDF fixtures using reportlab (or create text-based PDFs) for all 6 types
- [ ] **Step 2:** Create `notice_pdf_parser.py` — `extract_text_from_pdf()` using pdfplumber with OCR fallback
- [ ] **Step 3:** Implement notice type classifier using regex patterns from PRD Section 5.4
- [ ] **Step 4:** Implement type-specific field extractors for ASMT-10 and DRC-01
- [ ] **Step 5:** Implement extractors for DRC-03, DRC-07, REG-03, ADJ-01
- [ ] **Step 6:** Implement completeness checker — raises NOTICE_FIELDS_INCOMPLETE if required fields missing
- [ ] **Step 7:** Write tests — all 6 types parse, scanned PDF triggers OCR, was_ocr_processed=True on OCR path
- [ ] **Step 8:** Run tests — all pass
- [ ] **Step 9:** Commit: `feat: add notice PDF parser (6 types, OCR fallback) (Phase 5)`

---

### Phase 6: GSTR-1 and GSTR-3B Parsers
**Target resets: 0.5** *(combine with Phase 7 start)*

**Files to Create:**
- `src/gst_ia_core/parsers/gstr1_parser.py`
- `src/gst_ia_core/parsers/gstr3b_parser.py`
- `tests/unit/parsers/test_gstr1_parser.py`
- `tests/unit/parsers/test_gstr3b_parser.py`
- `tests/fixtures/gstr1/sample.json`
- `tests/fixtures/gstr3b/sample.json`

**Key constraints:**
- GSTR-1: Used for FILING_CONSISTENCY_CHECK task — extract outward supply totals
- GSTR-3B: Extract ITC claimed, tax paid, reverse charge details
- Both return structured typed objects (not raw dicts)

- [ ] **Step 1:** Create fixture JSON files for GSTR-1 and GSTR-3B (official schema structure)
- [ ] **Step 2:** Create `gstr1_parser.py` — extract B2B, B2BA, CDNR, CDNA totals into `FilingConsistencyResult` input format
- [ ] **Step 3:** Create `gstr3b_parser.py` — extract ITC fields, reverse charge details
- [ ] **Step 4:** Write tests — all supply types parsed, cross-validation fields captured
- [ ] **Step 5:** Run tests — all pass
- [ ] **Step 6:** Commit: `feat: add GSTR-1 and GSTR-3B parsers (Phase 6)`

---

### Phase 7: Matching Engine (3-Pass, 13 Statuses)
**Target resets: 2**

**Files to Create:**
- `src/gst_ia_core/matching/engine.py`
- `src/gst_ia_core/matching/fuzzy_matcher.py`
- `src/gst_ia_core/matching/vendor_scorer.py`
- `src/gst_ia_core/matching/rcm_calculator.py`
- `tests/unit/matching/test_engine.py` (14 scenario tests)

**Key constraints from PRD:**
- Pass 1 — Exact: GSTIN_norm + InvNo_norm + Date all exact → MATCHED → itc_safe_inr
- Pass 2 — Fuzzy invoice: GSTIN exact + date exact + InvNo similarity ≥90% → FUZZY_MATCH → itc_safe_inr
- Pass 3 — Amount recon: GSTIN exact + amount within ₹1 + InvNo ≥85% + date within 45 days → PROBABLE_MATCH → itc_pending_confirmation_inr ONLY, `requires_human_confirmation=True`
- Generator matching: yield MatchResult one at a time, never hold PR + 2B simultaneously after pass
- Three separate Decimal totals: `itc_safe`, `itc_at_risk`, `itc_pending_confirmation`
- RCM invoices (is_reverse_charge=True) → route to `rcm_liability_inr`
- All arithmetic: Decimal, never float
- Performance target: <15s for 10,000 invoices

- [ ] **Step 1:** Write all 14 scenario tests FIRST (TDD) — see PRD Section 24.1 for exact cases
- [ ] **Step 2:** Run tests — all fail (functions not yet implemented)
- [ ] **Step 3:** Implement `fuzzy_matcher.py` — `fuzzy_invoice_similarity()` using rapidfuzz, thresholds from config
- [ ] **Step 4:** Implement Pass 1 exact matching in `engine.py`
- [ ] **Step 5:** Implement Pass 2 fuzzy matching
- [ ] **Step 6:** Implement Pass 3 amount reconciliation with 45-day window
- [ ] **Step 7:** Implement all remaining MatchStatus variants: IN_PR_NOT_2B, IN_2B_NOT_PR, AMOUNT_MISMATCH, DATE_MISMATCH, GSTIN_INVALID, DUPLICATE_IN_PR, REVERSE_CHARGE, ITC_BLOCKED, PARTIAL_ITC, DIFF_PERCENT
- [ ] **Step 8:** Implement `vendor_scorer.py` — aggregate match_rate_pct per vendor, flag HIGH/MEDIUM/LOW
- [ ] **Step 9:** Implement `rcm_calculator.py` — extract is_reverse_charge=True invoices, sum rcm_liability_inr
- [ ] **Step 10:** Run 14 scenario tests — all pass
- [ ] **Step 11:** Verify no float arithmetic anywhere (grep for `float(` in engine code)
- [ ] **Step 12:** Commit: `feat: add matching engine (3-pass, 13 statuses, zero float) (Phase 7)`

---

### Phase 8: Security + Upload Validation
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_core/validation/input_validator.py`
- `src/gst_ia_core/validation/file_type_sniffer.py`
- `src/gst_ia_core/validation/upload_security.py`
- `tests/unit/test_input_validator.py` (13 sub-reason tests)

**Key constraints from PRD:**
- Pure Python, <200ms, ZERO LLM
- File existence, size (<50MB), type (magic bytes check), period cross-validation, GSTIN consistency, max_invoices estimate
- Upload security: MaxFileSizeCheck, MagicBytesCheck, EncryptionCheck, XMLBombCheck, JSONDepthCheck(max=10)
- All 13 unsupported sub-reasons must be triggerable by tests
- Returns `ValidationResult` with specific error code on any failure

- [ ] **Step 1:** Write tests for all 13 sub-reasons first (TDD)
- [ ] **Step 2:** Implement `file_type_sniffer.py` — magic bytes check for xlsx, xls, csv, json, pdf
- [ ] **Step 3:** Implement `upload_security.py` — all 5 checks
- [ ] **Step 4:** Implement `input_validator.py` — orchestrates all checks, returns `ValidationResult`
- [ ] **Step 5:** Run all 13 sub-reason tests — all pass
- [ ] **Step 6:** Verify <200ms with `time.perf_counter()` assertion in test
- [ ] **Step 7:** Commit: `feat: add InputValidator (13 sub-reasons, <200ms, zero LLM) (Phase 8)`

---

### Phase 9: LLM Router (Redis-Backed, 4 Tiers)
**Target resets: 0.5** *(combine with Phase 10 start)*

**Files to Create:**
- `src/gst_ia_core/llm_router.py`
- `tests/unit/test_llm_router.py`

**Key constraints from PRD:**
- Priority: gemini-2.5-pro → gemini-2.5-flash → gemini-2.5-flash-lite → qwen2.5-coder:7b (Ollama)
- Cooldown stored in Redis: `llm_cooldown:{model}` key
- Cooldown shared across all 16 workers (Redis, not in-process)
- LLM called in EXACTLY 2 places: Drafter + Analyst
- `ALL_LLMS_EXHAUSTED` error when all tiers cooldown simultaneously

- [ ] **Step 1:** Implement `llm_router.py` — `invoke()` method tries each tier, checks Redis cooldown, falls back
- [ ] **Step 2:** Implement `set_cooldown()` and `is_cooling_down()` using Redis TTL
- [ ] **Step 3:** Write tests — cooldown blocks tier, fallback activates, all tiers exhausted raises ALL_LLMS_EXHAUSTED
- [ ] **Step 4:** Run tests — all pass
- [ ] **Step 5:** Commit: `feat: add LLM router (4 tiers, Redis cooldown) (Phase 9)`

---

### Phase 10: All 9 Agents + Prompts + Vector Store
**Target resets: 4** *(most complex agent phase)*

**Files to Create:**
- `src/gst_ia_core/agents/input_validator_node.py`
- `src/gst_ia_core/agents/planner.py`
- `src/gst_ia_core/agents/extractor.py`
- `src/gst_ia_core/agents/reconciler.py`
- `src/gst_ia_core/agents/drafter.py`
- `src/gst_ia_core/agents/analyst.py`
- `src/gst_ia_core/agents/result_builder.py`
- `src/gst_ia_core/agents/graceful_failure.py`
- `src/gst_ia_core/state.py` (LangGraph state)
- `src/gst_ia_core/prompts/drafter_prompts.py` (6 notice type prompts)
- `src/gst_ia_core/prompts/analyst_prompts.py` (9 task type prompts × 3 variants)
- `src/gst_ia_api/vector_store.py`
- `tests/integration/test_all_9_task_paths.py`
- `tests/integration/test_all_6_notice_types.py`

**Key constraints from PRD:**
- Extractor: parallel parse via `ThreadPoolExecutor`, raw rows → Redis after parse
- Drafter: LLM + notice-type-specific prompt + 3 similar past notices from pgvector + retries up to 2 + store embedding after draft
- Analyst: receives pre-computed Decimal totals as formatted strings — CANNOT generate or alter INR figures
- Three-layer output verification pipeline: Layer 1 (structural, pure Python) → Layer 2 (data consistency, pure Python) → Layer 3 (independent LLM reviewer, different model)
- Confidence score: computed deterministically from 5 factors, never LLM-set
- `MANDATORY_DISCLAIMER` injected by BuildResult (never by LLM)
- 9 analyst prompt templates × 3 variants each (rotation prevents pattern convergence)

- [ ] **Step 1:** Create `state.py` — LangGraph GraphState TypedDict with all pipeline fields
- [ ] **Step 2:** Create `agents/input_validator_node.py` — wraps `InputValidator`, returns refusal on failure
- [ ] **Step 3:** Create `agents/planner.py` — maps task type to which parsers to run
- [ ] **Step 4:** Create `agents/extractor.py` — ThreadPoolExecutor parallel parse, raw rows → Redis
- [ ] **Step 5:** Create `agents/reconciler.py` — calls matching engine, assembles three Decimal totals
- [ ] **Step 6:** Create `prompts/analyst_prompts.py` — 9 task type prompts × 3 variants (Decimal totals injected as strings)
- [ ] **Step 7:** Create `agents/analyst.py` — selects random prompt variant, calls LLM, runs 3-layer verification
- [ ] **Step 8:** Create `agents/graceful_failure.py` and `agents/result_builder.py` — injects MANDATORY_DISCLAIMER
- [ ] **Step 9:** Implement Layer 1 structural validator (pure Python, <100ms)
- [ ] **Step 10:** Implement Layer 2 data consistency checker (5 checks, pure arithmetic)
- [ ] **Step 11:** Implement Layer 3 independent LLM reviewer (different model, temperature=0.7)
- [ ] **Step 12:** Implement confidence scorer (5 deterministic factors)
- [ ] **Step 13:** Create `vector_store.py` — pgvector upsert after draft, retrieval by cosine similarity
- [ ] **Step 14:** Create `prompts/drafter_prompts.py` — 6 notice type prompts with few-shot examples from vector store
- [ ] **Step 15:** Create `agents/drafter.py` — retrieves similar notices, calls LLM, validates sections, stores embedding
- [ ] **Step 16:** Write integration tests for all 9 task paths (mock LLM responses)
- [ ] **Step 17:** Run integration tests — all 9 task paths return typed result (never dict)
- [ ] **Step 18:** Commit: `feat: add all 9 agents, 3-layer verification, confidence scoring (Phase 10)`

---

### Phase 11: LangGraph Graph Wiring
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_core/graph.py`
- `src/gst_ia_core/runner.py`
- `tests/integration/test_graph.py`

**Key constraints from PRD:**
- Graph compiled ONCE at import (not per request)
- Pipeline: START → InputValidator → Planner → Extractor → Reconciler|Drafter → Analyst → BuildResult → END
- Conditional edges: validation fails → BuildResult(refusal); critical parser fails → GracefulFailure → END
- `runner.py` exports `run_analysis(request: AnalysisRequest) -> AnalysisResult`

- [ ] **Step 1:** Create `graph.py` — add all nodes, add all conditional edges, compile graph
- [ ] **Step 2:** Create `runner.py` — `run_analysis()` function, graph invoked here
- [ ] **Step 3:** Write end-to-end test with real fixture files (no LLM mock) for GSTR2B_RECONCILE
- [ ] **Step 4:** Run tests — graph compiles, all paths reachable
- [ ] **Step 5:** Commit: `feat: wire LangGraph pipeline, all conditional edges (Phase 11)`

---

### Phase 12: Idempotency
**Target resets: 0.5** *(combine with Phase 13)*

**Files to Create:**
- `src/gst_ia_api/idempotency.py`
- `tests/unit/test_idempotency.py` (3 scenario tests)

**Key constraints from PRD:**
- Key = SHA-256 of `{tenant_id}:{client_id}:{period}:{gstr2b_hash}:{pr_hash}`
- 24-hour window — after 24h, same files create new job
- Second submission returns existing `job_id`, `deduplicated=True`
- `job.queued` audit event includes `deduplicated: bool` field

- [ ] **Step 1:** Implement `generate_idempotency_key()` + `check_idempotency()` in `idempotency.py`
- [ ] **Step 2:** Write 3 scenario tests: same files → same job; second submission → deduplicated=True; after 24h → new job
- [ ] **Step 3:** Run tests — all 3 pass
- [ ] **Step 4:** Commit: `feat: add idempotent job processing (Phase 12)`

---

### Phase 13: Webhooks
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_api/webhook_delivery.py`
- `src/gst_ia_api/routers/webhooks.py`
- `tests/unit/test_webhook.py`
- `tests/integration/test_webhook_delivery.py`

**Key constraints from PRD:**
- HMAC-SHA256 signing: `sha256=` prefix, JSON body with `sort_keys=True, separators=(',',':')`
- Retry: 3 attempts, exponential backoff (30s, 120s, 300s) via Celery retry
- 5 event types: job.completed, job.failed, high_risk_detected, notice.deadline, vendor.risk_change
- `event_id` is stable UUID (idempotency for receiver)
- Auto-alert: fires `HIGH_RISK_DETECTED` when `itc_at_risk_inr > tenant.alert_threshold_inr` (default ₹50,000)
- `WEBHOOK_DELIVERY_FAILED` logged after all retries exhausted

- [ ] **Step 1:** Implement `sign_webhook()` and `fire_webhook()` in `webhook_delivery.py`
- [ ] **Step 2:** Implement `POST /webhooks` registration endpoint in `routers/webhooks.py`
- [ ] **Step 3:** Write unit tests: HMAC signature verifiable by receiver, retry on 4xx/5xx, all retries exhausted → WEBHOOK_DELIVERY_FAILED
- [ ] **Step 4:** Write integration test: job completion fires webhook to registered URL (mock HTTP server)
- [ ] **Step 5:** Run all tests — pass
- [ ] **Step 6:** Commit: `feat: add event-driven webhooks (HMAC-signed, retry) (Phase 13)`

---

### Phase 14: Audit Log
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_api/audit_logger.py`
- `src/gst_ia_api/routers/audit.py`
- `infra/postgres/init.sql` (audit_events table + rules + partitions)
- `tests/unit/test_audit_log.py`
- `tests/integration/test_audit_log.py`

**Key constraints from PRD:**
- Append-only: `CREATE RULE no_update_audit` and `CREATE RULE no_delete_audit`
- Monthly partitions: `PARTITION BY RANGE (created_at)`
- 15 event types must all be covered by tests
- Audit export: `GET /audit/export?client_id={id}&from=...&to=...` → NDJSON stream
- 3-year retention (regulatory requirement)
- Tenant-scoped: CA can only export their own clients' events

- [ ] **Step 1:** Create `infra/postgres/init.sql` with audit_events table, no-update/no-delete rules, monthly partitions
- [ ] **Step 2:** Implement `audit_logger.py` — `log_event()` function, all 15 event types as constants
- [ ] **Step 3:** Implement `GET /audit/export` in `routers/audit.py` — NDJSON streaming response
- [ ] **Step 4:** Write immutability tests: UPDATE and DELETE on audit_events produce no effect
- [ ] **Step 5:** Write coverage tests: all 15 event types triggered and logged
- [ ] **Step 6:** Run all tests — pass
- [ ] **Step 7:** Commit: `feat: add append-only audit log (15 event types, immutable) (Phase 14)`

---

### Phase 15: CDC Trigger + pgvector Notice Embeddings
**Target resets: 1**

**Files to Create:**
- `infra/pgvector/setup.sql` (vector extension + ivfflat index + CDC trigger function)
- SQL already partially in `infra/postgres/init.sql` — add vendor_risk_cdc trigger
- `tests/unit/test_cdc_trigger.py`
- `tests/integration/test_vector_retrieval.py`

**Key constraints from PRD:**
- CDC trigger fires on every INSERT to `vendor_history`
- `vendor_risk_scores` UPSERT within 100ms
- Risk tier change fires `vendor.risk_change` webhook
- pgvector: `vector(768)` (Gemini text-embedding-004), ivfflat index with `lists=100`
- `outcome='accepted'` filter on retrieval
- Cosine similarity > 0.8 required (DoD requirement)

- [ ] **Step 1:** Create CDC trigger function + trigger in SQL (see PRD Section 10.1 for exact SQL)
- [ ] **Step 2:** Create pgvector setup SQL (extension, notice_embeddings table, ivfflat index)
- [ ] **Step 3:** Write CDC test: insert to vendor_history → vendor_risk_scores updated within 100ms
- [ ] **Step 4:** Write CDC test: tier change LOW→HIGH → webhook event fired
- [ ] **Step 5:** Write vector retrieval integration test: embed notice, store, retrieve similar
- [ ] **Step 6:** Run tests — all pass
- [ ] **Step 7:** Commit: `feat: add CDC vendor risk scoring and pgvector notice embeddings (Phase 15)`

---

### Phase 16: Feature Flags + 5 MCP Integrations
**Target resets: 2**

**Files to Create:**
- `src/gst_ia_api/feature_flags.py`
- `src/gst_ia_api/mcp/excel_mcp.py`
- `src/gst_ia_api/mcp/gmail_mcp.py`
- `src/gst_ia_api/mcp/whatsapp_mcp.py`
- `src/gst_ia_api/mcp/slack_mcp.py`
- `src/gst_ia_api/mcp/tally_mcp.py`
- `tests/unit/test_feature_flags.py`
- `tests/unit/test_mcp_integrations.py`

**Key constraints from PRD:**
- Feature flags in Redis: `feature_flag:{flag_name}` hash
- Consistent bucket: `int(sha256(f'{flag}:{tenant_id}'.encode()).hexdigest(), 16) % 100`
- 7 flags in registry (see PRD Section 12.2)
- 0% flag NEVER enabled; 100% flag ALWAYS enabled
- MCPs invoked by API layer after job completion, not by core library
- Excel MCP: 4-sheet workbook (Summary, Match Results with conditional formatting, Vendor Risk, Action Items)
- Gmail MCP: one draft per IN_PR_NOT_2B vendor
- WhatsApp MCP: vendor chase in Hindi
- Slack MCP: posts to #gst-alerts channel
- Tally MCP: local XML API on port 9000

- [ ] **Step 1:** Implement `feature_flags.py` — `feature_enabled(flag, tenant_id)` with Redis bucket logic
- [ ] **Step 2:** Write feature flag tests: consistent bucket assignment across 1000 calls, 0% never enabled, 100% always enabled, specific tenant in enabled_tenants always gets feature
- [ ] **Step 3:** Implement `excel_mcp.py` — 4-sheet workbook with openpyxl conditional formatting
- [ ] **Step 4:** Implement `gmail_mcp.py` — draft email per IN_PR_NOT_2B vendor
- [ ] **Step 5:** Implement `whatsapp_mcp.py` and `slack_mcp.py`
- [ ] **Step 6:** Implement `tally_mcp.py` — XML request to port 9000, parse response
- [ ] **Step 7:** Write MCP tests with mocked external services
- [ ] **Step 8:** Run all tests — pass
- [ ] **Step 9:** Commit: `feat: add feature flags (Redis bucket) + 5 MCP integrations (Phase 16)`

---

### Phase 17: Background Intelligence Jobs
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_worker/background_jobs.py`
- `src/gst_ia_worker/celery_app.py` (includes Celery Beat schedule)
- `tests/unit/test_background_jobs.py`

**Key constraints from PRD:**
- 4 jobs: `pre_reconciliation_alert` (12th @ 8am), `itc_trend_report` (1st @ 9am), `notice_deadline_check` (daily @ 8am), `cleanup_expired_jobs` (nightly @ 2am)
- Pre-recon alert fires `HIGH_RISK_DETECTED` webhook for HIGH-risk vendors
- Notice deadline: URGENT if ≤3 days, WARNING if ≤7 days
- Cleanup: deletes S3 files + DB records for expired jobs but NEVER deletes audit_events

- [ ] **Step 1:** Create `celery_app.py` with `CELERYBEAT_SCHEDULE` config
- [ ] **Step 2:** Implement all 4 background tasks in `background_jobs.py`
- [ ] **Step 3:** Write tests: each task produces correct output with test data, cleanup skips audit_events
- [ ] **Step 4:** Run tests — all 4 jobs pass
- [ ] **Step 5:** Commit: `feat: add 4 Celery Beat background intelligence jobs (Phase 17)`

---

### Phase 18: FastAPI + Celery Worker + DB + Docker Compose
**Target resets: 3**

**Files to Create:**
- `src/gst_ia_api/main.py`
- `src/gst_ia_api/auth.py` (JWT)
- `src/gst_ia_api/rate_limiter.py`
- `src/gst_ia_api/storage.py` (S3/MinIO)
- `src/gst_ia_api/encryption.py` (AES-256-GCM)
- `src/gst_ia_api/routers/jobs.py`
- `src/gst_ia_api/routers/uploads.py`
- `src/gst_ia_api/routers/tenants.py`
- `src/gst_ia_api/db/models.py` (SQLAlchemy)
- `src/gst_ia_api/db/session.py` (primary + replica routing)
- `src/gst_ia_api/db/migrations/` (Alembic)
- `src/gst_ia_worker/tasks.py` (Celery task: analyse_document)
- `docker-compose.yml` (fully functional)
- `infra/nginx/nginx.conf`

**Key constraints from PRD:**
- Primary pool: size=20, max_overflow=10; Replica pool: size=10, max_overflow=5
- Redis pool: max_connections=50
- `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`
- S3 paths: `uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}`
- Field encryption: AES-256-GCM for `result_json`, `file_references`, `drafted_response`, tenant `gstin/pan/contact_email`
- Docker Compose: API + 16 Celery workers + Celery Beat + PostgreSQL + Redis + MinIO + Nginx + pgvector

- [ ] **Step 1:** Create `db/models.py` — SQLAlchemy models for all tables
- [ ] **Step 2:** Set up Alembic migrations — initial migration creates all tables with RLS
- [ ] **Step 3:** Create `db/session.py` — primary/replica routing per `REPLICA_QUERIES` list
- [ ] **Step 4:** Create `auth.py` — JWT encode/decode, API key hashing
- [ ] **Step 5:** Create `storage.py` — S3 upload/download with tenant-isolated paths
- [ ] **Step 6:** Create `encryption.py` — AES-256-GCM field encrypt/decrypt
- [ ] **Step 7:** Create `rate_limiter.py` — per-tenant sliding window in Redis
- [ ] **Step 8:** Create `routers/jobs.py` — POST /jobs (with idempotency check), GET /jobs/{id}
- [ ] **Step 9:** Create `routers/uploads.py` — file upload with all security checks
- [ ] **Step 10:** Create `tasks.py` — `analyse_document` Celery task wrapping `run_analysis()`
- [ ] **Step 11:** Create `main.py` — FastAPI app with all routers
- [ ] **Step 12:** Build `docker-compose.yml` — all services
- [ ] **Step 13:** Test: `docker-compose up` → POST /jobs → result in <60s
- [ ] **Step 14:** Commit: `feat: add FastAPI + Celery + full Docker Compose stack (Phase 18)`

---

### Phase 19: Security Layer
**Target resets: 2**

**Files to Add/Modify:**
- Middleware for JWT enforcement on every endpoint
- Per-tenant rate limits (3 plans from PRD)
- RLS: `SET LOCAL app.tenant_id = {tenant_id}` before every DB query
- `tests/integration/test_tenant_isolation.py` (6 isolation scenarios)

**Key constraints from PRD:**
- RLS on 5 tables: analysis_jobs, vendor_history, vendor_risk_scores, notice_embeddings, audit_events
- All 6 isolation scenarios must return 403 (not 404, not 200)
- Webhook only fires to the tenant that owns the job
- Audit export only returns events for requesting tenant

- [ ] **Step 1:** Add JWT middleware — all endpoints except health check require valid JWT
- [ ] **Step 2:** Implement RLS enforcement in `session.py` — set `app.tenant_id` on every connection
- [ ] **Step 3:** Write all 6 tenant isolation tests
- [ ] **Step 4:** Run isolation tests — all 6 scenarios return 403
- [ ] **Step 5:** Run rate limiter tests — limits enforced per plan
- [ ] **Step 6:** Commit: `feat: enforce JWT, RLS, per-tenant rate limits (Phase 19)`

---

### Phase 20: Observability
**Target resets: 1**

**Files to Create:**
- `src/gst_ia_api/main.py` — add `GET /metrics` endpoint
- `infra/prometheus/alerts.yml`
- `infra/prometheus/grafana_dashboard.json`

**Key constraints from PRD:**
- All 11 Prometheus metrics defined in PRD Section 20.2 (including new webhook/CDC/vector/flag metrics)
- 8 critical alerts from PRD Section 20.3
- structlog: JSON format with `correlation_id` and `tenant_id` in every log line
- Alert fires on: major_correction rate > 5% for any task type

- [ ] **Step 1:** Add all 11 Prometheus metrics to relevant code paths
- [ ] **Step 2:** Configure structlog with JSON format and correlation_id
- [ ] **Step 3:** Create Prometheus alert rules
- [ ] **Step 4:** Create Grafana dashboard JSON
- [ ] **Step 5:** Verify all metrics exposed at /metrics
- [ ] **Step 6:** Commit: `feat: add full observability (Prometheus, structlog, Grafana) (Phase 20)`

---

### Phase 21: Hardening
**Target resets: 1**

**Files to Create:**
- `tests/load/test_100_concurrent.py` (Locust)
- `tests/fixtures/golden_outputs/` (100 golden reconciliation outputs)
- `README.md`
- `docs/public_api.md`, `docs/webhooks.md`, `docs/audit_log.md`, `docs/deployment.md`

**Key constraints from PRD:**
- Load test: 100 concurrent users, P95 < 60s, 0% error rate
- Reconciliation accuracy ≥ 99% on 100-file golden output set
- README: one-command setup (`make dev`), first job in 5 minutes

- [ ] **Step 1:** Create Locust load test script — 100 concurrent users, measure P95
- [ ] **Step 2:** Create 100 golden fixture pairs (gstr2b + pr) with known correct match results
- [ ] **Step 3:** Run accuracy test — ≥ 99% match rate on golden set
- [ ] **Step 4:** Run load test — P95 < 60s, 0% errors
- [ ] **Step 5:** Write README and docs
- [ ] **Step 6:** Final commit: `feat: hardening complete — load test passed, accuracy ≥ 99% (Phase 21)`

---

## Progress Tracking

After each session, update `PROGRESS.md` in project root with:
```
Last completed: Phase X, Step Y — [description]
Next: Phase X, Step Y+1 — [what to do]
Blockers: [any known issues]
Token reset count: N of ~30
```

---

## Total Token Reset Summary

| Category | Phases | Resets |
|----------|--------|--------|
| Models + parsers | 1–6 | ~8 |
| Matching + security + LLM | 7–9 | ~3.5 |
| Agents + graph | 10–11 | ~5 |
| New v3 components | 12–17 | ~6 |
| Infrastructure + security | 18–19 | ~5 |
| Observability + hardening | 20–21 | ~2 |
| **Total** | **1–21** | **~30** |

Realistic range: **25–35 resets** depending on debugging, test iteration, and fixture creation overhead.
