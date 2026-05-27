# GST-IA Bug Log

All bugs encountered during local development, root causes, fixes applied, files changed, and code diffs.

---

## Bug #1 — Files stored without extension → workers got `.bin` temp files → parsers failed

**Date fixed:** 2026-05-27 ~10:00 AM  
**Files changed:** `src/gst_ia_api/storage.py`

**Symptoms**
- `purchase_register failed: Unsupported file extension: .bin`
- `gstr2b failed: 'utf-8' codec can't decode byte 0x98`

**Root cause**  
`build_s3_key()` hashed the filename but never appended the file extension. The worker's `_download_to_temp()` extracted the extension from the storage key — with no dot in the key it defaulted to `.bin`. The GSTR-2B parser then fell through to JSON text parsing on a `.bin` file (which was actually an XLSX), crashing on binary bytes.

**Code change — `src/gst_ia_api/storage.py`**

Before:
```python
def build_s3_key(*, tenant_id, client_id, job_id, filename) -> str:
    name_hash = hashlib.sha256(filename.encode('utf-8')).hexdigest()[:16]
    return f'uploads/{tenant_id}/{client_id}/{job_id}/{name_hash}'
```

After:
```python
def build_s3_key(*, tenant_id, client_id, job_id, filename) -> str:
    name_hash = hashlib.sha256(filename.encode('utf-8')).hexdigest()[:16]
    suffix = Path(filename).suffix.lower()
    return f'uploads/{tenant_id}/{client_id}/{job_id}/{name_hash}{suffix}'
```

Also added `from pathlib import Path` to imports.

---

## Bug #2 — Purchase register parser could not detect source system for real-world files

**Date fixed:** 2026-05-27 ~11:30 AM  
**Files changed:** `src/gst_ia_core/parsers/pr_parser.py`

**Symptom**  
`purchase_register failed: Cannot detect source system for: ...tmpXXX.xlsx`

**Root cause**  
The parser only scanned the active sheet, required `vendor_gstin` to be present, used a strict fuzzy threshold of 75, and had no fallback for Tally Voucher Register format which has:
- Several metadata rows before the actual column header row
- Split two-row column headers (e.g. `"Taxable"` + `"Amount"` → `"Taxable Amount"`)
- No GSTIN column at all

**Code changes — `src/gst_ia_core/parsers/pr_parser.py`**

1. Relaxed required columns — `vendor_gstin` no longer mandatory:
```python
# Before
required = {'invoice_number', 'date', 'taxable', 'vendor_gstin'}

# After
required = {'invoice_number', 'date', 'taxable'}  # vendor_gstin optional
```

2. Lowered fuzzy match threshold:
```python
# Before
_FUZZY_THRESHOLD = 75

# After
_FUZZY_THRESHOLD = 65
```

3. Added `_merge_split_header()` for two-row merged headers:
```python
def _merge_split_header(row_a: tuple, row_b: tuple) -> tuple:
    """Merge two adjacent header rows where row_b fills blanks of row_a."""
    merged = []
    for a, b in zip(row_a, row_b):
        a_s = _str(a).strip()
        b_s = _str(b).strip()
        if a_s and b_s:
            merged.append(f'{a_s} {b_s}')
        else:
            merged.append(a_s or b_s)
    return tuple(merged)
```

4. Added Tier 4 no-GSTIN detection in `_detect_system()`:
```python
# Fuzzy: invoice_number + date + (taxable or total) — no GSTIN needed
ci = _check_cols(headers, {'invoice_number', 'date'}, require_one_of={'taxable', 'total'})
if ci:
    return SourceSystem.MANUAL_EXCEL, sname, row_idx, header_row, None
```

