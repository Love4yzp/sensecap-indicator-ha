#ifndef PAGE_SENSOR_DATA_H
#define PAGE_SENSOR_DATA_H

#include "lvgl.h"

#ifdef __cplusplus
extern "C" {
#endif

void page_sensor_data_create(lv_obj_t *tile);
void page_sensor_data_subscribe(void);

#ifdef __cplusplus
}
#endif

#endif /* PAGE_SENSOR_DATA_H */
