#include "ui.h"
#include "board.h"
#include "client.h"
#include "font_cn.h"
#include "net.h"
#include <stdio.h>
#include <string.h>

#define BG       0x080a0c
#define PANEL    0x101518
#define EDGE     0x243037
#define TRACK    0x212b31
#define TEXT     0xf2f7f4
#define MUTED    0xabb8c0
#define DIM      0x899ba6
#define GREEN    0x18cc89
#define AMBER    0xffb736
#define BLUE     0x5c94ef
#define SMALL    (&font_small)
#define CN       (&font_cn)
#define MID      LV_TEXT_ALIGN_CENTER
#define LEFT     LV_TEXT_ALIGN_LEFT
#define RIGHT    LV_TEXT_ALIGN_RIGHT

static const char *names[] = {"OpenAI", "Anthropic", "Google"};
static const uint32_t accents[] = {GREEN, AMBER, BLUE};

typedef struct {
    lv_obj_t *line, *key, *value, *bar, *fill, *hint;
    int length;
} row_t;

typedef struct {
    lv_obj_t *plan, *age, *age_dot, *arc, *percent, *caption, *note;
    row_t rows[3];
    int remaining;
} card_t;

static card_t cards[3];
static client_view_t data;
static lv_obj_t *connection, *details, *sleep_layer, *choose;
static lv_obj_t *headline, *demo_badge, *status_dot, *wifi_icon, *refresh_label;
static lv_obj_t *net_label, *address, *candidate, *candidate_ip, *target_label, *demo_action, *hint;
static lv_obj_t *details_plan, *details_info, *details_rows[3], *details_age;
static char input[22];
static endpoint_t offered;
static int selected;
static bool refreshing;
static uint32_t refresh_tick;

static void show(lv_obj_t *obj, bool visible)
{
    if (visible) lv_obj_remove_flag(obj, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(obj, LV_OBJ_FLAG_HIDDEN);
}

static void text(lv_obj_t *label, const char *s)
{
    if (strcmp(lv_label_get_text(label), s)) lv_label_set_text(label, s);
}

static void ink(lv_obj_t *obj, uint32_t color)
{
    lv_color_t c = lv_color_hex(color);
    if (!lv_color_eq(lv_obj_get_style_text_color(obj, 0), c)) lv_obj_set_style_text_color(obj, c, 0);
}

static void paint(lv_obj_t *obj, uint32_t color)
{
    lv_color_t c = lv_color_hex(color);
    if (!lv_color_eq(lv_obj_get_style_bg_color(obj, 0), c)) lv_obj_set_style_bg_color(obj, c, 0);
}

static lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, int r, uint32_t color)
{
    lv_obj_t *obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, h);
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, LV_OPA_COVER, 0);
    lv_obj_set_style_radius(obj, r, 0);
    return obj;
}

static lv_obj_t *label(lv_obj_t *parent, int x, int y, int w, lv_text_align_t align,
                       const lv_font_t *font, uint32_t color, const char *s)
{
    lv_obj_t *obj = lv_label_create(parent);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(obj, align, 0);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, font->line_height);
    lv_label_set_long_mode(obj, LV_LABEL_LONG_DOT);
    lv_label_set_text(obj, s);
    return obj;
}

static void clickable(lv_obj_t *obj, lv_event_cb_t cb, intptr_t arg)
{
    lv_obj_add_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_style_bg_color(obj, lv_color_hex(0x345258), LV_STATE_PRESSED);
    lv_obj_add_event_cb(obj, cb, LV_EVENT_CLICKED, (void *)arg);
}

static lv_obj_t *button(lv_obj_t *root, int x, int y, int w, int h, const char *name,
                        const lv_font_t *font, bool primary, lv_event_cb_t cb, intptr_t arg)
{
    lv_obj_t *b = box(root, x, y, w, h, h / 2, primary ? TEXT : 0x192126);
    clickable(b, cb, arg);
    if (primary) lv_obj_set_style_bg_color(b, lv_color_hex(0x98d9c4), LV_STATE_PRESSED);
    return label(b, 0, (h - font->line_height) / 2, w, MID, font, primary ? BG : TEXT, name);
}

