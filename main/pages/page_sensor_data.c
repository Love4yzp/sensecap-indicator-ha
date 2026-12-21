#include "page_sensor_data.h"

#include "esp_err.h"
#include "esp_log.h"
#include "home_assistant_config.h"
#include "lv_port.h"
#include "page_style.h"
#include "view_data.h"
#include "view_event.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define SENSOR_BUF_SIZE 32

LV_IMAGE_DECLARE(ui_img_ic_temp_png);
LV_IMAGE_DECLARE(ui_img_ic_hum_png);
LV_IMAGE_DECLARE(ui_img_ic_tvoc_png);
LV_IMAGE_DECLARE(ui_img_ic_co2_png);

static const char *TAG = "page_sensor_data";

static const int32_t k_sensor_col_dsc[] = {
    LV_GRID_FR(1),
    LV_GRID_FR(1),
    LV_GRID_TEMPLATE_LAST,
};

static const int32_t k_sensor_row_dsc[] = {
    UI_CARD_HEIGHT_LG,
    UI_CARD_HEIGHT_LG,
    LV_GRID_TEMPLATE_LAST,
};

typedef struct {
    enum sensor_data_type type;
    const lv_image_dsc_t *icon;
    const char *name;
    const char *unit;
    uint32_t accent_color;
} sensor_card_spec_t;

static const sensor_card_spec_t k_sensor_card_specs[] = {
    {
        .type = SHT41_SENSOR_TEMP,
        .icon = &ui_img_ic_temp_png,
        .name = "Temp",
        .unit = CONFIG_SENSOR1_UI_UNIT,
        .accent_color = UI_COLOR_TEMP,
    },
    {
        .type = SHT41_SENSOR_HUMIDITY,
        .icon = &ui_img_ic_hum_png,
        .name = "Humidity",
        .unit = "%",
        .accent_color = UI_COLOR_HUM,
    },
    {
        .type = SGP40_SENSOR_TVOC,
        .icon = &ui_img_ic_tvoc_png,
        .name = "tVOC",
        .unit = "index",
        .accent_color = UI_COLOR_TVOC,
    },
    {
        .type = SCD41_SENSOR_CO2,
        .icon = &ui_img_ic_co2_png,
        .name = "CO2",
        .unit = "ppm",
        .accent_color = UI_COLOR_CO2,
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

    lv_obj_t *content = page_create_shell(tile, "Home Assistant Data");
    if (content == NULL) {
        ESP_LOGE(TAG, "failed to create sensor data shell");
        return;
    }
    lv_obj_set_grid_dsc_array(content, k_sensor_col_dsc, k_sensor_row_dsc);

    for (size_t i = 0; i < sizeof(k_sensor_card_specs) / sizeof(k_sensor_card_specs[0]); i++) {
        const sensor_card_spec_t *spec = &k_sensor_card_specs[i];
        lv_obj_t *value_label = NULL;
        lv_obj_t *card = page_create_sensor_card(
            content,
            spec->icon,
            spec->name,
            spec->unit,
            lv_color_hex(spec->accent_color),
            &value_label);
        if (card == NULL) {
            continue;
        }
        lv_obj_set_grid_cell(
            card,
            LV_GRID_ALIGN_STRETCH,
            (int32_t)(i % 2),
            1,
            LV_GRID_ALIGN_STRETCH,
            (int32_t)(i / 2),
            1);

        if (value_label != NULL) {
            s_sensor_labels[spec->type] = value_label;
            lv_obj_add_event_cb(
                value_label,
                _on_label_delete,
                LV_EVENT_DELETE,
                &s_sensor_labels[spec->type]);
        }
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
