#!/usr/bin/env python3
"""Regression checks for fullscreen LVGL UI geometry."""

from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "main"
NAV = MAIN / "nav/nav.c"
NAV_HEADER = MAIN / "nav/nav.h"
WIFI_VIEW = MAIN / "wifi/wifi_view.c"
SETTINGS_VIEW = MAIN / "settings/settings_view.c"


class UiGeometryTests(unittest.TestCase):
    def test_no_fullscreen_container_uses_stale_800px_height(self) -> None:
        offenders: list[str] = []
        for path in MAIN.rglob("*.c"):
            text = path.read_text()
            if "480, 800" in text or "#define NAV_TILE_HEIGHT 800" in text:
                offenders.append(str(path.relative_to(ROOT)))

        self.assertEqual([], offenders)

    def test_nav_uses_configured_screen_geometry_and_dark_theme(self) -> None:
        text = NAV.read_text()

        self.assertIn("#define NAV_TILE_WIDTH  CONFIG_LCD_EVB_SCREEN_WIDTH", text)
        self.assertIn("#define NAV_TILE_HEIGHT CONFIG_LCD_EVB_SCREEN_HEIGHT", text)
        self.assertIn("lv_theme_default_init", text)
        self.assertIn("lv_display_set_theme", text)

    def test_tileview_remains_scrollable_for_touch_swipes(self) -> None:
        text = NAV.read_text()

        self.assertIn("nav_style_base_obj(s_tileview)", text)
        self.assertNotIn("nav_style_static_obj(s_tileview)", text)

    def test_tileview_disables_elastic_offset_without_blocking_edge_swipes(self) -> None:
        text = NAV.read_text()

        self.assertIn("LV_OBJ_FLAG_SCROLL_ELASTIC", text)
        self.assertIn("LV_OBJ_FLAG_SCROLL_MOMENTUM", text)
        self.assertIn("LV_OBJ_FLAG_SCROLL_CHAIN", text)
        self.assertIn("LV_DIR_LEFT | LV_DIR_RIGHT", text)
        self.assertNotIn("nav_tile_scroll_dir", text)

    def test_settings_is_gear_modal_not_fourth_tile(self) -> None:
        nav_header = NAV_HEADER.read_text()
        settings_text = SETTINGS_VIEW.read_text()

        self.assertNotIn("NAV_TILE_COUNT", nav_header)
        self.assertIn("#define NAV_TILE_MAX", nav_header)
        self.assertIn("nav_add_page(", nav_header)
        self.assertIn("nav_register_pages(", nav_header)
        self.assertIn("nav_get_tile_count(", nav_header)
        self.assertNotIn("NAV_TILE_SETTINGS", nav_header)
        self.assertNotIn("NAV_TILE_COUNT", settings_text)
        self.assertIn("nav_get_tile_count()", settings_text)
        self.assertIn("LV_SYMBOL_SETTINGS", settings_text)
        self.assertIn("lv_obj_set_align(button, LV_ALIGN_TOP_LEFT)", settings_text)
        self.assertIn("lv_obj_add_flag(s_settings_modal, LV_OBJ_FLAG_CLICKABLE)", settings_text)
        self.assertIn("LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE", settings_text)
        self.assertIn("SCREEN_DISPLAY_MODAL", settings_text)
        self.assertIn("SCREEN_BROKER_MODAL", settings_text)

    def test_wifi_status_icon_uses_first_registered_tile(self) -> None:
        text = WIFI_VIEW.read_text()

        self.assertIn("nav_get_tile(0)", text)
        self.assertNotIn("nav_get_tile(NAV_TILE_HA_DATA)", text)

    def test_settings_modal_preserves_subscreen_back_stack_and_shows_ip(self) -> None:
        settings_text = SETTINGS_VIEW.read_text()

        self.assertNotIn('#include "esp_netif.h"', settings_text)
        self.assertNotIn("esp_netif_get_handle_from_ifkey", settings_text)
        self.assertIn("VIEW_EVENT_WIFI_ST", settings_text)
        self.assertIn("view_event_subscribe", settings_text)
        self.assertIn("static lv_obj_t *s_settings_ip_label = NULL;", settings_text)
        self.assertIn("settings_refresh_ip_label();", settings_text)
        self.assertIn('"IP: not connected"', settings_text)

        post_screen_start = settings_text.index("static bool settings_post_screen")
        post_screen_end = settings_text.index("static void settings_open_wifi")
        post_screen_body = settings_text[post_screen_start:post_screen_end]
        self.assertNotIn("settings_hide_modal();", post_screen_body)
        self.assertIn("view_event_post_command", post_screen_body)
        self.assertNotIn("esp_event_post_to", post_screen_body)

    def test_temperature_unit_uses_product_degree_symbol(self) -> None:
        offenders: list[str] = []
        for path in MAIN.rglob("*.c"):
            text = path.read_text()
            if "deg C" in text:
                offenders.append(str(path.relative_to(ROOT)))

        self.assertEqual([], offenders)

    def test_wifi_back_button_uses_touch_friendly_modal_pattern(self) -> None:
        text = WIFI_VIEW.read_text()

        self.assertIn("lv_obj_move_foreground(s_wifi_modal)", text)
        self.assertIn("lv_obj_add_flag(s_wifi_modal, LV_OBJ_FLAG_CLICKABLE)", text)
        self.assertIn("LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE", text)
        self.assertIn("lv_obj_set_size(back, 100, 50)", text)
        self.assertIn("lv_obj_set_pos(back, 10, 17)", text)
        self.assertIn("lv_obj_set_style_bg_opa(back, LV_OPA_TRANSP", text)
        self.assertIn("LV_STATE_PRESSED", text)
        self.assertIn('lv_label_set_text(back_label, LV_SYMBOL_LEFT " Back")', text)

    def test_wifi_back_during_scan_uses_generation_safe_state(self) -> None:
        text = WIFI_VIEW.read_text()

        self.assertIn('#include "wifi_scan_ui_state.h"', text)
        self.assertNotIn("s_discard_next_list", text)
        self.assertNotIn("s_wifi_scan_pending", text)
        self.assertIn("wifi_scan_ui_begin", text)
        self.assertIn("wifi_scan_ui_complete", text)

        hide_start = text.index("static void _hide_wifi_modal")
        hide_end = text.index("static void _on_wifi_modal_back")
        hide_body = text[hide_start:hide_end]
        self.assertIn("wifi_scan_ui_hide", hide_body)

        list_case = text[text.index("case VIEW_EVENT_WIFI_LIST:"):]
        self.assertIn("WIFI_SCAN_UI_COMPLETION_STALE", list_case)
        self.assertIn("p_list->scan_generation", list_case)


if __name__ == "__main__":
    unittest.main(verbosity=2)
