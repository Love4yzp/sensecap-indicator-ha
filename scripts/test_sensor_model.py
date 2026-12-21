#!/usr/bin/env python3
"""Host unit tests for main/sensor/sensor_model.c (RP2040 packet parsing & cache)."""

from __future__ import annotations

import unittest

from host_test_helper import ROOT, compile_and_run_c_test


STUB_HEADERS = {
    "esp_log.h": """
        #pragma once
        typedef enum { ESP_LOG_NONE = 0 } esp_log_level_t;
        #define ESP_LOGE(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGW(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGI(tag, fmt, ...) ((void)(tag))
        static inline void esp_log_level_set(const char *tag, esp_log_level_t level)
        {
            (void)tag;
            (void)level;
        }
    """,
    "esp_sntp.h": "#pragma once\n",
    "freertos/semphr.h": """
        #pragma once
        #include <stdint.h>
        typedef void *SemaphoreHandle_t;
        typedef int BaseType_t;
        #define pdTRUE 1
        #define pdFALSE 0
        #define portMAX_DELAY 0xFFFFFFFFU
        SemaphoreHandle_t xSemaphoreCreateMutex(void);
        BaseType_t xSemaphoreTake(SemaphoreHandle_t sem, uint32_t ticks);
        BaseType_t xSemaphoreGive(SemaphoreHandle_t sem);
    """,
}

