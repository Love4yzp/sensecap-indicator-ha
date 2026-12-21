# Customizing the SenseCAP Indicator HA Template

Use this guide when turning this repository into a custom 480×480 Home Assistant
control panel on SenseCAP Indicator (ESP32-S3 + RP2040). The same LVGL 9 page
code compiles for both ESP32-S3 hardware and the desktop SDL2 simulator.

---

## Frozen Base vs Customizable Template Zone

Keep infrastructure untouched unless a task explicitly targets drivers,
transports, or event semantics. Put product UI, entities, and branding in the
template zone.

| Zone | Paths | Ownership |
| --- | --- | --- |
| **Frozen Base** — display & navigation | `main/lv_port.[ch]`, `components/bsp/`, `main/nav/nav.[ch]`, `main/lvgl_health/` | Display/touch BSP, LVGL lock, dynamic `lv_tileview` host (`NAV_TILE_MAX = 12`) |
| **Frozen Base** — events & state | `main/view_event/`, `main/view_data_types.h`, `main/ha/entity_core.[ch]`, `main/ha/ha_switch_sync.[ch]`, `main/ha/ha_control_binding.[ch]` | Cross-domain event delivery, authoritative RAM entity state, reusable UI↔Core binding engine |
| **Frozen Base** — transports & hardware | `main/ha/native_api*`, `main/ha/native_config.[ch]`, `main/ha/ha_mqtt.c`, `main/ha/ha_sensor.c`, `main/ha/ha_switch.c`, `main/ha/ha_config.c`, `main/ha/ha_tls.c`, `main/rp2040/`, `main/sensor/sensor_model.[ch]`, `main/mqtt/`, `main/storage/`, `main/cmd/`, `main/btn/` | ESPHome Native API, Noise PSK, mDNS, MQTT, RP2040 UART/COBS ingress, NVS, serial console |
| **Frozen Base** — system chrome & modals | `main/wifi/`, `main/display/`, `main/settings/` | Wi-Fi status icon (attached to tile 0), Settings gear (attached to every registered tile), and `lv_layer_top()` modals |
| **Customizable Template Zone** — business pages | `main/pages/pages.[ch]`, `main/pages/page_style.[ch]`, `main/pages/page_*.[ch]` | Swipeable page table, shared palette/typography tokens, and per-tile Flex/Grid screens |
| **Customizable Template Zone** — entities & topics | `main/ha/entity_registry.c`, `main/home_assistant_config.h` | Entity display names, units, numeric ranges, and MQTT topics/JSON keys |
| **Customizable Template Zone** — branding & fonts | `main/assets/`, `sdkconfig.defaults`, `sim/lv_conf.h` | LVGL 9 RGB565A8 icons/logos, custom subset fonts, and enabled Montserrat font sizes |

CI enforces the boundary in `scripts/architecture_scan.py` (`page-boundary-import`):

- `main/nav/nav.[ch]` never includes `pages/` or `ha/` headers.
- `main/pages/*` never includes hardware or transport internals (`mqtt_client.h`,
  `esp_wifi*.h`, `esp_netif*.h`, `bsp_*.h`, `driver/*.h`, `native_api*.h`,
  `entity_core.h`).
- `scripts/test_pages_layout_and_fonts.py` enforces zero `lv_obj_set_pos()` calls
  in `main/pages/*.c` and 1:1 Montserrat font parity between `sdkconfig.defaults`
  and `sim/lv_conf.h`.

---

## Recipe 1: Add, Remove, or Reorder a Business Page

### 1. Scaffold a tile page

```bash
./scripts/new_page.sh weather
```

This creates `main/pages/page_weather.h` and `main/pages/page_weather.c` using
`page_style.h` and LVGL 9 Flex/Grid. Both `main/CMakeLists.txt` and
`sim/CMakeLists.txt` glob `main/pages/*.c`, so no build file changes are needed.

### 2. Register, reorder, or remove tiles in one file

Edit `k_default_pages[]` in `main/pages/pages.c`:

```c
static const nav_page_desc_t k_default_pages[] = {
    { .id = "ha_data", .create = page_sensor_data_create, .subscribe = page_sensor_data_subscribe },
    { .id = "ha_ctrl", .create = page_ha_ctrl_create,     .subscribe = NULL },
    { .id = "ha_mix",  .create = page_ha_mix_create,      .subscribe = page_ha_mix_subscribe },
    { .id = "weather", .create = page_weather_create,     .subscribe = page_weather_subscribe },
};
```

