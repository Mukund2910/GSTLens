GST-IA Core

GST Intelligence Agent

Product Requirements Document  ·  v3.0

Industry-Grade  ·  100-Concurrent-User  ·  Event-Driven  ·  Accuracy-Verified  ·  Deploy-Ready

v3 adds: Event-driven webhooks · Idempotent job processing · Append-only audit log

CDC vendor scoring · Vector DB notice memory · Feature flags · MCP integrations

Three-layer output verification · Deterministic confidence scoring · Anti-drift architecture

Background intelligence jobs · Read replicas · Complete user flow + architecture

What This Project Actually Does
GST-IA Core is an open-source Python library and its surrounding production infrastructure that automates the most painful monthly work in Indian GST compliance: reconciling purchase registers against GSTR-2B, scoring vendor reliability, computing ITC at risk in rupees, drafting responses to GST notices, and delivering proactive intelligence to CA firms before they even ask.

A developer or CA firm calls one function:

from gst_ia_core import run_analysis, AnalysisRequest

result = run_analysis(AnalysisRequest(

    task='reconcile',

    gstr2b_path='march_2024_2b.json',

    purchase_register_path='purchases_march.xlsx',

))

print(result.result.summary)

print(result.result.itc_at_risk_inr)

print(result.result.task_result.in_pr_not_2b_count)  # Typed — not dict

The system is event-driven. Jobs are queued, not blocking. Results are pushed via webhooks. Background intelligence fires proactively on schedule. Every job is idempotent. Every action is audit-logged. Vendor risk compounds automatically via CDC. Past notice responses inform future ones via vector embeddings. New features roll out safely via feature flags.

The library ships alongside a FastAPI service, Celery worker pool, PostgreSQL with row-level security, Redis, S3-compatible storage, pgvector, and Docker Compose. One command starts the entire stack.

1. Project Objectives
1.1 Primary Goals — v3 Additions in Bold
Goal 1 — Pure-Python input validation, zero LLM for routing. InputValidator runs in <200ms. LLM called in exactly two places: Drafter and Analyst.
Goal 2 — Deterministic, auditable reconciliation. Matching engine is pure Python. INR arithmetic is Decimal throughout. Every match decision is traceable.
Goal 3 — Complete ITC field coverage. Four ITC fields: itc_available, itc_eligible_amount, is_reverse_charge, diff_percent.
Goal 4 — Typed discriminated union output. task_result is never dict. Nine named Pydantic models with discriminated union.
Goal 5 — Memory-safe at 10,000-invoice scale. raw_source_key Redis ref pattern. Streaming Excel parse. Generator matching.
Goal 6 — Three-layer tenant data isolation. PostgreSQL RLS, S3 path namespacing, Redis key namespacing — each independent.
Goal 7 — 100-concurrent-user capacity. 16 Celery workers, shared Redis LLM cooldown, async PostgreSQL pool, per-tenant rate limiting.
Goal 8 — Notice parser for 6 notice types. ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, ADJ-01 with type-specific extraction and OCR fallback.
Goal 9 — Event-driven webhook delivery. [NEW] Job results pushed to CA firm endpoints the moment a job completes. No polling required.
Goal 10 — Idempotent job processing. [NEW] Same files + same client + same period always returns the same job. Charged once, run once.
Goal 11 — Append-only audit log. [NEW] Every action is an immutable event. Tamper-proof. CA firms can export full audit trail for any client for any period.
Goal 12 — CDC-driven vendor risk scoring. [NEW] vendor_risk_scores table always current. No aggregation at query time. PostgreSQL trigger fires on every new vendor_history row.
Goal 13 — Vector DB notice intelligence. [NEW] Every drafted notice response stored as embedding. Future drafts retrieve similar past responses. Quality compounds over time.
Goal 14 — Feature flags for safe rollout. [NEW] New parsers, notice types, and MCP integrations roll to 10% of tenants first. Zero-risk deployment.
Goal 15 — MCP integrations for workflow automation. [NEW] Excel output, Gmail vendor chase, WhatsApp vendor chase, Slack alerts, Tally direct fetch.
Goal 16 — Proactive background intelligence. [NEW] Celery Beat fires pre-reconciliation alerts on the 12th, ITC trend reports on the 1st, notice deadline checks daily.
Goal 17 — Read replica for analytics. [NEW] Heavy time-series queries run against a streaming replica. Primary database never blocked by reporting.
1.2 Explicit Non-Goals
Not a GST filing platform — will never submit returns to the portal
Not a real-time portal integration — document upload by user in v1; GSP API in v2
Not a tax advisor — every output carries a mandatory disclaimer, hardcoded
Not multilingual in v1 — English only; Hindi deferred to v2 with full design
Not a web scraper — E-Way Bill blocked status is the only scraping; all else uses official APIs
2. The Complete Task Taxonomy
2.1 The 9 Task Types
#

Task ID

User Intent

Required Inputs

Core Engine

LLM?

1

GSTR2B_RECONCILE

Match purchase register against GSTR-2B

GSTR-2B JSON + Purchase Register

Three-pass matching + ITC calculator

Analyst only

2

VENDOR_RISK_SCORE

Score vendors by filing reliability

GSTR-2B JSONs (1–12 months)

Statistical scoring engine

Analyst only

3

CASH_FLOW_IMPACT

ITC at risk this month in INR

GSTR-2B JSON + Purchase Register

Reconcile → tier-aggregate

Analyst only

4

NOTICE_RESPONSE_DRAFT

Draft reply to a GST notice

Notice PDF (6 types supported)

Notice classifier + Drafter

Drafter + Analyst

5

FILING_CONSISTENCY_CHECK

GSTR-3B vs GSTR-1 match

GSTR-1 JSON + GSTR-3B JSON

Numeric cross-check

Analyst only

6

PURCHASE_REGISTER_AUDIT

Find errors before filing

Purchase Register Excel/CSV

Validator + GSTIN checker + dedup

Analyst only

7

MULTI_PERIOD_TREND

ITC recovery rate over N months

GSTR-2B + PR for N periods

Time-series over RECONCILE

Analyst only

8

RCM_LIABILITY_CHECK

Reverse charge liability this month

GSTR-2B JSON + Purchase Register

RCM extractor + calculator

Analyst only

9

ISD_DISTRIBUTION_CHECK

ISD credit distribution correct?

GSTR-2B JSON (ISD entries)

ISD matching engine

Analyst only

2.2 The 13 Unsupported Sub-Reasons
Sub-Reason

Trigger

OUT_OF_DOMAIN

Income tax, TDS, customs, non-GST queries

MISSING_REQUIRED_INPUT

Task named but required files absent

WRONG_FILE_FOR_TASK

GSTR-1 where GSTR-2B expected; sales register where PR expected

UNSUPPORTED_FILE_FORMAT

Scanned image, unrecognised binary

FILE_TOO_LARGE

Any file > 50MB

TASK_AMBIGUOUS

No task param, file types alone are ambiguous

PORTAL_ACTION_REQUEST

User asks to file, submit, or pay

PERIOD_MISMATCH

GSTR-2B and PR are for different months

MULTI_GSTIN_CONFLICT

Files belong to different GSTINs

INSUFFICIENT_DATA

Fewer than 10 invoices in input

ENCRYPTION_DETECTED

Password-protected file

MALFORMED_GSTR_JSON

JSON present but fails all schema patterns

ADVICE_REQUEST

'Should I', 'is it legal to', decision requests

3. Canonical Data Schemas
3.1 InvoiceRecord — Four ITC Fields
class InvoiceRecord(BaseModel):

    source: Literal['gstr2b', 'purchase_register']

    vendor_gstin: str

    invoice_number: str

    invoice_date: date

    supply_type: SupplyType         # B2B/B2BA/CDNR/CDNA/ISD/IMPG/IMPGSEZ

    taxable_value: Decimal          # Never float

    igst: Decimal

    cgst: Decimal

    sgst: Decimal

    cess: Decimal = Decimal('0')

    total_tax: Decimal

    total_value: Decimal

    gst_rate: Decimal

    itc_available: bool             # itcavl == 'Y'

    itc_eligible_amount: Decimal    # elgblitc

    is_reverse_charge: bool         # rchrg == 'Y'

    diff_percent: Optional[Decimal] # diffprcnt

    itc_blocked_reason: Optional[str]

    raw_source_key: str             # Redis ref, TTL=3600

3.2 MatchResult — 13 Status Variants
class MatchStatus(StrEnum):

    MATCHED / FUZZY_MATCH / PROBABLE_MATCH / AMOUNT_MISMATCH

    DATE_MISMATCH / IN_PR_NOT_2B / IN_2B_NOT_PR / GSTIN_INVALID

    DUPLICATE_IN_PR / REVERSE_CHARGE / ITC_BLOCKED / PARTIAL_ITC / DIFF_PERCENT

class MatchResult(BaseModel):

    match_status: MatchStatus

    pr_ref: Optional[InvoiceRecordRef]

    gstr2b_ref: Optional[InvoiceRecordRef]

    itc_at_risk: Decimal

    itc_confirmed: Decimal

    itc_pending_confirmation: Decimal   # PROBABLE_MATCH only

    mismatch_fields: list[str]

    mismatch_details: dict

    vendor_name: Optional[str]

    action_required: str

    requires_human_confirmation: bool

3.3 NoticeRecord — 6 Notice Types
class NoticeType(StrEnum):

    ASMT_10 / DRC_01 / DRC_03 / DRC_07 / REG_03 / ADJ_01

class NoticeRecord(BaseModel):

    notice_type: NoticeType

    reference_number: str

    notice_date: date

    taxpayer_gstin: str

    response_deadline: date

    discrepancies: list[NoticeDiscrepancy]

    demand_amount_inr: Optional[Decimal]

    was_ocr_processed: bool

    ocr_confidence: Optional[float]

3.4 WebhookEvent Schema [NEW]
class WebhookEventType(StrEnum):

    JOB_COMPLETED     = 'job.completed'

    JOB_FAILED        = 'job.failed'

    HIGH_RISK_DETECTED = 'high_risk_detected'   # ITC > threshold

    NOTICE_DEADLINE   = 'notice.deadline'        # 7-day and 3-day

    VENDOR_RISK_CHANGE = 'vendor.risk_change'    # Tier changed

class WebhookEvent(BaseModel):

    event_id: str                    # UUID, idempotency for receiver

    event_type: WebhookEventType

    tenant_id: str

    client_id: Optional[str]

    job_id: Optional[str]

    payload: dict                    # Event-specific data

    created_at: datetime

    signature: str                   # HMAC-SHA256 of payload

3.5 AuditEvent Schema [NEW]
class AuditEvent(BaseModel):

    id: UUID

    tenant_id: UUID

    client_id: Optional[UUID]

    actor_id: UUID                   # Which user triggered this

    event_type: str                  # file.uploaded / job.queued / etc.

    entity_type: Optional[str]

    entity_id: Optional[UUID]

    event_data: dict                 # Full snapshot at time of event

    ip_address: Optional[str]

    created_at: datetime             # Immutable — no UPDATE ever

