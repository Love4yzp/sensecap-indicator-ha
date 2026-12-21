#!/usr/bin/env python3
"""M2 static and host C contract tests for dynamic nav, HA control bindings, and default pages."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parent.parent

C_INCLUDE_DIRECTIVE_RE = re.compile(r"^\s*#\s*include\b")
FORBIDDEN_NAV_INCLUDE_RE = re.compile(
    r'^\s*#\s*include\s*[<"](?:[^>"]*/)?'
    r'(?:pages(?:\.h|/[^>"]*)|page_[^>"]*|ha(?:\.h|/[^>"]*)|ha_[^>"]*)[>"]'
)


def strip_c_comments(text: str) -> str:
    """Replace C comments with spaces while preserving strings and line layout."""
    result = list(text)
    state = "code"
    idx = 0
    length = len(text)

    while idx < length:
        ch = text[idx]
        nxt = text[idx + 1] if idx + 1 < length else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "line_comment"
                idx += 2
                continue
            if ch == "/" and nxt == "*":
                result[idx] = result[idx + 1] = " "
                state = "block_comment"
                idx += 2
                continue
            if ch == '"':
                state = "string"
            elif ch == "'":
                state = "char"
        elif state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                result[idx] = " "
        elif state == "block_comment":
            if ch == "*" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "code"
                idx += 2
                continue
            if ch != "\n":
                result[idx] = " "
        elif state in {"string", "char"}:
            if ch == "\\" and nxt:
                idx += 2
                continue
            if (state == "string" and ch == '"') or (
                state == "char" and ch == "'"
            ):
                state = "code"
        idx += 1

    return "".join(result)


def mask_c_non_code(text: str) -> str:
    """Replace C comments and string/char literals with spaces, keeping lines."""
    result = list(text)
    state = "code"
    idx = 0
    length = len(text)

    while idx < length:
        ch = text[idx]
        nxt = text[idx + 1] if idx + 1 < length else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "line_comment"
                idx += 2
                continue
            if ch == "/" and nxt == "*":
                result[idx] = result[idx + 1] = " "
                state = "block_comment"
                idx += 2
                continue
            if ch == '"':
                result[idx] = " "
                state = "string"
            elif ch == "'":
                result[idx] = " "
                state = "char"
        elif state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                result[idx] = " "
        elif state == "block_comment":
            if ch == "*" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "code"
                idx += 2
                continue
            if ch != "\n":
                result[idx] = " "
        elif state in {"string", "char"}:
            result[idx] = " " if ch != "\n" else "\n"
            if ch == "\\" and nxt:
                result[idx + 1] = " " if nxt != "\n" else "\n"
                idx += 2
                continue
            if (state == "string" and ch == '"') or (
                state == "char" and ch == "'"
            ):
                state = "code"
        idx += 1

    return "".join(result)


def extract_braced_block(code: str, open_brace_index: int) -> str:
    """Return the substring from `{` through its matching `}`."""
    if open_brace_index < 0 or code[open_brace_index] != "{":
        raise ValueError("open_brace_index must point to '{'")
    depth = 0
    in_string: str | None = None
    idx = open_brace_index
    length = len(code)
    while idx < length:
        ch = code[idx]
        if in_string is not None:
            if ch == "\\" and idx + 1 < length:
                idx += 2
                continue
            if ch == in_string:
                in_string = None
            idx += 1
            continue
        if ch in ('"', "'"):
            in_string = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return code[open_brace_index : idx + 1]
        idx += 1
    raise ValueError("Unmatched '{' in C source")


def extract_function_body(code: str, func_name: str) -> str:
    """Extract the brace-delimited definition body of a C function."""
    pattern = re.compile(
        rf"(?:^|[;}}])\s*(?:[A-Za-z_][A-Za-z0-9_]*[\s*]+)+\b"
        rf"{re.escape(func_name)}\s*\([^;{{}}()]*\)\s*\{{",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(code)
    if match is None:
        raise ValueError(f"Function definition not found: {func_name}")
    return extract_braced_block(code, match.end() - 1)


def extract_top_level_brace_entries(block: str) -> list[str]:
    """Extract each direct child `{ ... }` entry from an outer `{ ... }` block."""
    if not block.startswith("{") or not block.endswith("}"):
        raise ValueError("block must start with '{' and end with '}'")
    entries: list[str] = []
    idx = 1
    end = len(block) - 1
    in_string: str | None = None
    while idx < end:
        ch = block[idx]
        if in_string is not None:
            if ch == "\\" and idx + 1 < end:
                idx += 2
                continue
            if ch == in_string:
                in_string = None
            idx += 1
            continue
        if ch in ('"', "'"):
            in_string = ch
            idx += 1
            continue
        if ch == "{":
            entry = extract_braced_block(block, idx)
            entries.append(entry)
            idx += len(entry)
            continue
        idx += 1
    return entries


def has_include_matching(
    raw_source: str, include_re: re.Pattern[str]
) -> bool:
    """Check real `#include` lines while ignoring comments and literals."""
    masked = mask_c_non_code(raw_source)
    for raw_line, masked_line in zip(
        raw_source.splitlines(), masked.splitlines()
    ):
        if C_INCLUDE_DIRECTIVE_RE.match(masked_line) and include_re.search(
            raw_line
        ):
            return True
    return False


FAKE_LVGL_HEADER = r"""
#ifndef FAKE_LVGL_H
#define FAKE_LVGL_H

#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define LVGL_VERSION_MAJOR 9
#define LVGL_VERSION_MINOR 6
#define LVGL_VERSION_PATCH 0

#ifndef LV_UNUSED
#define LV_UNUSED(x) ((void)(x))
#endif

typedef struct _lv_obj_t lv_obj_t;
typedef struct _lv_display_t lv_display_t;
typedef struct _lv_theme_t lv_theme_t;
typedef struct _lv_font_t lv_font_t;
typedef struct _lv_image_dsc_t lv_image_dsc_t;
typedef lv_image_dsc_t lv_img_dsc_t;
typedef struct _lv_timer_t lv_timer_t;
typedef struct _lv_event_t lv_event_t;
typedef struct _lv_event_dsc_t lv_event_dsc_t;

typedef struct {
    uint8_t blue;
    uint8_t green;
    uint8_t red;
} lv_color_t;

typedef uint8_t lv_opa_t;
typedef uint32_t lv_style_selector_t;
typedef uint32_t lv_state_t;
typedef uint32_t lv_part_t;
typedef uint32_t lv_obj_flag_t;
typedef uint32_t lv_dir_t;
typedef uint32_t lv_scrollbar_mode_t;
typedef uint32_t lv_palette_t;

typedef enum {
    LV_ANIM_OFF = 0,
    LV_ANIM_ON = 1,
} lv_anim_enable_t;

typedef enum {
    LV_RESULT_INVALID = 0,
    LV_RESULT_OK = 1,
} lv_result_t;

typedef enum {
    LV_EVENT_ALL = 0,
    LV_EVENT_PRESSED = 1,
    LV_EVENT_CLICKED = 2,
    LV_EVENT_VALUE_CHANGED = 3,
    LV_EVENT_DELETE = 4,
} lv_event_code_t;

typedef void (*lv_event_cb_t)(lv_event_t *e);
typedef void (*lv_timer_cb_t)(lv_timer_t *timer);

enum {
    LV_PART_MAIN = 0x000000,
    LV_PART_INDICATOR = 0x020000,
    LV_PART_KNOB = 0x030000,
};

enum {
    LV_STATE_DEFAULT = 0x0000,
    LV_STATE_CHECKED = 0x0001,
    LV_STATE_FOCUSED = 0x0002,
    LV_STATE_PRESSED = 0x0020,
    LV_STATE_DISABLED = 0x0080,
};

enum {
    LV_OPA_TRANSP = 0,
    LV_OPA_COVER = 255,
};

enum {
    LV_PALETTE_RED = 0,
    LV_PALETTE_BLUE = 5,
    LV_PALETTE_GREY = 18,
};

enum {
    LV_SCROLLBAR_MODE_OFF = 0,
    LV_SCROLLBAR_MODE_ON = 1,
    LV_SCROLLBAR_MODE_ACTIVE = 2,
    LV_SCROLLBAR_MODE_AUTO = 3,
};

enum {
    LV_OBJ_FLAG_HIDDEN = (1U << 0),
    LV_OBJ_FLAG_CLICKABLE = (1U << 1),
    LV_OBJ_FLAG_CHECKABLE = (1U << 3),
    LV_OBJ_FLAG_SCROLLABLE = (1U << 4),
    LV_OBJ_FLAG_SCROLL_ELASTIC = (1U << 5),
    LV_OBJ_FLAG_SCROLL_MOMENTUM = (1U << 6),
    LV_OBJ_FLAG_SCROLL_ONE = (1U << 7),
    LV_OBJ_FLAG_SCROLL_CHAIN_HOR = (1U << 8),
    LV_OBJ_FLAG_SCROLL_CHAIN_VER = (1U << 9),
    LV_OBJ_FLAG_SCROLL_CHAIN = (LV_OBJ_FLAG_SCROLL_CHAIN_HOR | LV_OBJ_FLAG_SCROLL_CHAIN_VER),
    LV_OBJ_FLAG_GESTURE_BUBBLE = (1U << 10),
    LV_OBJ_FLAG_SNAPPABLE = (1U << 11),
    LV_OBJ_FLAG_PRESS_LOCK = (1U << 12),
    LV_OBJ_FLAG_EVENT_BUBBLE = (1U << 13),
};

