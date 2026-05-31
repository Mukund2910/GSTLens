// Mirror of all Pydantic models from the GST-IA PRD

export type TaskType =
  | 'GSTR2B_RECONCILE'
  | 'VENDOR_RISK_SCORE'
  | 'CASH_FLOW_IMPACT'
  | 'NOTICE_RESPONSE_DRAFT'
  | 'FILING_CONSISTENCY_CHECK'
  | 'PURCHASE_REGISTER_AUDIT'
  | 'MULTI_PERIOD_TREND'
  | 'RCM_LIABILITY_CHECK'
  | 'ISD_DISTRIBUTION_CHECK'

export type JobStatus = 'queued' | 'processing' | 'complete' | 'failed' | 'cancelled'

export type MatchStatus =
  | 'MATCHED'
  | 'FUZZY_MATCH'
  | 'PROBABLE_MATCH'
  | 'AMOUNT_MISMATCH'
  | 'DATE_MISMATCH'
  | 'IN_PR_NOT_2B'
  | 'IN_2B_NOT_PR'
  | 'GSTIN_INVALID'
  | 'DUPLICATE_IN_PR'
  | 'REVERSE_CHARGE'
  | 'ITC_BLOCKED'
  | 'PARTIAL_ITC'
  | 'DIFF_PERCENT'

export type RiskTier = 'HIGH' | 'MEDIUM' | 'LOW'
export type ConfidenceLevel = 'high' | 'medium' | 'low'
export type TrendDirection = 'IMPROVING' | 'STABLE' | 'DETERIORATING'
export type NoticeType = 'ASMT-10' | 'DRC-01' | 'DRC-03' | 'DRC-07' | 'REG-03' | 'ADJ-01'

// ── Confidence ────────────────────────────────────────────────────────────────

export interface ConfidenceBreakdown {
  match_rate_pct: number
  probable_match_pct: number
  layer1_passed: boolean
  layer2_score: number
  layer3_passed: boolean
  data_presence_issues: string[]
  reviewer_notes: string | null
  layer1_issues: string[]
  layer2_issues: string[]
  requires_ca_review: boolean
}

export interface ConfidenceScore {
  level: ConfidenceLevel
  score: number
  breakdown: ConfidenceBreakdown
}

// ── Invoice / Match ───────────────────────────────────────────────────────────

export interface MismatchField {
  field: string
  pr_value: string
  gstr2b_value: string
  difference: string | null
}

export interface MismatchExplanation {
  root_cause: string
  confidence: number
  plain_english_reason: string
  recommended_action: string
  can_auto_resolve: boolean
}

export interface ITCBlockExplanation {
  invoice_number: string
  vendor_name: string
  vendor_gstin: string
  block_reason: string
  plain_english_reason: string
  is_permanent_block: boolean
  is_contestable: boolean
  resolution_path: string
  estimated_recovery_chance: 'HIGH' | 'MEDIUM' | 'LOW' | 'NONE'
}

export interface VendorMessage {
  vendor_gstin: string
  vendor_name: string
  email_subject: string
  email_body: string
  whatsapp_message: string
  urgency: 'HIGH' | 'MEDIUM' | 'LOW'
}

export interface MatchResult {
  match_status: MatchStatus
  invoice_number: string
  vendor_name: string
  vendor_gstin: string
  invoice_date: string
  taxable_value: string
  total_tax: string
  total_value: string
  itc_impact: string
  mismatch_details: MismatchField[]
  mismatch_explanation: MismatchExplanation | null
  vendor_risk_tier: RiskTier | null
  vendor_filing_history: MonthlyFilingRecord[]
}

export interface MonthlyFilingRecord {
  period: string
  filed_on_time: boolean
  filed: boolean
  match_rate_pct: number
}

// ── Reconcile Result ──────────────────────────────────────────────────────────

export interface VendorRiskRecord {
  vendor_name: string
  vendor_gstin: string
  risk_tier: RiskTier
  match_rate_pct: number
  months_analysed: number
  itc_at_risk_inr: string
  filing_history: MonthlyFilingRecord[]
}

export interface ReconcileResult {
  task_type: 'GSTR2B_RECONCILE'
  matched_count: number
  fuzzy_match_count?: number
  probable_match_count?: number
  total_invoices: number
  itc_safe_inr: string
  itc_at_risk_inr: string
  itc_pending_confirmation_inr: string
  cdnr_net_inr?: string
  match_results: MatchResult[]
  vendor_risk_scores: VendorRiskRecord[]
  vendor_messages: VendorMessage[]
  itc_block_explanations: ITCBlockExplanation[]
  summary: string
  action_items: string[]
  confidence: ConfidenceScore
  requires_ca_review: boolean
}

// ── Vendor Risk Result ────────────────────────────────────────────────────────

