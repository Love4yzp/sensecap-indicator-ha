# AGENTS.md — SenseCAP Indicator HA

Agent 开发指南。修改代码前先读完本文件；需要增删业务页面、改 HA 实体、换主题配色/图标或加子集字体时，先读 [`docs/customize-template.md`](../docs/customize-template.md)。

---

## 项目概述

ESP32-S3 + RP2040 固件，LVGL 9.6.0~1（ESP Component Manager 管理），ESP-IDF v5.5.6，FreeRTOS。
显示屏：480×480 RGB565，触摸输入。Home Assistant 可通过 ESPHome Native API 或既有 MQTT 集成，两条传输可独立启停并共存。同一套业务页面与控件绑定代码在桌面 SDL2 模拟器（`./dev sim` / `./dev sim-shot`）与 ESP32-S3 硬件上直接复用。

---

## 文件布局

```
main/
  pages/        可定制业务页面区：页面注册表、共享样式 token、各 tile 页面（Flex/Grid）
  ha/           HA 域：Entity Registry/Core、MQTT、Native API、通用控件绑定引擎
  wifi/         WiFi 域：扫描、连接、状态显示（modal + tile 0 状态图标）
  sensor/       Sensor 域：纯模型层（SHT41/SGP40/SCD41 解析与缓存，无 LVGL 依赖）
  display/      Display 域：亮度、睡眠模式与设置 modal
  settings/     Settings 域：全局设置 modal 与每页左上角齿轮按钮
  rp2040/       RP2040 UART/COBS 通信
  btn/          按钮 GPIO
  mqtt/         MQTT 总线（共享实例）
  storage/      NVS 读写
  cmd/          UART 控制台命令
  nav/          动态 lv_tileview 导航宿主（主屏滑动）
  lvgl_health/  LVGL 任务心跳与卡死诊断
  assets/       图像和字体资源（LVGL 9 格式）
  util/         公共工具函数

  main.c              入口（bsp → lv_port → view_event_init() → view → model）
  indicator_model.c   全局模型初始化（Core/HA/Native 先于 Wi-Fi/MQTT）
  indicator_view.c    全局视图初始化（nav → modals → ha_control_binding → pages → wifi → settings）
  indicator_enabler.h 功能开关（#include 各域头文件）
  lv_port.c           ⚠️ BSP 硬件边界，见禁区说明
  view_data_types.h   事件 ID + payload 数据结构体（权威定义）
  view_event/         跨域事件 deep module；公开 seam 为 view_event.h
  home_assistant_config.h  HA 实体显示名与 MQTT topic/key 配置
  idf_component.yml   ESP Component Manager 依赖声明
```

关键目录的典型文件：
```
main/pages/     pages.[ch], page_style.[ch], page_sensor_data.[ch], page_ha_ctrl.[ch], page_ha_mix.[ch]
main/ha/        entity_registry.*, entity_core.*, ha_control_binding.[ch], ha_switch_sync.[ch],
                ha_mqtt.c, ha_sensor.c, ha_switch.c, ha_config.c, ha_tls.c,
                native_api*.c, native_config.c
main/wifi/      wifi.h, wifi_model.c, wifi_view.c, wifi_list_screen.c, wifi_connect_screen.c
main/sensor/    sensor.h, sensor_model.h, sensor_model.c
main/display/   display.h, display_model.c, display_view.h, display_view.c
main/settings/  settings.h, settings_view.h, settings_view.c
main/nav/       nav.h, nav.c
main/assets/    ui_img_*.c, ui_font_font0.c（图像/字体资源）
```
共同规律：仅 `*_view.c`、`*_screen.c`、`main/pages/*.[ch]`、`main/ha/ha_control_binding.[ch]`、`main/nav/nav.[ch]` 和 `main/lv_port.[ch]` 允许调用 LVGL；model 与传输适配器保持无 UI。

---

## 导航系统

主屏使用动态表驱动的 `lv_tileview`（最多 `NAV_TILE_MAX = 12` 个 tile），由 `main/nav/nav.h` 托管：

```c
// main/nav/nav.h
#define NAV_TILE_MAX 12

typedef struct {
    const char *id;                 /* 唯一标识，例如 "ha_data", "ha_ctrl", "ha_mix" */
    void (*create)(lv_obj_t *tile); /* 持 LVGL 锁调用：在 tile 内构建控件 */
    void (*subscribe)(void);        /* 可选，锁外调用：注册 view_event 订阅 */
} nav_page_desc_t;

int       nav_register_pages(const nav_page_desc_t *pages, size_t count);
int       nav_get_tile_count(void);
lv_obj_t *nav_get_tile(int tile_idx);
int       nav_find_tile(const char *id);
void      nav_go_tile(int tile_idx);
void      nav_go_tile_id(const char *id);
```

