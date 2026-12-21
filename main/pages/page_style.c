#include "page_style.h"

#include <stddef.h>

lv_style_t g_style_card;
lv_style_t g_style_card_checked;
lv_style_t g_style_title;
lv_style_t g_style_muted;
lv_style_t g_style_indicator_accent;

static bool s_initialized = false;

static void _style_transparent_container(lv_obj_t *obj)
{
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_opa(obj, LV_OPA_TRANSP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_border_width(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_radius(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_shadow_width(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_column(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
}

void page_style_init(void)
{
    if (s_initialized) {
        return;
    }

    lv_style_init(&g_style_card);
    lv_style_set_bg_color(&g_style_card, lv_color_hex(UI_COLOR_SURFACE));
    lv_style_set_bg_opa(&g_style_card, LV_OPA_COVER);
    lv_style_set_radius(&g_style_card, UI_CARD_RADIUS);
    lv_style_set_border_width(&g_style_card, 0);
    lv_style_set_shadow_width(&g_style_card, 0);
    lv_style_set_outline_width(&g_style_card, 0);
    lv_style_set_pad_all(&g_style_card, 12);
    lv_style_set_pad_row(&g_style_card, 0);
    lv_style_set_pad_column(&g_style_card, 0);

    lv_style_init(&g_style_card_checked);
    lv_style_set_bg_color(
        &g_style_card_checked, lv_color_hex(UI_COLOR_SURFACE_CHECKED));
    lv_style_set_bg_opa(&g_style_card_checked, LV_OPA_COVER);

    lv_style_init(&g_style_title);
    lv_style_set_text_color(
        &g_style_title, lv_color_hex(UI_COLOR_TEXT_PRIMARY));
    lv_style_set_text_opa(&g_style_title, LV_OPA_COVER);
    lv_style_set_text_font(&g_style_title, UI_FONT_TITLE);
    lv_style_set_text_align(&g_style_title, LV_TEXT_ALIGN_CENTER);

    lv_style_init(&g_style_muted);
    lv_style_set_text_color(
        &g_style_muted, lv_color_hex(UI_COLOR_TEXT_MUTED));
    lv_style_set_text_opa(&g_style_muted, LV_OPA_COVER);
    lv_style_set_text_font(&g_style_muted, UI_FONT_LABEL);

    lv_style_init(&g_style_indicator_accent);
    lv_style_set_bg_color(
        &g_style_indicator_accent, lv_color_hex(UI_COLOR_ACCENT_GREEN));
    lv_style_set_bg_opa(&g_style_indicator_accent, LV_OPA_COVER);
    lv_style_set_arc_color(
        &g_style_indicator_accent, lv_color_hex(UI_COLOR_ACCENT_GREEN));
    lv_style_set_arc_opa(&g_style_indicator_accent, LV_OPA_COVER);

    s_initialized = true;
}

lv_obj_t *page_create_shell(lv_obj_t *tile, const char *title)
{
    if (tile == NULL) {
        return NULL;
    }

    page_style_init();

    /*
     * Wrap header + content in a full-tile vertical Flex container rather than
     * putting Flex directly on `tile`: base chrome (Wi-Fi icon in wifi_view.c
     * and Settings gear in settings_view.c) is attached to `tile` afterward
     * with corner alignment and without LV_OBJ_FLAG_IGNORE_LAYOUT.
     */
    lv_obj_t *shell = lv_obj_create(tile);
    _style_transparent_container(shell);
    lv_obj_set_size(shell, lv_pct(100), lv_pct(100));
    lv_obj_set_flex_flow(shell, LV_FLEX_FLOW_COLUMN);

    lv_obj_t *header = lv_obj_create(shell);
    _style_transparent_container(header);
    lv_obj_set_size(header, lv_pct(100), UI_HEADER_HEIGHT);

    lv_obj_t *title_label = lv_label_create(header);
    lv_label_set_text(title_label, title != NULL ? title : "");
    lv_obj_add_style(title_label, &g_style_title, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_center(title_label);

    lv_obj_t *content = lv_obj_create(shell);
    _style_transparent_container(content);
    lv_obj_set_width(content, lv_pct(100));
    lv_obj_set_flex_grow(content, 1);
    lv_obj_set_style_pad_left(content, UI_PAGE_PAD_X, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_right(content, UI_PAGE_PAD_X, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_top(content, UI_PAGE_PAD_TOP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_bottom(content, UI_PAGE_PAD_BOTTOM, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_column(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);

    return content;
}

lv_obj_t *page_create_card(lv_obj_t *parent, bool checkable)
{
    if (parent == NULL) {
        return NULL;
    }

    page_style_init();

    lv_obj_t *card = checkable ? lv_button_create(parent) : lv_obj_create(parent);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_style(card, &g_style_card, LV_PART_MAIN | LV_STATE_DEFAULT);
    if (checkable) {
        lv_obj_add_flag(
            card, LV_OBJ_FLAG_CHECKABLE | LV_OBJ_FLAG_SCROLL_ON_FOCUS);
        lv_obj_add_style(
            card, &g_style_card_checked, LV_PART_MAIN | LV_STATE_CHECKED);
    }
    return card;
}

lv_obj_t *page_create_label(
    lv_obj_t *parent, const char *text, const lv_font_t *font, lv_color_t color)
{
    if (parent == NULL) {
        return NULL;
    }

    lv_obj_t *label = lv_label_create(parent);
    lv_label_set_text(label, text != NULL ? text : "");
    lv_obj_set_style_text_color(label, color, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(label, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    if (font != NULL) {
        lv_obj_set_style_text_font(label, font, LV_PART_MAIN | LV_STATE_DEFAULT);
    }
    return label;
}

lv_obj_t *page_create_sensor_card(
    lv_obj_t *parent,
    const lv_image_dsc_t *icon,
    const char *name,
    const char *unit,
    lv_color_t accent,
    lv_obj_t **out_value_label)
{
    if (parent == NULL) {
        if (out_value_label != NULL) {
            *out_value_label = NULL;
        }
        return NULL;
    }

    lv_obj_t *card = page_create_card(parent, false);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(
        card,
        LV_FLEX_ALIGN_SPACE_BETWEEN,
        LV_FLEX_ALIGN_CENTER,
        LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_ver(card, 14, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_hor(card, 12, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *img = lv_image_create(card);
    if (icon != NULL) {
        lv_image_set_src(img, icon);
    }
    lv_obj_remove_flag(img, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *val_row = lv_obj_create(card);
    _style_transparent_container(val_row);
    lv_obj_set_size(val_row, lv_pct(100), LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(val_row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(
        val_row,
        LV_FLEX_ALIGN_CENTER,
        LV_FLEX_ALIGN_END,
        LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(val_row, 6, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *value_label = page_create_label(val_row, "N/A", UI_FONT_VALUE, accent);
    if (unit != NULL && unit[0] != '\0') {
        (void)page_create_label(val_row, unit, UI_FONT_UNIT, accent);
    }

    lv_obj_t *name_label = lv_label_create(card);
    lv_label_set_text(name_label, name != NULL ? name : "");
    lv_obj_add_style(name_label, &g_style_muted, LV_PART_MAIN | LV_STATE_DEFAULT);

    if (out_value_label != NULL) {
        *out_value_label = value_label;
    }
    return card;
}
