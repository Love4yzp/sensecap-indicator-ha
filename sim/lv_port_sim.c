/**
 * LVGL SDL2 port — cross-platform PC simulator (Linux + macOS).
 *
 * Single-thread design:
 *   lv_sdl_window_create()  — calls SDL_Init + sets lv_tick_set_cb(SDL_GetTicks)
 *   lv_timer_handler()      — drives LVGL + polls SDL events (mouse, keyboard, quit)
 *   lv_port_sem_take/give   — no-ops; safe because this is the only thread
 *
 * Headless screenshot mode (works under SDL_VIDEODRIVER=dummy on Linux and on macOS):
 *   SIM_SCREENSHOT=<path.png|.bmp>
 *   SIM_SCREENSHOT_LAYER=composite|active|top  (default: composite active + lv_layer_top)
 */
#include "lv_port_sim.h"
#include "lvgl.h"          /* pulls in lv_sdl_window.h, lv_sdl_mouse.h, etc. */
#include "mock/mock_sensors.h"
#include <SDL2/SDL.h>
#include <ctype.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>        /* getenv, malloc, free */
#include <string.h>

#define SIM_WIDTH  480
#define SIM_HEIGHT 480
#define SIM_TICK_MS 5      /* lv_timer_handler period in ms */

/* Long enough for mock_sensors to publish WiFi + initial 4 sensor updates and
 * for LVGL layout / initial slider animations to settle. */
#define SCREENSHOT_WARMUP_MS 450

/* ── lv_port.h stubs — no-ops in single-thread sim ─────────────────────── */
void lv_port_sem_take(void) {}
void lv_port_sem_give(void) {}
void lv_port_init(void)     { (void)lv_port_sim_init(); }

/* ── Init ────────────────────────────────────────────────────────────────── */
bool lv_port_sim_init(void)
{
    /* lv_sdl_window_create internally calls SDL_Init(SDL_INIT_VIDEO)
     * and registers lv_tick_set_cb(SDL_GetTicks). */
    lv_display_t *disp = lv_sdl_window_create(SIM_WIDTH, SIM_HEIGHT);
    if (!disp) {
        fprintf(stderr, "[sim] lv_sdl_window_create failed\n");
        return false;
    }
    lv_sdl_window_set_title(disp, "SenseCap Indicator — Simulator");

    /* Wire up input devices */
    lv_sdl_mouse_create();
    lv_sdl_mousewheel_create();
    lv_sdl_keyboard_create();

    printf("[sim] window %dx%d created\n", SIM_WIDTH, SIM_HEIGHT);
    return true;
}

/* ── Byte-order helpers ──────────────────────────────────────────────────── */
static void wr_u16_le(FILE *f, uint16_t v)
{
    fputc(v & 0xff, f);
    fputc((v >> 8) & 0xff, f);
}

static void wr_u32_le(FILE *f, uint32_t v)
{
    fputc(v & 0xff, f);
    fputc((v >> 8) & 0xff, f);
    fputc((v >> 16) & 0xff, f);
    fputc((v >> 24) & 0xff, f);
}

static void wr_u32_be(uint8_t *dst, uint32_t v)
{
    dst[0] = (uint8_t)((v >> 24) & 0xff);
    dst[1] = (uint8_t)((v >> 16) & 0xff);
    dst[2] = (uint8_t)((v >> 8) & 0xff);
    dst[3] = (uint8_t)(v & 0xff);
}

