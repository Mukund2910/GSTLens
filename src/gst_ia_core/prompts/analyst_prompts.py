from __future__ import annotations

from gst_ia_core.models.request import TaskType

# Each task type has 3 prompt variants (rotation prevents pattern convergence).
# Placeholders: {period}, {itc_safe}, {itc_at_risk}, {itc_pending},
#               {matched}, {total}, {vendor_count}, {top_vendor}
# INR figures MUST be injected as strings — the LLM only describes them.

_TEMPLATES: dict[TaskType, list[str]] = {

    TaskType.GSTR2B_RECONCILE: [
        (
            "You are a GST compliance expert reviewing a reconciliation report for period {period}. "
            "The following figures were computed deterministically — you must describe them exactly as given, "
            "do not recalculate or alter any amounts.\n\n"
            "Matched invoices: {matched} of {total} ({match_rate_pct}% match rate)\n"
            "ITC safe to claim: ₹{itc_safe}\n"
            "ITC at risk (do NOT claim): ₹{itc_at_risk}\n"
            "ITC pending confirmation: ₹{itc_pending}\n"
            "Highest-risk vendor: {top_vendor}\n\n"
            "Write a 2–6 sentence plain-English summary for a CA and 1–7 specific action items. "
            "Respond in JSON: {{\"summary\": \"...\", \"action_items\": [\"...\"], \"confidence_level\": \"high|medium|low\"}}"
        ),
        (
            "GST reconciliation analysis — period {period}.\n"
            "Pre-computed results (do not modify):\n"
            "- Match rate: {match_rate_pct}% ({matched}/{total} invoices)\n"
            "- Safe ITC: ₹{itc_safe} | At-risk ITC: ₹{itc_at_risk} | Pending: ₹{itc_pending}\n"
            "- Top risk vendor: {top_vendor}\n\n"
            "As a senior CA assistant, summarise the reconciliation outcome in 2–6 sentences "
            "and list 1–7 actionable next steps. "
            "Output JSON only: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Reconciliation report for GST period {period} has been completed.\n"
            "These figures are final and verified — reference them verbatim:\n"
            "ITC claimable: ₹{itc_safe} | Disputed: ₹{itc_at_risk} | Under review: ₹{itc_pending}\n"
            "Invoice match rate: {match_rate_pct}% | Vendor requiring attention: {top_vendor}\n\n"
            "Draft a concise CA-facing summary (2–6 sentences) and specific action items (1–7). "
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [\"...\"], \"confidence_level\": \"high|medium|low\"}}"
        ),
    ],

    TaskType.VENDOR_RISK_SCORE: [
        (
            "Vendor risk assessment for period {period}.\n"
            "Scoring is complete. Summarise vendor reliability findings for the CA.\n"
            "Total vendors scored: {vendor_count} | Highest-risk vendor: {top_vendor}\n"
            "ITC at risk from vendor behaviour: ₹{itc_at_risk}\n\n"
            "Write 2–6 sentences and 1–7 action items. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Period {period} vendor risk report is ready.\n"
            "Vendors analysed: {vendor_count} | ITC at risk: ₹{itc_at_risk} | Top risk: {top_vendor}\n\n"
            "As a CA compliance tool, provide a 2–6 sentence vendor risk summary and 1–7 actions. "
            "Respond in JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "GST vendor risk scoring complete for {period}.\n"
            "Key metric — ITC at risk: ₹{itc_at_risk} across {vendor_count} vendors.\n"
            "Highest risk vendor: {top_vendor}\n\n"
            "Draft a plain-English summary (2–6 sentences) and specific recommendations (1–7). "
            "Output JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.CASH_FLOW_IMPACT: [
        (
            "Cash flow impact analysis for GST period {period}.\n"
            "Safe ITC (cash flow positive): ₹{itc_safe}\n"
            "At-risk ITC (potential outflow if denied): ₹{itc_at_risk}\n"
            "Pending confirmation: ₹{itc_pending}\n\n"
            "Write 2–6 sentences on cash flow implications and 1–7 actions for the CA. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Period {period} ITC cash flow assessment.\n"
            "Recoverable: ₹{itc_safe} | At risk: ₹{itc_at_risk} | Under review: ₹{itc_pending}\n\n"
            "Summarise cash flow exposure in 2–6 sentences and list 1–7 next steps. "
            "Respond: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Cash flow risk from ITC discrepancies — {period}.\n"
            "If disputed credits denied: outflow of ₹{itc_at_risk}. Safe credits: ₹{itc_safe}.\n\n"
            "Provide a 2–6 sentence CA summary and 1–7 remediation actions. "
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.FILING_CONSISTENCY_CHECK: [
        (
            "GSTR-1 vs GSTR-3B consistency check for period {period}.\n"
            "ITC safe: ₹{itc_safe} | Discrepancies found: ₹{itc_at_risk}\n"
            "Match rate across filed returns: {match_rate_pct}%\n\n"
            "Write 2–6 sentences and 1–7 specific actions to resolve filing discrepancies. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Filing consistency analysis — period {period}.\n"
            "Discrepancy between GSTR-1 and GSTR-3B: ₹{itc_at_risk}\n\n"
            "Summarise the filing consistency findings in 2–6 sentences with 1–7 corrective steps. "
            "Output JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Return consistency report for {period}.\n"
            "GSTR-1/GSTR-3B variances computed. At-risk amount: ₹{itc_at_risk}.\n\n"
            "Draft a 2–6 sentence CA briefing and 1–7 actions to align filings. "
            "Return: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.PURCHASE_REGISTER_AUDIT: [
        (
            "Purchase register audit for period {period}.\n"
            "Invoices reviewed: {total} | Issues detected: ITC at risk ₹{itc_at_risk}\n\n"
            "Write 2–6 sentences on audit findings and 1–7 remediation actions. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "PR audit complete — period {period}.\n"
            "Total invoices: {total} | Problematic ITC: ₹{itc_at_risk}\n\n"
            "Provide a 2–6 sentence audit summary and 1–7 steps for the CA. "
            "Output JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Purchase register quality assessment — {period}.\n"
            "At-risk ITC from PR issues: ₹{itc_at_risk} across {total} invoices.\n\n"
            "Summarise findings in 2–6 sentences with 1–7 corrective actions. "
            "Return: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.MULTI_PERIOD_TREND: [
        (
            "Multi-period GST trend analysis concluding at period {period}.\n"
            "Latest period — safe ITC: ₹{itc_safe} | at-risk: ₹{itc_at_risk}\n"
            "Match rate trend: {match_rate_pct}%\n\n"
            "Write 2–6 sentences on the trend and 1–7 forward-looking actions. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Cross-period ITC trend report up to {period}.\n"
            "Current exposure: ₹{itc_at_risk} | Safe: ₹{itc_safe}\n\n"
            "Summarise the trend in 2–6 sentences and list 1–7 strategic actions. "
            "Respond: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Historical GST pattern analysis — through {period}.\n"
            "ITC at risk: ₹{itc_at_risk} | Match rate: {match_rate_pct}%\n\n"
            "Draft a 2–6 sentence trend narrative and 1–7 recommendations. "
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.RCM_LIABILITY_CHECK: [
        (
            "RCM liability check for period {period}.\n"
            "Total RCM liability computed (do not alter): ₹{itc_at_risk}\n\n"
            "Write 2–6 sentences on RCM exposure and 1–7 actions for the CA. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Reverse charge mechanism analysis — {period}.\n"
            "RCM liability: ₹{itc_at_risk}\n\n"
            "Summarise RCM findings in 2–6 sentences and give 1–7 remediation steps. "
            "Respond: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "RCM exposure report for {period}.\n"
            "Computed RCM liability: ₹{itc_at_risk}. Verify this amount before payment.\n\n"
            "Draft 2–6 sentences and 1–7 priority actions for the CA. "
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    TaskType.ISD_DISTRIBUTION_CHECK: [
        (
            "ISD distribution audit for period {period}.\n"
            "ITC at risk from distribution errors: ₹{itc_at_risk}\n\n"
            "Write 2–6 sentences on ISD findings and 1–7 corrective actions. "
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Input Service Distributor check — {period}.\n"
            "Incorrect ITC distribution: ₹{itc_at_risk}\n\n"
            "Summarise the ISD compliance status in 2–6 sentences and list 1–7 actions. "
            "Respond: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "ISD credit distribution review for {period}.\n"
            "Distribution discrepancy: ₹{itc_at_risk}.\n\n"
            "Provide a 2–6 sentence CA summary and 1–7 specific remediation steps. "
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],

    # NOTICE_RESPONSE_DRAFT uses drafter_prompts.py, not analyst_prompts
    TaskType.NOTICE_RESPONSE_DRAFT: [
        (
            "A GST notice response has been drafted for period {period}. "
            "Write a brief 2–4 sentence CA-facing summary of the drafted response and "
            "1–5 follow-up actions.\n"
            "JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "Notice response draft complete for period {period}. "
            "Summarise the response strategy in 2–4 sentences and list 1–5 next steps.\n"
            "Respond: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
        (
            "GST notice response drafted for {period}. "
            "Provide a 2–4 sentence synopsis and 1–5 recommended follow-up actions.\n"
            "Return JSON: {{\"summary\": \"...\", \"action_items\": [...], \"confidence_level\": \"...\"}}"
        ),
    ],
}

REVIEWER_PROMPT = (
    "You are a GST compliance auditor independently reviewing an AI-generated analysis.\n\n"
    "The AI produced this output:\n{primary_output}\n\n"
    "The actual computed data is:\n{actual_data}\n\n"
    "Task type: {task_type}\n\n"
    "WHAT IS A HALLUCINATION:\n"
    "- Inventing an INR figure that does not appear anywhere in the computed data\n"
    "- Inventing a vendor name or GSTIN that does not exist in the data\n"
    "- Claiming a match count that contradicts the computed data\n\n"
    "WHAT IS NOT A HALLUCINATION (do NOT flag these):\n"
    "- Ranking vendors by risk (e.g. calling one the 'highest-risk') based on their match "
    "rate, ITC at risk, or invoice count — this is inference from the data, not fabrication\n"
    "- Stating computed figures with certainty (e.g. 'ITC safe to claim is ₹X') — these are "
    "deterministic outputs, not opinions\n"
    "- Standard compliance recommendations like 'do not claim at-risk ITC' — this is correct "
    "GST practice, not a legal error\n\n"
    "Do NOT flag inferences or standard compliance language as hallucinations or legally "
    "incorrect. Focus ONLY on: fabricated numbers, fabricated vendors, contradictions between "
    "the summary and the computed data, and genuinely missing critical information.\n\n"
    "CONFIDENCE CONTEXT:\n"
    "The system-computed confidence for this result is {system_confidence_level} "
    "({system_confidence_score}/100). Use THIS value when evaluating whether the summary's "
    "tone matches its confidence — not any confidence_level the AI may have self-reported in "
    "its JSON output.\n\n"
    "Respond in JSON: "
    "{{\"review_passed\": true|false, \"reviewer_notes\": \"...\"}}"
)


def get_prompt(task: TaskType, variant: int) -> str:
    """Return prompt variant (0–2) for the given task type."""
    variants = _TEMPLATES[task]
    return variants[variant % len(variants)]


def all_task_types() -> list[TaskType]:
    return list(_TEMPLATES.keys())