4. Public API
4.1 AnalysisRequest
class AnalysisRequest(BaseModel):

    task: TaskType

    gstr2b_path: Optional[Path] = None

    purchase_register_path: Optional[Path] = None

    sales_register_path: Optional[Path] = None

    gstr1_path: Optional[Path] = None

    gstr3b_path: Optional[Path] = None

    notice_path: Optional[Path] = None

    additional_gstr2b_paths: list[Path] = []

    period: Optional[str] = None

    lookback_months: int = Field(1, ge=1, le=12)

    correlation_id: Optional[str] = None

    include_raw_records: bool = False

    max_invoices: int = Field(10_000, ge=1, le=50_000)

    model_config = {'frozen': True}

4.2 AnalysisResult — Typed Discriminated Union
TaskResultUnion = Annotated[

    Union[ReconcileResult, VendorRiskResult, CashFlowImpactResult,

          NoticeResponseResult, FilingConsistencyResult,

          PurchaseRegisterAuditResult, MultiPeriodTrendResult,

          RCMLiabilityResult, ISDDistributionResult],

    Field(discriminator='task_type')

]

class AnalysisResult(BaseModel):

    correlation_id: str

    task: TaskType

    period: Optional[str]

    summary: str

    confidence_level: Confidence

    action_items: list[str]

    disclaimer: str                      # Hardcoded, not configurable

    task_result: TaskResultUnion          # Never dict

    itc_safe_inr: Optional[Decimal]

    itc_at_risk_inr: Optional[Decimal]

    itc_pending_confirmation_inr: Optional[Decimal]

    rcm_liability_inr: Optional[Decimal]

    documents_parsed: list[str]

    parsing_warnings: list[str]

    models_used: dict[str, str]

    duration_ms: int

    started_at: datetime

    completed_at: datetime

    status: Literal['complete', 'partial', 'failed']

    warnings: list[str]

    model_config = {'frozen': True}

4.3 Complete Error Code Registry — 29 Codes
Error Code

Category

Retryable

TASK_UNSUPPORTED_OUT_OF_DOMAIN

user_input

No

TASK_UNSUPPORTED_MISSING_INPUT

user_input

No

TASK_UNSUPPORTED_WRONG_FILE

user_input

No

TASK_UNSUPPORTED_FILE_FORMAT

user_input

No

TASK_UNSUPPORTED_FILE_TOO_LARGE

user_input

No

TASK_UNSUPPORTED_AMBIGUOUS

user_input

No

TASK_UNSUPPORTED_PORTAL_ACTION

user_input

No

TASK_UNSUPPORTED_PERIOD_MISMATCH

user_input

No

TASK_UNSUPPORTED_MULTI_GSTIN

user_input

No

TASK_UNSUPPORTED_INSUFFICIENT_DATA

user_input

No

TASK_UNSUPPORTED_ENCRYPTED

user_input

No

TASK_UNSUPPORTED_MALFORMED_JSON

user_input

No

TASK_UNSUPPORTED_ADVICE_REQUEST

user_input

No

GSTR2B_PARSE_FAILED

parse_error

No

GSTR2B_SCHEMA_VERSION_UNKNOWN

parse_error

No

PR_FORMAT_UNRECOGNISED

parse_error

No

PR_MISSING_REQUIRED_COLUMNS

parse_error

No

NOTICE_PDF_UNREADABLE

parse_error

No

NOTICE_TYPE_UNRECOGNISED

parse_error

No

NOTICE_OCR_FAILED

parse_error

No

NOTICE_FIELDS_INCOMPLETE

parse_error

No

MAX_INVOICES_EXCEEDED

user_input

No

ALL_LLMS_EXHAUSTED

rate_limit

Yes

LLM_RESPONSE_INVALID

internal

Yes

MEMORY_LIMIT_EXCEEDED

internal

No

WEBHOOK_DELIVERY_FAILED

external

Yes

VECTOR_DB_UNAVAILABLE

external

Yes

TENANT_ISOLATION_VIOLATION

security

No

UNEXPECTED_ERROR

internal

No

5. The Matching Engine
5.1 Three-Pass Strategy
Pass 1 — Exact: GSTIN_norm + InvNo_norm + Date all match exactly. Status: MATCHED. → itc_safe_inr.
Pass 2 — Fuzzy invoice number: GSTIN exact + date exact + InvNo similarity ≥90%. Status: FUZZY_MATCH. → itc_safe_inr with warning.
Pass 3 — Amount reconciliation: GSTIN exact + amount within ₹1 + InvNo ≥85% + date within 45 days. Status: PROBABLE_MATCH. → itc_pending_confirmation_inr ONLY. requires_human_confirmation=True enforced at model level.
5.2 GSTIN Validation — 37 State Codes
VALID_STATE_CODES = {  # All 37 including Ladakh (38) added 2020

    '01':'J&K','02':'HP','03':'PB','04':'CH','05':'UT','06':'HR','07':'DL',

    '08':'RJ','09':'UP','10':'BR','11':'SK','12':'AR','13':'NL','14':'MN',

    '15':'MI','16':'TR','17':'ML','18':'AS','19':'WB','20':'JH','21':'OR',

    '22':'CG','23':'MP','24':'GJ','25':'DD','26':'MH','27':'MH','29':'KA',

    '30':'GA','31':'LD','32':'KL','33':'TN','34':'PY','35':'AN','36':'TS',

    '37':'AP','38':'LA',

}

5.3 PR Format Detection — 8 Source Systems
System

Detection Signal

Key Challenge

Tally ERP 9

Sheet 'Purchase Register' or column 'Particulars'+'Voucher No'

Multi-row headers, merged cells, running totals

Tally Prime

Column 'Party'+'Vch No'+'GST No'

Different column names, same structure issues

Busy Accounting

Column 'Party GSTIN'+'Bill No'+'Bill Date'

Summary rows at end of each vendor group

Zoho Books

Column 'Vendor GSTIN'+'Invoice#'

ISO dates, amounts with currency symbol

QuickBooks India

Column 'Vendor Tax ID'+'Ref No'

Inconsistent India adaptations

Marg ERP

Column 'GSTN No'+'Bill No'

Common in pharma, non-standard column order

Manual Excel

No system signal — fuzzy column matching

Any variant: 'GST Number', 'Tax No', 'Supplier GST'

CSV Generic

.csv + BOM detection

BOM prefix (EF BB BF) from Tally — must strip

5.4 Notice PDF Parser — 6 Types
Notice Type

Reference Pattern

Required Response Sections

ASMT-10

ZD[0-9]{2}[0-9]{4}[0-9]{6}[A-Z]

Reference ack + discrepancy explanation + reconciliation ref

DRC-01

[A-Z]{2}[0-9]{2}/DRC-01/[0-9]+/[0-9]{4}-[0-9]{2}

Reference ack + grounds of dispute/acceptance + payment details

DRC-03

[A-Z]{2}[0-9]{2}/DRC-03/[0-9]+

Voluntary payment ack + period covered + amount reference

DRC-07

[A-Z]{2}[0-9]{2}/DRC-07/[0-9]+

Order reference + appeal intent + payment timeline

REG-03

[A-Z]{2}[0-9]{2}/REG-03/[0-9]+

Query reference + response per query point + supporting docs

ADJ-01

[A-Z]{2}[0-9]{2}/ADJ/[0-9]+/[0-9]{4}-[0-9]{2}

Order reference + appeal rights + grounds of appeal

6. Internal Architecture
6.1 The Pipeline
START → InputValidator → Planner → Extractor → Reconciler|Drafter → Analyst → BuildResult → END

            |                           |

            ↓ validation fails          ↓ critical parser fails

         BuildResult(refusal)      GracefulFailure → END

6.2 Node 1 — InputValidator
Pure Python, <200ms, zero LLM. Validates file existence, size, type (magic bytes), period cross-validation, GSTIN consistency, max_invoices estimate. Returns ValidationResult with specific error code on any failure.

6.3 Node 3 — Extractor
Parallel parse via ThreadPoolExecutor. After parse, raw rows compressed and stored to Redis (TTL=1h). InvoiceRecord holds only raw_source_key reference. Streaming Excel parse (openpyxl read_only=True). Memory check against max_invoices before proceeding.

6.4 Node 4a — Reconciler
Pure Python, zero LLM. Three-pass matching. All 13 MatchStatus variants. Three separate INR Decimal totals: itc_safe, itc_at_risk, itc_pending_confirmation. RCM invoices route to rcm_liability_inr. Timing: <15s for 10,000 invoices.

6.5 Node 4b — Drafter
LLM called with notice-type-specific prompt. Validates all required sections are present. Retries up to 2 times on validation failure. Stores result embedding in pgvector for future notice intelligence.

6.6 Node 5 — Analyst
LLM receives pre-computed Decimal totals as formatted strings. Cannot generate or alter INR figures — can only describe them. Nine prompt templates, one per task type.

7. Event-Driven Webhook Architecture [NEW]
The system is event-driven. No CA firm should need to poll for job status. Results are pushed the moment they are available.

7.1 Webhook Registration
POST /webhooks

{

    "url": "https://ca-firm-system.com/gst-ia-callback",

    "events": ["job.completed","job.failed","high_risk_detected","notice.deadline"],

    "secret": "shared_secret_for_signature_verification"

}

7.2 Webhook Delivery
# Fired by Celery worker after job completes

POST https://ca-firm-system.com/gst-ia-callback

{

    "event_id": "evt_uuid",

    "event_type": "job.completed",

    "tenant_id": "ca_firm_id",

    "client_id": "sharma_pvt_ltd",

    "job_id": "job_uuid",

    "payload": {

        "task": "reconcile",

        "period": "032024",

        "itc_safe_inr": "284120.00",

        "itc_at_risk_inr": "84320.00",

        "high_risk_vendor_count": 3,

        "result_url": "https://api.gst-ia.com/jobs/job_uuid/result"

    },

    "signature": "sha256=hmac_of_payload_with_shared_secret"

}

7.3 Delivery Guarantees
Retry policy: 3 attempts with exponential backoff (30s, 120s, 300s). After all retries exhausted: WEBHOOK_DELIVERY_FAILED error logged, job result still available via API.
Signature verification: Every webhook payload is signed with HMAC-SHA256 using the tenant's shared secret. Receiver verifies before processing.
Idempotency for receivers: event_id is a stable UUID. If the CA firm's system receives the same event twice (network retry), they can deduplicate on event_id.
Tenant isolation: Webhooks only fire to the registered URL for the tenant that owns the job. Cross-tenant webhook delivery is impossible by construction.
7.4 High-Risk Automatic Alert
# Fires automatically when reconciliation finds ITC at risk above threshold

# Threshold configurable per tenant: default ₹50,000

if result.itc_at_risk_inr > tenant.alert_threshold_inr:

    fire_webhook(WebhookEventType.HIGH_RISK_DETECTED, {

        'itc_at_risk_inr': str(result.itc_at_risk_inr),

        'top_risk_vendors': [v.vendor_name for v in top_3_vendors],

        'action_required': 'Chase vendors before 20th'

    })

8. Idempotent Job Processing [NEW]
Submitting the same job twice — due to network retry, double-click, or system restart — must always produce exactly one result. Charged once. Run once.

