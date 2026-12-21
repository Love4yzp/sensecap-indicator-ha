#!/usr/bin/env python3
"""Contract and host C tests for decoupled Wi-Fi IP delivery to settings_view."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parent.parent
SETTINGS_VIEW = ROOT / "main" / "settings" / "settings_view.c"
VIEW_DATA_TYPES = ROOT / "main" / "view_data_types.h"
WIFI_MODEL_C = ROOT / "main" / "wifi" / "wifi_model.c"
WIFI_MODEL_H = ROOT / "main" / "wifi" / "wifi_model.h"
VIEW_EVENT_C = ROOT / "main" / "view_event" / "view_event.c"

ESP_NETIF_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*[<"]esp_netif\.h[>"]')
C_INCLUDE_DIRECTIVE_RE = re.compile(r"^\s*#\s*include\b")


def mask_c_non_code(text: str) -> str:
    """Replace C comments and string/char literals with spaces, keeping lines."""
    result = list(text)
    state = "code"
    idx = 0
    length = len(text)

    while idx < length:
        ch = text[idx]
        nxt = text[idx + 1] if idx + 1 < length else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "line_comment"
                idx += 2
                continue
            if ch == "/" and nxt == "*":
                result[idx] = result[idx + 1] = " "
                state = "block_comment"
                idx += 2
                continue
            if ch == '"':
                result[idx] = " "
                state = "string"
            elif ch == "'":
                result[idx] = " "
                state = "char"
        elif state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                result[idx] = " "
        elif state == "block_comment":
            if ch == "*" and nxt == "/":
                result[idx] = result[idx + 1] = " "
                state = "code"
                idx += 2
                continue
            if ch != "\n":
                result[idx] = " "
        elif state in {"string", "char"}:
            result[idx] = " " if ch != "\n" else "\n"
            if ch == "\\" and nxt:
                result[idx + 1] = " " if nxt != "\n" else "\n"
                idx += 2
                continue
            if (state == "string" and ch == '"') or (
                state == "char" and ch == "'"
            ):
                state = "code"
        idx += 1

    return "".join(result)


def extract_braced_block(code: str, open_brace_index: int) -> str:
    """Return the substring from `{` through its matching `}`."""
    if open_brace_index < 0 or code[open_brace_index] != "{":
        raise ValueError("open_brace_index must point to '{'")
    depth = 0
    for pos in range(open_brace_index, len(code)):
        ch = code[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return code[open_brace_index : pos + 1]
    raise ValueError("Unmatched '{' in C source")


def extract_function_body(code: str, func_name: str) -> str:
    """Extract the brace-delimited definition body of a C function."""
    pattern = re.compile(
        rf"(?:^|[;}}])\s*(?:[A-Za-z_][A-Za-z0-9_*\s]*\s+)?\b"
        rf"{re.escape(func_name)}\s*\([^;{{}}()]*\)\s*\{{",
        re.DOTALL,
    )
    match = pattern.search(code)
    if match is None:
        raise ValueError(f"Function definition not found: {func_name}")
    return extract_braced_block(code, match.end() - 1)


def extract_struct_body(code: str, struct_name: str) -> str:
    """Extract the brace-delimited body of `struct <struct_name> { ... }`."""
    pattern = re.compile(rf"\bstruct\s+{re.escape(struct_name)}\s*\{{")
    match = pattern.search(code)
    if match is None:
        raise ValueError(f"Struct definition not found: struct {struct_name}")
    return extract_braced_block(code, match.end() - 1)


def has_include_header(raw_source: str, include_re: re.Pattern[str]) -> bool:
    """Check real `#include` lines while ignoring comments and literals."""
    masked = mask_c_non_code(raw_source)
    for raw_line, masked_line in zip(
        raw_source.splitlines(), masked.splitlines()
    ):
        if C_INCLUDE_DIRECTIVE_RE.match(masked_line) and include_re.search(
            raw_line
        ):
            return True
    return False


WIFI_IP_DELIVERY_HARNESS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "view_data_types.h"
#include "view_event.h"
#include "view_event_adapter.h"
#include "wifi_model.h"

_Static_assert(
    sizeof(((struct view_data_wifi_st *)0)->ip) == 16,
    "struct view_data_wifi_st.ip must be char ip[16] for IPv4 + NUL");
_Static_assert(
    VIEW_EVENT_MAX_PAYLOAD_SIZE >= sizeof(struct view_data_wifi_st),
    "view_event payload storage must fit struct view_data_wifi_st with ip");

static size_t pending_slots[32];
static unsigned pending_count;

bool view_event_adapter_init(void)
{
    pending_count = 0;
    return true;
}

view_event_adapter_result_t view_event_adapter_post_command(
    enum view_event_id id, const void *payload, size_t payload_size)
{
    (void)id;
    (void)payload;
    (void)payload_size;
    return VIEW_EVENT_ADAPTER_OK;
}

view_event_adapter_result_t view_event_adapter_post_state(size_t slot)
{
    assert(pending_count < 32);
    pending_slots[pending_count++] = slot;
    return VIEW_EVENT_ADAPTER_OK;
}

void view_event_adapter_defer_state(size_t slot)
{
    assert(pending_count < 32);
    pending_slots[pending_count++] = slot;
}

bool view_event_adapter_lock(uint32_t timeout_ms)
{
    (void)timeout_ms;
    return true;
}

void view_event_adapter_unlock(void) {}

static void drain_state_events(void)
{
    while (pending_count > 0) {
        size_t slot = pending_slots[0];
        for (unsigned i = 1; i < pending_count; i++) {
            pending_slots[i - 1] = pending_slots[i];
        }
        pending_count--;
        assert(view_event_internal_dispatch_state(slot));
    }
}

static unsigned wifi_st_callbacks;
static struct view_data_wifi_st last_wifi_st;

static void on_wifi_st(
    void *context, enum view_event_id id, const void *payload)
{
    (void)context;
    assert(id == VIEW_EVENT_WIFI_ST);
    assert(payload != NULL);
    last_wifi_st = *(const struct view_data_wifi_st *)payload;
    wifi_st_callbacks++;
}

int main(void)
{
    assert(view_event_init());
    assert(view_event_subscribe(VIEW_EVENT_WIFI_ST, on_wifi_st, NULL));

    /* 1. Reset and start leave has_ip=false and ip empty even from dirty RAM. */
    struct view_data_wifi_st st;
    memset(&st, 0xA5, sizeof(st));
    wifi_model_state_reset(&st);
    assert(!st.has_ip);
    assert(st.ip[0] == '\0');

    memset(&st, 0x5A, sizeof(st));
    wifi_model_state_start(&st);
    assert(st.is_connecting);
    assert(!st.has_ip);
    assert(st.ip[0] == '\0');

    /* 2. IP acquisition delivers SSID + dotted IPv4 through view_event. */
    strcpy(st.ssid, "IndicatorLab");
    st.rssi = -42;
    wifi_model_state_got_ip(&st);
    strcpy(st.ip, "192.168.1.42");
    assert(st.is_connected && st.has_ip);

    assert(
        view_event_publish_state(VIEW_EVENT_WIFI_ST, &st, sizeof(st)) ==
        VIEW_EVENT_DELIVERY_ENQUEUED);
    drain_state_events();
    assert(wifi_st_callbacks == 1);
    assert(last_wifi_st.has_ip);
    assert(strcmp(last_wifi_st.ssid, "IndicatorLab") == 0);
    assert(last_wifi_st.rssi == -42);
    assert(strcmp(last_wifi_st.ip, "192.168.1.42") == 0);

    /* 3. Coalescing preserves the latest full-length 15-char IPv4 payload. */
    strcpy(st.ip, "10.0.0.2");
    assert(
        view_event_publish_state(VIEW_EVENT_WIFI_ST, &st, sizeof(st)) ==
        VIEW_EVENT_DELIVERY_ENQUEUED);
    strcpy(st.ip, "255.255.255.255");
    assert(
        view_event_publish_state(VIEW_EVENT_WIFI_ST, &st, sizeof(st)) ==
        VIEW_EVENT_DELIVERY_COALESCED);
    drain_state_events();
    assert(wifi_st_callbacks == 2);
    assert(last_wifi_st.has_ip);
    assert(strcmp(last_wifi_st.ip, "255.255.255.255") == 0);

    /* 4. Disconnect clears has_ip AND ip for both retrying=true and false. */
    wifi_model_state_disconnected(&st, true);
    assert(!st.is_connected && !st.has_ip && !st.is_network);
    assert(st.is_connecting);
    assert(st.ip[0] == '\0');
    assert(
        view_event_publish_state(VIEW_EVENT_WIFI_ST, &st, sizeof(st)) ==
        VIEW_EVENT_DELIVERY_ENQUEUED);
    drain_state_events();
    assert(wifi_st_callbacks == 3);
    assert(!last_wifi_st.has_ip);
    assert(last_wifi_st.ip[0] == '\0');

    wifi_model_state_got_ip(&st);
    strcpy(st.ip, "172.16.0.5");
    wifi_model_state_disconnected(&st, false);
    assert(!st.is_connected && !st.has_ip && !st.is_connecting);
    assert(st.ip[0] == '\0');

    /* 5. Payload-size descriptor rejects truncated legacy struct sizes. */
    assert(
        view_event_publish_state(VIEW_EVENT_WIFI_ST, &st, sizeof(st) - 1) ==
        VIEW_EVENT_DELIVERY_INVALID);

    return 0;
}
"""


