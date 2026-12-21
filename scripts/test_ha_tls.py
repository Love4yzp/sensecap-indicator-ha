#!/usr/bin/env python3
"""Host unit tests for main/ha/ha_tls.c (MQTT TLS mode and CA storage)."""

from __future__ import annotations

import unittest

from host_test_helper import ROOT, compile_and_run_c_test


STUB_HEADERS = {
    "esp_err.h": """
        #pragma once
        typedef int esp_err_t;
        #define ESP_OK 0
        #define ESP_FAIL -1
        #define ESP_ERR_INVALID_ARG 0x102
        #define ESP_ERR_NVS_NOT_FOUND 0x1102
        static inline const char *esp_err_to_name(esp_err_t err)
        {
            (void)err;
            return "ERR";
        }
    """,
    "esp_log.h": """
        #pragma once
        #define ESP_LOGE(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGW(tag, fmt, ...) ((void)(tag))
        #define ESP_LOGI(tag, fmt, ...) ((void)(tag))
    """,
    "storage_nvs.h": """
        #pragma once
        #include <stddef.h>
        #include "esp_err.h"
        esp_err_t indicator_nvs_write(char *p_key, void *p_data, size_t len);
        esp_err_t indicator_nvs_read(char *p_key, void *p_data, size_t *p_len);
    """,
}

HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "ha_tls.h"
#include "storage_nvs.h"

struct kv_blob {
    bool present;
    size_t len;
    uint8_t data[HA_TLS_CA_MAX_LEN + 64];
};

static struct kv_blob s_mode_blob;
static struct kv_blob s_ca_blob;
static esp_err_t s_write_err = ESP_OK;

static struct kv_blob *find_blob(const char *key)
{
    if (strcmp(key, "mqtt-tls-mode") == 0) {
        return &s_mode_blob;
    }
    if (strcmp(key, "mqtt-tls-ca") == 0) {
        return &s_ca_blob;
    }
    return NULL;
}

esp_err_t indicator_nvs_write(char *p_key, void *p_data, size_t len)
{
    if (s_write_err != ESP_OK) {
        return s_write_err;
    }
    struct kv_blob *b = find_blob(p_key);
    assert(b != NULL);
    assert(len <= sizeof(b->data));
    memcpy(b->data, p_data, len);
    b->len = len;
    b->present = true;
    return ESP_OK;
}

esp_err_t indicator_nvs_read(char *p_key, void *p_data, size_t *p_len)
{
    struct kv_blob *b = find_blob(p_key);
    assert(b != NULL);
    if (!b->present) {
        return ESP_ERR_NVS_NOT_FOUND;
    }
    size_t copy = (*p_len < b->len) ? *p_len : b->len;
    memcpy(p_data, b->data, copy);
    *p_len = b->len;
    return ESP_OK;
}

int main(void)
{
    /* URL scheme detection */
    assert(ha_tls_url_is_tls("mqtts://192.168.1.10:8883"));
    assert(ha_tls_url_is_tls("mqtts://broker.example.com"));
    assert(!ha_tls_url_is_tls("mqtt://192.168.1.10:1883"));
    assert(!ha_tls_url_is_tls("mqtts:/incomplete"));
    assert(!ha_tls_url_is_tls("MQTTS://uppercase"));
    assert(!ha_tls_url_is_tls(""));
    assert(!ha_tls_url_is_tls(NULL));

    /* Missing NVS mode defaults to strict verification */
    assert(ha_tls_mode_get() == HA_TLS_MODE_VERIFY);
    assert(ha_tls_mode_set(HA_TLS_MODE_INSECURE) == ESP_OK);
    assert(ha_tls_mode_get() == HA_TLS_MODE_INSECURE);
    assert(ha_tls_mode_set(HA_TLS_MODE_VERIFY) == ESP_OK);
    assert(ha_tls_mode_get() == HA_TLS_MODE_VERIFY);

    /* Corrupt stored mode values/lengths fall back safely to VERIFY */
    s_mode_blob.data[0] = 0x99;
    s_mode_blob.len = 1;
    assert(ha_tls_mode_get() == HA_TLS_MODE_VERIFY);
    s_mode_blob.data[0] = HA_TLS_MODE_INSECURE;
    s_mode_blob.len = 2;
    assert(ha_tls_mode_get() == HA_TLS_MODE_VERIFY);

    /* NVS write error propagates cleanly */
    s_write_err = ESP_FAIL;
    assert(ha_tls_mode_set(HA_TLS_MODE_INSECURE) == ESP_FAIL);
    s_write_err = ESP_OK;

    /* Missing CA returns NULL */
    size_t ca_len = 1234;
    assert(ha_tls_ca_load(&ca_len) == NULL);

    /* Invalid PEM payloads are rejected before writing NVS */
    assert(ha_tls_ca_store(NULL, 64) == ESP_ERR_INVALID_ARG);
    assert(ha_tls_ca_store("short", 5) == ESP_ERR_INVALID_ARG);
    const char *no_end = "-----BEGIN CERTIFICATE-----\nMIIBIjANBgkqhkiG9w0BAQEF";
    assert(ha_tls_ca_store(no_end, strlen(no_end)) == ESP_ERR_INVALID_ARG);
    const char *no_begin = "MIIBIjANBgkqhkiG9w0BAQEF\n-----END CERTIFICATE-----\n";
    assert(ha_tls_ca_store(no_begin, strlen(no_begin)) == ESP_ERR_INVALID_ARG);

    /* Oversized CA (> HA_TLS_CA_MAX_LEN) is rejected */
    char oversized[HA_TLS_CA_MAX_LEN + 64];
    memset(oversized, 'A', sizeof(oversized) - 1);
    oversized[sizeof(oversized) - 1] = '\0';
    memcpy(oversized, "-----BEGIN CERTIFICATE-----\n", 28);
    memcpy(oversized + HA_TLS_CA_MAX_LEN, "\n-----END CERTIFICATE-----\n", 27);
    assert(ha_tls_ca_store(oversized, HA_TLS_CA_MAX_LEN + 1) == ESP_ERR_INVALID_ARG);
    assert(!s_ca_blob.present);

    /* Valid PEM round-trip with NUL termination and accurate out_len */
    const char *valid_pem =
        "-----BEGIN CERTIFICATE-----\n"
        "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A\n"
        "-----END CERTIFICATE-----\n";
    assert(ha_tls_ca_store(valid_pem, strlen(valid_pem)) == ESP_OK);

    ca_len = 0;
    char *loaded = ha_tls_ca_load(&ca_len);
    assert(loaded != NULL);
    assert(ca_len == strlen(valid_pem));
    assert(strcmp(loaded, valid_pem) == 0);
    free(loaded);

    /* Clearing writes a sentinel byte so subsequent load returns NULL */
    assert(ha_tls_ca_clear() == ESP_OK);
    assert(s_ca_blob.present && s_ca_blob.len == 1 && s_ca_blob.data[0] == 0);
    assert(ha_tls_ca_load(&ca_len) == NULL);

    return 0;
}
"""


class HaTlsTests(unittest.TestCase):
    def test_tls_mode_url_and_ca_storage_contract(self) -> None:
        compile_and_run_c_test(
            HARNESS,
            sources=[ROOT / "main" / "ha" / "ha_tls.c"],
            include_dirs=[ROOT / "main" / "ha"],
            stub_headers=STUB_HEADERS,
            timeout=5,
            binary_name="ha_tls_test",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