/* ── Off-screen BMP writer (32-bit ARGB8888, legacy compatibility) ───────── */
static int write_bmp_argb8888(const char *path, const lv_draw_buf_t *buf)
{
    int w = (int)buf->header.w;
    int h = (int)buf->header.h;
    uint32_t stride = buf->header.stride;
    const uint8_t *data = buf->data;
    uint32_t row_bytes = (uint32_t)w * 4u;
    uint32_t img_size  = row_bytes * (uint32_t)h;

    FILE *f = fopen(path, "wb");
    if (!f) {
        fprintf(stderr, "[sim] cannot open %s for writing\n", path);
        return -1;
    }
    /* BITMAPFILEHEADER */
    fputc('B', f); fputc('M', f);
    wr_u32_le(f, 54 + img_size);
    wr_u16_le(f, 0); wr_u16_le(f, 0);
    wr_u32_le(f, 54);
    /* BITMAPINFOHEADER */
    wr_u32_le(f, 40);
    wr_u32_le(f, (uint32_t)w);
    wr_u32_le(f, (uint32_t)h);
    wr_u16_le(f, 1);
    wr_u16_le(f, 32);
    wr_u32_le(f, 0);
    wr_u32_le(f, img_size);
    wr_u32_le(f, 2835); wr_u32_le(f, 2835);
    wr_u32_le(f, 0); wr_u32_le(f, 0);

    for (int y = h - 1; y >= 0; y--) {
        if (fwrite(data + (uint32_t)y * stride, 1, row_bytes, f) != row_bytes) {
            fclose(f);
            return -1;
        }
    }
    return fclose(f) == 0 ? 0 : -1;
}

/* ── Zero-dependency pure C PNG writer (RGBA8888, uncompressed zlib) ─────── */
static uint32_t crc32_update(uint32_t crc, const uint8_t *data, size_t len)
{
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++) {
            crc = (crc >> 1) ^ (0xEDB88320u & (uint32_t)(-(int32_t)(crc & 1u)));
        }
    }
    return crc;
}

static int png_write_chunk(FILE *f, const char type[4],
                           const uint8_t *data, uint32_t len)
{
    uint8_t header[8];
    wr_u32_be(header, len);
    memcpy(header + 4, type, 4);

    if (fwrite(header, 1, sizeof(header), f) != sizeof(header)) {
        return -1;
    }
    if (len > 0 && fwrite(data, 1, len, f) != len) {
        return -1;
    }

    uint32_t crc = 0xFFFFFFFFu;
    crc = crc32_update(crc, (const uint8_t *)type, 4);
    if (len > 0) {
        crc = crc32_update(crc, data, len);
    }
    crc ^= 0xFFFFFFFFu;

    uint8_t crc_be[4];
    wr_u32_be(crc_be, crc);
    if (fwrite(crc_be, 1, sizeof(crc_be), f) != sizeof(crc_be)) {
        return -1;
    }
    return 0;
}

