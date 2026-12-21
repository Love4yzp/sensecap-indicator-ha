#include "page_sensor_data.h"

#include "esp_err.h"
#include "esp_log.h"
#include "home_assistant_config.h"
#include "lv_port.h"
#include "view_data.h"
#include "view_event.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#define SENSOR_BUF_SIZE 32

#define SENSOR_CARD_WIDTH  214
#define SENSOR_CARD_HEIGHT 164

LV_IMAGE_DECLARE(ui_img_ic_temp_png);
LV_IMAGE_DECLARE(ui_img_ic_hum_png);
LV_IMAGE_DECLARE(ui_img_ic_tvoc_png);
LV_IMAGE_DECLARE(ui_img_ic_co2_png);
LV_FONT_DECLARE(ui_font_font0);

static const char *TAG = "page_sensor_data";

typedef struct {
    enum sensor_data_type type;
    const lv_image_dsc_t *icon;
    const char *name;
    const char *unit;
    uint32_t accent_color;
    int32_t x;
    int32_t y;
} sensor_card_spec_t;

static const sensor_card_spec_t k_sensor_card_specs[] = {
    {
        .type = SHT41_SENSOR_TEMP,
        .icon = &ui_img_ic_temp_png,
        .name = "Temp",
        .unit = CONFIG_SENSOR1_UI_UNIT,
        .accent_color = 0xECBF41,
        .x = 22,
        .y = 96,
    },
    {
        .type = SHT41_SENSOR_HUMIDITY,
        .icon = &ui_img_ic_hum_png,
        .name = "Humidity",
        .unit = "%",
        .accent_color = 0x52AAE5,
        .x = 244,
        .y = 96,
    },
    {
        .type = SGP40_SENSOR_TVOC,
        .icon = &ui_img_ic_tvoc_png,
        .name = "tVOC",
        .unit = "index",
        .accent_color = 0xD76D46,
        .x = 22,
        .y = 268,
    },
    {
        .type = SCD41_SENSOR_CO2,
        .icon = &ui_img_ic_co2_png,
        .name = "CO2",
        .unit = "ppm",
        .accent_color = 0x4F9E52,
        .x = 244,
        .y = 268,
    },
};

static lv_obj_t *s_sensor_labels[ENUM_SENSOR_ALL] = {NULL};
static bool s_subscribed = false;

static void _on_label_delete(lv_event_t *e)
{
    lv_obj_t **slot = (lv_obj_t **)lv_event_get_user_data(e);
    if (slot != NULL && *slot == lv_event_get_target_obj(e)) {
        *slot = NULL;
    }
}

static void _format_sensor_data(
    char *buf, size_t buf_size, enum sensor_data_type sensor_type, float data)
{
    const char *format_style;

    if (data < 0) {
        snprintf(buf, buf_size, "N/A");
        return;
    }

    switch (sensor_type) {
        case SHT41_SENSOR_TEMP:
            format_style = "%.1f";
            break;
        case SCD41_SENSOR_CO2:
        case SGP40_SENSOR_TVOC:
        case SHT41_SENSOR_HUMIDITY:
        default:
            format_style = "%.0f";
            break;
    }
    snprintf(buf, buf_size, format_style, data);
}

