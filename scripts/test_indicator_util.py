#!/usr/bin/env python3
"""Host unit tests for main/util/indicator_util.c (RSSI, IPv4, broker URL)."""

from __future__ import annotations

import unittest

from host_test_helper import ROOT, compile_and_run_c_test


STUB_HEADERS = {
    "esp_system.h": "#pragma once\n",
    "esp_log.h": """
        #pragma once
        #define ESP_LOGE(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGW(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGI(tag, fmt, ...) ((void)(tag))
    """,
}

HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <string.h>

#include "indicator_util.h"

int main(void)
{
    /* RSSI level thresholds */
    assert(wifi_rssi_level_get(-120) == 1);
    assert(wifi_rssi_level_get(-88) == 1);
    assert(wifi_rssi_level_get(-87) == 2);
    assert(wifi_rssi_level_get(-66) == 2);
    assert(wifi_rssi_level_get(-65) == 3);
    assert(wifi_rssi_level_get(-30) == 3);

    /* IPv4 validation */
    assert(is_valid_ipv4("0.0.0.0"));
    assert(is_valid_ipv4("192.168.1.42"));
    assert(is_valid_ipv4("10.0.0.1"));
    assert(is_valid_ipv4("255.255.255.255"));

    assert(!is_valid_ipv4(""));
    assert(!is_valid_ipv4("256.0.0.1"));
    assert(!is_valid_ipv4("192.168.1.999"));
    assert(!is_valid_ipv4("01.2.3.4"));
    assert(!is_valid_ipv4("192.168.1"));
    assert(!is_valid_ipv4("192.168.1.1.1"));
    assert(!is_valid_ipv4("192.168.1.-1"));
    assert(!is_valid_ipv4("mqtt://192.168.1.1"));
    assert(!is_valid_ipv4("homeassistant.local"));

    /* Extract IP from URL */
    char ip[32];
    memset(ip, 0, sizeof(ip));
    assert(extract_ip_from_url("mqtt://192.168.1.10:1883", ip, sizeof(ip)));
    assert(strcmp(ip, "192.168.1.10") == 0);

    assert(extract_ip_from_url("mqtts://10.20.30.40:8883/broker", ip, sizeof(ip)));
    assert(strcmp(ip, "10.20.30.40") == 0);

    /* Reject when output buffer is too small for the matched IP + NUL */
    char tiny[8];
    assert(!extract_ip_from_url("mqtt://192.168.1.10:1883", tiny, sizeof(tiny)));

    /* Reject hostname-only URL */
    assert(!extract_ip_from_url("mqtt://homeassistant.local:1883", ip, sizeof(ip)));

    /* Assemble default broker URL */
    char url[64];
    assemble_broker_url("192.168.1.50", url, sizeof(url));
    assert(strcmp(url, "mqtt://192.168.1.50:1883") == 0);

    /* Truncated buffer remains NUL-terminated without overflow */
    char small_url[12];
    memset(small_url, 'X', sizeof(small_url));
    assemble_broker_url("192.168.1.50", small_url, sizeof(small_url));
    assert(small_url[sizeof(small_url) - 1] == '\0');
    assert(strcmp(small_url, "mqtt://192.") == 0);

    return 0;
}
"""


class IndicatorUtilTests(unittest.TestCase):
    def test_rssi_ipv4_and_broker_url_helpers(self) -> None:
        compile_and_run_c_test(
            HARNESS,
            sources=[ROOT / "main" / "util" / "indicator_util.c"],
            include_dirs=[ROOT / "main" / "util"],
            stub_headers=STUB_HEADERS,
            timeout=5,
            binary_name="indicator_util_test",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