static int write_png_rgba8888(const char *path, const lv_draw_buf_t *buf)
{
    const uint32_t w = buf->header.w;
    const uint32_t h = buf->header.h;
    const uint32_t stride = buf->header.stride;
    const uint8_t *src = buf->data;

    const size_t row_bytes = 1u + (size_t)w * 4u;
    const size_t raw_size = row_bytes * (size_t)h;
    uint8_t *raw = (uint8_t *)malloc(raw_size);
    if (!raw) {
        fprintf(stderr, "[sim] OOM allocating PNG scanline buffer\n");
        return -1;
    }

    /* Convert LVGL little-endian ARGB8888 [B, G, R, A] -> PNG RGBA [R, G, B, A] */
    for (uint32_t y = 0; y < h; y++) {
        uint8_t *dst_row = raw + (size_t)y * row_bytes;
        const uint8_t *src_row = src + (size_t)y * stride;
        dst_row[0] = 0; /* PNG filter type 0 (None) */
        for (uint32_t x = 0; x < w; x++) {
            const uint8_t *px = src_row + (size_t)x * 4u;
            uint8_t *out = dst_row + 1u + (size_t)x * 4u;
            out[0] = px[2]; /* R */
            out[1] = px[1]; /* G */
            out[2] = px[0]; /* B */
            out[3] = px[3]; /* A */
        }
    }

    /* Build RFC 1950 zlib stream with RFC 1951 stored DEFLATE blocks (max 65535 B) */
    const size_t max_block = 65535u;
    const size_t num_blocks = (raw_size + max_block - 1u) / max_block;
    const size_t zlib_size = 2u + raw_size + num_blocks * 5u + 4u;
    uint8_t *zlib_buf = (uint8_t *)malloc(zlib_size);
    if (!zlib_buf) {
        free(raw);
        fprintf(stderr, "[sim] OOM allocating PNG IDAT buffer\n");
        return -1;
    }

    size_t zpos = 0;
    zlib_buf[zpos++] = 0x78; /* CMF: deflate, 32K window */
    zlib_buf[zpos++] = 0x01; /* FLG: no dict, check bits valid ((0x7801 % 31) == 0) */

    uint32_t s1 = 1u;
    uint32_t s2 = 0u;
    size_t offset = 0;
    while (offset < raw_size) {
        size_t chunk = raw_size - offset;
        if (chunk > max_block) {
            chunk = max_block;
        }
        bool is_final = (offset + chunk >= raw_size);
        uint16_t len16 = (uint16_t)chunk;
        uint16_t nlen16 = (uint16_t)(~len16);

        zlib_buf[zpos++] = is_final ? 0x01u : 0x00u;
        zlib_buf[zpos++] = (uint8_t)(len16 & 0xffu);
        zlib_buf[zpos++] = (uint8_t)((len16 >> 8) & 0xffu);
        zlib_buf[zpos++] = (uint8_t)(nlen16 & 0xffu);
        zlib_buf[zpos++] = (uint8_t)((nlen16 >> 8) & 0xffu);

        memcpy(zlib_buf + zpos, raw + offset, chunk);
        zpos += chunk;

        for (size_t i = 0; i < chunk; i++) {
            s1 += raw[offset + i];
            if (s1 >= 65521u) s1 -= 65521u;
            s2 += s1;
            if (s2 >= 65521u) s2 -= 65521u;
        }
        offset += chunk;
    }

    wr_u32_be(zlib_buf + zpos, (s2 << 16) | s1);
    zpos += 4u;
    free(raw);

    FILE *f = fopen(path, "wb");
    if (!f) {
        free(zlib_buf);
        fprintf(stderr, "[sim] cannot open %s for writing\n", path);
        return -1;
    }

    static const uint8_t png_sig[8] = {
        0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'
    };
    int rc = 0;
    if (fwrite(png_sig, 1, sizeof(png_sig), f) != sizeof(png_sig)) {
        rc = -1;
    }

    uint8_t ihdr[13];
    wr_u32_be(ihdr + 0, w);
    wr_u32_be(ihdr + 4, h);
    ihdr[8] = 8;  /* bit depth */
    ihdr[9] = 6;  /* color type: RGBA */
    ihdr[10] = 0; /* compression method */
    ihdr[11] = 0; /* filter method */
    ihdr[12] = 0; /* interlace method */

    if (rc == 0) rc = png_write_chunk(f, "IHDR", ihdr, sizeof(ihdr));
    if (rc == 0) rc = png_write_chunk(f, "IDAT", zlib_buf, (uint32_t)zpos);
    if (rc == 0) rc = png_write_chunk(f, "IEND", NULL, 0);

    free(zlib_buf);
    if (fclose(f) != 0) {
        rc = -1;
    }
    return rc;
}

static bool has_bmp_extension(const char *path)
{
    size_t len = strlen(path);
    if (len < 4) {
        return false;
    }
    const char *ext = path + len - 4;
    return ext[0] == '.' &&
           tolower((unsigned char)ext[1]) == 'b' &&
           tolower((unsigned char)ext[2]) == 'm' &&
           tolower((unsigned char)ext[3]) == 'p';
}

/* Alpha-composite `over` onto `base` in-place (both LV_COLOR_FORMAT_ARGB8888,
 * little-endian BGRA bytes). */
