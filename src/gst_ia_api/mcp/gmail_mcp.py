"""Gmail MCP — creates one draft email per IN_PR_NOT_2B vendor.

The MCP calls the Gmail API's draft creation endpoint via an injected HTTP
client so it can be tested without real credentials.  The caller is
responsible for OAuth token management.
"""
from __future__ import annotations

import base64
import json
import logging
from email.mime.text import MIMEText
from typing import Any, Optional

logger = logging.getLogger(__name__)

GMAIL_API_BASE = 'https://gmail.googleapis.com/gmail/v1/users/me'


class GmailMCP:
    """Drafts vendor chase emails via the Gmail REST API.

    Args:
        access_token: OAuth 2.0 bearer token for the CA firm's Gmail account.
        http_client:  Injectable HTTP client (defaults to ``httpx`` at call
                      time so tests can supply a mock without importing httpx).
    """

    def __init__(
        self,
        access_token: str,
        http_client: Optional[Any] = None,
    ) -> None:
        self._token = access_token
        self._http = http_client

    def _client(self) -> Any:
        if self._http is not None:
            return self._http
        import httpx
        return httpx

    def draft_email(
        self,
        *,
        to: str,
        subject: str,
        body: str,
        body_type: str = 'plain',
    ) -> str:
        """Create a Gmail draft and return its ``draft_id``.

        Args:
            to:        Recipient email address.
            subject:   Email subject line.
            body:      Email body text.
            body_type: ``'plain'`` or ``'html'``.

        Returns:
            The created draft ID string.

        Raises:
            RuntimeError: If the API call fails.
        """
        mime = MIMEText(body, body_type, 'utf-8')
        mime['to'] = to
        mime['subject'] = subject
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()

        payload = {'message': {'raw': raw}}
        headers = {
            'Authorization': f'Bearer {self._token}',
            'Content-Type': 'application/json',
        }

        client = self._client()
        response = client.post(
            f'{GMAIL_API_BASE}/drafts',
            content=json.dumps(payload).encode(),
            headers=headers,
            timeout=15,
        )

        if response.status_code not in (200, 201):
            raise RuntimeError(
                f'Gmail draft creation failed: status={response.status_code}'
            )

        data = response.json() if hasattr(response, 'json') else json.loads(response.text)
        draft_id: str = data['id']
        logger.info('gmail_mcp: draft created id=%s to=%s', draft_id, to)
        return draft_id

    def draft_vendor_chase(
        self,
        *,
        to: str,
        subject: str,
        email_body: str,
    ) -> Optional[str]:
        """Create a draft and return draft_id; return None on any error."""
        try:
            return self.draft_email(to=to, subject=subject, body=email_body)
        except Exception as exc:
            logger.warning('gmail_mcp: draft_vendor_chase failed for %s: %s', to, exc)
            return None
