# sim-preview — Cross-platform headless screenshot of the PC simulator

Invoke this skill to render the current 480×480 LVGL 9.6.0 UI on Linux or macOS
without a physical display, window focus, or external image conversion tools.

The simulator supports headless rendering under `SDL_VIDEODRIVER=dummy` and
writes 480×480 PNG files directly when `SIM_SCREENSHOT=<path.png>` is set
(compositing `lv_screen_active()` with `lv_layer_top()` by default so top-layer
modals like Settings render cleanly).

## Quick Capture (all 4 screens)

From the repository root:

```bash
./dev sim-shot
```

This builds `sim/` (automatically reusing `managed_components/lvgl__lvgl` if
present, or fetching LVGL `v9.6.0` otherwise) and writes 4 PNGs under
`sim/build/screenshots/`:

- `tile0.png` — Tile 0 (`Home Assistant Data` sensor grid)
- `tile1.png` — Tile 1 (`HA Control` switches, arc, slider)
- `tile2.png` — Tile 2 (`Home Assistant` mixed sensors + controls)
- `settings.png` — Settings modal (`IP: 192.168.1.42`, WiFi, Display, Broker)

Pass `-o <dir>` to write screenshots to another directory, or `--lvgl-dir <path>`
to point at an existing local LVGL 9.6.0 checkout.

## Manual Build & Single-Screen Capture

1. **Configure and build** (incremental; auto-uses `managed_components/lvgl__lvgl` when present):
   ```bash
   cmake -S sim -B sim/build && cmake --build sim/build --parallel
   ```
   To specify a custom local LVGL path (offline builds):
   ```bash
   cmake -S sim -B sim/build -DLVGL_DIR=/path/to/lvgl && cmake --build sim/build --parallel
   ```

2. **Render a single screen headlessly** (exits automatically after saving PNG):
   ```bash
   SDL_VIDEODRIVER=dummy SIM_TILE=0 SIM_SCREENSHOT=/tmp/sim_tile0.png ./sim/build/sensecap_sim
   SDL_VIDEODRIVER=dummy SIM_TILE=1 SIM_SCREENSHOT=/tmp/sim_tile1.png ./sim/build/sensecap_sim
   SDL_VIDEODRIVER=dummy SIM_TILE=2 SIM_SCREENSHOT=/tmp/sim_tile2.png ./sim/build/sensecap_sim
   SDL_VIDEODRIVER=dummy SIM_OPEN_SETTINGS=1 SIM_SCREENSHOT=/tmp/sim_settings.png ./sim/build/sensecap_sim
   ```

3. **View**: inspect the resulting `.png` file directly with the file/image viewer (`Read`).

## Interactive Simulator

```bash
./dev sim
```

## Environment Variables

- `SDL_VIDEODRIVER=dummy`: headless SDL2 backend (no X11/Wayland/Aqua window required).
- `SIM_TILE=0|1|2`: jump immediately (`LV_ANIM_OFF`) to the specified nav tile before rendering.
- `SIM_OPEN_SETTINGS=1`: open the Settings modal on `lv_layer_top()`.
- `SIM_SCREENSHOT=<path>`: write screenshot and exit (`.png` by default; `.bmp` still supported).
- `SIM_SCREENSHOT_LAYER=composite|active|top`: select composited (default), active screen only, or top layer only.
