#pragma once

#include <stdbool.h>

/* Initialize SDL2 window (480x480) and LVGL display + input devices. */
bool lv_port_sim_init(void);

/* Run interactive loop (blocks until SDL_QUIT) or capture SIM_SCREENSHOT and
 * return 0 on success / non-zero on error. */
int lv_port_sim_run(void);
