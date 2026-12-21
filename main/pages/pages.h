#ifndef PAGES_H
#define PAGES_H

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Register all active business pages with the navigation tileview.
 *
 * Add, remove, or reorder tiles by editing the page table in main/pages/pages.c.
 * Both firmware (indicator_view.c) and simulator (sim/main.c) use this entry point.
 *
 * @return Number of registered pages, or -1 on error.
 */
int pages_register_all(void);

#ifdef __cplusplus
}
#endif

#endif /* PAGES_H */
