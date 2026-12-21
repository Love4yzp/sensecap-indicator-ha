#include "page_ha_mix.h"

#include "esp_err.h"
#include "esp_log.h"
#include "ha_control_binding.h"
#include "lv_port.h"
#include "page_style.h"
#include "view_data.h"
#include "view_event.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#define SENSOR_BUF_SIZE 32

LV_IMAGE_DECLARE(ui_img_ic_temp_png);
LV_IMAGE_DECLARE(ui_img_ic_hum_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch1_off_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_on_png);
LV_IMAGE_DECLARE(ui_img_ic_switch2_off_png);

static const char *TAG = "page_ha_mix";

static const int32_t k_mix_col_dsc[] = {
    LV_GRID_FR(1), LV_GRID_FR(1), LV_GRID_TEMPLATE_LAST
};

static const int32_t k_mix_row_dsc[] = {
    UI_CARD_HEIGHT_LG, UI_CARD_HEIGHT_SM, UI_CARD_HEIGHT_SM, LV_GRID_TEMPLATE_LAST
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

static void _create_mix_sensor_card(
    lv_obj_t *content, int32_t col,
    const lv_image_dsc_t *icon, const char *name, const char *unit,
    uint32_t accent_hex, lv_obj_t **label_slot)
{
    lv_obj_t *card = page_create_sensor_card(
        content, icon, name, unit, lv_color_hex(accent_hex), label_slot);
    if (card != NULL) {
        lv_obj_set_grid_cell(card, LV_GRID_ALIGN_STRETCH, col, 1,
                             LV_GRID_ALIGN_STRETCH, 0, 1);
    }
    if (label_slot != NULL && *label_slot != NULL) {
        lv_obj_add_event_cb(*label_slot, _on_label_delete, LV_EVENT_DELETE, label_slot);
    }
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

    lv_obj_t *content = page_create_shell(tile, "Home Assistant");
    if (content == NULL) {
        return;
    }

    lv_obj_set_layout(content, LV_LAYOUT_GRID);
    lv_obj_set_grid_dsc_array(content, k_mix_col_dsc, k_mix_row_dsc);
    lv_obj_set_style_pad_column(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_row(content, UI_GRID_GAP, LV_PART_MAIN | LV_STATE_DEFAULT);

    /*
     * Bound to local RP2040 readings (VIEW_EVENT_SENSOR_DATA) so Temp and Humidity
     * are live out of the box in Native, MQTT, and Sim modes. Swap the subscription
     * to VIEW_EVENT_HA_SENSOR if you want remote MQTT sensor values to override them.
     */
    _create_mix_sensor_card(content, 0, &ui_img_ic_temp_png,
                            "Temp", "°C", UI_COLOR_TEMP, &s_temp_label);
    _create_mix_sensor_card(content, 1, &ui_img_ic_hum_png,
                            "Humidity", "%", UI_COLOR_HUM, &s_hum_label);

    _create_large_toggle(content, 0, 0, 1, 2,
                         &ui_img_ic_switch2_on_png, &ui_img_ic_switch2_off_png);
    _create_row_toggle(content, 1, 1, 1,
                       &ui_img_ic_switch1_on_png, &ui_img_ic_switch1_off_png);
    _create_embedded_switch(content, 2, 1, 2);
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