8.1 Idempotency Key Generation
def generate_idempotency_key(

    tenant_id: str,

    client_id: str,

    period: str,

    gstr2b_hash: str,   # SHA-256 of file content

    pr_hash: str,       # SHA-256 of file content

) -> str:

    content = f'{tenant_id}:{client_id}:{period}:{gstr2b_hash}:{pr_hash}'

    return sha256(content.encode()).hexdigest()

8.2 Deduplication at Job Submission
async def submit_job(request: JobRequest, tenant_id: str) -> JobResponse:

    key = generate_idempotency_key(

        tenant_id, request.client_id, request.period,

        hash_file(request.gstr2b_path), hash_file(request.pr_path)

    )

    existing = await db.query(AnalysisJob).filter(

        AnalysisJob.idempotency_key == key,

        AnalysisJob.tenant_id == tenant_id,

        AnalysisJob.created_at > datetime.utcnow() - timedelta(hours=24)

    ).first()

    if existing:

        return JobResponse(job_id=existing.id, status=existing.status,

                           deduplicated=True)

    new_job = await create_job(request, idempotency_key=key)

    await celery.send_task('analyse_document', args=[new_job.id])

    return JobResponse(job_id=new_job.id, status='queued', deduplicated=False)

The idempotency window is 24 hours. After 24 hours, the same files can be re-submitted and will create a new job. This handles the case where a CA genuinely wants to re-run after fixing their purchase register.

9. Append-Only Audit Log [NEW]
CA firms are regulated. Their clients are regulated. Every action in the system is recorded as an immutable event. Nothing is ever updated or deleted from this table. A CA can export the full audit trail for any client for any period and hand it to a GST officer.

9.1 Database Table
CREATE TABLE audit_events (

    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id    UUID NOT NULL,

    client_id    UUID,

    actor_id     UUID NOT NULL,

    event_type   TEXT NOT NULL,

    entity_type  TEXT,

    entity_id    UUID,

    event_data   JSONB NOT NULL,   -- Full snapshot at time of event

    ip_address   INET,

    created_at   TIMESTAMPTZ DEFAULT now()

) PARTITION BY RANGE (created_at);  -- Monthly partitions

-- Enforced at database level: no updates, no deletes

CREATE RULE no_update_audit AS ON UPDATE TO audit_events DO INSTEAD NOTHING;

CREATE RULE no_delete_audit AS ON DELETE TO audit_events DO INSTEAD NOTHING;

9.2 Event Type Catalog
Event Type

Trigger

Key Payload Fields

file.uploaded

File accepted and stored to S3

filename_hash, file_type, size_bytes, s3_key

file.rejected

Upload security check failed

rejection_reason, file_type_detected

job.queued

Job accepted and queued in Celery

task, period, idempotency_key, deduplicated

job.started

Worker picks up job

worker_id, queue_wait_ms

job.completed

Job finished successfully

task, duration_ms, itc_at_risk_inr, invoice_count

job.failed

Job failed with error

error_code, error_category, retryable

result.viewed

CA opens result in UI or fetches via API

job_id, accessed_at

notice.drafted

Notice response generated

notice_type, reference_number, response_deadline

notice.filed

CA marks notice response as filed

filed_at, filing_reference

webhook.fired

Webhook delivery attempted

event_type, url_hash, attempt_number

webhook.delivered

Webhook delivery confirmed (2xx)

response_ms

webhook.failed

All webhook retries exhausted

final_error, attempts_made

vendor.risk_changed

CDC trigger updates vendor tier

vendor_gstin, old_tier, new_tier

api_key.created

New API key issued

key_prefix, key_name

tenant_isolation.violation

Cross-tenant access attempt

attempted_tenant_id, blocked_at

9.3 Audit Trail Export
GET /audit/export?client_id={id}&from=2024-01-01&to=2024-12-31

# Returns: NDJSON stream of all audit_events for the client

# Format: one JSON object per line, sorted by created_at

# Available for 3 years (regulatory requirement)

# Tenant-scoped: CA can only export their own clients' events

10. CDC-Driven Vendor Risk Scoring [NEW]
Change Data Capture eliminates the need to aggregate vendor history at query time. The vendor_risk_scores table is always current. Reading a vendor's risk score is a single row lookup, not a 6-month aggregation.

10.1 The CDC Trigger
-- Fires on every INSERT to vendor_history

CREATE OR REPLACE FUNCTION update_vendor_risk_score()

RETURNS TRIGGER AS $$

BEGIN

    INSERT INTO vendor_risk_scores (

        tenant_id, client_id, vendor_gstin,

        risk_tier, match_rate_pct, months_analysed,

        total_itc_at_risk_inr, last_updated

    )

    SELECT

        NEW.tenant_id, NEW.client_id, NEW.vendor_gstin,

        CASE

            WHEN AVG(match_rate_pct) < 70 OR SUM(CASE WHEN NOT filed_on_time THEN 1 ELSE 0 END) >= 2

                THEN 'HIGH'

            WHEN AVG(match_rate_pct) < 90 OR SUM(CASE WHEN NOT filed_on_time THEN 1 ELSE 0 END) = 1

                THEN 'MEDIUM'

            ELSE 'LOW'

        END,

        AVG(match_rate_pct),

        COUNT(*),

        SUM(itc_at_risk_inr),

        now()

    FROM vendor_history

    WHERE client_id = NEW.client_id

    AND vendor_gstin = NEW.vendor_gstin

    AND period >= to_char(now() - INTERVAL '6 months', 'MMYYYY')

    ON CONFLICT (tenant_id, client_id, vendor_gstin)

    DO UPDATE SET

        risk_tier = EXCLUDED.risk_tier,

        match_rate_pct = EXCLUDED.match_rate_pct,

        total_itc_at_risk_inr = EXCLUDED.total_itc_at_risk_inr,

        last_updated = now();

    RETURN NEW;

END; $$ LANGUAGE plpgsql;

CREATE TRIGGER vendor_risk_cdc

    AFTER INSERT ON vendor_history

    FOR EACH ROW EXECUTE FUNCTION update_vendor_risk_score();

10.2 The vendor_risk_scores Table
CREATE TABLE vendor_risk_scores (

    tenant_id           UUID NOT NULL,

    client_id           UUID NOT NULL,

    vendor_gstin        TEXT NOT NULL,

    vendor_name         TEXT,

    risk_tier           TEXT NOT NULL,   -- HIGH/MEDIUM/LOW

    match_rate_pct      NUMERIC(5,2),

    months_analysed     INTEGER,

    total_itc_at_risk_inr NUMERIC(15,2),

    last_updated        TIMESTAMPTZ DEFAULT now(),

    PRIMARY KEY (tenant_id, client_id, vendor_gstin)

);

The CDC trigger fires on every insert to vendor_history, which happens once per vendor per reconciliation run. At 100 CA firms × 100 clients × 50 vendors average = 500,000 potential trigger fires per month. Each trigger is a single UPSERT. At this scale, trigger overhead is negligible.

Additionally, when a vendor's risk tier changes (LOW → HIGH), the trigger fires a webhook event (vendor.risk_changed) so the CA firm is notified immediately without waiting for their next reconciliation run.

11. Vector DB Notice Intelligence [NEW]
Every notice response drafted by the system is stored as a vector embedding. When a new notice arrives, the system retrieves the 3 most similar past notices that were successfully resolved and uses them as few-shot examples in the Drafter prompt. Quality compounds automatically over time.

11.1 Storage — pgvector Extension
-- pgvector extension (already using PostgreSQL)

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE notice_embeddings (

    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id           UUID NOT NULL,

    job_id              UUID NOT NULL,

    notice_type         TEXT NOT NULL,

    discrepancy_text    TEXT NOT NULL,

    issuing_zone        TEXT,

    tax_period          TEXT,

    embedding           vector(768) NOT NULL,   -- Gemini text-embedding-004

    drafted_response    TEXT NOT NULL,

    outcome             TEXT,        -- 'accepted'/'rejected'/'pending'

    outcome_set_at      TIMESTAMPTZ,

    created_at          TIMESTAMPTZ DEFAULT now()

);

CREATE INDEX notice_emb_idx ON notice_embeddings

    USING ivfflat (embedding vector_cosine_ops)

    WITH (lists = 100);

11.2 Retrieval at Draft Time
def get_similar_notices(notice: NoticeRecord, top_k: int = 3) -> list[dict]:

    query_embedding = embed(notice.discrepancies[0].description)

    return vector_db.query(

        f'''

        SELECT drafted_response, outcome, issuing_zone, tax_period

        FROM notice_embeddings

        WHERE notice_type = %s

        AND outcome = 'accepted'

        ORDER BY embedding <=> %s::vector

        LIMIT %s

        ''',

        [notice.notice_type, query_embedding, top_k]

    )

# Injected into Drafter prompt:

DRAFTER_PROMPT_WITH_EXAMPLES = '''

You are drafting a response to an {notice_type} notice.

Here are {n} similar notices that were successfully resolved:

{similar_responses}

Now draft a response for this notice:

{notice_details}

Required sections: {required_sections}

Output JSON only.

'''

11.3 Outcome Feedback Loop
# CA marks outcome after notice is resolved

PATCH /jobs/{job_id}/notice-outcome

{

    "outcome": "accepted",

    "filing_reference": "ZD2910230012"

}

# System updates embedding record

UPDATE notice_embeddings

    SET outcome = 'accepted', outcome_set_at = now()

    WHERE job_id = job_id;

Over 12 months with 100 CA firms, the system accumulates thousands of accepted notice responses across all 6 notice types, across all GST zones in India. A CA in Rajasthan gets a DRC-01 from the Jaipur zone — the system finds 3 similar notices from Rajasthan that were accepted. No other GST tool has this.

12. Feature Flags with Gradual Rollout [NEW]
New parsers, notice types, MCP connectors, and infrastructure changes roll out to 10% of tenants first. If something breaks, it breaks for 10% — not all. Zero-risk deployment for a compliance product.

12.1 Implementation
# Stored in Redis — updated without deployment

FEATURE_FLAGS: dict[str, dict] = {

    'marg_erp_parser':        {'enabled_pct': 10,  'enabled_tenants': []},

    'whatsapp_mcp':           {'enabled_pct': 0,   'enabled_tenants': ['beta_ca_1']},

    'vector_notice_memory':   {'enabled_pct': 100, 'enabled_tenants': []},

    'ewaybill_gstin_check':   {'enabled_pct': 25,  'enabled_tenants': []},

    'read_replica_analytics': {'enabled_pct': 50,  'enabled_tenants': []},

}

def feature_enabled(flag: str, tenant_id: str) -> bool:

    config = redis.hgetall(f'feature_flag:{flag}')

    if tenant_id in config.get('enabled_tenants', []):

        return True

    # Consistent bucket assignment — same tenant always gets same result

    bucket = int(sha256(f'{flag}:{tenant_id}'.encode()).hexdigest(), 16) % 100

    return bucket < int(config.get('enabled_pct', 0))

12.2 Flag Registry
Flag

Default %

Description

marg_erp_parser

10% → 100%

New PR parser for Marg ERP source system

whatsapp_mcp

0% → beta

WhatsApp Business MCP vendor chase

vector_notice_memory

100%

pgvector notice intelligence (stable)

