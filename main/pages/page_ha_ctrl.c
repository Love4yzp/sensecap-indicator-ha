#include "page_ha_ctrl.h"

#include "esp_log.h"
#include "ha_control_binding.h"
#include "page_style.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

LV_IMAGE_DECLARE(ui_img_ic_switch1_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_off_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_off_png);

static const char *TAG = "page_ha_ctrl";

static const int32_t k_ctrl_col_dsc[] = {
    LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST
};

static const int32_t k_ctrl_row_dsc[] = {
    UI_CARD_HEIGHT_LG, UI_CARD_HEIGHT_SM, UI_CARD_HEIGHT_SM, LV_GRID_TEMPLATE_LAST
};

static const char *_slot_label(uint8_t slot_index)
{
    const char *name = ha_control_binding_slot_name(slot_index);
    return name != NULL ? name : "";
}

static void _create_large_toggle(
    lv_obj_t *content, uint8_t slot_index,
    int32_t col, int32_t row, int32_t row_span,
    const lv_image_dsc_t *icon_on, const lv_image_dsc_t *icon_off)
{
    lv_obj_t *card = page_create_card(content, true);
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1,
                         LV_GRID_ALIGN_STRETCH, row, row_span);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_ver(card, 14, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_hor(card, 12, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *icon = lv_image_create(card);
    lv_image_set_src(icon, icon_off);
    lv_obj_add_flag(icon, LV_OBJ_FLAG_ADV_HITTEST);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    page_create_label(card, _slot_label(slot_index), UI_FONT_LABEL,
                      lv_color_hex(UI_COLOR_TEXT_MUTED));

    if (!ha_control_binding_bind_toggle(slot_index, card, icon, icon_on, icon_off)) {
        ESP_LOGW(TAG, "failed to bind toggle slot %u", (unsigned)slot_index);
    }
}

static void _create_arc_card(
    lv_obj_t *content, uint8_t slot_index, int32_t col, int32_t row)
{
    lv_obj_t *card = page_create_card(content, false);
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1,
                         LV_GRID_ALIGN_STRETCH, row, 1);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_GESTURE_BUBBLE | LV_OBJ_FLAG_SNAPPABLE |
                             LV_OBJ_FLAG_SCROLL_ELASTIC | LV_OBJ_FLAG_SCROLL_MOMENTUM);

    lv_obj_t *arc = lv_arc_create(card);
    lv_obj_set_size(arc, 130, 125);
    lv_obj_align(arc, LV_ALIGN_CENTER, 0, -4);
    lv_obj_remove_flag(arc, LV_OBJ_FLAG_PRESS_LOCK | LV_OBJ_FLAG_GESTURE_BUBBLE |
                            LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_SCROLL_ELASTIC |
                            LV_OBJ_FLAG_SCROLL_MOMENTUM | LV_OBJ_FLAG_SCROLL_CHAIN);
    lv_arc_set_bg_angles(arc, 140, 40);
    lv_obj_set_style_arc_color(arc, lv_color_hex(UI_COLOR_TRACK_DARK),
                               LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_opa(arc, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(arc, 0, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_color(arc, lv_color_hex(UI_COLOR_ACCENT_GREEN),
                               LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_opa(arc, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_rounded(arc, true, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(arc, lv_color_hex(UI_COLOR_TEXT_PRIMARY),
                              LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(arc, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

    lv_obj_t *data = page_create_label(arc, "0 °C", &lv_font_montserrat_24,
                                       lv_color_hex(UI_COLOR_TEXT_PRIMARY));
    lv_obj_align(data, LV_ALIGN_CENTER, 0, -6);

    lv_obj_t *label = page_create_label(card, _slot_label(slot_index), UI_FONT_LABEL,
                                        lv_color_hex(UI_COLOR_TEXT_MUTED));
    lv_obj_align(label, LV_ALIGN_BOTTOM_MID, 0, -2);

    if (!ha_control_binding_bind_arc(slot_index, arc, data, "%d °C")) {
        ESP_LOGW(TAG, "failed to bind arc slot %u", (unsigned)slot_index);
    }
}

static void _create_row_toggle(
    lv_obj_t *content, uint8_t slot_index, int32_t col, int32_t row,
    const lv_image_dsc_t *icon_on, const lv_image_dsc_t *icon_off)
{
    lv_obj_t *card = page_create_card(content, true);
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1,
                         LV_GRID_ALIGN_STRETCH, row, 1);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_hor(card, 16, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_ver(card, 8, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_column(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    page_create_label(card, _slot_label(slot_index), UI_FONT_LABEL,
                      lv_color_hex(UI_COLOR_TEXT_MUTED));

    lv_obj_t *icon = lv_image_create(card);
    lv_image_set_src(icon, icon_off);
    lv_obj_add_flag(icon, LV_OBJ_FLAG_ADV_HITTEST);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    if (!ha_control_binding_bind_toggle(slot_index, card, icon, icon_on, icon_off)) {
        ESP_LOGW(TAG, "failed to bind row toggle slot %u", (unsigned)slot_index);
    }
}

static void _create_embedded_switch(
    lv_obj_t *content, uint8_t slot_index, int32_t col, int32_t row)
{
    lv_obj_t *card = page_create_card(content, false);
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1,
                         LV_GRID_ALIGN_STRETCH, row, 1);
    lv_obj_add_flag(card, LV_OBJ_FLAG_SCROLL_ON_FOCUS);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_PRESS_LOCK |
                             LV_OBJ_FLAG_CLICK_FOCUSABLE);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_SPACE_BETWEEN,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_hor(card, 16, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_ver(card, 8, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_column(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    page_create_label(card, _slot_label(slot_index), UI_FONT_LABEL,
                      lv_color_hex(UI_COLOR_TEXT_MUTED));

    lv_obj_t *toggle = lv_switch_create(card);
    lv_obj_set_size(toggle, 64, 30);
    lv_obj_set_style_radius(toggle, 40, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_radius(toggle, 40, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(UI_COLOR_TRACK_MUTED),
                              LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(UI_COLOR_TRACK_MUTED),
                              LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(UI_COLOR_ACCENT_GREEN),
                              LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(UI_COLOR_TEXT_PRIMARY),
                              LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

    if (!ha_control_binding_bind_toggle(slot_index, toggle, NULL, NULL, NULL)) {
        ESP_LOGW(TAG, "failed to bind embedded switch slot %u", (unsigned)slot_index);
    }
}

static void _create_slider_card(
    lv_obj_t *content, uint8_t slot_index, int32_t col, int32_t col_span, int32_t row)
{
    lv_obj_t *card = page_create_card(content, false);
    lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, col_span,
                         LV_GRID_ALIGN_STRETCH, row, 1);
    lv_obj_add_flag(card, LV_OBJ_FLAG_SCROLL_ON_FOCUS);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_GESTURE_BUBBLE |
                             LV_OBJ_FLAG_SCROLL_CHAIN);
    lv_obj_set_flex_flow(card, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_flex_align(card, LV_FLEX_ALIGN_SPACE_EVENLY,
                          LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_hor(card, 24, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_ver(card, 10, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *slider = lv_slider_create(card);
    lv_obj_set_size(slider, lv_pct(100), 18);
    lv_obj_remove_flag(slider, LV_OBJ_FLAG_GESTURE_BUBBLE | LV_OBJ_FLAG_SCROLL_CHAIN);
    lv_obj_set_style_radius(slider, 15, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_radius(slider, 15, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(UI_COLOR_TRACK_DARK),
                              LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(UI_COLOR_ACCENT_GREEN),
                              LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(UI_COLOR_TEXT_PRIMARY),
                              LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

    page_create_label(card, _slot_label(slot_index), UI_FONT_LABEL,
                      lv_color_hex(UI_COLOR_TEXT_MUTED));

    if (!ha_control_binding_bind_slider(slot_index, slider)) {
        ESP_LOGW(TAG, "failed to bind slider slot %u", (unsigned)slot_index);
    }
}

void page_ha_ctrl_create(lv_obj_t *tile)
{
    if (tile == NULL) {
        ESP_LOGE(TAG, "HA control tile is NULL");
        return;
    }

    lv_obj_t *content = page_create_shell(tile, "HA Control");
    if (content == NULL) {
        return;
    }

    lv_obj_set_layout(content, LV_LAYOUT_GRID);
    lv_obj_set_grid_dsc_array(content, k_ctrl_col_dsc, k_ctrl_row_dsc);
    lv_obj_set_style_pad_column(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);

    _create_large_toggle(content, 3, 0, 0, 1,
                         &ui_img_ic_switch2_on_png, &ui_img_ic_switch2_off_png);
    _create_arc_card(content, 4, 1, 0);
    _create_row_toggle(content, 5, 0, 1,
                       &ui_img_ic_switch1_on_png, &ui_img_ic_switch1_off_png);
    _create_embedded_switch(content, 6, 1, 1);
    _create_slider_card(content, 7, 0, 2, 2);
}
