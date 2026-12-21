// Copyright 2015-2022 Espressif Systems (Shanghai) PTE LTD
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

#include "bsp_board.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "indicator_enabler.h"
#include "lv_port.h"
#include "view_event.h"

#define SENSECAP \
	"\n\
   _____                      _________    ____         \n\
  / ___/___  ____  ________  / ____/   |  / __ \\       \n\
  \\__ \\/ _ \\/ __ \\/ ___/ _ \\/ /   / /| | / /_/ /   \n\
 ___/ /  __/ / / (__  )  __/ /___/ ___ |/ ____/         \n\
/____/\\___/_/ /_/____/\\___/\\____/_/  |_/_/           \n\
--------------------------------------------------------\n\
 Version: %s %s %s\n\
--------------------------------------------------------\n\
"

extern void indicator_view_init(void);
extern void indicator_model_init(void);

void app_main(void) {
	ESP_LOGI("TAG", "system start");
	ESP_LOGI("", SENSECAP, esp_app_get_description()->version, __DATE__, __TIME__);

	ESP_ERROR_CHECK(bsp_board_init());
	lv_port_init();
	ESP_ERROR_CHECK(view_event_init() ? ESP_OK : ESP_FAIL);

	indicator_view_init();
	indicator_model_init();

	while (1) {
		vTaskDelay(pdMS_TO_TICKS(10000));
	}
}
