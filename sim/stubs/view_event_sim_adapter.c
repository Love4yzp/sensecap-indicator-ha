/**
 * Synchronous view_event adapter for the PC simulator.
 *
 * Replaces the ESP-IDF event loop + FreeRTOS queue adapter used on hardware.
 * The simulator runs on a single thread, so commands dispatch immediately and
 * queued replaceable-state slots drain synchronously when the core releases
 * its internal lock.
 */
#include "view_event_adapter.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define SIM_STATE_QUEUE_CAPACITY (VIEW_EVENT_MAX_STATE_SLOTS * 2)

static unsigned s_lock_depth = 0;
static bool s_draining = false;
static size_t s_state_queue[SIM_STATE_QUEUE_CAPACITY];
static size_t s_queue_head = 0;
static size_t s_queue_tail = 0;
static size_t s_queue_count = 0;

static bool queue_push(size_t slot)
{
    if (s_queue_count >= SIM_STATE_QUEUE_CAPACITY) {
        return false;
    }
    s_state_queue[s_queue_tail] = slot;
    s_queue_tail = (s_queue_tail + 1) % SIM_STATE_QUEUE_CAPACITY;
    s_queue_count++;
    return true;
}

static bool queue_pop(size_t *slot)
{
    if (s_queue_count == 0) {
        return false;
    }
    *slot = s_state_queue[s_queue_head];
    s_queue_head = (s_queue_head + 1) % SIM_STATE_QUEUE_CAPACITY;
    s_queue_count--;
    return true;
}

static void drain_pending_states(void)
{
    if (s_draining || s_lock_depth > 0) {
        return;
    }
    s_draining = true;
    size_t slot = 0;
    while (queue_pop(&slot)) {
        (void)view_event_internal_dispatch_state(slot);
    }
    s_draining = false;
}

bool view_event_adapter_init(void)
{
    s_lock_depth = 0;
    s_draining = false;
    s_queue_head = 0;
    s_queue_tail = 0;
    s_queue_count = 0;
    return true;
}

view_event_adapter_result_t view_event_adapter_post_command(
    enum view_event_id id, const void *payload, size_t payload_size)
{
    union view_event_payload_storage copy;
    const void *dispatch_payload = NULL;
    if (payload_size > VIEW_EVENT_MAX_PAYLOAD_SIZE) {
        return VIEW_EVENT_ADAPTER_ERROR;
    }
    if (payload_size > 0) {
        memcpy(copy.bytes, payload, payload_size);
        dispatch_payload = copy.bytes;
    }
    view_event_internal_dispatch_command(id, dispatch_payload);
    return VIEW_EVENT_ADAPTER_OK;
}

view_event_adapter_result_t view_event_adapter_post_state(size_t slot)
{
    return queue_push(slot) ? VIEW_EVENT_ADAPTER_OK : VIEW_EVENT_ADAPTER_FULL;
}

void view_event_adapter_defer_state(size_t slot)
{
    (void)queue_push(slot);
}

bool view_event_adapter_lock(uint32_t timeout_ms)
{
    (void)timeout_ms;
    if (s_lock_depth > 0) {
        return false;
    }
    s_lock_depth = 1;
    return true;
}

void view_event_adapter_unlock(void)
{
    if (s_lock_depth > 0) {
        s_lock_depth--;
    }
    if (s_lock_depth == 0) {
        drain_pending_states();
    }
}
