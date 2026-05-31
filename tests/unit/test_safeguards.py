"""Production startup safeguards — verifies the app refuses to boot when the
JWT_SECRET_KEY or GSTIA_S3_BUCKET environment values would silently fall
through to known-unsafe defaults.

These tests guard items 1 and 2 from the audit-followup review:
  - A prod deploy that forgets to set JWT_SECRET_KEY must not accept JWTs
    signed with the published dev placeholder string.
  - A prod deploy that forgets to set GSTIA_S3_BUCKET must not silently
    upload to the placeholder bucket name.

Both checks are gated on GSTIA_ENV=production so dev / test / staging
configurations remain unaffected.
"""
from __future__ import annotations

import base64
import secrets

import pytest

from gst_ia_api.safeguards import (
    ConfigurationError,
    check_production_safeguards,
    is_production,
)


# ── Environment detection ─────────────────────────────────────────────────────

class TestIsProduction:
    def test_production_value_detected(self):
        assert is_production('production') is True
        assert is_production('PRODUCTION') is True
        assert is_production('prod') is True
        assert is_production('live') is True
        assert is_production('  production  ') is True

    def test_non_production_values(self):
        assert is_production('development') is False
        assert is_production('staging') is False
        assert is_production('test') is False
        assert is_production('') is False
        assert is_production(None) is False


# ── No-op outside production ──────────────────────────────────────────────────

class TestSafeguardsNoOpOutsideProduction:
    def test_dev_with_dev_jwt_secret_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':      'development',
            'JWT_SECRET_KEY': 'dev_secret_change_in_production',
            'GSTIA_S3_BUCKET': 'gst-ia-files',
        })   # no raise

    def test_no_env_var_does_not_raise(self):
        check_production_safeguards({
            'JWT_SECRET_KEY': 'dev_secret_change_in_production',
            'GSTIA_S3_BUCKET': 'gst-ia-files',
        })   # no raise

    def test_test_env_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':      'test',
            'JWT_SECRET_KEY': '',
            'GSTIA_S3_BUCKET': '',
        })   # no raise


# ── JWT_SECRET_KEY ────────────────────────────────────────────────────────────

class TestJwtSecretGuard:
    def test_production_with_dev_default_secret_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':       'production',
                'JWT_SECRET_KEY':  'dev_secret_change_in_production',
                'GSTIA_S3_BUCKET': 'real-production-bucket',
            })
        msg = str(exc_info.value)
        assert 'JWT_SECRET_KEY' in msg
        assert 'dev_secret_change_in_production' in msg
        assert 'production' in msg.lower()

    def test_production_with_empty_secret_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':       'production',
                'JWT_SECRET_KEY':  '',
                'GSTIA_S3_BUCKET': 'real-production-bucket',
            })
        assert 'JWT_SECRET_KEY' in str(exc_info.value)

    def test_production_with_unique_secret_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':            'production',
            'JWT_SECRET_KEY':       'this-is-a-real-randomly-generated-secret-9F3...',
            'GSTIA_S3_BUCKET':      'real-production-bucket',
            'GSTIA_ENCRYPTION_KEY': base64.b64encode(b'\xab' * 32).decode('ascii'),
        })   # no raise


# ── GSTIA_S3_BUCKET ───────────────────────────────────────────────────────────

class TestS3BucketGuard:
    def test_production_with_default_bucket_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':       'production',
                'JWT_SECRET_KEY':  'real-secret-123',
                'GSTIA_S3_BUCKET': 'gst-ia-files',
            })
        msg = str(exc_info.value)
        assert 'GSTIA_S3_BUCKET' in msg
        assert 'gst-ia-files' in msg

    def test_production_with_empty_bucket_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':       'production',
                'JWT_SECRET_KEY':  'real-secret-123',
                'GSTIA_S3_BUCKET': '',
            })
        assert 'GSTIA_S3_BUCKET' in str(exc_info.value)

    def test_production_with_real_bucket_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':            'production',
            'JWT_SECRET_KEY':       'real-secret-123',
            'GSTIA_S3_BUCKET':      'gstia-prod-uploads-ap-south-1',
            'GSTIA_ENCRYPTION_KEY': base64.b64encode(b'\xcd' * 32).decode('ascii'),
        })   # no raise


# ── GSTIA_ENCRYPTION_KEY ──────────────────────────────────────────────────────

def _real_b64_key(n_bytes: int = 32) -> str:
    """Return a fresh base64-encoded random key of `n_bytes` decoded length."""
    return base64.b64encode(secrets.token_bytes(n_bytes)).decode('ascii')