enum {
    LV_DIR_NONE = 0x00,
    LV_DIR_LEFT = (1U << 0),
    LV_DIR_RIGHT = (1U << 1),
    LV_DIR_TOP = (1U << 2),
    LV_DIR_BOTTOM = (1U << 3),
    LV_DIR_HOR = (LV_DIR_LEFT | LV_DIR_RIGHT),
    LV_DIR_VER = (LV_DIR_TOP | LV_DIR_BOTTOM),
    LV_DIR_ALL = 0x0F,
};

struct _lv_font_t {
    int dummy;
};

struct _lv_display_t {
    int dummy;
};

struct _lv_theme_t {
    int dummy;
};

struct _lv_image_dsc_t {
    int id;
};

struct _lv_event_dsc_t {
    lv_event_cb_t cb;
    lv_event_code_t filter;
    void *user_data;
    bool used;
};

struct _lv_obj_t {
    lv_obj_t *parent;
    int32_t width;
    int32_t height;
    int32_t x;
    int32_t y;
    uint32_t col_id;
    uint32_t row_id;
    lv_dir_t dir;
    lv_obj_flag_t flags;
    lv_state_t state;
    int32_t value;
    const void *image_src;
    char text[64];
    bool deleted;
    struct _lv_event_dsc_t events[8];
};

struct _lv_event_t {
    lv_event_code_t code;
    lv_obj_t *target;
    lv_obj_t *current_target;
    void *user_data;
    void *param;
};

struct _lv_timer_t {
    lv_timer_cb_t cb;
    uint32_t period;
    void *user_data;
    int32_t repeat_count;
    bool active;
    bool deleted;
    bool firing;
    unsigned reset_count;
};

extern const lv_font_t lv_font_montserrat_14;
#define LV_FONT_DEFAULT (&lv_font_montserrat_14)

lv_color_t lv_color_hex(uint32_t c);
lv_color_t lv_palette_main(lv_palette_t p);

lv_display_t *lv_display_get_default(void);
lv_theme_t *lv_theme_default_init(
    lv_display_t *disp,
    lv_color_t color_primary,
    lv_color_t color_secondary,
    bool dark,
    const lv_font_t *font);
void lv_display_set_theme(lv_display_t *disp, lv_theme_t *th);
lv_obj_t *lv_screen_active(void);

lv_obj_t *lv_tileview_create(lv_obj_t *parent);
lv_obj_t *lv_tileview_add_tile(
    lv_obj_t *tv, uint8_t col_id, uint8_t row_id, lv_dir_t dir);
void lv_tileview_set_tile_by_index(
    lv_obj_t *tv, uint32_t col_id, uint32_t row_id, lv_anim_enable_t anim_en);
void lv_tileview_set_tile(
    lv_obj_t *tv, lv_obj_t *tile_obj, lv_anim_enable_t anim_en);
lv_obj_t *lv_tileview_get_tile_active(lv_obj_t *tv);

void lv_obj_set_size(lv_obj_t *obj, int32_t w, int32_t h);
void lv_obj_set_width(lv_obj_t *obj, int32_t w);
void lv_obj_set_height(lv_obj_t *obj, int32_t h);
void lv_obj_set_pos(lv_obj_t *obj, int32_t x, int32_t y);
void lv_obj_set_x(lv_obj_t *obj, int32_t x);
void lv_obj_set_y(lv_obj_t *obj, int32_t y);
void lv_obj_set_scrollbar_mode(lv_obj_t *obj, lv_scrollbar_mode_t mode);
void lv_obj_add_flag(lv_obj_t *obj, lv_obj_flag_t f);
void lv_obj_remove_flag(lv_obj_t *obj, lv_obj_flag_t f);
bool lv_obj_has_flag(const lv_obj_t *obj, lv_obj_flag_t f);

void lv_obj_set_style_bg_color(
    lv_obj_t *obj, lv_color_t value, lv_style_selector_t selector);
void lv_obj_set_style_bg_opa(
    lv_obj_t *obj, lv_opa_t value, lv_style_selector_t selector);
void lv_obj_set_style_border_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector);
void lv_obj_set_style_radius(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector);
void lv_obj_set_style_pad_all(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector);
void lv_obj_set_style_shadow_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector);
void lv_obj_set_style_outline_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector);

lv_obj_t *lv_obj_get_parent(const lv_obj_t *obj);
void lv_obj_update_layout(const lv_obj_t *obj);
void lv_obj_delete(lv_obj_t *obj);
void lv_obj_clean(lv_obj_t *obj);
bool lv_obj_is_valid(const lv_obj_t *obj);

lv_event_dsc_t *lv_obj_add_event_cb(
    lv_obj_t *obj, lv_event_cb_t event_cb, lv_event_code_t filter, void *user_data);
uint32_t lv_obj_remove_event_cb(lv_obj_t *obj, lv_event_cb_t event_cb);
uint32_t lv_obj_remove_event_cb_with_user_data(
    lv_obj_t *obj, lv_event_cb_t event_cb, void *user_data);
bool lv_obj_remove_event_dsc(lv_obj_t *obj, lv_event_dsc_t *dsc);
lv_result_t lv_obj_send_event(
    lv_obj_t *obj, lv_event_code_t event_code, void *param);

lv_event_code_t lv_event_get_code(lv_event_t *e);
void *lv_event_get_user_data(lv_event_t *e);
void *lv_event_get_target(lv_event_t *e);
lv_obj_t *lv_event_get_target_obj(lv_event_t *e);
void *lv_event_get_current_target(lv_event_t *e);
lv_obj_t *lv_event_get_current_target_obj(lv_event_t *e);
void *lv_event_get_param(lv_event_t *e);

void lv_obj_add_state(lv_obj_t *obj, lv_state_t state);
void lv_obj_remove_state(lv_obj_t *obj, lv_state_t state);
void lv_obj_set_state(lv_obj_t *obj, lv_state_t state, bool v);
bool lv_obj_has_state(const lv_obj_t *obj, lv_state_t state);
lv_state_t lv_obj_get_state(const lv_obj_t *obj);

void lv_image_set_src(lv_obj_t *obj, const void *src);
int32_t lv_arc_get_value(const lv_obj_t *obj);
void lv_arc_set_value(lv_obj_t *obj, int32_t value);
int32_t lv_slider_get_value(const lv_obj_t *obj);
void lv_slider_set_value(lv_obj_t *obj, int32_t value, lv_anim_enable_t anim);
void lv_label_set_text(lv_obj_t *obj, const char *text);
void lv_label_set_text_fmt(lv_obj_t *obj, const char *fmt, ...);
int lv_snprintf(char *buffer, size_t count, const char *format, ...);

lv_timer_t *lv_timer_create(
    lv_timer_cb_t timer_xcb, uint32_t period, void *user_data);
void lv_timer_delete(lv_timer_t *timer);
void lv_timer_reset(lv_timer_t *timer);
void lv_timer_set_repeat_count(lv_timer_t *timer, int32_t repeat_count);
void *lv_timer_get_user_data(lv_timer_t *timer);
void lv_timer_set_period(lv_timer_t *timer, uint32_t period);
void lv_timer_pause(lv_timer_t *timer);
void lv_timer_resume(lv_timer_t *timer);
void lv_timer_ready(lv_timer_t *timer);