static void duration(char *s, size_t size, uint32_t sec)
{
    if (sec >= 86400 && sec / 3600 % 24 == 0) snprintf(s, size, "%u 天后重置", (unsigned)(sec / 86400));
    else if (sec >= 86400) snprintf(s, size, "%u 天 %u 小时后重置", (unsigned)(sec / 86400), (unsigned)(sec / 3600 % 24));
    else if (sec >= 3600 && sec / 60 % 60 == 0) snprintf(s, size, "%u 小时后重置", (unsigned)(sec / 3600));
    else if (sec >= 3600) snprintf(s, size, "%u 小时 %u 分后重置", (unsigned)(sec / 3600), (unsigned)(sec / 60 % 60));
    else if (sec >= 60) snprintf(s, size, "%u 分后重置", (unsigned)(sec / 60));
    else snprintf(s, size, "即将重置");
}

static const char *source_status(const provider_t *p)
{
    if (data.state == UNPAIRED) return "等待连接";
    if (data.state == WAIT_WIFI) return "等待网络";
    if (data.state == CONNECTING) return "连接中";
    if (data.state == OFFLINE) return "已离线";
    if (data.state == BAD_REPLY) return "数据异常";
    if (p->state == MISSING) return "未配置";
    if (p->state == SOURCE_ERROR) return "采集失败";
    if (!source_fresh(p, data.board.now)) return "已过期";
    return NULL;
}

static const char *explanation(const provider_t *p, int i)
{
    if (data.state == UNPAIRED) {
        static const char *steps[] = {
            "1   连接无线网络\n\n点右上角的 Wi-Fi 图标，\n让屏幕和电脑连接同一网络。",
            "2   启动电脑助手\n\n在电脑上运行配套助手，\n开启局域网模式。",
            "3   选择电脑\n\n点“连接”选择已发现的电脑，\n也可以先体验本地演示。"
        };
        return steps[i];
    }
    if (data.state == WAIT_WIFI) return "点击 Wi-Fi 图标设置网络";
    if (data.state == CONNECTING) return "正在等待电脑助手响应";
    if (data.state == OFFLINE) return "请检查电脑助手和网络\n连接恢复后将自动更新";
    if (data.state == BAD_REPLY) return "请确认地址和助手版本";
    if (p->state == STALE || (p->state == LIVE && !source_fresh(p, data.board.now)))
        return "等待新的用量数据";
    if (p->state == MISSING || p->state == SOURCE_ERROR)
        return p->message[0] ? p->message : "请检查电脑助手的数据源";
    return p->message;
}

static void make_row(lv_obj_t *root, row_t *r, int y)
{
    r->line = box(root, 15, y, 241, 54, 0, PANEL);
    r->key = label(r->line, 0, 1, 106, LEFT, SMALL, MUTED, "");
    r->value = label(r->line, 106, -2, 135, RIGHT, CN, TEXT, "");
    // Numeric labels may include Chinese units in custom data sources.
    r->bar = box(r->line, 0, 24, 241, 5, 3, TRACK);
    r->fill = box(r->bar, 0, 0, 1, 5, 3, GREEN);
    r->hint = label(r->line, 0, 33, 241, LEFT, SMALL, DIM, "");
    r->length = -1;
}

static void update_row(row_t *r, const meter_t *m, uint32_t accent)
{
    show(r->line, m != NULL);
    if (!m) return;
    char s[80];
    bool current = meter_current(m, data.board.now);
    text(r->key, m->label);
    if (!current) strcpy(s, "--");
    else if (m->value[0]) strcpy(s, m->value);
    else snprintf(s, sizeof(s), "剩 %d%%", 100 - m->used);
    bool custom = m->value[0] && strspn(s, " 0123456789+-.,%$/") != strlen(s);
    const lv_font_t *font = !m->value[0] ? CN : custom ? SMALL : &lv_font_montserrat_16;
    if (lv_obj_get_style_text_font(r->value, 0) != font) {
        lv_obj_set_style_text_font(r->value, font, 0);
        lv_obj_set_y(r->value, font == CN ? -2 : 1);
    }
    text(r->value, s);
    ink(r->value, current && m->used >= 80 ? AMBER : TEXT);
    bool bar = current && m->used >= 0;
    show(r->bar, bar);
    if (bar) {
        int width = (241 * (100 - m->used) + 50) / 100;
        if (width != r->length) {
            r->length = width;
            show(r->fill, width > 0);
            lv_obj_set_width(r->fill, width);
        }
        paint(r->fill, m->used >= 80 ? AMBER : accent);
    }
    if (!current) strcpy(s, "已重置，等待新数据");
    else if (m->reset) duration(s, sizeof(s), m->reset - data.board.now);
    else strcpy(s, "");
    text(r->hint, s);
}

