// Host-side checks compiled with the same quota.c and cJSON as the board.
#define _POSIX_C_SOURCE 200809L
#include "quota.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void endpoints(void)
{
    endpoint_t ep;
    assert(parse_endpoint("192.168.123.254", &ep));
    assert(!strcmp(ep.ip, "192.168.123.254") && ep.port == QUOTA_PORT);
    assert(parse_endpoint("172.16.1.1:1", &ep) && ep.port == 1);
    assert(parse_endpoint("172.31.254.23:65535", &ep) && ep.port == 65535);
    assert(parse_endpoint("10.0.0.1:9000", &ep) && !strcmp(ep.ip, "10.0.0.1") && ep.port == 9000);
    const char *bad[] = {
        "", "localhost", "127.0.0.1", "172.15.0.1", "172.32.0.1", "192.169.0.1",
        "192.168.0.256", "192.168.01.1", "10.0.1", "10.0.0.1:", "10.0.0.1:0",
        "10.0.0.1:080", "10.0.0.1:65536", "10.0.0.1:80/", " 10.0.0.1", NULL
    };
    for (int i = 0; bad[i]; ++i) assert(!parse_endpoint(bad[i], &ep));
}

static void discovery(const char *data, size_t size)
{
    char host[32];
    uint16_t port;
    assert(parse_beacon(data, size, &port, host));
    assert(port == QUOTA_PORT && !strcmp(host, "WORK-PC"));
    const char max[] = "P4-AIQ/1 65535 01234567890123456789012345678._";
    assert(parse_beacon(max, sizeof(max) - 1, &port, host));
    assert(port == 65535 && strlen(host) == 31);
    assert(!parse_beacon(max, sizeof(max), &port, host));
    const char *bad[] = {
        "", "P4-AIQ/2 8765 PC", "P4-AIQ/1 0 PC", "P4-AIQ/1 65536 PC",
        "P4-AIQ/1 8765 ", "P4-AIQ/1 8765 A B", "P4-AIQ/1 8765 PC/",
        "P4-AIQ/1 8765 01234567890123456789012345678901", NULL
    };
    for (int i = 0; bad[i]; ++i)
        assert(!parse_beacon(bad[i], strlen(bad[i]), &port, host));
}

static void check_demo(const char *data, size_t size)
{
    snapshot_t board, sample;
    quota_demo(&sample);
    assert(parse_board(data, size, &board));
    assert(board.demo && !strcmp(board.host, "WORK-PC"));
    for (int i = 0; i < 3; ++i) {
        const provider_t *p = &board.providers[i], *ref = &sample.providers[i];
        assert(source_fresh(p, board.now) && p->count == ref->count);
        assert(!strcmp(p->plan, ref->plan) && !strcmp(p->message, ref->message));
        for (int k = 0; k < p->count; ++k) {
            const meter_t *m = &p->meters[k], *r = &ref->meters[k];
            assert(meter_current(m, board.now));
            assert(m->used == r->used && !strcmp(m->label, r->label) && !strcmp(m->value, r->value));
        }
    }
    const provider_t *p = &board.providers[0];
    assert(!source_fresh(p, p->updated - 1));
    assert(source_fresh(p, p->updated + 600));
    assert(!source_fresh(p, p->updated + 601));
    meter_t m = p->meters[0];
    assert(meter_current(&m, m.reset - 1) && !meter_current(&m, m.reset));
    m.reset = 0;
    assert(meter_current(&m, UINT32_MAX));

    char padded[BOARD_MAX_BYTES + 1];
    assert(size < sizeof(padded));
    memcpy(padded, data, size);
    memset(padded + size, ' ', sizeof(padded) - size);
    assert(parse_board(padded, BOARD_MAX_BYTES, &board));
    assert(!parse_board(padded, sizeof(padded), &board));
    assert(!parse_board(data, 0, &board));
    assert(!parse_board(data, size - 1, &board));
}

static void check_states(const char *data, size_t size)
{
    snapshot_t board;
    assert(parse_board(data, size, &board));
    assert(!board.demo);
    assert(board.providers[0].state == MISSING);
    assert(board.providers[1].state == SOURCE_ERROR);
    assert(board.providers[2].state == STALE);
    assert(board.providers[2].updated == board.now - 601);
    for (int i = 0; i < 3; ++i) assert(!source_fresh(&board.providers[i], board.now));
}

int main(void)
{
    endpoints();
    // Framed by test/protocol.sh. getline returns the byte count even for
    // records with embedded NULs, matching the firmware's explicit lengths.
    char *line = NULL;
    size_t capacity = 0;
    ssize_t len;
    unsigned count = 0;
    while ((len = getline(&line, &capacity, stdin)) >= 0) {
        assert(len > 0 && line[len - 1] == '\n');
        size_t size = (size_t)len - 1;
        if (count == 0) {
            discovery(line, size);
        } else if (count <= 2) {
            check_demo(line, size);
        } else if (count == 3) {
            check_states(line, size);
        } else {
            snapshot_t board;
            if (parse_board(line, size, &board)) {
                fprintf(stderr, "Unexpectedly accepted invalid snapshot %u\n", count - 3);
                free(line);
                return 1;
            }
        }
        ++count;
    }
    free(line);
    assert(!ferror(stdin) && count > 4);
    printf("PASS: endpoint, discovery, /board, /refresh, freshness, states, %u invalid snapshots\n",
           count - 4);
    return 0;
}