ewaybill_gstin_check

25% → 100%

E-Way Bill blocked GSTIN scraper

read_replica_analytics

50% → 100%

Route trend queries to read replica

isd_task

0% → rollout

ISD_DISTRIBUTION_CHECK task

drc03_notice_type

10% → 100%

DRC-03 notice parser and drafter

13. MCP Integrations [NEW]
MCPs connect the core reconciliation engine to the tools CA firms already use daily. The core library has no MCP dependencies. MCPs are invoked by the API layer after job completion, and by the CA firm's workflow on-demand.

13.1 Excel Output MCP
# After reconciliation completes, Excel MCP creates formatted workbook

excel_mcp.create_workbook(

    sheets=[

        Sheet('Summary', summary_data),         # ITC totals, confidence

        Sheet('Match Results', match_results,   # Green/Red/Yellow coded

              conditional_formatting=True),

        Sheet('Vendor Risk', vendor_scores),    # Risk tier table

        Sheet('Action Items', action_items),    # Prioritised, with deadlines

    ],

    output_filename=f'GST_Reconciliation_{client}_{period}.xlsx'

)

13.2 Gmail + WhatsApp Vendor Chase MCPs
# Generates one message per IN_PR_NOT_2B vendor

for mismatch in result.task_result.match_results:

    if mismatch.match_status == MatchStatus.IN_PR_NOT_2B:

        msg = generate_vendor_chase_message(mismatch, language='hi')

        # Gmail for formal vendors

        if vendor.has_email:

            gmail_mcp.draft_email(to=vendor.email, subject=msg.subject,

                                  body=msg.email_body)

        # WhatsApp for small vendors (India-primary communication channel)

        if vendor.has_whatsapp:

            whatsapp_mcp.send_message(to=vendor.phone, body=msg.whatsapp_body)

13.3 Slack / Teams Alert MCP
# High-risk reconciliation results push to CA firm's Slack channel

slack_mcp.post_message(

    channel='#gst-alerts',

    text=f'''

    ⚠️ {client_name} — {period} reconciliation complete

    ITC at risk: ₹{itc_at_risk_inr}

    High-risk vendors: {vendor_list}

    Action required before {filing_deadline}

    '''

)

13.4 Tally Direct Fetch MCP
# Tally exposes a local XML API on port 9000

# MCP server runs on client's machine, eliminates manual export

tally_mcp.fetch_purchase_register(

    gstin='27AABCU9603R1ZX',

    period='032024',

    company_name='Sharma Pvt Ltd'

)

# Returns structured data — no manual Excel export needed

13.5 MCP Summary
MCP

Value

Effort

When

Excel output

Very High — CA firms live in Excel

2 days

v1

Gmail vendor chase

High — eliminates 900 emails/month

1 day

v1

WhatsApp vendor chase

Very High — India-primary channel

3 days

v1

Slack / Teams alerts

Medium — team workflow integration

1 day

v1

Tally direct fetch

Very High — eliminates manual export

1 week

v1 optional

Razorpay billing

High — commercial path

3 days

v1 commercial

GST Portal (GSP API)

Highest — full automation

Regulatory approval

v2

14. Background Intelligence Jobs [NEW]
The system is proactive. CA firms receive intelligence before they ask for it. All jobs run on Celery Beat — scheduled, not triggered by user action.

14.1 Pre-Reconciliation Alert (12th of Every Month)
@celery.task(name='pre_reconciliation_alert')

def pre_reconciliation_alert():

    # GSTR-1 deadline is 11th. On 12th, check vendor_risk_scores.

    # For every client of every tenant, find HIGH-risk vendors.

    # Send CA a heads-up before they start reconciliation.

    for tenant in active_tenants:

        for client in tenant.clients:

            high_risk = db.query(VendorRiskScore).filter(

                client_id=client.id,

                risk_tier='HIGH'

            ).all()

            if high_risk:

                fire_webhook(WebhookEventType.HIGH_RISK_DETECTED, {

                    'message': f'{len(high_risk)} vendors are known late filers.',

                    'vendors': [v.vendor_name for v in high_risk],

                    'context': 'Pre-reconciliation warning for this month'

                })

14.2 ITC Trend Report (1st of Every Month)
@celery.task(name='itc_trend_report')

def itc_trend_report():

    # For each client, compute:

    # - ITC recovery rate this month vs last 6 months

    # - Trend direction: improving / stable / deteriorating

    # - Which vendor is responsible for the change

    # Fire webhook with per-client summary

14.3 Notice Deadline Check (Daily)
@celery.task(name='notice_deadline_check')

def notice_deadline_check():

    today = date.today()

    upcoming = db.query(AnalysisJob).filter(

        task='notice_response',

        notice_deadline__lte=today + timedelta(days=7),

        notice_filed=False

    ).all()

    for job in upcoming:

        days_remaining = (job.notice_deadline - today).days

        urgency = 'URGENT' if days_remaining <= 3 else 'WARNING'

        fire_webhook(WebhookEventType.NOTICE_DEADLINE, {

            'notice_type': job.notice_type,

            'reference': job.notice_reference,

            'days_remaining': days_remaining,

            'urgency': urgency

        })

14.4 Nightly Cleanup Job
@celery.task(name='cleanup_expired_jobs')

def cleanup_expired_jobs():

    expired = db.query(AnalysisJob).filter(

        expires_at < datetime.utcnow(),

        status.in_(['complete', 'failed'])

    ).all()

    for job in expired:

        s3.delete_objects(job.input_files)

        db.delete(job)  # Cascades to usage_events

        # audit_events are NOT deleted — retained 3 years

14.5 Celery Beat Schedule
CELERYBEAT_SCHEDULE = {

    'pre-recon-alert':     {'task': 'pre_reconciliation_alert',

                           'schedule': crontab(day_of_month=12, hour=8)},

    'itc-trend-report':    {'task': 'itc_trend_report',

                           'schedule': crontab(day_of_month=1, hour=9)},

    'notice-deadlines':    {'task': 'notice_deadline_check',

                           'schedule': crontab(hour=8, minute=0)},

    'cleanup-expired':     {'task': 'cleanup_expired_jobs',

                           'schedule': crontab(hour=2, minute=0)},

}

15. Scalability Architecture — 100 Concurrent Users
15.1 Request Flow
Client → Nginx (SSL + rate limit) → FastAPI (auth + idempotency) → Redis Queue

                                                                          ↓

                                                   Celery Worker Pool (16 workers)

                                                                          ↓

                                                   gst_ia_core.run_analysis()

                                                                          ↓

                                  ┌───────────────────────────────────────┤

                           PostgreSQL (primary)           Redis (raw rows, status)

                                  │                        S3 (uploaded files)

                           PostgreSQL (replica)           pgvector (notice embeddings)

                           (analytics queries)

15.2 Concurrency Design
Parameter

Value

Reasoning

Concurrent users

100

Design target

Jobs/user/hour

5

Conservative CA firm usage

Peak jobs/hour

500

100 × 5

Avg job duration

20s

P50 for 500-invoice reconcile

Recommended workers

16

4× headroom + LLM latency variance

Memory/worker

200MB

InvoiceRecordRef pattern, no raw rows

Recommended server

8-core / 16GB

Single server handles full load

Horizontal scale trigger

CPU > 70% sustained

Add worker server, zero code change

15.3 Connection Pooling
# PostgreSQL primary — writes

write_engine = create_async_engine(PRIMARY_URL,

    pool_size=20, max_overflow=10,

    pool_timeout=30, pool_pre_ping=True)

# PostgreSQL replica — analytics reads [NEW]

read_engine = create_async_engine(REPLICA_URL,

    pool_size=10, max_overflow=5,

    pool_pre_ping=True)

# Redis pool — shared across all workers

redis_pool = ConnectionPool(max_connections=50,

    socket_timeout=5, retry_on_timeout=True)

15.4 Read Replica Routing [NEW]
# Analytics queries use replica — never block primary

REPLICA_QUERIES = [

    'get_vendor_trend',          # 6-month time-series

    'get_itc_trend_report',       # Monthly aggregation

    'get_client_dashboard',       # Multi-period summary

    'get_audit_export',           # Potentially large scan

]

async def query(query_name: str, params: dict):

    engine = read_engine if query_name in REPLICA_QUERIES else write_engine

    async with engine.connect() as conn:

        return await conn.execute(QUERIES[query_name], params)

15.5 Celery Job Queue
CELERY_CONFIG = {

    'task_acks_late': True,

    'task_reject_on_worker_lost': True,

    'worker_prefetch_multiplier': 1,

    'task_time_limit': 300,

    'task_soft_time_limit': 240,

    'task_max_retries': 3,

    'worker_max_memory_per_child': 300_000,  # 300MB — restart after

}

16. Security and Tenant Data Isolation
Three independent isolation layers. A bug at one layer cannot leak data across tenants.

16.1 PostgreSQL Row-Level Security
ALTER TABLE analysis_jobs    ENABLE ROW LEVEL SECURITY;

ALTER TABLE vendor_history   ENABLE ROW LEVEL SECURITY;

ALTER TABLE vendor_risk_scores ENABLE ROW LEVEL SECURITY;

ALTER TABLE notice_embeddings  ENABLE ROW LEVEL SECURITY;

ALTER TABLE audit_events     ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON analysis_jobs

    USING (tenant_id = current_setting('app.tenant_id')::uuid);

-- Same policy applied to all tables above

16.2 S3 File Isolation
# uploads/{tenant_id}/{client_id}/{job_id}/{sha256(filename)[:16]}

# Filenames hashed — no path traversal risk

16.3 Redis Key Namespacing
# raw:{tenant_id}:{job_id}:{record_id}     TTL=3600

# job:{tenant_id}:{job_id}:status           TTL=86400

# ratelimit:{tenant_id}:{window}             TTL=60

# feature_flag:{flag_name}                   (global)

# llm_cooldown:{model}                       (global)

16.4 Webhook Security
# Every webhook payload signed with HMAC-SHA256

def sign_webhook(payload: dict, secret: str) -> str:

    body = json.dumps(payload, separators=(',', ':'), sort_keys=True)

    return 'sha256=' + hmac.new(

        secret.encode(), body.encode(), hashlib.sha256).hexdigest()

16.5 File Upload Security
UPLOAD_CHECKS = [

    MaxFileSizeCheck(50 * 1024 * 1024),

    MagicBytesCheck(['xlsx','xls','csv','json','pdf']),

    EncryptionCheck(),

    XMLBombCheck(),

    JSONDepthCheck(max=10),

]

16.6 AES-256-GCM Field Encryption
Table

Encrypted Columns

analysis_jobs

result_json, file_references

notice_embeddings

drafted_response (contains client-specific legal text)

tenants

gstin, pan, contact_email

api_keys

key_hash only — plaintext never persisted

17. Database Schema
17.1 Core Tables
-- tenants, api_keys, analysis_jobs: unchanged from v2

-- vendor_history (permanent, grows monthly)

