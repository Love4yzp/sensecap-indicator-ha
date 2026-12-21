#include "ha_control_binding.h"
#include "ha_switch_sync.h"

#include "esp_err.h"
#include "esp_log.h"
#include "home_assistant_config.h"
#include "lv_port.h"
#include "view_data.h"
#include "view_event.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define SWITCH_SLOT_COUNT CONFIG_HA_SWITCH_ENTITY_NUM
#define HA_SWITCH_DEBOUNCE_MS 200
#define HA_SWITCH_RESULT_TIMEOUT_MS 2000
#define DEFAULT_ARC_VALUE_FMT "%d °C"
#define ARC_VALUE_FMT_MAX_LEN 32

static const char *TAG = "ha-control-binding";

typedef struct {
    int index;
    lv_obj_t *widget;
    lv_obj_t *icon;
    const lv_image_dsc_t *icon_on;
    const lv_image_dsc_t *icon_off;
    lv_obj_t *value_label;
    char value_fmt[ARC_VALUE_FMT_MAX_LEN];
    void *aux;
    ha_control_update_fn update;
    ha_switch_sync_t sync;
    lv_timer_t *debounce_timer;
    lv_timer_t *result_timer;
    uint32_t result_generation;
    bool suppress_post;
} switch_slot_t;

typedef struct {
    switch_slot_t slots[SWITCH_SLOT_COUNT];
    bool slots_initialized;
    bool initialized;
} ha_control_binding_t;

static ha_control_binding_t _instance;

static const char *const switch_names[SWITCH_SLOT_COUNT] = {
    CONFIG_SWITCH1_UI_NAME,
    CONFIG_SWITCH2_UI_NAME,
    CONFIG_SWITCH3_UI_NAME,
    CONFIG_SWITCH4_UI_NAME,
    CONFIG_SWITCH5_UI_NAME,
    CONFIG_SWITCH6_UI_NAME,
    CONFIG_SWITCH7_UI_NAME,
    CONFIG_SWITCH8_UI_NAME,
};

static const int switch_defaults[CONFIG_HA_SWITCH_ENTITY_NUM] =
    CONFIG_SWITCH_DEFAULT_VALUES;

static void _initialize_slot_state(switch_slot_t *slot)
{
    ha_switch_sync_init(
        &slot->sync, switch_defaults[slot->index]);
}

static void _ensure_slots_initialized(ha_control_binding_t *s)
{
    if (s->slots_initialized) {
        return;
    }

    memset(s->slots, 0, sizeof(s->slots));
    for (int i = 0; i < SWITCH_SLOT_COUNT; i++) {
        switch_slot_t *slot = &s->slots[i];
        slot->index = i;
        _initialize_slot_state(slot);
    }
    s->slots_initialized = true;
}

static void _apply_slot_value(switch_slot_t *slot, int value)
{
    if (slot == NULL || slot->widget == NULL || slot->update == NULL) {
        return;
    }

    slot->suppress_post = true;
    slot->update(slot->widget, value, slot->aux);
    slot->suppress_post = false;
}

static void _apply_sync_action(
    switch_slot_t *slot, ha_switch_sync_action_t action)
{
    if (action.kind == HA_SWITCH_SYNC_ACTION_APPLY ||
        action.kind == HA_SWITCH_SYNC_ACTION_CANCEL_AND_APPLY) {
        _apply_slot_value(slot, action.value);
    }
}

static void _cancel_debounce_timer(switch_slot_t *slot)
{
    if (slot->debounce_timer != NULL) {
        lv_timer_delete(slot->debounce_timer);
        slot->debounce_timer = NULL;
    }
}

static void _cancel_result_timer(switch_slot_t *slot)
{
    if (slot->result_timer != NULL) {
        lv_timer_delete(slot->result_timer);
        slot->result_timer = NULL;
    }
}

