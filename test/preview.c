// Render main/ui.c with LVGL's software renderer. Only the services called
// from the UI are fakes. The parser, fonts and touch handlers run unchanged.
#include "board.h"
#include "client.h"
#include "net.h"
#include "ui.h"
#include "lvgl.h"

#include <png.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WIDTH = BOARD_WIDTH, HEIGHT = BOARD_HEIGHT };
static uint16_t pixels[WIDTH * HEIGHT] __attribute__((aligned(64)));
static unsigned frames;
static lv_point_t pointer;
static bool pressed;
static client_view_t view = {
    .state = SYNCED, .target = {"192.168.1.10", QUOTA_PORT},
    .candidate = {"192.168.1.20", 8877}, .candidate_host = "WORK-PC"
};
static unsigned refreshes, scans, connects, forgets, demos;
static bool backlight = true, online = true;

static void check(bool ok, const char *reason)
{
    if (!ok) {
        fprintf(stderr, "Preview failed: %s\n", reason);
        exit(EXIT_FAILURE);
    }
}

bool net_connected(void) { return online; }
bool net_is_configured(void) { return online; }
void net_status(char *buf, size_t len)
{
    snprintf(buf, len, "%s", online ? "Wi-Fi  192.168.1.12" : "未设置网络");
}
bool net_scan_begin(void) { ++scans; return true; }
int net_scan_read(net_ap_t out[NET_MAX_APS])
{
    out[0] = (net_ap_t){"Demo Wi-Fi", -48, 6, true};
    return 1;
}
bool net_join(const net_ap_t *ap, const char *password)
{
    (void)ap;
    (void)password;
    check(false, "unexpected join request");
    return false;
}
void board_backlight(bool on) { backlight = on; }
void client_read(client_view_t *out) { *out = view; }
void client_refresh(void) { ++refreshes; }

void client_connect(const endpoint_t *target)
{
    view.board = (snapshot_t){0};
    if (target) {
        ++connects;
        view.target = *target;
        view.state = CONNECTING;
    } else {
        ++forgets;
        view.target = (endpoint_t){0};
        view.state = UNPAIRED;
    }
}

void client_demo(bool enable)
{
    ++demos;
    if (enable) {
        quota_demo(&view.board);
        view.state = LOCAL_DEMO;
    } else {
        view.board = (snapshot_t){0};
        view.state = view.target.ip[0] ? CONNECTING : UNPAIRED;
    }
}

static void flush(lv_display_t *display, const lv_area_t *area, uint8_t *buffer)
{
    check(area->x1 == 0 && area->y1 == 0 && area->x2 == WIDTH - 1 &&
          area->y2 == HEIGHT - 1 && buffer == (uint8_t *)pixels,
          "expected a full RGB565 frame");
    ++frames;
    lv_display_flush_ready(display);
}

