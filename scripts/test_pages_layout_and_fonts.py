#!/usr/bin/env python3
"""Regression checks for business page Flex/Grid layout and LVGL font parity."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SDKCONFIG_DEFAULTS = ROOT / "sdkconfig.defaults"
SIM_LV_CONF = ROOT / "sim" / "lv_conf.h"
PAGES_DIR = ROOT / "main" / "pages"
NEW_PAGE_SCRIPT = ROOT / "scripts" / "new_page.sh"
DEAD_FONT2_PATH = ROOT / "main" / "assets" / "ui_font_font2.c"

SDKCONFIG_DEFAULT_FONT_RE = re.compile(
    r"^CONFIG_LV_FONT_DEFAULT_MONTSERRAT_(\d+)=y$"
)
SDKCONFIG_FONT_RE = re.compile(
    r"^CONFIG_LV_FONT_MONTSERRAT_(\d+)=([yn])$"
)
LV_CONF_FONT_RE = re.compile(
    r"^\s*#\s*define\s+LV_FONT_MONTSERRAT_(\d+)\s+([0-9]+)\b"
)
LV_CONF_DEFAULT_FONT_RE = re.compile(
    r"^\s*#\s*define\s+LV_FONT_DEFAULT\s+&?\s*lv_font_montserrat_(\d+)\b"
)
MAIN_MONTSERRAT_REF_RE = re.compile(r"\blv_font_montserrat_(\d+)\b")
ABS_POS_CALL_RE = re.compile(r"\blv_obj_set_pos\s*\(")


def mask_c_non_code(text: str) -> str:
    """Mask C comments and string/char literals while preserving line numbers."""
    result = list(text)
    state = "code"
    index = 0
    length = len(text)

    while index < length:
        char = text[index]
        next_char = text[index + 1] if index + 1 < length else ""

        if state == "code":
            if char == "/" and next_char == "/":
                result[index] = result[index + 1] = " "
                state = "line_comment"
                index += 2
                continue
            if char == "/" and next_char == "*":
                result[index] = result[index + 1] = " "
                state = "block_comment"
                index += 2
                continue
            if char == '"':
                result[index] = " "
                state = "string"
            elif char == "'":
                result[index] = " "
                state = "char"
        elif state == "line_comment":
            if char == "\n":
                state = "code"
            else:
                result[index] = " "
        elif state == "block_comment":
            if char == "*" and next_char == "/":
                result[index] = result[index + 1] = " "
                state = "code"
                index += 2
                continue
            if char != "\n":
                result[index] = " "
        elif state in {"string", "char"}:
            result[index] = " " if char != "\n" else "\n"
            if char == "\\" and next_char:
                result[index + 1] = " " if next_char != "\n" else "\n"
                index += 2
                continue
            if (state == "string" and char == '"') or (
                state == "char" and char == "'"
            ):
                state = "code"

        index += 1

    return "".join(result)


def parse_sdkconfig_montserrat_fonts(text: str) -> tuple[set[int], int | None]:
    """Return (enabled_sizes, default_size) from sdkconfig.defaults text."""
    enabled: set[int] = set()
    default_size: int | None = None

    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        default_match = SDKCONFIG_DEFAULT_FONT_RE.match(line)
        if default_match:
            default_size = int(default_match.group(1))
            enabled.add(default_size)
            continue
        font_match = SDKCONFIG_FONT_RE.match(line)
        if font_match:
            size = int(font_match.group(1))
            if font_match.group(2) == "y":
                enabled.add(size)
            else:
                enabled.discard(size)

    return enabled, default_size


def parse_lv_conf_montserrat_fonts(text: str) -> tuple[set[int], int | None]:
    """Return (enabled_sizes, default_size) from sim/lv_conf.h text."""
    code = mask_c_non_code(text)
    enabled: set[int] = set()
    default_size: int | None = None

    for line in code.splitlines():
        font_match = LV_CONF_FONT_RE.match(line)
        if font_match:
            size = int(font_match.group(1))
            if int(font_match.group(2)) != 0:
                enabled.add(size)
            else:
                enabled.discard(size)
            continue
        default_match = LV_CONF_DEFAULT_FONT_RE.match(line)
        if default_match:
            default_size = int(default_match.group(1))

    return enabled, default_size


def parse_lv_conf_flag(text: str, macro: str) -> int | None:
    """Return integer value of `#define <macro> <int>` in lv_conf.h, or None."""
    code = mask_c_non_code(text)
    pattern = re.compile(rf"^\s*#\s*define\s+{re.escape(macro)}\s+([0-9]+)\b")
    value: int | None = None
    for line in code.splitlines():
        match = pattern.match(line)
        if match:
            value = int(match.group(1))
    return value


def find_referenced_montserrat_fonts(main_dir: Path) -> dict[int, list[str]]:
    """Scan main/**/*.[ch] for lv_font_montserrat_<N> symbol references."""
    refs: dict[int, set[str]] = {}
    for path in sorted(main_dir.rglob("*")):
        if not path.is_file() or path.suffix not in {".c", ".h"}:
            continue
        code = mask_c_non_code(path.read_text(encoding="utf-8", errors="ignore"))
        rel = path.relative_to(main_dir.parent).as_posix()
        for match in MAIN_MONTSERRAT_REF_RE.finditer(code):
            size = int(match.group(1))
            refs.setdefault(size, set()).add(rel)
    return {size: sorted(paths) for size, paths in sorted(refs.items())}


def find_absolute_pos_calls(pages_dir: Path) -> list[tuple[str, int, str]]:
    """Return (rel_path, line_number, line_text) for lv_obj_set_pos calls."""
    offenders: list[tuple[str, int, str]] = []
    for path in sorted(pages_dir.glob("*.c")):
        raw = path.read_text(encoding="utf-8")
        code = mask_c_non_code(raw)
        rel = path.relative_to(pages_dir.parent.parent).as_posix()
        for line_no, (raw_line, code_line) in enumerate(
            zip(raw.splitlines(), code.splitlines()), start=1
        ):
            if ABS_POS_CALL_RE.search(code_line):
                offenders.append((rel, line_no, raw_line.strip()))
    return offenders


def find_symbol_references(main_dir: Path, symbol: str) -> list[tuple[str, int]]:
    """Return (rel_path, line_number) for C code references to symbol."""
    pattern = re.compile(rf"\b{re.escape(symbol)}\b")
    hits: list[tuple[str, int]] = []
    for path in sorted(main_dir.rglob("*")):
        if not path.is_file() or path.suffix not in {".c", ".h"}:
            continue
        raw = path.read_text(encoding="utf-8", errors="ignore")
        code = mask_c_non_code(raw)
        rel = path.relative_to(main_dir.parent).as_posix()
        for line_no, code_line in enumerate(code.splitlines(), start=1):
            if pattern.search(code_line):
                hits.append((rel, line_no))
    return hits


class PagesLayoutAndFontsTests(unittest.TestCase):
    def test_pages_have_zero_absolute_pos_calls(self) -> None:
        page_sources = sorted(PAGES_DIR.glob("*.c"))
        self.assertTrue(page_sources, "Expected business pages under main/pages/")

        offenders = find_absolute_pos_calls(PAGES_DIR)
        self.assertEqual(
            [],
            offenders,
            "Business pages must use LVGL 9 Flex/Grid instead of lv_obj_set_pos(): "
            + ", ".join(f"{p}:{ln}" for p, ln, _ in offenders),
        )

    def test_new_page_scaffold_avoids_absolute_positioning_and_uses_page_style(
        self,
    ) -> None:
        script_text = NEW_PAGE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn('#include "page_style.h"', script_text)
        self.assertIn("page_create_shell(", script_text)
        self.assertIn("page_create_card(", script_text)
        self.assertIn("page_create_label(", script_text)
        self.assertIsNone(
            ABS_POS_CALL_RE.search(script_text),
            "scripts/new_page.sh must not emit lv_obj_set_pos() calls",
        )

    def test_montserrat_fonts_parity_between_sdkconfig_sim_and_main(
        self,
    ) -> None:
        sdk_enabled, sdk_default = parse_sdkconfig_montserrat_fonts(
            SDKCONFIG_DEFAULTS.read_text(encoding="utf-8")
        )
        sim_enabled, sim_default = parse_lv_conf_montserrat_fonts(
            SIM_LV_CONF.read_text(encoding="utf-8")
        )

        self.assertIsNotNone(
            sdk_default,
            "sdkconfig.defaults must enable CONFIG_LV_FONT_DEFAULT_MONTSERRAT_<N>=y",
        )
        self.assertEqual(
            sdk_default,
            sim_default,
            f"Default Montserrat font mismatch: sdkconfig.defaults={sdk_default}, "
            f"sim/lv_conf.h={sim_default}",
        )
        self.assertIn(
            sim_default,
            sim_enabled,
            f"sim/lv_conf.h default font {sim_default} must also be enabled",
        )
        self.assertEqual(
            sdk_enabled,
            sim_enabled,
            "Enabled Montserrat sizes must match 1:1 between sdkconfig.defaults "
            f"({sorted(sdk_enabled)}) and sim/lv_conf.h ({sorted(sim_enabled)})",
        )

        referenced = find_referenced_montserrat_fonts(ROOT / "main")
        referenced_sizes = set(referenced.keys())
        missing_sdk = sorted(referenced_sizes - sdk_enabled)
        missing_sim = sorted(referenced_sizes - sim_enabled)
        self.assertEqual(
            [],
            missing_sdk,
            f"Montserrat fonts used in main/ missing in sdkconfig.defaults: {missing_sdk}",
        )
        self.assertEqual(
            [],
            missing_sim,
            f"Montserrat fonts used in main/ missing in sim/lv_conf.h: {missing_sim}",
        )

        assert sdk_default is not None
        unused = sorted(sdk_enabled - (referenced_sizes | {sdk_default}))
        self.assertEqual(
            [],
            unused,
            f"Unused Montserrat font sizes enabled (flash bloat): {unused}",
        )

    def test_flex_and_grid_layouts_enabled_for_sim_and_firmware(self) -> None:
        lv_conf_text = SIM_LV_CONF.read_text(encoding="utf-8")
        sdkconfig_text = SDKCONFIG_DEFAULTS.read_text(encoding="utf-8")

        self.assertEqual(
            1,
            parse_lv_conf_flag(lv_conf_text, "LV_USE_FLEX"),
            "sim/lv_conf.h must explicitly set #define LV_USE_FLEX 1",
        )
        self.assertEqual(
            1,
            parse_lv_conf_flag(lv_conf_text, "LV_USE_GRID"),
            "sim/lv_conf.h must explicitly set #define LV_USE_GRID 1",
        )
        for line in sdkconfig_text.splitlines():
            clean = line.split("#", 1)[0].strip()
            self.assertNotEqual(
                "CONFIG_LV_USE_FLEX=n",
                clean,
                "sdkconfig.defaults must not disable LV_USE_FLEX",
            )
            self.assertNotEqual(
                "CONFIG_LV_USE_GRID=n",
                clean,
                "sdkconfig.defaults must not disable LV_USE_GRID",
            )

    def test_dead_ui_font_font2_removed_and_unreferenced(self) -> None:
        self.assertFalse(
            DEAD_FONT2_PATH.exists(),
            "Dead custom font main/assets/ui_font_font2.c must be deleted",
        )
        hits = find_symbol_references(ROOT / "main", "ui_font_font2")
        self.assertEqual(
            [],
            hits,
            "ui_font_font2 must not be referenced in main/: "
            + ", ".join(f"{p}:{ln}" for p, ln in hits),
        )
        self.assertNotIn(
            "ui_font_font2",
            NEW_PAGE_SCRIPT.read_text(encoding="utf-8"),
        )


class LayoutAndFontParserTests(unittest.TestCase):
    def test_parse_sdkconfig_ignores_comments_and_disabled_fonts(self) -> None:
        sample = "\n".join(
            [
                "# CONFIG_LV_FONT_MONTSERRAT_48=y",
                "CONFIG_LV_FONT_DEFAULT_MONTSERRAT_14=y",
                "CONFIG_LV_FONT_MONTSERRAT_18=y",
                "CONFIG_LV_FONT_MONTSERRAT_22=y",
                "CONFIG_LV_FONT_MONTSERRAT_22=n",
            ]
        )
        enabled, default_size = parse_sdkconfig_montserrat_fonts(sample)
        self.assertEqual(default_size, 14)
        self.assertEqual(enabled, {14, 18})

    def test_parse_lv_conf_handles_comments_and_zero_defines(self) -> None:
        sample = "\n".join(
            [
                "/* #define LV_FONT_MONTSERRAT_48 1 */",
                "// #define LV_FONT_MONTSERRAT_30 1",
                "#define LV_FONT_MONTSERRAT_12 0",
                "#define LV_FONT_MONTSERRAT_14 1",
                "#define LV_FONT_MONTSERRAT_26 1",
                "#define LV_FONT_DEFAULT &lv_font_montserrat_14",
            ]
        )
        enabled, default_size = parse_lv_conf_montserrat_fonts(sample)
        self.assertEqual(default_size, 14)
        self.assertEqual(enabled, {14, 26})

    def test_absolute_pos_and_font_scanners_ignore_comments_and_strings(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = root / "main" / "pages"
            pages.mkdir(parents=True)
            (pages / "page_demo.c").write_text(
                "\n".join(
                    [
                        "// lv_obj_set_pos(obj, 0, 0);",
                        '/* &lv_font_montserrat_48 */',
                        'const char *msg = "lv_obj_set_pos(x, 1, 2)";',
                        "LV_FONT_DECLARE(lv_font_montserrat_26);",
                        "lv_obj_set_pos(card, 12, 34);",
                    ]
                ),
                encoding="utf-8",
            )
            offenders = find_absolute_pos_calls(pages)
            self.assertEqual(len(offenders), 1)
            self.assertEqual(offenders[0][0], "main/pages/page_demo.c")
            self.assertEqual(offenders[0][1], 5)

            refs = find_referenced_montserrat_fonts(root / "main")
            self.assertEqual(refs, {26: ["main/pages/page_demo.c"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
