"""Unit tests for scripts/system_health_monitor.py."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "scripts"))

import system_health_monitor as shm  # noqa: E402


def _mock_process(pid: int, name: str, mem: float, cpu: float) -> MagicMock:
    proc = MagicMock()
    proc.info = {
        "pid": pid,
        "name": name,
        "memory_percent": mem,
        "cpu_percent": cpu,
    }
    return proc


def test_validate_thresholds_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        shm.validate_thresholds(shm.Thresholds(cpu_percent=0))
    with pytest.raises(ValueError):
        shm.validate_thresholds(shm.Thresholds(memory_percent=105))
    with pytest.raises(ValueError):
        shm.validate_thresholds(shm.Thresholds(disk_percent=-1))
    with pytest.raises(ValueError):
        shm.validate_thresholds(shm.Thresholds(max_processes=0))


def test_evaluate_system_health_healthy() -> None:
    mem = SimpleNamespace(percent=45.0, used=4 * 1024**3, total=16 * 1024**3)
    disk = SimpleNamespace(percent=50.0, used=100 * 1024**3, total=200 * 1024**3)
    procs = [
        _mock_process(101, "python", 12.5, 5.0),
        _mock_process(202, "nginx", 3.2, 1.0),
    ]

    with (
        patch.object(shm.psutil, "cpu_percent", return_value=25.0),
        patch.object(shm.psutil, "virtual_memory", return_value=mem),
        patch.object(shm.psutil, "disk_usage", return_value=disk),
        patch.object(shm.psutil, "process_iter", return_value=procs),
    ):
        report = shm.evaluate_system_health(
            thresholds=shm.Thresholds(80, 80, 85, 500),
            disk_path="/",
            cpu_sample_seconds=0.0,
            top_n=2,
        )

    assert report.healthy is True
    assert report.alerts == []
    assert report.cpu_percent == 25.0
    assert report.memory_percent == 45.0
    assert report.disk_percent == 50.0
    assert report.process_count == 2
    assert report.top_processes[0]["name"] == "python"


def test_evaluate_system_health_triggers_all_alerts() -> None:
    mem = SimpleNamespace(percent=91.4, used=14 * 1024**3, total=16 * 1024**3)
    disk = SimpleNamespace(percent=92.0, used=184 * 1024**3, total=200 * 1024**3)
    procs = [
        _mock_process(1, "worker-a", 30.0, 40.0),
        _mock_process(2, "worker-b", 20.0, 35.0),
        _mock_process(3, "worker-c", 10.0, 20.0),
    ]

    with (
        patch.object(shm.psutil, "cpu_percent", return_value=88.5),
        patch.object(shm.psutil, "virtual_memory", return_value=mem),
        patch.object(shm.psutil, "disk_usage", return_value=disk),
        patch.object(shm.psutil, "process_iter", return_value=procs),
    ):
        report = shm.evaluate_system_health(
            thresholds=shm.Thresholds(80, 80, 85, 2),
            disk_path="/",
            cpu_sample_seconds=0.0,
        )

    assert report.healthy is False
    assert len(report.alerts) == 4
    assert any("CPU usage" in alert for alert in report.alerts)
    assert any("Memory usage" in alert for alert in report.alerts)
    assert any("Disk usage" in alert for alert in report.alerts)
    assert any("process count" in alert for alert in report.alerts)


def test_collect_top_processes_skips_inaccessible_processes() -> None:
    bad_proc = MagicMock()
    type(bad_proc).info = property(
        lambda _self: (_ for _ in ()).throw(psutil.AccessDenied(pid=99))
    )
    good_proc = _mock_process(42, "bash", 1.2, 0.4)

    with patch.object(shm.psutil, "process_iter", return_value=[bad_proc, good_proc]):
        count, top = shm.collect_top_processes(limit=5)

    assert count == 1
    assert top[0]["pid"] == 42


def test_main_writes_log_file_and_returns_alert_exit_code(tmp_path: Path) -> None:
    log_path = tmp_path / "health.log"
    fake_report = shm.HealthReport(
        timestamp="2026-01-01T00:00:00Z",
        cpu_percent=95.0,
        memory_percent=40.0,
        memory_used_gb=6.4,
        memory_total_gb=16.0,
        disk_path="/",
        disk_percent=30.0,
        disk_used_gb=60.0,
        disk_total_gb=200.0,
        process_count=120,
        top_processes=[{"pid": 1, "name": "stress", "memory_percent": 5.0, "cpu_percent": 90.0}],
        alerts=["CPU usage 95.0% exceeded threshold 80.0%"],
    )

    with patch.object(shm, "evaluate_system_health", return_value=fake_report):
        exit_code = shm.main(["--log-file", str(log_path), "--count", "1"])

    logging.getLogger("system_health_monitor").handlers.clear()
    assert exit_code == 1
    contents = log_path.read_text(encoding="utf-8")
    assert "ALERT: CPU usage 95.0% exceeded threshold 80.0%" in contents
    assert "stress(pid=1" in contents
