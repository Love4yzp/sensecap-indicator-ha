#ifndef PAGE_STYLE_H
#define PAGE_STYLE_H

#include "lvgl.h"

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Color tokens (raw 24-bit RGB hex; wrap with lv_color_hex() for lv_color_t). */
#define UI_COLOR_BG              (0x101418)
#define UI_COLOR_SURFACE         (0x282828)
#define UI_COLOR_SURFACE_CHECKED (0x292829)
#define UI_COLOR_TRACK_DARK      (0x1C1C1C)
#define UI_COLOR_TRACK_MUTED     (0x4F4F4F)
#define UI_COLOR_TEXT_PRIMARY    (0xFFFFFF)
#define UI_COLOR_TEXT_MUTED      (0x9E9E9E)
#define UI_COLOR_ACCENT_GREEN    (0x529D53)
#define UI_COLOR_TEMP            (0xECBF41)
#define UI_COLOR_HUM             (0x52AAE5)
#define UI_COLOR_TVOC            (0xD76D46)
#define UI_COLOR_CO2             (0x4F9E52)

/* Geometry tokens (480x480 screen). */
#define UI_HEADER_HEIGHT   85
#define UI_PAGE_PAD_X      22
#define UI_PAGE_PAD_TOP    11
#define UI_PAGE_PAD_BOTTOM 48
#define UI_GRID_GAP        8
#define UI_CARD_RADIUS     12
#define UI_CARD_HEIGHT_LG  164
#define UI_CARD_HEIGHT_SM  78

/* Font tokens. */
LV_FONT_DECLARE(ui_font_font0);
LV_FONT_DECLARE(lv_font_montserrat_18);
LV_FONT_DECLARE(lv_font_montserrat_24);
LV_FONT_DECLARE(lv_font_montserrat_26);

#define UI_FONT_TITLE (&ui_font_font0)
#define UI_FONT_VALUE (&lv_font_montserrat_26)
#define UI_FONT_UNIT  (&lv_font_montserrat_24)
#define UI_FONT_LABEL (&lv_font_montserrat_18)

/* Shared static styles initialized once by page_style_init(). */
extern lv_style_t g_style_card;
extern lv_style_t g_style_card_checked;
extern lv_style_t g_style_title;
extern lv_style_t g_style_muted;
extern lv_style_t g_style_indicator_accent;

/**
 * Initialize shared page styles (idempotent; call under LVGL lock before
 * building pages).
 */
void page_style_init(void);

/**
 * Create the standard vertical Flex page shell (85px centered title header +
 * padded content container) inside a tile and return the content container.
 */
lv_obj_t *page_create_shell(lv_obj_t *tile, const char *title);

/**
 * Create a styled surface card (checkable lv_button or static lv_obj).
 */
lv_obj_t *page_create_card(lv_obj_t *parent, bool checkable);

/**
 * Create a label with explicit text, font, and color.
 */
lv_obj_t *page_create_label(
    lv_obj_t *parent, const char *text, const lv_font_t *font, lv_color_t color);

/**
 * Create a standard sensor readout card (icon, centered value + unit row,
 * muted name label) and optionally output the value label handle.
 */
lv_obj_t *page_create_sensor_card(
    lv_obj_t *parent,
    const lv_image_dsc_t *icon,
    const char *name,
    const char *unit,
    lv_color_t accent,
    lv_obj_t **out_value_label);

#ifdef __cplusplus
}
#endif

#endif /* PAGE_STYLE_H */
