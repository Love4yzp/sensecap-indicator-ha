#include "page_ha_mix.h"

#include "esp_err.h"
#include "esp_log.h"
#include "ha_control_binding.h"
#include "lv_port.h"
#include "view_data.h"
#include "view_event.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#define SENSOR_BUF_SIZE 32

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

LV_IMAGE_DECLARE(ui_img_ic_temp_png);
LV_IMAGE_DECLARE(ui_img_ic_hum_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_off_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_off_png);
LV_FONT_DECLARE(ui_font_font0);
LV_FONT_DECLARE(ui_font_font2);

static const char *TAG = "page_ha_mix";

typedef struct {
    enum sensor_data_type sensor_type;
    const lv_image_dsc_t *icon;
    const char *name;
    const char *unit;
    uint32_t accent_color;
    int32_t x;
    int32_t y;
    int32_t data_x;
    int32_t data_y;
    int32_t unit_y;
} mix_sensor_card_spec_t;

static const mix_sensor_card_spec_t k_mix_sensor_cards[] = {
    {
        .sensor_type = SHT41_SENSOR_TEMP,
        .icon = &ui_img_ic_temp_png,
        .name = "Temp",
        .unit = "°C",
        .accent_color = 0xECBF41,
        .x = 22,
        .y = 96,
        .data_x = 14,
        .data_y = 83,
        .unit_y = 85,
    },
    {
        .sensor_type = SHT41_SENSOR_HUMIDITY,
        .icon = &ui_img_ic_hum_png,
        .name = "Humidity",
        .unit = "%",
        .accent_color = 0x52AAE5,
        .x = 244,
        .y = 96,
        .data_x = 13,
        .data_y = 83,
        .unit_y = 83,
    },
};

static lv_obj_t *s_temp_label = NULL;
static lv_obj_t *s_hum_label = NULL;
static bool s_subscribed = false;

static const char *_slot_label(uint8_t slot_index)
{
    const char *name = ha_control_binding_slot_name(slot_index);
    return name != NULL ? name : "";
}

static void _on_label_delete(lv_event_t *e)
{
    lv_obj_t **slot = (lv_obj_t **)lv_event_get_user_data(e);
    if (slot != NULL && *slot == lv_event_get_target_obj(e)) {
        *slot = NULL;
    }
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

static void _create_sensor_card(lv_obj_t *tile, const mix_sensor_card_spec_t *spec)
{
    lv_color_t accent = lv_color_hex(spec->accent_color);

    lv_obj_t *card = lv_button_create(tile);
    _style_panel(card, CARD_WIDTH, CARD_HEIGHT, spec->x, spec->y);
    lv_obj_add_flag(card, LV_OBJ_FLAG_SCROLL_ON_FOCUS);

    lv_obj_t *icon = lv_image_create(card);
    lv_image_set_src(icon, spec->icon);
    lv_obj_set_pos(icon, 69, 22);
    lv_obj_add_flag(icon, LV_OBJ_FLAG_ADV_HITTEST);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    /*
     * Bound to local RP2040 readings (VIEW_EVENT_SENSOR_DATA) so Temp and Humidity
     * are live out of the box in Native, MQTT, and Sim modes. Swap the subscription
     * to VIEW_EVENT_HA_SENSOR if you want remote MQTT sensor values to override them.
     */
    lv_obj_t *data = lv_label_create(card);
    lv_obj_set_size(data, 100, LV_SIZE_CONTENT);
    lv_obj_set_pos(data, spec->data_x, spec->data_y);
    lv_label_set_text(data, "N/A");
    lv_obj_set_style_text_color(data, accent, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(data, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_align(data, LV_TEXT_ALIGN_RIGHT, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(data, &ui_font_font2, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *unit = _create_label(card, spec->unit, &lv_font_montserrat_24, spec->accent_color);
    lv_obj_set_pos(unit, 125, spec->unit_y);

    lv_obj_t *name = _create_label(card, spec->name, &lv_font_montserrat_18, TEXT_MUTED);
    lv_obj_set_align(name, LV_ALIGN_BOTTOM_MID);
    lv_obj_set_y(name, -5);

    if (spec->sensor_type == SHT41_SENSOR_TEMP) {
        s_temp_label = data;
        lv_obj_add_event_cb(data, _on_label_delete, LV_EVENT_DELETE, &s_temp_label);
    } else if (spec->sensor_type == SHT41_SENSOR_HUMIDITY) {
        s_hum_label = data;
        lv_obj_add_event_cb(data, _on_label_delete, LV_EVENT_DELETE, &s_hum_label);
    }
}

static void _create_large_toggle(
    lv_obj_t *tile, uint8_t slot_index, int32_t x, int32_t y,
    const lv_image_dsc_t *icon_on, const lv_image_dsc_t *icon_off,
    int32_t icon_x, int32_t icon_y)
{
    lv_obj_t *btn = lv_button_create(tile);
    _style_checkable_card(btn, CARD_WIDTH, CARD_HEIGHT, x, y);

    lv_obj_t *icon = lv_image_create(btn);
    lv_image_set_src(icon, icon_off);
    lv_obj_set_pos(icon, icon_x, icon_y);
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

static void _on_sensor_data(
    void *handler_args, enum view_event_id id, const void *event_data)
{
    (void)handler_args;
    if (id != VIEW_EVENT_SENSOR_DATA || event_data == NULL) {
        return;
    }

    const struct view_data_sensor_data *p_data =
        (const struct view_data_sensor_data *)event_data;
    char buf[SENSOR_BUF_SIZE];

    if (p_data->sensor_type == SHT41_SENSOR_TEMP) {
        if (p_data->value < 0) {
            snprintf(buf, sizeof(buf), "N/A");
        } else {
            snprintf(buf, sizeof(buf), "%.1f", p_data->value);
        }
    } else if (p_data->sensor_type == SHT41_SENSOR_HUMIDITY) {
        if (p_data->value < 0) {
            snprintf(buf, sizeof(buf), "N/A");
        } else {
            snprintf(buf, sizeof(buf), "%.0f", p_data->value);
        }
    } else {
        return;
    }

    lv_port_sem_take();
    lv_obj_t *target = (p_data->sensor_type == SHT41_SENSOR_TEMP)
        ? s_temp_label
        : s_hum_label;
    if (target != NULL) {
        lv_label_set_text(target, buf);
    }
    lv_port_sem_give();
}

void page_ha_mix_create(lv_obj_t *tile)
{
    if (tile == NULL) {
        ESP_LOGE(TAG, "HA mix tile is NULL");
        return;
    }

    s_temp_label = NULL;
    s_hum_label = NULL;

    _create_header(tile, "Home Assistant");
    for (size_t i = 0; i < sizeof(k_mix_sensor_cards) / sizeof(k_mix_sensor_cards[0]); i++) {
        _create_sensor_card(tile, &k_mix_sensor_cards[i]);
    }

    _create_large_toggle(tile, 0, 22, 268,
                         &ui_img_ic_switch2_on_png, &ui_img_ic_switch2_off_png, 39, 10);
    _create_row_toggle(tile, 1, 244, 268,
                       &ui_img_ic_switch1_on_png, &ui_img_ic_switch1_off_png);
    _create_embedded_switch(tile, 2, 243, 351, 80, 30);
}

void page_ha_mix_subscribe(void)
{
    if (s_subscribed) {
        return;
    }
    ESP_ERROR_CHECK(view_event_subscribe(
        VIEW_EVENT_SENSOR_DATA, _on_sensor_data, NULL) ? ESP_OK : ESP_FAIL);
    s_subscribed = true;
}
