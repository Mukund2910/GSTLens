# GST-IA Core — Build Progress

## Current Status
Last completed: **Frontend UI complete — React+TS+Vite, all 11 pages, all 9 task types, mock API, Vercel-ready (2026-05-26)**
Next: **Write Dockerfile + docker-compose.prod.yml to complete deployment readiness**
Blockers: None

## Session Log
| Date | Token Reset # | Phase | Step | Notes |
|------|--------------|-------|------|-------|
| 2026-05-22 | 0 | Planning | — | Read PRD v3.0, created workflow plan |
| 2026-05-23 | 0 | Phase 1 | Complete | 29 model tests passing, all schemas correct |
| 2026-05-23 | 0 | Phase 2 | Complete | 253 tests: GSTIN validator (37 states, Mod-36 checksum), normaliser (all Indian date formats, Excel serials, BOM strip) |
| 2026-05-23 | 0 | Phase 3 | Complete | 352 tests: GSTR-2B parser (v1/v2/v3 auto-detect), all 7 supply types, all 4 ITC fields, raw_source_key |
| 2026-05-23 | 0 | Phase 4 | Complete | 445 tests: PR parser (8 systems: Tally ERP9/Prime, Busy, Zoho, QuickBooks, Marg, Manual Excel, CSV+BOM), streaming, fuzzy cols |
| 2026-05-23 | 0 | Phase 5 | Complete | 503 tests: Notice PDF parser (ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, ADJ-01), OCR fallback via pytesseract, pdfplumber |
| 2026-05-23 | 0 | Phase 6 | Complete | 568 tests: GSTR-1 parser (B2B/B2BA/CDNR/CDNA, net outward totals), GSTR-3B parser (Table 3.1 outward + Table 4 ITC + RCM) |
| 2026-05-23 | 0 | Phase 7 | Complete | 615 tests: Matching engine (3-pass, 13 statuses, zero float), fuzzy_matcher, vendor_scorer, rcm_calculator, all 14 PRD scenarios |
| 2026-05-23 | 0 | Phase 8 | Complete | 666 tests: InputValidator (13 UnsupportedReason sub-cases, <200ms, zero LLM), file_type_sniffer, upload_security (5 checks) |
| 2026-05-24 | 0 | Phase 9 | Complete | 694 tests: LLMRouter (4 tiers: Pro→Flash→Flash-Lite→Qwen), Redis cooldown shared across workers, AllLLMsExhaustedError |
| 2026-05-24 | 0 | Phase 10 | Complete | 717 tests: 9 agents (InputValidator, Planner, Extractor, Reconciler, Analyst, Drafter, GracefulFailure, ResultBuilder), 3-layer verification, confidence scoring, 9×3 analyst prompts, 6 drafter prompts, NullVectorStore/PgVectorStore |
| 2026-05-24 | 0 | Phase 11 | Complete | 733 tests: graph.py (build_graph factory, all 8 nodes, 3 conditional edges), runner.py (run_analysis, lazy-init), 16 graph integration tests (compile, validation failure short-circuit, extractor error → graceful_failure, GSTR2B reconcile end-to-end) |
| 2026-05-24 | 0 | Phase 12 | Complete | 751 tests: idempotency.py (generate_idempotency_key SHA-256, check_idempotency 24h Redis window), 18 tests (3 required scenarios: same-files, deduplication, post-expiry new job) |
| 2026-05-24 | 0 | Phase 13 | Complete | 807 tests: webhook_delivery.py (sign_webhook HMAC-SHA256, fire_webhook, verify_signature, 5 event types, auto-alert ₹50k threshold, 3-attempt backoff 30/120/300s), routers/webhooks.py (POST/GET/DELETE + tenant isolation), 56 tests (36 unit + 20 integration with live mock HTTP server) |
| 2026-05-24 | 0 | Phase 10 Addendum | Complete | 861 tests (+54): VendorCommunicator (email+WhatsApp, tone/urgency, Hindi Devanagari validation, fallback), MismatchExplainer (8-value taxonomy, batch LLM, deterministic can_auto_resolve), ITCAdvisor (IGST20/ITC50 Decimal math, hardcoded ITC_DISCLAIMER, PERMANENTLY_BLOCKED/CONTESTABLE codes), ResultBuilderNode (optional VendorCommunicator, failure-safe), state.py/graph.py wired |
| 2026-05-25 | 0 | Phase 14 | Complete | 912 tests (+51): audit_logger.py (log_event, 15 event type constants, in-memory store, tenant isolation, date range filter), routers/audit.py (GET /audit/export NDJSON streaming, X-Total-Events header), infra/postgres/init.sql (audit_events table, no_update_audit + no_delete_audit rules, monthly partitions 2024-2026, 3 indexes) |
| 2026-05-25 | 0 | Phase 15 | Complete | 964 tests (+52): infra/pgvector/setup.sql (vector ext, vendor_history, vendor_risk_scores, CDC trigger update_vendor_risk_score with HIGH/MEDIUM/LOW CASE WHEN, vendor_risk_cdc trigger, notice_embeddings vector(768) + ivfflat lists=100), cdc_vendor_risk.py (compute_risk_tier, tier_changed, should_fire_risk_change_webhook), vector_store.py updated (outcome='accepted' filter in find_similar_notices, outcome param in upsert) |
| 2026-05-25 | 0 | Phase 16 | Complete | 1035 tests (+71): feature_flags.py (7-flag registry, SHA-256 bucket assignment, Redis override/fallback, set_flag validation), mcp/excel_mcp.py (openpyxl, 4 sheets, conditional formatting PatternFill), mcp/gmail_mcp.py (Gmail REST API draft), mcp/whatsapp_mcp.py (Meta Graph API v18.0, ≤300 chars), mcp/slack_mcp.py (#gst-alerts, reconciliation alert), mcp/tally_mcp.py (TDML XML port 9000, purchase register, period→dates) |
| 2026-05-25 | 0 | Phase 17 | Complete | 1078 tests (+43): celery_app.py (CELERYBEAT_SCHEDULE: 4 tasks, crontab 12th@8am/1st@9am/daily@8am/nightly@2am), background_jobs.py (VendorRiskRow/ITCMonthlyRow/NoticeDeadlineRow/ExpiredJobRow dataclasses, run_pre_reconciliation_alert, compute_trend IMPROVING/STABLE/DETERIORATING, run_itc_trend_report, run_notice_deadline_check URGENT≤3d/WARNING≤7d, run_cleanup_expired_jobs never-deletes-audit_events) |
| 2026-05-25 | 0 | Phase 18 | Complete | 1136 tests (+58): db/models.py (6 SQLAlchemy models: Tenant/APIKey/AnalysisJob/VendorHistory/VendorRiskScore/Webhook), db/session.py (primary pool size=20/overflow=10, replica pool size=10/overflow=5, REPLICA_QUERIES frozenset), auth.py (JWT HS256, SHA-256 API key hash, verify_api_key constant-time), encryption.py (AES-256-GCM, random nonce, base64url), storage.py (S3 tenant-isolated paths, build_s3_key sha256[:16]), rate_limiter.py (3 plans: 60/300/1000 rpm, Redis sliding window), routers/jobs.py (POST/GET, idempotency), routers/uploads.py (temp-file security checks), routers/tenants.py (CRUD+API keys), tasks.py (analyse_document), main.py (FastAPI lifespan, all routers), docker-compose.yml (6 services: postgres/redis/minio/api/worker/beat/nginx), infra/nginx/nginx.conf |
| 2026-05-25 | 0 | Phase 19 | Complete | 1155 tests (+19): middleware.py (JWTAuthMiddleware, skips /health /docs /redoc /openapi.json /favicon.ico, returns 403 on missing/invalid JWT), jobs.py (GET 403 on cross-tenant access, owner_tenant from JWT overrides body), db/session.py (set_tenant_context SET LOCAL app.tenant_id, build_rls_sql), tests/integration/test_tenant_isolation.py (6 PRD 24.3 scenarios: cross-tenant job → 403, S3 key scoped, RLS SQL correct, Redis key namespaced, webhook tenant-scoped, audit export tenant-scoped, JWT enforcement: no JWT/tampered/malformed → 403, health → 200 without JWT) |
| 2026-05-25 | 0 | Phase 20 | Complete | 1182 tests (+27): metrics.py (11 Prometheus metrics: 8 Counters + 1 Histogram + 2 Gauges, llm_calls_total defined in gst_ia_core.llm_router to avoid duplicate registration), logging_config.py (structlog JSON+correlation_id+tenant_id, configure_logging/bind_request_context/clear_request_context), main.py (GET /metrics endpoint using generate_latest, configure_logging at startup, /metrics added to JWT skip-list), metrics wired into jobs.py/webhook_delivery.py/audit_logger.py/cdc_vendor_risk.py/vector_store.py/feature_flags.py/llm_router.py, infra/prometheus/alerts.yml (8 rules: queue/failure-rate/all-LLMs/webhook/CDC-lag/memory/P95/isolation), infra/grafana/dashboards/gst_ia_dashboard.json (12 panels) |
| 2026-05-25 | 0 | Phase 21 | Complete | 1190 tests (+8): tests/load/locustfile.py (GSTIAUser: submit_job×3/poll_job×1/health_check×1, JWT auto-generated, 100 users P95<60s), tests/accuracy/test_golden_accuracy.py (100 golden pairs: 60 MATCHED+20 FUZZY_MATCH+10 AMOUNT_MISMATCH+5 IN_PR_NOT_2B+5 IN_2B_NOT_PR, accuracy=100/100=100%), README.md (make dev, curl quick-start), docs/public_api.md + webhooks.md + audit_log.md + deployment.md |
| 2026-05-26 | 0 | Frontend | Complete | React+TS+Vite frontend in frontend/: 11 pages (Dashboard+9 task pages+JobHistory+Settings), 8 result components (ReconcileResult full with vendor chase/ITC blocks, VendorRiskResult+chart, NoticeResponseResult+mark-filed modal, FilingConsistencyResult, PurchaseAuditResult+fix modal, TrendResult+line chart, RCMResult, ISDResult), 8 shared components (AIWarningBanner NON-DISMISSIBLE, ConfidenceBadge+breakdown, INRAmount lakh-formatted, MatchStatusBadge×13, FileUpload drag-drop, JobStatusPoller 5-stage, DisclaimerFooter PERMANENT, ErrorMessage), Shell+Sidebar+TopBar layout, Zustand authStore+jobStore, Axios mock API with 6 JSON fixtures (realistic Indian vendors/GSTINs/INR amounts), formatINR lakh-system (no toLocaleString), 29-entry errorMessages map, Vercel-ready vite.config.ts+vercel.json |

## Phase Completion
- [x] Phase 1: Foundation — Models
- [x] Phase 2: GSTIN + Normaliser
- [x] Phase 3: GSTR-2B Parser
- [x] Phase 4: PR Parser (8 systems)
- [x] Phase 5: Notice PDF Parser (6 types)
- [x] Phase 6: GSTR-1 + GSTR-3B Parsers
- [x] Phase 7: Matching Engine
- [x] Phase 8: Security + Upload Validation
- [x] Phase 9: LLM Router
- [x] Phase 10: All 9 Agents + Prompts
- [x] Phase 11: LangGraph Graph Wiring
- [x] Phase 12: Idempotency
- [x] Phase 13: Webhooks
- [x] Phase 10 Addendum: LLM Enrichment (VendorCommunicator, MismatchExplainer, ITCAdvisor)
- [x] Phase 14: Audit Log
- [x] Phase 15: CDC + pgvector
- [x] Phase 16: Feature Flags + MCPs
- [x] Phase 17: Background Jobs
- [x] Phase 18: FastAPI + Celery + Docker
- [x] Phase 19: Security Layer
- [x] Phase 20: Observability
- [x] Phase 21: Hardening

## Session-Start Checklist (read this every new session)
1. Read this file
2. Read `docs/superpowers/plans/2026-05-22-gst-ia-core.md` — find last unchecked step
3. Read the relevant PRD section for the current phase before writing any code
4. Start from the first unchecked `- [ ]` item in the plan
