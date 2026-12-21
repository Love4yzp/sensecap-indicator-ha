#!/usr/bin/env python3
"""Regression checks for RGB LCD, esp_lvgl_port, and SenseCAP Indicator BSP trim."""

from __future__ import annotations

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parent.parent
BSP_LCD = ROOT / "components/bsp/src/peripherals/bsp_lcd.c"
BSP_BOARD = ROOT / "components/bsp/src/boards/sensecap_indicator_board.c"
LCD_PANEL_CFG = ROOT / "components/bsp/src/boards/lcd_panel_config.c"
LV_PORT = ROOT / "main/lv_port.c"
SDKCONFIG_DEFAULTS = ROOT / "sdkconfig.defaults"


class LcdRgbConfigTests(unittest.TestCase):
    def test_rgb_panel_does_not_force_refresh_on_demand(self) -> None:
        text = BSP_LCD.read_text()

        self.assertNotIn(
            ".flags.refresh_on_demand = 1",
            text,
            "esp_lvgl_port owns RGB refresh now; forcing refresh_on_demand "
            "without its own refresh task can leave the screen stale.",
        )

    def test_bsp_does_not_own_rgb_refresh_loop(self) -> None:
        text = BSP_LCD.read_text()

        self.assertNotIn("esp_lcd_rgb_panel_refresh(", text)
        self.assertNotIn("xTaskCreate(lcd_task", text)
        self.assertNotIn("esp_lcd_rgb_panel_register_event_callbacks", text)

    def test_lvgl_task_stack_is_large_enough_for_lvgl9_rgb(self) -> None:
        text = LV_PORT.read_text()
        match = re.search(r"#define\s+LV_PORT_TASK_STACK_SIZE\s+\((\d+)\)", text)

        self.assertIsNotNone(match)
        assert match is not None
        self.assertGreaterEqual(int(match.group(1)), 8192)

    def test_avoid_tear_uses_full_refresh_not_direct_mode(self) -> None:
        text = SDKCONFIG_DEFAULTS.read_text()

        self.assertIn("CONFIG_LCD_LVGL_FULL_REFRESH=y", text)
        self.assertNotIn("CONFIG_LCD_LVGL_DIRECT_MODE=y", text)

    def test_lvgl_refresh_period_is_fast_enough_for_swipe_motion(self) -> None:
        text = SDKCONFIG_DEFAULTS.read_text()

        self.assertIn("CONFIG_LV_DEF_REFR_PERIOD=10", text)

    def test_rgb_panel_uses_bounce_buffer_for_psram_scanout(self) -> None:
        text = BSP_LCD.read_text()

        self.assertIn(".bounce_buffer_size_px = brd->LCD_WIDTH * 10", text)

    def test_lvgl_port_uses_bounce_buffer_completion_callback(self) -> None:
        text = LV_PORT.read_text()

        self.assertIn(".bb_mode = true", text)

    def test_backlight_sleep_keeps_ledc_pwm_restartable(self) -> None:
        text = (ROOT / "main/display/display_model.c").read_text()
        start = text.index("static void _lcd_bl_off")
        end = text.index("static void _sleep_mode_timer_callback")
        body = text[start:end]

        self.assertNotIn("ledc_stop(", body)
        self.assertIn("ledc_set_duty(LEDC_MODE, LEDC_CHANNEL, 0)", body)
        self.assertIn("ledc_update_duty(LEDC_MODE, LEDC_CHANNEL)", body)
        self.assertIn("_display_st_set(false)", body)

    def test_sensecap_board_preserves_hardware_pins_and_st7701s_tail(self) -> None:
        board = BSP_BOARD.read_text()
        for expected in (
            "GPIO_NUM_38",
            ".GPIO_LCD_BL      = GPIO_NUM_45",
            ".GPIO_I2C_SCL = GPIO_NUM_40",
            ".GPIO_I2C_SDA = GPIO_NUM_39",
            ".IO_EXPANDER_I2C_ADDR = 0x20",
            "tca9535_init",
            "lcd_panel_st7701s_init();",
        ):
            self.assertIn(expected, board)

        panel = LCD_PANEL_CFG.read_text()
        self.assertIn("ST7701S_CMD(0x3A, 0, 0x60)", panel)
        self.assertIn("ST7701S_CMD0(0x11, 120)", panel)
        self.assertIn("ST7701S_CMD0(0x29, 120)", panel)

    def test_unused_vendor_subsystems_stay_pruned(self) -> None:
        pruned_paths = (
            "components/lora",
            "components/i2c_devices/icm42670",
            "components/i2c_devices/sensor",
            "components/bsp/src/codec",
            "components/bsp/src/calibration",
            "components/bsp/src/storage",
            "components/bsp/src/boards/esp32_s3_lcd_ev_board.c",
            "components/bsp/src/indev/xpt2046.c",
            "components/bsp/src/indev/indev_hid.c",
            "components/iot_button/button_adc.c",
            "components/bus/8080_lcd_esp32s3.c",
            "components/bus/spi_bus.c",
        )
        for rel in pruned_paths:
            with self.subTest(path=rel):
                self.assertFalse((ROOT / rel).exists(), f"Dead vendor path returned: {rel}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
