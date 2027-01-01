"""Build the Windows x64 single-file companion in a dedicated environment."""

import hashlib
from importlib import metadata
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
NAME = "P4-AI-Quota-Assistant-1.0.0-windows-x64"


def icon():
    """A three-bar meter in a rounded tile, stored as a 32-bit ICO."""
    images = []
    for n in (16, 32, 48, 64):
        pixels = bytearray()
        for y in reversed(range(n)):
            for x in range(n):
                u, v = (x + .5) / n, (y + .5) / n
                dx, dy = max(0, abs(u - .5) - .27), max(0, abs(v - .5) - .27)
                color = "0D1217FF" if dx * dx + dy * dy <= .22 ** 2 else "00000000"
                for i, (top, fill) in enumerate(((.39, "3ED8A4"), (.53, "F6BB55"), (.21, "72A7FF"))):
                    if .19 + .24 * i < u < .33 + .24 * i and top < v < .78:
                        color = fill + "FF"
                r, g, b, a = bytes.fromhex(color)
                pixels.extend((b, g, r, a))
        header = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
        images.append((n, header + pixels + bytes(((n + 31) // 32) * 4 * n)))
    table = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for n, data in images:
        table.extend(struct.pack("<BBBBHHII", n, n, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    return table + b"".join(data for _, data in images)


def notices():
    base = Path(sys.base_prefix)
    parts = [(ROOT / "NOTICE").read_text("utf-8"), (ROOT / "LICENSE").read_text("utf-8")]
    for path in [base / "LICENSE.txt", *sorted((base / "tcl").glob("*/license.terms"))]:
        parts.append(path.read_text("utf-8", errors="replace"))
    for pin in (ROOT / "tools/requirements-windows.txt").read_text("ascii").splitlines():
        name, version = pin.strip().split("==")
        package = metadata.distribution(name)
        if package.version != version:
            raise ValueError(f"Install {pin} in the build environment first")
        parts.append(pin)
        for f in package.files or []:
            if ".dist-info/" in str(f) and any(key in f.name.lower() for key in ("license", "notice", "copying")):
                parts.append(f.locate().read_text("utf-8", errors="replace"))
    return "\n\n".join(parts)


def main():
    if sys.platform != "win32" or platform.machine().upper() != "AMD64" or struct.calcsize("P") != 8:
        raise SystemExit("Build with Windows x64 Python")
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="p4build-") as directory:
        work = Path(directory)
        ico = work / "quota.ico"
        ico.write_bytes(icon())
        licenses = work / "licenses.txt"
        licenses.write_text(notices(), encoding="utf-8")
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--onefile", "--noupx", "--noconfirm",
            "--console", "--hide-console", "hide-early", "--name", NAME,
            "--distpath", str(DIST), "--workpath", str(work / "build"), "--specpath", directory,
            "--icon", str(ico), "--version-file", str(ROOT / "tools/windows-version.txt"),
            "--add-data", f"{ico}:.", "--add-data", f"{licenses}:.",
            "--collect-data", "tzdata", "--collect-data", "grpc",
            "--copy-metadata", "google-cloud-monitoring", "--copy-metadata", "google-api-core",
            "--copy-metadata", "google-auth", "--copy-metadata", "grpcio",
            "--hidden-import", "google.cloud.monitoring_v3",
            str(ROOT / "agent/desktop.py"),
        ], cwd=ROOT, check=True)
    exe = DIST / f"{NAME}.exe"
    subprocess.run([exe, "--diagnose"], check=True, timeout=60)
    subprocess.run([sys.executable, "-B", ROOT / "test/windows_smoke.py", exe], check=True, timeout=300)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    exe.with_suffix(".exe.sha256").write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
    print(exe.name, exe.stat().st_size, digest)


if __name__ == "__main__":
    main()