CREATE TABLE vendor_history (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id UUID NOT NULL,

    client_id UUID NOT NULL,

    vendor_gstin TEXT NOT NULL,

    vendor_name TEXT,

    period TEXT NOT NULL,

    invoices_in_pr INTEGER,

    invoices_in_2b INTEGER,

    itc_at_risk_inr NUMERIC(15,2),

    itc_matched_inr NUMERIC(15,2),

    filed_on_time BOOLEAN,

    match_rate_pct NUMERIC(5,2),

    created_at TIMESTAMPTZ DEFAULT now()

);

-- vendor_risk_scores (pre-computed, always current via CDC)

CREATE TABLE vendor_risk_scores (

    tenant_id UUID NOT NULL,

    client_id UUID NOT NULL,

    vendor_gstin TEXT NOT NULL,

    risk_tier TEXT NOT NULL,

    match_rate_pct NUMERIC(5,2),

    months_analysed INTEGER,

    total_itc_at_risk_inr NUMERIC(15,2),

    last_updated TIMESTAMPTZ DEFAULT now(),

    PRIMARY KEY (tenant_id, client_id, vendor_gstin)

);

-- webhooks (registered endpoints per tenant)

CREATE TABLE webhooks (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,

    url TEXT NOT NULL,

    secret_hash TEXT NOT NULL,

    events TEXT[] NOT NULL,

    is_active BOOLEAN DEFAULT true,

    created_at TIMESTAMPTZ DEFAULT now()

);

-- audit_events (append-only, 3-year retention)

CREATE TABLE audit_events (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id UUID NOT NULL,

    client_id UUID,

    actor_id UUID NOT NULL,

    event_type TEXT NOT NULL,

    entity_type TEXT,

    entity_id UUID,

    event_data JSONB NOT NULL,

    ip_address INET,

    created_at TIMESTAMPTZ DEFAULT now()

) PARTITION BY RANGE (created_at);

CREATE RULE no_update_audit AS ON UPDATE TO audit_events DO INSTEAD NOTHING;

CREATE RULE no_delete_audit AS ON DELETE TO audit_events DO INSTEAD NOTHING;

-- notice_embeddings (pgvector)

CREATE TABLE notice_embeddings (

    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id UUID NOT NULL,

    job_id UUID NOT NULL,

    notice_type TEXT NOT NULL,

    discrepancy_text TEXT NOT NULL,

    issuing_zone TEXT,

    embedding vector(768) NOT NULL,

    drafted_response TEXT NOT NULL,

    outcome TEXT DEFAULT 'pending',

    created_at TIMESTAMPTZ DEFAULT now()

);

17.2 Indexes
CREATE INDEX idx_jobs_tenant_created ON analysis_jobs(tenant_id, created_at DESC);

CREATE INDEX idx_jobs_expires        ON analysis_jobs(expires_at)

    WHERE status IN ('complete','failed');

CREATE INDEX idx_vh_client_vendor    ON vendor_history(client_id, vendor_gstin, period);

CREATE INDEX idx_audit_tenant        ON audit_events(tenant_id, created_at DESC);

CREATE INDEX idx_notice_emb          ON notice_embeddings

    USING ivfflat (embedding vector_cosine_ops) WITH (lists=100);

18. Memory Management
18.1 Per-Job Memory Budget
Component

Peak RAM

Notes

GSTR-2B records (10k)

~40MB

InvoiceRecord without raw row

PR records (10k)

~40MB

Same

Match results (10k)

~20MB

InvoiceRecordRef only

Vendor risk records

<1MB

Max ~500 vendors

LangGraph state

<5MB

JSON-serialised

LLM prompt + response

<1MB

Text only

Notice embedding

<1MB

768-dim float32 vector

Total peak per job

~108MB

Well within 200MB worker budget

18.2 Control Mechanisms
raw_source_key pattern: InvoiceRecord has no raw_source_row. After parsing, raw rows zlib-compressed to Redis (TTL=1h). ~40% object size reduction.
Streaming Excel parse: openpyxl read_only=True. 50MB file: peak RAM drops from ~80MB to ~8MB.
Generator matching: MatchResult objects yielded one at a time. PR and 2B records not held simultaneously after their pass completes.
Worker memory limit: max_memory_per_child=300,000 (300MB). Worker restarts after current job. Job never interrupted.
19. LLM Router — Redis-Backed Fallback Chain
Priority

Model

Role

Activates When

1

gemini-2.5-pro

Primary

Every LLM call

2

gemini-2.5-flash

First fallback

Pro rate-limited

3

gemini-2.5-flash-lite

Second fallback

Flash rate-limited

4

qwen2.5-coder:7b (Ollama)

Last resort

All cloud tiers exhausted

LLM called in exactly two places: Drafter (notice response) and Analyst (plain-English synthesis). Maximum 2 LLM calls per job. LLM cooldown is Redis-backed and shared across all 16 workers.

20. Observability
20.1 Structured Logging
{"event":"job_received","correlation_id":"req_x1","tenant_id":"t_abc","task":"reconcile"}

{"event":"input_validation_complete","correlation_id":"req_x1","duration_ms":92}

{"event":"idempotency_check","correlation_id":"req_x1","deduplicated":false}

{"event":"parser_complete","correlation_id":"req_x1","parser":"gstr2b_parser","records":347,"schema_version":"v3.0","duration_ms":380}

{"event":"raw_rows_stored","correlation_id":"req_x1","keys_written":709,"ttl":3600}

{"event":"reconciler_complete","correlation_id":"req_x1","matched":312,"in_pr_not_2b":18,"itc_safe":"284120.00","itc_at_risk":"84320.00","duration_ms":1240}

{"event":"cdc_trigger_fired","vendor_gstin":"29AABCT1332L","old_tier":"LOW","new_tier":"HIGH"}

{"event":"webhook_fired","event_type":"job.completed","url_hash":"a3f8...","attempt":1}

{"event":"audit_written","event_type":"job.completed","entity_id":"job_uuid"}

{"event":"job_complete","correlation_id":"req_x1","status":"complete","total_ms":5820}

20.2 Prometheus Metrics
gst_ia_jobs_total{task, status, tenant_plan}

gst_ia_job_duration_seconds{task, status}

gst_ia_invoices_processed_total{task}

gst_ia_llm_calls_total{model, node, fell_back}

gst_ia_webhook_deliveries_total{event_type, status}

gst_ia_audit_events_written_total{event_type}

gst_ia_cdc_triggers_total

gst_ia_vector_queries_total{notice_type}

gst_ia_feature_flag_evaluations_total{flag, result}

gst_ia_queue_depth

gst_ia_worker_memory_bytes

20.3 Critical Alerts
Alert

Condition

Severity

Queue depth high

depth > 50 for 5 min

Warning

Job failure rate high

failure_rate > 5% over 10 min

Critical

All LLMs exhausted

ALL_LLMS_EXHAUSTED > 0

Critical

Webhook failure rate

webhook failures > 10% over 1 hour

Warning

CDC trigger lag

cdc_trigger_lag > 30s

Warning

Worker memory high

memory > 280MB

Warning

P95 duration high

P95 > 60s for 15 min

Warning

Tenant isolation violation

TENANT_ISOLATION_VIOLATION > 0

Critical — security incident

21. Project Structure
gst-ia/

├── docker-compose.yml          # API + workers + PG + Redis + Nginx + MinIO + pgvector

├── docker-compose.dev.yml

├── Makefile                    # make dev / make test / make migrate / make deploy

├── pyproject.toml

├── .env.example

│

├── src/

│   ├── gst_ia_core/            # Pure library — no web, no DB, no queue

│   │   ├── __init__.py

│   │   ├── runner.py

│   │   ├── config.py

│   │   ├── graph.py            # LangGraph — compiled once at import

│   │   ├── state.py

│   │   ├── llm_router.py       # Redis-backed cooldown

│   │   ├── models/

│   │   │   ├── request.py

│   │   │   ├── response.py     # Discriminated union

│   │   │   ├── invoice.py

│   │   │   ├── notice.py

│   │   │   ├── vendor.py

│   │   │   ├── webhook.py      # WebhookEvent, WebhookEventType [NEW]

│   │   │   ├── audit.py        # AuditEvent [NEW]

│   │   │   └── task_results.py

│   │   ├── validation/

│   │   │   ├── input_validator.py

│   │   │   ├── file_type_sniffer.py

│   │   │   └── upload_security.py

│   │   ├── agents/

│   │   │   ├── input_validator_node.py

│   │   │   ├── planner.py

│   │   │   ├── extractor.py

│   │   │   ├── reconciler.py

│   │   │   ├── drafter.py      # Stores embedding after draft

│   │   │   ├── analyst.py

│   │   │   ├── result_builder.py

│   │   │   └── graceful_failure.py

│   │   ├── prompts/

│   │   │   ├── drafter_prompts.py   # 6 prompts, with few-shot examples

│   │   │   └── analyst_prompts.py   # 9 prompts

│   │   ├── parsers/

│   │   │   ├── base.py

│   │   │   ├── gstr2b_parser.py

│   │   │   ├── pr_parser.py

│   │   │   ├── gstr1_parser.py

│   │   │   ├── gstr3b_parser.py

│   │   │   └── notice_pdf_parser.py

│   │   └── matching/

│   │       ├── engine.py

│   │       ├── normaliser.py

│   │       ├── gstin_validator.py

│   │       ├── fuzzy_matcher.py

│   │       ├── vendor_scorer.py

│   │       └── rcm_calculator.py

│   │

│   ├── gst_ia_api/

│   │   ├── main.py

│   │   ├── auth.py

│   │   ├── rate_limiter.py

│   │   ├── storage.py

│   │   ├── encryption.py

│   │   ├── idempotency.py      # [NEW]

│   │   ├── webhook_delivery.py # [NEW]

│   │   ├── feature_flags.py    # [NEW]

│   │   ├── vector_store.py     # [NEW]

│   │   ├── audit_logger.py     # [NEW]

│   │   ├── mcp/                # [NEW]

│   │   │   ├── excel_mcp.py

│   │   │   ├── gmail_mcp.py

│   │   │   ├── whatsapp_mcp.py

│   │   │   ├── slack_mcp.py

│   │   │   └── tally_mcp.py

│   │   ├── routers/

│   │   │   ├── jobs.py

│   │   │   ├── uploads.py

│   │   │   ├── webhooks.py     # [NEW]

│   │   │   ├── audit.py        # [NEW]

│   │   │   └── tenants.py

│   │   └── db/

│   │       ├── models.py

│   │       ├── session.py      # Primary + replica routing [NEW]

│   │       └── migrations/

│   │

│   └── gst_ia_worker/

│       ├── tasks.py

│       ├── celery_app.py

│       ├── background_jobs.py  # [NEW] Pre-recon, ITC trend, notice check

│       └── cleanup.py

│

├── tests/

│   ├── unit/

│   │   ├── matching/

│   │   ├── parsers/

│   │   ├── test_input_validator.py

│   │   ├── test_llm_router.py

│   │   ├── test_idempotency.py    # [NEW]

│   │   ├── test_webhook.py        # [NEW]

│   │   ├── test_feature_flags.py  # [NEW]

│   │   └── test_cdc_trigger.py    # [NEW]

│   ├── integration/

│   │   ├── test_all_9_task_paths.py

│   │   ├── test_all_6_notice_types.py

│   │   ├── test_unsupported_13_reasons.py

