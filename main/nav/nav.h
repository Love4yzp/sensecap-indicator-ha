#ifndef NAV_H
#define NAV_H

#include <stddef.h>

#include "lvgl.h"

#define NAV_TILE_MAX 12

/* Default template indices preserved for backward compatibility */
#define NAV_TILE_HA_DATA  0   /* sensor data view */
#define NAV_TILE_HA_CTRL  1   /* switch control view */
#define NAV_TILE_HA_MIX   2   /* mixed sensors+switches view */

typedef struct {
    const char *id;                 /* unique slug, e.g. "ha_data", "ha_ctrl", "ha_mix" */
    void (*create)(lv_obj_t *tile); /* builds page UI into tile (called under LVGL lock) */
    void (*subscribe)(void);        /* optional: registers view_event subs (called OUTSIDE lock) */
} nav_page_desc_t;

int       nav_init(void);                                                 /* creates dark theme + empty s_tileview, resets s_tile_count = 0 */
int       nav_add_page(const nav_page_desc_t *page);                      /* appends tile at s_tile_count; returns tile_idx or -1 */
int       nav_register_pages(const nav_page_desc_t *pages, size_t count); /* registers table in order; returns count added or -1 */
int       nav_get_tile_count(void);                                       /* runtime tile count */
lv_obj_t *nav_get_tile(int tile_idx);                                     /* bounds-checked against s_tile_count */
lv_obj_t *nav_get_tile_by_id(const char *id);                             /* lookup by slug, or NULL */
int       nav_find_tile(const char *id);                                  /* tile_idx by slug, or -1 */
void      nav_go_tile(int tile_idx);                                      /* animated navigation (bounds-checked vs s_tile_count) */
void      nav_go_tile_id(const char *id);                                 /* navigate by slug */

#endif /* NAV_H */
