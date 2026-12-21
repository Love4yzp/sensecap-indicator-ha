#include <stddef.h>
#include <stdint.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "bsp_board.h"
#include "lcd_panel_config.h"

#define EXPANDER_IO_LCD_CS    4
#define EXPANDER_IO_LCD_RESET 5

#define Delay(t) vTaskDelay(pdMS_TO_TICKS(t))
#define udelay(_t) ets_delay_us(_t)

struct interface_io {
    int rst;
    int cs;
    int clk;
    int sdo;
};

static struct interface_io s_io = {
    .rst = EXPANDER_IO_LCD_RESET,
    .cs  = EXPANDER_IO_LCD_CS,
    .clk = -1,
    .sdo = -1,
};
static const io_expander_ops_t *io_ops = NULL;

static esp_err_t selective_gpio_set_level(int gpio_num, uint32_t level)
{
    if (gpio_num > 16) {
        return gpio_set_level((gpio_num_t)gpio_num, level);
    }
    esp_err_t ret = io_ops->set_level((uint8_t)gpio_num, level != 0);
    udelay(10);
    return ret;
}

#define CS(n)  selective_gpio_set_level(s_io.cs, (n))
#define SCK(n) selective_gpio_set_level(s_io.clk, (n))
#define SDO(n) selective_gpio_set_level(s_io.sdo, (n))

static void init_gpios(struct interface_io *io)
{
    const board_res_desc_t *brd = bsp_board_get_description();
    io_ops = brd->io_expander_ops;
    io_ops->set_level((uint8_t)io->cs, 1);
    io_ops->set_level((uint8_t)io->rst, 1);
    io_ops->set_direction((uint8_t)io->rst, 1);
    io_ops->set_direction((uint8_t)io->cs, 1);

    io->clk = brd->GPIO_SPI_SCLK;
    io->sdo = brd->GPIO_SPI_MOSI;

    gpio_config_t io_conf = {
        .intr_type = GPIO_INTR_DISABLE,
        .mode = GPIO_MODE_OUTPUT,
        .pin_bit_mask = (1ULL << io->clk) | (1ULL << io->sdo),
        .pull_down_en = 0,
        .pull_up_en = 0,
    };
    gpio_config(&io_conf);
    ESP_LOGD("lcd", "rst: %d, cs: %d, clk: %d, sdo: %d", io->rst, io->cs, io->clk, io->sdo);

    CS(1);
    SCK(1);
    SDO(1);
}

static void spi_send_9bit(uint16_t word)
{
    for (uint8_t bit = 0; bit < 9; bit++) {
        SDO((word & 0x0100U) ? 1 : 0);
        word <<= 1;
        SCK(1);
        udelay(10);
        SCK(0);
        udelay(10);
    }
}

static void spi_write_cmd(uint16_t cmd)
{
    CS(0);
    udelay(10);
    SCK(0);
    udelay(10);

    spi_send_9bit(((cmd >> 8) & 0x00FFU) | 0x2000U);

    SCK(1);
    udelay(10);
    SCK(0);

    CS(1);
    udelay(10);
    CS(0);
    udelay(10);

    spi_send_9bit(cmd & 0x00FFU);
    CS(1);
    udelay(10);
}

static void spi_write_data(uint8_t data)
{
    CS(0);
    udelay(10);
    SCK(0);
    udelay(10);

    spi_send_9bit((uint16_t)data | 0x0100U);

    SCK(1);
    udelay(10);
    SCK(0);
    udelay(10);

    CS(1);
    udelay(10);
}

typedef struct {
    uint8_t cmd;
    uint8_t len;
    uint8_t delay_ms;
    const uint8_t *data;
} st7701s_cmd_t;

#define ST7701S_CMD(c, delay, ...) \
    { .cmd = (c), .len = sizeof((const uint8_t[]){__VA_ARGS__}), .delay_ms = (delay), .data = (const uint8_t[]){__VA_ARGS__} }
#define ST7701S_CMD0(c, delay) \
    { .cmd = (c), .len = 0, .delay_ms = (delay), .data = NULL }