│   │   ├── test_tenant_isolation.py

│   │   ├── test_webhook_delivery.py  # [NEW]

│   │   ├── test_audit_log.py         # [NEW]

│   │   └── test_vector_retrieval.py  # [NEW]

│   ├── load/

│   │   └── test_100_concurrent.py

│   └── fixtures/

│       ├── gstr2b/ · purchase_registers/ · notices/ · golden_outputs/

│

├── infra/

│   ├── nginx/nginx.conf

│   ├── postgres/init.sql        # RLS, CDC trigger, partitions, indexes

│   ├── prometheus/              # Alert rules + Grafana dashboard

│   └── pgvector/setup.sql       # vector extension + ivfflat index

│

└── docs/

    ├── public_api.md

    ├── matching_engine.md

    ├── error_codes.md

    ├── security.md

    ├── webhooks.md               # [NEW]

    ├── audit_log.md              # [NEW]

    ├── mcp_integrations.md       # [NEW]

    └── deployment.md

22. Technology Stack
Component

Technology

Why

Orchestration

LangGraph 0.2.x

Stateful graph, compiled once at import

Primary LLM

Gemini 2.5 Pro

Free tier, strong structured JSON output

LLM Fallbacks

Flash → Flash-Lite → Ollama Qwen2.5

Same key, tiered cost, local last resort

Excel parsing

openpyxl read_only=True + pandas

Streaming — no large-file OOM

PDF parsing

pdfplumber + pytesseract + opencv-python

Digital first; OCR for scanned notices

Fuzzy matching

rapidfuzz

10–100x faster than fuzzywuzzy at 10k invoices

INR arithmetic

Python Decimal

Never float

Date parsing

python-dateutil + custom serial parser

All Indian formats + Excel serial dates

API framework

FastAPI + uvicorn

Async, native Pydantic v2

Job queue

Celery + Redis broker

acks_late — no job lost on worker crash

Scheduler

Celery Beat

Background intelligence jobs

Database

PostgreSQL 15 + SQLAlchemy async

RLS, JSONB, async pool, CDC triggers

Vector DB

pgvector (same PG instance)

Notice embeddings — no extra infra

Migrations

Alembic

Schema version control

Cache

Redis 7

LLM cooldown, raw rows TTL, rate limits, feature flags

File storage

S3-compatible (MinIO self-hosted)

Tenant-isolated paths

Encryption

cryptography AES-256-GCM

Field-level for sensitive columns

Validation

Pydantic v2

All inputs, outputs, state

Logging

structlog

JSON + correlation_id + tenant_id

Metrics

prometheus-client

Expose /metrics, Grafana dashboard

Config

pydantic-settings

12-factor, secrets from vault in prod

Containers

Docker + Docker Compose

One-command full-stack startup

Testing

pytest + pytest-asyncio + respx + Locust

Unit, integration, security, load

E-Way Bill check

Single HTTP GET (official public endpoint)

GSTIN blocked status — only scraping

23. Configuration
class GSTIASettings(BaseSettings):

    model_config = SettingsConfigDict(env_prefix='GSTIA_', env_file='.env')

    # LLM

    google_api_key: Optional[str] = None

    ollama_base_url: str = 'http://localhost:11434'

    enable_ollama_fallback: bool = True

    # Database

    database_url: str

    database_url_replica: Optional[str] = None  # Read replica [NEW]

    db_pool_size: int = 20

    db_max_overflow: int = 10

    # Redis

    redis_url: str = 'redis://localhost:6379/0'

    redis_max_connections: int = 50

    raw_row_ttl_seconds: int = 3600

    # Storage

    s3_bucket: str = 'gst-ia-files'

    s3_endpoint_url: Optional[str] = None

    file_retention_days: int = 30

    audit_retention_years: int = 3   # Regulatory requirement

    # Matching

    fuzzy_invoice_threshold: int = 90

    probable_match_threshold: int = 85

    probable_match_date_window_days: int = 45

    amount_tolerance_inr: Decimal = Decimal('1.00')

    # Memory

    max_invoices_default: int = 10_000

    max_invoices_hard_ceiling: int = 50_000

    worker_memory_limit_mb: int = 300

    # Webhooks [NEW]

    webhook_timeout_s: int = 10

    webhook_max_retries: int = 3

    webhook_retry_delays: list[int] = [30, 120, 300]

    high_risk_alert_threshold_inr: Decimal = Decimal('50000')

    # Vector DB [NEW]

    vector_embedding_model: str = 'models/text-embedding-004'

    vector_embedding_dim: int = 768

    notice_similarity_top_k: int = 3

    # Timeouts

    validator_timeout_s: int = 5

    parser_timeout_s: int = 15

    extractor_total_timeout_s: int = 45

    llm_timeout_s: int = 30

    job_hard_timeout_s: int = 300

    # Security

    jwt_secret_key: str

    jwt_algorithm: str = 'HS256'

    encryption_key: str

    max_upload_size_bytes: int = 50 * 1024 * 1024

    # Logging

    log_level: str = 'INFO'

    log_json: bool = True

24. Testing Strategy
24.1 Matching Engine — 14 Scenario Tests
Scenario

Expected Status

All three key fields exact

MATCHED

INV-001 vs INV/001, GSTIN+date exact

FUZZY_MATCH

87% InvNo, GSTIN exact, amount within ₹1, date within 30d

PROBABLE_MATCH

87% InvNo, GSTIN exact, amount within ₹1, date 50d apart

IN_PR_NOT_2B

Recurring invoice: INV-045 vs INV-054, same GSTIN/amount

IN_PR_NOT_2B

GSTIN fails checksum

GSTIN_INVALID

Same invoice number in PR twice

DUPLICATE_IN_PR

In 2B not in PR

IN_2B_NOT_PR

Amount mismatch ₹18k difference

AMOUNT_MISMATCH

rchrg=Y in GSTR-2B

REVERSE_CHARGE

itcavl=N in GSTR-2B

ITC_BLOCKED

elgblitc < total_tax

PARTIAL_ITC

diffprcnt present

DIFF_PERCENT

Date mismatch, all else exact

DATE_MISMATCH

24.2 New Component Tests [NEW]
Idempotency: Same files + same client + same period → single job created. Second submission returns existing job_id. After 24h window → new job created.
Webhook delivery: Job completion fires webhook. HMAC-SHA256 signature verifiable. Retry fires on 4xx/5xx response. All retries exhausted → WEBHOOK_DELIVERY_FAILED logged.
Audit log immutability: UPDATE and DELETE SQL on audit_events produce no effect (rule tested). All 15 event types have coverage tests.
CDC trigger: Insert to vendor_history fires trigger. vendor_risk_scores updated within 100ms. Risk tier change fires webhook.
Vector retrieval: Notice embedding stored after draft. Similar notice retrieved on next similar input. Outcome feedback updates outcome field.
Feature flags: Enabled tenant always gets feature. Bucket assignment is consistent across calls. 0% flag never enabled. 100% flag always enabled.
MCP integration mocks: Excel MCP produces 4-sheet workbook. Gmail MCP drafts one email per IN_PR_NOT_2B vendor. Slack MCP posts to correct channel.
24.3 Tenant Isolation Tests
Tenant A's job ID unreachable by Tenant B → 403
Tenant A's S3 file unreachable by Tenant B → 403
Direct DB query with Tenant B context returns 0 rows for Tenant A jobs
Redis raw row key for Tenant A inaccessible in Tenant B context
Webhook only fires to the tenant that owns the job
Audit export only returns events for the requesting tenant
24.4 Required Coverage
Test Area

Required

Unit test line coverage

≥ 85%

Matching engine — all 14 MatchStatus variants

100%

InputValidator — all 13 unsupported sub-reasons

100%

PR parser — all 8 source systems

100% happy-path

GSTR-2B parser — v1, v2, v3 schemas

100%

Notice parser — all 6 types + OCR

100%

All 29 error codes

100% triggered by tests

Tenant isolation — all 6 scenarios

100% pass

Idempotency — 3 scenarios

100% pass

Audit log — all 15 event types

100% coverage

CDC trigger — tier change + webhook fire

100% pass

Load test — 100 concurrent users

P95 < 60s, 0% error rate

25. Implementation Phases — 110-Day Timeline
Phase

What

Days

Done When

1 — Foundation

All Pydantic models, discriminated union, 9 tasks, 13 sub-reasons, 29 error codes, WebhookEvent, AuditEvent schemas

1–5

Models importable, schema tests pass, no dict output anywhere

2 — GSTIN + Normaliser

gstin_validator.py (37 states), normaliser (all date formats + Excel serial)

6–9

200+ GSTIN tests pass, all Indian date formats parse correctly

3 — GSTR-2B Parser

v1/v2/v3 schema detection, all supply types, all 4 ITC fields

10–14

Three schemas parse, rchrg/elgblitc/diffprcnt all captured

4 — PR Parser

8 source systems, streaming mode, fuzzy column detection, BOM stripping

15–27

60+ fixture files parse, streaming confirmed on 50MB file

5 — Notice PDF Parser

6 notice types, type-specific extraction, OCR fallback, completeness check

28–37

All 6 types parse, scanned PDF OCR produces valid NoticeRecord

6 — Other Parsers

gstr1_parser, gstr3b_parser

38–40

GSTR-1 and GSTR-3B parse for all supply types

7 — Matching Engine

Three-pass with fixes, all 13 MatchStatus, RCM path, vendor scorer

41–47

All 14 scenario tests pass, zero float arithmetic

8 — Security + Upload

InputValidator, upload_security, magic bytes, encryption detection

48–51

All 13 sub-reasons testable, XML bomb rejected

9 — LLM Router

Redis-backed cooldown, 4 fallback tiers

52–54

Cooldown shared across simulated workers

10 — Agents

All 9 agents, Drafter (6 prompts + vector store), Analyst (9 prompts)

55–66

All 9 task types have happy-path integration test

11 — Graph Wiring

LangGraph assembly, all conditional edges

67–70

Graph compiles once, all paths end-to-end tested

12 — Idempotency [NEW]

Hash-based deduplication, 24h window, audit logging

71–73

3 idempotency scenarios all pass

13 — Webhooks [NEW]

Registration, delivery, retry, HMAC signing, high-risk auto-alert

74–77

Webhook fires on job completion, signature verifiable, retries work

14 — Audit Log [NEW]

Append-only table, 15 event types, export API, immutability rules

78–80

All 15 event types covered, UPDATE/DELETE blocked

15 — CDC + Vector DB [NEW]

CDC trigger, vendor_risk_scores, pgvector extension, notice embeddings

81–85

CDC updates within 100ms, vector retrieval returns similar notices

16 — Feature Flags + MCPs [NEW]

Redis flags, 5 MCP integrations, Tally direct fetch

86–91

Flags consistent across calls, Excel/Gmail/Slack MCPs work

17 — Background Jobs [NEW]

Celery Beat schedule, 4 jobs, notice deadline check

92–95

All 4 scheduled jobs fire and produce correct output

18 — API + Worker + DB

FastAPI, Celery, PostgreSQL with all tables, RLS, Docker Compose

96–100

docker-compose up → POST /jobs → result in < 60s

19 — Security Layer