5. Added LLM fallback (`_call_llm_column_detection`) as Tier 6 using Gemini Flash Lite (see also Bug #5).

6. `_detect_system()` now scans ALL sheets, not just the active one.

7. Removed total-row skip to avoid counting "Grand Total" rows as invoices:
```python
vendor_name_val = _str(rd.get('vendor_name', ''))
inv_num_val = _str(rd.get('invoice_number', ''))
if not inv_num_val and 'total' in vendor_name_val.lower():
    continue
```

---

## Bug #3 — GSTR-2B file passed as purchase register (incorrect detection logic)

**Date fixed:** 2026-05-27 ~11:00 AM  
**Files changed:** `src/gst_ia_core/parsers/pr_parser.py`

**Symptom**  
Parser attempted to treat GSTR-2B JSON/XLSX exports as purchase registers, causing confusing parse errors.

**Root cause**  
Legacy code included `_GSTR2B_SHEET_NAMES` and `_parse_as_gstr2b_excel()` inside the PR parser. Per requirements, GSTR-2B will **never** be passed as a purchase register — this path should not exist.

**Code change — `src/gst_ia_core/parsers/pr_parser.py`**  
Deleted entirely:
```python
# Removed
_GSTR2B_SHEET_NAMES = frozenset({'B2B', 'CDNR', 'ISD', ...})

def _parse_as_gstr2b_excel(self, fp: Path) -> list[InvoiceRecord]:
    ...
```

---

## Bug #4 — Gemini 2.5 Pro quota exhaustion crashed jobs with no fallback

**Date fixed:** 2026-05-27 ~02:00 PM  
**Files changed:** `src/gst_ia_core/runner.py`, `src/gst_ia_core/llm_router.py`

**Symptom**  
All analysis jobs failed with:
```
INTERNAL_ERROR | Error calling model 'gemini-2.5-pro' (RESOURCE_EXHAUSTED): 429
Quota exceeded for: GenerateRequestsPerDayPerProjectPerModel-FreeTier, limit: 0
```

**Root cause**  
`langchain-google-genai` raises `ChatGoogleGenerativeAIError` (not `RateLimitError`) on 429. The `LLMRouter.invoke()` loop only catches `RateLimitError` to trigger tier fallback — so the raw Google exception propagated straight to `analyse_document` and failed the job. The router never tried `gemini-2.5-flash`.

**Code change 1 — `src/gst_ia_core/runner.py`**

Before (`_call` inner function):
```python
def _call(*, model: str, messages: list[dict], **kwargs: Any) -> Any:
    client = ChatGoogleGenerativeAI(model=model, google_api_key=api_key)
    return client.invoke(messages, **kwargs)
```

After:
```python
def _call(*, model: str, messages: list[dict], **kwargs: Any) -> Any:
    client = ChatGoogleGenerativeAI(model=model, google_api_key=api_key)
    try:
        return client.invoke(messages, **kwargs)
    except Exception as exc:
        msg = str(exc)
        msg_lower = msg.lower()
        if '429' in msg or 'resource_exhausted' in msg_lower or 'quota' in msg_lower or 'rate' in msg_lower:
            raise RateLimitError(msg, retry_after=_parse_retry_after(msg)) from exc
        raise
```

Also added `_parse_retry_after()` at module level:
```python
def _parse_retry_after(error_msg: str) -> int:
    import re as _re
    is_daily = 'PerDay' in error_msg or 'per_day' in error_msg.lower()
    if is_daily:
        return 86400  # skip this model for the full day

    m = _re.search(r'"retryDelay"\s*:\s*"([\d.]+)s"', error_msg)
    if m:
        return max(int(float(m.group(1))) + 5, 30)  # retryDelay + 5s buffer

    return 90  # safe default
```

**Code change 2 — `src/gst_ia_core/llm_router.py`**

Added `retry_after` field to `RateLimitError`:
```python
# Before
class RateLimitError(Exception):
    """Raised by the LLM callable when a model returns HTTP 429."""

# After
class RateLimitError(Exception):
    def __init__(self, msg: str = '', retry_after: int = 0) -> None:
        super().__init__(msg)
        self.retry_after = retry_after
```

Router now uses `retry_after` when setting cooldown:
```python
# Before
except RateLimitError:
    self.set_cooldown(m)

# After
except RateLimitError as _rl_err:
    ttl = _rl_err.retry_after or self._cooldown_ttl
    self.set_cooldown(m, ttl)
```

**Fallback chain after fix:**
```
gemini-2.5-pro  → 429 (daily) → 86400s cooldown → skip all day
gemini-2.5-flash             → try → ✅ success
  (if flash also 429)        → short cooldown → gemini-2.5-flash-lite
    (if flash-lite also 429) → short cooldown → qwen2.5-coder:7b (local Ollama)
      (all exhausted)        → AllLLMsExhaustedError
```

**Gemini free tier limits:**

| Model | Requests/day | Requests/min | Tokens/min |
|---|---|---|---|
| gemini-2.5-pro | 25 | 5 | 32,000 |
| gemini-2.5-flash | 250 | 10 | 250,000 |
| gemini-2.5-flash-lite | 1,500 | 30 | 1,000,000 |

---

## Bug #5 — PR parser LLM fallback used Anthropic (no API key configured)

**Date fixed:** 2026-05-27 ~02:30 PM  
**Files changed:** `src/gst_ia_core/parsers/pr_parser.py`

**Symptom**  
LLM column detection silently returned `None` on any file needing it. If a purchase register required LLM-assisted column mapping, detection would fail with no error shown.

**Root cause**  
`_call_llm_column_detection()` imported `anthropic` and read `ANTHROPIC_API_KEY`. No Anthropic key is or will be configured — only `GSTIA_GOOGLE_API_KEY` is available.

**Code change — `src/gst_ia_core/parsers/pr_parser.py`**

Before:
```python
api_key = os.environ.get('ANTHROPIC_API_KEY')
if not api_key:
    return None
try:
    import anthropic
except ImportError:
    return None
...
client = anthropic.Anthropic(api_key=api_key)
response = client.messages.create(
    model='claude-haiku-4-5-20251001',
    max_tokens=512,
    messages=[{'role': 'user', 'content': prompt}],
)
text = response.content[0].text.strip()
```

After:
```python
api_key = os.environ.get('GSTIA_GOOGLE_API_KEY') or os.environ.get('GOOGLE_API_KEY')
if not api_key:
    return None
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
except ImportError:
    return None
...
client = ChatGoogleGenerativeAI(model='gemini-2.5-flash-lite', google_api_key=api_key)
response = client.invoke([{'role': 'user', 'content': prompt}])
text = getattr(response, 'content', str(response)).strip()
```

---

## Bug #6 — Failed job error message never saved to Firestore / not shown in UI

**Date fixed:** 2026-05-27 ~01:30 PM  
**Files changed:** `frontend/src/components/shared/JobStatusPoller.tsx`

**Symptom**  
Failed jobs showed the "failed" badge but no explanation of what went wrong — the error message field was always blank.

**Root cause**  
When a job failed, `JobStatusPoller` called `onError(getErrorMessage(job.error_code))`. The `onError` handler in `ClientWorkspace` only wrote `{ status: 'failed' }` to Firestore — never `error_message`. The `handleJobPolled` path (which does save `error_message`) was only reachable via `onComplete`, which was never called for failed jobs.

**Code change — `frontend/src/components/shared/JobStatusPoller.tsx`**

Before:
```typescript
if (job.status === 'failed') {
  clearInterval(intervalRef.current!)
  const msg = job.error_code
    ? getErrorMessage(job.error_code)
    : 'The analysis job failed. Please try again.'
  onError(msg)
}
```

After:
```typescript
if (job.status === 'failed') {
  clearInterval(intervalRef.current!)
  onComplete(job)  // routes through handleJobPolled so error_message is saved to Firestore
}
```

Also removed the now-unused `getErrorMessage` import.

---

## Bug #7 — DELETE /jobs/{id} only cancelled in-progress jobs, no delete for terminal jobs

**Date fixed:** 2026-05-27 ~01:30 PM  
**Files changed:** `src/gst_ia_api/routers/jobs.py`, `frontend/src/lib/firestore.ts`, `frontend/src/api/jobs.ts`, `frontend/src/components/jobs/JobCard.tsx`, `frontend/src/pages/ClientWorkspace.tsx`

**Symptom**  
No way to remove failed, complete, or cancelled analyses from the history list. UI had no delete button.

**Root cause**  
The `DELETE /jobs/{id}` endpoint returned early for terminal jobs without doing anything. Firestore documents were permanent. No delete UI existed.

**Code change 1 — `src/gst_ia_api/routers/jobs.py`**

Before:
```python
if job.status in ('complete', 'failed', 'cancelled'):
    return  # already terminal — idempotent

job.status = 'cancelled'
await session.commit()
```

After:
```python
await session.delete(job)
await session.commit()
```

**Code change 2 — `frontend/src/lib/firestore.ts`**
```typescript
// Added
import { ..., deleteDoc } from 'firebase/firestore'

export async function deleteJobStatus(uid: string, jobId: string): Promise<void> {
  const ref = doc(db, 'users', uid, 'job_status', jobId)
  await deleteDoc(ref)
}
```

**Code change 3 — `frontend/src/api/jobs.ts`**
```typescript
// Added
export async function deleteJob(jobId: string): Promise<void> {
  if (isMock) { mockJobs.delete(jobId); return }
  await apiClient.delete(`/jobs/${jobId}`)
}
```

**Code change 4 — `frontend/src/components/jobs/JobCard.tsx`**  
Added `onDelete` prop and inline confirm UI (✕ → "Delete? Yes / No") for terminal jobs.

**Code change 5 — `frontend/src/pages/ClientWorkspace.tsx`**
```typescript
// Added import
import { deleteJob } from '@/api/jobs'
import { ..., deleteJobStatus } from '@/lib/firestore'

// Added handler
async function handleDeleteJob(jobId: string) {
  if (user) await deleteJobStatus(user.uid, jobId)
  try { await deleteJob(jobId) } catch { /* already gone */ }
}

// Passed to JobCard
<JobCard key={job.job_id} jobStatus={job} onCancel={handleCancelJob} onDelete={handleDeleteJob} />
```

---

## Bug #8 — Backend crashed mid-request when uvicorn `--reload` restarted on file save

**Date fixed:** 2026-05-27 ~03:30 PM  
**Files changed:** `frontend/src/api/client.ts` (error message improvement); server startup command changed

**Symptom**  
Frontend showed `"An unexpected error occurred."` (later `"Network error: Network Error"` after fix) when submitting analysis. Backend was unreachable at the time of the request.

**Root cause**  
Server was started with `--reload`. Each Python file edit triggered uvicorn to kill the worker process and restart it. Any in-flight HTTP request during that 1–2 second window got a connection-refused error. Axios returned no `.response` object, so `err.response?.data?.detail` was `undefined` and the interceptor fell back to a generic string.

**Code change — `frontend/src/api/client.ts`**

Before:
```typescript
const message = code ? getErrorMessage(code) : (detail ?? 'An unexpected error occurred.')
```

After:
```typescript
const status  = err.response?.status
const fallback = err.response
  ? `Server error ${status}: ${JSON.stringify(err.response.data).slice(0, 200)}`
  : `Network error: ${err.message}`
const message = code ? getErrorMessage(code) : (detail ?? fallback)
```

**Operational fix**  
Start backend **without** `--reload` once development file changes are done:
```bash
python -m uvicorn gst_ia_api.main:app --host 0.0.0.0 --port 8000
```

---

---

## Bug #9 — GSTR-2B parser always produced `itc_eligible_amount = 0` for Excel portal exports

**Date fixed:** 2026-05-27 (session 2)  
**Files changed:** `src/gst_ia_core/parsers/gstr2b_parser.py`

**Symptom**  
Every analysis with an Excel GSTR-2B showed:

- ITC Safe = -₹1,741.55 (only the CDNR credit note total, negative)
- ITC Pending = ₹0
- ITC At Risk = ₹0 for all rows (confirmed were also 0)
- Match rate appeared as 0% because no itc_confirmed accumulated

**Root cause**  
The GSTN portal's Excel GSTR-2B download never populates the `elgblitc` (eligible ITC) column — it only appears in the JSON API export. `_build_record()` called `_dec(elgblitc)` where `elgblitc` is `None`, which evaluates to `Decimal('0')`. Every single invoice record got `itc_eligible_amount = 0`, so itc_confirmed, itc_pending_confirmation, and itc_at_risk were all ₹0 across the entire run.

**Code change — `src/gst_ia_core/parsers/gstr2b_parser.py`**

Before (in `_build_record`):
```python
total_value = taxable_value + total_tax
itc_eligible = _dec(elgblitc)
available = _itc_available(itcavl)
```

After:
```python
total_value = taxable_value + total_tax
available = _itc_available(itcavl)
# elgblitc is only populated in JSON exports; Excel portal downloads always omit it.
# Fall back to total_tax when ITC is available (the portal-confirmed standard assumption).
itc_eligible = _dec(elgblitc) if elgblitc is not None else (total_tax if available else Decimal('0'))
```

**Impact of fix**  
Single-line change that restored all ITC figures: ITC Safe ₹15,92,812.42, ITC Pending ~₹15,94,553.97, ITC At Risk ₹6,28,956.98 — matching the manual Claude web analysis.

---

## Bug #10 — Pass 4b missing: Tally voucher numbers (e.g. "922") vs supplier invoice numbers blocked matching

**Date fixed:** 2026-05-27 (session 2)  
**Files changed:** `src/gst_ia_core/matching/engine.py`

**Symptom**  
AKG Trading Company invoices (PR numbers "922", "1043") went to IN_PR_NOT_2B instead of PROBABLE_MATCH. The GSTR-2B had the same vendor's invoices as "AKG25-26HB1205" and "AKG25-26HB1225". `fuzz.ratio("922", "AKG25-26HB1205") ≈ 25%` — far below the 85% threshold.

**Root cause**  
Tally ERP9 generates sequential internal voucher numbers ("922") while the supplier uses their own invoice numbering scheme ("AKG25-26HB1205"). Pass 2 (fuzzy invoice) and Pass 3 (name fallback) both require invoice number similarity. Pass 4 (amount fallback) also checks `fuzz.partial_ratio(invoice_a, invoice_b) >= 60` — which these pairs fail. No pass existed that matched purely on GSTIN + amount + date with no invoice string check.

**Code change — `src/gst_ia_core/matching/engine.py`**

Added Pass 4b between Pass 4 and the IN_PR_NOT_2B collector:
```python
# ── Pass 4b: Amount-only fallback (GSTIN + amount ≤₹1 + date ≤45d, NO invoice check)
# Handles Tally voucher numbers vs supplier invoice numbers (e.g. "922" vs "AKG25-26HB1205")
live_2b = [(j, g) for j, g in enumerate(gstr2b_records) if j not in gstr2b_done]
for i, pr in enumerate(pr_records):
    if i in pr_done:
        continue
    best_4b: Optional[tuple[int, InvoiceRecord]] = None
    best_days_4b = 999
    for j, g in live_2b:
        if _norm(g.vendor_gstin) != _norm(pr.vendor_gstin):
            continue
        if abs(pr.total_value - g.total_value) > _AMOUNT_TOLERANCE:
            continue
        days = _days_apart(pr.invoice_date, g.invoice_date)
        if days > _DATE_WINDOW_DAYS:
            continue
        if best_4b is None or days < best_days_4b:
            best_4b = (j, g)
            best_days_4b = days
    if best_4b is not None:
        j, gstr2b = best_4b
        pr_done.add(i); gstr2b_done.add(j)
        live_2b = [(jj, g) for jj, g in live_2b if jj != j]
        yield MatchResult(
            match_status=MatchStatus.PROBABLE_MATCH,
            pr_ref=_ref(pr), gstr2b_ref=_ref(gstr2b),
            itc_at_risk=Decimal('0'),
            itc_confirmed=Decimal('0'),
            itc_pending_confirmation=gstr2b.itc_eligible_amount,
            mismatch_fields=['invoice_number'],
            mismatch_details={
                'match_method': 'amount_gstin_only',
                'pr_invoice': pr.invoice_number,
                'gstr2b_invoice': gstr2b.invoice_number,
                'note': 'Invoice numbers differ — likely Tally voucher no. vs supplier invoice no.',
            },
            action_required='Confirm invoice number with vendor before claiming ITC',
            requires_human_confirmation=True,
            match_basis='amount_gstin_only',
        )
```

---

## Bug #11 — `vendor_name` never propagated through pipeline → blank Vendor column in risk table

**Date fixed:** 2026-05-27 (session 2)  
**Files changed:** `src/gst_ia_core/models/invoice.py`, `src/gst_ia_core/matching/engine.py`, `src/gst_ia_core/matching/vendor_scorer.py`

**Symptom**  
The Vendor Risk Summary table in the UI showed "Vendor" (fallback text) for every row instead of actual vendor names. Vendor names appeared in GSTR-2B Excel as "WONDER CEMENT LIMITED", "AKG TRADING COMPANY", etc., but were never surfaced.

**Root cause**  
`InvoiceRecordRef` (the lightweight per-match reference model) had no `vendor_name` field. The engine's `_ref()` helper copied 5 fields from `InvoiceRecord` but dropped `vendor_name`. `VendorScorer.score()` never accumulated names; `VendorSummary.vendor_name` was always `None`.

**Code change 1 — `src/gst_ia_core/models/invoice.py`**
```python
class InvoiceRecordRef(BaseModel):
    raw_source_key: str
    vendor_gstin: str
    invoice_number: str
    invoice_date: date
    total_value: Decimal
    vendor_name: Optional[str] = None  # NEW
```

**Code change 2 — `src/gst_ia_core/matching/engine.py`**
```python
def _ref(record: InvoiceRecord) -> InvoiceRecordRef:
    return InvoiceRecordRef(
        raw_source_key=record.raw_source_key,
        vendor_gstin=record.vendor_gstin,
        invoice_number=record.invoice_number,
        invoice_date=record.invoice_date,
        total_value=record.total_value,
        vendor_name=record.vendor_name,  # NEW
    )
```

**Code change 3 — `src/gst_ia_core/matching/vendor_scorer.py`**  
Added `vendor_names: dict[str, str]` accumulator and `_vendor_name()` static method:
```python
if gstin not in vendor_names:
    name = self._vendor_name(result)
    if name:
        vendor_names[gstin] = name

@staticmethod
def _vendor_name(result: MatchResult) -> str:
    # Prefer GSTR-2B trade name (from GSTN portal); fall back to PR name
    if result.gstr2b_ref and result.gstr2b_ref.vendor_name:
        return result.gstr2b_ref.vendor_name
    if result.pr_ref and result.pr_ref.vendor_name:
        return result.pr_ref.vendor_name
    return ''
```

---

## Bug #12 — `_normalize_match_result` always used `itc_at_risk` for ITC Impact column regardless of status

**Date fixed:** 2026-05-27 (session 2)  
**Files changed:** `src/gst_ia_api/routers/jobs.py`

**Symptom**  
Reconciliation detail table showed ₹0 in the ITC Impact column for MATCHED and FUZZY_MATCH rows (because `itc_at_risk=0` for safe matches). PROBABLE_MATCH rows also showed ₹0 (pending confirmation amount wasn't being used).

**Root cause**  
`_normalize_match_result()` set `itc_impact = str(m.get('itc_at_risk', '0'))` unconditionally, ignoring `itc_confirmed` and `itc_pending_confirmation`.

**Code change — `src/gst_ia_api/routers/jobs.py`**

Before:

```python
itc_impact = str(m.get('itc_at_risk', '0'))
```

After:

```python
status = m.get('match_status', '')
if status in ('MATCHED', 'FUZZY_MATCH'):
    itc_impact = str(m.get('itc_confirmed', '0'))
elif status == 'PROBABLE_MATCH':
    itc_impact = str(m.get('itc_pending_confirmation', '0'))
else:
    itc_impact = str(m.get('itc_at_risk', '0'))
```

---

## Bug #13 — Frontend match rate only counted `MATCHED` status, not fuzzy/probable

**Date fixed:** 2026-05-27 (session 2)  
**Files changed:** `frontend/src/components/results/ReconcileResult.tsx`

**Symptom**  
Match rate percentage on the results card was always 0% even when most invoices were FUZZY_MATCH or PROBABLE_MATCH, because confirmed count was computed as `results.filter(r => r.match_status === 'MATCHED').length`.

**Root cause**  
The confirmed-match filter only accepted the exact `MATCHED` status. FUZZY_MATCH (amounts agree, invoice numbers differ by minor variation) and PROBABLE_MATCH (Tally voucher numbers, confirmed after human review) were excluded.

**Code change — `frontend/src/components/results/ReconcileResult.tsx`**

Before (in old component):
```typescript
const confirmedCount = results.filter(r => r.match_status === 'MATCHED').length
```

After (in rewritten component with two-tone progress bar):

```typescript
const CONFIRMED_STATUSES = new Set(['MATCHED', 'FUZZY_MATCH', 'ITC_BLOCKED', 'REVERSE_CHARGE', 'PARTIAL_ITC'])
const PROBABLE_STATUSES  = new Set(['PROBABLE_MATCH'])

const confirmedCount = results.filter(r => CONFIRMED_STATUSES.has(r.match_status)).length
const probableCount  = results.filter(r => PROBABLE_STATUSES.has(r.match_status)).length
const pct = total > 0 ? Math.round((confirmedCount / total) * 100) : 0
```

The progress bar uses a two-tone split: green for confirmed, amber for probable, red for unmatched.

---

Last updated: 2026-05-27 (session 2)
