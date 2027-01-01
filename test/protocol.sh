#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Linux/WSL, Python 3.10+, GCC and ESP-IDF 5.5.3 with its cJSON submodule.
idf=${1:-${IDF_PATH:-}}
if [[ $idf == ?:* ]]; then idf=$(wslpath -u "$idf"); fi
json="$idf/components/json/cJSON"
if [[ ! -f $json/cJSON.c ]]; then
    echo 'Set IDF_PATH or pass the ESP-IDF directory to bash test/protocol.sh.' >&2
    exit 1
fi
exe=$(mktemp "${TMPDIR:-/tmp}/p4-protocol.XXXXXXXX")
trap 'rm -f -- "$exe"' EXIT
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -fno-omit-frame-pointer \
    -fsanitize=address,undefined -fno-sanitize-recover=all -no-pie \
    -Imain -I"$json" test/protocol.c main/quota.c "$json/cJSON.c" -lm -o "$exe"

# A real loopback server on an OS-assigned port. No accounts or LAN broadcasts.
python3 -B - <<'PY' | "$exe"
import http.client
import json
import sys
import threading
from agent import ai_quota_agent as agent

def send(blob):
    assert b"\n" not in blob
    sys.stdout.buffer.write(blob + b"\n")

send(agent.beacon(8765, "WORK-PC"))
cache = agent.Cache(agent.demo_providers, "WORK-PC", demo=True)
cache.refresh()
cache.thread.start()
with agent.Server(("127.0.0.1", 0), cache) as server:
    worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    worker.start()
    try:
        for path in ("/board", "/refresh"):
            client = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                client.request("GET", path)
                res = client.getresponse()
                body = res.read()
                assert res.status == 200 and len(body) == int(res.getheader("Content-Length"))
                send(body)
            finally:
                client.close()
    finally:
        cache.close()
        server.shutdown()
        worker.join()

now = 1_800_000_000
google = agent.demo_providers(now)[2]
google["updated"] = now - 601
send(agent.encode_board("WORK-PC", [google, {"id": "anthropic", "status": "error"}], now))

# Negative cases start with the actual HTTP response, altering only one field.
for original, invalid in (
    (b'"version":1', b'"version":2'),
    (b'"version":1', b'"version":1,"version":1'),
    (b'"demo":true', b'"demo":1'),
    (b'WORK-PC', b'X' * 32),
    (b'WORK-PC', b'PC 1'),
    (b'"id":"openai"', b'"id":"google"'),
    (b'"id":"google"', b'"id":"unknown"'),
    (b'"status":"live"', b'"status":"unknown"'),
    (b'"used":34', b'"used":101'),
    (b'"used":34', b'"used":-2'),
    (b'"used":34', b'"used":-1'),
    (b'"used":34', b'"used":1.5'),
    (b'ChatGPT Plus', b'X' * 48),
    (b'ChatGPT Plus', b'X\x00Y'),
    (b'ChatGPT Plus', br'X\u0000Y'),
    (b'ChatGPT Plus', br'X\nY'),
    (b'ChatGPT Plus', b'\xff'),
):
    assert original in body
    send(body.replace(original, invalid, 1))
send(body + b'{}')
send(b'{"nested":[[[[[[0]]]]]],' + body[1:])

for case in ("missing", "count", "updated", "reset", "label", "empty"):
    obj = json.loads(body)
    card = obj["providers"][0]
    meter = card["meters"][0]
    if case == "missing":
        obj["providers"].pop()
    elif case == "count":
        card["meters"].append(meter)
    elif case == "updated":
        card["updated"] = obj["now"] + 1
    elif case == "reset":
        meter["reset"] = 2**32
    elif case == "label":
        meter["label"] = "中" * 14
    elif case == "empty":
        card["meters"].clear()
    send(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
PY
