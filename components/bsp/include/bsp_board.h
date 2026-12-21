/*
 * SPDX-FileCopyrightText: 2015-2022 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <stdbool.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "esp_err.h"
#include "esp_lcd_types.h"

#ifdef __cplusplus
extern "C" {
#endif

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
#define ets_delay_us(t) esp_rom_delay_us(t)
#define GPIO_PIN_INTR_DISABLE GPIO_INTR_DISABLE
#define ets_printf esp_rom_printf
#endif

typedef enum {
    BOARD_SENSECAP_INDICATOR
} boards_id_t;

typedef enum {
    BOARD_BTN_ID_USER  = 0,
    BOARD_BTN_ID_BOOT  = 1,
    BOARD_BTN_ID_PREV  = 2,
    BOARD_BTN_ID_ENTER = 3,
    BOARD_BTN_ID_NEXT  = 4,
} board_btn_id_t;

typedef struct {
    board_btn_id_t id;
    gpio_num_t io_num;
    bool active_level;
} board_button_t;

typedef struct {
    esp_err_t (*init)(uint8_t i2c_addr);
    esp_err_t (*set_direction)(uint8_t pin, bool is_output);
    esp_err_t (*set_level)(uint8_t pin, bool level);
    esp_err_t (*read_output_pins)(uint8_t *pin_val);
    esp_err_t (*read_input_pins)(uint8_t *pin_val);
    esp_err_t (*multi_write_start)(void);
    esp_err_t (*multi_write_new_level)(int pin, bool new_level);
    esp_err_t (*multi_write_end)(void);
} io_expander_ops_t;

typedef enum {
    LCD_IFACE_RGB,
} lcd_iface_type_t;

typedef struct {
    bool FUNC_LCD_EN;
    int LCD_BUS_WIDTH;
    lcd_iface_type_t LCD_IFACE;
    const char *LCD_DISP_IC_STR;
    int LCD_WIDTH;
    int LCD_HEIGHT;
    int LCD_FREQ;

    bool LCD_SWAP_XY;
    bool LCD_MIRROR_X;
    bool LCD_MIRROR_Y;
    bool LCD_COLOR_INV;
    esp_lcd_color_space_t LCD_COLOR_SPACE;

    int GPIO_LCD_BL;
    int GPIO_LCD_BL_ON;
    int GPIO_LCD_DISP_EN;
    int GPIO_LCD_VSYNC;
    int GPIO_LCD_HSYNC;
    int GPIO_LCD_DE;
    int GPIO_LCD_PCLK;
    int GPIO_LCD_DATA0;
    int GPIO_LCD_DATA1;
    int GPIO_LCD_DATA2;
    int GPIO_LCD_DATA3;
    int GPIO_LCD_DATA4;
    int GPIO_LCD_DATA5;
    int GPIO_LCD_DATA6;
    int GPIO_LCD_DATA7;
    int GPIO_LCD_DATA8;
    int GPIO_LCD_DATA9;
    int GPIO_LCD_DATA10;
    int GPIO_LCD_DATA11;
    int GPIO_LCD_DATA12;
    int GPIO_LCD_DATA13;
    int GPIO_LCD_DATA14;
    int GPIO_LCD_DATA15;
    int HSYNC_BACK_PORCH;
    int HSYNC_FRONT_PORCH;
    int HSYNC_PULSE_WIDTH;
    int VSYNC_BACK_PORCH;
    int VSYNC_FRONT_PORCH;
    int VSYNC_PULSE_WIDTH;
    int PCLK_ACTIVE_NEG;

    bool BSP_INDEV_IS_TP;
    bool TOUCH_PANEL_SWAP_XY;
    bool TOUCH_PANEL_INVERSE_X;
    bool TOUCH_PANEL_INVERSE_Y;

    bool BSP_BUTTON_EN;
    const board_button_t *BUTTON_TAB;
    uint8_t BUTTON_TAB_LEN;

    bool FUNC_IO_EXPANDER_EN;
    uint8_t IO_EXPANDER_I2C_ADDR;

    bool FUNC_I2C_EN;
    int GPIO_I2C_SCL;
    int GPIO_I2C_SDA;

    int GPIO_SPI_MOSI;
    int GPIO_SPI_SCLK;

    const io_expander_ops_t *io_expander_ops;
} board_res_desc_t;

typedef enum {
    POWER_MODULE_LCD = 1,
    POWER_MODULE_ALL = 0xff,
} power_module_t;

typedef struct {
    boards_id_t id;
    const char *name;
    esp_err_t (*board_detect)(void);
    esp_err_t (*board_init)(void);
    esp_err_t (*board_power_ctrl)(power_module_t module, bool on);
    const board_res_desc_t *(*board_get_res_desc)(void);
} boards_info_t;

esp_err_t bsp_board_init(void);
const boards_info_t *bsp_board_get_info(void);
const board_res_desc_t *bsp_board_get_description(void);
esp_err_t bsp_board_power_ctrl(power_module_t module, bool on);

#ifdef __cplusplus
}
#endif
