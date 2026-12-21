#!/usr/bin/env bash
# zsh/dash compat: lowercase/uppercase via tr/awk
# new_page.sh — scaffold a new LVGL page (tile under main/pages/ or modal)
#
# Usage:
#   ./scripts/new_page.sh <name> [tile|modal]
#
# Examples:
#   ./scripts/new_page.sh weather        # defaults to tile -> main/pages/page_weather.[ch]
#   ./scripts/new_page.sh weather tile
#   ./scripts/new_page.sh broker modal   # floating overlay under main/broker/

set -euo pipefail

NAME="${1:-}"
TYPE="${2:-tile}"

if [[ -z "$NAME" ]]; then
    echo "Usage: $0 <page_name> [tile|modal]"
    echo "  tile  — full-screen tileview page in main/pages/ (default)"
    echo "  modal — floating overlay dialog in main/<name>/"
    exit 1
fi

if [[ "$TYPE" != "tile" && "$TYPE" != "modal" ]]; then
    echo "Error: type must be 'tile' or 'modal'"
    exit 1
fi

# Derive names
SNAKE="$(echo "$NAME" | tr '[:upper:]' '[:lower:]')"
if [[ ! "$SNAKE" =~ ^[a-z][a-z0-9_]*$ ]]; then
    echo "Error: page name '$NAME' must be a valid C identifier (letters, digits, underscores, starting with a letter)"
    exit 1
fi
UPPER="$(echo "$SNAKE" | tr '[:lower:]' '[:upper:]')"
CAMEL="$(echo "$SNAKE" | awk -F'_' '{for(i=1;i<=NF;i++) $i=toupper(substr($i,1,1)) substr($i,2); OFS=""; print}')"

# ── Tile page under main/pages/ ──────────────────────────────────────────────
if [[ "$TYPE" == "tile" ]]; then
    DIR="main/pages"
    H="${DIR}/page_${SNAKE}.h"
    C="${DIR}/page_${SNAKE}.c"

    if [[ -e "$H" || -e "$C" ]]; then
        echo "Error: $H or $C already exists"
        exit 1
    fi

    mkdir -p "$DIR"

    cat > "$H" <<EOF
#ifndef PAGE_${UPPER}_H
#define PAGE_${UPPER}_H

#include "lvgl.h"

void page_${SNAKE}_create(lv_obj_t *tile);
void page_${SNAKE}_subscribe(void);

#endif /* PAGE_${UPPER}_H */
EOF

    cat > "$C" <<EOF
#include "page_${SNAKE}.h"

#include "esp_log.h"
#include "lv_port.h"
#include "page_style.h"
#include "view_data_types.h"
#include "view_event.h"

static const char *TAG = "page_${SNAKE}";

void page_${SNAKE}_create(lv_obj_t *tile) {
    /* Called by nav_add_page() while the LVGL lock is held. */
    lv_obj_t *content = page_create_shell(tile, "${CAMEL}");

    /* LVGL 9 stores grid descriptor pointers; keep arrays static const. */
    static const int32_t col_dsc[] = {
        LV_GRID_FR(1),
        LV_GRID_FR(1),
        LV_GRID_TEMPLATE_LAST,
    };
    static const int32_t row_dsc[] = {
        UI_CARD_HEIGHT_LG,
        LV_GRID_TEMPLATE_LAST,
    };
    lv_obj_set_layout(content, LV_LAYOUT_GRID);
    lv_obj_set_grid_dsc_array(content, col_dsc, row_dsc);

    /* ── build your Flex/Grid cards here ────────────────────────────────── */
    lv_obj_t *card = page_create_card(content, false);
    lv_obj_set_grid_cell(card,
                         LV_GRID_ALIGN_STRETCH, 0, 2,
                         LV_GRID_ALIGN_STRETCH, 0, 1);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(card,
                          LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER,
                          LV_FLEX_ALIGN_CENTER);

    page_create_label(card, "${CAMEL}", UI_FONT_VALUE,
                      lv_color_hex(UI_COLOR_TEXT_PRIMARY));
    page_create_label(card, "Edit main/pages/page_${SNAKE}.c", UI_FONT_LABEL,
                      lv_color_hex(UI_COLOR_TEXT_MUTED));
    /* ────────────────────────────────────────────────────────────────────── */
}

