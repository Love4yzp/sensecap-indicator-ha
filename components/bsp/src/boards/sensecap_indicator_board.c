/*
 * SPDX-FileCopyrightText: 2015-2022 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <string.h>
#include "esp_log.h"
#include "esp_check.h"
#include "bsp_board.h"
#include "bsp_i2c.h"
#include "bsp_btn.h"
#include "tca9535.h"
#include "lcd_panel_config.h"
#include "bsp_lcd.h"
#include "../indev/indev.h"

static const char *TAG = "board sensecap";

#define EXPANDER_IO_LCD_CS       4
#define EXPANDER_IO_LCD_RESET    5
#define EXPANDER_IO_TP_RESET     7
#define EXPANDER_IO_RP2040_RESET 8
#define EXPANDER_IO_BMP_PWR      10

#define Delay(t) vTaskDelay(pdMS_TO_TICKS(t))

static const board_button_t g_btns[] = {
    {BOARD_BTN_ID_USER, GPIO_NUM_38, 0},
};

static esp_err_t tca9535_read_input_pins_8(uint8_t *pin_val)
{
    uint16_t pins = 0;
    esp_err_t ret = tca9535_read_input_pins(&pins);
    *pin_val = (uint8_t)pins;
    return ret;
}

static const io_expander_ops_t g_io_expander_ops = {
    .init = tca9535_init,
    .set_direction = tca9535_set_direction,
    .set_level = tca9535_set_level,
    .read_output_pins = NULL,
    .read_input_pins = tca9535_read_input_pins_8,
    .multi_write_start = tca9535_multi_write_start,
    .multi_write_new_level = tca9535_multi_write_new_level,
    .multi_write_end = tca9535_multi_write_end,
};

static const board_res_desc_t g_sensecap_res = {
    .FUNC_LCD_EN = 1,
    .LCD_BUS_WIDTH = 16,

#if CONFIG_LCD_EVB_SCREEN_ROTATION_0
    .LCD_SWAP_XY = 0,
    .LCD_MIRROR_X = 0,
    .LCD_MIRROR_Y = 0,
    .TOUCH_PANEL_SWAP_XY = 0,
    .TOUCH_PANEL_INVERSE_X = 0,
    .TOUCH_PANEL_INVERSE_Y = 0,
#elif CONFIG_LCD_EVB_SCREEN_ROTATION_90
    .LCD_SWAP_XY = 1,
    .LCD_MIRROR_X = 0,
    .LCD_MIRROR_Y = 1,
    .TOUCH_PANEL_SWAP_XY = 1,
    .TOUCH_PANEL_INVERSE_X = 1,
    .TOUCH_PANEL_INVERSE_Y = 0,
#elif CONFIG_LCD_EVB_SCREEN_ROTATION_180
    .LCD_SWAP_XY = 0,
    .LCD_MIRROR_X = 1,
    .LCD_MIRROR_Y = 1,
    .TOUCH_PANEL_SWAP_XY = 0,
    .TOUCH_PANEL_INVERSE_X = 1,
    .TOUCH_PANEL_INVERSE_Y = 1,
#elif CONFIG_LCD_EVB_SCREEN_ROTATION_270
    .LCD_SWAP_XY = 1,
    .LCD_MIRROR_X = 1,
    .LCD_MIRROR_Y = 0,
    .TOUCH_PANEL_SWAP_XY = 1,
    .TOUCH_PANEL_INVERSE_X = 0,
    .TOUCH_PANEL_INVERSE_Y = 1,
#endif
    .LCD_COLOR_INV = false,
    .BSP_INDEV_IS_TP = 1,

    .LCD_IFACE = LCD_IFACE_RGB,
#if CONFIG_SENSECAP_INDICATOR_SCREEN_GX
    .LCD_DISP_IC_STR = "st7701",
#else
    .LCD_DISP_IC_STR = "null",
#endif
    .LCD_FREQ = (CONFIG_LCD_EVB_SCREEN_FREQ * 1000 * 1000),

    .LCD_WIDTH = CONFIG_LCD_EVB_SCREEN_WIDTH,
    .LCD_HEIGHT = CONFIG_LCD_EVB_SCREEN_HEIGHT,
    .LCD_COLOR_SPACE = ESP_LCD_COLOR_SPACE_RGB,

    .GPIO_LCD_DISP_EN = GPIO_NUM_NC,
    .GPIO_LCD_VSYNC   = GPIO_NUM_17,
    .GPIO_LCD_HSYNC   = GPIO_NUM_16,
    .GPIO_LCD_DE      = GPIO_NUM_18,
    .GPIO_LCD_PCLK    = GPIO_NUM_21,
    .GPIO_LCD_BL      = GPIO_NUM_45,
    .GPIO_LCD_BL_ON   = 1,

    .GPIO_LCD_DATA0   = GPIO_NUM_15, // B0
    .GPIO_LCD_DATA1   = GPIO_NUM_14, // B1
    .GPIO_LCD_DATA2   = GPIO_NUM_13, // B2
    .GPIO_LCD_DATA3   = GPIO_NUM_12, // B3
    .GPIO_LCD_DATA4   = GPIO_NUM_11, // B4
    .GPIO_LCD_DATA5   = GPIO_NUM_10, // G0
    .GPIO_LCD_DATA6   = GPIO_NUM_9,  // G1
    .GPIO_LCD_DATA7   = GPIO_NUM_8,  // G2
    .GPIO_LCD_DATA8   = GPIO_NUM_7,  // G3
    .GPIO_LCD_DATA9   = GPIO_NUM_6,  // G4
    .GPIO_LCD_DATA10  = GPIO_NUM_5,  // G5
    .GPIO_LCD_DATA11  = GPIO_NUM_4,  // R0
    .GPIO_LCD_DATA12  = GPIO_NUM_3,  // R1
    .GPIO_LCD_DATA13  = GPIO_NUM_2,  // R2
    .GPIO_LCD_DATA14  = GPIO_NUM_1,  // R3
    .GPIO_LCD_DATA15  = GPIO_NUM_0,  // R4

    .HSYNC_BACK_PORCH  = 50,
    .HSYNC_FRONT_PORCH = 10,
    .HSYNC_PULSE_WIDTH = 8,
    .VSYNC_BACK_PORCH  = 20,
    .VSYNC_FRONT_PORCH = 10,
    .VSYNC_PULSE_WIDTH = 8,
    .PCLK_ACTIVE_NEG   = 0,

    .BSP_BUTTON_EN  = 1,
    .BUTTON_TAB     = g_btns,
    .BUTTON_TAB_LEN = sizeof(g_btns) / sizeof(g_btns[0]),

    .FUNC_I2C_EN  = 1,
    .GPIO_I2C_SCL = GPIO_NUM_40,
    .GPIO_I2C_SDA = GPIO_NUM_39,

    .GPIO_SPI_MOSI = GPIO_NUM_48,
    .GPIO_SPI_SCLK = GPIO_NUM_41,

    .FUNC_IO_EXPANDER_EN  = true,
    .IO_EXPANDER_I2C_ADDR = 0x20,
    .io_expander_ops      = &g_io_expander_ops,
};

static uint8_t g_io_expander_addr = 0;

esp_err_t bsp_board_sensecap_indicator_detect(void)
{
    esp_err_t ret = bsp_i2c_probe_addr(g_sensecap_res.IO_EXPANDER_I2C_ADDR);
    if (ESP_OK == ret) {
        g_io_expander_addr = g_sensecap_res.IO_EXPANDER_I2C_ADDR;
    } else {
        g_io_expander_addr = 0x39;
        ret = bsp_i2c_probe_addr(g_io_expander_addr);
    }
    ESP_RETURN_ON_FALSE(ESP_OK == ret, ESP_FAIL, TAG, "Can't detect io expander @0x%x", g_io_expander_addr);
    return ESP_OK;
}

esp_err_t bsp_board_sensecap_indicator_init(void)
{
    if (g_sensecap_res.FUNC_IO_EXPANDER_EN) {
        g_io_expander_ops.init(g_io_expander_addr);
        g_io_expander_ops.set_level(EXPANDER_IO_TP_RESET, 0);
        g_io_expander_ops.set_direction(EXPANDER_IO_TP_RESET, 1);
        Delay(5);
        g_io_expander_ops.set_level(EXPANDER_IO_TP_RESET, 1);
    }
    g_io_expander_ops.set_direction(EXPANDER_IO_RP2040_RESET, 1);
    g_io_expander_ops.set_level(EXPANDER_IO_RP2040_RESET, 1);

    g_io_expander_ops.set_direction(EXPANDER_IO_BMP_PWR, 1);
    g_io_expander_ops.set_level(EXPANDER_IO_BMP_PWR, 1);

    bsp_btn_init_default();
    indev_init_default();
    ESP_ERROR_CHECK(bsp_lcd_init());

#if CONFIG_SENSECAP_INDICATOR_SCREEN_GX
    lcd_panel_st7701s_init();
#elif CONFIG_SENSECAP_INDICATOR_SCREEN_DX
    if (g_sensecap_res.FUNC_IO_EXPANDER_EN) {
        g_io_expander_ops.set_level(EXPANDER_IO_LCD_CS, 1);
        g_io_expander_ops.set_level(EXPANDER_IO_LCD_RESET, 1);
        g_io_expander_ops.set_direction(EXPANDER_IO_LCD_CS, 1);
        g_io_expander_ops.set_direction(EXPANDER_IO_LCD_RESET, 1);
    }
#endif
    return ESP_OK;
}

esp_err_t bsp_board_sensecap_indicator_power_ctrl(power_module_t module, bool on)
{
    (void)module;
    (void)on;
    return ESP_OK;
}

const board_res_desc_t *bsp_board_sensecap_indicator_get_res_desc(void)
{
    return &g_sensecap_res;
}