JWT, per-tenant rate limiting, field encryption, tenant isolation

101–104

All 6 isolation tests pass, rate limits enforced

20 — Observability

structlog, Prometheus (all new metrics), alerting, Grafana

105–107

All metrics exposed, alerts fire on simulated conditions

21 — Hardening

Load test 100 users, 100-file accuracy test, P95 target

108–110

Load test passes, reconciliation accuracy ≥ 99%

26. Definition of Done for v1.0
Library Core
pip install gst-ia-core from clean venv on Python 3.11 and 3.12
run_analysis() returns valid typed result for all 9 task types
task_result is never dict — always typed Pydantic model
No float arithmetic in matching or ITC computation
All 8 PR source systems parse without error
All 3 GSTR-2B schema versions parse, all 4 ITC fields captured
All 6 notice types parse (digital and OCR)
All 14 MatchStatus variants tested
All 13 unsupported sub-reasons tested
Reconciliation accuracy ≥ 99% on 100-file golden output set
Infrastructure
docker-compose up starts full stack in < 60 seconds
POST /jobs → result in < 60s P95 under load test
Load test: 100 concurrent users, 0% error rate, P95 < 60s
task_acks_late confirmed: job re-queued if worker dies mid-run
New Architecture Components [NEW]
Webhooks fire within 5 seconds of job completion
HMAC-SHA256 signature verifiable by receiver
Duplicate job submission returns existing job_id, not a new job
Audit log: all 15 event types written, UPDATE/DELETE blocked by rule
CDC trigger: vendor_risk_scores updated within 100ms of reconciliation
Vector DB: similar notices retrieved with cosine similarity > 0.8
Feature flags: consistent bucket assignment confirmed across 1000 evaluations
All 5 MCPs produce correct output with mocked external services
All 4 background jobs fire on schedule in test environment
Read replica routing confirmed: analytics queries never hit primary
Security
All 6 tenant isolation tests pass
JWT enforced on every endpoint
Per-tenant rate limits enforced across all three plans
Sensitive DB fields encrypted at rest
Webhook HMAC signing enforced, unsigned webhooks rejected by test receiver
Observability and Quality
All Prometheus metrics exposed including new webhook/CDC/vector metrics
Unit coverage ≥ 85%, all 29 error codes have test coverage
CI green on main for all PRs
README: one-command setup, first job in 5 minutes
Output Accuracy and Confidence [NEW]
Layer 1 structural validator runs on every LLM output — zero silent failures
Layer 2 data consistency checker catches narrative-vs-number mismatches
Layer 3 independent reviewer uses different model and temperature=0.7
Confidence score computed from 5 deterministic factors — LLM never self-reports confidence
Mandatory disclaimer present in every response and every Excel export — non-removable
LOW confidence warning fires when score < 55 — non-removable
Temperature 0.1 for primary, 0.7 for reviewer — hardcoded
Prompt rotation pool of 3 variants per task type confirmed working
Data-presence assertion catches generic summaries not referencing actual data
output_feedback table created and feedback loop tested
Notice response: section completeness score ≥ 0.8 required for HIGH confidence
27. Output Accuracy, Confidence Scoring, and Liability Architecture [NEW]
This section governs the most important design constraint in the entire system: the accuracy of what is shown to the CA and their client, and the legal and operational protections around it. A wrong reconciliation number that a CA files on is worse than no tool at all.

27.1 The Four Failure Modes and Their Mitigations
Failure Mode

What It Looks Like

Mitigation

Hallucinated numbers

LLM invents an ITC figure not matching reconciler output

Pre-computed figures injected as strings — LLM cannot generate amounts, only describe them

Overconfident wrong narrative

LLM says 'all clear' when 18 invoices are unmatched

Cross-validation: narrative cross-checked against structured output automatically

Incomplete notice response

Legally required section absent from drafted response

Section presence validator + independent section completeness scorer

Model drift / pattern convergence

LLM produces templated output ignoring actual data

Temperature randomisation + multi-model cross-check + data-presence assertion

27.2 The Three-Layer Output Verification Pipeline
Every LLM output — both Analyst summaries and Drafter notice responses — passes through three independent verification layers before reaching the CA. No output is returned to the user that has not cleared all three.

LLM output

    ↓

Layer 1 — Structural validator     (deterministic Python)

    ↓

Layer 2 — Data consistency checker (deterministic Python)

    ↓

Layer 3 — Independent LLM reviewer (different model, different prompt)

    ↓

Confidence scorer

    ↓

Output with confidence score + disclaimer + CA review flag

27.3 Layer 1 — Structural Validator (Deterministic Python)
Runs in <100ms. Pure Python. No LLM. Checks the shape and presence of required content.

For Analyst summaries: 

Summary is 2–6 sentences (not a single line, not a wall of text)
action_items list is non-empty and contains between 1–7 items
confidence_level is one of: low / medium / high
No INR figures present in summary that differ from reconciler output by more than ₹1
Summary does not contain phrases that contradict structured output (checked via keyword matching: 'no issues' when in_pr_not_2b_count > 0, 'all matched' when matched_count < total, 'fully recovered' when itc_at_risk > 0)
For Drafter notice responses: 

All required sections for that notice type are present (see Section 5.4)
Reference number from NoticeRecord appears in the response
Response deadline appears in the response
No amounts in the response exceed demand_amount_inr by more than 10%
Response length is within 200–2000 words (not a stub, not a novel)
If structural validation fails: LLM is re-invoked once with a repair prompt. If repair also fails: output is returned with confidence_level='low', validation_failed=True, and a mandatory CA review flag. The job is never silently dropped.

27.4 Layer 2 — Data Consistency Checker (Deterministic Python)
Checks that the narrative produced by the LLM is consistent with the numbers produced by the Reconciler. These are pure arithmetic checks — no LLM involved.

class DataConsistencyChecker:

    def check_analyst_output(

        self,

        analyst_output: AnalystOutput,

        reconciler_output: ReconcileResult,

    ) -> ConsistencyResult:

        checks = [

            # 1. INR figures in summary match reconciler to ₹1

            self._check_inr_figures(analyst_output.summary,

                                    reconciler_output.itc_at_risk_inr),

            # 2. Counts in summary match reconciler

            self._check_counts(analyst_output.summary,

                               reconciler_output.in_pr_not_2b_count),

            # 3. Risk direction consistent

            # If itc_at_risk > 1 lakh, summary must not use low-urgency language

            self._check_urgency_calibration(

                analyst_output.summary,

                reconciler_output.itc_at_risk_inr),

            # 4. Action items reference actual mismatched vendors

            self._check_vendor_names_present(

                analyst_output.action_items,

                reconciler_output.vendor_summary),

            # 5. Confidence level calibration

            # HIGH confidence only allowed when match_rate > 95%

            # LOW confidence required when probable_match_count > 10%

            self._check_confidence_calibration(

                analyst_output.confidence_level,

                reconciler_output),

        ]

        failed = [c for c in checks if not c.passed]

        return ConsistencyResult(

            passed=len(failed) == 0,

            failed_checks=failed,

            consistency_score=len(checks) - len(failed)) / len(checks)

        )

27.5 Layer 3 — Independent LLM Reviewer (Anti-Drift)
This is the direct answer to 'the LLM should not start learning the same output.' A second, independent LLM call reviews the first output against the raw data. It uses a different model tier, a different temperature, and a completely different prompt framing.

def llm_review_output(

    primary_output: str,

    reconciler_data: dict,

    task_type: TaskType,

) -> ReviewResult:

    # Always use a DIFFERENT model than the primary

    # Primary used Pro → Reviewer uses Flash

    # Primary used Flash → Reviewer uses Pro

    reviewer_model = get_reviewer_model(primary_model_used)

    # High temperature = reviewer less likely to agree with primary

    # just because it 'sounds right'

    response = llm_router.invoke(

        model=reviewer_model,

        temperature=0.7,   # Primary always uses 0.1 (deterministic)

        messages=[{

            'role': 'user',

            'content': REVIEWER_PROMPT.format(

                primary_output=primary_output,

                actual_data=reconciler_data,

                task_type=task_type

            )

        }]

    )

    return ReviewResult.model_validate_json(response.content)

REVIEWER_PROMPT = '''

You are a GST compliance auditor reviewing an AI-generated analysis.

The AI produced this output:

{primary_output}

The actual computed data is:

{actual_data}

Your job: find any inconsistency between the output and the data.

Be skeptical. Assume the output may be wrong.

Check:

1. Are any INR figures in the output inconsistent with the data?

2. Are any counts (number of invoices, vendors) wrong?

3. Does the urgency level match the actual risk amount?

4. Are there mismatches that the output downplays or ignores?

5. Would a CA acting on this output alone make a wrong decision?

Output JSON only:

{

  "review_passed": bool,

  "issues_found": list[str],

  "corrected_confidence_level": "low" | "medium" | "high",

  "reviewer_notes": str

}

'''

What happens on reviewer disagreement: If reviewer flags issues, the system does NOT automatically re-generate. Instead: the original output is returned with the reviewer's notes appended, confidence_level overridden to the reviewer's assessment, and requires_ca_review=True forced to True. The CA sees both the analysis and the reviewer's concerns. This is deliberate — the CA is the final authority, not the system.

27.6 Temperature and Prompt Variation (Anti-Pattern-Convergence)
LLMs converge toward familiar patterns when called repeatedly with similar inputs. A system that reconciles 200 clients per month will start producing templated summaries that don't reflect the specific data in front of them. Three mechanisms prevent this:

Temperature schedule: Primary Analyst uses temperature=0.1 for factual accuracy. Reviewer uses temperature=0.7 to challenge the primary. These are hardcoded — not configurable by tenants.
Prompt variation pool: Each task type has 3 prompt variants that are rotated randomly per call. Same instruction, different framing. Prevents the LLM from pattern-matching on the prompt structure rather than the data.
Data-presence assertion: Before passing data to the LLM, the system asserts that key specific values (top vendor name, exact ITC figure, period) appear in the output. If the output doesn't reference the specific vendor that caused the highest risk, it is flagged — the LLM may be producing a generic summary rather than engaging with the actual data.
def assert_data_presence(output: str, reconciler_data: dict) -> list[str]:

    missing = []

    top_vendor = reconciler_data['vendor_summary'][0]['vendor_name']

    if top_vendor and top_vendor.lower() not in output.lower():

        missing.append(f'Top risk vendor ({top_vendor}) not mentioned')

    period = reconciler_data['period']

    if period not in output:

        missing.append(f'Period ({period}) not referenced')

    return missing  # Non-empty → confidence reduced

27.7 Confidence Score — Computation
The confidence_level field is not set by the LLM. It is computed deterministically from five factors and then potentially overridden downward by the reviewer. The LLM never sets its own confidence.

