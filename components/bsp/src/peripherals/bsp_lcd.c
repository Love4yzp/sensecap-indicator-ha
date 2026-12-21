/*
 * SPDX-FileCopyrightText: 2015-2022 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#include <string.h>
#include <stdlib.h>
#include "bsp_lcd.h"
#include "bsp_board.h"
#include "esp_compiler.h"
#include "esp_log.h"
#include "esp_check.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_rgb.h"
#include "sdkconfig.h"

static const char *TAG = "bsp_lcd";

static esp_lcd_panel_io_handle_t io_handle = NULL;
static esp_lcd_panel_handle_t panel_handle = NULL;

#if CONFIG_LCD_LVGL_FULL_REFRESH || CONFIG_LCD_LVGL_DIRECT_MODE
static uint8_t *lcd_buf0 = NULL;
static uint8_t *lcd_buf1 = NULL;
#endif

static void *p_user_data = NULL;
static bool (*p_on_trans_done_cb)(void *) = NULL;

static esp_err_t screen_clear(uint16_t color)
{
    const board_res_desc_t *brd = bsp_board_get_description();
    int width = brd->LCD_WIDTH;
    int height = brd->LCD_HEIGHT;
    uint16_t *buffer = malloc(width * sizeof(uint16_t));
    ESP_RETURN_ON_FALSE(NULL != buffer, ESP_FAIL, TAG, "no memory for screen clear");

    for (size_t i = 0; i < (size_t)width; i++) {
        buffer[i] = color;
    }
    for (int y = 0; y < height; y++) {
        esp_lcd_panel_draw_bitmap(panel_handle, 0, y, width, y + 1, buffer);
    }

    free(buffer);
    return ESP_OK;
}

esp_err_t bsp_lcd_init(void)
{
    esp_err_t ret_val = ESP_OK;
    const board_res_desc_t *brd = bsp_board_get_description();
    if (!brd->FUNC_LCD_EN) {
        return ESP_OK;
    }

    esp_lcd_rgb_panel_config_t panel_config = {
        .clk_src = LCD_CLK_SRC_PLL160M,
        .data_width = brd->LCD_BUS_WIDTH,
        .disp_gpio_num = brd->GPIO_LCD_DISP_EN,
        .pclk_gpio_num = brd->GPIO_LCD_PCLK,
        .vsync_gpio_num = brd->GPIO_LCD_VSYNC,
        .hsync_gpio_num = brd->GPIO_LCD_HSYNC,
        .de_gpio_num = brd->GPIO_LCD_DE,
        .data_gpio_nums = {
            brd->GPIO_LCD_DATA0,
            brd->GPIO_LCD_DATA1,
            brd->GPIO_LCD_DATA2,
            brd->GPIO_LCD_DATA3,
            brd->GPIO_LCD_DATA4,
            brd->GPIO_LCD_DATA5,
            brd->GPIO_LCD_DATA6,
            brd->GPIO_LCD_DATA7,
            brd->GPIO_LCD_DATA8,
            brd->GPIO_LCD_DATA9,
            brd->GPIO_LCD_DATA10,
            brd->GPIO_LCD_DATA11,
            brd->GPIO_LCD_DATA12,
            brd->GPIO_LCD_DATA13,
            brd->GPIO_LCD_DATA14,
            brd->GPIO_LCD_DATA15,
        },
        .timings = {
            .pclk_hz = brd->LCD_FREQ,
            .h_res = brd->LCD_WIDTH,
            .v_res = brd->LCD_HEIGHT,
            .hsync_back_porch = brd->HSYNC_BACK_PORCH,
            .hsync_front_porch = brd->HSYNC_FRONT_PORCH,
            .hsync_pulse_width = brd->HSYNC_PULSE_WIDTH,
            .vsync_back_porch = brd->VSYNC_BACK_PORCH,
            .vsync_front_porch = brd->VSYNC_FRONT_PORCH,
            .vsync_pulse_width = brd->VSYNC_PULSE_WIDTH,
            .flags.pclk_active_neg = brd->PCLK_ACTIVE_NEG,
        },
        .bounce_buffer_size_px = brd->LCD_WIDTH * 10,
        .flags.fb_in_psram = 1,
#if CONFIG_LCD_AVOID_TEAR
        .flags.double_fb = 1,
#endif
    };
    ret_val |= esp_lcd_new_rgb_panel(&panel_config, &panel_handle);
    ret_val |= esp_lcd_panel_reset(panel_handle);
    ret_val |= esp_lcd_panel_init(panel_handle);
    esp_lcd_panel_invert_color(panel_handle, brd->LCD_COLOR_INV);
    esp_lcd_panel_set_gap(panel_handle, 0, 0);
    esp_lcd_panel_swap_xy(panel_handle, brd->LCD_SWAP_XY);
    esp_lcd_panel_mirror(panel_handle, brd->LCD_MIRROR_X, brd->LCD_MIRROR_Y);
    esp_lcd_panel_disp_on_off(panel_handle, true);

#if CONFIG_LCD_LVGL_FULL_REFRESH || CONFIG_LCD_LVGL_DIRECT_MODE
    esp_lcd_rgb_panel_get_frame_buffer(panel_handle, 2, (void **)&lcd_buf0, (void **)&lcd_buf1);
#endif

    if (GPIO_NUM_NC != brd->GPIO_LCD_BL) {
        gpio_config_t bk_gpio_config = {
            .mode = GPIO_MODE_OUTPUT,
            .pin_bit_mask = brd->GPIO_LCD_BL > 0 ? 1ULL << brd->GPIO_LCD_BL : 0ULL,
        };
        gpio_config(&bk_gpio_config);
        gpio_set_level(brd->GPIO_LCD_BL, brd->GPIO_LCD_BL_ON);
    }

    screen_clear(0x00ff);
    return ret_val;
}

esp_err_t bsp_lcd_deinit(void)
{
    return esp_lcd_panel_del(panel_handle);
}

esp_err_t bsp_lcd_flush(int x1, int y1, int x2, int y2, const void *p_data)
{
    esp_lcd_panel_draw_bitmap(panel_handle, x1, y1, x2, y2, p_data);
    if (NULL != p_on_trans_done_cb) {
        p_on_trans_done_cb(p_user_data);
    }
    return ESP_OK;
}

esp_lcd_panel_handle_t bsp_lcd_get_panel_handle(void)
{
    return panel_handle;
}

esp_lcd_panel_io_handle_t bsp_lcd_get_io_handle(void)
{
    return io_handle;
}

esp_err_t bsp_lcd_set_cb(bool (*trans_done_cb)(void *), void *data)
{
    if (esp_ptr_executable(trans_done_cb)) {
        p_on_trans_done_cb = trans_done_cb;
        p_user_data = data;
        return ESP_OK;
    }
    ESP_LOGE(TAG, "Invalid function pointer");
    return ESP_ERR_INVALID_ARG;
}

esp_err_t bsp_lcd_set_backlight(bool en)
{
    const board_res_desc_t *brd = bsp_board_get_description();
    if (GPIO_NUM_NC == brd->GPIO_LCD_BL) {
        return ESP_ERR_NOT_SUPPORTED;
    }
    return gpio_set_level(brd->GPIO_LCD_BL, en ? brd->GPIO_LCD_BL_ON : !brd->GPIO_LCD_BL_ON);
}

#if CONFIG_LCD_LVGL_FULL_REFRESH || CONFIG_LCD_LVGL_DIRECT_MODE
void bsp_lcd_get_frame_buffer(void **buf1, void **buf2)
{
    *buf1 = lcd_buf0;
    *buf2 = lcd_buf1;
}
#endif
