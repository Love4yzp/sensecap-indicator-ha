/*
 * SPDX-FileCopyrightText: 2015-2022 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include "esp_err.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"

#ifdef __cplusplus
extern "C" {
#endif

esp_err_t bsp_lcd_init(void);
esp_err_t bsp_lcd_deinit(void);
esp_err_t bsp_lcd_flush(int x1, int y1, int x2, int y2, const void *p_data);
esp_lcd_panel_handle_t bsp_lcd_get_panel_handle(void);
esp_lcd_panel_io_handle_t bsp_lcd_get_io_handle(void);
esp_err_t bsp_lcd_set_cb(bool (*trans_done_cb)(void *), void *data);
esp_err_t bsp_lcd_set_backlight(bool en);

#if CONFIG_LCD_LVGL_FULL_REFRESH || CONFIG_LCD_LVGL_DIRECT_MODE
void bsp_lcd_get_frame_buffer(void **buf1, void **buf2);
#endif

#ifdef __cplusplus
}
#endif
