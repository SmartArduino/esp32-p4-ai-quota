#include "quota.h"
#include <string.h>
#include "cJSON.h"

static bool number(const char **p, unsigned limit, unsigned *out)
{
    const char *s = *p;
    if (*s < '0' || *s > '9') return false;
    unsigned n = 0;
    do {
        n = n * 10 + *s++ - '0';
        if (n > limit) return false;
    } while (*s >= '0' && *s <= '9');
    if (s - *p > 1 && **p == '0') return false;
    *out = n;
    *p = s;
    return true;
}

bool parse_endpoint(const char *text, endpoint_t *out)
{
    const char *p = text;
    unsigned ip[4], port = QUOTA_PORT;
    for (int i = 0; i < 4; ++i) {
        if (!number(&p, 255, &ip[i])) return false;
        if (i < 3 && *p++ != '.') return false;
    }
    // Limit manual entries and UDP candidates to literal RFC1918 addresses.
    if (ip[0] != 10 && !(ip[0] == 172 && ip[1] >= 16 && ip[1] <= 31) &&
        !(ip[0] == 192 && ip[1] == 168)) return false;
    size_t len = p - text;
    if (*p == ':') {
        ++p;
        if (!number(&p, 65535, &port) || !port) return false;
    }
    if (*p) return false;
    memcpy(out->ip, text, len);
    out->ip[len] = 0;
    out->port = port;
    return true;
}

static bool valid_host(const char *s)
{
    size_t n = strlen(s);
    return n > 0 && n < 32 &&
        strspn(s, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-") == n;
}

bool parse_beacon(const char *text, size_t length, uint16_t *port, char host[32])
{
    char buf[48];
    if (!length || length >= sizeof(buf) || memchr(text, 0, length)) return false;
    memcpy(buf, text, length);
    buf[length] = 0;
    const char prefix[] = "P4-AIQ/1 ";
    if (strncmp(buf, prefix, sizeof(prefix) - 1)) return false;
    const char *p = buf + sizeof(prefix) - 1;
    unsigned n;
    if (!number(&p, 65535, &n) || !n || *p++ != ' ' || !valid_host(p)) return false;
    strcpy(host, p);
    *port = n;
    return true;
}

// Limit nesting before entering the recursive JSON parser. No embedded NULs
// or invalid UTF-8 may reach LVGL. The companion emits UTF-8 directly.
static bool bounded_json(const char *data, size_t len)
{
    bool quoted = false;
    int depth = 0;
    for (size_t i = 0; i < len; ++i) {
        unsigned char b = data[i];
        if (!b) return false;
        if (b >= 128) {
            if (b < 0xc2 || b > 0xf4) return false;
            unsigned k = b < 0xe0 ? 1 : b < 0xf0 ? 2 : 3;
            if (i + k >= len) return false;
            unsigned char next = data[i + 1];
            if ((b == 0xe0 && next < 0xa0) || (b == 0xed && next >= 0xa0) ||
                (b == 0xf0 && next < 0x90) || (b == 0xf4 && next >= 0x90)) return false;
            while (k--) if ((data[++i] & 0xc0) != 0x80) return false;
        } else if (quoted && b == '\\') {
            if (++i >= len || (data[i] == 'u' && i + 4 < len && !memcmp(data + i + 1, "0000", 4)))
                return false;
        } else if (b == '"') {
            quoted = !quoted;
        } else if (!quoted && (b == '[' || b == '{')) {
            if (++depth > 6) return false;
        } else if (!quoted && (b == ']' || b == '}')) {
            if (--depth < 0) return false;
        }
    }
    return !quoted && !depth;
}

static const cJSON *field(const cJSON *obj, const char *key)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(obj, key);
    if (item) {
        for (const cJSON *p = item->next; p; p = p->next)
            if (!strcmp(p->string, key)) return NULL;
    }
    return item;
}

static bool copy_text(const cJSON *obj, const char *key, char *dst, size_t capacity)
{
    const cJSON *item = field(obj, key);
    if (!cJSON_IsString(item)) return false;
    const char *value = item->valuestring;
    if (strlen(value) >= capacity) return false;
    for (const unsigned char *p = (const unsigned char *)value; *p; ++p)
        if (*p < 32 || *p == 127) return false;
    strcpy(dst, value);
    return true;
}

static bool timestamp(const cJSON *obj, const char *key, uint32_t *out)
{
    const cJSON *item = field(obj, key);
    if (!cJSON_IsNumber(item)) return false;
    double v = item->valuedouble;
    if (!(v >= 0 && v <= UINT32_MAX) || v != (uint32_t)v) return false;
    *out = (uint32_t)v;
    return true;
}

