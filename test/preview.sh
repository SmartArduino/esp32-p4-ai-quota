#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# Linux/WSL with strlcpy (glibc 2.38+), Python 3, gcc, cmake, ninja-build and libpng-dev.
# Run idf.py reconfigure on the project first to resolve LVGL.
idf=${1:-${IDF_PATH:-}}
if [[ $idf == ?:* ]]; then idf=$(wslpath -u "$idf"); fi
json="$idf/components/json/cJSON"
if [[ ! -f $json/cJSON.c ]]; then
    echo 'Set IDF_PATH or pass the ESP-IDF directory to bash test/preview.sh.' >&2
    exit 1
fi
cache="${XDG_CACHE_HOME:-$HOME/.cache}/aiquota-lvgl-9.2.2"
lib="$cache/build/lib/liblvgl.a"
if [[ ! -f $lib ]] || ! cmp -s test/lv_conf.h "$cache/lv_conf.h"; then
    bash test/prepare_lvgl.sh
fi
mkdir -p docs logs
exe=$(mktemp "$cache/preview.XXXXXXXX")
trap 'rm -f -- "$exe"' EXIT
"${CC:-gcc}" -std=c11 -D_GNU_SOURCE -Wall -Wextra -Werror -O1 \
    -DLV_CONF_INCLUDE_SIMPLE -DLV_LVGL_H_INCLUDE_SIMPLE \
    -Imain -Itest/include -I"$json" -I"$cache/lvgl" -I"$cache" \
    test/preview.c main/ui.c main/wifi_ui.c main/quota.c main/font_cn.c main/font_small.c \
    "$json/cJSON.c" "$lib" -lm -lpng -o "$exe"
python3 agent/ai_quota_agent.py --demo --once | TZ=CST-8 "$exe"