- 默认 3 个业务页在 `main/pages/pages.c` 的 `k_default_pages[]` 中按顺序注册（`ha_data` / `ha_ctrl` / `ha_mix`），固件和模拟器共用同一入口 `pages_register_all()`。
- 弹窗/设置使用 `lv_layer_top()` 作为父容器（悬浮在 tileview 之上）；Settings 齿轮自动挂到 `0..nav_get_tile_count()-1`，Wi-Fi 图标挂到 `nav_get_tile(0)`。

---

## 新建页面

详细配方（含实体绑定、配色、图标和 CJK 子集字体）见 [`docs/customize-template.md`](../docs/customize-template.md)。

### 类型 A：全屏 Tile 业务页（两步）

**Step 1** — 生成 Flex/Grid 骨架：
```bash
./scripts/new_page.sh my_page
```
自动生成 `main/pages/page_my_page.h` 与 `main/pages/page_my_page.c`（引入 `page_style.h`，使用 `page_create_shell` / `page_create_card` / `page_create_label` 与 `static const int32_t` Grid 描述数组，不使用绝对坐标）。

**Step 2** — 在 `main/pages/pages.c` 的 `k_default_pages[]` 追加一行：
```c
#include "page_my_page.h"
// ...
{ .id = "my_page", .create = page_my_page_create, .subscribe = page_my_page_subscribe },
```
`main/CMakeLists.txt` 与 `sim/CMakeLists.txt` 自动收集 `main/pages/*.c`，无需修改 `nav.h`、`indicator_view.c` 或 `sim/main.c`。

### 类型 B：系统 Modal 弹窗（设置/对话框）

使用 `./scripts/new_page.sh <name> modal` 生成 `main/<name>/<name>_view.[ch]`，挂在 `lv_layer_top()`，并按脚本提示加入 `main/CMakeLists.txt` 和 `main/indicator_view.c`。参考实现：`main/wifi/wifi_view.c`、`main/display/display_view.c`、`main/ha/ha_config.c`、`main/settings/settings_view.c`。

---

## 域间通信规则

**唯一合法的 `VIEW_EVENT_*` 跨域通信 seam**：`view_event.h`。

```c
// 发送可合并状态
struct view_data_sensor_data data = { .sensor_type = SHT41_SENSOR_TEMP, .value = 25.3f };
view_event_delivery_t result =
    view_event_publish_state(VIEW_EVENT_SENSOR_DATA, &data, sizeof(data));

// 接收事件（在 page_*_subscribe / view_init / model_init 中注册）
view_event_subscribe(VIEW_EVENT_SENSOR_DATA, my_handler, NULL);
```

所有事件 ID 和 payload 数据结构以 `main/view_data_types.h` 为权威位置。
调用方不得 include 私有 adapter，也不得自行选择 FreeRTOS queue、ESP
event loop 或 timeout。启动顺序在 LVGL 初始化后调用 `view_event_init()`。

---

## HA Entity Core 与双传输

- `entity_registry.c` 固定 4 个本机 sensor、6 个 switch、2 个 number 的身份；`entity_core.c` 是唯一权威状态源。状态仅在 RAM，控制冷启动为 0，sensor 在首个有效样本前为 missing。
- 本地命令通过 Core 校验并提交后即生效；MQTT 或 HA 离线只停止对应同步，不回滚已接受的本地值。view-event 投递失败或 Core 结果超时仍属于本地 UI 同步失败。
- `main/ha/ha_control_binding.[ch]` 拥有全部 HA UI 协议与同步状态（`switch_slot_t`、`ha_control_update_fn`、`suppress_post`、200 ms 去抖、2 s 超时回滚、`LV_EVENT_DELETE` 清理、未绑定槽位容忍与 `ha_switch_sync`）。业务页面只通过 `ha_control_binding_bind_*()` 绑定控件；Core、Registry、MQTT/Native adapter 保持无 LVGL 对象；Native socket I/O 留在 `native_api` server task。
- MQTT 与 Native 使用独立 NVS enable key，可单独启停或同时运行；切换一路不得重启另一路或清空 Core。Fresh/缺少 `native-enabled` key 时 Native 默认启用，显式 false 仍关闭；Fresh MQTT 只在存在有效 Broker 配置时默认启用。
- Native/MQTT/mDNS 使用 `view_data_wifi_st.has_ip` 判断 LAN 可用；`is_network` 仅是公网 ping 结果，不得作为本地服务启动条件。
- Native 无 PSK 时是明文且无认证，配置 PSK 后仅接受 Noise，禁止静默降级。详细协议、命令和安全边界见 `main/ha/README.md`。