static void _result_timeout_cb(lv_timer_t *timer)
{
    switch_slot_t *slot =
        (switch_slot_t *)lv_timer_get_user_data(timer);
    if (slot == NULL) {
        return;
    }

    slot->result_timer = NULL;
    ESP_LOGE(
        TAG,
        "switch publish result timed out: index=%d generation=%lu",
        slot->index,
        (unsigned long)slot->result_generation);
    ha_switch_sync_action_t action = ha_switch_sync_result_timeout(
        &slot->sync, slot->result_generation);
    _apply_sync_action(slot, action);
}

static bool _start_result_timer(
    switch_slot_t *slot, uint32_t generation)
{
    _cancel_result_timer(slot);
    slot->result_generation = generation;
    slot->result_timer = lv_timer_create(
        _result_timeout_cb, HA_SWITCH_RESULT_TIMEOUT_MS, slot);
    if (slot->result_timer != NULL) {
        lv_timer_set_repeat_count(slot->result_timer, 1);
        return true;
    } else {
        ESP_LOGE(
            TAG,
            "failed to create switch result timer: index=%d",
            slot->index);
        return false;
    }
}

static void _publish_action(
    switch_slot_t *slot, ha_switch_sync_action_t action)
{
    if (action.kind != HA_SWITCH_SYNC_ACTION_PUBLISH) {
        return;
    }

    struct view_data_ha_switch_command command = {
        .index = (uint8_t)slot->index,
        .value = action.value,
        .generation = action.generation,
    };

    ESP_LOGI(
        TAG,
        "switch%d: %d generation=%lu",
        slot->index + 1,
        action.value,
        (unsigned long)action.generation);
    view_event_delivery_t delivery = view_event_post_command(
        VIEW_EVENT_HA_SWITCH_ST, &command, sizeof(command));
    if (delivery == VIEW_EVENT_DELIVERY_ENQUEUED) {
        if (!_start_result_timer(slot, action.generation)) {
            ha_switch_sync_action_t rollback =
                ha_switch_sync_result_timeout(
                    &slot->sync, action.generation);
            _apply_sync_action(slot, rollback);
        }
        return;
    }

    ESP_LOGE(
        TAG,
        "failed to post switch event: delivery=%d",
        (int)delivery);
    ha_switch_sync_action_t rollback = ha_switch_sync_local_rejected(
        &slot->sync, action.generation);
    _apply_sync_action(slot, rollback);
}

static void _debounce_timer_cb(lv_timer_t *timer)
{
    switch_slot_t *slot =
        (switch_slot_t *)lv_timer_get_user_data(timer);
    if (slot == NULL) {
        return;
    }

    slot->debounce_timer = NULL;
    _publish_action(slot, ha_switch_sync_debounce_elapsed(&slot->sync));
}

static void _schedule_debounce(switch_slot_t *slot)
{
    if (slot->debounce_timer != NULL) {
        lv_timer_reset(slot->debounce_timer);
        return;
    }

    slot->debounce_timer = lv_timer_create(
        _debounce_timer_cb, HA_SWITCH_DEBOUNCE_MS, slot);
    if (slot->debounce_timer != NULL) {
        lv_timer_set_repeat_count(slot->debounce_timer, 1);
        return;
    }

    ESP_LOGE(
        TAG,
        "failed to create switch debounce timer: index=%d",
        slot->index);
    _publish_action(slot, ha_switch_sync_debounce_elapsed(&slot->sync));
}

static void _handle_user_value(
    switch_slot_t *slot, int value, ha_switch_sync_mode_t mode)
{
    ha_switch_sync_action_t action =
        ha_switch_sync_user_changed(&slot->sync, value, mode);
    if (action.kind == HA_SWITCH_SYNC_ACTION_SCHEDULE) {
        _schedule_debounce(slot);
    } else {
        _publish_action(slot, action);
    }
}

static void _set_toggle_icon(switch_slot_t *slot, bool checked)
{
    if (!slot || !slot->icon || !slot->icon_on || !slot->icon_off) {
        return;
    }

    lv_image_set_src(slot->icon, checked ? slot->icon_on : slot->icon_off);
}