#endif /* FAKE_LVGL_H */
"""


FAKE_LVGL_IMPL = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>

const lv_font_t lv_font_montserrat_14 = {0};

static lv_display_t g_fake_display;
static lv_theme_t g_fake_theme;
static lv_obj_t g_fake_screen;
static lv_obj_t g_fake_pool[64];
static size_t g_fake_pool_used;
static lv_timer_t g_fake_timers[64];
static size_t g_fake_timers_used;

static int g_lvgl_lock_depth;
static unsigned g_lvgl_take_calls;
static unsigned g_lvgl_give_calls;
static unsigned g_nav_go_calls;
static uint32_t g_nav_last_col;
static lv_obj_t *g_nav_active_tile;

static void reset_fake_lvgl(void)
{
    memset(&g_fake_screen, 0, sizeof(g_fake_screen));
    memset(g_fake_pool, 0, sizeof(g_fake_pool));
    g_fake_pool_used = 0;
    memset(g_fake_timers, 0, sizeof(g_fake_timers));
    g_fake_timers_used = 0;
    g_lvgl_lock_depth = 0;
    g_lvgl_take_calls = 0;
    g_lvgl_give_calls = 0;
    g_nav_go_calls = 0;
    g_nav_last_col = 0xFFFFFFFFU;
    g_nav_active_tile = NULL;
}

static lv_obj_t *alloc_fake_obj(lv_obj_t *parent)
{
    assert(g_fake_pool_used < (sizeof(g_fake_pool) / sizeof(g_fake_pool[0])));
    lv_obj_t *obj = &g_fake_pool[g_fake_pool_used++];
    memset(obj, 0, sizeof(*obj));
    obj->parent = parent;
    obj->flags = LV_OBJ_FLAG_SCROLLABLE;
    return obj;
}

void lv_port_init(void) {}

void lv_port_sem_take(void)
{
    g_lvgl_lock_depth++;
    g_lvgl_take_calls++;
}

void lv_port_sem_give(void)
{
    assert(g_lvgl_lock_depth > 0);
    g_lvgl_lock_depth--;
    g_lvgl_give_calls++;
}

lv_color_t lv_color_hex(uint32_t c)
{
    lv_color_t color = {
        .blue = (uint8_t)(c & 0xFFU),
        .green = (uint8_t)((c >> 8) & 0xFFU),
        .red = (uint8_t)((c >> 16) & 0xFFU),
    };
    return color;
}

lv_color_t lv_palette_main(lv_palette_t p)
{
    (void)p;
    return lv_color_hex(0x0000FFU);
}

lv_display_t *lv_display_get_default(void) { return &g_fake_display; }

lv_theme_t *lv_theme_default_init(
    lv_display_t *disp,
    lv_color_t color_primary,
    lv_color_t color_secondary,
    bool dark,
    const lv_font_t *font)
{
    (void)disp;
    (void)color_primary;
    (void)color_secondary;
    (void)dark;
    (void)font;
    return &g_fake_theme;
}

void lv_display_set_theme(lv_display_t *disp, lv_theme_t *th)
{
    (void)disp;
    (void)th;
}

lv_obj_t *lv_screen_active(void) { return &g_fake_screen; }

lv_obj_t *lv_tileview_create(lv_obj_t *parent)
{
    return alloc_fake_obj(parent);
}

lv_obj_t *lv_tileview_add_tile(
    lv_obj_t *tv, uint8_t col_id, uint8_t row_id, lv_dir_t dir)
{
    assert(tv != NULL && !tv->deleted);
    lv_obj_t *tile = alloc_fake_obj(tv);
    tile->col_id = col_id;
    tile->row_id = row_id;
    tile->dir = dir;
    return tile;
}

void lv_tileview_set_tile_by_index(
    lv_obj_t *tv, uint32_t col_id, uint32_t row_id, lv_anim_enable_t anim_en)
{
    (void)row_id;
    (void)anim_en;
    assert(tv != NULL && !tv->deleted);
    g_nav_go_calls++;
    g_nav_last_col = col_id;
}

void lv_tileview_set_tile(
    lv_obj_t *tv, lv_obj_t *tile_obj, lv_anim_enable_t anim_en)
{
    (void)anim_en;
    assert(tv != NULL && !tv->deleted);
    assert(tile_obj != NULL && !tile_obj->deleted);
    g_nav_go_calls++;
    g_nav_last_col = tile_obj->col_id;
    g_nav_active_tile = tile_obj;
}

lv_obj_t *lv_tileview_get_tile_active(lv_obj_t *tv)
{
    (void)tv;
    return g_nav_active_tile;
}

void lv_obj_set_size(lv_obj_t *obj, int32_t w, int32_t h)
{
    assert(obj != NULL && !obj->deleted);
    obj->width = w;
    obj->height = h;
}

void lv_obj_set_width(lv_obj_t *obj, int32_t w)
{
    assert(obj != NULL && !obj->deleted);
    obj->width = w;
}

void lv_obj_set_height(lv_obj_t *obj, int32_t h)
{
    assert(obj != NULL && !obj->deleted);
    obj->height = h;
}

void lv_obj_set_pos(lv_obj_t *obj, int32_t x, int32_t y)
{
    assert(obj != NULL && !obj->deleted);
    obj->x = x;
    obj->y = y;
}

void lv_obj_set_x(lv_obj_t *obj, int32_t x)
{
    assert(obj != NULL && !obj->deleted);
    obj->x = x;
}

void lv_obj_set_y(lv_obj_t *obj, int32_t y)
{
    assert(obj != NULL && !obj->deleted);
    obj->y = y;
}

void lv_obj_set_scrollbar_mode(lv_obj_t *obj, lv_scrollbar_mode_t mode)
{
    assert(obj != NULL && !obj->deleted);
    (void)mode;
}

void lv_obj_add_flag(lv_obj_t *obj, lv_obj_flag_t f)
{
    assert(obj != NULL && !obj->deleted);
    obj->flags |= f;
}

void lv_obj_remove_flag(lv_obj_t *obj, lv_obj_flag_t f)
{
    assert(obj != NULL && !obj->deleted);
    obj->flags &= ~f;
}

bool lv_obj_has_flag(const lv_obj_t *obj, lv_obj_flag_t f)
{
    assert(obj != NULL && !obj->deleted);
    return (obj->flags & f) == f;
}

void lv_obj_set_style_bg_color(
    lv_obj_t *obj, lv_color_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_bg_opa(
    lv_obj_t *obj, lv_opa_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_border_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_radius(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_pad_all(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_shadow_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

void lv_obj_set_style_outline_width(
    lv_obj_t *obj, int32_t value, lv_style_selector_t selector)
{
    assert(obj != NULL && !obj->deleted);
    (void)value;
    (void)selector;
}

lv_obj_t *lv_obj_get_parent(const lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
    return obj->parent;
}

void lv_obj_update_layout(const lv_obj_t *obj)
{
    (void)obj;
}

void lv_obj_delete(lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
    lv_obj_send_event(obj, LV_EVENT_DELETE, NULL);
    obj->deleted = true;
}

void lv_obj_clean(lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
}

bool lv_obj_is_valid(const lv_obj_t *obj)
{
    return obj != NULL && !obj->deleted;
}

lv_event_dsc_t *lv_obj_add_event_cb(
    lv_obj_t *obj, lv_event_cb_t event_cb, lv_event_code_t filter, void *user_data)
{
    assert(obj != NULL && !obj->deleted);
    assert(event_cb != NULL);
    for (size_t i = 0; i < (sizeof(obj->events) / sizeof(obj->events[0])); i++) {
        if (!obj->events[i].used) {
            obj->events[i].cb = event_cb;
            obj->events[i].filter = filter;
            obj->events[i].user_data = user_data;
            obj->events[i].used = true;
            return &obj->events[i];
        }
    }
    assert(false && "fake lv_obj_t event callback table overflow");
    return NULL;
}

uint32_t lv_obj_remove_event_cb(lv_obj_t *obj, lv_event_cb_t event_cb)
{
    assert(obj != NULL && !obj->deleted);
    uint32_t removed = 0;
    for (size_t i = 0; i < (sizeof(obj->events) / sizeof(obj->events[0])); i++) {
        if (obj->events[i].used && obj->events[i].cb == event_cb) {
            obj->events[i].used = false;
            removed++;
        }
    }
    return removed;
}

uint32_t lv_obj_remove_event_cb_with_user_data(
    lv_obj_t *obj, lv_event_cb_t event_cb, void *user_data)
{
    assert(obj != NULL && !obj->deleted);
    uint32_t removed = 0;
    for (size_t i = 0; i < (sizeof(obj->events) / sizeof(obj->events[0])); i++) {
        if (obj->events[i].used &&
            obj->events[i].cb == event_cb &&
            obj->events[i].user_data == user_data) {
            obj->events[i].used = false;
            removed++;
        }
    }
    return removed;
}

bool lv_obj_remove_event_dsc(lv_obj_t *obj, lv_event_dsc_t *dsc)
{
    assert(obj != NULL && !obj->deleted);
    for (size_t i = 0; i < (sizeof(obj->events) / sizeof(obj->events[0])); i++) {
        if (&obj->events[i] == dsc && obj->events[i].used) {
            obj->events[i].used = false;
            return true;
        }
    }
    return false;
}

lv_result_t lv_obj_send_event(
    lv_obj_t *obj, lv_event_code_t event_code, void *param)
{
    assert(obj != NULL && !obj->deleted);
    struct _lv_event_dsc_t snapshot[8];
    memcpy(snapshot, obj->events, sizeof(snapshot));
    for (size_t i = 0; i < (sizeof(snapshot) / sizeof(snapshot[0])); i++) {
        if (!snapshot[i].used) {
            continue;
        }
        if (snapshot[i].filter == LV_EVENT_ALL ||
            snapshot[i].filter == event_code) {
            lv_event_t ev = {
                .code = event_code,
                .target = obj,
                .current_target = obj,
                .user_data = snapshot[i].user_data,
                .param = param,
            };
            snapshot[i].cb(&ev);
        }
    }
    return LV_RESULT_OK;
}

lv_event_code_t lv_event_get_code(lv_event_t *e) { return e->code; }
void *lv_event_get_user_data(lv_event_t *e) { return e->user_data; }
void *lv_event_get_target(lv_event_t *e) { return e->target; }
lv_obj_t *lv_event_get_target_obj(lv_event_t *e) { return e->target; }
void *lv_event_get_current_target(lv_event_t *e) { return e->current_target; }
lv_obj_t *lv_event_get_current_target_obj(lv_event_t *e) { return e->current_target; }
void *lv_event_get_param(lv_event_t *e) { return e->param; }

void lv_obj_add_state(lv_obj_t *obj, lv_state_t state)
{
    assert(obj != NULL && !obj->deleted);
    obj->state |= state;
}

void lv_obj_remove_state(lv_obj_t *obj, lv_state_t state)
{
    assert(obj != NULL && !obj->deleted);
    obj->state &= ~state;
}

void lv_obj_set_state(lv_obj_t *obj, lv_state_t state, bool v)
{
    if (v) {
        lv_obj_add_state(obj, state);
    } else {
        lv_obj_remove_state(obj, state);
    }
}

bool lv_obj_has_state(const lv_obj_t *obj, lv_state_t state)
{
    assert(obj != NULL && !obj->deleted);
    return (obj->state & state) == state;
}

lv_state_t lv_obj_get_state(const lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
    return obj->state;
}

void lv_image_set_src(lv_obj_t *obj, const void *src)
{
    assert(obj != NULL && !obj->deleted);
    obj->image_src = src;
}

int32_t lv_arc_get_value(const lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
    return obj->value;
}

void lv_arc_set_value(lv_obj_t *obj, int32_t value)
{
    assert(obj != NULL && !obj->deleted);
    obj->value = value;
}

int32_t lv_slider_get_value(const lv_obj_t *obj)
{
    assert(obj != NULL && !obj->deleted);
    return obj->value;
}

void lv_slider_set_value(lv_obj_t *obj, int32_t value, lv_anim_enable_t anim)
{
    (void)anim;
    assert(obj != NULL && !obj->deleted);
    obj->value = value;
}

void lv_label_set_text(lv_obj_t *obj, const char *text)
{
    assert(obj != NULL && !obj->deleted);
    assert(text != NULL);
    snprintf(obj->text, sizeof(obj->text), "%s", text);
}

void lv_label_set_text_fmt(lv_obj_t *obj, const char *fmt, ...)
{
    assert(obj != NULL && !obj->deleted);
    assert(fmt != NULL);
    va_list args;
    va_start(args, fmt);
    vsnprintf(obj->text, sizeof(obj->text), fmt, args);
    va_end(args);
}

int lv_snprintf(char *buffer, size_t count, const char *format, ...)
{
    va_list args;
    va_start(args, format);
    int n = vsnprintf(buffer, count, format, args);
    va_end(args);
    return n;
}

lv_timer_t *lv_timer_create(
    lv_timer_cb_t timer_xcb, uint32_t period, void *user_data)
{
    assert(g_fake_timers_used < (sizeof(g_fake_timers) / sizeof(g_fake_timers[0])));
    lv_timer_t *timer = &g_fake_timers[g_fake_timers_used++];
    memset(timer, 0, sizeof(*timer));
    timer->cb = timer_xcb;
    timer->period = period;
    timer->user_data = user_data;
    timer->repeat_count = -1;
    timer->active = true;
    return timer;
}

void lv_timer_delete(lv_timer_t *timer)
{
    assert(timer != NULL);
    assert(!timer->deleted || timer->firing);
    timer->active = false;
    timer->deleted = true;
}

void lv_timer_reset(lv_timer_t *timer)
{
    assert(timer != NULL && timer->active && !timer->deleted);
    timer->reset_count++;
}

void lv_timer_set_repeat_count(lv_timer_t *timer, int32_t repeat_count)
{
    assert(timer != NULL && !timer->deleted);
    timer->repeat_count = repeat_count;
}

void *lv_timer_get_user_data(lv_timer_t *timer)
{
    assert(timer != NULL);
    return timer->user_data;
}

void lv_timer_set_period(lv_timer_t *timer, uint32_t period)
{
    assert(timer != NULL && !timer->deleted);
    timer->period = period;
}

void lv_timer_pause(lv_timer_t *timer)
{
    assert(timer != NULL && !timer->deleted);
    timer->active = false;
}

void lv_timer_resume(lv_timer_t *timer)
{
    assert(timer != NULL && !timer->deleted);
    timer->active = true;
}

void lv_timer_ready(lv_timer_t *timer)
{
    assert(timer != NULL && !timer->deleted);
}
"""


