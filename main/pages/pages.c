#include "pages.h"

#include "lv_port.h"
#include "nav.h"
#include "page_ha_ctrl.h"
#include "page_ha_mix.h"
#include "page_sensor_data.h"
#include "page_style.h"

#include <stddef.h>

/*
 * Default business page table — controls swipe order in both firmware and the
 * desktop simulator. To add a page, create main/pages/page_<name>.[ch] and
 * append an entry here.
 */
static const nav_page_desc_t k_default_pages[] = {
    {
        .id = "ha_data",
        .create = page_sensor_data_create,
        .subscribe = page_sensor_data_subscribe,
    },
    {
        .id = "ha_ctrl",
        .create = page_ha_ctrl_create,
        .subscribe = NULL,
    },
    {
        .id = "ha_mix",
        .create = page_ha_mix_create,
        .subscribe = page_ha_mix_subscribe,
    },
};

int pages_register_all(void)
{
    lv_port_sem_take();
    page_style_init();
    lv_port_sem_give();

    return nav_register_pages(
        k_default_pages,
        sizeof(k_default_pages) / sizeof(k_default_pages[0]));
}
