# PROJECT KNOWLEDGE BASE

Scope: SenseCAP Indicator Home Assistant firmware, with emphasis on the ESP32S3 screen-side code.

## Stack

- ESP-IDF v5.5.6 (fixed implementation baseline)
- ESP32-S3 owns display, touch, Wi-Fi, Entity Core, Native API, MQTT, Home Assistant control logic, command console, display settings, and UART ingress from RP2040.
- RP2040 owns onboard/Grove sensor acquisition.
- LVGL 9 is managed by ESP Component Manager. Business tile pages live under `main/pages/` (LVGL 9 Flex/Grid + `page_style.h`), system modals live in domain slices under `main/`, reusable image/font assets live under `main/assets/`, and `sim/` runs the same UI code in a desktop SDL2 simulator.

## Starter Project Guidance

The SenseCAP Indicator starter project is a reference for Agent-Driven workflow, not a source of driver code for this firmware.

Use these starter ideas:

- Agent-readable project knowledge files.
- Explicit module boundaries.
- Small verification scripts.
- A path toward no-hardware checks.

Do not import starter BSP/display/touch/RP2040 driver code into this project unless a later scoped test proves a specific replacement is necessary. This repository's working firmware behavior is the source of truth.

## Boot Sequence

Start at `main/main.c`:

1. `bsp_board_init()`
2. `lv_port_init()`
3. `view_event_init()`
4. `indicator_view_init()`
5. `indicator_model_init()`

View initialization creates the dynamic `nav` tileview, display and HA config modals, `ha_control_binding`, business pages via `pages_register_all()`, the tile-0 Wi-Fi status icon, and the per-tile Settings gear button. `sim/main.c` runs the same hardware-free view sequence. Model initialization starts storage, button, display, RP2040, sensor, command, Entity Core, Home Assistant, and Native API logic. The shared MQTT lifecycle controller starts before Wi-Fi so early GOT_IP events cannot strand pending MQTT starts.

## Where To Look

| Task | Start Here |
| --- | --- |
| Customizing pages, entities, palette, icons, or fonts | `docs/customize-template.md` |
| Boot order | `main/main.c` |
| Runtime module wiring | `main/indicator_model.c`, `main/indicator_view.c` |
| Shared event ids and payloads | `main/view_data_types.h` |
| Cross-domain event delivery | `main/view_event/view_event.h` |
| Dynamic navigation (`nav_page_desc_t`, `nav_register_pages`) | `main/nav/nav.h`, `main/nav/nav.c` |
| Customizable business pages & style tokens | `main/pages/pages.c`, `main/pages/page_style.h`, `main/pages/page_*.c` |
| Page scaffold generator | `scripts/new_page.sh` |
| LVGL image/font assets | `main/assets/` |
| LVGL port and locking | `main/lv_port.h`, `main/lv_port.c` |
| Desktop SDL2 simulator | `sim/main.c`, `sim/lv_conf.h`, `./dev sim`, `./dev sim-shot` |
| Wi-Fi model/view | `main/wifi/` |
| Settings modal & per-tile gear chrome | `main/settings/` |
| MQTT controller | `main/mqtt/mqtt.c`, `main/mqtt/mqtt.h` |
| Home Assistant model/view | `main/ha/` |
| HA UI control binding engine | `main/ha/ha_control_binding.h`, `main/ha/ha_control_binding.c` |
| HA entity identity and authoritative state | `main/ha/entity_registry.*`, `main/ha/entity_core.*` |
| Native API, mDNS, Noise, and configuration | `main/ha/native_api*`, `main/ha/native_config.*`, `main/ha/README.md` |
| Display settings | `main/display/` |
| RP2040 UART ingress | `main/rp2040/rp2040.c`, `main/rp2040/rp2040.h` |
| Built-in sensor cache/parser (UI-free) | `main/sensor/` |
| Local development checks | `scripts/dev_check.py`, `scripts/architecture_scan.py`, `scripts/test_pages_layout_and_fonts.py` |

## Architecture Rules

- Preserve current product behavior unless a task explicitly says otherwise.
- ESP32S3 receives sensor data from RP2040. Do not add direct Grove drivers on ESP32S3.
- Current runtime domains live in vertical slices such as `main/ha/`, `main/wifi/`, `main/sensor/`, `main/display/`, `main/rp2040/`, `main/mqtt/`, `main/storage/`, `main/cmd/`, and `main/btn/`; do not reintroduce legacy compatibility layers.
- View/screen files (`*_view.c`, `*_screen.c`, `main/pages/*.[ch]`, `main/ha/ha_control_binding.[ch]`) may call LVGL APIs. Model files (`main/sensor/sensor_model.c`, `entity_core.c`, transport adapters, etc.) remain UI-free and must not gain LVGL object ownership.
- Maintain the Frozen Base vs Customizable Template boundary (`docs/customize-template.md`): `main/nav/` never includes `pages/` or `ha/`; `main/pages/` never includes hardware/transport internals (`mqtt_client.h`, `esp_wifi*.h`, `esp_netif*.h`, `bsp_*.h`, `driver/*.h`, `native_api*.h`, `entity_core.h`).
- Business pages under `main/pages/*.c` use `page_style.h` + LVGL 9 Flex/Grid (`static const int32_t` grid arrays) with zero `lv_obj_set_pos()` calls. Keep enabled Montserrat font sizes in exact 1:1 parity between `sdkconfig.defaults` and `sim/lv_conf.h`.
- Background tasks and event handlers must update LVGL through the documented LVGL lock/deferral pattern for the current code.
- Cross-domain `VIEW_EVENT_*` traffic must use `view_event.h`; queue, timeout,
  retry, coalescing, and transport details belong inside that deep module.
- Entity Registry defines the stable 4 sensor/6 switch/2 number identities; Entity Core owns their RAM state. Accepted local control commands remain applied while MQTT or Home Assistant is offline. Transport-specific identifiers and I/O stay in their adapters.
- MQTT and Native API have independent enable keys and lifecycles and may run together. With no `native-enabled` NVS key, Native defaults to enabled; an explicit stored false disables it. Fresh MQTT enablement still requires a valid stored broker configuration.
- `view_data_wifi_st.has_ip` gates LAN transports and mDNS. `is_network` is only the public-Internet ping result.
- Control values and sensor validity are runtime RAM state, not persisted NVS state. Transport restart or reconnect must not reset Entity Core.
- MQTT topics and Home Assistant payload compatibility are product behavior. Native without a PSK is plaintext and unauthenticated; configuring a PSK makes Noise mandatory. See `main/ha/README.md` before changing this security boundary.
- Keep runtime refactors incremental; this project should remain buildable after each patch.

## Verification

Preferred local checks:

```bash
SIM_SMOKE_REQUIRE=1 python3 scripts/dev_check.py --skip-build
python3 scripts/dev_check.py
```

Simulator preview and headless screenshots:

```bash
./dev sim
./dev sim-shot
```

Targeted checks:

```bash
python3 scripts/architecture_scan.py
python3 scripts/test_pages_layout_and_fonts.py
```

The firmware build path is:

```bash
./dev build
```

`./dev build` deletes `build/` before building by default (pass `--no-clean` for an incremental build). Preserve this clean-by-default behavior unless the user explicitly approves changing it.
