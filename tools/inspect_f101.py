"""Read-only metadata report for KSDIY F101S3 AI Quota 1.0.1.

Usage: python tools/inspect_f101.py [path_to_original_img]
Only a known public image is accepted. No boot code or scripts are executed.
"""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

IMAGE = "rtos_f101s3_43_ai_quota_bf0dca635f.img"
DIGEST = "bf0dca635f1392c5c0fd5c505d8e63398a5dc6efc14acfd951b8f364238b99ff"
SIZE = 12956672
SUMS = "https://ksdiy.top/f101/releases/2027-01-01/SHA256SUMS.txt"

# Report only the locations of predetermined functional markers. Never dump
# strings, local paths, account information or binary fragments to the report.
MARKERS = {
    "version_1_0_1": "KSDIY AI Quota v1.0.1",
    "display_lvgl": "[app] starting LVGL",
    "wifi_aic8800d40l": "AIC8800D40L",
    "desktop_helper": "via the desktop helper.",
}
PANEL_MARKERS = {
    "provider_openai": "openai",
    "provider_anthropic": "anthropic",
    "provider_google": "google",
    "default_port_8765": "默认端口 8765",
    "connect_manually": "手动输入",
    "forget_host": "已清除电脑地址",
    "status_stale": "数据过期",
    "status_unconfigured": "未配置",
    "status_refreshing": "刷新中",
    "status_reconnecting": "重连中",
    "quota_remaining": "剩 %d%%",
    "quota_used": "已用 %d%%",
    "reset_wait_for_update": "已重置，等待新数据",
    "beacon_prefix": "KSDIY-AIQ ",
    "field_now": "now\0",
    "field_tz": "tz\0",
    "field_host": "host\0",
    "field_stale": "stale\0",
    "http_get": "GET %s HTTP/1.1",
    "http_agent": "KSDIY-AIQuota/1.0",
    "beacon_received": "[aiq] beacon from ",
    "board_endpoint": "/board\0",
    "host_line_delimiters": "\nhost\t",
    "refresh_endpoint": "/refresh\0",
    "connection_recovered": "[aiq] live again after ",
    "status_diagnostics": "aiq: state=",
    "provider_diagnostics": "aiq: %s [%s] state=",
    "meter_diagnostics": "aiq:   %s (%s) used=",
}


def partition_map(config):
    parts = []
    for section in config.decode("ascii").split("[partition]")[1:]:
        fields = dict(re.findall(r"^\s*(name|size|downloadfile)\s*=\s*\"?([\w.-]+)", section, re.M))
        row = {"name": fields["name"]}
        if "size" in fields:
            row["sectors"] = int(fields["size"])
            row["bytes"] = row["sectors"] * 512
        if "downloadfile" in fields:
            row["file"] = fields["downloadfile"]
        parts.append(row)
    return parts


def inspect(path):
    if path.stat().st_size != SIZE:
        raise ValueError("Unexpected image size")
    buf = path.read_bytes()
    if hashlib.sha256(buf).hexdigest() != DIGEST:
        raise ValueError("This is not the published F101S3 AI Quota 1.0.1 sample")
    if buf[:8] != b"IMAGEWTY" or struct.unpack_from("<I", buf, 24)[0] != len(buf):
        raise ValueError("Unexpected container")
    stride, count, start = struct.unpack_from("<III", buf, 56)
    files, packages, parts = [], [], []
    for i in range(count):
        pos = start + i * stride
        name = buf[pos+36:pos+292].split(b"\0")[0].decode("ascii")
        stored, size, offset = struct.unpack_from("<QQQ", buf, pos+292)
        if offset + stored > len(buf) or size > stored:
            raise ValueError("Invalid table entry")
        files.append({"file": name, "offset": hex(offset), "bytes": size})
        if name == "sys_partition_nor.fex":
            parts = partition_map(buf[offset:offset+size])
        elif name == "rtos_pkg_nor.fex":
            packages.append((offset, buf[offset:offset+size]))

    if len(packages) != 2 or packages[0][1] != packages[1][1]:
        raise ValueError("Expected two identical RTOS packages")
    base, package = packages[0]
    if not package.startswith(b"sunxi-package"):
        raise ValueError("Invalid RTOS package")
    children, locations = [], {}
    for i in range(struct.unpack_from("<I", package, 32)[0]):
        pos = 64 + 368 * i
        name = package[pos:pos+64].split(b"\0")[0].decode("ascii")
        offset, size = struct.unpack_from("<II", package, pos + 64)
        if offset + size > len(package):
            raise ValueError("Invalid RTOS package entry")
        children.append({"name": name, "offset": hex(base + offset), "bytes": size})
        if name == "rtos":
            app = package[offset:offset+size]
            # Narrow the second search to the quota UI text block. Generic
            # words such as "host" also occur inside unrelated libraries.
            panel = app.rindex("重连中".encode("utf-8"), 0, app.index(b"openai\0"))
            end = app.index(b"discovering\0", panel)
            for group, lo, hi in [(MARKERS, 0, len(app)), (PANEL_MARKERS, panel, end)]:
                for key, marker in group.items():
                    at = app.index(marker.encode("utf-8"), lo, hi)
                    locations[key] = hex(base + offset + at)
    return {
        "image": IMAGE, "sha256": DIGEST, "checksum_source": SUMS,
        "bytes": len(buf), "format": "IMAGEWTY",
        "offset_basis": "Absolute byte offsets in the IMG, not flash addresses",
        "table_entries": count, "files": files, "partitions": parts,
        "identical_rtos_packages": True,
        "rtos_package_sha256": hashlib.sha256(package).hexdigest(),
        "first_package_entries": children, "first_package_marker_offsets": locations,
    }


if __name__ == "__main__":
    sample = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / IMAGE
    print(json.dumps(inspect(sample), indent=2))