---

## LVGL 布局、字体与资源规则

| 规则 | 说明 |
|------|------|
| 访问 LVGL 必须持锁 | `lv_port_sem_take()` / `lv_port_sem_give()`（`nav_add_page` 已持锁调用 `create`，锁外调用 `subscribe`） |
| 业务页面布局 | `main/pages/*.c` 使用 `page_style.h` + LVGL 9 Flex/Grid（`static const int32_t` 网格数组），禁止 `lv_obj_set_pos()` |
| 页面边界 | `main/nav/` 禁止 include `pages/` 或 `ha/`；`main/pages/` 禁止 include 硬件/传输内部头 |
| 字体一致性 | 启用的 Montserrat 字号（当前 `14, 18, 20, 24, 26, 28`）必须在 `sdkconfig.defaults` 与 `sim/lv_conf.h` 保持 1:1 一致 |
| 字体/图像声明 | `LV_FONT_DECLARE(ui_font_font0)` / `LV_IMAGE_DECLARE(ui_img_ic_temp_png)` |
| 发送 LVGL 事件 | `lv_obj_send_event(obj, LV_EVENT_CLICKED, NULL)` |
| include 路径 | `#include "lvgl.h"`（不是 `lvgl/lvgl.h`） |

### assets/ 图像格式（LVGL 9）

数据为 RGB565 色彩平面 + A8 alpha 平面，合计 3 字节/像素。LVGL 9 描述符格式：
```c
const lv_image_dsc_t ui_img_xxx = {
    .header.magic  = LV_IMAGE_HEADER_MAGIC,
    .header.cf     = LV_COLOR_FORMAT_RGB565A8,
    .header.flags  = 0,
    .header.w      = W,
    .header.h      = H,
    .header.stride = W * 2,        // RGB565 plane stride; alpha plane follows data
    .data_size     = sizeof(ui_img_xxx_data),
    .data          = ui_img_xxx_data,
};
```

---

## ⚠️ 禁区

| 文件/目录 | 原因 |
|-----------|------|
| `main/lv_port.c` | BSP 硬件边界，改动影响整个显示系统，非显示硬件任务不动 |
| `components/bsp/` | 硬件驱动层 |
| `managed_components/` | 由 ESP Component Manager 自动管理，不手动编辑 |

---

## 验证清单（每次改动后执行）

```bash
# 1. 全量主机回归（含架构扫描、nav/binding 契约、布局/字体一致性、SDL2 无头冒烟）
SIM_SMOKE_REQUIRE=1 python3 scripts/dev_check.py --skip-build

# 2. 桌面模拟器交互预览与截图
./dev sim
./dev sim-shot

# 3. 完整 ESP32-S3 构建（必须 0 error）
./dev build
```

按域单项验证：
```bash
python3 scripts/architecture_scan.py
python3 scripts/test_pages_layout_and_fonts.py
python3 scripts/test_nav_and_binding_contract.py
python3 scripts/test_project_knowledge.py
```

---

## 常见编译与运行错误速查

| 错误信息 | 原因 | 修复 |
|----------|------|------|
| `lvgl/lvgl.h: No such file` | 旧 LVGL 8 路径 | 改为 `#include "lvgl.h"` |
| `lv_event_send` 类型不匹配 | LVGL 8 API | 改为 `lv_obj_send_event(obj, event, NULL)` |
| `always_zero` 无此成员 | 旧图像描述符格式 | 用上方 assets 格式重写 |
| `LV_IMG_CF_TRUE_COLOR_ALPHA` 未声明 | LVGL 8 常量 | 改为 `LV_COLOR_FORMAT_RGB565A8` 并设置 `header.stride` |
| Grid 布局错乱或崩溃 | 栈上局部数组传给 `lv_obj_set_grid_dsc_array` | 网格数组必须声明为 `static const int32_t` |
| 模拟器有字体但固件链接报错 | `sim/lv_conf.h` 与 `sdkconfig.defaults` 字号不同步 | 同步两边并跑 `scripts/test_pages_layout_and_fonts.py` |
| LVGL assert / crash | 未持锁访问 LVGL | 加 `lv_port_sem_take/give` |