static bool read_meter(const cJSON *obj, meter_t *m)
{
    if (!cJSON_IsObject(obj)) return false;
    const cJSON *u = field(obj, "used");
    if (!cJSON_IsNumber(u) || u->valuedouble != u->valueint || u->valueint < -1 || u->valueint > 100)
        return false;
    m->used = u->valueint;
    return copy_text(obj, "label", m->label, sizeof(m->label)) && m->label[0] &&
        copy_text(obj, "value", m->value, sizeof(m->value)) && (m->used >= 0 || m->value[0]) &&
        timestamp(obj, "reset", &m->reset);
}

static bool read_snapshot(const cJSON *obj, snapshot_t *out)
{
    if (!cJSON_IsObject(obj)) return false;
    const cJSON *list = field(obj, "providers"), *demo = field(obj, "demo");
    uint32_t version;
    if (!timestamp(obj, "version", &version) || version != 1 || !cJSON_IsBool(demo) ||
        !copy_text(obj, "host", out->host, sizeof(out->host)) || !valid_host(out->host) ||
        !timestamp(obj, "now", &out->now) || !out->now ||
        !cJSON_IsArray(list) || cJSON_GetArraySize(list) != 3) return false;
    out->demo = cJSON_IsTrue(demo);
    unsigned seen = 0;
    const cJSON *item;
    cJSON_ArrayForEach(item, list) {
        char id[16], status[12];
        if (!cJSON_IsObject(item) || !copy_text(item, "id", id, sizeof(id)) ||
            !copy_text(item, "status", status, sizeof(status))) return false;
        int index = !strcmp(id, "openai") ? 0 : !strcmp(id, "anthropic") ? 1 : !strcmp(id, "google") ? 2 : -1;
        if (index < 0 || (seen & (1u << index))) return false;
        seen |= 1u << index;
        provider_t *p = &out->providers[index];
        if (!strcmp(status, "live")) p->state = LIVE;
        else if (!strcmp(status, "missing")) p->state = MISSING;
        else if (!strcmp(status, "stale")) p->state = STALE;
        else if (!strcmp(status, "error")) p->state = SOURCE_ERROR;
        else return false;
        const cJSON *meters = field(item, "meters");
        if (!timestamp(item, "updated", &p->updated) || p->updated > out->now ||
            !copy_text(item, "plan", p->plan, sizeof(p->plan)) ||
            !copy_text(item, "message", p->message, sizeof(p->message)) ||
            !cJSON_IsArray(meters) || cJSON_GetArraySize(meters) > 3) return false;
        const cJSON *meter;
        cJSON_ArrayForEach(meter, meters) {
            if (!read_meter(meter, &p->meters[p->count++])) return false;
        }
        if ((p->state == LIVE || p->state == STALE) && (!p->updated || !p->count)) return false;
    }
    return true;
}

bool parse_board(const char *data, size_t length, snapshot_t *out)
{
    if (!length || length > BOARD_MAX_BYTES || !bounded_json(data, length)) return false;
    const char *end = NULL;
    cJSON *root = cJSON_ParseWithLengthOpts(data, length, &end, false);
    if (!root) return false;
    while (end < data + length && strchr(" \t\r\n", *end)) ++end;
    memset(out, 0, sizeof(*out));
    bool ok = end == data + length && read_snapshot(root, out);
    cJSON_Delete(root);
    return ok;
}

bool source_fresh(const provider_t *p, uint32_t now)
{
    return p->state == LIVE && p->updated && p->updated <= now && now - p->updated <= QUOTA_MAX_AGE;
}

bool meter_current(const meter_t *m, uint32_t now)
{
    return !m->reset || m->reset > now;
}

void quota_demo(snapshot_t *out)
{
    static const snapshot_t sample = {
        .host = "P4-A", .demo = true, .now = 1800000000,
        .providers = {
            {"ChatGPT Plus", "演示额度，API 预算为每月 50 美元", LIVE, 1799999880, 3,
             {{"5 小时窗口", "", 34, 1800011520}, {"每周", "", 61, 1800187200},
              {"本月 API 花费", "$12.40 / $50", 25, 1801900800}}},
            {"Claude Max", "演示额度，今日 API 花费 $4.75", LIVE, 1799999940, 3,
             {{"5 小时窗口", "", 87, 1800002880}, {"每周", "", 42, 1800432000},
              {"本月 API 花费", "$86.12", -1, 1801900800}}},
            {"Gemini API", "演示请求量，不含 Gemini App 订阅", LIVE, 1799999700, 1,
             {{"今日请求", "176 / 1000", 18, 1800029580}}},
        }
    };
    *out = sample;
}