- **Reorder**: move rows in `k_default_pages[]`.
- **Remove**: delete a row (and its `page_*.[ch]` if unused). `settings_view.c`
  loops `0..nav_get_tile_count()-1`, `wifi_view.c` attaches its status icon to
  `nav_get_tile(0)`, and `ha_control_binding.c` tolerates unbound control slots
  cleanly.
- **No edits required** in `nav.h`, `indicator_view.c`, `sim/main.c`, or CMake.

### 3. Build Flex/Grid cards with `page_style.h`

`nav_add_page()` invokes `page->create(tile)` while holding the LVGL lock, then
releases the lock and invokes `page->subscribe()` (if non-NULL).

Use the shared helpers in `main/pages/page_style.h`:

- `page_create_shell(tile, "Title")` — builds the 85 px transparent header and
  returns the padded `content` container (`22 px` horizontal padding, `8 px`
  grid gap, `48 px` bottom margin).
- `page_create_card(parent, checkable)` — creates a styled dark card (`lv_button`
  when `checkable` is true, `lv_obj` otherwise).
- `page_create_label(parent, text, font, lv_color_hex(UI_COLOR_...))` — creates a
  styled label using `UI_FONT_TITLE`, `UI_FONT_VALUE`, `UI_FONT_UNIT`, or
  `UI_FONT_LABEL`.
- `page_create_sensor_card(parent, &icon, name, unit, accent, &out_val_lbl)` —
  builds a complete sensor tile card with icon, value+unit row, and muted title.

Keep LVGL 9 grid descriptor arrays `static const int32_t` (LVGL stores the
pointer, never copy stack arrays). Reference the three built-in golden samples:

| Sample | Pattern |
| --- | --- |
| `main/pages/page_sensor_data.c` | Symmetric 2×2 Grid + nested Flex sensor cards (`VIEW_EVENT_SENSOR_DATA`) |
| `main/pages/page_ha_ctrl.c` | Asymmetric 2×3 Grid with `col_span = 2` slider, arc, and touch-swipe flag isolation |
| `main/pages/page_ha_mix.c` | Mixed 2×3 Grid with `row_span = 2` toggle + live sensor cards |

### 4. Bind HA controls and subscribe to events

Inside `page_<name>_create(lv_obj_t *tile)`, bind widgets to control slots `0..7`
via `main/ha/ha_control_binding.h`:

```c
#include "ha_control_binding.h"

ha_control_binding_bind_toggle(slot, btn, icon, &ui_img_ic_switch1_on_png,
                               &ui_img_ic_switch1_off_png);
ha_control_binding_bind_arc(slot, arc, val_label, "%d °C");
ha_control_binding_bind_slider(slot, slider);
/* Escape hatch for custom widgets: ha_control_binding_bind_custom(...) */
```

The binding engine handles 200 ms debounce on arcs/sliders, 2 s Core-result
rollback, echo suppression (`suppress_post`), and `LV_EVENT_DELETE` cleanup.
Each slot (`0..7`) can be bound at most once across active pages.

Inside `page_<name>_subscribe(void)`, subscribe to cross-domain events via
`view_event_subscribe(...)`, wrap LVGL updates inside the handler with
`lv_port_sem_take()` / `lv_port_sem_give()`, and clear cached widget pointers in
an `LV_EVENT_DELETE` callback.

### 5. Preview and verify without hardware

```bash
./dev sim                                                     # interactive 480x480 SDL2 window
./dev sim --tile 1                                            # launch directly on tile 1
./dev sim-shot                                                # headless PNGs -> sim/build/screenshots/
SIM_SMOKE_REQUIRE=1 python3 scripts/dev_check.py --skip-build # full host + architecture + sim smoke suite
./dev build                                                   # ESP32-S3 clean build
```

---

## Recipe 2: Customize Entities and Home Assistant Mapping

Default entities live in `main/ha/entity_registry.c` and draw labels/topics from
`main/home_assistant_config.h`:

| Entity indices | Kind | Default UI/MQTT slots |
| --- | --- | --- |
| `0..3` | 4 local RP2040 sensors | `temp`, `humidity`, `tvoc`, `co2` |
| `4..11` | 6 switches + 2 numbers (control slots `0..7`) | `switch1`–`switch4`, `number1` (`switch5`), `switch6`–`switch7`, `number2` (`switch8`) |

### Safe changes

- **Rename UI/HA display labels**: edit `CONFIG_SENSOR1..4_UI_NAME` and
  `CONFIG_SWITCH1..8_UI_NAME` in `main/home_assistant_config.h`. Both
  `entity_registry.c` and `ha_control_binding_slot_name()` read these macros.
