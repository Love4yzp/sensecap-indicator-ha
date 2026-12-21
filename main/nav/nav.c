#include "nav.h"

#include <stdbool.h>
#include <string.h>

#include "lv_port.h"
#include "sdkconfig.h"

#define NAV_TILE_WIDTH  CONFIG_LCD_EVB_SCREEN_WIDTH
#define NAV_TILE_HEIGHT CONFIG_LCD_EVB_SCREEN_HEIGHT
#define NAV_PAGE_ID_MAX 64

static lv_obj_t *s_tileview = NULL;
static lv_obj_t *s_tiles[NAV_TILE_MAX];
static char      s_page_ids[NAV_TILE_MAX][NAV_PAGE_ID_MAX];
static int       s_tile_count = 0;

static void nav_style_base_obj(lv_obj_t *obj) {
	lv_obj_set_style_bg_color(obj, lv_color_hex(0x101418), LV_PART_MAIN);
	lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, LV_PART_MAIN);
	lv_obj_set_style_border_width(obj, 0, LV_PART_MAIN);
	lv_obj_set_style_radius(obj, 0, LV_PART_MAIN);
	lv_obj_set_style_pad_all(obj, 0, LV_PART_MAIN);
}

static void nav_style_static_obj(lv_obj_t *obj) {
	lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
	nav_style_base_obj(obj);
}

static bool nav_page_desc_valid(const nav_page_desc_t *page) {
	if (!page || !page->id || page->id[0] == '\0' || !page->create) {
		return false;
	}
	return strlen(page->id) < NAV_PAGE_ID_MAX;
}

int nav_init(void) {
	lv_port_sem_take();

	memset(s_tiles, 0, sizeof(s_tiles));
	memset(s_page_ids, 0, sizeof(s_page_ids));
	s_tile_count = 0;

	lv_display_t *display = lv_display_get_default();
	lv_theme_t *theme = lv_theme_default_init(display,
											  lv_palette_main(LV_PALETTE_BLUE),
											  lv_palette_main(LV_PALETTE_RED),
											  true,
											  LV_FONT_DEFAULT);
	lv_display_set_theme(display, theme);

	lv_obj_t *screen = lv_screen_active();
	nav_style_static_obj(screen);

	s_tileview = lv_tileview_create(lv_screen_active());
	if (!s_tileview) {
		lv_port_sem_give();
		return -1;
	}
	lv_obj_set_size(s_tileview, NAV_TILE_WIDTH, NAV_TILE_HEIGHT);
	lv_obj_set_pos(s_tileview, 0, 0);
	lv_obj_set_scrollbar_mode(s_tileview, LV_SCROLLBAR_MODE_OFF);
	lv_obj_remove_flag(s_tileview, LV_OBJ_FLAG_SCROLL_ELASTIC |
								  LV_OBJ_FLAG_SCROLL_MOMENTUM |
								  LV_OBJ_FLAG_SCROLL_CHAIN);
	nav_style_base_obj(s_tileview);

	lv_port_sem_give();

	return 0;
}

int nav_find_tile(const char *id) {
	if (!id || id[0] == '\0') {
		return -1;
	}

	for (int i = 0; i < s_tile_count; i++) {
		if (strcmp(s_page_ids[i], id) == 0) {
			return i;
		}
	}

	return -1;
}

int nav_add_page(const nav_page_desc_t *page) {
	if (!s_tileview || !nav_page_desc_valid(page)) {
		return -1;
	}
	if (s_tile_count < 0 || s_tile_count >= NAV_TILE_MAX) {
		return -1;
	}
	if (nav_find_tile(page->id) >= 0) {
		return -1;
	}

	size_t id_len = strlen(page->id);

	lv_port_sem_take();

	int idx = s_tile_count;
	lv_obj_t *tile = lv_tileview_add_tile(s_tileview, idx, 0,
										  LV_DIR_LEFT | LV_DIR_RIGHT);
	if (!tile) {
		lv_port_sem_give();
		return -1;
	}

	lv_obj_set_size(tile, NAV_TILE_WIDTH, NAV_TILE_HEIGHT);
	nav_style_static_obj(tile);

	s_tiles[idx] = tile;
	memcpy(s_page_ids[idx], page->id, id_len + 1);
	s_tile_count = idx + 1;

	page->create(tile);

	lv_port_sem_give();

	if (page->subscribe) {
		page->subscribe();
	}

	return idx;
}

int nav_register_pages(const nav_page_desc_t *pages, size_t count) {
	if (!s_tileview || !pages) {
		return -1;
	}
	if (s_tile_count < 0 || s_tile_count > NAV_TILE_MAX ||
		count > (size_t)(NAV_TILE_MAX - s_tile_count)) {
		return -1;
	}

	for (size_t i = 0; i < count; i++) {
		if (!nav_page_desc_valid(&pages[i])) {
			return -1;
		}
		if (nav_find_tile(pages[i].id) >= 0) {
			return -1;
		}
		for (size_t j = 0; j < i; j++) {
			if (strcmp(pages[j].id, pages[i].id) == 0) {
				return -1;
			}
		}
	}

	int added = 0;
	for (size_t i = 0; i < count; i++) {
		if (nav_add_page(&pages[i]) < 0) {
			return -1;
		}
		added++;
	}

	return added;
}

int nav_get_tile_count(void) {
	return s_tile_count;
}

lv_obj_t *nav_get_tile(int tile_idx) {
	if (tile_idx < 0 || tile_idx >= s_tile_count) {
		return NULL;
	}

	return s_tiles[tile_idx];
}

lv_obj_t *nav_get_tile_by_id(const char *id) {
	int idx = nav_find_tile(id);
	if (idx < 0) {
		return NULL;
	}

	return s_tiles[idx];
}

void nav_go_tile(int tile_idx) {
	if (!s_tileview || tile_idx < 0 || tile_idx >= s_tile_count) {
		return;
	}

	lv_tileview_set_tile_by_index(s_tileview, tile_idx, 0, LV_ANIM_ON);
}

void nav_go_tile_id(const char *id) {
	int idx = nav_find_tile(id);
	if (idx < 0) {
		return;
	}

	nav_go_tile(idx);
}