void page_${SNAKE}_subscribe(void) {
    /* Optional: called by nav_add_page() OUTSIDE the LVGL lock.
     * Register view_event_subscribe(...) callbacks here and wrap LVGL calls
     * inside callbacks with lv_port_sem_take() / lv_port_sem_give().
     * Or set .subscribe = NULL in main/pages/pages.c if unused. */
    ESP_LOGI(TAG, "page '${SNAKE}' ready");
}
EOF

    echo ""
    echo "✓ Created: $H"
    echo "✓ Created: $C"
    echo ""
    echo "━━━ Manual step required (1 file only) ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "1. main/pages/pages.c — include the header and add 1 entry to k_default_pages[]:"
    echo ""
    echo "   #include \"page_${SNAKE}.h\""
    echo ""
    echo "   { .id = \"${SNAKE}\", .create = page_${SNAKE}_create, .subscribe = page_${SNAKE}_subscribe },"
    echo "   /* (set .subscribe = NULL if this page does not subscribe to view_event) */"
    echo ""
    echo "   No edits needed in nav.h, CMakeLists.txt, indicator_view.c, or sim/main.c."
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# ── Modal overlay under main/<name>/ ─────────────────────────────────────────
else
    DIR="main/${SNAKE}"
    H="${DIR}/${SNAKE}_view.h"
    C="${DIR}/${SNAKE}_view.c"

    if [[ -d "$DIR" ]]; then
        echo "Error: directory $DIR already exists"
        exit 1
    fi

    mkdir -p "$DIR"

    cat > "$H" <<EOF
#pragma once

void ${SNAKE}_view_init(void);
void ${SNAKE}_view_show(void);
void ${SNAKE}_view_hide(void);
EOF

    cat > "$C" <<EOF
#include "${SNAKE}_view.h"

#include <string.h>
#include "lvgl.h"
#include "lv_port.h"
#include "sdkconfig.h"
#include "view_data_types.h"
#include "esp_log.h"

static const char *TAG = "${SNAKE}_view";
static lv_obj_t *s_overlay = NULL;

static void _on_close(lv_event_t *e) {
    (void)e;
    if (s_overlay) lv_obj_add_flag(s_overlay, LV_OBJ_FLAG_HIDDEN);
}

void ${SNAKE}_view_show(void) {
    if (!s_overlay) return;
    lv_port_sem_take();
    lv_obj_remove_flag(s_overlay, LV_OBJ_FLAG_HIDDEN);
    lv_obj_move_foreground(s_overlay);
    lv_port_sem_give();
}

void ${SNAKE}_view_hide(void) {
    if (!s_overlay) return;
    lv_port_sem_take();
    lv_obj_add_flag(s_overlay, LV_OBJ_FLAG_HIDDEN);
    lv_port_sem_give();
}

void ${SNAKE}_view_init(void) {
    lv_port_sem_take();

    s_overlay = lv_obj_create(lv_layer_top());
    lv_obj_set_size(s_overlay, CONFIG_LCD_EVB_SCREEN_WIDTH, CONFIG_LCD_EVB_SCREEN_HEIGHT);
    lv_obj_set_style_bg_color(s_overlay, lv_color_hex(0x101418), LV_PART_MAIN);
    lv_obj_set_style_bg_opa(s_overlay, LV_OPA_COVER, LV_PART_MAIN);
    lv_obj_set_style_border_width(s_overlay, 0, LV_PART_MAIN);
    lv_obj_set_style_pad_all(s_overlay, 16, LV_PART_MAIN);
    lv_obj_add_flag(s_overlay, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_flag(s_overlay, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
    lv_obj_add_flag(s_overlay, LV_OBJ_FLAG_HIDDEN);

    /* ── close button ───────────────────────────────────────────────────── */
    lv_obj_t *close_btn = lv_button_create(s_overlay);
    lv_obj_align(close_btn, LV_ALIGN_TOP_RIGHT, 0, 0);
    lv_obj_t *close_lbl = lv_label_create(close_btn);
    lv_label_set_text(close_lbl, LV_SYMBOL_CLOSE);
    lv_obj_add_event_cb(close_btn, _on_close, LV_EVENT_CLICKED, NULL);

    /* ── build your modal content here ─────────────────────────────────── */
    lv_obj_t *title = lv_label_create(s_overlay);
    lv_label_set_text(title, "${CAMEL}");
    lv_obj_set_style_text_color(title, lv_color_hex(0xFFFFFF), LV_PART_MAIN);
    lv_obj_align(title, LV_ALIGN_TOP_MID, 0, 8);
    /* ───────────────────────────────────────────────────────────────────── */

    lv_port_sem_give();
    ESP_LOGI(TAG, "init done");
}
EOF

    echo ""
    echo "✓ Created: $H"
    echo "✓ Created: $C"
    echo ""
    echo "━━━ Manual steps required ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "1. main/CMakeLists.txt — add \"${SNAKE}\" to DIRECTORIES_TO_INCLUDE:"
    echo "   set(DIRECTORIES_TO_INCLUDE \"util\" \"ha\" ... \"${SNAKE}\")"
    echo "   ⚠️  Without this, the .c files are silently excluded from the build."
    echo ""
    echo "2. main/indicator_view.c — add:"
    echo "   #include \"${SNAKE}/${SNAKE}_view.h\""
    echo "   ${SNAKE}_view_init();"
    echo ""
    echo "3. To show the modal from another domain, post an event or call:"
    echo "   ${SNAKE}_view_show();"
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
fi

echo ""
echo "Then verify: python3 scripts/dev_check.py --skip-build && ./dev sim"