class TestEncryptionKeyGuard:
    def test_production_with_empty_encryption_key_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'real-secret-9F3',
                'GSTIA_S3_BUCKET':      'real-bucket',
                'GSTIA_ENCRYPTION_KEY': '',
            })
        msg = str(exc_info.value)
        assert 'GSTIA_ENCRYPTION_KEY' in msg
        assert 'empty' in msg.lower() or 'set a' in msg.lower()

    def test_production_with_config_placeholder_default_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'real-secret-9F3',
                'GSTIA_S3_BUCKET':      'real-bucket',
                'GSTIA_ENCRYPTION_KEY': 'dev_encryption_key_change_prod==',
            })
        msg = str(exc_info.value)
        assert 'GSTIA_ENCRYPTION_KEY' in msg
        assert 'dev_encryption_key_change_prod' in msg

    def test_production_with_env_example_placeholder_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'real-secret-9F3',
                'GSTIA_S3_BUCKET':      'real-bucket',
                'GSTIA_ENCRYPTION_KEY': 'change_me_32_bytes_base64_encoded=',
            })
        msg = str(exc_info.value)
        assert 'GSTIA_ENCRYPTION_KEY' in msg
        assert 'change_me_32_bytes_base64_encoded' in msg

    def test_production_with_too_short_decoded_key_refuses_to_boot(self):
        # 16 bytes = 128 bits — half of what AES-256-GCM requires
        short_key = base64.b64encode(b'\x00' * 16).decode('ascii')
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'real-secret-9F3',
                'GSTIA_S3_BUCKET':      'real-bucket',
                'GSTIA_ENCRYPTION_KEY': short_key,
            })
        msg = str(exc_info.value)
        assert 'GSTIA_ENCRYPTION_KEY' in msg
        assert 'AES-256-GCM' in msg or '32' in msg

    def test_production_with_valid_32_byte_key_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':            'production',
            'JWT_SECRET_KEY':       'real-secret-9F3',
            'GSTIA_S3_BUCKET':      'real-bucket',
            'GSTIA_ENCRYPTION_KEY': _real_b64_key(32),
        })   # no raise

    def test_dev_env_with_placeholder_does_not_raise(self):
        # Outside production the placeholder is acceptable so dev / test
        # configurations are not disrupted.
        check_production_safeguards({
            'GSTIA_ENV':            'development',
            'JWT_SECRET_KEY':       'dev_secret_change_in_production',
            'GSTIA_S3_BUCKET':      'gst-ia-files',
            'GSTIA_ENCRYPTION_KEY': 'dev_encryption_key_change_prod==',
        })   # no raise


# ── Multiple failures reported together ───────────────────────────────────────

class TestDevAuthBypassGuard:
    def test_production_with_bypass_true_refuses_to_boot(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'real-secret-9F3',
                'GSTIA_S3_BUCKET':      'real-bucket',
                'GSTIA_ENCRYPTION_KEY': _real_b64_key(32),
                'GSTIA_DEV_AUTH_BYPASS': 'true',
            })
        msg = str(exc_info.value)
        assert 'GSTIA_DEV_AUTH_BYPASS' in msg
        assert 'production' in msg.lower()

    def test_production_with_bypass_false_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':            'production',
            'JWT_SECRET_KEY':       'real-secret-9F3',
            'GSTIA_S3_BUCKET':      'real-bucket',
            'GSTIA_ENCRYPTION_KEY': _real_b64_key(32),
            'GSTIA_DEV_AUTH_BYPASS': 'false',
        })  # no raise

    def test_dev_env_with_bypass_true_does_not_raise(self):
        check_production_safeguards({
            'GSTIA_ENV':             'development',
            'GSTIA_DEV_AUTH_BYPASS': 'true',
        })  # no raise outside production


# ── Multiple failures reported together ───────────────────────────────────────

class TestCombinedFailures:
    def test_two_failures_reported_in_single_error(self):
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'dev_secret_change_in_production',
                'GSTIA_S3_BUCKET':      'gst-ia-files',
                'GSTIA_ENCRYPTION_KEY': _real_b64_key(32),
            })
        msg = str(exc_info.value)
        # Both variables must appear so the operator sees the full picture
        # rather than fixing one, redeploying, and discovering the other.
        assert 'JWT_SECRET_KEY' in msg
        assert 'GSTIA_S3_BUCKET' in msg

    def test_three_failures_reported_in_single_error(self):
        # All three placeholders → all three must be named in one error so
        # the operator fixes everything in a single redeploy cycle.
        with pytest.raises(ConfigurationError) as exc_info:
            check_production_safeguards({
                'GSTIA_ENV':            'production',
                'JWT_SECRET_KEY':       'dev_secret_change_in_production',
                'GSTIA_S3_BUCKET':      'gst-ia-files',
                'GSTIA_ENCRYPTION_KEY': 'dev_encryption_key_change_prod==',
            })
        msg = str(exc_info.value)
        assert 'JWT_SECRET_KEY' in msg
        assert 'GSTIA_S3_BUCKET' in msg
        assert 'GSTIA_ENCRYPTION_KEY' in msg