NAV_BEHAVIOR_HARNESS = (
    r"""
#include "lvgl.h"
#include "lv_port.h"
#include "nav.h"
"""
    + FAKE_LVGL_IMPL
    + r"""
_Static_assert(NAV_TILE_MAX >= 3, "NAV_TILE_MAX must hold default pages");
_Static_assert(NAV_TILE_HA_DATA == 0, "NAV_TILE_HA_DATA must remain 0");
_Static_assert(NAV_TILE_HA_CTRL == 1, "NAV_TILE_HA_CTRL must remain 1");
_Static_assert(NAV_TILE_HA_MIX == 2, "NAV_TILE_HA_MIX must remain 2");

static unsigned g_create_calls;
static unsigned g_subscribe_calls;
static unsigned g_step_counter;
static unsigned g_last_create_step;
static unsigned g_last_subscribe_step;
static lv_obj_t *g_last_created_tile;

static void tracked_create(lv_obj_t *tile)
{
    assert(tile != NULL);
    assert(g_lvgl_lock_depth == 1);
    assert(tile->width == 480 && tile->height == 480);
    assert(!lv_obj_has_flag(tile, LV_OBJ_FLAG_SCROLLABLE));
    g_create_calls++;
    g_last_create_step = ++g_step_counter;
    g_last_created_tile = tile;
}

static void tracked_subscribe(void)
{
    assert(g_lvgl_lock_depth == 0);
    g_subscribe_calls++;
    g_last_subscribe_step = ++g_step_counter;
    assert(g_last_subscribe_step > g_last_create_step);
}

static void noop_create(lv_obj_t *tile)
{
    assert(tile != NULL);
    assert(g_lvgl_lock_depth == 1);
    g_create_calls++;
}

int main(void)
{
    reset_fake_lvgl();

    /* 1. Pre-init guard: nav_add_page before nav_init must fail cleanly. */
    const nav_page_desc_t pre_init_page = {
        .id = "before_init",
        .create = noop_create,
        .subscribe = NULL,
    };
    assert(nav_add_page(&pre_init_page) == -1);
    assert(nav_get_tile_count() == 0);
    assert(g_create_calls == 0);
    assert(g_lvgl_lock_depth == 0);

    /* 2. nav_init initializes empty tileview with 0 tiles and balanced lock. */
    assert(nav_init() == 0);
    assert(g_lvgl_lock_depth == 0);
    assert(nav_get_tile_count() == 0);
    assert(nav_get_tile(0) == NULL);
    assert(nav_get_tile(-1) == NULL);
    assert(nav_get_tile_by_id("ha_data") == NULL);
    assert(nav_find_tile("ha_data") == -1);
    assert(nav_find_tile(NULL) == -1);
    assert(nav_get_tile_by_id(NULL) == NULL);

    /* 3. NULL / empty-id / NULL-create rejection. */
    const nav_page_desc_t bad_null_id = { NULL, noop_create, NULL };
    const nav_page_desc_t bad_empty_id = { "", noop_create, NULL };
    const nav_page_desc_t bad_null_create = { "bad_create", NULL, tracked_subscribe };
    assert(nav_add_page(NULL) == -1);
    assert(nav_add_page(&bad_null_id) == -1);
    assert(nav_add_page(&bad_empty_id) == -1);
    assert(nav_add_page(&bad_null_create) == -1);
    assert(nav_register_pages(NULL, 1) == -1);
    assert(nav_get_tile_count() == 0);
    assert(g_create_calls == 0);
    assert(g_subscribe_calls == 0);
    assert(g_lvgl_lock_depth == 0);

    /* 4. Lock-safe create() inside lock + subscribe() outside lock. */
    const nav_page_desc_t p0 = { "ha_data", tracked_create, tracked_subscribe };
    int idx0 = nav_add_page(&p0);
    assert(idx0 == 0);
    assert(nav_get_tile_count() == 1);
    assert(g_create_calls == 1);
    assert(g_subscribe_calls == 1);
    assert(g_lvgl_lock_depth == 0);
    assert(nav_get_tile(0) == g_last_created_tile);
    assert(nav_get_tile_by_id("ha_data") == g_last_created_tile);
    assert(nav_find_tile("ha_data") == 0);
    assert(nav_get_tile(1) == NULL);

    /* 5. Duplicate-ID rejection without invoking callbacks or leaking lock. */
    const nav_page_desc_t dup = { "ha_data", tracked_create, tracked_subscribe };
    assert(nav_add_page(&dup) == -1);
    assert(nav_get_tile_count() == 1);
    assert(g_create_calls == 1);
    assert(g_subscribe_calls == 1);
    assert(g_lvgl_lock_depth == 0);

    /* 6. nav_register_pages registers multiple entries in order (including NULL subscribe). */
    const nav_page_desc_t rest[2] = {
        { "ha_ctrl", noop_create, NULL },
        { "ha_mix", tracked_create, tracked_subscribe },
    };
    int added = nav_register_pages(rest, 2);
    assert(added == 2);
    assert(nav_get_tile_count() == 3);
    assert(nav_find_tile("ha_data") == 0);
    assert(nav_find_tile("ha_ctrl") == 1);
    assert(nav_find_tile("ha_mix") == 2);
    assert(nav_get_tile_by_id("ha_ctrl") == nav_get_tile(1));
    assert(nav_get_tile_by_id("ha_mix") == nav_get_tile(2));
    assert(nav_get_tile(0) != nav_get_tile(1));
    assert(nav_get_tile(1) != nav_get_tile(2));

    /* 7. Navigation by index and id; out-of-range / unknown / NULL are safe no-ops. */
    g_nav_go_calls = 0;
    nav_go_tile(1);
    assert(g_nav_go_calls == 1 && g_nav_last_col == 1);
    nav_go_tile_id("ha_mix");
    assert(g_nav_go_calls == 2 && g_nav_last_col == 2);
    nav_go_tile(-1);
    nav_go_tile(3);
    nav_go_tile_id("missing");
    nav_go_tile_id(NULL);
    assert(g_nav_go_calls == 2);

    /* 8. Overflow rejection at NAV_TILE_MAX. */
    char id_bufs[NAV_TILE_MAX + 2][16];
    for (int i = nav_get_tile_count(); i < NAV_TILE_MAX; i++) {
        snprintf(id_bufs[i], sizeof(id_bufs[i]), "extra_%d", i);
        nav_page_desc_t p = { id_bufs[i], noop_create, NULL };
        assert(nav_add_page(&p) == i);
    }
    assert(nav_get_tile_count() == NAV_TILE_MAX);
    unsigned creates_at_max = g_create_calls;
    const nav_page_desc_t overflow = { "overflow_page", tracked_create, tracked_subscribe };
    assert(nav_add_page(&overflow) == -1);
    assert(nav_get_tile_count() == NAV_TILE_MAX);
    assert(g_create_calls == creates_at_max);
    assert(g_lvgl_lock_depth == 0);

    /* 9. Re-running nav_init resets runtime tile count to 0. */
    assert(nav_init() == 0);
    assert(nav_get_tile_count() == 0);
    assert(nav_get_tile(0) == NULL);
    assert(nav_find_tile("ha_data") == -1);
    assert(g_lvgl_lock_depth == 0);

    return 0;
}
"""
)


