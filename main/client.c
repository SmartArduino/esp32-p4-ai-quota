#include "client.h"
#include "net.h"
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "esp_http_client.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include "nvs.h"

static SemaphoreHandle_t lock;
static client_view_t view;
static bool dirty, refresh;
static unsigned generation;
static uint32_t network;
static int64_t received, discovered;

static int64_t seconds(void)
{
    return esp_timer_get_time() / 1000000;
}

static void load_target(void)
{
    nvs_handle_t h;
    if (nvs_open("quota_host", NVS_READONLY, &h) != ESP_OK) return;
    char text[24];
    size_t length = sizeof(text);
    if (nvs_get_str(h, "target", text, &length) == ESP_OK && parse_endpoint(text, &view.target))
        view.state = WAIT_WIFI;
    nvs_close(h);
}

static bool save_target(const endpoint_t *target)
{
    nvs_handle_t h;
    if (nvs_open("quota_host", NVS_READWRITE, &h) != ESP_OK) return false;
    char text[24];
    snprintf(text, sizeof(text), "%s:%u", target->ip, target->port);
    esp_err_t err = target->port ? nvs_set_str(h, "target", text) : nvs_erase_key(h, "target");
    bool ok = (err == ESP_OK || err == ESP_ERR_NVS_NOT_FOUND) && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}

// The UI never waits for network I/O. A reply to a previous selection cannot
// replace the current display, even when switching back to the same address.
void client_connect(const endpoint_t *target)
{
    xSemaphoreTake(lock, portMAX_DELAY);
    view.target = target ? *target : (endpoint_t){0};
    view.state = target ? CONNECTING : UNPAIRED;
    view.saving_failed = false;
    memset(&view.board, 0, sizeof(view.board));
    dirty = true;
    refresh = false;
    ++generation;
    xSemaphoreGive(lock);
}

void client_demo(bool enable)
{
    xSemaphoreTake(lock, portMAX_DELAY);
    view.state = enable ? LOCAL_DEMO : view.target.port ? CONNECTING : UNPAIRED;
    memset(&view.board, 0, sizeof(view.board));
    if (enable) quota_demo(&view.board);
    refresh = false;
    ++generation;
    xSemaphoreGive(lock);
}

void client_refresh(void)
{
    xSemaphoreTake(lock, portMAX_DELAY);
    if (view.state != LOCAL_DEMO && view.target.port) refresh = true;
    xSemaphoreGive(lock);
}

void client_read(client_view_t *out)
{
    uint32_t current = net_connection_id();
    xSemaphoreTake(lock, portMAX_DELAY);
    *out = view;
    int64_t now = seconds();
    if (!current || current != network || now - discovered >= 16) out->candidate.port = 0;
    if (out->state != LOCAL_DEMO && out->target.port) {
        if (!current) out->state = WAIT_WIFI;
        else if (current != network) out->state = CONNECTING;
    }
    if (out->state == SYNCED) {
        uint64_t projected = (uint64_t)out->board.now + (now - received);
        if (now - received > 20 || projected > UINT32_MAX) out->state = OFFLINE;
        else out->board.now = (uint32_t)projected;
    }
    if (out->state != SYNCED && out->state != LOCAL_DEMO) memset(&out->board, 0, sizeof(out->board));
    xSemaphoreGive(lock);
}

static int listen_udp(void)
{
    int fd = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(QUOTA_DISCOVERY)};
    if (fd >= 0 && bind(fd, (struct sockaddr *)&addr, sizeof(addr))) {
        close(fd);
        return -1;
    }
    return fd;
}

static void discover(int fd)
{
    char buf[64], host[32], ip[16];
    struct sockaddr_in peer;
    socklen_t size = sizeof(peer);
    int n = recvfrom(fd, buf, sizeof(buf), MSG_DONTWAIT, (struct sockaddr *)&peer, &size);
    uint16_t port;
    if (n <= 0 || !parse_beacon(buf, n, &port, host)) return;
    esp_netif_ip_info_t info;
    esp_netif_t *sta = esp_netif_get_handle_from_ifkey("WIFI_STA_DEF");
    if (!sta || esp_netif_get_ip_info(sta, &info) != ESP_OK || !info.netmask.addr ||
        (info.netmask.addr & (peer.sin_addr.s_addr ^ info.ip.addr))) return;
    endpoint_t candidate;
    if (!inet_ntop(AF_INET, &peer.sin_addr, ip, sizeof(ip)) || !parse_endpoint(ip, &candidate)) return;
    candidate.port = port;
    xSemaphoreTake(lock, portMAX_DELAY);
    view.candidate = candidate;
    strcpy(view.candidate_host, host);
    discovered = seconds();
    xSemaphoreGive(lock);
}

