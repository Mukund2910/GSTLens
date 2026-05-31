"""CORS preflight test: verify http://localhost:5173 is an allowed origin.

The CORS middleware in main.py reads GSTIA_CORS_ALLOWED_ORIGINS from os.environ
after _load_dotenv() runs. The default is 'http://localhost:5173,http://localhost:3000'.
This test verifies that a preflight OPTIONS request from http://localhost:5173 to
/health receives the correct Access-Control-Allow-Origin response header.
"""
from __future__ import annotations

import os

import pytest
from starlette.testclient import TestClient

# Set before main.py is imported so the CORS middleware picks up the value
os.environ.setdefault('GSTIA_CORS_ALLOWED_ORIGINS', 'http://localhost:5173,http://localhost:3000')

from gst_ia_api.main import app  # noqa: E402


@pytest.fixture(scope='module')
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class TestCORSPreflight:
    def test_preflight_from_vite_dev_server_allows_origin(self, client: TestClient):
        resp = client.options(
            '/health',
            headers={
                'Origin': 'http://localhost:5173',
                'Access-Control-Request-Method': 'GET',
                'Access-Control-Request-Headers': 'Authorization',
            },
        )
        assert resp.status_code in (200, 204)
        assert resp.headers.get('access-control-allow-origin') == 'http://localhost:5173'

    def test_preflight_from_unknown_origin_does_not_echo_origin(self, client: TestClient):
        resp = client.options(
            '/health',
            headers={
                'Origin': 'http://evil.example.com',
                'Access-Control-Request-Method': 'GET',
            },
        )
        acao = resp.headers.get('access-control-allow-origin', '')
        assert acao != 'http://evil.example.com'

    def test_actual_get_health_includes_allow_origin(self, client: TestClient):
        resp = client.get('/health', headers={'Origin': 'http://localhost:5173'})
        assert resp.status_code == 200
        assert resp.headers.get('access-control-allow-origin') == 'http://localhost:5173'