BINDING_BEHAVIOR_HARNESS = (
    r"""
#include "lvgl.h"
#include "lv_port.h"
#include "home_assistant_config.h"
#include "view_event.h"
#include "view_event_adapter.h"
#include "ha_control_binding.h"
"""
    + FAKE_LVGL_IMPL
    + r"""
static size_t g_pending_state_slots[32];
static unsigned g_pending_state_count;

static view_event_adapter_result_t g_post_cmd_result = VIEW_EVENT_ADAPTER_OK;
static unsigned g_posted_switch_cmd_count;
static struct view_data_ha_switch_command g_last_switch_cmd;

bool view_event_adapter_init(void)
{
    g_pending_state_count = 0;
    g_post_cmd_result = VIEW_EVENT_ADAPTER_OK;
    g_posted_switch_cmd_count = 0;
    memset(&g_last_switch_cmd, 0, sizeof(g_last_switch_cmd));
    return true;
}

view_event_adapter_result_t view_event_adapter_post_command(
    enum view_event_id id, const void *payload, size_t payload_size)
{
    if (g_post_cmd_result != VIEW_EVENT_ADAPTER_OK) {
        return g_post_cmd_result;
    }
    if (id == VIEW_EVENT_HA_SWITCH_ST) {
        assert(payload != NULL && payload_size == sizeof(g_last_switch_cmd));
        g_last_switch_cmd = *(const struct view_data_ha_switch_command *)payload;
        g_posted_switch_cmd_count++;
    }
    return VIEW_EVENT_ADAPTER_OK;
}

view_event_adapter_result_t view_event_adapter_post_state(size_t slot)
{
    assert(g_pending_state_count < 32);
    g_pending_state_slots[g_pending_state_count++] = slot;
    return VIEW_EVENT_ADAPTER_OK;
}

void view_event_adapter_defer_state(size_t slot)
{
    assert(g_pending_state_count < 32);
    g_pending_state_slots[g_pending_state_count++] = slot;
}

bool view_event_adapter_lock(uint32_t timeout_ms)
{
    (void)timeout_ms;
    return true;
}

void view_event_adapter_unlock(void) {}

static void drain_states(void)
{
    while (g_pending_state_count > 0) {
        size_t slot = g_pending_state_slots[0];
        for (unsigned i = 1; i < g_pending_state_count; i++) {
            g_pending_state_slots[i - 1] = g_pending_state_slots[i];
        }
        g_pending_state_count--;
        assert(view_event_internal_dispatch_state(slot));
    }
}

static void deliver_model_update(uint8_t index, int value)
{
    struct view_data_ha_switch_data msg = {
        .index = index,
        .value = value,
    };
    assert(view_event_publish_state(
               VIEW_EVENT_HA_SWITCH_SET, &msg, sizeof(msg)) !=
           VIEW_EVENT_DELIVERY_INVALID);
    drain_states();
    assert(g_lvgl_lock_depth == 0);
}

static void deliver_publish_result(
    uint8_t index, int value, uint32_t generation, bool accepted)
{
    struct view_data_ha_switch_publish_result res = {
        .index = index,
        .value = value,
        .generation = generation,
        .accepted = accepted,
    };
    view_event_internal_dispatch_command(
        VIEW_EVENT_HA_SWITCH_PUBLISH_RESULT, &res);
    assert(g_lvgl_lock_depth == 0);
}

static unsigned count_active_timers(uint32_t period_filter)
{
    unsigned count = 0;
    for (size_t i = 0; i < g_fake_timers_used; i++) {
        if (g_fake_timers[i].active && !g_fake_timers[i].deleted) {
            if (period_filter == 0 || g_fake_timers[i].period == period_filter) {
                count++;
            }
        }
    }
    return count;
}

static lv_timer_t *find_active_timer(uint32_t period_filter)
{
    for (size_t i = 0; i < g_fake_timers_used; i++) {
        if (g_fake_timers[i].active && !g_fake_timers[i].deleted &&
            (period_filter == 0 || g_fake_timers[i].period == period_filter)) {
            return &g_fake_timers[i];
        }
    }
    return NULL;
}

static void fire_timer(lv_timer_t *timer)
{
    assert(timer != NULL && timer->active && !timer->deleted);
    timer->firing = true;
    if (timer->repeat_count == 1) {
        timer->active = false;
        timer->deleted = true;
    }
    timer->cb(timer);
    timer->firing = false;
}

static unsigned g_custom_updates;
static int g_custom_last_value;
static lv_obj_t *g_custom_last_widget;
static void *g_custom_last_aux;

static void custom_update_cb(lv_obj_t *widget, int value, void *aux)
{
    assert(widget != NULL && !widget->deleted);
    g_custom_updates++;
    g_custom_last_value = value;
    g_custom_last_widget = widget;
    g_custom_last_aux = aux;
}

int main(void)
{
    reset_fake_lvgl();
    assert(view_event_init());

    /* 1. Idempotent init outside LVGL lock + slot name mapping. */
    ha_control_binding_init();
    assert(g_lvgl_lock_depth == 0);
    ha_control_binding_init();
    assert(g_lvgl_lock_depth == 0);

    static const char *const expected_names[8] = {
        CONFIG_SWITCH1_UI_NAME, CONFIG_SWITCH2_UI_NAME,
        CONFIG_SWITCH3_UI_NAME, CONFIG_SWITCH4_UI_NAME,
        CONFIG_SWITCH5_UI_NAME, CONFIG_SWITCH6_UI_NAME,
        CONFIG_SWITCH7_UI_NAME, CONFIG_SWITCH8_UI_NAME,
    };
    for (uint8_t i = 0; i < 8; i++) {
        const char *name = ha_control_binding_slot_name(i);
        assert(name != NULL);
        assert(strcmp(name, expected_names[i]) == 0);
    }
    (void)ha_control_binding_slot_name(8);
    (void)ha_control_binding_slot_name(255);

    /* 2. Unbound valid slots & invalid indices tolerate model/result events without NULL deref. */
    unsigned takes_before = g_lvgl_take_calls;
    deliver_model_update(5, 1);
    deliver_publish_result(5, 1, 1, true);
    deliver_model_update(7, 42);
    deliver_model_update(8, 1);
    deliver_publish_result(99, 0, 1, false);
    assert(g_lvgl_take_calls > takes_before);
    assert(g_lvgl_take_calls == g_lvgl_give_calls);
    assert(g_posted_switch_cmd_count == 0);

    /* Binding slot 5 AFTER earlier model update syncs widget + icon immediately without posting. */
    lv_image_dsc_t img_on = { .id = 1 };
    lv_image_dsc_t img_off = { .id = 2 };
    lv_obj_t *btn5 = alloc_fake_obj(&g_fake_screen);
    lv_obj_t *icon5 = alloc_fake_obj(btn5);
    assert(ha_control_binding_bind_toggle(5, btn5, icon5, &img_on, &img_off));
    assert(lv_obj_has_state(btn5, LV_STATE_CHECKED));
    assert(icon5->image_src == &img_on);
    assert(g_posted_switch_cmd_count == 0);

    /* 3. Duplicate-slot bind rejection & invalid-arg rejection. */
    lv_obj_t *dup_widget = alloc_fake_obj(&g_fake_screen);
    assert(!ha_control_binding_bind_toggle(5, dup_widget, NULL, NULL, NULL));
    assert(!ha_control_binding_bind_slider(5, dup_widget));
    assert(!ha_control_binding_bind_arc(5, dup_widget, NULL, NULL));
    assert(!ha_control_binding_bind_custom(5, dup_widget, custom_update_cb, NULL));
    assert(!ha_control_binding_bind_toggle(8, dup_widget, NULL, NULL, NULL));
    assert(!ha_control_binding_bind_toggle(0, NULL, NULL, NULL, NULL));
    assert(!ha_control_binding_bind_arc(0, NULL, NULL, NULL));
    assert(!ha_control_binding_bind_slider(0, NULL));
    assert(!ha_control_binding_bind_custom(0, NULL, custom_update_cb, NULL));

    /* Original binding on slot 5 remains intact after rejected duplicate bind. */
    deliver_model_update(5, 0);
    assert(!lv_obj_has_state(btn5, LV_STATE_CHECKED));
    assert(icon5->image_src == &img_off);
    assert(g_posted_switch_cmd_count == 0);

    /* 4. Toggle immediate mode, publish result acceptance, and 2s timeout rollback. */
    lv_obj_t *sw2 = alloc_fake_obj(&g_fake_screen);
    assert(ha_control_binding_bind_toggle(2, sw2, NULL, NULL, NULL));
    assert(!lv_obj_has_state(sw2, LV_STATE_CHECKED));
    assert(g_posted_switch_cmd_count == 0);

    /* User toggles slot 5 ON -> immediate publish + 2000ms result timer (no 200ms debounce). */
    lv_obj_add_state(btn5, LV_STATE_CHECKED);
    lv_obj_send_event(btn5, LV_EVENT_VALUE_CHANGED, NULL);
    assert(icon5->image_src == &img_on);
    assert(g_posted_switch_cmd_count == 1);
    assert(g_last_switch_cmd.index == 5 && g_last_switch_cmd.value == 1);
    assert(count_active_timers(200) == 0);
    assert(count_active_timers(2000) == 1);

    /* Accepted publish result cancels result timer. */
    deliver_publish_result(5, 1, g_last_switch_cmd.generation, true);
    assert(count_active_timers(2000) == 0);
    assert(lv_obj_has_state(btn5, LV_STATE_CHECKED));

    /* User toggles slot 5 OFF, then 2s result timer expires -> rollback to ON without echo post. */
    lv_obj_remove_state(btn5, LV_STATE_CHECKED);
    lv_obj_send_event(btn5, LV_EVENT_VALUE_CHANGED, NULL);
    assert(g_posted_switch_cmd_count == 2);
    assert(g_last_switch_cmd.index == 5 && g_last_switch_cmd.value == 0);
    lv_timer_t *res_timer = find_active_timer(2000);
    assert(res_timer != NULL);
    fire_timer(res_timer);
    assert(lv_obj_has_state(btn5, LV_STATE_CHECKED));
    assert(icon5->image_src == &img_on);
    assert(g_posted_switch_cmd_count == 2);
    assert(count_active_timers(0) == 0);

    /* 5. Arc 200ms debounce, lv_timer_reset, and default "%d °C" formatting. */
    lv_obj_t *arc4 = alloc_fake_obj(&g_fake_screen);
    lv_obj_t *lbl4 = alloc_fake_obj(arc4);
    assert(ha_control_binding_bind_arc(4, arc4, lbl4, NULL));
    assert(lv_arc_get_value(arc4) == 0);
    assert(strcmp(lbl4->text, "0 °C") == 0);
    assert(g_posted_switch_cmd_count == 2);

    lv_arc_set_value(arc4, 22);
    lv_obj_send_event(arc4, LV_EVENT_VALUE_CHANGED, NULL);
    assert(strcmp(lbl4->text, "22 °C") == 0);
    assert(g_posted_switch_cmd_count == 2);
    lv_timer_t *arc_debounce = find_active_timer(200);
    assert(arc_debounce != NULL);

    lv_arc_set_value(arc4, 25);
    lv_obj_send_event(arc4, LV_EVENT_VALUE_CHANGED, NULL);
    assert(strcmp(lbl4->text, "25 °C") == 0);
    assert(g_posted_switch_cmd_count == 2);
    assert(arc_debounce->reset_count >= 1);

    fire_timer(arc_debounce);
    assert(g_posted_switch_cmd_count == 3);
    assert(g_last_switch_cmd.index == 4 && g_last_switch_cmd.value == 25);
    assert(count_active_timers(2000) == 1);
    deliver_publish_result(4, 25, g_last_switch_cmd.generation, true);
    assert(count_active_timers(0) == 0);

    /* 6. Slider 200ms debounce (initial model value 42) + immediate local-reject rollback. */
    lv_obj_t *slider7 = alloc_fake_obj(&g_fake_screen);
    assert(ha_control_binding_bind_slider(7, slider7));
    assert(lv_slider_get_value(slider7) == 42);
    assert(g_posted_switch_cmd_count == 3);

    lv_slider_set_value(slider7, 80, LV_ANIM_OFF);
    lv_obj_send_event(slider7, LV_EVENT_VALUE_CHANGED, NULL);
    lv_timer_t *slider_debounce = find_active_timer(200);
    assert(slider_debounce != NULL);
    g_post_cmd_result = VIEW_EVENT_ADAPTER_FULL;
    fire_timer(slider_debounce);
    g_post_cmd_result = VIEW_EVENT_ADAPTER_OK;
    assert(g_posted_switch_cmd_count == 3);
    assert(lv_slider_get_value(slider7) == 42);
    assert(count_active_timers(0) == 0);

    /* 7. Custom binding + ha_control_binding_user_value. */
    int custom_cookie = 123;
    lv_obj_t *custom3 = alloc_fake_obj(&g_fake_screen);
    assert(ha_control_binding_bind_custom(3, custom3, custom_update_cb, &custom_cookie));
    assert(g_custom_updates >= 1);
    assert(g_custom_last_widget == custom3);
    assert(g_custom_last_aux == &custom_cookie);
    assert(g_custom_last_value == 0);

    ha_control_binding_user_value(3, 7, HA_SWITCH_SYNC_IMMEDIATE);
    assert(g_posted_switch_cmd_count == 4);
    assert(g_last_switch_cmd.index == 3 && g_last_switch_cmd.value == 7);
    deliver_publish_result(3, 7, g_last_switch_cmd.generation, true);
    assert(count_active_timers(0) == 0);

    unsigned updates_before = g_custom_updates;
    deliver_model_update(3, 9);
    assert(g_custom_updates == updates_before + 1);
    assert(g_custom_last_value == 9);
    ha_control_binding_user_value(99, 1, HA_SWITCH_SYNC_IMMEDIATE);
    assert(g_posted_switch_cmd_count == 4);

    /* 8. LV_EVENT_DELETE cancels pending debounce + result timers, clears pointers, allows rebind. */
    /* 8a. Active debounce timer on slot 4. */
    lv_arc_set_value(arc4, 28);
    lv_obj_send_event(arc4, LV_EVENT_VALUE_CHANGED, NULL);
    assert(count_active_timers(200) == 1);
    lv_obj_delete(arc4);
    lbl4->deleted = true;
    assert(count_active_timers(200) == 0);

    /* 8b. Active result timer on slot 5. */
    lv_obj_remove_state(btn5, LV_STATE_CHECKED);
    lv_obj_send_event(btn5, LV_EVENT_VALUE_CHANGED, NULL);
    assert(count_active_timers(2000) == 1);
    uint32_t deleted_gen = g_last_switch_cmd.generation;
    lv_obj_delete(btn5);
    icon5->deleted = true;
    assert(count_active_timers(0) == 0);

    /* Model & result events for deleted slots must not touch deleted widgets/icons/labels. */
    deliver_model_update(4, 19);
    deliver_publish_result(5, 0, deleted_gen, false);
    deliver_model_update(5, 1);

    /* Freed slot 4 can now be rebound cleanly with a custom format string. */
    lv_obj_t *arc4_new = alloc_fake_obj(&g_fake_screen);
    lv_obj_t *lbl4_new = alloc_fake_obj(arc4_new);
    assert(ha_control_binding_bind_arc(4, arc4_new, lbl4_new, "%d%%"));
    assert(lv_arc_get_value(arc4_new) == 19);
    assert(strcmp(lbl4_new->text, "19%") == 0);

    /* Freed slot 5 can also be rebound cleanly and syncs to latest model value 1. */
    lv_obj_t *btn5_new = alloc_fake_obj(&g_fake_screen);
    lv_obj_t *icon5_new = alloc_fake_obj(btn5_new);
    assert(ha_control_binding_bind_toggle(5, btn5_new, icon5_new, &img_on, &img_off));
    assert(lv_obj_has_state(btn5_new, LV_STATE_CHECKED));
    assert(icon5_new->image_src == &img_on);
    assert(g_lvgl_lock_depth == 0);

    return 0;
}
"""
)


