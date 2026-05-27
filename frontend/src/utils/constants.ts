import type { TaskType } from '@/api/types'

export const TASK_LABELS: Record<TaskType, string> = {
  GSTR2B_RECONCILE: 'GSTR-2B Reconciliation',
  VENDOR_RISK_SCORE: 'Vendor Risk Scoring',
  CASH_FLOW_IMPACT: 'Cash Flow Impact',
  NOTICE_RESPONSE_DRAFT: 'Notice Response Drafting',
  FILING_CONSISTENCY_CHECK: 'Filing Consistency Check',
  PURCHASE_REGISTER_AUDIT: 'Purchase Register Audit',
  MULTI_PERIOD_TREND: 'Multi-Period ITC Trend',
  RCM_LIABILITY_CHECK: 'RCM Liability Check',
  ISD_DISTRIBUTION_CHECK: 'ISD Distribution Check',
}

export const TASK_DESCRIPTIONS: Record<TaskType, string> = {
  GSTR2B_RECONCILE: 'Match your purchase register against GSTR-2B and compute ITC at risk',
  VENDOR_RISK_SCORE: 'Score vendor GSTIN reliability based on filing history',
  CASH_FLOW_IMPACT: 'Project ITC cash-flow impact for the period',
  NOTICE_RESPONSE_DRAFT: 'Draft a GST notice response (ASMT-10, DRC-01, DRC-03, DRC-07, REG-03, ADJ-01)',
  FILING_CONSISTENCY_CHECK: 'Cross-validate GSTR-1 vs GSTR-3B for discrepancies',
  PURCHASE_REGISTER_AUDIT: 'Full audit of purchase register — duplicates, invalid GSTINs, missing fields',
  MULTI_PERIOD_TREND: 'ITC recovery trend analysis over 6 months',
  RCM_LIABILITY_CHECK: 'Identify and quantify reverse-charge liability',
  ISD_DISTRIBUTION_CHECK: 'Validate ISD credit distribution across branches',
}

export const TASK_FILES: Record<TaskType, string[]> = {
  GSTR2B_RECONCILE: ['GSTR-2B Data', 'Purchase Register'],
  VENDOR_RISK_SCORE: ['GSTR-2B Data (up to 12 months)'],
  CASH_FLOW_IMPACT: ['GSTR-2B Data', 'Purchase Register'],
  NOTICE_RESPONSE_DRAFT: ['Notice PDF'],
  FILING_CONSISTENCY_CHECK: ['GSTR-1 Data', 'GSTR-3B Data'],
  PURCHASE_REGISTER_AUDIT: ['Purchase Register'],
  MULTI_PERIOD_TREND: ['GSTR-2B Data (up to 12 months)', 'Purchase Register (up to 12 months)'],
  RCM_LIABILITY_CHECK: ['GSTR-2B Data', 'Purchase Register'],
  ISD_DISTRIBUTION_CHECK: ['GSTR-2B Data'],
}

export const POLL_INTERVAL_MS = 2000
export const POLL_TIMEOUT_MS = 5 * 60 * 1000

export const DEFAULT_ALERT_THRESHOLD_INR = 50000
