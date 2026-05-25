"""WhatsApp MCP — sends vendor chase messages via WhatsApp Business API.

India-primary communication channel for vendor follow-up.
Messages are sent in Hindi (Devanagari) via the VendorCommunicator.
Body must be ≤ 300 characters per WhatsApp constraints.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

WHATSAPP_API_BASE = 'https://graph.facebook.com/v18.0'
MAX_BODY_CHARS = 300


class WhatsAppMCP:
    """Sends messages via the WhatsApp Business Cloud API.

    Args:
        phone_number_id: The WhatsApp Business phone number ID.
        access_token:    Meta Graph API access token.
        http_client:     Injectable HTTP client for testing.
    """

    def __init__(
        self,
        phone_number_id: str,
        access_token: str,
        http_client: Optional[Any] = None,
    ) -> None:
        self._phone_number_id = phone_number_id
        self._token = access_token
        self._http = http_client

    def _client(self) -> Any:
        if self._http is not None:
            return self._http
        import httpx
        return httpx

    def send_message(self, *, to: str, body: str) -> bool:
        """Send a text message to ``to`` (E.164 format, e.g. '+919876543210').

        Args:
            to:   Recipient phone number in E.164 format.
            body: Message text (≤ 300 characters).

        Returns:
            True on delivery acceptance (2xx), False otherwise.

        Raises:
            ValueError: If ``body`` exceeds MAX_BODY_CHARS.
        """
        if len(body) > MAX_BODY_CHARS:
            raise ValueError(
                f'WhatsApp body too long: {len(body)} chars (max {MAX_BODY_CHARS})'
            )

        payload = {
            'messaging_product': 'whatsapp',
            'to': to,
            'type': 'text',
            'text': {'preview_url': False, 'body': body},
        }
        headers = {
            'Authorization': f'Bearer {self._token}',
            'Content-Type': 'application/json',
        }

        client = self._client()
        response = client.post(
            f'{WHATSAPP_API_BASE}/{self._phone_number_id}/messages',
            content=json.dumps(payload).encode(),
            headers=headers,
            timeout=10,
        )

        success = 200 <= response.status_code < 300
        if not success:
            logger.warning(
                'whatsapp_mcp: send failed to=%s status=%s', to, response.status_code
            )
        else:
            logger.info('whatsapp_mcp: message sent to=%s', to)
        return success

    def send_vendor_chase(self, *, to: str, body: str) -> bool:
        """Send a vendor chase message; return False (not raise) on any error."""
        try:
            return self.send_message(to=to, body=body)
        except Exception as exc:
            logger.warning('whatsapp_mcp: send_vendor_chase failed for %s: %s', to, exc)
            return False
