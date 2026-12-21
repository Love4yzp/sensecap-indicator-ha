#!/usr/bin/env python3
"""Unit tests for the repo-local ./dev command wrapper."""

from __future__ import annotations

import argparse
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import dev


class DevCliTests(unittest.TestCase):
    def test_fullclean_is_a_top_level_command(self) -> None:
        args = dev.build_parser().parse_args(["fullclean"])

        self.assertIs(args.func, dev.cmd_fullclean)
        self.assertIs(args.ensure, dev.ensure_idf)

    def test_flash_recovers_from_idf_python_env_mismatch(self) -> None:
        popen_calls: list[list[str]] = []
        run_calls: list[list[str]] = []
        mismatch = (
            "'/Users/spencer/.espressif/python_env/idf5.4_py3.14_env/bin/python' "
            "is currently active in the environment while the project was configured "
            "with '/Users/spencer/.espressif/python_env/idf5.4_py3.13_env/bin/python'. "
            "Run 'idf.py fullclean' to start again.\n"
        )
        popen_results = [
            FakePopen(["idf.py", "-b", "460800", "flash"], [mismatch], 1),
            FakePopen(["idf.py", "fullclean"], ["cleaned\n"], 0),
        ]

        def fake_popen(cmd: list[str], **kwargs: object) -> "FakePopen":
            popen_calls.append(cmd)
            return popen_results.pop(0)

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            run_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0)

        args = argparse.Namespace(port=None, baud=460800)
        with (
            mock.patch("dev.subprocess.Popen", side_effect=fake_popen),
            mock.patch("dev.subprocess.run", side_effect=fake_run),
        ):
            self.assertEqual(dev.cmd_flash(args), 0)

        self.assertEqual(popen_calls, [["idf.py", "-b", "460800", "flash"], ["idf.py", "fullclean"]])
        self.assertEqual(run_calls, [["idf.py", "-b", "460800", "flash"]])

    def test_run_idf_capture_streams_output_before_returning(self) -> None:
        def fake_popen(cmd: list[str], **kwargs: object) -> "FakePopen":
            return FakePopen(cmd, ["line one\n", "line two\n"], 0)

        stdout = io.StringIO()
        with mock.patch("dev.subprocess.Popen", side_effect=fake_popen), redirect_stdout(stdout):
            result = dev.run_idf_capture(["flash"])

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "line one\nline two\n")
        self.assertIn("line one\nline two\n", stdout.getvalue())

    def test_sim_and_sim_shot_are_top_level_commands(self) -> None:
        sim_args = dev.build_parser().parse_args(["sim", "--tile", "1", "--settings"])
        self.assertIs(sim_args.func, dev.cmd_sim)
        self.assertIs(sim_args.ensure, dev.ensure_sim)
        self.assertEqual(sim_args.tile, 1)
        self.assertTrue(sim_args.settings)

        shot_args = dev.build_parser().parse_args(["sim-shot", "-o", "/tmp/shots"])
        self.assertIs(shot_args.func, dev.cmd_sim_shot)
        self.assertIs(shot_args.ensure, dev.ensure_sim)
        self.assertEqual(shot_args.output_dir, "/tmp/shots")

    def test_ensure_sim_exits_127_when_tools_missing(self) -> None:
        stderr = io.StringIO()
        with (
            mock.patch("dev.shutil.which", return_value=None),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as ctx,
        ):
            dev.ensure_sim()
        self.assertEqual(ctx.exception.code, 127)
        self.assertIn("cmake", stderr.getvalue())

    def test_resolve_sim_lvgl_dir_honors_explicit_then_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_lvgl = Path(tmp) / "env_lvgl"
            cli_lvgl = Path(tmp) / "cli_lvgl"
            with mock.patch.dict("dev.os.environ", {"LVGL_DIR": str(env_lvgl)}, clear=False):
                self.assertEqual(dev.resolve_sim_lvgl_dir(None), env_lvgl.resolve())
                self.assertEqual(dev.resolve_sim_lvgl_dir(str(cli_lvgl)), cli_lvgl.resolve())

    def test_cmd_sim_builds_and_launches_with_env(self) -> None:
        calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            env = kwargs.get("env")
            calls.append((cmd, dict(env) if isinstance(env, dict) else None))
            return subprocess.CompletedProcess(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp:
            build_dir = Path(tmp) / "build"
            lvgl_dir = Path(tmp) / "lvgl"
            args = argparse.Namespace(
                build_dir=str(build_dir),
                lvgl_dir=str(lvgl_dir),
                clean=False,
                build_only=False,
                tile=2,
                settings=True,
            )
            with mock.patch("dev.subprocess.run", side_effect=fake_run):
                self.assertEqual(dev.cmd_sim(args), 0)

        self.assertEqual(len(calls), 3)
        self.assertIn(f"-DLVGL_DIR={lvgl_dir.resolve()}", calls[0][0])
        self.assertEqual(calls[1][0][:2], ["cmake", "--build"])
        self.assertEqual(calls[2][0], [str(dev.sim_binary_path(build_dir.resolve()))])
        assert calls[2][1] is not None
        self.assertEqual(calls[2][1]["SIM_TILE"], "2")
        self.assertEqual(calls[2][1]["SIM_OPEN_SETTINGS"], "1")

    def test_cmd_sim_shot_captures_all_four_headless_pngs(self) -> None:
        calls: list[tuple[list[str], dict[str, str] | None]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            env = kwargs.get("env")
            calls.append((cmd, dict(env) if isinstance(env, dict) else None))
            return subprocess.CompletedProcess(cmd, 0)

        with tempfile.TemporaryDirectory() as tmp:
            build_dir = Path(tmp) / "build"
            output_dir = Path(tmp) / "shots"
            lvgl_dir = Path(tmp) / "lvgl"
            args = argparse.Namespace(
                build_dir=str(build_dir),
                output_dir=str(output_dir),
                lvgl_dir=str(lvgl_dir),
                clean=False,
            )
            with mock.patch("dev.subprocess.run", side_effect=fake_run):
                self.assertEqual(dev.cmd_sim_shot(args), 0)

            self.assertEqual(len(calls), 6)  # configure + build + 4 captures
            shot_calls = calls[2:]
            expected = [
                ("tile0.png", "SIM_TILE", "0"),
                ("tile1.png", "SIM_TILE", "1"),
                ("tile2.png", "SIM_TILE", "2"),
                ("settings.png", "SIM_OPEN_SETTINGS", "1"),
            ]
            for (cmd, env), (name, key, val) in zip(shot_calls, expected):
                self.assertEqual(cmd, [str(dev.sim_binary_path(build_dir.resolve()))])
                assert env is not None
                self.assertEqual(env["SDL_VIDEODRIVER"], "dummy")
                self.assertEqual(env["SIM_SCREENSHOT"], str(output_dir.resolve() / name))
                self.assertEqual(env[key], val)


class FakePopen:
    def __init__(self, cmd: list[str], stdout_lines: list[str], returncode: int) -> None:
        self.cmd = cmd
        self.stdout = iter(stdout_lines)
        self._returncode = returncode

    def wait(self) -> int:
        return self._returncode


if __name__ == "__main__":
    unittest.main(verbosity=2)
