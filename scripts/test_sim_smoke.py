#!/usr/bin/env python3
"""Headless SDL2 simulator smoke tests and PNG render validation."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib


ROOT = Path(__file__).resolve().parent.parent
SIM_DIR = ROOT / "sim"
SIM_CMAKE = SIM_DIR / "CMakeLists.txt"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EXPECTED_WIDTH = 480
EXPECTED_HEIGHT = 480

# Guardrails against blank, solid, transparent, or non-switching frames while
# leaving wide headroom for layout refreshes (e.g. M3 Flex/Grid refactors).
MIN_UNIQUE_RGB_COLORS = 16
MIN_NON_DOMINANT_RATIO = 0.02
MIN_INTER_RENDER_DIFF_RATIO = 0.02
MIN_OPAQUE_PIXEL_RATIO = 0.50

SIM_BUILD_TIMEOUT_SECONDS = 300
SIM_RUN_TIMEOUT_SECONDS = 30

COLOR_TYPE_BPP = {
    0: 1,  # Grayscale
    2: 3,  # Truecolor RGB
    4: 2,  # Grayscale + Alpha
    6: 4,  # Truecolor RGBA
}


def strip_cmake_comments(text: str) -> str:
    """Remove `#` line comments from CMakeLists text."""
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def has_sdl2() -> bool:
    """Return True iff `pkg-config --exists sdl2` succeeds."""
    if shutil.which("pkg-config") is None:
        return False
    result = subprocess.run(
        ["pkg-config", "--exists", "sdl2"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def check_sim_prerequisites(
    *,
    sdl2_available: bool,
    cmake_available: bool,
    require_sim: bool,
) -> tuple[str, str]:
    """Decide whether to run, skip, or fail based on host tools & env.

    Returns ``("run", "")``, ``("skip", reason)``, or ``("fail", reason)``.
    Skips ONLY when ``SIM_SMOKE_REQUIRE=1`` is NOT set and SDL2 is missing.
    Fails hard when ``SIM_SMOKE_REQUIRE=1`` or when SDL2 is installed without
    CMake.
    """
    if not sdl2_available:
        reason = "SDL2 not found (`pkg-config --exists sdl2` failed)"
        if require_sim:
            return ("fail", f"{reason} and SIM_SMOKE_REQUIRE=1")
        return (
            "skip",
            f"{reason}; set SIM_SMOKE_REQUIRE=1 to require simulator smoke",
        )
    if not cmake_available:
        return ("fail", "cmake not found on PATH while SDL2 is installed")
    return ("run", "")


def resolve_lvgl_dir(
    repo_root: Path, env: dict[str, str] | None = None
) -> Path | None:
    """Return an offline LVGL directory when present, else None."""
    env_map = os.environ if env is None else env
    override = env_map.get("LVGL_DIR", "").strip()
    if override:
        candidate = Path(override)
        if candidate.is_dir():
            return candidate
    managed = repo_root / "managed_components" / "lvgl__lvgl"
    if managed.is_dir():
        return managed
    return None


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter_scanlines(
    raw: bytes, width: int, height: int, bpp: int
) -> bytes:
    row_bytes = width * bpp
    expected_len = height * (1 + row_bytes)
    if len(raw) != expected_len:
        raise ValueError(
            f"Unexpected decompressed PNG size: got {len(raw)}, "
            f"expected {expected_len} ({width}x{height}, bpp={bpp})"
        )

    out = bytearray(height * row_bytes)
    prev_row = bytes(row_bytes)
    src = 0
    dst = 0

    for _ in range(height):
        filter_type = raw[src]
        src += 1
        row_in = raw[src : src + row_bytes]
        src += row_bytes

        if filter_type == 0:  # None (fast path)
            out[dst : dst + row_bytes] = row_in
            prev_row = row_in
            dst += row_bytes
            continue

        recon = bytearray(row_bytes)
        if filter_type == 1:  # Sub
            for x in range(row_bytes):
                left = recon[x - bpp] if x >= bpp else 0
                recon[x] = (row_in[x] + left) & 0xFF
        elif filter_type == 2:  # Up
            for x in range(row_bytes):
                recon[x] = (row_in[x] + prev_row[x]) & 0xFF
        elif filter_type == 3:  # Average
            for x in range(row_bytes):
                left = recon[x - bpp] if x >= bpp else 0
                up = prev_row[x]
                recon[x] = (row_in[x] + ((left + up) >> 1)) & 0xFF
        elif filter_type == 4:  # Paeth
            for x in range(row_bytes):
                left = recon[x - bpp] if x >= bpp else 0
                up = prev_row[x]
                up_left = prev_row[x - bpp] if x >= bpp else 0
                recon[x] = (
                    row_in[x] + _paeth_predictor(left, up, up_left)
                ) & 0xFF
        else:
            raise ValueError(f"Unsupported PNG filter type: {filter_type}")

        out[dst : dst + row_bytes] = recon
        prev_row = bytes(recon)
        dst += row_bytes

    return bytes(out)


def decode_png_rgb(data: bytes) -> tuple[int, int, bytes, float | None]:
    """Validate and decode an 8-bit non-interlaced PNG using Python stdlib.

    Returns ``(width, height, rgb_bytes, opaque_ratio)`` where ``rgb_bytes``
    contains ``width * height * 3`` packed R,G,B bytes and ``opaque_ratio`` is
    the fraction of pixels with ``alpha > 0`` (or ``None`` for non-alpha PNGs).
    """
    if len(data) < len(PNG_SIGNATURE) or data[:8] != PNG_SIGNATURE:
        raise ValueError("Invalid PNG signature")

    offset = 8
    ihdr_seen = False
    iend_seen = False
    width = 0
    height = 0
    color_type = -1
    idat_parts: list[bytes] = []

    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError("Truncated PNG chunk header")
        length, chunk_type = struct.unpack(">I4s", data[offset : offset + 8])
        offset += 8
        if offset + length + 4 > len(data):
            raise ValueError(f"Truncated PNG chunk {chunk_type!r}")
        chunk_data = data[offset : offset + length]
        offset += length
        (expected_crc,) = struct.unpack(">I", data[offset : offset + 4])
        offset += 4

        actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError(
                f"PNG CRC mismatch in {chunk_type!r}: "
                f"expected 0x{expected_crc:08x}, got 0x{actual_crc:08x}"
            )

        if not ihdr_seen:
            if chunk_type != b"IHDR" or length != 13:
                raise ValueError(
                    f"First PNG chunk must be 13-byte IHDR, got {chunk_type!r} "
                    f"({length} bytes)"
                )
            (
                width,
                height,
                bit_depth,
                color_type,
                compression,
                filter_method,
                interlace,
            ) = struct.unpack(">IIBBBBB", chunk_data)
            if width == 0 or height == 0:
                raise ValueError(f"Invalid PNG dimensions: {width}x{height}")
            if bit_depth != 8:
                raise ValueError(f"Unsupported PNG bit depth: {bit_depth}")
            if color_type not in COLOR_TYPE_BPP:
                raise ValueError(f"Unsupported PNG color type: {color_type}")
            if compression != 0 or filter_method != 0:
                raise ValueError(
                    f"Unsupported PNG compression/filter: "
                    f"{compression}/{filter_method}"
                )
            if interlace != 0:
                raise ValueError(
                    f"Interlaced PNGs are not supported (interlace={interlace})"
                )
            ihdr_seen = True
        elif chunk_type == b"IDAT":
            idat_parts.append(chunk_data)
        elif chunk_type == b"IEND":
            if length != 0:
                raise ValueError(f"IEND chunk must be empty, got {length} bytes")
            iend_seen = True
            break

    if not ihdr_seen:
        raise ValueError("Missing IHDR chunk")
    if not iend_seen:
        raise ValueError("Missing IEND chunk")
    if not idat_parts:
        raise ValueError("Missing IDAT image data")

    raw = zlib.decompress(b"".join(idat_parts))
    bpp = COLOR_TYPE_BPP[color_type]
    pixels = _unfilter_scanlines(raw, width, height, bpp)
    pixel_count = width * height

    if color_type == 2:
        return width, height, pixels, None

    if color_type == 6:
        rgb = bytearray(pixel_count * 3)
        rgb[0::3] = pixels[0::4]
        rgb[1::3] = pixels[1::4]
        rgb[2::3] = pixels[2::4]
        alpha = pixels[3::4]
        opaque_ratio = (pixel_count - alpha.count(0)) / pixel_count
        return width, height, bytes(rgb), opaque_ratio

    if color_type == 0:
        rgb = bytearray(pixel_count * 3)
        rgb[0::3] = pixels
        rgb[1::3] = pixels
        rgb[2::3] = pixels
        return width, height, bytes(rgb), None

    # color_type == 4 (grayscale + alpha)
    gray = pixels[0::2]
    alpha = pixels[1::2]
    rgb = bytearray(pixel_count * 3)
    rgb[0::3] = gray
    rgb[1::3] = gray
    rgb[2::3] = gray
    opaque_ratio = (pixel_count - alpha.count(0)) / pixel_count
    return width, height, bytes(rgb), opaque_ratio


def analyze_rgb_diversity(rgb: bytes) -> tuple[int, float]:
    """Return ``(unique_color_count, non_dominant_pixel_ratio)`` for RGB data."""
    if len(rgb) == 0 or len(rgb) % 3 != 0:
        raise ValueError("RGB buffer length must be a positive multiple of 3")
    pixel_count = len(rgb) // 3
    counts = Counter(struct.iter_unpack("3s", rgb))
    unique_colors = len(counts)
    dominant_count = counts.most_common(1)[0][1]
    non_dominant_ratio = (pixel_count - dominant_count) / pixel_count
    return unique_colors, non_dominant_ratio


def rgb_pixel_diff_ratio(rgb_a: bytes, rgb_b: bytes) -> float:
    """Return fraction of pixels whose RGB triple differs between two frames."""
    if len(rgb_a) != len(rgb_b) or len(rgb_a) % 3 != 0:
        raise ValueError("RGB buffers must have equal lengths divisible by 3")
    pixel_count = len(rgb_a) // 3
    if pixel_count == 0:
        return 0.0
    differing = sum(
        1
        for a, b in zip(
            struct.iter_unpack("3s", rgb_a),
            struct.iter_unpack("3s", rgb_b),
        )
        if a != b
    )
    return differing / pixel_count


def _find_sim_binary(build_dir: Path) -> Path:
    direct = build_dir / "sensecap_sim"
    if direct.is_file():
        return direct
    for candidate in build_dir.rglob("sensecap_sim"):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError(f"sensecap_sim binary not found under {build_dir}")


class SimCmakeContractTests(unittest.TestCase):
    def test_sim_cmake_uses_real_view_event_and_current_lvgl(self) -> None:
        raw = SIM_CMAKE.read_text(encoding="utf-8")
        cmake = strip_cmake_comments(raw)

        self.assertIn(
            "main/view_event/view_event.c",
            cmake,
            "sim/CMakeLists.txt must build real main/view_event/view_event.c",
        )
        self.assertNotIn(
            "esp_event_stub.c",
            cmake,
            "sim/CMakeLists.txt must not reference obsolete esp_event_stub.c",
        )
        self.assertNotIn(
            "v9.2.2",
            cmake,
            "sim/CMakeLists.txt must not pin stale LVGL v9.2.2",
        )
        self.assertIn(
            "LVGL_DIR",
            cmake,
            "sim/CMakeLists.txt must support -DLVGL_DIR=<path> for offline builds",
        )


class SimHeadlessSmokeTests(unittest.TestCase):
    def test_headless_sim_renders_distinct_non_blank_screens(self) -> None:
        require_sim = os.environ.get("SIM_SMOKE_REQUIRE") == "1"
        decision, reason = check_sim_prerequisites(
            sdl2_available=has_sdl2(),
            cmake_available=shutil.which("cmake") is not None,
            require_sim=require_sim,
        )
        if decision == "skip":
            self.skipTest(reason)
        if decision == "fail":
            self.fail(reason)

        with tempfile.TemporaryDirectory(prefix="sensecap_sim_smoke_") as tmp:
            tmp_path = Path(tmp)
            build_dir = tmp_path / "build"
            shots_dir = tmp_path / "shots"
            shots_dir.mkdir()

            configure_cmd = [
                "cmake",
                "-S",
                str(SIM_DIR),
                "-B",
                str(build_dir),
            ]
            lvgl_dir = resolve_lvgl_dir(ROOT)
            if lvgl_dir is not None:
                configure_cmd.append(f"-DLVGL_DIR={lvgl_dir}")

            configure = subprocess.run(
                configure_cmd,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=SIM_BUILD_TIMEOUT_SECONDS,
                check=False,
            )
            self.assertEqual(
                configure.returncode,
                0,
                f"cmake configure failed:\nSTDOUT:\n{configure.stdout}\n"
                f"STDERR:\n{configure.stderr}",
            )

            jobs = str(max(1, os.cpu_count() or 2))
            build = subprocess.run(
                ["cmake", "--build", str(build_dir), "--parallel", jobs],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=SIM_BUILD_TIMEOUT_SECONDS,
                check=False,
            )
            self.assertEqual(
                build.returncode,
                0,
                f"cmake build failed:\nSTDOUT:\n{build.stdout}\n"
                f"STDERR:\n{build.stderr}",
            )

            binary = _find_sim_binary(build_dir)

            base_env = os.environ.copy()
            for leaked_key in (
                "SIM_TILE",
                "SIM_OPEN_SETTINGS",
                "SIM_SCREENSHOT",
                "SIM_SCREENSHOT_LAYER",
            ):
                base_env.pop(leaked_key, None)
            base_env["SDL_VIDEODRIVER"] = "dummy"
            base_env["SDL_AUDIODRIVER"] = "dummy"

            cases: list[tuple[str, dict[str, str]]] = [
                ("tile0", {"SIM_TILE": "0"}),
                ("tile1", {"SIM_TILE": "1"}),
                ("tile2", {"SIM_TILE": "2"}),
                ("settings", {"SIM_OPEN_SETTINGS": "1"}),
            ]

            rendered_rgb: dict[str, bytes] = {}
            for name, extra_env in cases:
                out_png = shots_dir / f"{name}.png"
                run_env = base_env.copy()
                run_env.update(extra_env)
                run_env["SIM_SCREENSHOT"] = str(out_png)

                with self.subTest(capture=name):
                    proc = subprocess.run(
                        [str(binary)],
                        cwd=build_dir,
                        env=run_env,
                        capture_output=True,
                        text=True,
                        timeout=SIM_RUN_TIMEOUT_SECONDS,
                        check=False,
                    )
                    self.assertEqual(
                        proc.returncode,
                        0,
                        f"sensecap_sim failed for {name} (rc={proc.returncode}):\n"
                        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
                    )
                    self.assertTrue(
                        out_png.is_file(),
                        f"Expected screenshot was not created: {out_png}",
                    )
                    png_bytes = out_png.read_bytes()
                    width, height, rgb, opaque_ratio = decode_png_rgb(png_bytes)
                    self.assertEqual(
                        (width, height),
                        (EXPECTED_WIDTH, EXPECTED_HEIGHT),
                        f"{name}.png must be {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}",
                    )
                    if opaque_ratio is not None:
                        self.assertGreaterEqual(
                            opaque_ratio,
                            MIN_OPAQUE_PIXEL_RATIO,
                            f"{name}.png is mostly transparent "
                            f"(opaque_ratio={opaque_ratio:.4f})",
                        )

                    unique_colors, non_dominant_ratio = analyze_rgb_diversity(
                        rgb
                    )
                    self.assertGreaterEqual(
                        unique_colors,
                        MIN_UNIQUE_RGB_COLORS,
                        f"{name}.png appears blank/solid "
                        f"(unique_colors={unique_colors})",
                    )
                    self.assertGreaterEqual(
                        non_dominant_ratio,
                        MIN_NON_DOMINANT_RATIO,
                        f"{name}.png lacks meaningful UI content "
                        f"(non_dominant_ratio={non_dominant_ratio:.4f})",
                    )
                    rendered_rgb[name] = rgb

            for name_a, name_b in combinations(rendered_rgb.keys(), 2):
                with self.subTest(distinct_pair=f"{name_a}_vs_{name_b}"):
                    diff_ratio = rgb_pixel_diff_ratio(
                        rendered_rgb[name_a], rendered_rgb[name_b]
                    )
                    self.assertGreaterEqual(
                        diff_ratio,
                        MIN_INTER_RENDER_DIFF_RATIO,
                        f"{name_a} and {name_b} are not meaningfully distinct "
                        f"(diff_ratio={diff_ratio:.4f})",
                    )


def _make_png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I4s", len(data), chunk_type) + data + struct.pack(">I", crc)


def _encode_test_png(
    width: int,
    height: int,
    color_type: int,
    pixels: bytes,
    filter_type: int = 0,
    split_idat: bool = False,
) -> bytes:
    bpp = COLOR_TYPE_BPP[color_type]
    row_bytes = width * bpp
    assert len(pixels) == height * row_bytes

    filtered = bytearray()
    prev_row = bytes(row_bytes)
    for y in range(height):
        row = pixels[y * row_bytes : (y + 1) * row_bytes]
        filtered.append(filter_type)
        if filter_type == 0:
            filtered.extend(row)
        elif filter_type == 1:
            for x in range(row_bytes):
                left = row[x - bpp] if x >= bpp else 0
                filtered.append((row[x] - left) & 0xFF)
        elif filter_type == 2:
            for x in range(row_bytes):
                filtered.append((row[x] - prev_row[x]) & 0xFF)
        elif filter_type == 3:
            for x in range(row_bytes):
                left = row[x - bpp] if x >= bpp else 0
                up = prev_row[x]
                filtered.append((row[x] - ((left + up) >> 1)) & 0xFF)
        elif filter_type == 4:
            for x in range(row_bytes):
                left = row[x - bpp] if x >= bpp else 0
                up = prev_row[x]
                up_left = prev_row[x - bpp] if x >= bpp else 0
                filtered.append(
                    (row[x] - _paeth_predictor(left, up, up_left)) & 0xFF
                )
        else:
            raise ValueError(f"Invalid test filter: {filter_type}")
        prev_row = row

    compressed = zlib.compress(bytes(filtered))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    chunks = [_make_png_chunk(b"IHDR", ihdr)]
    if split_idat and len(compressed) > 4:
        mid = len(compressed) // 2
        chunks.append(_make_png_chunk(b"IDAT", compressed[:mid]))
        chunks.append(_make_png_chunk(b"IDAT", compressed[mid:]))
    else:
        chunks.append(_make_png_chunk(b"IDAT", compressed))
    chunks.append(_make_png_chunk(b"IEND", b""))
    return PNG_SIGNATURE + b"".join(chunks)


class SimSmokeHelperTests(unittest.TestCase):
    def test_prerequisite_policy_skips_only_when_optional_and_sdl2_missing(
        self,
    ) -> None:
        self.assertEqual(
            check_sim_prerequisites(
                sdl2_available=False, cmake_available=True, require_sim=False
            )[0],
            "skip",
        )
        self.assertEqual(
            check_sim_prerequisites(
                sdl2_available=False, cmake_available=False, require_sim=False
            )[0],
            "skip",
        )
        self.assertEqual(
            check_sim_prerequisites(
                sdl2_available=False, cmake_available=True, require_sim=True
            )[0],
            "fail",
        )
        self.assertEqual(
            check_sim_prerequisites(
                sdl2_available=True, cmake_available=False, require_sim=False
            )[0],
            "fail",
        )
        self.assertEqual(
            check_sim_prerequisites(
                sdl2_available=True, cmake_available=True, require_sim=False
            )[0],
            "run",
        )

    def test_resolve_lvgl_dir_prefers_env_then_managed_components(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.assertIsNone(resolve_lvgl_dir(repo, {}))

            managed = repo / "managed_components" / "lvgl__lvgl"
            managed.mkdir(parents=True)
            self.assertEqual(resolve_lvgl_dir(repo, {}), managed)

            override = repo / "custom_lvgl"
            override.mkdir()
            self.assertEqual(
                resolve_lvgl_dir(repo, {"LVGL_DIR": str(override)}),
                override,
            )

    def test_png_decoder_handles_all_filters_and_multi_idat(self) -> None:
        w, h = 16, 12
        rgba = bytearray()
        expected_rgb = bytearray()
        for y in range(h):
            for x in range(w):
                r = (x * 17 + y * 5) & 0xFF
                g = (x * 3 + y * 23) & 0xFF
                b = (x * 11 + y * 13 + 7) & 0xFF
                rgba.extend((r, g, b, 255))
                expected_rgb.extend((r, g, b))

        for flt in range(5):
            with self.subTest(filter_type=flt):
                png = _encode_test_png(
                    w, h, 6, bytes(rgba), filter_type=flt, split_idat=True
                )
                dw, dh, drgb, opaque_ratio = decode_png_rgb(png)
                self.assertEqual((dw, dh), (w, h))
                self.assertEqual(drgb, bytes(expected_rgb))
                self.assertEqual(opaque_ratio, 1.0)

        rgb_png = _encode_test_png(w, h, 2, bytes(expected_rgb), filter_type=4)
        dw, dh, drgb, opaque_ratio = decode_png_rgb(rgb_png)
        self.assertEqual((dw, dh), (w, h))
        self.assertEqual(drgb, bytes(expected_rgb))
        self.assertIsNone(opaque_ratio)

    def test_png_decoder_rejects_corrupt_or_bad_signature(self) -> None:
        self.assertRaises(ValueError, decode_png_rgb, b"BMnotapng")
        valid = _encode_test_png(4, 4, 2, bytes(4 * 4 * 3))
        corrupted = bytearray(valid)
        corrupted[-1] ^= 0xFF  # corrupt IEND CRC
        self.assertRaises(ValueError, decode_png_rgb, bytes(corrupted))

    def test_diversity_and_distinctness_metrics_detect_blank_and_near_dupe(
        self,
    ) -> None:
        solid = bytes([0x10, 0x14, 0x18] * 1000)
        unique, non_dom = analyze_rgb_diversity(solid)
        self.assertEqual(unique, 1)
        self.assertEqual(non_dom, 0.0)

        # Mostly solid with 1 pixel changed (0.1%) -> still fails non_dominant
        tiny_dot = bytearray(solid)
        tiny_dot[0:3] = b"\xff\xff\xff"
        unique_dot, non_dom_dot = analyze_rgb_diversity(bytes(tiny_dot))
        self.assertEqual(unique_dot, 2)
        self.assertLess(non_dom_dot, MIN_NON_DOMINANT_RATIO)
        self.assertLess(
            rgb_pixel_diff_ratio(solid, bytes(tiny_dot)),
            MIN_INTER_RENDER_DIFF_RATIO,
        )

        # Meaningful gradient/card render vs shifted variant -> passes both
        frame_a = bytearray()
        frame_b = bytearray()
        for i in range(1000):
            frame_a.extend((i & 0xFF, (i * 3) & 0xFF, (i * 7) & 0xFF))
            frame_b.extend(((i + 40) & 0xFF, (i * 5) & 0xFF, 0x20))
        unique_a, non_dom_a = analyze_rgb_diversity(bytes(frame_a))
        self.assertGreaterEqual(unique_a, MIN_UNIQUE_RGB_COLORS)
        self.assertGreaterEqual(non_dom_a, MIN_NON_DOMINANT_RATIO)
        self.assertGreaterEqual(
            rgb_pixel_diff_ratio(bytes(frame_a), bytes(frame_b)),
            MIN_INTER_RENDER_DIFF_RATIO,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