- **Adjust numeric units or ranges**: update `unit`, `min_value`, `max_value`,
  and `step` for `ENTITY_INDEX_NUMBER_1` / `ENTITY_INDEX_NUMBER_2` in
  `main/ha/entity_registry.c`, and keep the matching `lv_arc_set_range()` or
  `lv_slider_set_range()` in `main/pages/page_ha_ctrl.c` synchronized.

### Native API `native_key` stability

Each descriptor's `native_key` (`0x10000001u`–`0x1000000cu`) and `object_id`
identify that entity in Home Assistant's ESPHome integration:

- Keep `native_key` and `object_id` stable on deployed devices; changing them
  creates orphaned or duplicate entities in Home Assistant.
- Every entry must have a unique non-zero `native_key`, unique `object_id`, and
  unique `name` (`entity_registry_validate()` rejects collisions).

### MQTT topics and external sensors

- `CONFIG_TOPIC_SENSOR_DATA`, `CONFIG_TOPIC_SWITCH_SET`,
  `CONFIG_TOPIC_SWITCH_STATE`, and `CONFIG_SWITCH*_VALUE_KEY` in
  `main/home_assistant_config.h` control the MQTT wire contract. Changing them
  requires matching updates in `examples/homeassistant/mqtt-entities.yaml` and
  `scripts/test_ha_switch_protocol.py`.
- Tile 2 (`main/pages/page_ha_mix.c`) displays live local RP2040 Temp/Humidity
  via `VIEW_EVENT_SENSOR_DATA` so it works out of the box in Native mode and the
  simulator. `VIEW_EVENT_HA_SENSOR` remains intact as an optional MQTT hook for
  custom pages displaying remote HA sensors.

Verify entity and protocol changes with:

```bash
python3 scripts/test_entity_core.py
python3 scripts/test_ha_switch_protocol.py
python3 scripts/test_native_api_protocol.py
```

---

## Recipe 3: Theme Colors, Logos/Icons, and Fonts

### Re-skin colors and spacing

Edit the `#define UI_COLOR_*`, `UI_CARD_RADIUS`, and spacing tokens in
`main/pages/page_style.h` and the five shared static `lv_style_t` styles
(`g_style_card`, `g_style_card_checked`, `g_style_title`, `g_style_muted`,
`g_style_indicator_accent`) in `main/pages/page_style.c`.

Color macros are raw hex integers (`0xRRGGBB`); wrap them with
`lv_color_hex(UI_COLOR_...)` when passing `lv_color_t` to LVGL APIs.

### Add or replace logos and icons (`main/assets/`)

1. Convert PNG art to an LVGL 9 C array in `LV_COLOR_FORMAT_RGB565A8`
   (3 bytes/pixel: RGB565 plane + A8 alpha plane, `.header.magic = LV_IMAGE_HEADER_MAGIC`,
   `.header.stride = W * 2`) using LVGL's `LVGLImage.py` or online LVGL 9 image
   converter.
2. Save as `main/assets/ui_img_<name>.c` (auto-globbed by firmware and simulator
   CMake builds) and declare `LV_IMAGE_DECLARE(ui_img_<name>);` in your page.
3. Delete unused `main/assets/ui_img_*.c` files to reclaim flash.

### Keep built-in Montserrat fonts lean (1:1 parity)

Only the six actively used Montserrat sizes are enabled: `14` (default), `18`,
`20`, `24`, `26`, and `28`.

To add or remove a Montserrat size, update **both** files together:

- `sdkconfig.defaults`: `CONFIG_LV_FONT_MONTSERRAT_<N>=y` (or
  `CONFIG_LV_FONT_DEFAULT_MONTSERRAT_<N>=y` for the default size)
- `sim/lv_conf.h`: `#define LV_FONT_MONTSERRAT_<N> 1`

Run `python3 scripts/test_pages_layout_and_fonts.py` to verify 1:1 parity and
confirm zero unused Montserrat sizes are left enabled.

### Add custom or CJK subset fonts without bloating flash

Never embed full TTF/CJK glyph sets into flash. Generate a minimal subset with
`lv_font_conv` containing only ASCII plus the exact non-ASCII glyphs your UI
renders:

```bash
npx lv_font_conv \
  --bpp 4 --size 20 --format lvgl --no-compress \
  --font NotoSansSC-Medium.ttf \
  -r 0x20-0x7F \
  --symbols "温度湿度开关灯光空调客厅卧室设置" \
  -o main/assets/ui_font_cjk20.c
```

Then:

1. Declare `LV_FONT_DECLARE(ui_font_cjk20);` in `main/pages/page_style.h`.
2. Point `UI_FONT_TITLE` or `UI_FONT_LABEL` at `&ui_font_cjk20`.
3. Remove unused custom font files in `main/assets/` and verify flash footprint
   with `./dev build`.
