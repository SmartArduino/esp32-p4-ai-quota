#pragma once
#include "quota.h"

typedef enum { UNPAIRED, WAIT_WIFI, CONNECTING, SYNCED, OFFLINE, BAD_REPLY, LOCAL_DEMO } link_state_t;
typedef struct {
    endpoint_t target, candidate;
    char candidate_host[32];
    link_state_t state;
    bool saving_failed;
    snapshot_t board; // now is advanced using the local monotonic clock
} client_view_t;

bool client_start(void);
void client_read(client_view_t *view);
void client_connect(const endpoint_t *target); // NULL forgets the saved host
void client_demo(bool enable);
void client_refresh(void);
