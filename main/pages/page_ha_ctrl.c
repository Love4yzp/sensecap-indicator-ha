#include "page_ha_ctrl.h"

#include "esp_log.h"
#include "ha_control_binding.h"

#include <stdbool.h>
#include <stdint.h>

#define TILE_WIDTH 480
#define HEADER_HEIGHT 85

#define CARD_WIDTH 214
#define CARD_HEIGHT 164
#define ROW_HEIGHT 78
#define CARD_RADIUS 12
#define CARD_BG 0x282828
#define CARD_BG_CHECKED 0x292829
#define TEXT_MUTED 0x9E9E9E
#define SWITCH_GREEN 0x529D53
#define SWITCH_TRACK 0x4F4F4F
#define ARC_TRACK 0x1C1C1C

LV_IMAGE_DECLARE(ui_img_ic_switch1_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_off_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_off_png);
LV_FONT_DECLARE(ui_font_font0);

static const char *TAG = "page_ha_ctrl";

static const char *_slot_label(uint8_t slot_index)
{
    const char *name = ha_control_binding_slot_name(slot_index);
    return name != NULL ? name : "";
}

static void _style_panel(lv_obj_t *obj, int32_t width, int32_t height, int32_t x, int32_t y)
{
    lv_obj_set_size(obj, width, height);
    lv_obj_set_pos(obj, x, y);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_radius(obj, CARD_RADIUS, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(obj, lv_color_hex(CARD_BG), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_border_width(obj, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
}

static void _style_checkable_card(lv_obj_t *btn, int32_t width, int32_t height, int32_t x, int32_t y)
{
    _style_panel(btn, width, height, x, y);
    lv_obj_add_flag(btn, LV_OBJ_FLAG_CHECKABLE | LV_OBJ_FLAG_SCROLL_ON_FOCUS);
    lv_obj_set_style_bg_color(btn, lv_color_hex(CARD_BG_CHECKED), LV_PART_MAIN | LV_STATE_CHECKED);
    lv_obj_set_style_bg_opa(btn, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_CHECKED);
}

static lv_obj_t *_create_label(lv_obj_t *parent, const char *text, const lv_font_t *font, uint32_t color)
{
    lv_obj_t *label = lv_label_create(parent);
    lv_label_set_text(label, text);
    lv_obj_set_style_text_color(label, lv_color_hex(color), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(label, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(label, font, LV_PART_MAIN | LV_STATE_DEFAULT);
    return label;
}

static void _create_header(lv_obj_t *tile, const char *title)
{
    lv_obj_t *header = lv_obj_create(tile);
    lv_obj_set_size(header, TILE_WIDTH, HEADER_HEIGHT);
    lv_obj_set_pos(header, 0, 0);
    lv_obj_remove_flag(header, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_opa(header, LV_OPA_TRANSP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_border_width(header, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(header, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *label = _create_label(header, title, &ui_font_font0, 0xFFFFFF);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_CENTER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_center(label);
}

static void _create_large_toggle(
    lv_obj_t *tile, uint8_t slot_index, int32_t x, int32_t y,
    const lv_image_dsc_t *icon_on, const lv_image_dsc_t *icon_off,
    int32_t icon_y)
{
    lv_obj_t *btn = lv_button_create(tile);
    _style_checkable_card(btn, CARD_WIDTH, CARD_HEIGHT, x, y);

    lv_obj_t *icon = lv_image_create(btn);
    lv_image_set_src(icon, icon_off);
    lv_obj_set_align(icon, LV_ALIGN_CENTER);
    lv_obj_set_y(icon, icon_y);
    lv_obj_add_flag(icon, LV_OBJ_FLAG_ADV_HITTEST);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *label = _create_label(btn, _slot_label(slot_index), &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_align(label, LV_ALIGN_BOTTOM_MID);
    lv_obj_set_y(label, -5);

    if (!ha_control_binding_bind_toggle(slot_index, btn, icon, icon_on, icon_off)) {
        ESP_LOGW(TAG, "failed to bind toggle slot %u", (unsigned)slot_index);
    }
}

static void _create_row_toggle(
    lv_obj_t *tile, uint8_t slot_index, int32_t x, int32_t y,
    const lv_image_dsc_t *icon_on, const lv_image_dsc_t *icon_off)
{
    lv_obj_t *btn = lv_button_create(tile);
    _style_checkable_card(btn, CARD_WIDTH, ROW_HEIGHT, x, y);

    lv_obj_t *icon = lv_image_create(btn);
    lv_image_set_src(icon, icon_off);
    lv_obj_set_pos(icon, 120, 2);
    lv_obj_add_flag(icon, LV_OBJ_FLAG_ADV_HITTEST);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *label = _create_label(btn, _slot_label(slot_index), &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_pos(label, 16, 22);

    if (!ha_control_binding_bind_toggle(slot_index, btn, icon, icon_on, icon_off)) {
        ESP_LOGW(TAG, "failed to bind row toggle slot %u", (unsigned)slot_index);
    }
}

static void _create_embedded_switch(
    lv_obj_t *tile, uint8_t slot_index, int32_t x, int32_t y,
    int32_t switch_width, int32_t switch_height)
{
    lv_obj_t *card = lv_button_create(tile);
    _style_panel(card, CARD_WIDTH, ROW_HEIGHT, x, y);
    lv_obj_add_flag(card, LV_OBJ_FLAG_SCROLL_ON_FOCUS);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_PRESS_LOCK | LV_OBJ_FLAG_CLICK_FOCUSABLE);

    lv_obj_t *label = _create_label(card, _slot_label(slot_index), &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_pos(label, 16, 22);

    lv_obj_t *toggle = lv_switch_create(card);
    lv_obj_set_size(toggle, switch_width, switch_height);
    lv_obj_set_pos(toggle, 115, 20);
    lv_obj_set_style_radius(toggle, 40, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_radius(toggle, 40, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(SWITCH_TRACK), LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(SWITCH_GREEN), LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_CHECKED);
    lv_obj_set_style_bg_color(toggle, lv_color_hex(0xFFFFFF), LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(toggle, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

    if (!ha_control_binding_bind_toggle(slot_index, toggle, NULL, NULL, NULL)) {
        ESP_LOGW(TAG, "failed to bind embedded switch slot %u", (unsigned)slot_index);
    }
}

static void _create_arc_card(lv_obj_t *tile, uint8_t slot_index)
{
    lv_obj_t *card = lv_obj_create(tile);
    _style_panel(card, CARD_WIDTH, CARD_HEIGHT, 244, 96);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_GESTURE_BUBBLE | LV_OBJ_FLAG_SNAPPABLE |
                            LV_OBJ_FLAG_SCROLL_ELASTIC | LV_OBJ_FLAG_SCROLL_MOMENTUM);

    lv_obj_t *arc = lv_arc_create(card);
    lv_obj_set_size(arc, 130, 125);
    lv_obj_set_align(arc, LV_ALIGN_CENTER);
    lv_obj_add_flag(arc, LV_OBJ_FLAG_FLEX_IN_NEW_TRACK);
    lv_obj_remove_flag(arc, LV_OBJ_FLAG_PRESS_LOCK | LV_OBJ_FLAG_GESTURE_BUBBLE | LV_OBJ_FLAG_SCROLLABLE |
                           LV_OBJ_FLAG_SCROLL_ELASTIC | LV_OBJ_FLAG_SCROLL_MOMENTUM | LV_OBJ_FLAG_SCROLL_CHAIN);
    lv_arc_set_bg_angles(arc, 140, 40);
    lv_obj_set_style_arc_color(arc, lv_color_hex(ARC_TRACK), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_opa(arc, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(arc, 0, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_color(arc, lv_color_hex(SWITCH_GREEN), LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_opa(arc, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_width(arc, 8, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_arc_rounded(arc, true, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(arc, lv_color_hex(0xFFFFFF), LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(arc, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

    lv_obj_t *label = _create_label(arc, _slot_label(slot_index), &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_x(label, 0);
    lv_obj_set_y(label, -5);
    lv_obj_set_align(label, LV_ALIGN_BOTTOM_MID);

    lv_obj_t *data = _create_label(arc, "0 °C", &lv_font_montserrat_24, 0xFFFFFF);
    lv_obj_set_x(data, 0);
    lv_obj_set_y(data, -50);
    lv_obj_set_align(data, LV_ALIGN_BOTTOM_MID);

    if (!ha_control_binding_bind_arc(slot_index, arc, data, "%d °C")) {
        ESP_LOGW(TAG, "failed to bind arc slot %u", (unsigned)slot_index);
    }
}

static void _create_slider_card(lv_obj_t *tile, uint8_t slot_index)
{
    lv_obj_t *card = lv_button_create(tile);
    _style_panel(card, 440, ROW_HEIGHT, 22, 360);
    lv_obj_add_flag(card, LV_OBJ_FLAG_SCROLL_ON_FOCUS);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);

    lv_obj_t *label = _create_label(card, _slot_label(slot_index), &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_align(label, LV_ALIGN_BOTTOM_MID);

    lv_obj_t *slider = lv_slider_create(card);
    if (lv_slider_get_mode(slider) == LV_SLIDER_MODE_RANGE) {
        lv_slider_set_left_value(slider, 0, LV_ANIM_OFF);
    }
    lv_obj_set_size(slider, 385, 20);
    lv_obj_set_pos(slider, 12, 12);
    lv_obj_set_style_radius(slider, 15, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(ARC_TRACK), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(SWITCH_GREEN), LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(slider, lv_color_hex(0xFFFFFF), LV_PART_KNOB | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(slider, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_DEFAULT);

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

    _create_header(tile, "HA Control");

    _create_large_toggle(tile, 3, 22, 96,
                         &ui_img_ic_switch2_on_png, &ui_img_ic_switch2_off_png, -10);
    _create_arc_card(tile, 4);
    _create_row_toggle(tile, 5, 22, 268,
                       &ui_img_ic_switch1_on_png, &ui_img_ic_switch1_off_png);
    _create_embedded_switch(tile, 6, 244, 268, 60, 28);
    _create_slider_card(tile, 7);
}