static void input(lv_indev_t *dev, lv_indev_data_t *data)
{
    (void)dev;
    data->point = pointer;
    data->state = pressed ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

static void advance(int ms)
{
    for (int i = 0; i < ms; i += 10) {
        lv_tick_inc(10);
        lv_timer_handler();
    }
}

static void tap(int x, int y)
{
    pointer = (lv_point_t){x, y};
    pressed = true;
    advance(80);
    pressed = false;
    advance(550); // Let the UI poll client_read at least once.
}

static bool has_text(lv_obj_t *obj, const char *part)
{
    if (lv_obj_has_flag(obj, LV_OBJ_FLAG_HIDDEN)) return false;
    if (lv_obj_check_type(obj, &lv_label_class) && strstr(lv_label_get_text(obj), part))
        return true;
    for (uint32_t i = 0; i < lv_obj_get_child_count(obj); ++i) {
        if (has_text(lv_obj_get_child(obj, i), part)) return true;
    }
    return false;
}

static bool visible(const char *part)
{
    return has_text(lv_screen_active(), part) || has_text(lv_layer_top(), part);
}

static void save(const char *path)
{
    static uint8_t rgb[WIDTH * HEIGHT * 3];
    static unsigned previous;
    check(frames > previous, "screen did not redraw");
    previous = frames;
    for (int i = 0; i < WIDTH * HEIGHT; ++i) {
        const uint16_t v = pixels[i];
        rgb[3*i] = (v >> 11) * 255 / 31;
        rgb[3*i+1] = ((v >> 5) & 63) * 255 / 63;
        rgb[3*i+2] = (v & 31) * 255 / 31;
    }
    png_image image = {.version = PNG_IMAGE_VERSION, .width = WIDTH,
                       .height = HEIGHT, .format = PNG_FORMAT_RGB};
    check(png_image_write_to_file(&image, path, 0, rgb, 0, NULL), image.message);
    png_image_free(&image);
    puts(path);
}

static void test_states(void)
{
    client_view_t synced = view;
    view.board.providers[0].meters[0].reset = view.board.now;
    advance(600);
    save("logs/reset.png");
    check(visible("已重置") && !visible("66%") && visible("$12.40"),
          "reset should hide only the elapsed window");
    view = synced;
    view.board.providers[0] = (provider_t){.state = MISSING, .message = "未配置"};
    view.board.providers[1] = (provider_t){.state = SOURCE_ERROR, .message = "采集失败"};
    advance(600);
    save("logs/missing.png");
    check(visible("未配置") && visible("采集失败") &&
          !visible("$12.40") && !visible("$86.12") && visible("176 / 1000"),
          "missing and error sources should only hide their own quotas");
    view = synced;
    view.board.now += QUOTA_MAX_AGE + 1;
    advance(600);
    save("logs/stale.png");
    check(visible("已过期") && !visible("$12.40") && !visible("$86.12") && !visible("176 / 1000"),
          "expired amounts are still visible");
    view = synced;
    view.state = OFFLINE;
    view.board = (snapshot_t){0};
    advance(600);
    save("logs/offline.png");
    check(visible("已离线") && !visible("$12.40") && !visible("$86.12") && !visible("176 / 1000"),
          "offline amounts are still visible");
    view = (client_view_t){.state = UNPAIRED};
    online = false;
    advance(600);
    save("logs/startup.png");
    check(visible("等待连接") && visible("连接无线网络") && !visible("$12.40"),
          "first boot guidance");
    online = true;
    view = synced;
    advance(600);
    check(visible("$12.40") && visible("$86.12") && visible("176 / 1000"),
          "dashboard did not recover");
}

static void type_address(const char *address)
{
    const char *keys = "123456789.0:";
    for (; *address; ++address) {
        const char *key = strchr(keys, *address);
        check(key != NULL, "unknown keypad character");
        int i = key - keys;
        tap(462 + 115 * (i % 3), 185 + 61 * (i / 3));
    }
}

static void test_touch(void)
{
    tap(147, 170);
    save("logs/detail.png");
    check(has_text(lv_layer_top(), "返回") && has_text(lv_layer_top(), "$12.40"), "OpenAI detail");
    tap(787, 42);
    tap(550, 35);
    check(refreshes == 1, "refresh");
    tap(550, 35);
    check(refreshes == 1, "refresh debounce");
    tap(727, 35);
    check(scans == 1 && visible("Demo Wi-Fi"), "Wi-Fi scan");
    tap(148, 106);
    check(visible("请输入"), "Wi-Fi keyboard");
    save("logs/wifi.png");
    tap(750, 147);
    check(visible("密码至少"), "empty password validation");
    tap(776, 40);
    check(!visible("Demo Wi-Fi"), "Wi-Fi close");
    tap(804, 35);
    check(!backlight, "power off");
    tap(550, 35);
    check(backlight && refreshes == 1, "wake tap should not also refresh");
    tap(644, 35);
    save("logs/connection.png");
    check(visible("WORK-PC"), "show discovery candidate");
    tap(787, 42);
    check(!visible("WORK-PC") && !connects && !forgets, "close without selecting a host");
    tap(644, 35);
    tap(175, 359);
    check(demos == 1 && view.state == LOCAL_DEMO && visible("本地演示"), "enter local demo");
    tap(644, 35);
    tap(175, 359);
    check(demos == 2 && view.state != LOCAL_DEMO, "leave local demo");
    tap(644, 35);
    tap(175, 285);
    check(connects == 1 && !strcmp(view.target.ip, "192.168.1.20") && view.target.port == 8877,
          "select discovered host");
    tap(644, 35);
    tap(175, 425);
    check(forgets == 1 && !view.target.ip[0], "forget host");
    tap(644, 35);
    tap(680, 430);
    check(connects == 1 && visible("请输入有效"), "placeholder is not a valid address");
    tap(590, 112);
    type_address("10.0.0.2:9876");
    save("logs/keypad.png");
    tap(680, 430);
    check(connects == 2 && !strcmp(view.target.ip, "10.0.0.2") && view.target.port == 9876,
          "manual connection");
}

int main(void)
{
    char data[BOARD_MAX_BYTES + 2];
    size_t length = fread(data, 1, sizeof(data), stdin);
    check(length > 0 && length < sizeof(data) && !ferror(stdin), "missing demo response");
    if (data[length - 1] == '\n') --length;
    check(parse_board(data, length, &view.board) && view.board.demo, "expected --demo --once data");
    lv_init();
    lv_display_t *display = lv_display_create(WIDTH, HEIGHT);
    lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(display, pixels, NULL, sizeof(pixels), LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(display, flush);
    lv_indev_t *dev = lv_indev_create();
    lv_indev_set_type(dev, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(dev, input);
    ui_start();
    advance(600);
    save("docs/dashboard.png");
    check(visible("OpenAI") && visible("Anthropic") && visible("Google") && visible("演示"),
          "provider names and demo indicator");
    check(visible("66%") && visible("13%") && visible("82%"), "remaining percentages");
    test_states();
    test_touch();
    lv_deinit();
    puts("LVGL dashboard and pointer tests passed");
    return 0;
}