static link_state_t fetch(const endpoint_t *target, bool request, snapshot_t *result)
{
    static char data[BOARD_MAX_BYTES + 1];
    esp_http_client_config_t config = {
        .host = target->ip, .port = target->port, .path = request ? "/refresh" : "/board",
        .transport_type = HTTP_TRANSPORT_OVER_TCP, .timeout_ms = 3000,
        .disable_auto_redirect = true, .buffer_size = 1024,
    };
    esp_http_client_handle_t http = esp_http_client_init(&config);
    if (!http) return OFFLINE;
    link_state_t state = OFFLINE;
    if (esp_http_client_open(http, 0) == ESP_OK) {
        int64_t len = esp_http_client_fetch_headers(http);
        if (len >= 0) state = BAD_REPLY;
        if (esp_http_client_get_status_code(http) == 200 && len > 0 && len <= BOARD_MAX_BYTES) {
            int n = esp_http_client_read_response(http, data, (int)len);
            if (n != len) state = OFFLINE;
            else if (parse_board(data, n, result)) state = SYNCED;
        }
        esp_http_client_close(http);
    }
    esp_http_client_cleanup(http);
    return state;
}

static void worker(void *arg)
{
    (void)arg;
    static snapshot_t result;
    int fd = -1;
    int64_t next = 0, retry_udp = 0;
    unsigned previous = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(200));
        uint32_t current = net_connection_id();
        int64_t now = seconds();
        if (current != network) {
            // A Wi-Fi roaming or reconnect event can finish during an HTTP
            // request. Never reuse a socket, candidate or snapshot across it.
            xSemaphoreTake(lock, portMAX_DELAY);
            network = current;
            view.candidate.port = 0;
            if (view.target.port && view.state != LOCAL_DEMO)
                view.state = current ? CONNECTING : WAIT_WIFI;
            xSemaphoreGive(lock);
            if (fd >= 0) close(fd);
            fd = -1;
            next = retry_udp = 0;
        }
        if (current) {
            if (fd < 0 && now >= retry_udp) {
                fd = listen_udp();
                retry_udp = now + 5;
            }
            if (fd >= 0) discover(fd);
        }
        xSemaphoreTake(lock, portMAX_DELAY);
        endpoint_t target = view.target;
        unsigned epoch = generation;
        if (epoch != previous) next = 0;
        previous = epoch;
        bool save = dirty, request = refresh;
        dirty = false;
        bool active = view.state != LOCAL_DEMO && target.port;
        bool poll = active && current && (request || now >= next);
        if (poll) {
            refresh = false;
            if (view.state == WAIT_WIFI) view.state = CONNECTING;
        }
        xSemaphoreGive(lock);
        if (save) {
            bool ok = save_target(&target);
            xSemaphoreTake(lock, portMAX_DELAY);
            if (!dirty) view.saving_failed = !ok;
            xSemaphoreGive(lock);
        }
        if (!poll) continue;
        link_state_t state = fetch(&target, request, &result);
        xSemaphoreTake(lock, portMAX_DELAY);
        if (epoch == generation && current == net_connection_id()) {
            view.state = state;
            received = seconds();
            if (state == SYNCED) view.board = result;
            else memset(&view.board, 0, sizeof(view.board));
            next = received + (request ? 2 : state == SYNCED ? 10 : 5);
        }
        xSemaphoreGive(lock);
    }
}

bool client_start(void)
{
    load_target();
    lock = xSemaphoreCreateMutex();
    return lock && xTaskCreate(worker, "quota_client", 12288, NULL, 4, NULL) == pdPASS;
}
