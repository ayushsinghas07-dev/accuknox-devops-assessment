"""System health monitor for CPU, memory, disk usage, and running processes."""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil


@dataclass(frozen=True)
class Thresholds:
    cpu_percent: float = 80.0
    memory_percent: float = 80.0
    disk_percent: float = 85.0
    max_processes: int = 500


@dataclass
class HealthReport:
    timestamp: str
    cpu_percent: float
    memory_percent: float
    memory_used_gb: float
    memory_total_gb: float
    disk_path: str
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    process_count: int
    top_processes: list[dict[str, Any]] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return len(self.alerts) == 0


def default_disk_path() -> str:
    return os.path.abspath(os.sep)


def bytes_to_gb(value: int | float) -> float:
    return round(value / (1024 ** 3), 2)


def configure_logging(log_file: str | None) -> logging.Logger:
    logger = logging.getLogger("system_health_monitor")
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


def validate_thresholds(thresholds: Thresholds) -> None:
    for name, value in (
        ("cpu-threshold", thresholds.cpu_percent),
        ("memory-threshold", thresholds.memory_percent),
        ("disk-threshold", thresholds.disk_percent),
    ):
        if not 0 < value <= 100:
            raise ValueError(f"--{name} must be between 0 and 100 (got {value})")
    if thresholds.max_processes <= 0:
        raise ValueError(
            f"--max-processes must be greater than 0 (got {thresholds.max_processes})"
        )


def collect_top_processes(limit: int = 5) -> tuple[int, list[dict[str, Any]]]:
    processes: list[dict[str, Any]] = []
    for proc in psutil.process_iter(attrs=["pid", "name", "memory_percent", "cpu_percent"]):
        try:
            info = proc.info
            processes.append(
                {
                    "pid": info.get("pid"),
                    "name": info.get("name") or "unknown",
                    "memory_percent": round(info.get("memory_percent") or 0.0, 2),
                    "cpu_percent": round(info.get("cpu_percent") or 0.0, 2),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    processes.sort(
        key=lambda item: (item["memory_percent"], item["cpu_percent"]),
        reverse=True,
    )
    return len(processes), processes[:limit]


def evaluate_system_health(
    thresholds: Thresholds,
    disk_path: str | None = None,
    cpu_sample_seconds: float = 1.0,
    top_n: int = 5,
) -> HealthReport:
    validate_thresholds(thresholds)
    target_disk = disk_path or default_disk_path()

    # Prime per-process CPU counters before the sampling interval.
    if cpu_sample_seconds > 0:
        for proc in psutil.process_iter():
            try:
                proc.cpu_percent(interval=None)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

    cpu_pct = round(psutil.cpu_percent(interval=cpu_sample_seconds), 2)
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(target_disk)
    proc_count, top_procs = collect_top_processes(limit=top_n)

    alerts: list[str] = []
    if cpu_pct > thresholds.cpu_percent:
        alerts.append(
            f"CPU usage {cpu_pct:.1f}% exceeded threshold {thresholds.cpu_percent:.1f}%"
        )
    if memory.percent > thresholds.memory_percent:
        alerts.append(
            f"Memory usage {memory.percent:.1f}% exceeded threshold {thresholds.memory_percent:.1f}%"
        )
    if disk.percent > thresholds.disk_percent:
        alerts.append(
            f"Disk usage on {target_disk} is {disk.percent:.1f}%, exceeded threshold {thresholds.disk_percent:.1f}%"
        )
    if proc_count > thresholds.max_processes:
        alerts.append(
            f"Running process count {proc_count} exceeded threshold {thresholds.max_processes}"
        )

    return HealthReport(
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        cpu_percent=cpu_pct,
        memory_percent=round(memory.percent, 2),
        memory_used_gb=bytes_to_gb(memory.used),
        memory_total_gb=bytes_to_gb(memory.total),
        disk_path=target_disk,
        disk_percent=round(disk.percent, 2),
        disk_used_gb=bytes_to_gb(disk.used),
        disk_total_gb=bytes_to_gb(disk.total),
        process_count=proc_count,
        top_processes=top_procs,
        alerts=alerts,
    )


def log_report(report: HealthReport, logger: logging.Logger) -> None:
    logger.info(
        "Metrics | CPU: %.1f%% | Memory: %.1f%% (%.2f/%.2f GiB) | Disk(%s): %.1f%% (%.2f/%.2f GiB) | Processes: %d",
        report.cpu_percent,
        report.memory_percent,
        report.memory_used_gb,
        report.memory_total_gb,
        report.disk_path,
        report.disk_percent,
        report.disk_used_gb,
        report.disk_total_gb,
        report.process_count,
    )

    if report.top_processes:
        formatted = ", ".join(
            f"{p['name']}(pid={p['pid']}, mem={p['memory_percent']:.1f}%, cpu={p['cpu_percent']:.1f}%)"
            for p in report.top_processes
        )
        logger.info("Top processes: %s", formatted)

    if report.healthy:
        logger.info("System status: HEALTHY (all metrics within thresholds)")
    else:
        for alert in report.alerts:
            logger.warning("ALERT: %s", alert)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Monitor CPU, memory, disk usage, and running processes against configurable thresholds."
    )
    parser.add_argument("--cpu-threshold", type=float, default=80.0, help="CPU usage alert threshold (%%)")
    parser.add_argument("--memory-threshold", type=float, default=80.0, help="Memory usage alert threshold (%%)")
    parser.add_argument("--disk-threshold", type=float, default=85.0, help="Disk usage alert threshold (%%)")
    parser.add_argument("--max-processes", type=int, default=500, help="Maximum running process count before alerting")
    parser.add_argument("--disk-path", default=default_disk_path(), help="Filesystem path to check disk usage")
    parser.add_argument("--top-n", type=int, default=5, help="Number of top processes to display")
    parser.add_argument("--cpu-sample", type=float, default=1.0, help="CPU sampling interval in seconds")
    parser.add_argument("--log-file", default="system_health.log", help="Path to the output log file")
    parser.add_argument("--interval", type=float, default=10.0, help="Seconds between checks when repeating")
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Number of monitoring cycles to run (0 runs continuously until interrupted)",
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
    if args.top_n < 0:
        print("Error: --top-n must be >= 0", file=sys.stderr)
        return 2

    thresholds = Thresholds(
        cpu_percent=args.cpu_threshold,
        memory_percent=args.memory_threshold,
        disk_percent=args.disk_threshold,
        max_processes=args.max_processes,
    )

    try:
        validate_thresholds(thresholds)
        logger = configure_logging(args.log_file)
    except (ValueError, OSError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    exit_code = 0
    iteration = 0

    try:
        while True:
            iteration += 1
            report = evaluate_system_health(
                thresholds=thresholds,
                disk_path=args.disk_path,
                cpu_sample_seconds=args.cpu_sample,
                top_n=args.top_n,
            )
            log_report(report, logger)
            if not report.healthy:
                exit_code = 1

            if args.count != 0 and iteration >= args.count:
                break

            if args.interval > 0:
                time.sleep(args.interval)
    except KeyboardInterrupt:
        logger.info("Monitoring interrupted by user.")
    except (FileNotFoundError, PermissionError, OSError, psutil.Error) as exc:
        logger.error("Failed to collect system metrics: %s", exc)
        return 2

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
