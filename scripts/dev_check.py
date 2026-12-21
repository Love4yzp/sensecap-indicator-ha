#!/usr/bin/env python3
"""Run local development checks for the ESP32S3 screen firmware."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

HOST_CHECKS: tuple[tuple[str, list[str]], ...] = (
    ("View event delivery", ["python3", "scripts/test_view_event_delivery.py"]),
    ("Button press state", ["python3", "scripts/test_button_press_state.py"]),
    ("Wi-Fi scan worker", ["python3", "scripts/test_wifi_scan_worker.py"]),
    ("Wi-Fi scan UI state", ["python3", "scripts/test_wifi_scan_ui_state.py"]),
    ("Wi-Fi IP view contract", ["python3", "scripts/test_wifi_ip_view_contract.py"]),
    ("Architecture scan unit tests", ["python3", "scripts/test_architecture_scan.py"]),
    ("Architecture scan", ["python3", "scripts/architecture_scan.py"]),
    ("Project knowledge", ["python3", "scripts/test_project_knowledge.py"]),
    ("RGB LCD & BSP config", ["python3", "scripts/test_lcd_rgb_config.py"]),
    ("UI geometry", ["python3", "scripts/test_ui_geometry.py"]),
    ("Click deploy package", ["python3", "scripts/test_click_deploy_package.py"]),
    ("Next SemVer", ["python3", "scripts/test_next_version.py"]),
    ("GitHub CI/CD", ["python3", "scripts/test_github_workflows.py"]),
    ("Development CLI", ["python3", "scripts/test_dev_cli.py"]),
    ("LVGL health diagnostics", ["python3", "scripts/test_lvgl_health.py"]),
    ("Entity registry and core", ["python3", "scripts/test_entity_core.py"]),
    ("HA transport configuration", ["python3", "scripts/test_ha_transport_config.py"]),
    ("HA TLS trust & CA storage", ["python3", "scripts/test_ha_tls.py"]),
    ("Native API protocol", ["python3", "scripts/test_native_api_protocol.py"]),
    ("Native Noise wire format", ["python3", "scripts/test_native_api_noise.py"]),
    ("HA switch synchronization", ["python3", "scripts/test_ha_switch_sync.py"]),
    ("HA switch protocol", ["python3", "scripts/test_ha_switch_protocol.py"]),
    ("Nav and binding contract", ["python3", "scripts/test_nav_and_binding_contract.py"]),
    ("Pages layout and font parity", ["python3", "scripts/test_pages_layout_and_fonts.py"]),
    ("COBS framing", ["python3", "scripts/test_cobs.py"]),
    ("Utility helpers", ["python3", "scripts/test_indicator_util.py"]),
    ("Sensor model parser & cache", ["python3", "scripts/test_sensor_model.py"]),
    ("RP2040 protocol constants", ["python3", "scripts/verify_rp2040_protocol.py"]),
    ("SDL2 simulator headless smoke", ["python3", "scripts/test_sim_smoke.py"]),
)


def run_streaming(label: str, cmd: list[str]) -> None:
    print(f"\n==> {label}", flush=True)
    print("$ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def run_captured(check: tuple[str, list[str]]) -> tuple[str, list[str], int, float, str]:
    label, cmd = check
    start = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return label, cmd, proc.returncode, time.monotonic() - start, proc.stdout


def run_host_checks(jobs: int) -> bool:
    t0 = time.monotonic()
    if jobs <= 1:
        for label, cmd in HOST_CHECKS:
            run_streaming(label, cmd)
        print(f"\nHost checks passed ({len(HOST_CHECKS)} suites, {time.monotonic() - t0:.2f}s)")
        return True

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(run_captured, HOST_CHECKS))

    failures: list[tuple[str, list[str], int, str]] = []
    for label, cmd, rc, elapsed, output in results:
        status = "OK" if rc == 0 else f"FAIL (rc={rc})"
        print(f"  [{status}] {label} ({elapsed:.2f}s)", flush=True)
        if rc != 0:
            failures.append((label, cmd, rc, output))

    if failures:
        for label, cmd, rc, output in failures:
            print(f"\n==> FAILED: {label} (exit {rc})", file=sys.stderr)
            print("$ " + " ".join(cmd), file=sys.stderr)
            print(output, file=sys.stderr)
        return False

    print(
        f"\nHost checks passed ({len(HOST_CHECKS)} suites in {time.monotonic() - t0:.2f}s, jobs={jobs})",
        flush=True,
    )
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-build",
        action="store_true",
        help="run host checks only; useful when ESP-IDF is unavailable",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=min(8, os.cpu_count() or 4),
        help="parallel worker count for host checks (use 1 for serial verbose output)",
    )
    args = parser.parse_args()

    print("\n==> Host checks", flush=True)
    if not run_host_checks(args.jobs):
        return 1

    if not args.skip_build:
        print("\n==> Firmware build", flush=True)
        run_streaming("ESP32-S3 clean build", ["./dev", "build"])
    else:
        print("\n==> Firmware build", flush=True)
        print("SKIPPED: --skip-build was requested", flush=True)

    print("\n==> Hardware smoke", flush=True)
    print(
        "NOT RUN: manual hardware verification is required; "
        "see docs/stability/hardware-smoke-checklist.md",
        flush=True,
    )

    print("\ndev_check: OK (hardware smoke pending)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        print(f"\ndev_check: failed with exit code {exc.returncode}", file=sys.stderr)
        raise SystemExit(exc.returncode)