static void composite_argb8888_over(lv_draw_buf_t *base, const lv_draw_buf_t *over)
{
    if (!base || !over ||
        base->header.w != over->header.w ||
        base->header.h != over->header.h) {
        return;
    }

    const uint32_t w = base->header.w;
    const uint32_t h = base->header.h;
    for (uint32_t y = 0; y < h; y++) {
        uint8_t *dst_row = base->data + (size_t)y * base->header.stride;
        const uint8_t *src_row = over->data + (size_t)y * over->header.stride;
        for (uint32_t x = 0; x < w; x++) {
            uint8_t *d = dst_row + (size_t)x * 4u;
            const uint8_t *s = src_row + (size_t)x * 4u;
            uint32_t sa = s[3];
            if (sa == 0u) {
                continue;
            }
            if (sa == 255u) {
                d[0] = s[0];
                d[1] = s[1];
                d[2] = s[2];
                d[3] = 255u;
                continue;
            }
            uint32_t inv_sa = 255u - sa;
            d[0] = (uint8_t)((s[0] * sa + d[0] * inv_sa + 127u) / 255u);
            d[1] = (uint8_t)((s[1] * sa + d[1] * inv_sa + 127u) / 255u);
            d[2] = (uint8_t)((s[2] * sa + d[2] * inv_sa + 127u) / 255u);
            uint32_t out_a = sa + (d[3] * inv_sa + 127u) / 255u;
            d[3] = (uint8_t)(out_a > 255u ? 255u : out_a);
        }
    }
}

/* ── Headless screenshot mode ────────────────────────────────────────────── */
static int run_screenshot_mode(const char *path)
{
    uint32_t start = SDL_GetTicks();
    while (SDL_GetTicks() - start < SCREENSHOT_WARMUP_MS) {
        mock_sensors_tick();
        lv_timer_handler();
        SDL_Delay(10);
    }
    mock_sensors_tick();
    lv_timer_handler();
    lv_refr_now(NULL);

    const char *layer = getenv("SIM_SCREENSHOT_LAYER");
    lv_draw_buf_t *snap = NULL;

    if (layer && strcmp(layer, "top") == 0) {
        snap = lv_snapshot_take(lv_layer_top(), LV_COLOR_FORMAT_ARGB8888);
    } else if (layer && (strcmp(layer, "active") == 0 || strcmp(layer, "screen") == 0)) {
        snap = lv_snapshot_take(lv_screen_active(), LV_COLOR_FORMAT_ARGB8888);
    } else {
        snap = lv_snapshot_take(lv_screen_active(), LV_COLOR_FORMAT_ARGB8888);
        if (snap) {
            lv_draw_buf_t *top = lv_snapshot_take(lv_layer_top(), LV_COLOR_FORMAT_ARGB8888);
            if (top) {
                composite_argb8888_over(snap, top);
                lv_draw_buf_destroy(top);
            }
        }
    }

    if (!snap) {
        fprintf(stderr, "[sim] lv_snapshot_take returned NULL\n");
        return 1;
    }

    int rc = has_bmp_extension(path)
        ? write_bmp_argb8888(path, snap)
        : write_png_rgba8888(path, snap);
    if (rc == 0) {
        printf("[sim] screenshot saved: %s (%ux%u)\n",
               path, (unsigned)snap->header.w, (unsigned)snap->header.h);
    } else {
        fprintf(stderr, "[sim] failed to write screenshot: %s\n", path);
    }
    lv_draw_buf_destroy(snap);
    return rc == 0 ? 0 : 1;
}

/* ── Main loop ───────────────────────────────────────────────────────────── */
int lv_port_sim_run(void)
{
    const char *shot = getenv("SIM_SCREENSHOT");
    if (shot && *shot) {
        return run_screenshot_mode(shot);
    }

    /* lv_timer_handler() calls lv_sdl_*_read() which polls SDL events.
     * SDL_QUIT is handled inside LVGL's driver (calls exit(0)).
     * lv_timer_handler() returns the time until the next timer fires (ms). */
    while (1) {
        mock_sensors_tick();        /* fire sensor/wifi events on schedule */
        uint32_t delay = lv_timer_handler();
        if (delay > SIM_TICK_MS) delay = SIM_TICK_MS;
        SDL_Delay(delay);
    }
}