static void _format_arc_label(const switch_slot_t *slot, int value)
{
    if (slot == NULL || slot->value_label == NULL) {
        return;
    }

    const char *fmt =
        slot->value_fmt[0] != '\0' ? slot->value_fmt : DEFAULT_ARC_VALUE_FMT;
    char buf[32];
    lv_snprintf(buf, sizeof(buf), fmt, value);
    lv_label_set_text(slot->value_label, buf);
}

static void _widget_delete_event_cb(lv_event_t *e)
{
    if (lv_event_get_code(e) != LV_EVENT_DELETE) {
        return;
    }

    switch_slot_t *slot = (switch_slot_t *)lv_event_get_user_data(e);
    if (slot == NULL) {
        return;
    }

    _cancel_debounce_timer(slot);
    _cancel_result_timer(slot);
    slot->result_generation = 0;
    slot->widget = NULL;
    slot->icon = NULL;
    slot->icon_on = NULL;
    slot->icon_off = NULL;
    slot->value_label = NULL;
    slot->value_fmt[0] = '\0';
    slot->aux = NULL;
    slot->update = NULL;
    slot->suppress_post = false;
}

static void _switch_toggle_event_cb(lv_event_t *e)
{
    if (lv_event_get_code(e) != LV_EVENT_VALUE_CHANGED) {
        return;
    }

    switch_slot_t *slot = (switch_slot_t *)lv_event_get_user_data(e);
    if (!slot || !slot->widget) {
        return;
    }

    bool checked = lv_obj_has_state(slot->widget, LV_STATE_CHECKED);
    _set_toggle_icon(slot, checked);
    int value = checked ? 1 : 0;
    if (slot->suppress_post) {
        return;
    }
    _handle_user_value(slot, value, HA_SWITCH_SYNC_IMMEDIATE);
}

static void _arc_event_cb(lv_event_t *e)
{
    if (lv_event_get_code(e) != LV_EVENT_VALUE_CHANGED) {
        return;
    }

    switch_slot_t *slot = (switch_slot_t *)lv_event_get_user_data(e);
    if (!slot || !slot->widget) {
        return;
    }

    int value = lv_arc_get_value(slot->widget);
    _format_arc_label(slot, value);
    if (slot->suppress_post) {
        return;
    }
    _handle_user_value(slot, value, HA_SWITCH_SYNC_DEBOUNCED);
}

static void _slider_event_cb(lv_event_t *e)
{
    if (lv_event_get_code(e) != LV_EVENT_VALUE_CHANGED) {
        return;
    }

    switch_slot_t *slot = (switch_slot_t *)lv_event_get_user_data(e);
    if (!slot || !slot->widget) {
        return;
    }

    int value = lv_slider_get_value(slot->widget);
    if (slot->suppress_post) {
        return;
    }
    _handle_user_value(slot, value, HA_SWITCH_SYNC_DEBOUNCED);
}

static void _update_toggle(lv_obj_t *w, int value, void *aux)
{
    (void)aux;

    if (value) {
        lv_obj_add_state(w, LV_STATE_CHECKED);
    } else {
        lv_obj_remove_state(w, LV_STATE_CHECKED);
    }
    lv_obj_send_event(w, LV_EVENT_VALUE_CHANGED, NULL);
}

static void _update_arc(lv_obj_t *w, int value, void *aux)
{
    switch_slot_t *slot = (switch_slot_t *)aux;
    _format_arc_label(slot, value);
    lv_arc_set_value(w, value);
    lv_obj_send_event(w, LV_EVENT_VALUE_CHANGED, NULL);
}

static void _update_slider(lv_obj_t *w, int value, void *aux)
{
    (void)aux;

    lv_slider_set_value(w, value, LV_ANIM_ON);
    lv_obj_send_event(w, LV_EVENT_VALUE_CHANGED, NULL);
}

static switch_slot_t *_slot_for(
    ha_control_binding_t *binding, uint8_t index)
{
    if (binding == NULL || index >= SWITCH_SLOT_COUNT) {
        return NULL;
    }
    return &binding->slots[index];
}