export interface VendorRiskResult {
  task_type: 'VENDOR_RISK_SCORE'
  high_risk_count: number
  medium_risk_count: number
  low_risk_count: number
  vendor_scores: VendorRiskRecord[]
  summary: string
  confidence: ConfidenceScore
}

// ── Notice Response Result ────────────────────────────────────────────────────

export interface NoticeResponseResult {
  task_type: 'NOTICE_RESPONSE_DRAFT'
  notice_type: NoticeType
  reference_number: string
  notice_date: string
  response_deadline: string
  demand_amount_inr: string | null
  was_ocr_processed: boolean
  drafted_response: string
  required_sections: string[]
  present_sections: string[]
  completeness_score: number
  supporting_documents: string[]
  summary: string
  confidence: ConfidenceScore
}

// ── Filing Consistency Result ─────────────────────────────────────────────────

export interface FilingDiscrepancy {
  field: string
  gstr1_value: string
  gstr3b_value: string
  difference: string
  severity: 'MAJOR' | 'MINOR'
}

export interface FilingConsistencyResult {
  task_type: 'FILING_CONSISTENCY_CHECK'
  discrepancies: FilingDiscrepancy[]
  total_discrepancy_inr: string
  summary: string
  confidence: ConfidenceScore
}

// ── Purchase Audit Result ─────────────────────────────────────────────────────

export type AuditIssueType = 'INVALID_GSTIN' | 'DUPLICATE' | 'MISSING_FIELD' | 'AMOUNT_ERROR'

export interface AuditIssue {
  invoice_number: string
  vendor_name: string
  issue_type: AuditIssueType
  description: string
  fix_guidance: string
}

export interface PurchaseAuditResult {
  task_type: 'PURCHASE_REGISTER_AUDIT'
  total_invoices: number
  error_count: number
  duplicate_count: number
  invalid_gstin_count: number
  issues: AuditIssue[]
  summary: string
  confidence: ConfidenceScore
}

// ── Trend Result ──────────────────────────────────────────────────────────────

export interface TrendPeriod {
  period: string
  itc_recovery_rate_pct: number
  itc_safe_inr: string
  itc_at_risk_inr: string
  matched_count: number
}

export interface TrendResult {
  task_type: 'MULTI_PERIOD_TREND'
  trend_direction: TrendDirection
  periods: TrendPeriod[]
  vendor_trends: VendorRiskRecord[]
  narrative: string
  confidence: ConfidenceScore
}

// ── RCM Result ────────────────────────────────────────────────────────────────

export interface RCMInvoice {
  invoice_number: string
  vendor_name: string
  vendor_gstin: string
  invoice_date: string
  rcm_amount_inr: string
  due_date: string
}

export interface RCMResult {
  task_type: 'RCM_LIABILITY_CHECK'
  total_rcm_liability_inr: string
  rcm_invoices: RCMInvoice[]
  summary: string
  confidence: ConfidenceScore
}

// ── ISD Result ────────────────────────────────────────────────────────────────

export interface ISDDistribution {
  branch_gstin: string
  branch_name: string
  allocated_itc_inr: string
  eligible_itc_inr: string
  variance_inr: string
}

export interface ISDResult {
  task_type: 'ISD_DISTRIBUTION_CHECK'
  distributions: ISDDistribution[]
  total_variance_inr: string
  summary: string
  confidence: ConfidenceScore
}

// ── Cash Flow Result ──────────────────────────────────────────────────────────

export interface CashFlowResult {
  task_type: 'CASH_FLOW_IMPACT'
  projected_itc_inr: string
  at_risk_itc_inr: string
  net_cash_impact_inr: string
  summary: string
  confidence: ConfidenceScore
}

// ── Union ─────────────────────────────────────────────────────────────────────

export type AnalysisResult =
  | ReconcileResult
  | VendorRiskResult
  | NoticeResponseResult
  | FilingConsistencyResult
  | PurchaseAuditResult
  | TrendResult
  | RCMResult
  | ISDResult
  | CashFlowResult

// ── Job ───────────────────────────────────────────────────────────────────────

export interface Job {
  job_id: string
  status: JobStatus
  task_type: TaskType
  client_id: string
  client_name?: string
  period?: string
  created_at: string
  completed_at?: string
  result?: AnalysisResult
  error_code?: string
  error_message?: string
}

export interface SubmitJobRequest {
  client_id: string
  task_type: TaskType
  period?: string
  gstr2b_key?: string
  pr_key?: string
  gstr1_key?: string
  gstr3b_key?: string
  notice_pdf_key?: string
  idempotency_key?: string
}

// ── Tenant / Auth ─────────────────────────────────────────────────────────────

export interface Tenant {
  tenant_id: string
  name: string
  plan: 'starter' | 'professional' | 'enterprise'
}

export interface WebhookRegistration {
  webhook_id: string
  url: string
  events: string[]
  alert_threshold_inr: number
}
