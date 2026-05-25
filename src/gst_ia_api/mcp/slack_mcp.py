"""Slack MCP — posts high-risk reconciliation alerts to #gst-alerts.

Posts a formatted summary when ITC at risk crosses the alert threshold or
a vendor moves to the HIGH risk tier.
"""
from __future__ import annotations

import json
import logging
from decimal import Decimal
from typing import Any, Optional

logger = logging.getLogger(__name__)

DEFAULT_CHANNEL = '#gst-alerts'
SLACK_API_POST  = 'https://slack.com/api/chat.postMessage'


class SlackMCP:
    """Posts messages to a Slack channel via the Web API.

    Args:
        bot_token:   Slack Bot OAuth token (``xoxb-...``).
        http_client: Injectable HTTP client for testing.
    """

    def __init__(
        self,
        bot_token: str,
        http_client: Optional[Any] = None,
    ) -> None:
        self._token = bot_token
        self._http = http_client

    def _client(self) -> Any:
        if self._http is not None:
            return self._http
        import httpx
        return httpx

    def post_message(self, *, channel: str = DEFAULT_CHANNEL, text: str) -> bool:
        """Post ``text`` to ``channel``.

        Returns:
            True when Slack returns ``ok: true``, False otherwise.
        """
        payload = {'channel': channel, 'text': text}
        headers = {
            'Authorization': f'Bearer {self._token}',
            'Content-Type': 'application/json',
        }

        client = self._client()
        response = client.post(
            SLACK_API_POST,
            content=json.dumps(payload).encode(),
            headers=headers,
            timeout=10,
        )

        if response.status_code not in (200, 201):
            logger.warning('slack_mcp: HTTP error status=%s', response.status_code)
            return False

        data = response.json() if hasattr(response, 'json') else json.loads(response.text)
        ok = bool(data.get('ok', False))
        if not ok:
            logger.warning('slack_mcp: API error error=%s', data.get('error'))
        return ok

    def post_reconciliation_alert(
        self,
        *,
        client_name: str,
        period: str,
        itc_at_risk_inr: Decimal,
        high_risk_vendors: list[str],
        filing_deadline: str,
        channel: str = DEFAULT_CHANNEL,
    ) -> bool:
        """Format and post a reconciliation alert message."""
        vendor_list = ', '.join(high_risk_vendors) if high_risk_vendors else 'None'
        text = (
            f'⚠️ {client_name} — {period} reconciliation complete\n'
            f'ITC at risk: ₹{itc_at_risk_inr:,}\n'
            f'High-risk vendors: {vendor_list}\n'
            f'Action required before {filing_deadline}'
        )
        try:
            return self.post_message(channel=channel, text=text)
        except Exception as exc:
            logger.warning('slack_mcp: post_reconciliation_alert failed: %s', exc)
            return False
