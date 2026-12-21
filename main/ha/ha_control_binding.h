#ifndef HA_CONTROL_BINDING_H
#define HA_CONTROL_BINDING_H

#include "ha_switch_sync.h"
#include "lvgl.h"

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*ha_control_update_fn)(lv_obj_t *widget, int value, void *aux);

void ha_control_binding_init(void);

const char *ha_control_binding_slot_name(uint8_t slot_index);

bool ha_control_binding_bind_toggle(uint8_t slot_index,
                                    lv_obj_t *widget,
                                    lv_obj_t *icon,
                                    const lv_image_dsc_t *icon_on,
                                    const lv_image_dsc_t *icon_off);

bool ha_control_binding_bind_arc(uint8_t slot_index,
                                 lv_obj_t *arc,
                                 lv_obj_t *value_label,
                                 const char *value_fmt);

bool ha_control_binding_bind_slider(uint8_t slot_index, lv_obj_t *slider);

bool ha_control_binding_bind_custom(uint8_t slot_index,
                                    lv_obj_t *widget,
                                    ha_control_update_fn update_fn,
                                    void *aux);

void ha_control_binding_user_value(uint8_t slot_index,
                                   int value,
                                   ha_switch_sync_mode_t mode);

#ifdef __cplusplus
}
#endif

#endif /* HA_CONTROL_BINDING_H */