static const st7701s_cmd_t s_st7701s_init_cmds[] = {
    ST7701S_CMD(0xFF, 0, 0x77, 0x01, 0x00, 0x00, 0x10),
    ST7701S_CMD(0xC0, 0, 0x3B, 0x00),
    ST7701S_CMD(0xC1, 0, 0x0D, 0x02),
    ST7701S_CMD(0xC2, 0, 0x31, 0x05),
    ST7701S_CMD(0xC7, 0, 0x04),
    ST7701S_CMD(0xCD, 0, 0x08),
    ST7701S_CMD(0xB0, 0, 0x00, 0x11, 0x18, 0x0E, 0x11, 0x06, 0x07, 0x08, 0x07, 0x22, 0x04, 0x12, 0x0F, 0xAA, 0x31, 0x18),
    ST7701S_CMD(0xB1, 0, 0x00, 0x11, 0x19, 0x0E, 0x12, 0x07, 0x08, 0x08, 0x08, 0x22, 0x04, 0x11, 0x11, 0xA9, 0x32, 0x18),
    ST7701S_CMD(0xFF, 0, 0x77, 0x01, 0x00, 0x00, 0x11),
    ST7701S_CMD(0xB0, 0, 0x60),
    ST7701S_CMD(0xB1, 0, 0x32),
    ST7701S_CMD(0xB2, 0, 0x07),
    ST7701S_CMD(0xB3, 0, 0x80),
    ST7701S_CMD(0xB5, 0, 0x49),
    ST7701S_CMD(0xB7, 0, 0x85),
    ST7701S_CMD(0xB8, 0, 0x21),
    ST7701S_CMD(0xC1, 0, 0x78),
    ST7701S_CMD(0xC2, 20, 0x78),
    ST7701S_CMD(0xE0, 0, 0x00, 0x1B, 0x02),
    ST7701S_CMD(0xE1, 0, 0x08, 0xA0, 0x00, 0x00, 0x07, 0xA0, 0x00, 0x00, 0x00, 0x44, 0x44),
    ST7701S_CMD(0xE2, 0, 0x11, 0x11, 0x44, 0x44, 0xED, 0xA0, 0x00, 0x00, 0xEC, 0xA0, 0x00, 0x00),
    ST7701S_CMD(0xE3, 0, 0x00, 0x00, 0x11, 0x11),
    ST7701S_CMD(0xE4, 0, 0x44, 0x44),
    ST7701S_CMD(0xE5, 0, 0x0A, 0xE9, 0xD8, 0xA0, 0x0C, 0xEB, 0xD8, 0xA0, 0x0E, 0xED, 0xD8, 0xA0, 0x10, 0xEF, 0xD8, 0xA0),
    ST7701S_CMD(0xE6, 0, 0x00, 0x00, 0x11, 0x11),
    ST7701S_CMD(0xE7, 0, 0x44, 0x44),
    ST7701S_CMD(0xE8, 0, 0x09, 0xE8, 0xD8, 0xA0, 0x0B, 0xEA, 0xD8, 0xA0, 0x0D, 0xEC, 0xD8, 0xA0, 0x0F, 0xEE, 0xD8, 0xA0),
    ST7701S_CMD(0xEB, 0, 0x02, 0x00, 0xE4, 0xE4, 0x88, 0x00, 0x40),
    ST7701S_CMD(0xEC, 0, 0x3C, 0x00),
    ST7701S_CMD(0xED, 0, 0xAB, 0x89, 0x76, 0x54, 0x02, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x20, 0x45, 0x67, 0x98, 0xBA),
    ST7701S_CMD(0x36, 0, 0x10),
    ST7701S_CMD(0xFF, 0, 0x77, 0x01, 0x00, 0x00, 0x13),
    ST7701S_CMD(0xE5, 0, 0xE4),
    ST7701S_CMD(0xFF, 0, 0x77, 0x01, 0x00, 0x00, 0x00),
    ST7701S_CMD(0x3A, 0, 0x60), // RGB666
    ST7701S_CMD0(0x21, 0),      // Display Inversion On
    ST7701S_CMD0(0x11, 120),    // Sleep Out
    ST7701S_CMD0(0x29, 120),    // Display On
};

void lcd_panel_st7701s_init(void)
{
    init_gpios(&s_io);

    for (size_t i = 0; i < sizeof(s_st7701s_init_cmds) / sizeof(s_st7701s_init_cmds[0]); i++) {
        const st7701s_cmd_t *entry = &s_st7701s_init_cmds[i];
        spi_write_cmd(entry->cmd);
        for (uint8_t j = 0; j < entry->len; j++) {
            spi_write_data(entry->data[j]);
        }
        if (entry->delay_ms > 0) {
            Delay(entry->delay_ms);
        }
    }

    CS(1);
    SCK(1);
    SDO(1);
}
