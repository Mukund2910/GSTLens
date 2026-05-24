from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

from gst_ia_core.llm_router import LLMRouter
from gst_ia_core.models.notice import NoticeRecord, NoticeType, NOTICE_REQUIRED_SECTIONS
from gst_ia_core.prompts.drafter_prompts import get_drafter_prompt
from gst_ia_core.state import GraphState

_MAX_RETRIES = 2


def _section_completeness(response: str, required_sections: list[str]) -> Decimal:
    """Score 0–2 per section: 0=absent, 1=thin, 2=substantive. Returns 0.0–1.0."""
    if not required_sections:
        return Decimal('1.0')
    total_max = len(required_sections) * 2
    total_score = 0
    for section in required_sections:
        marker = f'[{section}]'
        idx = response.lower().find(marker.lower())
        if idx == -1:
            total_score += 0
        else:
            # Measure text after this marker until next marker
            next_idx = len(response)
            for other in required_sections:
                other_marker = f'[{other}]'
                if other_marker.lower() == marker.lower():
                    continue
                pos = response.lower().find(other_marker.lower(), idx + 1)
                if pos != -1 and pos < next_idx:
                    next_idx = pos
            section_text = response[idx:next_idx].strip()
            word_count = len(section_text.split())
            if word_count >= 30:
                total_score += 2  # substantive
            elif word_count >= 5:
                total_score += 1  # thin but present
    return Decimal(str(round(total_score / total_max, 4)))


def _validate_sections(response: str, required: list[str]) -> list[str]:
    """Return list of missing required section markers."""
    return [s for s in required if f'[{s}]' not in response.lower()]


class Drafter:
    """Node 4b: draft notice response using LLM + pgvector similar-notice retrieval."""

    def __init__(
        self,
        router: LLMRouter,
        vector_store: Any = None,       # VectorStore protocol
        embed_fn: Any = None,           # callable(text) -> list[float]
    ) -> None:
        self._router = router
        self._vs = vector_store
        self._embed = embed_fn

    def run(self, state: GraphState) -> dict:
        notice: NoticeRecord | None = state.get('notice_record')
        if notice is None:
            return {
                'drafted_response': '',
                'drafter_section_completeness': Decimal('0'),
                'parsing_warnings': list(state.get('parsing_warnings', [])) + ['No notice record found'],
            }

        required_sections = NOTICE_REQUIRED_SECTIONS.get(notice.notice_type, [])
        similar_notices = self._retrieve_similar(notice)

        discrepancies_text = '\n'.join(
            f'- {d.field}: {d.description}' for d in notice.discrepancies
        ) or 'No specific discrepancies listed.'

        prompt = get_drafter_prompt(
            notice_type=notice.notice_type,
            notice_ref=notice.reference_number,
            gstin=notice.taxpayer_gstin,
            period=state.get('period', 'N/A') or 'N/A',
            demand_amount=str(notice.demand_amount_inr or '0'),
            response_deadline=str(notice.response_deadline),
            discrepancies=discrepancies_text,
            similar_notices=similar_notices,
        )

        drafted = ''
        primary_model = 'unknown'
        for attempt in range(_MAX_RETRIES + 1):
            response = self._router.invoke(
                messages=[{'role': 'user', 'content': prompt}],
                temperature=0.1,
            )
            primary_model = getattr(response, 'model', 'unknown')
            drafted = getattr(response, 'content', str(response))

            missing = _validate_sections(drafted, required_sections)
            if not missing:
                break

            if attempt < _MAX_RETRIES:
                repair = (
                    f'Your response is missing required sections: {missing}. '
                    f'Please rewrite including all required section markers: '
                    f'{[f"[{s}]" for s in required_sections]}.\n\n{prompt}'
                )
                prompt = repair

        completeness = _section_completeness(drafted, required_sections)

        # Store embedding for future retrieval (fire-and-forget, never blocks)
        self._store_embedding(notice, drafted)

        models_used = dict(state.get('models_used') or {})
        models_used['drafter'] = primary_model

        return {
            'drafted_response': drafted,
            'drafter_section_completeness': completeness,
            'models_used': models_used,
        }

    def _retrieve_similar(self, notice: NoticeRecord) -> list[dict]:
        if self._vs is None or self._embed is None:
            return []
        try:
            query_text = f'{notice.notice_type} {notice.reference_number}'
            emb = self._embed(query_text)
            return self._vs.find_similar_notices(
                embedding=emb,
                notice_type=notice.notice_type,
                top_k=3,
                min_similarity=0.8,
            )
        except Exception:
            return []

    def _store_embedding(self, notice: NoticeRecord, drafted: str) -> None:
        if self._vs is None or self._embed is None:
            return
        try:
            text = f'{notice.notice_type} {notice.reference_number} {drafted[:500]}'
            emb = self._embed(text)
            self._vs.upsert_notice_embedding(
                notice_id=notice.reference_number,
                notice_type=notice.notice_type,
                embedding=emb,
                metadata={
                    'reference_number': notice.reference_number,
                    'notice_type': notice.notice_type,
                    'drafted_response': drafted[:1000],
                },
            )
        except Exception:
            pass  # embedding failure never blocks the job