def compile_and_run_c_harness(
    *,
    repo_root: Path,
    harness_name: str,
    harness_source: str,
    extra_sources: list[Path],
    extra_include_dirs: list[Path],
) -> None:
    """Compile and run a host C11 harness with stub LVGL and sim/stubs headers."""
    with tempfile.TemporaryDirectory(prefix=f"{harness_name}_") as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "lvgl.h").write_text(
            textwrap.dedent(FAKE_LVGL_HEADER), encoding="utf-8"
        )
        harness_c = tmp_path / f"{harness_name}.c"
        binary = tmp_path / harness_name
        harness_c.write_text(
            textwrap.dedent(harness_source), encoding="utf-8"
        )

        cmd = [
            "cc",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Wno-unused-parameter",
            "-I",
            str(tmp_path),
            "-I",
            str(repo_root / "sim" / "stubs"),
            "-I",
            str(repo_root / "main"),
        ]
        for inc in extra_include_dirs:
            cmd.extend(["-I", str(inc)])
        cmd.append(str(harness_c))
        for src in extra_sources:
            cmd.append(str(src))
        cmd.extend(["-o", str(binary)])

        compile_proc = subprocess.run(
            cmd,
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if compile_proc.returncode != 0:
            raise AssertionError(
                f"{harness_name} failed to compile:\n"
                f"CMD: {' '.join(cmd)}\n"
                f"STDOUT:\n{compile_proc.stdout}\n"
                f"STDERR:\n{compile_proc.stderr}"
            )

        run_proc = subprocess.run(
            [str(binary)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if run_proc.returncode != 0:
            raise AssertionError(
                f"{harness_name} failed (rc={run_proc.returncode}):\n"
                f"STDOUT:\n{run_proc.stdout}\n"
                f"STDERR:\n{run_proc.stderr}"
            )


class NavContractTests(unittest.TestCase):
    def test_nav_header_and_source_static_contract(self) -> None:
        nav_h_path = ROOT / "main" / "nav" / "nav.h"
        nav_c_path = ROOT / "main" / "nav" / "nav.c"
        nav_h_raw = nav_h_path.read_text(encoding="utf-8")
        nav_c_raw = nav_c_path.read_text(encoding="utf-8")
        nav_h_code = mask_c_non_code(nav_h_raw)
        nav_c_code = mask_c_non_code(nav_c_raw)

        self.assertRegex(
            nav_h_code,
            r"#\s*define\s+NAV_TILE_MAX\s+\d+",
            "main/nav/nav.h must define NAV_TILE_MAX",
        )
        self.assertIsNone(
            re.search(r"#\s*define\s+NAV_TILE_COUNT\b", nav_h_code),
            "main/nav/nav.h must remove fixed #define NAV_TILE_COUNT",
        )
        for const_name, expected in (
            ("NAV_TILE_HA_DATA", "0"),
            ("NAV_TILE_HA_CTRL", "1"),
            ("NAV_TILE_HA_MIX", "2"),
        ):
            self.assertRegex(
                nav_h_code,
                rf"#\s*define\s+{const_name}\s+{expected}\b",
                f"main/nav/nav.h must preserve {const_name} = {expected}",
            )

        self.assertIn("nav_page_desc_t", nav_h_code)
        for symbol in (
            "nav_init",
            "nav_add_page",
            "nav_register_pages",
            "nav_get_tile_count",
            "nav_get_tile",
            "nav_get_tile_by_id",
            "nav_find_tile",
            "nav_go_tile",
            "nav_go_tile_id",
        ):
            self.assertRegex(
                nav_h_code,
                rf"\b{symbol}\s*\(",
                f"main/nav/nav.h must declare {symbol}()",
            )

        for path, raw in ((nav_h_path, nav_h_raw), (nav_c_path, nav_c_raw)):
            self.assertFalse(
                has_include_matching(raw, FORBIDDEN_NAV_INCLUDE_RE),
                f"{path.relative_to(ROOT)} must not include pages/ or ha/ headers",
            )

        add_body = extract_function_body(nav_c_code, "nav_add_page")
        take_pos = add_body.index("lv_port_sem_take")
        give_pos = add_body.rindex("lv_port_sem_give")
        create_match = re.search(r"->\s*create\s*\(", add_body)
        subscribe_match = re.search(r"->\s*subscribe\s*\(", add_body)
        self.assertIsNotNone(
            create_match, "nav_add_page must invoke page->create(tile)"
        )
        self.assertIsNotNone(
            subscribe_match, "nav_add_page must invoke page->subscribe()"
        )
        assert create_match is not None and subscribe_match is not None
        self.assertLess(take_pos, create_match.start())
        self.assertLess(create_match.start(), give_pos)
        self.assertLess(
            give_pos,
            subscribe_match.start(),
            "nav_add_page must invoke page->subscribe() outside LVGL lock",
        )

    def test_nav_host_c_dynamic_registration_locking_and_edge_cases(self) -> None:
        compile_and_run_c_harness(
            repo_root=ROOT,
            harness_name="nav_contract_test",
            harness_source=NAV_BEHAVIOR_HARNESS,
            extra_sources=[ROOT / "main" / "nav" / "nav.c"],
            extra_include_dirs=[ROOT / "main" / "nav"],
        )


class ControlBindingContractTests(unittest.TestCase):
    def test_control_binding_header_and_source_static_contract(self) -> None:
        binding_h_path = ROOT / "main" / "ha" / "ha_control_binding.h"
        binding_c_path = ROOT / "main" / "ha" / "ha_control_binding.c"
        self.assertTrue(
            binding_h_path.is_file(),
            "main/ha/ha_control_binding.h must exist",
        )
        self.assertTrue(
            binding_c_path.is_file(),
            "main/ha/ha_control_binding.c must exist",
        )

        header_code = mask_c_non_code(binding_h_path.read_text(encoding="utf-8"))
        source_raw = binding_c_path.read_text(encoding="utf-8")
        source_code = mask_c_non_code(source_raw)

        self.assertIn("ha_control_update_fn", header_code)
        for symbol in (
            "ha_control_binding_init",
            "ha_control_binding_slot_name",
            "ha_control_binding_bind_toggle",
            "ha_control_binding_bind_arc",
            "ha_control_binding_bind_slider",
            "ha_control_binding_bind_custom",
            "ha_control_binding_user_value",
        ):
            self.assertRegex(
                header_code,
                rf"\b{symbol}\s*\(",
                f"main/ha/ha_control_binding.h must declare {symbol}()",
            )

        for required in (
            "ha_switch_sync_t",
            "ha_switch_sync_init",
            "ha_switch_sync_user_changed",
            "ha_switch_sync_debounce_elapsed",
            "ha_switch_sync_publish_result",
            "ha_switch_sync_model_changed",
            "ha_switch_sync_local_rejected",
            "ha_switch_sync_result_timeout",
            "suppress_post",
            "lv_timer_reset",
            "LV_EVENT_DELETE",
            "VIEW_EVENT_HA_SWITCH_ST",
            "VIEW_EVENT_HA_SWITCH_SET",
            "VIEW_EVENT_HA_SWITCH_PUBLISH_RESULT",
            "lv_port_sem_take",
            "lv_port_sem_give",
        ):
            self.assertIn(
                required,
                source_code,
                f"main/ha/ha_control_binding.c must preserve {required}",
            )

        self.assertRegex(
            source_code, r"#\s*define\s+HA_SWITCH_DEBOUNCE_MS\s+200\b"
        )
        self.assertRegex(
            source_code, r"#\s*define\s+HA_SWITCH_RESULT_TIMEOUT_MS\s+2000\b"
        )
        self.assertIn('"%d °C"', strip_c_comments(source_raw))

    def test_control_binding_host_c_lifecycle_sync_and_safety(self) -> None:
        binding_c_path = ROOT / "main" / "ha" / "ha_control_binding.c"
        self.assertTrue(
            binding_c_path.is_file(),
            "main/ha/ha_control_binding.c must exist",
        )
        compile_and_run_c_harness(
            repo_root=ROOT,
            harness_name="ha_control_binding_contract_test",
            harness_source=BINDING_BEHAVIOR_HARNESS,
            extra_sources=[
                binding_c_path,
                ROOT / "main" / "ha" / "ha_switch_sync.c",
                ROOT / "main" / "view_event" / "view_event.c",
            ],
            extra_include_dirs=[
                ROOT / "main" / "ha",
                ROOT / "main" / "view_event",
                ROOT / "main" / "nav",
            ],
        )


class PagesContractTests(unittest.TestCase):
    def test_default_pages_registered_in_order(self) -> None:
        pages_h_path = ROOT / "main" / "pages" / "pages.h"
        pages_c_path = ROOT / "main" / "pages" / "pages.c"
        self.assertTrue(pages_h_path.is_file(), "main/pages/pages.h must exist")
        self.assertTrue(pages_c_path.is_file(), "main/pages/pages.c must exist")

        pages_h_code = mask_c_non_code(pages_h_path.read_text(encoding="utf-8"))
        self.assertRegex(
            pages_h_code,
            r"\bpages_register_all\s*\(",
            "main/pages/pages.h must declare pages_register_all()",
        )

        pages_c_no_comments = strip_c_comments(
            pages_c_path.read_text(encoding="utf-8")
        )
        pages_c_code = mask_c_non_code(pages_c_no_comments)

        table_match = re.search(
            r"\bnav_page_desc_t\s+[A-Za-z_][A-Za-z0-9_]*\s*\[\s*\d*\s*\]\s*=\s*\{",
            pages_c_no_comments,
        )
        self.assertIsNotNone(
            table_match,
            "main/pages/pages.c must define a nav_page_desc_t page table",
        )
        assert table_match is not None
        table_block = extract_braced_block(
            pages_c_no_comments, table_match.end() - 1
        )
        entries = extract_top_level_brace_entries(table_block)
        self.assertEqual(
            len(entries),
            3,
            f"Default page table must register exactly 3 pages, got {len(entries)}",
        )

        extracted_ids: list[str] = []
        for entry in entries:
            id_match = re.search(r'"([^"]+)"', entry)
            self.assertIsNotNone(
                id_match, f"Page descriptor entry missing string id: {entry}"
            )
            assert id_match is not None
            extracted_ids.append(id_match.group(1))

        self.assertEqual(
            extracted_ids,
            ["ha_data", "ha_ctrl", "ha_mix"],
            "Default pages must be registered in order: ha_data, ha_ctrl, ha_mix",
        )

        self.assertIn("page_sensor_data_create", entries[0])
        self.assertIn("page_sensor_data_subscribe", entries[0])
        self.assertIn("page_ha_ctrl_create", entries[1])
        self.assertIn("page_ha_mix_create", entries[2])
        self.assertIn("page_ha_mix_subscribe", entries[2])

        reg_body = extract_function_body(pages_c_code, "pages_register_all")
        self.assertIn(
            "nav_register_pages",
            reg_body,
            "pages_register_all() must call nav_register_pages()",
        )

    def test_page_ha_mix_subscribes_live_sensor_data(self) -> None:
        mix_h_path = ROOT / "main" / "pages" / "page_ha_mix.h"
        mix_c_path = ROOT / "main" / "pages" / "page_ha_mix.c"
        self.assertTrue(
            mix_h_path.is_file(), "main/pages/page_ha_mix.h must exist"
        )
        self.assertTrue(
            mix_c_path.is_file(), "main/pages/page_ha_mix.c must exist"
        )

        mix_h_code = mask_c_non_code(mix_h_path.read_text(encoding="utf-8"))
        self.assertRegex(mix_h_code, r"\bpage_ha_mix_create\s*\(")
        self.assertRegex(mix_h_code, r"\bpage_ha_mix_subscribe\s*\(")

        mix_c_raw = mix_c_path.read_text(encoding="utf-8")
        mix_c_code = mask_c_non_code(mix_c_raw)

        sub_fn_body = extract_function_body(mix_c_code, "page_ha_mix_subscribe")
        sub_match = re.search(
            r"\bview_event_subscribe\s*\(\s*VIEW_EVENT_SENSOR_DATA\s*,\s*&?"
            r"([A-Za-z_][A-Za-z0-9_]*)",
            sub_fn_body,
        )
        self.assertIsNotNone(
            sub_match,
            "page_ha_mix_subscribe() must subscribe to VIEW_EVENT_SENSOR_DATA",
        )
        assert sub_match is not None
        handler_name = sub_match.group(1)
        handler_body = extract_function_body(mix_c_code, handler_name)

        self.assertIn(
            "lv_port_sem_take",
            handler_body,
            f"{handler_name} must lock LVGL with lv_port_sem_take()",
        )
        self.assertIn(
            "lv_port_sem_give",
            handler_body,
            f"{handler_name} must unlock LVGL with lv_port_sem_give()",
        )
        self.assertIn(
            "SHT41_SENSOR_TEMP",
            mix_c_code,
            "page_ha_mix.c must update Temp card from SHT41_SENSOR_TEMP",
        )
        self.assertIn(
            "SHT41_SENSOR_HUMIDITY",
            mix_c_code,
            "page_ha_mix.c must update Humidity card from SHT41_SENSOR_HUMIDITY",
        )
        self.assertRegex(
            mix_c_code,
            r"\blv_label_set_text(?:_fmt)?\s*\(",
            "page_ha_mix.c must update sensor labels with lv_label_set_text",
        )
        self.assertIn(
            "ha_control_binding_bind_toggle",
            mix_c_code,
            "page_ha_mix.c must bind switches through ha_control_binding",
        )


class NavAndBindingHelperTests(unittest.TestCase):
    def test_strip_comments_preserves_strings_and_strips_comments(self) -> None:
        sample = (
            '/* "fake_id" */\n'
            'const char *a = "ha_data"; // "ignored"\n'
            'const char *b = "/* not comment */";\n'
        )
        cleaned = strip_c_comments(sample)
        self.assertNotIn("fake_id", cleaned)
        self.assertNotIn("ignored", cleaned)
        self.assertIn('"ha_data"', cleaned)
        self.assertIn('"/* not comment */"', cleaned)

    def test_extract_top_level_brace_entries_handles_nested_and_strings(
        self,
    ) -> None:
        block = (
            '{\n'
            '  { .id = "ha_data", .create = a, .subscribe = b },\n'
            '  { "ha_ctrl", c, NULL },\n'
            '  { .id = "{ha_mix}", .create = d, .subscribe = e },\n'
            '}'
        )
        entries = extract_top_level_brace_entries(block)
        self.assertEqual(len(entries), 3)
        self.assertIn('"ha_data"', entries[0])
        self.assertIn('"ha_ctrl"', entries[1])
        self.assertIn('"{ha_mix}"', entries[2])

    def test_extract_function_body_after_preprocessor_directive(self) -> None:
        sample = mask_c_non_code(
            '#include "foo.h"\n'
            "#define BUF 32\n"
            "static void on_data(\n"
            "    void *ctx, int id)\n"
            "{\n"
            "    if (id) {\n"
            "        lv_port_sem_take();\n"
            "        lv_port_sem_give();\n"
            "    }\n"
            "}\n"
        )
        body = extract_function_body(sample, "on_data")
        self.assertIn("lv_port_sem_take", body)
        self.assertIn("lv_port_sem_give", body)

    def test_forbidden_nav_include_detector_ignores_comments(self) -> None:
        commented = (
            '// #include "pages.h"\n'
            '/* #include "ha_control_binding.h" */\n'
            'const char *note = "#include \\"pages/pages.h\\"";\n'
        )
        self.assertFalse(
            has_include_matching(commented, FORBIDDEN_NAV_INCLUDE_RE)
        )
        for bad in (
            '#include "pages.h"\n',
            '#include "pages/pages.h"\n',
            '#include "page_ha_mix.h"\n',
            '#include "ha/ha_control_binding.h"\n',
            '#include "ha_switch.h"\n',
        ):
            with self.subTest(bad=bad.strip()):
                self.assertTrue(
                    has_include_matching(bad, FORBIDDEN_NAV_INCLUDE_RE)
                )
        for allowed in (
            '#include "nav.h"\n',
            '#include "lvgl.h"\n',
            '#include "lv_port.h"\n',
            '#include "sdkconfig.h"\n',
            '#include "hal/gpio_hal.h"\n',
        ):
            with self.subTest(allowed=allowed.strip()):
                self.assertFalse(
                    has_include_matching(allowed, FORBIDDEN_NAV_INCLUDE_RE)
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
