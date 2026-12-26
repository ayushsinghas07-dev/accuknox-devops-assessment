"""HTTP/HTTPS application uptime and health checker."""

from __future__ import annotations

import argparse
import logging
import socket
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests


@dataclass(frozen=True)
class CheckResult:
    timestamp: str
    url: str
    status: str
    status_code: int | None
    latency_ms: float | None
    detail: str

    @property
    def is_up(self) -> bool:
        return self.status == "UP"


def configure_logging(log_file: str | None) -> logging.Logger:
    logger = logging.getLogger("application_health_checker")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    formatter.converter = time.gmtime

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(
            f"Invalid URL '{url}': expected an absolute http:// or https:// URL"
        )


def _is_dns_error(exc: BaseException) -> bool:
    message = str(exc).lower()
    if isinstance(exc, socket.gaierror):
        return True
    dns_markers = (
        "name or service not known",
        "failed to resolve",
        "getaddrinfo failed",
        "nodename nor servname provided",
        "temporary failure in name resolution",
    )
    return any(marker in message for marker in dns_markers)


def check_application(
    url: str,
    timeout: float = 5.0,
    verify_tls: bool = True,
    session: requests.Session | None = None,
) -> CheckResult:
    """Check a single URL and classify it as UP (HTTP 2xx-3xx) or DOWN."""
    validate_url(url)
    if timeout <= 0:
        raise ValueError(f"Timeout must be greater than 0 seconds (got {timeout})")

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    client = session or requests
    start = time.perf_counter()

    try:
        response = client.get(
            url,
            timeout=timeout,
            allow_redirects=True,
            verify=verify_tls,
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        code = response.status_code

        if 200 <= code < 400:
            return CheckResult(
                timestamp=timestamp,
                url=url,
                status="UP",
                status_code=code,
                latency_ms=latency_ms,
                detail=f"HTTP {code} response received",
            )

        return CheckResult(
            timestamp=timestamp,
            url=url,
            status="DOWN",
            status_code=code,
            latency_ms=latency_ms,
            detail=f"Unexpected HTTP status {code}",
        )
    except requests.exceptions.Timeout:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return CheckResult(
            timestamp=timestamp,
            url=url,
            status="DOWN",
            status_code=None,
            latency_ms=latency_ms,
            detail=f"Request timed out after {timeout:.1f}s",
        )
    except requests.exceptions.SSLError as exc:
        return CheckResult(
            timestamp=timestamp,
            url=url,
            status="DOWN",
            status_code=None,
            latency_ms=None,
            detail=f"TLS/SSL error: {exc}",
        )
    except requests.exceptions.ConnectionError as exc:
        reason = "DNS resolution error" if _is_dns_error(exc) else "Connection error"
        return CheckResult(
            timestamp=timestamp,
            url=url,
            status="DOWN",
            status_code=None,
            latency_ms=None,
            detail=f"{reason}: {exc}",
        )
    except requests.exceptions.RequestException as exc:
        return CheckResult(
            timestamp=timestamp,
            url=url,
            status="DOWN",
            status_code=None,
            latency_ms=None,
            detail=f"Request failed: {exc}",
        )


def log_result(result: CheckResult, logger: logging.Logger) -> None:
    latency_text = f"{result.latency_ms:.2f}ms" if result.latency_ms is not None else "n/a"
    code_text = str(result.status_code) if result.status_code is not None else "n/a"
    message = (
        f"URL={result.url} | STATUS={result.status} | HTTP={code_text} "
        f"| LATENCY={latency_text} | DETAIL={result.detail}"
    )
    if result.is_up:
        logger.info("%s", message)
    else:
        logger.warning("%s", message)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check whether an HTTP/HTTPS application is UP (2xx-3xx) or DOWN."
    )
    parser.add_argument("url", help="Target application URL (http:// or https://)")
    parser.add_argument("--timeout", type=float, default=5.0, help="Request timeout in seconds")
    parser.add_argument("--interval", type=float, default=10.0, help="Seconds between repeated checks")
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of checks to execute (0 runs continuously until interrupted)",
    )
    parser.add_argument("--log-file", default="application_health.log", help="Path to the output log file")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS certificate verification (for local self-signed certs only)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.count < 0:
        print("Error: --count must be >= 0", file=sys.stderr)
        return 2
    if args.interval < 0:
        print("Error: --interval must be >= 0", file=sys.stderr)
        return 2

    try:
        validate_url(args.url)
        if args.timeout <= 0:
            raise ValueError(f"--timeout must be greater than 0 (got {args.timeout})")
        logger = configure_logging(args.log_file)
    except (ValueError, OSError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.insecure:
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        logger.warning("TLS certificate verification is disabled (--insecure).")

    exit_code = 0
    iteration = 0

    try:
        while True:
            iteration += 1
            result = check_application(
                url=args.url,
                timeout=args.timeout,
                verify_tls=not args.insecure,
            )
            log_result(result, logger)
            if not result.is_up:
                exit_code = 1

            if args.count != 0 and iteration >= args.count:
                break

            if args.interval > 0:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        logger.info("Health checking interrupted by user.")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