def compute_confidence_score(

    reconciler_output: ReconcileResult,

    layer1_result: ValidationResult,

    layer2_result: ConsistencyResult,

    layer3_result: ReviewResult,

    data_presence_issues: list[str],

) -> tuple[Confidence, ConfidenceBreakdown]:

    score = 100  # Start at 100, deduct for issues

    # Matching quality

    match_rate = reconciler_output.matched_count / reconciler_output.total_pr_invoices

    if match_rate < 0.70: score -= 30

    elif match_rate < 0.85: score -= 15

    elif match_rate < 0.95: score -= 5

    # Probable matches (unconfirmed ITC)

    probable_pct = reconciler_output.probable_match_count / max(reconciler_output.total_pr_invoices, 1)

    if probable_pct > 0.10: score -= 20

    elif probable_pct > 0.05: score -= 10

    # Validation layers

    if not layer1_result.passed: score -= 25

    score -= int((1 - layer2_result.consistency_score) * 20)

    if not layer3_result.review_passed: score -= 20

    # Data presence

    score -= len(data_presence_issues) * 5

    # Parse warnings (partial data)

    score -= len(reconciler_output.parsing_warnings) * 3

    # Map to tier

    if score >= 80: confidence = Confidence.HIGH

    elif score >= 55: confidence = Confidence.MEDIUM

    else: confidence = Confidence.LOW

    return confidence, ConfidenceBreakdown(

        score=score,

        match_rate_pct=match_rate * 100,

        probable_match_pct=probable_pct * 100,

        layer1_passed=layer1_result.passed,

        layer2_score=layer2_result.consistency_score,

        layer3_passed=layer3_result.review_passed,

        data_presence_issues=data_presence_issues

    )

27.8 The Mandatory Disclaimer — Hardcoded, Non-Configurable
Every response carries a disclaimer. It cannot be removed, hidden, or shortened by any configuration, tenant preference, or API flag. It is injected by BuildResult after all verification layers — never by the LLM.

MANDATORY_DISCLAIMER = (

    'This analysis was generated by GST-IA, an AI tool. '

    'All figures are derived from your uploaded documents using deterministic matching logic. '

    'The plain-English summary was generated by a large language model '

    'and has been automatically cross-checked for consistency. '

    'This is not tax advice. Do not file returns or respond to notices '

    'solely on the basis of this output without review by a qualified CA. '

    'GST-IA accepts no liability for filing decisions made based on this analysis.'

)

Additionally, when confidence_level is LOW or requires_ca_review is True, a second, more prominent warning is added:

LOW_CONFIDENCE_WARNING = (

    '⚠ This result has a low confidence score. '

    'The automated reviewer identified potential issues (see reviewer_notes). '

    'Manual verification is strongly recommended before any filing action.'

)

27.9 The ConfidenceBreakdown in Every Response
The CA sees not just a confidence level but the full breakdown of why it was assigned. This is transparency that builds trust — they understand the machine, not just its verdict.

class ConfidenceBreakdown(BaseModel):

    score: int                      # 0–100 before tier mapping

    match_rate_pct: Decimal         # % of invoices matched

    probable_match_pct: Decimal     # % needing human confirmation

    layer1_passed: bool             # Structural validation

    layer2_score: Decimal           # 0.0–1.0 data consistency

    layer3_passed: bool             # Independent reviewer

    data_presence_issues: list[str] # Specific data missing from summary

    reviewer_notes: Optional[str]   # Reviewer's specific concerns

    requires_ca_review: bool        # True if any layer failed

27.10 Updated AnalysisResult — Accuracy Fields Added
class AnalysisResult(BaseModel):

    # ... all existing fields ...

    # Accuracy and confidence [NEW]

    confidence_level: Confidence            # LOW/MEDIUM/HIGH — computed, not LLM-set

    confidence_breakdown: ConfidenceBreakdown

    requires_ca_review: bool                # True if any verification layer flagged

    reviewer_notes: Optional[str]           # Independent reviewer's concerns

    layer1_validation_passed: bool

    layer2_consistency_score: Decimal       # 0.0–1.0

    layer3_review_passed: bool

    disclaimer: str                         # Always present, always the full text

    low_confidence_warning: Optional[str]   # Present only when confidence is LOW

27.11 What the CA Actually Sees
The UI and API response are designed so the CA cannot miss the confidence signal. The structure is:

Component

Where

Removable?

Confidence level badge (HIGH/MEDIUM/LOW)

Top of every result, before summary

No

Confidence score breakdown

Expandable below badge

No

⚠ Warning banner for LOW confidence

Replaces badge, full-width, red

No

Reviewer notes (when present)

Below summary, collapsible

No

Requires CA review flag

Next to every action item when True

No

Mandatory disclaimer

Bottom of every result

No

'This is AI-generated' label

Every page of Excel export

No

Audit log entry for result viewed

Background, invisible to CA

No

27.12 Notice Response — Additional Accuracy Layer
Notice responses carry higher legal stakes than reconciliation summaries. An additional check runs specifically for notice outputs:

Legal section completeness score: Each required section is scored 0–2 (0=absent, 1=present but thin, 2=present and substantive). Total score / max score = section_completeness_score. Anything below 0.8 forces confidence to LOW regardless of other factors.
Demand amount acknowledgement check: If the notice contains a demand amount, the response must acknowledge it explicitly. Deterministic check — amount extracted from NoticeRecord, searched in response text. If absent: confidence reduced, reviewer flagged.
Deadline acknowledgement check: Response must explicitly acknowledge the response deadline date. Deterministic check. If absent: LOW confidence, requires_ca_review=True.
'Admit nothing without facts' guardrail: Response is scanned for phrases that admit liability without supporting data (e.g., 'we accept the discrepancy', 'the demand is correct'). If found without supporting reconciliation data in the job: reviewer is forced to run regardless of other layers.
27.13 Accuracy Metrics Tracked Over Time
The system tracks its own accuracy over time. When CAs mark results as 'accepted' or 'required correction', that feedback is stored and surfaced in the observability layer.

CREATE TABLE output_feedback (

    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id    UUID NOT NULL,

    job_id       UUID NOT NULL,

    task_type    TEXT NOT NULL,

    feedback     TEXT NOT NULL,  -- 'accepted' / 'minor_correction' / 'major_correction'

    correction_notes TEXT,

    confidence_was   TEXT,       -- What we said (LOW/MEDIUM/HIGH)

    created_at   TIMESTAMPTZ DEFAULT now()

);

Prometheus metric:

gst_ia_output_feedback_total{task, confidence_was, feedback}

If 'major_correction' rate exceeds 5% for any task type, an alert fires and the prompt engineering for that task type is reviewed. This closes the loop between system confidence and real-world CA experience.

27.14 Summary — What Accuracy Architecture Means for Liability
Claim

How It Is Enforced

'INR figures are accurate'

Reconciler computes them, LLM only describes — cross-checked by Layer 2

'Output has been reviewed'

Independent LLM reviewer on different model and temperature always runs

'Confidence is honest'

Score computed from 5 deterministic factors, not self-reported by LLM

'CA was warned about uncertainty'

LOW confidence warning and requires_ca_review flag are non-removable

'This is AI, not a CA'

Mandatory disclaimer hardcoded in BuildResult, present in every output including Excel export

'We do not accept liability'

Disclaimer text explicitly states this — legal language reviewed before launch

'The system does not drift'

Temperature variation + prompt rotation + data-presence assertion prevent pattern convergence

'Output was auditable'

Full audit log entry written for every result_viewed event including confidence_level at time of viewing

Appendix A — What's New in v3 vs v2
Addition

Why It Matters

Section

Event-driven webhooks

CA firms get results pushed instantly — no polling

7

Idempotent job processing

Duplicate submissions never create duplicate charges

8

Append-only audit log

Regulatory-grade tamper-proof trail for every action

9

CDC vendor risk scoring

Vendor scores always current — zero aggregation at query time

10

Vector DB notice intelligence

Drafted responses improve automatically with every filed notice

11

Feature flags

New code rolls to 10% of tenants first — zero-risk deployment

12

5 MCP integrations

Excel, Gmail, WhatsApp, Slack, Tally — full CA workflow automation

13

4 background intelligence jobs

Proactive alerts before CA asks — 12th, 1st, daily, nightly

14

Read replica routing

Analytics queries never block primary database

15

Output accuracy architecture

Three-layer verification + confidence scoring + anti-drift

27

Mandatory disclaimer system

Non-removable AI warning on every response + Excel export

27

Independent LLM reviewer

Different model, different temperature, reviews every output

27

Deterministic confidence scoring

5-factor score computed by code, never self-reported by LLM

27

Output feedback loop

CA corrections tracked, major correction alerts trigger prompt review

27

WebhookEvent schema

Typed, HMAC-signed, idempotent event delivery

3

AuditEvent schema

Immutable, partitioned, exportable

3

2 new error codes

WEBHOOK_DELIVERY_FAILED, VECTOR_DB_UNAVAILABLE

4

110-day timeline

20 days added vs v2 for new components — honest scope

25

Appendix B — v2 Shortcomings Resolved (Carried Forward)
v1 Shortcoming

v2/v3 Fix

LLM in Classifier

Eliminated — pure Python InputValidator <200ms

Pass 3 false positives

85% threshold + 45-day window + data model enforcement

itc_eligible: bool only

Four ITC fields: itc_available, itc_eligible_amount, is_reverse_charge, diff_percent

Notice parser: 1 sentence

Full design: 6 types, type-specific extraction, OCR fallback

raw_source_row: dict

Replaced with raw_source_key Redis ref, TTL=1h

task_result: dict

Discriminated union of 9 typed Pydantic models

50-day timeline

110-day timeline (90 base + 20 for v3 additions)

Hindi: input field, no design

Removed from v1, full design in Appendix C

No tenant isolation

Three independent layers: PostgreSQL RLS, S3 paths, Redis namespacing

No memory design

Per-job budget, streaming parse, generator matching, worker limit

In-process LLM cooldown

Redis-backed shared across all 16 workers

Appendix C — Commercial Path
The commercial API is the infrastructure in Sections 15–17. The open-source library ships separately. The commercial wrapper adds:

Razorpay billing — ₹8,000–₹30,000/month per tenant — 3–5 days
White-label mode — CA firm branding, client sub-accounts — 5–7 days
Bulk job API — 50 reconciliation jobs in one call — 2 days
Client management portal — CA manages 50–200 clients — 7–10 days
GST portal integration via GSP API — full automation — v2 (regulatory approval required)
Total: ~4 weeks on top of the core. Zero core changes required for any of the above.

Appendix D — Hindi Output Design (v2 Roadmap)
9 Hindi analyst prompt templates (one per task type)
6 Hindi drafter prompt templates (one per notice type)
GST term glossary — 40+ terms that stay in English even in Hindi output
User testing with 3 CA firms in UP, Rajasthan, MP before release
A half-working Hindi mode destroys trust. v2 Hindi ships only when all of the above is complete.

Appendix E — E-Way Bill GSTIN Check (Only Scraping in v1)
The only scraping in the entire system is a single GET request to the E-Way Bill portal to check if a vendor GSTIN is blocked from e-way bill generation. This is public, no login required, and gives a genuine compliance signal unavailable from any official API.

def check_ewaybill_blocked(gstin: str) -> bool:

    # Single GET — public endpoint, no auth

    # Rate limit: 1 request per GSTIN per day maximum

    # Cached in Redis: ewaybill_status:{gstin} TTL=86400

    # Returns: True if blocked, False if active

Everything else uses official APIs or user-uploaded documents. No other scraping exists or is planned.