HARNESS = r"""
#include <assert.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "freertos/semphr.h"
#include "rp2040.h"
#include "sensor_model.h"
#include "view_event.h"

static int s_dummy_mutex = 1;
static int s_lock_depth = 0;
static bool s_fail_next_take = false;

static int s_publish_count = 0;
static enum view_event_id s_last_event_id = VIEW_EVENT_ALL;
static struct view_data_sensor_data s_last_payload;

SemaphoreHandle_t xSemaphoreCreateMutex(void)
{
    return &s_dummy_mutex;
}

BaseType_t xSemaphoreTake(SemaphoreHandle_t sem, uint32_t ticks)
{
    (void)ticks;
    assert(sem == &s_dummy_mutex);
    if (s_fail_next_take) {
        s_fail_next_take = false;
        return pdFALSE;
    }
    s_lock_depth++;
    return pdTRUE;
}

BaseType_t xSemaphoreGive(SemaphoreHandle_t sem)
{
    assert(sem == &s_dummy_mutex);
    assert(s_lock_depth > 0);
    s_lock_depth--;
    return pdTRUE;
}

view_event_delivery_t view_event_publish_state(
    enum view_event_id event_id,
    const void *payload,
    size_t payload_size)
{
    assert(s_lock_depth == 0); /* never hold sensor mutex across event publish */
    assert(payload != NULL);
    assert(payload_size == sizeof(struct view_data_sensor_data));
    s_publish_count++;
    s_last_event_id = event_id;
    memcpy(&s_last_payload, payload, payload_size);
    return VIEW_EVENT_DELIVERY_ENQUEUED;
}

static void make_packet(uint8_t out[5], uint8_t pkt_type, float value)
{
    out[0] = pkt_type;
    memcpy(&out[1], &value, sizeof(float));
}

int main(void)
{
    indicator_sensor_init();

    /* Initial state: all 4 sensors initialized to 0 with SENSOR_STATUS_INITED */
    for (int i = 0; i < ENUM_SENSOR_ALL; i++) {
        SensorData snapshot;
        assert(get_current_sensor_data(&snapshot, (enum sensor_data_type)i) == &snapshot);
        assert(snapshot.type == (enum sensor_data_type)i);
        assert(snapshot.status == SENSOR_STATUS_INITED);
        assert(snapshot.value == 0.0f);
        assert(strcmp(get_sensor_name((enum sensor_data_type)i), "Unknown") != 0);
    }
    assert(strcmp(get_sensor_name(ENUM_SENSOR_ALL), "Unknown") == 0);

    /* Parse all four built-in RP2040 sensor packet types */
    uint8_t pkt[5];

    make_packet(pkt, PKT_TYPE_SENSOR_SCD41_CO2, 812.5f);
    assert(_sensor_data_parse_handle(pkt, sizeof(pkt)) == 0);
    assert(s_publish_count == 1);
    assert(s_last_event_id == VIEW_EVENT_SENSOR_DATA);
    assert(s_last_payload.sensor_type == SCD41_SENSOR_CO2);
    assert(fabsf(s_last_payload.value - 812.5f) < 1e-4f);
    assert(get_sensor_int_value(SCD41_SENSOR_CO2) == 812);
    assert(fabsf(get_sensor_float_value(SCD41_SENSOR_CO2) - 812.5f) < 1e-4f);

    make_packet(pkt, PKT_TYPE_SENSOR_SGP40_TVOC_INDEX, 145.0f);
    assert(_sensor_data_parse_handle(pkt, sizeof(pkt)) == 0);
    assert(s_publish_count == 2);
    assert(s_last_payload.sensor_type == SGP40_SENSOR_TVOC);
    assert(get_sensor_int_value(SGP40_SENSOR_TVOC) == 145);

    make_packet(pkt, PKT_TYPE_SENSOR_SHT41_TEMP, -4.25f);
    assert(_sensor_data_parse_handle(pkt, sizeof(pkt)) == 0);
    assert(s_publish_count == 3);
    assert(s_last_payload.sensor_type == SHT41_SENSOR_TEMP);
    assert(fabsf(get_sensor_float_value(SHT41_SENSOR_TEMP) - (-4.25f)) < 1e-4f);

    make_packet(pkt, PKT_TYPE_SENSOR_SHT41_HUMIDITY, 63.75f);
    assert(_sensor_data_parse_handle(pkt, sizeof(pkt)) == 0);
    assert(s_publish_count == 4);
    assert(s_last_payload.sensor_type == SHT41_SENSOR_HUMIDITY);
    assert(fabsf(get_sensor_float_value(SHT41_SENSOR_HUMIDITY) - 63.75f) < 1e-4f);

    SensorData hum;
    get_current_sensor_data(&hum, SHT41_SENSOR_HUMIDITY);
    assert(hum.status == SENSOR_STATUS_OK);
    assert(fabsf(hum.value - 63.75f) < 1e-4f);

    /* Short or negative packet (< 5 bytes) rejected cleanly without publishing */
    assert(_sensor_data_parse_handle(pkt, -1) == -1);
    assert(_sensor_data_parse_handle(pkt, 4) == -1);
    assert(_sensor_data_parse_handle(pkt, 0) == -1);
    assert(s_publish_count == 4);

    /* Unknown packet type ignored without publishing or corrupting state */
    make_packet(pkt, 0xFE, 999.0f);
    assert(_sensor_data_parse_handle(pkt, sizeof(pkt)) == 0);
    assert(s_publish_count == 4);

    /* Direct API error checks */
    assert(update_sensor_data(ENUM_SENSOR_ALL, pkt + 1) == SENSOR_ERR_INVALID_TYPE);
    assert(update_sensor_data(SCD41_SENSOR_CO2, NULL) == SENSOR_ERR_INVALID_TYPE);
    s_fail_next_take = true;
    assert(update_sensor_data(SCD41_SENSOR_CO2, pkt + 1) == SENSOR_ERR_MUTEX_FAIL);
    assert(s_publish_count == 4);
    assert(s_lock_depth == 0);

    return 0;
}
"""


class SensorModelTests(unittest.TestCase):
    def test_rp2040_packet_parsing_cache_and_event_publish(self) -> None:
        compile_and_run_c_test(
            HARNESS,
            sources=[ROOT / "main" / "sensor" / "sensor_model.c"],
            include_dirs=[
                ROOT / "main",
                ROOT / "main" / "sensor",
                ROOT / "main" / "rp2040",
                ROOT / "main" / "view_event",
            ],
            stub_headers=STUB_HEADERS,
            ldflags=["-lm"],
            timeout=5,
            binary_name="sensor_model_test",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