class WifiIpViewContractTests(unittest.TestCase):
    def test_settings_view_uses_view_event_wifi_st_without_esp_netif(
        self,
    ) -> None:
        raw = SETTINGS_VIEW.read_text(encoding="utf-8")
        code = mask_c_non_code(raw)

        self.assertFalse(
            has_include_header(raw, ESP_NETIF_INCLUDE_RE),
            'main/settings/settings_view.c must not #include "esp_netif.h"',
        )
        for forbidden in (
            "esp_netif_get_handle_from_ifkey",
            "esp_netif_get_ip_info",
            "esp_netif_t",
            "IP2STR",
        ):
            self.assertNotIn(
                forbidden,
                code,
                f"settings_view.c must not call/reference {forbidden}",
            )

        sub_match = re.search(
            r"\bview_event_subscribe\s*\(\s*VIEW_EVENT_WIFI_ST\s*,\s*&?"
            r"([A-Za-z_][A-Za-z0-9_]*)",
            code,
        )
        self.assertIsNotNone(
            sub_match,
            "settings_view.c must subscribe to VIEW_EVENT_WIFI_ST",
        )
        assert sub_match is not None
        handler_name = sub_match.group(1)
        handler_body = extract_function_body(code, handler_name)

        self.assertIn(
            "lv_port_sem_take",
            handler_body,
            f"{handler_name} must lock LVGL with lv_port_sem_take()",
        )
        self.assertIn(
            "lv_port_sem_give",
            handler_body,
            f"{handler_name} must unlock LVGL with lv_port_sem_give()",
        )
        self.assertRegex(
            code,
            r"\bhas_ip\b",
            "settings_view.c must check view_data_wifi_st.has_ip",
        )
        self.assertRegex(
            code,
            r"(?:->|\.)\s*ip\b",
            "settings_view.c must consume view_data_wifi_st.ip",
        )
        self.assertIn('"IP: not connected"', raw)
        self.assertRegex(raw, r'"IP:\s*%[^"]*s"')

    def test_view_data_wifi_st_and_wifi_model_ip_lifecycle(self) -> None:
        types_code = mask_c_non_code(VIEW_DATA_TYPES.read_text(encoding="utf-8"))
        wifi_st_body = extract_struct_body(types_code, "view_data_wifi_st")
        self.assertRegex(
            wifi_st_body,
            r"\bchar\s+ip\s*\[\s*16\s*\]\s*;",
            "struct view_data_wifi_st must declare `char ip[16];`",
        )

        wifi_c_raw = WIFI_MODEL_C.read_text(encoding="utf-8")
        wifi_c_code = mask_c_non_code(wifi_c_raw)
        wifi_h_code = mask_c_non_code(WIFI_MODEL_H.read_text(encoding="utf-8"))

        # 1. IP acquisition populates st.ip and publishes VIEW_EVENT_WIFI_ST.
        ip_handler_raw_start = wifi_c_code.index("_ip_event_handler")
        ip_handler_brace = wifi_c_code.index("{", ip_handler_raw_start)
        ip_handler_code = extract_braced_block(wifi_c_code, ip_handler_brace)
        self.assertIn("IP_EVENT_STA_GOT_IP", ip_handler_code)
        self.assertIn("wifi_model_state_got_ip", ip_handler_code)
        self.assertIn("VIEW_EVENT_WIFI_ST", ip_handler_code)
        self.assertTrue(
            re.search(
                r"\b(?:snprintf|esp_ip4addr_ntoa|ip4addr_ntoa_r|"
                r"ip4addr_ntoa|inet_ntop)\s*\(",
                ip_handler_code,
            ),
            "_ip_event_handler must format event->ip_info.ip into an IP string",
        )
        self.assertTrue(
            re.search(r"\bst\.ip\b", ip_handler_code)
            or re.search(r"\bwifi_model_state_\w*ip\w*\s*\(", ip_handler_code),
            "_ip_event_handler must populate st.ip on IP_EVENT_STA_GOT_IP",
        )

        # 2. Disconnect helper clears ip alongside has_ip = false.
        disc_body = extract_function_body(
            wifi_h_code, "wifi_model_state_disconnected"
        )
        self.assertIn("has_ip", disc_body)
        self.assertTrue(
            re.search(r"->ip\s*\[\s*0\s*\]\s*=", disc_body)
            or re.search(r"\bmemset\s*\(\s*[A-Za-z_]\w*->ip\b", disc_body)
            or re.search(r"\bwifi_model_state_\w*clear_ip\s*\(", disc_body),
            "wifi_model_state_disconnected must clear st->ip when has_ip=false",
        )

        # 3. STA_CONNECTED sets has_ip = false and must also clear stale st.ip.
        wifi_handler_body = extract_function_body(
            wifi_c_code, "_wifi_event_handler"
        )
        sta_connected = wifi_handler_body.split(
            "case WIFI_EVENT_STA_CONNECTED:", 1
        )[1].split("case WIFI_EVENT_STA_DISCONNECTED:", 1)[0]
        self.assertTrue(
            re.search(r"st\.ip\s*\[\s*0\s*\]\s*=", sta_connected)
            or re.search(r"\bmemset\s*\(\s*st\.ip\b", sta_connected)
            or re.search(
                r"\bwifi_model_state_(?:reset|connected|clear_ip)\s*\(",
                sta_connected,
            ),
            "WIFI_EVENT_STA_CONNECTED sets has_ip=false and must clear st.ip",
        )

    def test_host_c_wifi_state_helpers_and_view_event_ip_delivery(self) -> None:
        with tempfile.TemporaryDirectory(prefix="wifi_ip_contract_") as tmp:
            tmp_path = Path(tmp)
            harness = tmp_path / "wifi_ip_contract_test.c"
            binary = tmp_path / "wifi_ip_contract_test"
            harness.write_text(
                textwrap.dedent(WIFI_IP_DELIVERY_HARNESS), encoding="utf-8"
            )

            compile_proc = subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(ROOT / "main"),
                    "-I",
                    str(ROOT / "main" / "view_event"),
                    "-I",
                    str(ROOT / "main" / "wifi"),
                    str(harness),
                    str(VIEW_EVENT_C),
                    "-o",
                    str(binary),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                compile_proc.returncode,
                0,
                f"Host C contract test failed to compile:\n"
                f"STDOUT:\n{compile_proc.stdout}\nSTDERR:\n{compile_proc.stderr}",
            )

            run_proc = subprocess.run(
                [str(binary)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(
                run_proc.returncode,
                0,
                f"Host C contract test failed:\n"
                f"STDOUT:\n{run_proc.stdout}\nSTDERR:\n{run_proc.stderr}",
            )


class WifiIpContractHelperTests(unittest.TestCase):
    def test_include_detector_ignores_comments_and_strings(self) -> None:
        commented = (
            '// #include "esp_netif.h"\n'
            '/* #include <esp_netif.h> */\n'
            'const char *doc = "#include \\"esp_netif.h\\"";\n'
        )
        self.assertFalse(has_include_header(commented, ESP_NETIF_INCLUDE_RE))
        self.assertTrue(
            has_include_header('#include "esp_netif.h"\n', ESP_NETIF_INCLUDE_RE)
        )
        self.assertTrue(
            has_include_header("#include <esp_netif.h>\n", ESP_NETIF_INCLUDE_RE)
        )

    def test_function_and_struct_extractors_handle_nested_braces(self) -> None:
        sample = mask_c_non_code(
            """
            struct view_data_wifi_st {
                bool has_ip;
                char ip[16];
            };

            static void on_wifi(void *arg, enum view_event_id id, const void *p)
            {
                if (id == VIEW_EVENT_WIFI_ST) {
                    lv_port_sem_take();
                    lv_port_sem_give();
                }
            }
            """
        )
        body = extract_struct_body(sample, "view_data_wifi_st")
        self.assertRegex(body, r"\bchar\s+ip\s*\[\s*16\s*\]\s*;")
        fn_body = extract_function_body(sample, "on_wifi")
        self.assertIn("lv_port_sem_take", fn_body)
        self.assertIn("lv_port_sem_give", fn_body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
