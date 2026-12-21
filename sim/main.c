/**
 * PC simulator entry point — cross-platform SDL2 (Linux + macOS).
 *
 * Architecture:
 *  - Single thread: lv_timer_handler() and SDL event loop run here.
 *  - lv_port_sem_take/give are no-ops (see lv_port_sim.c).
 *  - Real main/view_event/view_event.c dispatches synchronously via
 *    stubs/view_event_sim_adapter.c.
 *  - Mock data layer publishes state events via view_event_publish_state().
 */
#include "lvgl.h"
#include "lv_port_sim.h"
#include "view_data.h"
#include "view_event.h"

/* View init functions — called directly instead of via indicator_view.c */
#include "nav/nav.h"
#include "display/display_view.h"
#include "ha/ha_control_binding.h"
#include "pages/pages.h"
#include "settings/settings_view.h"
#include "wifi/wifi_view.h"

#include "mock/mock_sensors.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void apply_sim_tile_env(void)
{
    const char *sim_tile = getenv("SIM_TILE");
    if (!sim_tile || !*sim_tile) {
        return;
    }

    int tile_count = nav_get_tile_count();
    if (tile_count <= 0) {
        fprintf(stderr,
                "[sim] ignoring SIM_TILE='%s' (no tiles registered)\n",
                sim_tile);
        return;
    }

    char *end = NULL;
    long tile_idx = strtol(sim_tile, &end, 10);
    if (end == sim_tile || *end != '\0' ||
        tile_idx < 0 || tile_idx >= tile_count) {
        fprintf(stderr,
                "[sim] ignoring invalid SIM_TILE='%s' (expected 0..%d)\n",
                sim_tile, tile_count - 1);
        return;
    }

    lv_obj_t *tile = nav_get_tile((int)tile_idx);
    if (!tile) {
        return;
    }
    lv_obj_t *tileview = lv_obj_get_parent(tile);
    lv_obj_update_layout(lv_screen_active());
    lv_tileview_set_tile(tileview, tile, LV_ANIM_OFF);
    printf("[sim] jumped to tile %ld\n", tile_idx);
}

int main(void)
{
    printf("[sim] sensecap-indicator simulator starting\n");

    /* 1. Init LVGL + SDL2 display + input */
    lv_init();
    if (!lv_port_sim_init()) {
        fprintf(stderr, "[sim] failed to initialize SDL2 display\n");
        lv_deinit();
        return 1;
    }

    /* 2. Init view_event before view layer (matches main/main.c boot order) */
    if (!view_event_init()) {
        fprintf(stderr, "[sim] view_event_init failed\n");
        lv_deinit();
        return 1;
    }

    /* 3. Init view layer (hardware-free UI domains) */
    nav_init();
    indicator_display_view_init();
    ha_control_binding_init();
    pages_register_all();
    indicator_wifi_view_init();
    settings_view_init();

    apply_sim_tile_env();

    const char *open_settings = getenv("SIM_OPEN_SETTINGS");
    if (open_settings && *open_settings && strcmp(open_settings, "0") != 0) {
        settings_view_show();
        printf("[sim] opened settings modal\n");
    }

    /* 4. Start mock data injection */
    mock_sensors_start();

    printf("[sim] entering main loop\n");

    /* 5. Main loop — single thread, no FreeRTOS */
    int rc = lv_port_sim_run();

    lv_deinit();
    printf("[sim] exiting (rc=%d)\n", rc);
    return rc;
}
