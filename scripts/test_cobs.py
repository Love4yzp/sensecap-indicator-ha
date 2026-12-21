#!/usr/bin/env python3
"""Host unit tests for COBS encoding/decoding used by RP2040 UART framing."""

from __future__ import annotations

import unittest

from host_test_helper import ROOT, compile_and_run_c_test


HARNESS = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>

#include "cobs.h"

static void assert_roundtrip(const uint8_t *src, size_t len)
{
    uint8_t enc[600];
    uint8_t dec[600];
    memset(enc, 0xA5, sizeof(enc));
    memset(dec, 0x5A, sizeof(dec));

    cobs_encode_result er = cobs_encode(enc, sizeof(enc), src, len);
    assert(er.status == COBS_ENCODE_OK);
    assert(er.out_len <= COBS_ENCODE_DST_BUF_LEN_MAX(len));
    assert(er.out_len >= 1);

    /* Encoded COBS frames must never contain a zero delimiter byte. */
    for (size_t i = 0; i < er.out_len; i++) {
        assert(enc[i] != 0);
    }

    cobs_decode_result dr = cobs_decode(dec, sizeof(dec), enc, er.out_len);
    assert(dr.status == COBS_DECODE_OK);
    assert(dr.out_len == len);
    if (len > 0) {
        assert(memcmp(dec, src, len) == 0);
    }
}

static void test_known_vectors(void)
{
    /* Empty payload -> single code byte 0x01 */
    uint8_t enc[16];
    uint8_t dec[16];
    cobs_encode_result er = cobs_encode(enc, sizeof(enc), "", 0);
    assert(er.status == COBS_ENCODE_OK);
    assert(er.out_len == 1);
    assert(enc[0] == 0x01);

    cobs_decode_result dr = cobs_decode(dec, sizeof(dec), enc, er.out_len);
    assert(dr.status == COBS_DECODE_OK);
    assert(dr.out_len == 0);

    /* Single zero byte -> {0x01, 0x01} */
    const uint8_t single_zero[] = {0x00};
    er = cobs_encode(enc, sizeof(enc), single_zero, sizeof(single_zero));
    assert(er.status == COBS_ENCODE_OK);
    assert(er.out_len == 2);
    assert(enc[0] == 0x01 && enc[1] == 0x01);
    assert_roundtrip(single_zero, sizeof(single_zero));

    /* Classic vector: {0x11, 0x22, 0x00, 0x33} -> {0x03, 0x11, 0x22, 0x02, 0x33} */
    const uint8_t classic[] = {0x11, 0x22, 0x00, 0x33};
    er = cobs_encode(enc, sizeof(enc), classic, sizeof(classic));
    assert(er.status == COBS_ENCODE_OK);
    assert(er.out_len == 5);
    const uint8_t expected[] = {0x03, 0x11, 0x22, 0x02, 0x33};
    assert(memcmp(enc, expected, sizeof(expected)) == 0);
    assert_roundtrip(classic, sizeof(classic));

    /* Leading, consecutive, and trailing zeros */
    const uint8_t zeros[] = {0x00, 0x00, 0x11, 0x00, 0x00, 0x22, 0x00};
    assert_roundtrip(zeros, sizeof(zeros));
}

static void test_254_block_boundaries(void)
{
    uint8_t buf[520];
    for (size_t i = 0; i < sizeof(buf); i++) {
        buf[i] = (uint8_t)((i % 255) + 1); /* strictly non-zero */
    }
    assert_roundtrip(buf, 253);
    assert_roundtrip(buf, 254);
    assert_roundtrip(buf, 255);
    assert_roundtrip(buf, 256);
    assert_roundtrip(buf, 508);
    assert_roundtrip(buf, 509);

    /* 254 non-zero bytes followed by a zero byte */
    buf[254] = 0x00;
    assert_roundtrip(buf, 255);
    assert_roundtrip(buf, 300);
}

static void test_pseudo_random_roundtrips(void)
{
    uint32_t state = 0x12345678U;
    uint8_t payload[512];
    for (size_t len = 1; len <= 260; len += 7) {
        for (size_t i = 0; i < len; i++) {
            state = state * 1664525U + 1013904223U;
            uint8_t b = (uint8_t)(state >> 24);
            /* Bias ~15% bytes to zero to hit frequent framing splits */
            payload[i] = (b < 38) ? 0 : b;
        }
        assert_roundtrip(payload, len);
    }
}

static void test_error_conditions(void)
{
    uint8_t buf[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    uint8_t out[8];

    /* NULL pointer checks */
    assert(cobs_encode(NULL, 8, buf, 4).status == COBS_ENCODE_NULL_POINTER);
    assert(cobs_encode(out, 8, NULL, 4).status == COBS_ENCODE_NULL_POINTER);
    assert(cobs_decode(NULL, 8, buf, 4).status == COBS_DECODE_NULL_POINTER);
    assert(cobs_decode(out, 8, NULL, 4).status == COBS_DECODE_NULL_POINTER);

    /* Encode output buffer overflow */
    assert((cobs_encode(out, 0, buf, 0).status & COBS_ENCODE_OUT_BUFFER_OVERFLOW) != 0);
    assert((cobs_encode(out, 4, buf, 4).status & COBS_ENCODE_OUT_BUFFER_OVERFLOW) != 0);

    /* Decode empty input */
    cobs_decode_result dr = cobs_decode(out, sizeof(out), buf, 0);
    assert(dr.status == COBS_DECODE_OK && dr.out_len == 0);

    /* Decode zero byte in input (leading or embedded) */
    const uint8_t bad_zero_lead[] = {0x00, 0x11};
    dr = cobs_decode(out, sizeof(out), bad_zero_lead, sizeof(bad_zero_lead));
    assert((dr.status & COBS_DECODE_ZERO_BYTE_IN_INPUT) != 0);

    const uint8_t bad_zero_mid[] = {0x03, 0x11, 0x00};
    dr = cobs_decode(out, sizeof(out), bad_zero_mid, sizeof(bad_zero_mid));
    assert((dr.status & COBS_DECODE_ZERO_BYTE_IN_INPUT) != 0);

    /* Decode truncated input */
    const uint8_t truncated[] = {0x05, 0x11, 0x22};
    dr = cobs_decode(out, sizeof(out), truncated, sizeof(truncated));
    assert((dr.status & COBS_DECODE_INPUT_TOO_SHORT) != 0);

    /* Decode output buffer overflow (data bytes and implicit zero) */
    const uint8_t enc_four[] = {0x05, 0x11, 0x22, 0x33, 0x44};
    dr = cobs_decode(out, 2, enc_four, sizeof(enc_four));
    assert((dr.status & COBS_DECODE_OUT_BUFFER_OVERFLOW) != 0);

    const uint8_t enc_trailing_zero[] = {0x02, 0x11, 0x01};
    dr = cobs_decode(out, 1, enc_trailing_zero, sizeof(enc_trailing_zero));
    assert((dr.status & COBS_DECODE_OUT_BUFFER_OVERFLOW) != 0);
}

int main(void)
{
    test_known_vectors();
    test_254_block_boundaries();
    test_pseudo_random_roundtrips();
    test_error_conditions();
    return 0;
}
"""


class CobsTests(unittest.TestCase):
    def test_cobs_encode_decode_vectors_boundaries_and_errors(self) -> None:
        compile_and_run_c_test(
            HARNESS,
            sources=[ROOT / "main" / "util" / "cobs.c"],
            include_dirs=[ROOT / "main" / "util"],
            timeout=5,
            binary_name="cobs_test",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
