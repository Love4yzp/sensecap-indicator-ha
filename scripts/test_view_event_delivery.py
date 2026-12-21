#!/usr/bin/env python3
"""Host regression tests for the public view-event delivery interface."""

from __future__ import annotations

import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <time.h>

#include "view_event.h"
#include "view_event_adapter.h"

static view_event_adapter_result_t command_result = VIEW_EVENT_ADAPTER_OK;
static view_event_adapter_result_t command_results[8];
static unsigned command_result_count;
static view_event_adapter_result_t state_result = VIEW_EVENT_ADAPTER_OK;
static unsigned command_calls;
static unsigned pending_count;
static size_t pending_slots[32];
static unsigned deferred_count;
static size_t deferred_slots[32];
static bool sync_busy;

bool view_event_adapter_init(void)
{
    command_calls = 0;
    command_result_count = 0;
    pending_count = 0;
    deferred_count = 0;
    sync_busy = false;
    return true;
}

view_event_adapter_result_t view_event_adapter_post_command(
    enum view_event_id id, const void *payload, size_t payload_size)
{
    (void)id;
    (void)payload;
    (void)payload_size;
    unsigned call = command_calls++;
    if (call < command_result_count) {
        return command_results[call];
    }
    return command_result;
}

view_event_adapter_result_t view_event_adapter_post_state(size_t slot)
{
    if (state_result == VIEW_EVENT_ADAPTER_OK) {
        assert(pending_count < 32);
        pending_slots[pending_count++] = slot;
    }
    return state_result;
}

void view_event_adapter_defer_state(size_t slot)
{
    assert(deferred_count < 32);
    deferred_slots[deferred_count++] = slot;
}

bool view_event_adapter_lock(uint32_t timeout_ms)
{
    (void)timeout_ms;
    return !sync_busy;
}
void view_event_adapter_unlock(void) {}

static size_t pop_pending(void)
{
    assert(pending_count > 0);
    size_t slot = pending_slots[0];
    for (unsigned i = 1; i < pending_count; i++) {
        pending_slots[i - 1] = pending_slots[i];
    }
    pending_count--;
    return slot;
}

static size_t pop_deferred(void)
{
    assert(deferred_count > 0);
    size_t slot = deferred_slots[0];
    for (unsigned i = 1; i < deferred_count; i++) {
        deferred_slots[i - 1] = deferred_slots[i];
    }
    deferred_count--;
    return slot;
}

static void drain_all(void)
{
    while (pending_count > 0) {
        assert(view_event_internal_dispatch_state(pop_pending()));
    }
}

static unsigned command_dispatches;
static void command_handler(void *context, enum view_event_id id, const void *payload)
{
    (void)context;
    (void)payload;
    assert(id == VIEW_EVENT_WIFI_LIST_REQ);
    command_dispatches++;
}

static unsigned sensor_dispatches;
static struct view_data_sensor_data last_sensor;

static void sensor_handler(void *context, enum view_event_id id, const void *payload)
{
    (void)context;
    assert(id == VIEW_EVENT_SENSOR_DATA);
    last_sensor = *(const struct view_data_sensor_data *)payload;
    sensor_dispatches++;
}

static double monotonic_seconds(void)
{
    struct timespec now;
    assert(timespec_get(&now, TIME_UTC) == TIME_UTC);
    return (double)now.tv_sec + (double)now.tv_nsec / 1000000000.0;
}

static view_event_delivery_t simulated_lvgl_callback(void)
{
    struct view_data_ha_switch_command switch_data = {
        .index = 0,
        .value = 1,
        .generation = 1,
    };
    return view_event_post_command(
        VIEW_EVENT_HA_SWITCH_ST, &switch_data, sizeof(switch_data));
}

