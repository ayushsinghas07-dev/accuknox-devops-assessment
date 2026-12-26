"""Unit tests for scripts/application_health_checker.py."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

import application_health_checker as ahc  # noqa: E402


def _mock_response(status_code: int) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    return response


def test_check_application_success_200() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(200)

    result = ahc.check_application("https://example.com", timeout=3.0, session=session)

    assert result.is_up is True
    assert result.status == "UP"
    assert result.status_code == 200
    assert result.latency_ms is not None
    session.get.assert_called_once_with(
        "https://example.com",
        timeout=3.0,
        allow_redirects=True,
        verify=True,
    )


def test_check_application_http_server_error_503() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(503)

    result = ahc.check_application("https://example.com", session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert result.status_code == 503
    assert "503" in result.detail


def test_check_application_http_client_error_404() -> None:
    session = MagicMock()
    session.get.return_value = _mock_response(404)

    result = ahc.check_application("https://example.com/missing", session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert result.status_code == 404


def test_check_application_connection_failure() -> None:
    session = MagicMock()
    session.get.side_effect = requests.exceptions.ConnectionError("Connection refused")

    result = ahc.check_application("http://localhost:9999", session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert result.status_code is None
    assert "Connection error" in result.detail


def test_check_application_dns_failure() -> None:
    session = MagicMock()
    session.get.side_effect = requests.exceptions.ConnectionError(
        "Failed to resolve 'nonexistent.invalid' (getaddrinfo failed)"
    )

    result = ahc.check_application("https://nonexistent.invalid", session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert "DNS resolution error" in result.detail


def test_check_application_timeout() -> None:
    session = MagicMock()
    session.get.side_effect = requests.exceptions.Timeout("Read timed out")

    result = ahc.check_application("https://example.com", timeout=2.0, session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert result.status_code is None
    assert "timed out" in result.detail.lower()


def test_check_application_ssl_error() -> None:
    session = MagicMock()
    session.get.side_effect = requests.exceptions.SSLError("certificate verify failed")

    result = ahc.check_application("https://self-signed.local", session=session)

    assert result.is_up is False
    assert result.status == "DOWN"
    assert "TLS/SSL error" in result.detail


@pytest.mark.parametrize(
    "bad_url",
    [
        "example.com",
        "ftp://example.com",
        "http://",
        "",
    ],
)
def test_check_application_invalid_url(bad_url: str) -> None:
    with pytest.raises(ValueError):
        ahc.check_application(bad_url)


def test_main_returns_exit_code_2_for_invalid_url() -> None:
    assert ahc.main(["not-a-valid-url"]) == 2


def test_main_logs_repeated_checks(tmp_path: Path) -> None:
    log_path = tmp_path / "app_health.log"
    up_result = ahc.CheckResult(
        timestamp="2026-01-01T00:00:00Z",
        url="https://example.com",
        status="UP",
        status_code=200,
        latency_ms=42.5,
        detail="HTTP 200 response received",
    )

    with patch.object(ahc, "check_application", return_value=up_result) as mock_check:
        exit_code = ahc.main(
            [
                "https://example.com",
                "--count",
                "2",
                "--interval",
                "0",
                "--log-file",
                str(log_path),
            ]
        )

    logging.getLogger("application_health_checker").handlers.clear()
    assert exit_code == 0
    assert mock_check.call_count == 2
    content = log_path.read_text(encoding="utf-8")
    assert content.count("STATUS=UP") == 2