static void _create_header(lv_obj_t *tile)
{
    lv_obj_t *header = lv_obj_create(tile);
    lv_obj_set_size(header, 480, 85);
    lv_obj_set_pos(header, 0, 0);
    lv_obj_remove_flag(header, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_opa(header, LV_OPA_TRANSP, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_border_width(header, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(header, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *title = lv_label_create(header);
    lv_label_set_text(title, "Home Assistant Data");
    lv_obj_set_style_text_color(title, lv_color_hex(0xFFFFFF), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(title, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_align(title, LV_TEXT_ALIGN_CENTER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(title, &ui_font_font0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_center(title);
}

static void _create_card(lv_obj_t *tile, const sensor_card_spec_t *spec)
{
    lv_color_t accent = lv_color_hex(spec->accent_color);

    lv_obj_t *card = lv_obj_create(tile);
    lv_obj_set_size(card, SENSOR_CARD_WIDTH, SENSOR_CARD_HEIGHT);
    lv_obj_set_pos(card, spec->x, spec->y);
    lv_obj_remove_flag(card, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_radius(card, 12, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_color(card, lv_color_hex(0x282828), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_bg_opa(card, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_border_width(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_pad_all(card, 0, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *icon = lv_image_create(card);
    lv_image_set_src(icon, spec->icon);
    lv_obj_set_pos(icon, 69, 22);
    lv_obj_remove_flag(icon, LV_OBJ_FLAG_SCROLLABLE);

    lv_obj_t *data = lv_label_create(card);
    lv_obj_set_width(data, 100);
    lv_obj_set_height(data, LV_SIZE_CONTENT);
    lv_obj_set_pos(data, 11, 79);
    lv_label_set_text(data, "N/A");
    lv_obj_set_style_text_color(data, accent, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(data, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_align(data, LV_TEXT_ALIGN_RIGHT, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(data, &lv_font_montserrat_26, LV_PART_MAIN | LV_STATE_DEFAULT);

    lv_obj_t *unit = lv_label_create(card);
    lv_label_set_text(unit, spec->unit);
    lv_obj_set_style_text_color(unit, accent, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(unit, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(unit, &lv_font_montserrat_24, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_align(unit, LV_ALIGN_BOTTOM_RIGHT, -18, -53);

    lv_obj_t *name = lv_label_create(card);
    lv_label_set_text(name, spec->name);
    lv_obj_set_align(name, LV_ALIGN_BOTTOM_MID);
    lv_obj_set_y(name, -5);
    lv_obj_set_style_text_color(name, lv_color_hex(0x9E9E9E), LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_opa(name, LV_OPA_COVER, LV_PART_MAIN | LV_STATE_DEFAULT);
    lv_obj_set_style_text_font(name, &lv_font_montserrat_18, LV_PART_MAIN | LV_STATE_DEFAULT);

    s_sensor_labels[spec->type] = data;
    lv_obj_add_event_cb(data, _on_label_delete, LV_EVENT_DELETE, &s_sensor_labels[spec->type]);
}

static void _on_sensor_data(
    void *handler_args, enum view_event_id id, const void *event_data)
{
    (void)handler_args;
    if (id != VIEW_EVENT_SENSOR_DATA) {
        return;
    }

    const struct view_data_sensor_data *p_data =
        (const struct view_data_sensor_data *)event_data;
    if (p_data == NULL) {
        ESP_LOGE(TAG, "event_data is NULL");
        return;
    }
    if ((unsigned)p_data->sensor_type >= (unsigned)ENUM_SENSOR_ALL) {
        ESP_LOGW(TAG, "invalid sensor_type: %d", (int)p_data->sensor_type);
        return;
    }

    char data_buf[SENSOR_BUF_SIZE];
    memset(data_buf, 0, sizeof(data_buf));
    _format_sensor_data(data_buf, sizeof(data_buf), p_data->sensor_type, p_data->value);

    lv_port_sem_take();
    lv_obj_t *label = s_sensor_labels[p_data->sensor_type];
    if (label != NULL) {
        lv_label_set_text(label, data_buf);
    }
    lv_port_sem_give();
}

void page_sensor_data_create(lv_obj_t *tile)
{
    if (tile == NULL) {
        ESP_LOGE(TAG, "sensor data tile is NULL");
        return;
    }

    memset(s_sensor_labels, 0, sizeof(s_sensor_labels));
    _create_header(tile);
    for (size_t i = 0; i < sizeof(k_sensor_card_specs) / sizeof(k_sensor_card_specs[0]); i++) {
        _create_card(tile, &k_sensor_card_specs[i]);
    }
}

void page_sensor_data_subscribe(void)
{
    if (s_subscribed) {
        return;
    }
    ESP_ERROR_CHECK(view_event_subscribe(
        VIEW_EVENT_SENSOR_DATA, _on_sensor_data, NULL) ? ESP_OK : ESP_FAIL);
    s_subscribed = true;
}