int main(void)
{
    assert(view_event_init());
    assert(view_event_subscribe(VIEW_EVENT_SENSOR_DATA, sensor_handler, NULL));
    assert(view_event_subscribe(VIEW_EVENT_WIFI_LIST_REQ, command_handler, NULL));

    sync_busy = true;
    view_event_internal_dispatch_command(VIEW_EVENT_WIFI_LIST_REQ, NULL);
    sync_busy = false;
    assert(command_dispatches == 1);

    command_results[0] = VIEW_EVENT_ADAPTER_FULL;
    command_results[1] = VIEW_EVENT_ADAPTER_FULL;
    command_results[2] = VIEW_EVENT_ADAPTER_OK;
    command_result_count = 3;
    double started = monotonic_seconds();
    view_event_delivery_t result = simulated_lvgl_callback();
    double elapsed = monotonic_seconds() - started;

    assert(result == VIEW_EVENT_DELIVERY_ENQUEUED);
    assert(command_calls == 3);
    assert(elapsed < 0.100);

    struct view_event_stats stats;
    view_event_stats_get(&stats);
    assert(stats.command_enqueued == 1);
    assert(stats.command_retries == 2);

    command_calls = 0;
    command_result_count = 0;
    command_result = VIEW_EVENT_ADAPTER_FULL;
    started = monotonic_seconds();
    result = simulated_lvgl_callback();
    elapsed = monotonic_seconds() - started;
    assert(result == VIEW_EVENT_DELIVERY_REJECTED);
    assert(command_calls == 3);
    assert(elapsed < 0.100);
    view_event_stats_get(&stats);
    assert(stats.command_rejected == 1);
    assert(stats.command_retries == 4);

    command_result = VIEW_EVENT_ADAPTER_OK;
    assert(view_event_publish_state(
               VIEW_EVENT_WIFI_ST, NULL, 0) == VIEW_EVENT_DELIVERY_INVALID);
    assert(view_event_publish_state(
               VIEW_EVENT_SHUTDOWN, NULL, 0) == VIEW_EVENT_DELIVERY_INVALID);

    struct view_data_sensor_data co2 = {
        .sensor_type = SCD41_SENSOR_CO2,
        .value = 800.0f,
    };
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);

    co2.value = 900.0f;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2)) ==
           VIEW_EVENT_DELIVERY_COALESCED);

    struct view_data_sensor_data tvoc = {
        .sensor_type = SGP40_SENSOR_TVOC,
        .value = 42.0f,
    };
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &tvoc, sizeof(tvoc)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);
    assert(pending_count == 2);

    drain_all();
    assert(sensor_dispatches == 2);
    assert(last_sensor.sensor_type == SGP40_SENSOR_TVOC);

    for (uint8_t i = 0; i < 8; i++) {
        struct view_data_ha_switch_data switch_state = {
            .index = i,
            .value = i,
        };
        assert(view_event_publish_state(
                   VIEW_EVENT_HA_SWITCH_SET,
                   &switch_state,
                   sizeof(switch_state)) ==
               VIEW_EVENT_DELIVERY_ENQUEUED);
    }
    struct view_data_ha_switch_data latest_switch_state = {
        .index = 7,
        .value = 99,
    };
    assert(view_event_publish_state(
               VIEW_EVENT_HA_SWITCH_SET,
               &latest_switch_state,
               sizeof(latest_switch_state)) ==
           VIEW_EVENT_DELIVERY_COALESCED);
    drain_all();

    view_event_stats_get(&stats);
    assert(stats.state_enqueued == 10);
    assert(stats.state_coalesced == 2);
    assert(stats.state_dispatched == 10);
    assert(stats.invalid_publications == 2);

    struct view_data_sensor_history_data history = {0};
    history.sensor_type = SCD41_SENSOR_CO2;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA_HISTORY, &history, sizeof(history)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);
    drain_all();

    state_result = VIEW_EVENT_ADAPTER_FULL;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2)) ==
           VIEW_EVENT_DELIVERY_DROPPED);
    view_event_stats_get(&stats);
    assert(stats.state_dropped == 1);

    sync_busy = true;
    started = monotonic_seconds();
    result = view_event_publish_state(
        VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2));
    elapsed = monotonic_seconds() - started;
    assert(result == VIEW_EVENT_DELIVERY_DROPPED);
    assert(elapsed < 0.100);
    sync_busy = false;
    view_event_stats_get(&stats);
    assert(stats.state_dropped == 2);
    assert(stats.synchronization_busy == 1);

    state_result = VIEW_EVENT_ADAPTER_OK;
    co2.value = 1000.0f;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);
    size_t retry_slot = pop_pending();
    sync_busy = true;
    for (unsigned attempt = 0; attempt < 3; attempt++) {
        assert(!view_event_internal_dispatch_state(retry_slot));
        assert(deferred_count == 1);
        retry_slot = pop_deferred();
    }
    sync_busy = false;
    co2.value = 1100.0f;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &co2, sizeof(co2)) ==
           VIEW_EVENT_DELIVERY_COALESCED);
    assert(pending_count == 0);
    assert(view_event_internal_dispatch_state(retry_slot));
    assert(last_sensor.value == 1100.0f);

    view_event_stats_get(&stats);
    assert(stats.command_dispatched == 1);
    assert(stats.state_dropped == 2);
    assert(stats.state_dispatched == 12);
    assert(stats.synchronization_busy == 4);

    return 0;
}
"""


SUBSCRIBER_HEADROOM_HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "view_event.h"
#include "view_event_adapter.h"

static size_t pending_slots[32];
static unsigned pending_count;

bool view_event_adapter_init(void)
{
    pending_count = 0;
    return true;
}

view_event_adapter_result_t view_event_adapter_post_command(
    enum view_event_id id, const void *payload, size_t payload_size)
{
    (void)id;
    (void)payload;
    (void)payload_size;
    return VIEW_EVENT_ADAPTER_OK;
}

view_event_adapter_result_t view_event_adapter_post_state(size_t slot)
{
    assert(pending_count < 32);
    pending_slots[pending_count++] = slot;
    return VIEW_EVENT_ADAPTER_OK;
}

void view_event_adapter_defer_state(size_t slot)
{
    assert(pending_count < 32);
    pending_slots[pending_count++] = slot;
}

bool view_event_adapter_lock(uint32_t timeout_ms)
{
    (void)timeout_ms;
    return true;
}

void view_event_adapter_unlock(void) {}

static void drain_all(void)
{
    while (pending_count > 0) {
        size_t slot = pending_slots[0];
        for (unsigned i = 1; i < pending_count; i++) {
            pending_slots[i - 1] = pending_slots[i];
        }
        pending_count--;
        assert(view_event_internal_dispatch_state(slot));
    }
}

struct sub_counter {
    unsigned calls;
    float last_value;
};

static void sensor_fanout_handler(
    void *context, enum view_event_id id, const void *payload)
{
    assert(id == VIEW_EVENT_SENSOR_DATA);
    assert(payload != NULL);
    struct sub_counter *counter = (struct sub_counter *)context;
    counter->calls++;
    counter->last_value =
        ((const struct view_data_sensor_data *)payload)->value;
}

static unsigned unrelated_calls;
static void wifi_handler(
    void *context, enum view_event_id id, const void *payload)
{
    (void)context;
    (void)payload;
    assert(id == VIEW_EVENT_WIFI_ST);
    unrelated_calls++;
}

int main(void)
{
    /* 1. Verify full 64-subscriber headroom (>32) on one event and bounded overflow. */
    assert(view_event_init());
    struct sub_counter counters[64] = {0};
    for (size_t i = 0; i < 64; i++) {
        assert(view_event_subscribe(
            VIEW_EVENT_SENSOR_DATA, sensor_fanout_handler, &counters[i]));
    }
    assert(!view_event_subscribe(
        VIEW_EVENT_SENSOR_DATA, sensor_fanout_handler, &counters[0]));

    struct view_data_sensor_data temp = {
        .sensor_type = SHT41_SENSOR_TEMP,
        .value = 23.5f,
    };
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &temp, sizeof(temp)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);
    drain_all();
    for (size_t i = 0; i < 64; i++) {
        assert(counters[i].calls == 1);
        assert(counters[i].last_value == 23.5f);
    }

    /* 2. Verify >32 mixed subscribers filter cleanly by event id. */
    assert(view_event_init());
    struct sub_counter mixed_counters[40] = {0};
    unrelated_calls = 0;
    for (size_t i = 0; i < 40; i++) {
        assert(view_event_subscribe(
            VIEW_EVENT_SENSOR_DATA, sensor_fanout_handler, &mixed_counters[i]));
    }
    for (size_t i = 0; i < 24; i++) {
        assert(view_event_subscribe(VIEW_EVENT_WIFI_ST, wifi_handler, NULL));
    }
    assert(!view_event_subscribe(VIEW_EVENT_WIFI_ST, wifi_handler, NULL));

    temp.value = 26.0f;
    assert(view_event_publish_state(
               VIEW_EVENT_SENSOR_DATA, &temp, sizeof(temp)) ==
           VIEW_EVENT_DELIVERY_ENQUEUED);
    drain_all();
    for (size_t i = 0; i < 40; i++) {
        assert(mixed_counters[i].calls == 1);
        assert(mixed_counters[i].last_value == 26.0f);
    }
    assert(unrelated_calls == 0);

    return 0;
}
"""


class ViewEventDeliveryTests(unittest.TestCase):
    def _compile_and_run(self, harness_source: str, name: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / name
            harness = Path(tmp) / f"{name}.c"
            harness.write_text(textwrap.dedent(harness_source), encoding="utf-8")

            subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(ROOT / "main"),
                    "-I",
                    str(ROOT / "main" / "view_event"),
                    str(harness),
                    str(ROOT / "main" / "view_event" / "view_event.c"),
                    "-o",
                    str(binary),
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run([str(binary)], cwd=ROOT, check=True, timeout=2)

    def test_public_interface_handles_queue_pressure_without_blocking(self) -> None:
        self._compile_and_run(HARNESS, "view_event_test")

    def test_subscriber_table_supports_more_than_32_subscribers(self) -> None:
        self._compile_and_run(
            SUBSCRIBER_HEADROOM_HARNESS, "view_event_subscribers_test"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