static void _handle_model_update(
    ha_control_binding_t *binding,
    const struct view_data_ha_switch_data *model)
{
    switch_slot_t *slot = _slot_for(binding, model->index);
    if (slot == NULL) {
        ESP_LOGW(TAG, "invalid model switch index %u", (unsigned)model->index);
        return;
    }

    _cancel_debounce_timer(slot);
    _cancel_result_timer(slot);
    ha_switch_sync_action_t action =
        ha_switch_sync_model_changed(&slot->sync, model->value);
    _apply_sync_action(slot, action);
}

static void _handle_publish_result(
    ha_control_binding_t *binding,
    const struct view_data_ha_switch_publish_result *result)
{
    switch_slot_t *slot = _slot_for(binding, result->index);
    if (slot == NULL) {
        ESP_LOGW(
            TAG,
            "invalid publish result switch index %u",
            (unsigned)result->index);
        return;
    }

    if (slot->result_timer != NULL &&
        slot->result_generation == result->generation) {
        _cancel_result_timer(slot);
    }
    ha_switch_sync_action_t action = ha_switch_sync_publish_result(
        &slot->sync,
        result->generation,
        result->value,
        result->accepted);
    _apply_sync_action(slot, action);
}

static void _view_event_handler(
    void *context, enum view_event_id id, const void *event_data)
{
    ha_control_binding_t *binding = (ha_control_binding_t *)context;
    if (binding == NULL || !binding->initialized || event_data == NULL) {
        return;
    }

    lv_port_sem_take();
    if (id == VIEW_EVENT_HA_SWITCH_SET) {
        _handle_model_update(
            binding,
            (const struct view_data_ha_switch_data *)event_data);
    } else if (id == VIEW_EVENT_HA_SWITCH_PUBLISH_RESULT) {
        _handle_publish_result(
            binding,
            (const struct view_data_ha_switch_publish_result *)event_data);
    }
    lv_port_sem_give();
}

static switch_slot_t *_prepare_bind_slot(uint8_t slot_index, lv_obj_t *widget)
{
    ha_control_binding_t *s = &_instance;
    _ensure_slots_initialized(s);

    if (slot_index >= SWITCH_SLOT_COUNT) {
        ESP_LOGE(TAG, "invalid control slot index %u", (unsigned)slot_index);
        return NULL;
    }
    if (widget == NULL) {
        ESP_LOGE(TAG, "cannot bind NULL widget to slot %u", (unsigned)slot_index);
        return NULL;
    }

    switch_slot_t *slot = &s->slots[slot_index];
    if (slot->widget != NULL) {
        ESP_LOGE(TAG, "control slot %u is already bound", (unsigned)slot_index);
        return NULL;
    }
    return slot;
}

void ha_control_binding_init(void)
{
    ha_control_binding_t *s = &_instance;
    if (s->initialized) {
        return;
    }

    _ensure_slots_initialized(s);
    s->initialized = true;

    ESP_ERROR_CHECK(view_event_subscribe(
        VIEW_EVENT_HA_SWITCH_SET, _view_event_handler, s) ? ESP_OK : ESP_FAIL);
    ESP_ERROR_CHECK(view_event_subscribe(
        VIEW_EVENT_HA_SWITCH_PUBLISH_RESULT,
        _view_event_handler,
        s) ? ESP_OK : ESP_FAIL);
}

const char *ha_control_binding_slot_name(uint8_t slot_index)
{
    if (slot_index >= SWITCH_SLOT_COUNT) {
        return "";
    }
    return switch_names[slot_index];
}

bool ha_control_binding_bind_toggle(uint8_t slot_index,
                                    lv_obj_t *widget,
                                    lv_obj_t *icon,
                                    const lv_image_dsc_t *icon_on,
                                    const lv_image_dsc_t *icon_off)
{
    switch_slot_t *slot = _prepare_bind_slot(slot_index, widget);
    if (slot == NULL) {
        return false;
    }

    slot->widget = widget;
    slot->icon = icon;
    slot->icon_on = icon_on;
    slot->icon_off = icon_off;
    slot->value_label = NULL;
    slot->value_fmt[0] = '\0';
    slot->aux = NULL;
    slot->update = _update_toggle;

    lv_obj_add_event_cb(widget, _switch_toggle_event_cb, LV_EVENT_VALUE_CHANGED, slot);
    lv_obj_add_event_cb(widget, _widget_delete_event_cb, LV_EVENT_DELETE, slot);
    _apply_slot_value(slot, slot->sync.visible_value);
    return true;
}

