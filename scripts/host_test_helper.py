#!/usr/bin/env python3
"""Shared C host-test compilation and execution helper for scripts/test_*.py."""

from __future__ import annotations

import subprocess
import tempfile
import textwrap
from pathlib import Path
from typing import Iterable, Mapping


ROOT = Path(__file__).resolve().parent.parent


def compile_and_run_c_test(
    harness_code: str,
    sources: Iterable[Path | str],
    include_dirs: Iterable[Path | str] = (),
    *,
    defines: Iterable[str] = (),
    extra_cflags: Iterable[str] = (),
    ldflags: Iterable[str] = (),
    stub_headers: Mapping[str, str] | None = None,
    timeout: float = 5.0,
    binary_name: str = "host_test",
) -> subprocess.CompletedProcess[str]:
    """Compile a C11 host harness with strict warnings and run it."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        harness_path = tmp / f"{binary_name}.c"
        binary_path = tmp / binary_name
        harness_path.write_text(textwrap.dedent(harness_code), encoding="utf-8")

        cmd = [
            "cc",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            *extra_cflags,
        ]
        for define in defines:
            cmd.append(f"-D{define}")

        if stub_headers:
            stubs_dir = tmp / "stubs"
            for rel_path, content in stub_headers.items():
                dest = stubs_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(textwrap.dedent(content), encoding="utf-8")
            cmd.extend(["-I", str(stubs_dir)])

        for inc in include_dirs:
            cmd.extend(["-I", str(inc)])

        cmd.append(str(harness_path))
        cmd.extend(str(src) for src in sources)
        cmd.extend(ldflags)
        cmd.extend(["-o", str(binary_path)])

        subprocess.run(cmd, cwd=ROOT, check=True)
        return subprocess.run(
            [str(binary_path)],
            cwd=ROOT,
            check=True,
            text=True,
            timeout=timeout,
        )