static void open_detail(lv_event_t *event);

static void make_card(lv_obj_t *parent, int i)
{
    card_t *v = &cards[i];
    lv_obj_t *root = box(parent, 10 + 281 * i, 72, 271, 399, 20, PANEL);
    lv_obj_set_style_outline_width(root, 1, 0);
    lv_obj_set_style_outline_color(root, lv_color_hex(EDGE), 0);
    clickable(root, open_detail, i);
    label(root, 16, 12, 157, LEFT, &lv_font_montserrat_22, TEXT, names[i]);
    v->plan = label(root, 16, 41, 238, LEFT, SMALL, MUTED, "");
    lv_obj_t *badge = box(root, 168, 13, 90, 25, 13, BG);
    v->age_dot = box(badge, 8, 10, 6, 6, 3, GREEN);
    v->age = label(badge, 15, 4, 72, MID, SMALL, MUTED, "");
    v->arc = lv_arc_create(root);
    lv_obj_remove_style_all(v->arc);
    lv_obj_remove_flag(v->arc, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_size(v->arc, 154, 154);
    lv_obj_set_pos(v->arc, 58, 68);
    lv_arc_set_rotation(v->arc, 270);
    lv_arc_set_bg_angles(v->arc, 0, 360);
    lv_arc_set_range(v->arc, 0, 100);
    lv_obj_set_style_arc_width(v->arc, 11, 0);
    lv_obj_set_style_arc_width(v->arc, 11, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(v->arc, true, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(v->arc, lv_color_hex(TRACK), 0);
    lv_obj_set_style_arc_color(v->arc, lv_color_hex(accents[i]), LV_PART_INDICATOR);
    v->remaining = -2;
    v->percent = label(root, 70, 108, 131, MID, &lv_font_montserrat_40, TEXT, "");
    v->caption = label(root, 73, 163, 125, MID, SMALL, MUTED, "");
    for (int j = 0; j < 3; ++j) make_row(root, &v->rows[j], 231 + 56 * j);
    v->note = label(root, 16, 230, 239, LEFT, SMALL, MUTED, "");
    lv_label_set_long_mode(v->note, LV_LABEL_LONG_WRAP);
    lv_obj_set_style_text_line_space(v->note, 5, 0);
    lv_obj_set_height(v->note, 150);
}

static void update_card(int i)
{
    card_t *v = &cards[i];
    const provider_t *p = &data.board.providers[i];
    const char *status = source_status(p);
    uint32_t now = data.board.now;
    char s[128];
    if (status) snprintf(s, sizeof(s), "%s", status);
    else if (now - p->updated < 60) strcpy(s, "刚刚");
    else snprintf(s, sizeof(s), "%u 分钟前", (unsigned)((now - p->updated) / 60));
    text(v->age, s);
    paint(v->age_dot, status ? DIM : GREEN);
    text(v->plan, p->plan[0] ? p->plan : "AI 额度");
    const meter_t *m = !status ? &p->meters[0] : NULL;
    bool active = m && meter_current(m, now);
    int remaining = active && m->used >= 0 ? 100 - m->used : -1;
    if (remaining != v->remaining) {
        v->remaining = remaining;
        lv_arc_set_value(v->arc, remaining < 0 ? 0 : remaining);
        lv_obj_set_style_arc_opa(v->arc, remaining > 0 ? LV_OPA_COVER : LV_OPA_TRANSP, LV_PART_INDICATOR);
        if (remaining >= 0) snprintf(s, sizeof(s), "%d%%", remaining);
        else strcpy(s, "--");
        text(v->percent, s);
    }
    if (status) snprintf(s, sizeof(s), "%s", status);
    else if (!active) strcpy(s, "等待更新");
    else if (remaining < 0) strcpy(s, "无百分比");
    else snprintf(s, sizeof(s), "%s剩余", m->label);
    text(v->caption, s);
    int count = status ? 0 : p->count;
    for (int j = 0; j < 3; ++j) {
        uint32_t color = i == 1 && j == 1 ? 0xf18a54 : accents[i];
        update_row(&v->rows[j], j < count ? &p->meters[j] : NULL, color);
    }
    show(v->note, count < 3);
    if (count < 3) {
        int y = 234 + count * 56;
        if (lv_obj_get_y(v->note) != y) {
            lv_obj_set_y(v->note, y);
            lv_obj_set_height(v->note, 390 - y);
        }
        text(v->note, explanation(p, i));
    }
}

static void update_details(void)
{
    const provider_t *p = &data.board.providers[selected];
    const char *status = source_status(p);
    char buf[240];
    snprintf(buf, sizeof(buf), "%s    %s", data.board.host, p->plan);
    text(details_plan, buf);
    if (status) snprintf(buf, sizeof(buf), "%s", status);
    else snprintf(buf, sizeof(buf), "%s数据   更新于 %u 秒前", data.board.demo ? "演示" : "助手",
                  (unsigned)(data.board.now - p->updated));
    text(details_age, buf);
    text(details_info, explanation(p, selected));
    for (int i = 0; i < 3; ++i) {
        const meter_t *m = &p->meters[i];
        show(details_rows[i], !status && i < p->count);
        if (status || i >= p->count) continue;
        if (!meter_current(m, data.board.now)) {
            snprintf(buf, sizeof(buf), "%s    已重置，等待新数据", m->label);
        } else {
            char countdown[64] = "", percentage[48] = "";
            if (m->reset) duration(countdown, sizeof(countdown), m->reset - data.board.now);
            if (m->used >= 0) snprintf(percentage, sizeof(percentage), "已用 %d%%   剩余 %d%%", m->used, 100 - m->used);
            snprintf(buf, sizeof(buf), "%s    %s    %s    %s", m->label, m->value, percentage, countdown);
        }
        text(details_rows[i], buf);
    }
}

static void update_connection(void)
{
    char buf[96];
    net_status(buf, sizeof(buf));
    text(net_label, buf);
    if (data.target.port)
        snprintf(buf, sizeof(buf), "%s:%u%s", data.target.ip, data.target.port, data.saving_failed ? "  未保存" : "");
    else strcpy(buf, data.saving_failed ? "清除失败，重启后可能恢复" : "尚未选择电脑");
    text(target_label, buf);
    offered = data.candidate;
    if (offered.port) snprintf(buf, sizeof(buf), "%s:%u", offered.ip, offered.port);
    else strcpy(buf, "运行助手并开启 --lan");
    text(candidate_ip, buf);
    text(choose, offered.port ? "连接发现的电脑" : "等待电脑广播");
    paint(lv_obj_get_parent(choose), offered.port ? TEXT : EDGE);
    ink(choose, offered.port ? BG : MUTED);
    text(candidate, offered.port ? data.candidate_host : "等待发现电脑");
    text(demo_action, data.state == LOCAL_DEMO ? "退出本地演示" : "本地演示");
}

static void tick(lv_timer_t *timer)
{
    (void)timer;
    client_read(&data);
    if (refreshing && lv_tick_elaps(refresh_tick) >= 2000) {
        refreshing = false;
        text(refresh_label, "刷新");
    }
    char buf[120];
    switch (data.state) {
    case SYNCED: snprintf(buf, sizeof(buf), "%s  已同步", data.board.host); break;
    case LOCAL_DEMO: strcpy(buf, "本地演示  ·  模拟数据"); break;
    case WAIT_WIFI: strcpy(buf, "等待 Wi-Fi 连接"); break;
    case CONNECTING: strcpy(buf, "正在连接电脑助手"); break;
    case OFFLINE: strcpy(buf, "电脑已离线，正在重连"); break;
    case BAD_REPLY: strcpy(buf, "助手数据异常，正在重试"); break;
    default: strcpy(buf, "点“连接”选择电脑或体验演示"); break;
    }
    text(headline, buf);
    show(demo_badge, data.board.demo);
    paint(status_dot, data.state == SYNCED ? GREEN : data.state == LOCAL_DEMO ? BLUE : AMBER);
    ink(wifi_icon, net_connected() ? GREEN : DIM);
    for (int i = 0; i < 3; ++i) update_card(i);
    if (connection) update_connection();
    if (details) update_details();
}

static void close_overlay(lv_event_t *event)
{
    (void)event;
    if (details) lv_obj_delete_async(details);
    if (connection) lv_obj_delete_async(connection);
    connection = details = NULL;
    tick(NULL);
}

static lv_obj_t *overlay(const char *title)
{
    lv_obj_t *root = box(lv_layer_top(), 0, 0, BOARD_WIDTH, BOARD_HEIGHT, 0, BG);
    lv_obj_add_flag(root, LV_OBJ_FLAG_CLICKABLE);
    label(root, 26, 28, 330, LEFT, CN, TEXT, title);
    button(root, 738, 17, 98, 48, "返回", CN, false, close_overlay, 0);
    return root;
}

static void open_detail(lv_event_t *event)
{
    selected = (int)(intptr_t)lv_event_get_user_data(event);
    details = overlay(names[selected]);
    details_plan = label(details, 170, 30, 535, LEFT, SMALL, MUTED, "");
    details_age = label(details, 26, 82, 790, LEFT, CN, accents[selected], "");
    for (int i = 0; i < 3; ++i) {
        lv_obj_t *row = box(details, 22, 129 + 79 * i, 810, 70, 15, PANEL);
        details_rows[i] = label(row, 15, 10, 780, LEFT, CN, TEXT, "");
        lv_label_set_long_mode(details_rows[i], LV_LABEL_LONG_WRAP);
        lv_obj_set_height(details_rows[i], 52);
    }
    details_info = label(details, 32, 383, 790, LEFT, CN, MUTED, "");
    lv_label_set_long_mode(details_info, LV_LABEL_LONG_WRAP);
    lv_obj_set_height(details_info, 88);
    update_details();
}

static void key(lv_event_t *event)
{
    int c = (int)(intptr_t)lv_event_get_user_data(event);
    size_t n = strlen(input);
    if (c == -1) input[0] = 0;
    else if (!c && n) input[n - 1] = 0;
    else if (c > 0 && n + 1 < sizeof(input)) {
        input[n] = (char)c;
        input[n + 1] = 0;
    }
    text(address, input[0] ? input : "192.168.1.10:8765");
    ink(address, input[0] ? TEXT : DIM);
    text(hint, "手动输入电脑 IP，可省略端口 8765");
    ink(hint, MUTED);
}

enum { DEMO, CHOOSE, FORGET, MANUAL };
static void select_action(lv_event_t *event)
{
    switch ((intptr_t)lv_event_get_user_data(event)) {
    case DEMO: client_demo(data.state != LOCAL_DEMO); break;
    case CHOOSE:
        if (!offered.port) return;
        client_connect(&offered);
        break;
    case FORGET: client_connect(NULL); break;
    case MANUAL: {
        endpoint_t target;
        if (!parse_endpoint(input, &target)) {
            text(hint, "请输入有效的私网 IPv4 地址和端口");
            ink(hint, AMBER);
            return;
        }
        client_connect(&target);
        break;
    }
    }
    close_overlay(NULL);
}

static void open_connection(lv_event_t *event)
{
    (void)event;
    connection = overlay("连接电脑助手");
    net_label = label(connection, 200, 31, 510, LEFT, SMALL, MUTED, "");
    lv_obj_t *root = box(connection, 18, 80, 345, 380, 20, PANEL);
    label(root, 19, 18, 300, LEFT, SMALL, DIM, "当前电脑");
    target_label = label(root, 19, 45, 305, LEFT, CN, TEXT, "");
    label(root, 19, 93, 300, LEFT, SMALL, DIM, "局域网发现");
    candidate = label(root, 19, 118, 306, LEFT, CN, TEXT, "");
    candidate_ip = label(root, 19, 150, 300, LEFT, SMALL, MUTED, "");
    choose = button(root, 16, 180, 313, 50, "连接发现的电脑", CN, true, select_action, CHOOSE);
    demo_action = button(root, 16, 249, 313, 52, "本地演示", CN, false, select_action, DEMO);
    lv_obj_t *forget = button(root, 16, 316, 313, 52, "清除电脑连接", CN, false, select_action, FORGET);
    ink(forget, AMBER);
    input[0] = 0;
    hint = label(connection, 408, 65, 325, LEFT, SMALL, MUTED, "手动输入电脑 IP，可省略端口 8765");
    address = button(connection, 409, 91, 337, 53, "192.168.1.10:8765", &lv_font_montserrat_20, false, key, -1);
    ink(address, DIM);
    button(connection, 753, 91, 78, 53, LV_SYMBOL_BACKSPACE, &lv_font_montserrat_20, false, key, 0);
    for (int i = 0; i < 12; ++i) {
        char name[] = {"123456789.0:"[i], 0};
        button(connection, 410 + 115 * (i % 3), 159 + 61 * (i / 3), 104, 52,
               name, &lv_font_montserrat_22, false, key, name[0]);
    }
    button(connection, 410, 405, 104, 52, "清空", CN, false, key, -1);
    button(connection, 525, 405, 305, 52, "手动连接", CN, true, select_action, MANUAL);
    update_connection();
}

static void refresh(lv_event_t *event)
{
    if (data.state == UNPAIRED) { open_connection(event); return; }
    if (data.state == WAIT_WIFI) { net_wifi_open(); return; }
    if (refreshing) return;
    refreshing = true;
    refresh_tick = lv_tick_get();
    text(refresh_label, data.state == LOCAL_DEMO ? "演示" : "刷新中");
    client_refresh();
}

static void wifi(lv_event_t *event)
{
    (void)event;
    net_wifi_open();
}

static void wake(lv_event_t *event)
{
    (void)event;
    board_backlight(true);
    lv_obj_delete_async(sleep_layer);
    sleep_layer = NULL;
}

static void sleep_display(lv_event_t *event)
{
    (void)event;
    sleep_layer = box(lv_layer_top(), 0, 0, BOARD_WIDTH, BOARD_HEIGHT, 0, 0);
    lv_obj_add_flag(sleep_layer, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(sleep_layer, wake, LV_EVENT_CLICKED, NULL);
    board_backlight(false);
}

void ui_start(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(BG), 0);
    lv_obj_remove_flag(screen, LV_OBJ_FLAG_SCROLLABLE);
    label(screen, 20, 9, 90, LEFT, CN, TEXT, "AI 额度");
    demo_badge = box(screen, 108, 10, 52, 24, 8, 0x40331b);
    label(demo_badge, 0, 3, 52, MID, SMALL, AMBER, "演示");
    status_dot = box(screen, 21, 48, 8, 8, 4, GREEN);
    headline = label(screen, 37, 43, 450, LEFT, SMALL, MUTED, "");
    refresh_label = button(screen, 505, 12, 90, 48, "刷新", CN, true, refresh, 0);
    button(screen, 604, 12, 81, 48, "连接", CN, false, open_connection, 0);
    wifi_icon = button(screen, 695, 12, 65, 48, LV_SYMBOL_WIFI, &lv_font_montserrat_20, false, wifi, 0);
    button(screen, 770, 12, 68, 48, LV_SYMBOL_POWER, &lv_font_montserrat_20, false, sleep_display, 0);
    for (int i = 0; i < 3; ++i) make_card(screen, i);
    tick(NULL);
    lv_timer_create(tick, 500, NULL);
}