bool ha_control_binding_bind_arc(uint8_t slot_index,
                                 lv_obj_t *arc,
                                 lv_obj_t *value_label,
                                 const char *value_fmt)
{
    switch_slot_t *slot = _prepare_bind_slot(slot_index, arc);
    if (slot == NULL) {
        return false;
    }

    const char *fmt =
        value_fmt != NULL ? value_fmt : DEFAULT_ARC_VALUE_FMT;
    size_t len = strlen(fmt);
    if (len >= sizeof(slot->value_fmt)) {
        len = sizeof(slot->value_fmt) - 1;
    }

    slot->widget = arc;
    slot->icon = NULL;
    slot->icon_on = NULL;
    slot->icon_off = NULL;
    slot->value_label = value_label;
    memcpy(slot->value_fmt, fmt, len);
    slot->value_fmt[len] = '\0';
    slot->aux = slot;
    slot->update = _update_arc;

    lv_obj_add_event_cb(arc, _arc_event_cb, LV_EVENT_VALUE_CHANGED, slot);
    lv_obj_add_event_cb(arc, _widget_delete_event_cb, LV_EVENT_DELETE, slot);
    _apply_slot_value(slot, slot->sync.visible_value);
    return true;
}

bool ha_control_binding_bind_slider(uint8_t slot_index, lv_obj_t *slider)
{
    switch_slot_t *slot = _prepare_bind_slot(slot_index, slider);
    if (slot == NULL) {
        return false;
    }

    slot->widget = slider;
    slot->icon = NULL;
    slot->icon_on = NULL;
    slot->icon_off = NULL;
    slot->value_label = NULL;
    slot->value_fmt[0] = '\0';
    slot->aux = NULL;
    slot->update = _update_slider;

    lv_obj_add_event_cb(slider, _slider_event_cb, LV_EVENT_VALUE_CHANGED, slot);
    lv_obj_add_event_cb(slider, _widget_delete_event_cb, LV_EVENT_DELETE, slot);
    _apply_slot_value(slot, slot->sync.visible_value);
    return true;
}

bool ha_control_binding_bind_custom(uint8_t slot_index,
                                    lv_obj_t *widget,
                                    ha_control_update_fn update_fn,
                                    void *aux)
{
    if (update_fn == NULL) {
        ESP_LOGE(TAG, "cannot bind custom slot %u with NULL update_fn",
                 (unsigned)slot_index);
        return false;
    }

    switch_slot_t *slot = _prepare_bind_slot(slot_index, widget);
    if (slot == NULL) {
        return false;
    }

    slot->widget = widget;
    slot->icon = NULL;
    slot->icon_on = NULL;
    slot->icon_off = NULL;
    slot->value_label = NULL;
    slot->value_fmt[0] = '\0';
    slot->aux = aux;
    slot->update = update_fn;

    lv_obj_add_event_cb(widget, _widget_delete_event_cb, LV_EVENT_DELETE, slot);
    _apply_slot_value(slot, slot->sync.visible_value);
    return true;
}

void ha_control_binding_user_value(uint8_t slot_index,
                                   int value,
                                   ha_switch_sync_mode_t mode)
{
    ha_control_binding_t *s = &_instance;
    _ensure_slots_initialized(s);

    if (slot_index >= SWITCH_SLOT_COUNT) {
        ESP_LOGW(TAG, "invalid user value switch index %u", (unsigned)slot_index);
        return;
    }

    switch_slot_t *slot = &s->slots[slot_index];
    if (slot->suppress_post) {
        return;
    }
    _handle_user_value(slot, value, mode);
}
