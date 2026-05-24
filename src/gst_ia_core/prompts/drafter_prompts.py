from __future__ import annotations

from gst_ia_core.models.notice import NoticeType

# Placeholders: {notice_ref}, {gstin}, {period}, {demand_amount}, {response_deadline},
#               {discrepancies}, {similar_notices}
# Each notice type has its own prompt with required sections listed.

_TEMPLATES: dict[NoticeType, str] = {

    NoticeType.ASMT_10: (
        "You are a GST compliance expert drafting a response to ASMT-10 notice.\n\n"
        "Notice Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Tax Period: {period}\n"
        "Demand Amount: ₹{demand_amount}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Discrepancies raised by the department:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal response that MUST include all three sections:\n"
        "1. [reference_acknowledgement] — Acknowledge the notice with exact reference number\n"
        "2. [discrepancy_explanation] — Explain each discrepancy with supporting reasoning\n"
        "3. [reconciliation_reference] — Reference supporting documents and reconciliation data\n\n"
        "Response must be 200–2000 words. Do not admit liability without factual basis. "
        "Do not include any amounts not present in the notice. "
        "Write only the response text, using the section headers above as markers."
    ),

    NoticeType.DRC_01: (
        "You are a GST compliance expert drafting a response to DRC-01 (Show Cause Notice).\n\n"
        "Notice Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Tax Period: {period}\n"
        "Demand Amount: ₹{demand_amount}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Grounds cited by department:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal response that MUST include all three sections:\n"
        "1. [reference_acknowledgement] — Acknowledge with exact SCN reference\n"
        "2. [grounds_of_dispute_or_acceptance] — State grounds for dispute or partial acceptance\n"
        "3. [payment_details] — If accepting, state payment intent with timeline\n\n"
        "Response must be 200–2000 words. Do not admit liability without supporting data. "
        "Write only the response text using the section headers above as markers."
    ),

    NoticeType.DRC_03: (
        "You are a GST compliance expert drafting an acknowledgement for DRC-03 (Voluntary Payment).\n\n"
        "Notice Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Tax Period: {period}\n"
        "Payment Amount: ₹{demand_amount}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Context:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal voluntary payment acknowledgement that MUST include all three sections:\n"
        "1. [voluntary_payment_acknowledgement] — Acknowledge the voluntary payment with reference\n"
        "2. [period_covered] — Clearly state the tax period covered by this payment\n"
        "3. [amount_reference] — Reference the exact amount paid and payment challan\n\n"
        "Response must be 200–2000 words. "
        "Write only the response text using the section headers above as markers."
    ),

    NoticeType.DRC_07: (
        "You are a GST compliance expert drafting a response to DRC-07 (Demand Order).\n\n"
        "Order Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Tax Period: {period}\n"
        "Demand Amount: ₹{demand_amount}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Order details:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal response to the demand order that MUST include all three sections:\n"
        "1. [order_reference] — Acknowledge the demand order with exact reference number\n"
        "2. [appeal_intent] — State clearly whether the taxpayer intends to appeal\n"
        "3. [payment_timeline] — If not appealing, state payment timeline; if appealing, pre-deposit amount\n\n"
        "Response must be 200–2000 words. "
        "Write only the response text using the section headers above as markers."
    ),

    NoticeType.REG_03: (
        "You are a GST compliance expert drafting a response to REG-03 (Registration Query).\n\n"
        "Query Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Queries raised:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal response that MUST include all three sections:\n"
        "1. [query_reference] — Acknowledge the query with exact reference number\n"
        "2. [response_per_query_point] — Address each query point individually and completely\n"
        "3. [supporting_documents] — List all supporting documents enclosed\n\n"
        "Response must be 200–2000 words. "
        "Write only the response text using the section headers above as markers."
    ),

    NoticeType.ADJ_01: (
        "You are a GST compliance expert drafting a response to ADJ-01 (Adjudication Order).\n\n"
        "Order Reference: {notice_ref}\n"
        "GSTIN: {gstin}\n"
        "Tax Period: {period}\n"
        "Demand Amount: ₹{demand_amount}\n"
        "Response Deadline: {response_deadline}\n\n"
        "Order details:\n{discrepancies}\n\n"
        "{similar_notices}"
        "Draft a formal appeal response that MUST include all three sections:\n"
        "1. [order_reference] — Acknowledge the adjudication order with exact reference number\n"
        "2. [appeal_rights] — State the applicable appeal forum and deadline\n"
        "3. [grounds_of_appeal] — State specific legal and factual grounds for appeal\n\n"
        "Response must be 200–2000 words. Cite specific GST Act sections where applicable. "
        "Write only the response text using the section headers above as markers."
    ),
}


def get_drafter_prompt(
    notice_type: NoticeType,
    notice_ref: str,
    gstin: str,
    period: str,
    demand_amount: str,
    response_deadline: str,
    discrepancies: str,
    similar_notices: list[dict] | None = None,
) -> str:
    template = _TEMPLATES[notice_type]
    similar_block = ''
    if similar_notices:
        examples = '\n---\n'.join(
            f"Similar past response (similarity {n.get('similarity', 0):.0%}):\n"
            f"{n.get('metadata', {}).get('drafted_response', '')[:400]}..."
            for n in similar_notices
        )
        similar_block = f'Examples from similar past notices (for reference only):\n{examples}\n\n'
    return template.format(
        notice_ref=notice_ref,
        gstin=gstin,
        period=period,
        demand_amount=demand_amount,
        response_deadline=response_deadline,
        discrepancies=discrepancies,
        similar_notices=similar_block,
    )
