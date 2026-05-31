# Manual End-to-End Test Walkthrough

Run `make dev-full` before starting. Both stacks must be up:

- Backend: `http://localhost:8000/health` returns `{"status":"ok"}`
- Frontend: `http://localhost:5173` shows the login page

`VITE_MOCK_API` must be `false` or unset in `frontend/.env`. If it is `true`, all API calls return fixture data and nothing hits the backend.

**Test files (no "Sam Contech" fixture ships with the repo):**
Use any real GSTR-2B export and purchase register, or the generic fixtures at:

- `tests/fixtures/gstr2b/v3_sample.json` — JSON GSTR-2B (any version)
- `tests/fixtures/purchase_registers/tally_prime.xlsx` — Tally Prime PR

---

## 1. Login

1. Open `http://localhost:5173`.
2. The browser redirects to `/login` — login page renders (GST-IA logo, email + password fields).
3. Enter valid Firebase credentials for the **gstlens** dev project (the ones in `frontend/.env`).
4. Click **Sign In**.
5. Expected: redirect to `/dashboard`.
6. Network tab → `POST /auth/verify` returned `200` with `{"tenant_id":"...","plan":"starter"}`.

First-login: the backend auto-creates a `Tenant` row. `/auth/verify` returns `200` — not `404` or `500`.

---

## 2. Dashboard loads

1. Dashboard (`/dashboard`) renders: greeting ("Welcome, …") + client list area.
2. No red banners.
3. The dashboard reads client metadata from **Firestore**, not the backend REST API. No `GET /jobs` call happens here — that only happens in Job History (step 7).

---

## 3. Add a client

1. Click **Add client** in the left sidebar (or **Add your first client** if the list is empty).
2. Enter a client name (e.g. "Sam Contech") and GSTIN (optional).
3. Click **Add**.
4. Expected: client appears in the sidebar list; browser navigates to `/dashboard/clients/:clientId`.

---

## 4. Run a GSTR-2B reconciliation

1. In the client workspace, click **New Analysis**.
2. The `NewAnalysisModal` opens showing all 9 task types.
3. Select **GSTR-2B Reconciliation**.
4. Set period: select March 2026 (or any month).
5. Upload files:
   - **GSTR-2B Data**: drag-and-drop `tests/fixtures/gstr2b/v3_sample.json`
   - **Purchase Register**: drag-and-drop `tests/fixtures/purchase_registers/tally_prime.xlsx`
6. Click **Run Analysis**.
7. Network tab: `POST /uploads` fired for each file — each returns `200` with `{"s3_key":"...","filename":"..."}`. Each upload request must carry an `X-Idempotency-Key` header.
8. Network tab: `POST /jobs` returned `200` with `{"job_id":"...","status":"queued"}`.

---

## 5. Job status polling

1. A job card appears in the client workspace with status `queued`.
2. Status cycles: `queued → processing`.
3. Polling: every 2 s for 30 s, then every 5 s.
4. When the job completes, the card status changes to `complete`.

Failed job test (optional): submit with a `.txt` file as the GSTR-2B. Expected: status shows `failed` — not a blank card.

---

## 6. View the result

1. Click the completed job card.
2. Result panel renders:
   - Matched / total invoice counts
   - ITC safe (green) and at-risk (amber/red) amounts in ₹
   - Vendor risk table (HIGH / MEDIUM / LOW tiers)
   - Action items list
3. Click **← New Reconciliation** (or close the result) → returns to the analysis list.

---

## 7. Job history

1. In the left sidebar, click **Job History** (`/history`).
2. Network tab: `GET /jobs` returns `200` with an array including the job just completed.
3. The completed job appears with status `complete`.
4. Use the task-type filter: select `GSTR2B_RECONCILE` → only reconciliation jobs shown.

---

## 8. Webhook registration (Settings)

1. In the left sidebar, click **Settings** (`/settings`).
2. Enter a webhook URL (use `https://webhook.site/#!/new` for a throwaway endpoint).
3. Select at least one event, enter any secret string, click **Register**.
4. Network tab: `POST /webhooks` returns `200` with `{"webhook_id":"..."}`.
5. Registered webhook appears in the list.
6. Click **Delete** → `DELETE /webhooks/{id}` returns `200`; the row disappears.

---

## 9. Token expiry / 401 silent retry (optional)

1. In browser DevTools → Application → IndexedDB, find the Firebase auth entry and delete the token.
2. Navigate to **Job History** (triggers `GET /jobs`).
3. Expected: the client force-refreshes the token and retries transparently — the page loads normally. If the refresh fails, the user is redirected to `/login`.

---

## 10. CORS check (optional)

1. DevTools → Network tab, click any successful API call.
2. Response headers must include `access-control-allow-origin: http://localhost:5173`.
3. No `CORS error` entries in the Console.

---

## Checklist summary

| # | Step | Expected | Pass |
| --- | --- | --- | --- |
| 1 | Login → `/auth/verify` 200 + tenant_id | `200 {"tenant_id":"..."}` | ☐ |
| 2 | Dashboard loads from Firestore, no API errors | No red banners | ☐ |
| 3 | Add client → navigate to client workspace | `/dashboard/clients/:id` | ☐ |
| 4 | New Analysis → uploads + job submitted | `POST /uploads` + `POST /jobs` 200 | ☐ |
| 5 | Polling: queued → processing → complete | Status cycles correctly | ☐ |
| 6 | Result panel renders match summary + ITC | Content visible | ☐ |
| 7 | Job History → `GET /jobs` 200 with job | Job appears in list | ☐ |
| 8 | Webhook register + delete | `POST` + `DELETE /webhooks` 200 | ☐ |
| 9 | 401 silent retry (optional) | Transparent token refresh | ☐ |
| 10 | CORS header present (optional) | `acao: http://localhost:5173` | ☐ |
