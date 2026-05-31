# GST-IA Core — GST Intelligence Agent
## Product Requirements Document · v4.0 — Architecture & Diagrams Edition

> **Industry-Grade · 100-Concurrent-User · Event-Driven · Accuracy-Verified · Deploy-Ready**
>
> v4 adds: Six-pass matching engine · Tally ERP9 no-GSTIN handling · CDNR supply-type fix · GSTR-2B itc_eligible_amount fallback · Firebase Auth + Neon + Upstash production stack · React+TypeScript+Vite frontend · CA multi-client workspace · Firestore job status

---

## Diagram Index

1. [Use Case Diagram](#diagram-1--use-case-diagram)
2. [System Architecture Diagram](#diagram-2--system-architecture-diagram)
3. [Processing Pipeline — State Machine](#diagram-3--processing-pipeline--state-machine)
4. [Six-Pass Matching Engine](#diagram-4--six-pass-matching-engine)
5. [Data Flow Diagram (DFD Level 1)](#diagram-5--data-flow-diagram-dfd-level-1)
6. [Database ER Schema](#diagram-6--database-er-schema)
7. [Webhook Event Sequence](#diagram-7--webhook-event-sequence)
8. [Security Architecture — Three-Layer Isolation](#diagram-8--security-architecture--three-layer-isolation)
9. [Deployment Diagram](#diagram-9--deployment-diagram)
10. [Background Intelligence Jobs](#diagram-10--background-intelligence-jobs)
11. [Component Diagram](#diagram-11--component-diagram)
12. [Feature Flag Rollout Strategy](#diagram-12--feature-flag-rollout-strategy)
13. [Concurrency & Scalability Model](#diagram-13--concurrency--scalability-model)
14. [Task Taxonomy & Engine Routing](#diagram-14--task-taxonomy--engine-routing)
15. [Output Verification Pipeline](#diagram-15--output-verification-pipeline)
16. [Observability Architecture](#diagram-16--observability-architecture)
17. [Implementation Timeline — 110 Days](#diagram-17--implementation-timeline--110-days)

---

## Diagram 1 — Use Case Diagram

```mermaid
graph TD
    subgraph CA_Firm["👤 CA Firm (Primary Actor)"]
        UC1[Upload GSTR-2B + Purchase Register]
        UC2[Run GSTR2B Reconciliation]
        UC3[Run Vendor Risk Scoring]
        UC4[Assess Cash Flow / ITC Risk]
        UC5[Draft Notice Response]
        UC6[Run Filing Consistency Check]
        UC7[Audit Purchase Register]
        UC8[Analyse Multi-Period Trend]
        UC9[Check RCM Liability]
        UC10[Check ISD Distribution]
        UC11[Mark notice outcome as filed/accepted]
        UC12[Download reconciliation Excel]
        UC13[Export audit trail]
    end

    subgraph Scheduler["⚙️ System Scheduler (Celery Beat — planned)"]
        SC1[Trigger pre-recon alert — 12th of month]
        SC2[Send ITC trend report — 1st of month]
        SC3[Check notice deadlines — daily 08:00]
        SC4[Nightly cleanup of expired jobs]
    end

    subgraph External["🔗 External Systems"]
        EX1[Receive webhook events]
        EX2[Tally ERP9 — export PR via local XML API]
        EX3[Gmail — vendor chase emails]
        EX4[WhatsApp Business — vendor messages]
        EX5[Slack / Teams — high-risk alerts]
        EX6[Excel MCP — download results workbook]
        EX7[E-Way Bill portal — GSTIN blocked check]
    end

    subgraph Admin["📋 Admin / Tenant"]
        AD1[Register webhook endpoint]
        AD2[Manage clients]
        AD3[Configure feature flags]
        AD4[Set ITC alert threshold]
        AD5[Manage API keys]
        AD6[Monitor system health]
    end

    subgraph System["🖥️ GST-IA System"]
        SYS[GST-IA Core Engine]
    end

    CA_Firm --> SYS
    Scheduler --> SYS
    Admin --> SYS
    SYS --> External
```

---

## Diagram 2 — System Architecture Diagram

```mermaid
graph TB
    subgraph Client["CLIENT LAYER"]
        FE["React + TypeScript + Vite\n(Vercel — global CDN)"]
        SDK["API Client / SDK"]
    end

    subgraph Edge["EDGE / GATEWAY"]
        NGINX["Nginx\nSSL termination · Rate limiting · Static assets"]
    end

    subgraph API["API LAYER — Google Cloud Run"]
        FASTAPI["FastAPI + Uvicorn"]
        AUTH["Firebase Auth Middleware"]
        BG["BackgroundTasks (Job Executor)"]
        ROUTERS["Routers: /jobs  /uploads  /webhooks  /audit  /tenants"]
    end

    subgraph Core["CORE LIBRARY — gst_ia_core (Pure Python)"]
        IV["InputValidator\n<200ms · Zero LLM"]
        PLAN["Planner\n(Task Router)"]
        EXT["Extractor\n(ThreadPool + Streaming)"]
        REC["Reconciler\n(Six-pass engine)"]
        DFT["Drafter\n(LLM #1 + pgvector)"]
        ANA["Analyst\n(LLM #2)"]
        BR["BuildResult\n(Typed union + Disclaimer)"]
    end

    subgraph Data["DATA LAYER"]
        PG_PRI["Neon PostgreSQL PRIMARY\nRLS · CDC Triggers · pgvector"]
        PG_REP["Neon PostgreSQL REPLICA\nAnalytics reads only"]
        REDIS["Upstash Redis\nJobs · LLM cooldown · Feature flags · Raw rows TTL=1h"]
        FS["Firebase Storage\nTenant-isolated file paths"]
    end

    subgraph External["EXTERNAL SERVICES"]
        GEM["Gemini 2.5 Pro → Flash → Flash-Lite"]
        OLLAMA["Ollama Qwen2.5 (last resort)"]
        FIREBASE["Firebase Auth\n(Google Identity Platform)"]
    end

    Client --> NGINX
    NGINX --> FASTAPI
    FASTAPI --> AUTH
    FASTAPI --> BG
    FASTAPI --> ROUTERS
    BG --> Core
    Core --> Data
    Core --> GEM
    GEM -->|rate limited| OLLAMA
    AUTH --> FIREBASE

    style Core fill:#fff3e0
    style Data fill:#e8f5e9
    style External fill:#e3f2fd
```

---

## Diagram 3 — Processing Pipeline — State Machine

```mermaid
stateDiagram-v2
    [*] --> InputValidator : AnalysisRequest

    InputValidator --> Planner : ValidationResult.ok
    InputValidator --> BuildResult_Refusal : ValidationResult.fail\n(13 sub-reasons · 29 error codes)

    Planner --> Extractor : task routed

    Extractor --> Reconciler : task in [RECONCILE, VENDOR_RISK,\nCASH_FLOW, FILING, PR_AUDIT,\nMULTI_PERIOD, RCM, ISD]
    Extractor --> Drafter : task == NOTICE_RESPONSE_DRAFT
    Extractor --> GracefulFailure : critical parse failure

    Reconciler --> Analyst
    Drafter --> Analyst : notice drafted\n(embedding stored in pgvector)

    Analyst --> BuildResult : LLM summary + 3-layer verification

    BuildResult --> [*] : AnalysisResult\n(typed · never dict · confidence score · disclaimer)
    BuildResult_Refusal --> [*]
    GracefulFailure --> [*]

    note right of InputValidator
        Pure Python · Zero LLM
        File existence · size · magic bytes
        Period cross-validation
        GSTIN consistency
        max_invoices estimate
    end note

    note right of Extractor
        ThreadPoolExecutor parallel parse
        Raw rows → Redis (TTL=1h)
        InvoiceRecord holds raw_source_key ref only
        Streaming Excel (openpyxl read_only=True)
    end note

    note right of Reconciler
        Six-pass matching · Pure Python
        All Decimal arithmetic (no float)
        13 MatchStatus variants
        3 ITC Decimal totals
        <15s for 10,000 invoices
    end note
```

### Three-Layer Output Verification

```mermaid
flowchart LR
    LLM["LLM Output\n(Analyst or Drafter)"]
    L1["Layer 1\nStructural Validator\nPure Python · <100ms\nSection presence\nSummary length\nINR figure check"]
    L2["Layer 2\nData Consistency Checker\nPure Python\nNarrative vs numbers\nCount consistency\nUrgency calibration"]
    L3["Layer 3\nIndependent LLM Reviewer\nDifferent model · temp=0.7\nSkeptical prompt\nCan override confidence"]
    CS["Confidence Scorer\n5 deterministic factors\nLLM never self-reports"]
    OUT["Output\n+ confidence_level\n+ disclaimer\n+ reviewer_notes\n+ requires_ca_review"]

    LLM --> L1
    L1 -->|pass| L2
    L1 -->|fail → repair prompt| L1
    L1 -->|2nd fail| CS
    L2 --> L3
    L3 --> CS
    CS --> OUT
```

---

## Diagram 4 — Six-Pass Matching Engine

```mermaid
flowchart TD
    START(["PR Invoice Row"])

    NOGSTIN{"GSTIN length < 10?\n(Tally ERP9 no-GSTIN set)"}

    P1{"Pass 1 — Exact Match\nGSTIN_norm + InvNo_norm\n+ Date all identical"}
    P1B{"Pass 1b — Date Rescue\nGSTIN exact + InvNo exact\nDate differs (any delta)"}
    P2{"Pass 2 — Fuzzy InvNo\nGSTIN exact\n+ date ±45 days\n+ InvNo ≥90% (rapidfuzz)\n+ amount ±2%"}
    P3{"Pass 3 — Name Tiered\nGSTIN exact\ncombined_score = inv×0.6 + name×0.4"}
    P3A{"inv_score ≥95%\n+ amount ≤₹1"}
    P3B{"inv_score ≥80%\n+ amount ±2%"}
    P4{"Pass 4 — Amount Fallback\nGSTIN exact\n+ amount ±₹1\n+ InvNo ≥85%"}
    P4B{"Pass 4b — No-GSTIN\nName similarity ≥75%\n(token_set_ratio)\n+ amount EXACT"}

    M["✅ MATCHED\nitc_confirmed → itc_safe_inr"]
    FM["🟡 FUZZY_MATCH\nitc_confirmed + parsing_warning"]
    PM["🟠 PROBABLE_MATCH\nitc_pending_confirmation_inr\nrequires_human_confirmation=True"]
    DM["🟠 DATE_MISMATCH\nitc_at_risk"]
    NP["🔴 IN_PR_NOT_2B\nitc_at_risk"]

    START --> NOGSTIN
    NOGSTIN -->|No| P1
    NOGSTIN -->|Yes| P4B

    P1 -->|match| M
    P1 -->|no match| P1B
    P1B -->|date differs| DM
    P1B -->|no match| P2
    P2 -->|match| FM
    P2 -->|no match| P3
    P3 --> P3A
    P3A -->|yes| M
    P3A -->|no| P3B
    P3B -->|yes| FM
    P3B -->|no| PM
    P3 -->|no candidate| P4
    P4 -->|match| PM
    P4 -->|no match| NP
    P4B -->|match| PM
    P4B -->|no match| NP
```

### All 13 MatchStatus Variants

| Status | ITC Routing | Human Review? |
|---|---|---|
| `MATCHED` | itc_safe_inr | No |
| `FUZZY_MATCH` | itc_safe_inr + warning | No |
| `PROBABLE_MATCH` | itc_pending_confirmation_inr | **Yes** |
| `AMOUNT_MISMATCH` | itc_at_risk | No |
| `DATE_MISMATCH` | itc_at_risk | No |
| `IN_PR_NOT_2B` | itc_at_risk | No |
| `IN_2B_NOT_PR` | itc_at_risk | No |
| `GSTIN_INVALID` | itc_at_risk | No |
| `DUPLICATE_IN_PR` | itc_at_risk | No |
| `REVERSE_CHARGE` | rcm_liability_inr | No |
| `ITC_BLOCKED` | itc_at_risk | No |
| `PARTIAL_ITC` | partial itc_safe_inr | No |
| `DIFF_PERCENT` | reduced itc_safe_inr | No |

---

## Diagram 5 — Data Flow Diagram (DFD Level 1)

```mermaid
flowchart TD
    CA(["👤 CA Firm"])

    subgraph Upload["File Ingestion"]
        SEC["Upload Security\n5-check chain:\nmagic bytes · size\nencryption · XML bomb\nJSON depth"]
        STORE_F["Firebase Storage\n/uploads/{tenant}/{client}/{job}/{sha256[:16]}"]
    end

    subgraph Parse["Parallel Parse — ThreadPoolExecutor"]
        G2B["GSTR-2B Parser\nv1/v2/v3 schema detection\n7 supply types\n4 ITC fields"]
        PRP["PR Parser\n8 source systems\nStreaming (openpyxl read_only)\nBOM stripping"]
        NP["Notice PDF Parser\n6 notice types\npdfplumber + pytesseract OCR"]
    end

    REDIS["Upstash Redis\nraw:{tenant}:{job}:{rec_id}\nzlib compressed\nTTL = 3600s"]

    subgraph Match["Matching Engine — Pure Python · All Decimal"]
        ENGINE["Six-Pass Engine\n→ MatchResult list\n→ itc_safe_inr\n→ itc_at_risk_inr\n→ itc_pending_confirmation_inr\n→ rcm_liability_inr"]
    end

    subgraph LLM["LLM Layer"]
        ANA_LLM["Analyst\nPre-computed Decimals injected as strings\nLLM cannot generate amounts\n9 prompt templates\ntemp=0.1"]
        DFT_LLM["Drafter\nNotice-type-specific prompt\nFew-shot from pgvector\nSection completeness validated\ntemp=0.1"]
    end

    subgraph Verify["3-Layer Verification"]
        V1["Structural Validator"]
        V2["Data Consistency"]
        V3["Independent Reviewer\ntemp=0.7"]
    end

    subgraph Persist["Persistence"]
        PG["Neon PostgreSQL\nanalysis_jobs\nvendor_history"]
        VEC["pgvector\nnotice_embeddings\nvector(768)"]
        AUD["audit_events\n(append-only)"]
    end

    subgraph Deliver["Delivery"]
        WH["Webhook\nHMAC-SHA256 signed\n3 retries: 30s·120s·300s"]
        CDC["CDC Trigger\nvendor_risk_scores UPSERT\nrisk tier re-computed"]
    end

    CA -->|GSTR-2B + PR or Notice PDF| SEC
    SEC --> STORE_F
    STORE_F --> G2B & PRP & NP
    G2B & PRP --> REDIS
    REDIS --> ENGINE
    NP --> DFT_LLM
    ENGINE --> ANA_LLM
    ENGINE --> PG
    ANA_LLM & DFT_LLM --> Verify
    DFT_LLM --> VEC
    Verify --> AUD
    Verify --> CDC
    Verify --> WH
    CDC --> PG
    WH -->|POST| CA
```

---

## Diagram 6 — Database ER Schema

```mermaid
erDiagram
    tenants {
        UUID id PK
        TEXT gstin "AES-256-GCM encrypted"
        TEXT plan "starter/professional/enterprise"
        NUMERIC alert_threshold_inr "default 50000"
        TIMESTAMPTZ created_at
    }

    api_keys {
        UUID id PK
        UUID tenant_id FK
        TEXT key_hash "plaintext never stored"
        TEXT key_prefix "shown to tenant"
        BOOLEAN is_active
    }

    analysis_jobs {
        UUID id PK
        UUID tenant_id FK "RLS policy"
        UUID client_id FK
        TEXT task "9 task types"
        TEXT idempotency_key "SHA-256, unique 24h window"
        TEXT status "queued/running/complete/failed"
        JSONB result_json "AES-256-GCM encrypted"
        TIMESTAMPTZ expires_at "TTL for nightly cleanup"
    }

    webhooks {
        UUID id PK
        UUID tenant_id FK "CASCADE delete"
        TEXT url "CA firm endpoint"
        TEXT secret_hash "HMAC-SHA256 signing key"
        TEXT[] events "5 event types"
        BOOLEAN is_active
    }

    vendor_history {
        UUID id PK
        UUID tenant_id FK "RLS"
        UUID client_id FK
        TEXT vendor_gstin
        TEXT period "MMYYYY"
        NUMERIC match_rate_pct
        NUMERIC itc_at_risk_inr
        BOOLEAN filed_on_time "CDC trigger source"
        TIMESTAMPTZ created_at
    }

    vendor_risk_scores {
        UUID tenant_id PK "composite PK"
        UUID client_id PK
        TEXT vendor_gstin PK
        TEXT risk_tier "HIGH / MEDIUM / LOW"
        NUMERIC match_rate_pct "rolling 6-month avg"
        INTEGER months_analysed
        NUMERIC total_itc_at_risk_inr
        TIMESTAMPTZ last_updated "set by CDC trigger"
    }

    audit_events {
        UUID id PK
        UUID tenant_id FK "RLS + partitioned monthly"
        UUID client_id
        UUID actor_id "user who triggered"
        TEXT event_type "15 event types"
        JSONB event_data "full snapshot — immutable"
        INET ip_address
        TIMESTAMPTZ created_at "APPEND-ONLY — no UPDATE/DELETE"
    }

    notice_embeddings {
        UUID id PK
        UUID tenant_id FK "RLS"
        UUID job_id FK
        TEXT notice_type "6 notice types"
        TEXT discrepancy_text
        TEXT issuing_zone
        vector embedding "768-dim Gemini text-embedding-004"
        TEXT drafted_response "AES-256-GCM encrypted"
        TEXT outcome "accepted/rejected/pending"
        TIMESTAMPTZ created_at
    }

    output_feedback {
        UUID id PK
        UUID tenant_id FK
        UUID job_id FK
        TEXT task_type
        TEXT feedback "accepted/minor_correction/major_correction"
        TEXT correction_notes
        TEXT confidence_was "LOW/MEDIUM/HIGH"
        TIMESTAMPTZ created_at
    }

    tenants ||--o{ api_keys : "has"
    tenants ||--o{ analysis_jobs : "owns"
    tenants ||--o{ webhooks : "registers"
    tenants ||--o{ vendor_history : "accumulates"
    tenants ||--o{ audit_events : "generates"
    tenants ||--o{ notice_embeddings : "stores"
    analysis_jobs ||--o{ notice_embeddings : "produces"
    analysis_jobs ||--o{ output_feedback : "receives"
    vendor_history ||--|| vendor_risk_scores : "CDC trigger updates"
```

---

## Diagram 7 — Webhook Event Sequence

```mermaid
sequenceDiagram
    participant CA as 👤 CA Firm
    participant API as FastAPI (Cloud Run)
    participant BG as BackgroundTask
    participant CORE as gst_ia_core
    participant DB as Neon PostgreSQL
    participant REDIS as Upstash Redis
    participant WH as Webhook Delivery

    CA->>API: POST /jobs {gstr2b, pr, client_id, period}
    API->>REDIS: check idempotency_key (24h window)
    alt duplicate submission
        REDIS-->>API: existing job found
        API-->>CA: 200 {job_id, status, deduplicated: true}
    else new job
        API->>DB: INSERT analysis_jobs (status=queued)
        DB-->>API: job_id
        API-->>CA: 202 {job_id, status: queued}
        API->>BG: add_task(analyse_document, job_id)
    end

    BG->>CORE: run_analysis(request)
    CORE->>CORE: InputValidator (<200ms, no LLM)
    CORE->>CORE: Extractor (parallel parse → Redis raw rows)
    CORE->>CORE: Six-pass Reconciler (pure Python Decimal)
    CORE->>CORE: Analyst LLM (temp=0.1) + 3-layer verification
    CORE-->>BG: AnalysisResult (typed, confidence score, disclaimer)

    BG->>DB: UPDATE job status=complete, result_json=encrypted
    BG->>DB: INSERT vendor_history rows
    Note over DB: CDC trigger fires → vendor_risk_scores UPSERT
    BG->>DB: INSERT audit_event (job.completed)

    BG->>WH: fire_webhook(job.completed, payload)
    WH->>CA: POST {event_id, event_type, payload, signature: sha256=HMAC}

    alt 2xx response
        CA-->>WH: 200 OK
        WH->>DB: INSERT audit_event (webhook.delivered)
    else 4xx/5xx
        WH->>WH: retry 30s → 120s → 300s
        WH->>DB: INSERT audit_event (webhook.failed)
    end

    opt ITC at risk > tenant threshold (default ₹50,000)
        BG->>WH: fire_webhook(high_risk_detected)
        WH->>CA: POST {event_type: high_risk_detected, top_risk_vendors}
    end

    CA->>API: GET /jobs/{job_id}/result
    API-->>CA: AnalysisResult (full typed response)
```

---

## Diagram 8 — Security Architecture — Three-Layer Isolation

```mermaid
graph TB
    subgraph L1["Layer 1 — PostgreSQL Row-Level Security"]
        RLS["POLICY: tenant_id = current_setting('app.tenant_id')::uuid\n\nApplied to:\n• analysis_jobs\n• vendor_history\n• vendor_risk_scores\n• notice_embeddings\n• audit_events\n\nDB-level enforcement — no application bypass possible"]
    end

    subgraph L2["Layer 2 — Firebase Storage Path Isolation"]
        PATH["Path structure:\nuploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}\n\nFilenames hashed — no path traversal risk\nCross-tenant file access: impossible by construction\nNo presigned URL generation for other tenants' paths"]
    end

    subgraph L3["Layer 3 — Redis Key Namespacing"]
        KEYS["Key structure:\nraw:{tenant_id}:{job_id}:{rec_id}  TTL=3600\njob:{tenant_id}:{job_id}:status   TTL=86400\nratelimit:{tenant_id}:{window}    TTL=60\n\nGlobal (no tenant prefix — intentional):\nllm_cooldown:{model}\nfeature_flag:{flag_name}"]
    end

    subgraph Controls["Additional Security Controls"]
        C1["Firebase JWT verification\nEvery request · firebase-admin SDK · RS256"]
        C2["Per-tenant rate limiting\n100 req/min (starter) → 1000 req/min (enterprise)"]
        C3["File upload security chain\nMaxFileSizeCheck(50MB) · MagicBytesCheck\nEncryptionCheck · XMLBombCheck · JSONDepthCheck(max=10)"]
        C4["AES-256-GCM field encryption\nresult_json · drafted_response · gstin · pan · contact_email"]
        C5["Webhook HMAC-SHA256\nEvery payload signed · unsigned webhooks rejected"]
        C6["TENANT_ISOLATION_VIOLATION\nPrometheus alert · immediate security incident · audit logged"]
    end

    L1 --> Controls
    L2 --> Controls
    L3 --> Controls
```

---

## Diagram 9 — Deployment Diagram

```mermaid
graph TB
    subgraph Internet["Internet"]
        USER["👤 CA Firm\n(Browser / Mobile / API Client)"]
    end

    subgraph Vercel["Vercel — Frontend"]
        FE["React + TypeScript + Vite\nGlobal Edge Network\nAuto-deploy on push to main\n\n11 pages:\nDashboard · Upload · Results\nVendor Risk · Client Management\nSettings · Audit Trail · and more"]
    end

    subgraph GCP["Google Cloud"]
        CR["Cloud Run — API Service\nFastAPI + Uvicorn\nDocker container (Cloud Build)\nAuto-scales to zero\nNginx sidecar (SSL + rate limit)"]
    end

    subgraph Firebase["Firebase (Google)"]
        FAUTH["Firebase Auth\nGoogle Identity Platform\nJWT issued client-side\nVerified via firebase-admin SDK"]
        FSTORAGE["Firebase Storage\nGCS-backed object storage\nTenant-isolated paths"]
        FSTORE["Firestore\nCA workspace persistence\nClient sub-collections per UID\n(NOT used for job status polling)"]
    end

    subgraph Neon["Neon — Serverless PostgreSQL"]
        PG_PRI["Primary\nRLS · CDC Triggers\npgvector (ivfflat index)\nMonthly partitions (audit_events)"]
        PG_REP["Read Replica\nAnalytics queries:\nvendor_trend · itc_trend\nclient_dashboard · audit_export"]
    end

    subgraph Upstash["Upstash — Managed Redis"]
        REDIS["Redis\nLLM cooldown (shared across workers)\nRaw rows TTL=1h\nJob status TTL=24h\nFeature flags\nPer-tenant rate limits"]
    end

    subgraph LLM["LLM Providers"]
        G1["Gemini 2.5 Pro (primary)"]
        G2["Gemini 2.5 Flash (fallback 1)"]
        G3["Gemini 2.5 Flash-Lite (fallback 2)"]
        OLL["Ollama Qwen2.5 — local (fallback 3)"]
    end

    subgraph Local["Local Development"]
        DC["docker-compose up\n\nmake dev → full stack in <60s\nAPI :8000 · Nginx :80\nPostgreSQL :5432 · Redis :6379"]
    end

    USER --> Vercel
    USER --> GCP
    Vercel --> Firebase
    GCP --> Firebase
    GCP --> Neon
    GCP --> Upstash
    GCP --> LLM
    G1 -->|rate limited| G2 -->|rate limited| G3 -->|exhausted| OLL
```

---

## Diagram 10 — Background Intelligence Jobs

```mermaid
gantt
    title Celery Beat Schedule (Target Architecture — code scaffolded, not active in production)
    dateFormat HH:mm
    axisFormat %H:%M

    section Daily (every day)
    notice_deadline_check       :milestone, 08:00, 0h
    cleanup_expired_jobs        :milestone, 02:00, 0h

    section 1st of month
    itc_trend_report            :milestone, 09:00, 0h

    section 12th of month
    pre_reconciliation_alert    :milestone, 08:00, 0h
```

| Task | Schedule | Trigger | What It Does |
|---|---|---|---|
| `pre_reconciliation_alert` | 12th of month, 08:00 | GSTR-1 deadline was 11th | Scans `vendor_risk_scores` for HIGH-tier vendors across all clients of all tenants. Fires `HIGH_RISK_DETECTED` webhook with vendor list and "chase before 20th" message |
| `itc_trend_report` | 1st of month, 09:00 | New month begins | Per-client ITC recovery rate vs 6-month average. Trend direction: improving / stable / deteriorating. Identifies which vendor drove the change |
| `notice_deadline_check` | Daily, 08:00 | Continuous monitoring | Finds unfiled notices with deadline ≤7 days. Fires `NOTICE_DEADLINE` event: URGENT (≤3 days) or WARNING (≤7 days) |
| `cleanup_expired_jobs` | Nightly, 02:00 | Job TTL expired | Deletes expired `analysis_jobs` + Firebase Storage files. `audit_events` NOT deleted — retained 3 years (regulatory requirement) |

> **Status:** `celery_app.py` is a stub. `background_jobs.py` is fully implemented and unit-testable with injectable dependencies. Migration path: start a Celery Beat process pointing at the same broker URL. Zero code changes required.

---

## Diagram 11 — Component Diagram

```mermaid
graph TB
    subgraph Core["📦 gst_ia_core — Pure Python Library (no web, no DB, no queue)"]
        subgraph CoreAPI["Public API"]
            RUNNER["runner.py\nrun_analysis() entry point"]
            GRAPH["graph.py\nLangGraph compiled once at import"]
            STATE["state.py\nGraphState definition"]
        end

        subgraph CoreModels["models/"]
            M_REQ["request.py\nAnalysisRequest (frozen Pydantic)"]
            M_RES["response.py\nAnalysisResult (discriminated union)"]
            M_INV["invoice.py\nInvoiceRecord · InvoiceRecordRef"]
            M_NOT["notice.py\nNoticeRecord · NoticeType"]
            M_WH["webhook.py\nWebhookEvent · WebhookEventType"]
            M_AUD["audit.py\nAuditEvent"]
            M_TR["task_results.py\n9 typed result models"]
        end

        subgraph CoreAgents["agents/"]
            AG_IV["input_validator_node.py"]
            AG_PL["planner.py"]
            AG_EX["extractor.py"]
            AG_RE["reconciler.py"]
            AG_DR["drafter.py\n(stores pgvector embedding)"]
            AG_AN["analyst.py"]
            AG_BR["result_builder.py"]
            AG_GF["graceful_failure.py"]
        end

        subgraph CoreParsers["parsers/"]
            PA_G2["gstr2b_parser.py\nv1/v2/v3 schema detection"]
            PA_PR["pr_parser.py\n8 source systems"]
            PA_G1["gstr1_parser.py"]
            PA_G3["gstr3b_parser.py"]
            PA_NP["notice_pdf_parser.py\npdfplumber + pytesseract"]
        end

        subgraph CoreMatching["matching/"]
            MA_EN["engine.py\nSix-pass orchestrator"]
            MA_NO["normaliser.py"]
            MA_GV["gstin_validator.py\n37 state codes"]
            MA_FZ["fuzzy_matcher.py\nrapidfuzz token_sort_ratio"]
            MA_VS["vendor_scorer.py\n(GSTR-2B GSTIN preferred)"]
            MA_RC["rcm_calculator.py"]
        end

        subgraph CoreLLM["llm/"]
            LLM_R["llm_router.py\nRedis-backed cooldown\n4 fallback tiers"]
            PR_DR["prompts/drafter_prompts.py\n6 templates + few-shot"]
            PR_AN["prompts/analyst_prompts.py\n9 templates · 3 variants each"]
        end
    end

    subgraph APILayer["📦 gst_ia_api — FastAPI Service (Cloud Run)"]
        API_MAIN["main.py"]
        API_AUTH["auth.py\nFirebase JWT middleware"]
        API_RL["rate_limiter.py\nper-tenant"]
        API_IDEM["idempotency.py\nSHA-256 · 24h window"]
        API_WH["webhook_delivery.py\nHMAC signing · retry"]
        API_FF["feature_flags.py\nRedis-backed · consistent bucket"]
        API_VS["vector_store.py\npgvector queries"]
        API_AL["audit_logger.py\nappend-only writes"]
        API_ENC["encryption.py\nAES-256-GCM field encryption"]

        subgraph MCPs["mcp/"]
            MCP_XL["excel_mcp.py\n4-sheet workbook"]
            MCP_GM["gmail_mcp.py\nvendor chase per IN_PR_NOT_2B"]
            MCP_WA["whatsapp_mcp.py\nIndia-primary channel"]
            MCP_SL["slack_mcp.py\nhigh-risk alerts"]
            MCP_TA["tally_mcp.py\nlocal XML API port 9000"]
        end

        subgraph Routers["routers/"]
            RT_JO["jobs.py"]
            RT_UP["uploads.py"]
            RT_WH["webhooks.py"]
            RT_AU["audit.py\nexport NDJSON stream"]
            RT_TE["tenants.py"]
        end

        subgraph DB["db/"]
            DB_MO["models.py\nSQLAlchemy ORM"]
            DB_SE["session.py\nprimary + replica routing"]
            DB_MI["migrations/\nAlembic"]
        end
    end

    subgraph Worker["📦 gst_ia_worker — Background Jobs"]
        WK_TA["tasks.py\nCelery task definitions"]
        WK_CA["celery_app.py\nStub — not active"]
        WK_BG["background_jobs.py\n4 scheduled tasks"]
        WK_CL["cleanup.py"]
    end

    APILayer --> Core
    Worker --> Core
```

---

## Diagram 12 — Feature Flag Rollout Strategy

```mermaid
graph LR
    subgraph Stable["🟢 Stable (100%)"]
        FF1["vector_notice_memory\npgvector notice intelligence"]
    end

    subgraph Rolling["🟡 Rolling Out"]
        FF2["read_replica_analytics\n50% → 100%"]
        FF3["ewaybill_gstin_check\n25% → 100%"]
    end

    subgraph Early["🟠 Early Rollout (10%)"]
        FF4["marg_erp_parser\n10% → 100%\nPharma sector PR parser"]
        FF5["drc03_notice_type\n10% → 100%\nDRC-03 voluntary payment"]
    end

    subgraph Planned["⚪ Planned (0%)"]
        FF6["isd_task\n0% → rollout\n9th task type"]
        FF7["whatsapp_mcp\n0% → beta\nIndia-primary channel"]
    end

    subgraph Mechanism["Flag Resolution Logic (Redis-backed)"]
        M1["1. Is tenant_id in enabled_tenants list? → YES"]
        M2["2. bucket = SHA-256(flag:tenant_id) % 100"]
        M3["3. bucket < enabled_pct → YES, else NO"]
        M4["Same tenant always gets same bucket\n(consistent assignment across calls)"]
    end
```

---

## Diagram 13 — Concurrency & Scalability Model

```mermaid
graph TB
    subgraph Current["Current Implementation — FastAPI BackgroundTasks"]
        C_REQ["Incoming requests\n(100 concurrent users)"]
        C_UV["Uvicorn workers\n(bounded by cores)"]
        C_BG["BackgroundTasks\n(in-process, same uvicorn worker)"]
        C_WARN["⚠️ Job lost if process dies mid-run\nNo acks_late · No retry"]
    end

    subgraph Target["Target Architecture — Celery 16-Worker Pool"]
        T_BRK["Redis Broker (Upstash)"]
        T_W["16 Celery Workers\n4× headroom for LLM latency variance"]
        T_CFG["task_acks_late=True\ntask_reject_on_worker_lost=True\nworker_prefetch_multiplier=1\ntask_time_limit=300s\nworker_max_memory_per_child=300MB"]
        T_SAFE["✅ Job safe on worker crash\n✅ Retry on failure\n✅ No duplicate execution"]
    end

    subgraph Migration["Migration Path"]
        MIG["One-line change:\nbackground_tasks.add_task()\n→ celery.send_task()\n\nNo other code changes required"]
    end

    subgraph Pools["Connection Pool Configuration"]
        PG_PRI_P["PostgreSQL Primary\npool_size=20 · max_overflow=10\npool_timeout=30s · pool_pre_ping=True"]
        PG_REP_P["PostgreSQL Replica\npool_size=10 · max_overflow=5\npool_pre_ping=True\n\nRouted queries:\nget_vendor_trend · get_itc_trend_report\nget_client_dashboard · get_audit_export"]
        RD_P["Redis Pool\nmax_connections=50\nsocket_timeout=5s\nretry_on_timeout=True\nShared across all workers"]
    end

    Current --> Migration
    Migration --> Target
    Target --> Pools
```

### Concurrency Parameters

| Parameter | Value | Reasoning |
|---|---|---|
| Concurrent users | 100 | Design target |
| Jobs/user/hour | 5 | Conservative CA firm usage |
| Peak jobs/hour | 500 | 100 × 5 |
| Avg job duration | 20s P50 | 500-invoice reconcile |
| Recommended workers | 16 | 4× headroom + LLM latency variance |
| Memory/worker | ~108MB peak | InvoiceRecordRef pattern — no raw rows |
| Recommended server | 8-core / 16GB | Single server handles full load |
| Horizontal scale trigger | CPU > 70% sustained | Add worker server, zero code change |

---

## Diagram 14 — Task Taxonomy & Engine Routing

```mermaid
flowchart TD
    REQ(["AnalysisRequest\n.task = TaskType"])

    IV["InputValidator\nPure Python · <200ms · Zero LLM\nValidates files, period, GSTIN, size"]

    REQ --> IV

    IV --> T1["GSTR2B_RECONCILE\nGSTR-2B JSON + PR\n→ Six-pass engine\n→ Analyst LLM\n→ ITC figures"]
    IV --> T2["VENDOR_RISK_SCORE\nGSTR-2B JSONs 1–12 months\n→ Statistical scorer (CDC-backed)\n→ Analyst LLM\n→ Risk tier per vendor"]
    IV --> T3["CASH_FLOW_IMPACT\nGSTR-2B + PR\n→ Reconcile → tier-aggregate\n→ Analyst LLM\n→ INR at-risk figure"]
    IV --> T4["NOTICE_RESPONSE_DRAFT\nNotice PDF (6 types)\n→ PDF parser + OCR\n→ pgvector few-shot retrieval\n→ Drafter LLM + Analyst LLM\n→ Section-validated response"]
    IV --> T5["FILING_CONSISTENCY_CHECK\nGSTR-1 + GSTR-3B\n→ Numeric cross-check\n→ Analyst LLM"]
    IV --> T6["PURCHASE_REGISTER_AUDIT\nPR xlsx/csv\n→ Validator + GSTIN checker + dedup\n→ Analyst LLM"]
    IV --> T7["MULTI_PERIOD_TREND\nGSTR-2B + PR for N periods\n→ Time-series over RECONCILE\n→ Analyst LLM\n→ ITC recovery rate trend"]
    IV --> T8["RCM_LIABILITY_CHECK\nGSTR-2B + PR\n→ RCM extractor + calculator\n→ Analyst LLM\n→ rcm_liability_inr"]
    IV --> T9["ISD_DISTRIBUTION_CHECK\nGSTR-2B (ISD entries)\n→ ISD matching engine\n→ Analyst LLM"]
    IV --> UNSUP["UNSUPPORTED\n(13 sub-reasons)\n→ BuildResult refusal\n→ 29 typed error codes"]
```

---

## Diagram 15 — Output Verification Pipeline

```mermaid
flowchart TD
    LLM_OUT["LLM Output\n(Analyst summary OR Drafter notice response)"]

    subgraph L1["Layer 1 — Structural Validator (deterministic Python, <100ms)"]
        L1A["Analyst checks:\n• Summary 2–6 sentences\n• action_items 1–7 items\n• confidence_level valid\n• No INR figures differing from reconciler by >₹1\n• No contradictory phrases ('all clear' when mismatches exist)"]
        L1B["Drafter checks:\n• All required sections present (per notice type)\n• Reference number in response\n• Response deadline in response\n• No amounts exceed demand_amount_inr by >10%\n• Response length 200–2000 words"]
    end

    subgraph L2["Layer 2 — Data Consistency Checker (deterministic Python)"]
        L2A["5 checks:\n1. INR figures in summary match reconciler to ₹1\n2. Counts match reconciler output\n3. Urgency calibration (>₹1L → must not use low-urgency language)\n4. Action items reference actual mismatched vendors\n5. Confidence level calibration\n   (HIGH only if match_rate >95%,\n    LOW required if probable_match_count >10%)"]
    end

    subgraph L3["Layer 3 — Independent LLM Reviewer"]
        L3A["Different model than primary\n(Pro used primary → Flash reviews)\ntemperature=0.7 (primary uses 0.1)\n\nReviewer prompt:\n'You are a GST compliance auditor. Be skeptical.'\n\nChecks:\n1. INR figures inconsistent with data?\n2. Counts wrong?\n3. Urgency level matches risk amount?\n4. Mismatches downplayed?\n5. Would CA make wrong decision acting on this alone?"]
        L3B["Output:\n• review_passed: bool\n• issues_found: list\n• corrected_confidence_level\n• reviewer_notes\n\nOn disagreement: original output returned\nwith reviewer notes + confidence overridden\n+ requires_ca_review=True forced\nCA is the final authority — system does not auto-regenerate"]
    end

    subgraph Confidence["Confidence Scoring (deterministic — LLM never self-reports)"]
        CS["score = 100\n− match_rate deduction (0/5/15/30)\n− probable_match_pct deduction (0/10/20)\n− Layer 1 fail: −25\n− Layer 2 consistency gap: up to −20\n− Layer 3 fail: −20\n− data_presence_issues: −5 each\n− parsing_warnings: −3 each\n\n≥80 → HIGH   ≥55 → MEDIUM   <55 → LOW"]
    end

    LLM_OUT --> L1
    L1 -->|pass| L2
    L1 -->|fail| REPAIR["Repair prompt\n(1 retry)"]
    REPAIR -->|fail| Confidence
    REPAIR -->|pass| L2
    L2 --> L3
    L3 --> Confidence
    Confidence --> FINAL["AnalysisResult\n+ confidence_level (computed)\n+ confidence_breakdown (full)\n+ requires_ca_review\n+ reviewer_notes\n+ disclaimer (hardcoded, non-removable)\n+ low_confidence_warning (if LOW)"]
```

---

## Diagram 16 — Observability Architecture

```mermaid
graph TB
    subgraph Logging["Structured Logging — structlog (JSON)"]
        LOG["Every event logged as JSON\nFields: event · correlation_id · tenant_id · duration_ms\n\nKey log events (in order):\njob_received → input_validation_complete\n→ idempotency_check (deduplicated: bool)\n→ parser_complete (records, schema_version, duration_ms)\n→ raw_rows_stored (keys_written, ttl)\n→ reconciler_complete (matched, in_pr_not_2b, itc_safe, itc_at_risk)\n→ cdc_trigger_fired (vendor_gstin, old_tier, new_tier)\n→ webhook_fired (event_type, url_hash, attempt)\n→ audit_written (event_type, entity_id)\n→ job_complete (status, total_ms)"]
    end

    subgraph Metrics["Prometheus Metrics — /metrics endpoint"]
        MET["gst_ia_jobs_total{task, status, tenant_plan}\ngst_ia_job_duration_seconds{task, status}\ngst_ia_invoices_processed_total{task}\ngst_ia_llm_calls_total{model, node, fell_back}\ngst_ia_webhook_deliveries_total{event_type, status}\ngst_ia_audit_events_written_total{event_type}\ngst_ia_cdc_triggers_total\ngst_ia_vector_queries_total{notice_type}\ngst_ia_feature_flag_evaluations_total{flag, result}\ngst_ia_queue_depth\ngst_ia_worker_memory_bytes\ngst_ia_output_feedback_total{task, confidence_was, feedback}"]
    end

    subgraph Alerts["Critical Alerts — Prometheus Rules"]
        A1["🔴 CRITICAL: Job failure rate > 5% over 10min"]
        A2["🔴 CRITICAL: ALL_LLMS_EXHAUSTED > 0"]
        A3["🔴 CRITICAL: TENANT_ISOLATION_VIOLATION > 0\n(security incident — page immediately)"]
        A4["🟡 WARNING: Queue depth > 50 for 5min"]
        A5["🟡 WARNING: Webhook failure rate > 10% over 1h"]
        A6["🟡 WARNING: CDC trigger lag > 30s"]
        A7["🟡 WARNING: Worker memory > 280MB"]
        A8["🟡 WARNING: P95 job duration > 60s for 15min"]
    end

    subgraph Feedback["Accuracy Feedback Loop"]
        FB["output_feedback table\nCA marks: accepted / minor_correction / major_correction\n\nAlert fires if major_correction rate > 5%\nfor any task type → prompt engineering review\n\nMetric: gst_ia_output_feedback_total{task, confidence_was, feedback}"]
    end
```

---

## Diagram 17 — Implementation Timeline — 110 Days

```mermaid
gantt
    title GST-IA Core — 110-Day Implementation Timeline
    dateFormat  D
    axisFormat  Day %d

    section Foundation
    Phase 1 — Models & schemas           :done, p1, 1, 5d
    Phase 2 — GSTIN validator & normaliser :done, p2, 6, 4d

    section Parsers
    Phase 3 — GSTR-2B parser             :done, p3, 10, 5d
    Phase 4 — PR parser (8 source systems) :done, p4, 15, 13d
    Phase 5 — Notice PDF parser (6 types) :done, p5, 28, 10d
    Phase 6 — GSTR-1 & GSTR-3B parsers  :done, p6, 38, 3d

    section Core Engine
    Phase 7 — Six-pass matching engine   :active, p7, 41, 7d
    Phase 8 — InputValidator & upload security :p8, 48, 4d
    Phase 9 — LLM router (Redis cooldown) :p9, 52, 3d
    Phase 10 — All 9 agents              :p10, 55, 12d
    Phase 11 — LangGraph assembly        :p11, 67, 4d

    section Event-Driven Infrastructure
    Phase 12 — Idempotency               :p12, 71, 3d
    Phase 13 — Webhooks & HMAC           :p13, 74, 4d
    Phase 14 — Append-only audit log     :p14, 78, 3d
    Phase 15 — CDC trigger & pgvector    :p15, 81, 5d
    Phase 16 — Feature flags & MCPs      :p16, 86, 6d
    Phase 17 — Background jobs           :p17, 92, 4d

    section Production Hardening
    Phase 18 — FastAPI + DB + Docker     :p18, 96, 5d
    Phase 19 — Security layer            :p19, 101, 4d
    Phase 20 — Observability             :p20, 105, 3d
    Phase 21 — Load test & accuracy      :crit, p21, 108, 3d
```

### Done-When Conditions (Non-Negotiable)

| Phase | Done When |
|---|---|
| 1 | Models importable; schema tests pass; zero `dict` output anywhere |
| 2 | 200+ GSTIN tests pass; all Indian date formats + Excel serial dates parse |
| 3 | v1/v2/v3 schemas parse; rchrg/elgblitc/diffprcnt all captured |
| 4 | 60+ fixture files parse without error; streaming confirmed on 50MB file |
| 5 | All 6 notice types parse; scanned PDF OCR produces valid `NoticeRecord` |
| 7 | All 18 matching scenario tests pass; zero float arithmetic; CDNR sign correct |
| 12 | 3 idempotency scenarios all pass (new / duplicate / post-24h window) |
| 13 | Webhook fires within 5s of completion; HMAC signature verifiable; retries work |
| 14 | All 15 event types covered; UPDATE/DELETE on `audit_events` blocked by SQL rule |
| 15 | CDC updates `vendor_risk_scores` within 100ms; vector retrieval cosine similarity >0.8 |
| 18 | `docker-compose up` → `POST /jobs` → result in <60s |
| 21 | Load test: 100 concurrent users, 0% error rate, P95 <60s; reconciliation accuracy ≥99% |

---

## What This Project Actually Does

GST-IA Core automates the most painful monthly work in Indian GST compliance: reconciling purchase registers against GSTR-2B, scoring vendor reliability, computing ITC at risk in rupees, drafting responses to GST notices, and delivering proactive intelligence to CA firms before they even ask.

```python
from gst_ia_core import run_analysis, AnalysisRequest

result = run_analysis(AnalysisRequest(
    task='reconcile',
    gstr2b_path='march_2024_2b.json',
    purchase_register_path='purchases_march.xlsx',
))

print(result.result.summary)
print(result.result.itc_at_risk_inr)
print(result.result.task_result.in_pr_not_2b_count)  # Typed — not dict
```

### Hard Constraints

- **LLM called in exactly two places**: Drafter (notice response) and Analyst (plain-English synthesis). Maximum 2 LLM calls per job.
- **No float arithmetic anywhere in matching or ITC computation.** Python `Decimal` throughout.
- **`task_result` is never `dict`.** Discriminated union of 9 named Pydantic models.
- **Disclaimer is hardcoded.** Non-configurable. Present in every response including Excel export.
- **Confidence is never self-reported by the LLM.** Computed from 5 deterministic factors.
- **`audit_events` is append-only at the database level.** SQL rules block UPDATE and DELETE.
- **Three independent tenant isolation layers.** A bug at one layer cannot leak data.

### Technology Stack

| Component | Technology | Why |
|---|---|---|
| Orchestration | LangGraph 0.2.x | Stateful graph, compiled once at import |
| Primary LLM | Gemini 2.5 Pro | Strong structured JSON output |
| LLM Fallbacks | Flash → Flash-Lite → Ollama Qwen2.5 | Same key, tiered cost, local last resort |
| Excel parsing | openpyxl read_only=True + pandas | Streaming — no large-file OOM |
| PDF parsing | pdfplumber + pytesseract + opencv | Digital first; OCR for scanned notices |
| Fuzzy matching | rapidfuzz | 10–100× faster than fuzzywuzzy at 10k invoices |
| INR arithmetic | Python Decimal | Never float |
| API framework | FastAPI + uvicorn | Async, native Pydantic v2 |
| Job queue | FastAPI BackgroundTasks (current) | No broker required; Celery is 1-line swap |
| Database | Neon PostgreSQL + SQLAlchemy async | Serverless, RLS, JSONB, CDC triggers |
| Vector DB | pgvector (same Neon PG) | Notice embeddings — no extra infra |
| Cache / broker | Upstash Redis | LLM cooldown, raw rows TTL, rate limits, feature flags |
| File storage | Firebase Storage | Tenant-isolated GCS-backed object storage |
| Auth | Firebase Auth (Google Identity Platform) | JWT + Google OAuth |
| Frontend | React + TypeScript + Vite | 11 pages; deployed on Vercel |
| Deployment | Google Cloud Run | Serverless; auto-scales to zero |
| Migrations | Alembic | Schema version control |
| Encryption | cryptography AES-256-GCM | Field-level for sensitive columns |
| Logging | structlog | JSON + correlation_id + tenant_id |
| Metrics | prometheus-client | /metrics endpoint, Grafana dashboard |
| Testing | pytest + pytest-asyncio + respx + Locust | Unit, integration, security, load |

---

*GST-IA Core — v4.0 PRD with Architecture Diagrams*
*GitHub: Mukund2910/GSTLens*
