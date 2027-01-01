#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BOARD_MAX_BYTES 4096
#define QUOTA_MAX_AGE 600
#define QUOTA_PORT 8765
#define QUOTA_DISCOVERY 8766

typedef struct {
    char label[40], value[48];
    int used;  // -1 means a text value with no percentage
    uint32_t reset;
} meter_t;

typedef enum { MISSING, LIVE, STALE, SOURCE_ERROR } source_state_t;
typedef struct {
    char plan[48], message[96];
    source_state_t state;
    uint32_t updated;
    int count;
    meter_t meters[3];
} provider_t;

typedef struct {
    char host[32];
    bool demo;
    uint32_t now;
    provider_t providers[3]; // OpenAI, Anthropic, Google
} snapshot_t;

typedef struct { char ip[16]; uint16_t port; } endpoint_t;

bool parse_endpoint(const char *text, endpoint_t *out);
bool parse_beacon(const char *text, size_t length, uint16_t *port, char host[32]);
bool parse_board(const char *data, size_t length, snapshot_t *out);
bool source_fresh(const provider_t *p, uint32_t now);
bool meter_current(const meter_t *m, uint32_t now);
void quota_demo(snapshot_t *out);
