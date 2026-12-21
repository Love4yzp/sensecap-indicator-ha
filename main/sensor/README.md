# Sensor Domain

The Sensor domain is a model-only vertical slice for built-in sensor data
received from the RP2040 co-processor of the SenseCAP Indicator.

## Files

| File | Responsibility |
| --- | --- |
| `sensor.h` | Umbrella header for the Sensor domain. Its include guard is `SENSOR_H` for compatibility with existing feature checks. |
| `sensor_model.h` | Sensor types, status/error definitions, RP2040 parser API, and current-value cache API. |
| `sensor_model.c` | Parses RP2040 sensor packets, maintains the latest `SensorData` cache, and publishes `VIEW_EVENT_SENSOR_DATA`. |

## Init Sequence

`main/main.c` calls `indicator_view_init()` before `indicator_model_init()`.
Business pages register their `VIEW_EVENT_SENSOR_DATA` subscriptions inside
`pages_register_all()` during view initialization, and `indicator_sensor_init()`
initializes the cache and mutex during model initialization.

## Data Flow

RP2040 UART data is dispatched to `_sensor_data_parse_handle()`.
The parser maps packet types to sensor IDs and calls `update_sensor_data()`.
The model updates the cached value and publishes `VIEW_EVENT_SENSOR_DATA` via
`view_event_publish_state()`.

Display pages live in the Customizable Template Zone under `main/pages/`:

- `main/pages/page_sensor_data.c` (Tile 0: Temp, Humidity, tVOC, CO₂)
- `main/pages/page_ha_mix.c` (Tile 2: Temp and Humidity summary cards)

Both pages subscribe to `VIEW_EVENT_SENSOR_DATA` in their `subscribe()` hook and
update LVGL labels while holding the LVGL port semaphore.

## UI Containment

`main/sensor/` is strictly UI-free and must not call LVGL APIs or own LVGL
objects. See [`docs/customize-template.md`](../../docs/customize-template.md)
for customizing sensor pages.
