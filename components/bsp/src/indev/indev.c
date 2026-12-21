/*
 * SPDX-FileCopyrightText: 2015-2022 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <stdbool.h>
#include <stdint.h>
#include "esp_log.h"
#include "bsp_board.h"
#include "indev.h"
#include "indev_tp.h"
#include "esp_err.h"

#define EXPANDER_IO_TP_RESET 7

static indev_type_t g_major_dev = BSP_INDEV_NONE;

esp_err_t indev_init_default(void)
{
    esp_err_t ret = indev_tp_init();
    if (ESP_OK == ret) {
        g_major_dev = BSP_INDEV_TP;
    }
    return ret;
}

void indev_reset(void)
{
    const board_res_desc_t *brd = bsp_board_get_description();
    brd->io_expander_ops->set_direction(EXPANDER_IO_TP_RESET, 1);
    brd->io_expander_ops->set_level(EXPANDER_IO_TP_RESET, 0);
    vTaskDelay(pdMS_TO_TICKS(20));
    brd->io_expander_ops->set_level(EXPANDER_IO_TP_RESET, 1);
}

esp_err_t indev_get_major_value(indev_data_t *data)
{
    if (g_major_dev != BSP_INDEV_TP) {
        return ESP_ERR_INVALID_STATE;
    }

    static uint32_t err_cnt = 0;
    uint16_t x = 0;
    uint16_t y = 0;
    uint8_t tp_num = 0;
    uint8_t btn_val = 0;

    if (ESP_OK == indev_tp_read(&tp_num, &x, &y, &btn_val)) {
        data->x = x;
        data->y = y;
        data->btn_val = btn_val;
        data->pressed = (tp_num > 0);
        err_cnt = 0;
    } else if (++err_cnt > 100) {
        err_cnt = 0;
        ESP_LOGE("indev", "indev_tp_read err, reset...");
        indev_reset();
    }

    return ESP_OK;
}
