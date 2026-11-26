"""
Unit tests for configuration loading and TTL validation.
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from hap.config import load_config, validate_config


def test_default_ttl() -> None:
    """Test default TTL is 90 seconds."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                config = load_config()
                assert config.request_ttl_seconds == 90


def test_ttl_from_environment() -> None:
    """Test TTL loaded from environment variable."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
        "HAP_REQUEST_TTL_SECONDS": "120",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                config = load_config()
                assert config.request_ttl_seconds == 120


def test_ttl_range_validation_too_low() -> None:
    """Test TTL validation rejects values ≤ 0."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
        "HAP_REQUEST_TTL_SECONDS": "0",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                with pytest.raises(ValueError, match="must be greater than 0"):
                    load_config()


def test_ttl_range_validation_too_high() -> None:
    """Test TTL validation rejects values > 86400."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
        "HAP_REQUEST_TTL_SECONDS": "86401",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                with pytest.raises(ValueError, match="must be at most 86400"):
                    load_config()


def test_ttl_range_validation_max_valid() -> None:
    """Test TTL validation accepts 86400 (maximum valid)."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
        "HAP_REQUEST_TTL_SECONDS": "86400",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                config = load_config()
                assert config.request_ttl_seconds == 86400


def test_ttl_range_validation_min_valid() -> None:
    """Test TTL validation accepts 1 (minimum valid)."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
        "HAP_REQUEST_TTL_SECONDS": "1",
    }

    with patch.dict(os.environ, env, clear=True):
        with patch("pathlib.Path.exists", return_value=True):
            with patch("pathlib.Path.is_dir", return_value=True):
                config = load_config()
                assert config.request_ttl_seconds == 1


def test_missing_db_host() -> None:
    """Test config loading fails without HAP_DB_HOST."""
    env = {
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/tmp/secrets",
    }

    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(ValueError, match="HAP_DB_HOST"):
            load_config()


def test_missing_secret_dir() -> None:
    """Test config loading fails without HAP_SECRET_DIR."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
    }

    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(ValueError, match="HAP_SECRET_DIR"):
            load_config()


def test_secret_dir_not_exists() -> None:
    """Test config loading fails if secret directory does not exist."""
    env = {
        "HAP_DB_HOST": "localhost",
        "HAP_DB_PORT": "5432",
        "HAP_DB_NAME": "hap",
        "HAP_SECRET_DIR": "/nonexistent/path",
    }

    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(ValueError, match="does not exist"):
            load_config()
