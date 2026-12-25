"""Validate an unsigned or signed release AAB with a locally supplied Google bundletool JAR."""

import argparse
import json
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
AAB = ROOT / "client/build/app/outputs/bundle/release/app-release.aab"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def check(condition, why):
    if not condition:
        raise ValueError(why)


def load_alignment(blob):
    check(blob[:4] == b"\x7fELF" and blob[5] == 1, "Expected a little-endian ELF file")
    if blob[4] == 2:
        offset = struct.unpack_from("<Q", blob, 32)[0]
        step, total = struct.unpack_from("<HH", blob, 54)
        field, fmt = 48, "<Q"
    else:
        offset = struct.unpack_from("<I", blob, 28)[0]
        step, total = struct.unpack_from("<HH", blob, 42)
        field, fmt = 28, "<I"
    loads = []
    for index in range(total):
        item = offset + index * step
        if struct.unpack_from("<I", blob, item)[0] == 1:
            loads.append(struct.unpack_from(fmt, blob, item + field)[0])
    check(loads, "No load segments found")
    return min(loads)


def inspect_manifest(raw):
    root = ET.fromstring(raw)
    sdk = root.find("uses-sdk")
    check(int(sdk.get(ANDROID + "minSdkVersion")) == 31, "Review the minimum Android version")
    check(int(sdk.get(ANDROID + "targetSdkVersion")) >= 37, "Unexpected target version")
    config = root.find("application")
    for field in ("allowBackup", "usesCleartextTraffic"):
        check(config.get(ANDROID + field) == "false", f"Expected {field}=false")
    check(config.get(ANDROID + "debuggable", "false") == "false", "Release must not be debuggable")
    check(config.get(ANDROID + "dataExtractionRules"), "Missing data transfer restrictions")
    check(config.get(ANDROID + "icon") == "@mipmap/ic_launcher", "Wrong launcher icon")
    exports = [
        activity.get(ANDROID + "name")
        for activity in config.findall("activity") + config.findall("activity-alias")
        if activity.get(ANDROID + "exported") == "true"
    ]
    check(exports == ["com.shiftpin.attendance.MainActivity"], f"Review exported activities {exports}")
    permissions = {item.get(ANDROID + "name") for item in root if item.tag.startswith("uses-permission")}
    required = {
        "android.permission." + name
        for name in (
            "INTERNET",
            "CAMERA",
            "ACCESS_FINE_LOCATION",
            "ACCESS_COARSE_LOCATION",
            "HIDE_OVERLAY_WINDOWS",
        )
    }
    allowed = required | {
        "android.permission.ACCESS_NETWORK_STATE",
        root.get("package") + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION",
    }
    check(required <= permissions <= allowed, f"Review permissions {permissions}")
    print(f"Manifest OK for {root.get('package')}, {len(permissions)} permissions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path, help="Path to a verified bundletool-all JAR")
    parser.add_argument("--bundle", type=Path, default=AAB)
    args = parser.parse_args()

    def bundletool(*commands):
        return subprocess.run(
            ["java", "-jar", str(args.jar), *commands, f"--bundle={args.bundle}"],
            check=True,
            capture_output=True,
            encoding="utf-8",
        ).stdout

    bundletool("validate")
    inspect_manifest(bundletool("dump", "manifest"))
    config = json.loads(bundletool("dump", "config"))
    check("PAGE_ALIGNMENT_16K" in json.dumps(config), "Expected 16 KB APK alignment")
    with ZipFile(args.bundle) as archive:
        check(archive.testzip() is None, "Bad bundle ZIP")
        counted = 0
        other = []
        for entry in archive.namelist():
            if not entry.endswith(".so"):
                continue
            alignment = load_alignment(archive.read(entry))
            if "/arm64-v8a/" in entry or "/x86_64/" in entry:
                check(alignment >= 16384, f"Insufficient 64-bit alignment for {entry}")
                counted += 1
            elif alignment < 16384:
                other.append(entry)
        check(counted > 0, "No 64-bit libraries")
        check(any("ic_launcher" in item for item in archive.namelist()), "Missing launcher resource")
        print(f"Valid bundle with 16 KB page configuration and {counted} aligned 64-bit libraries.")
        for entry in other:
            print(f"Review 32-bit library below 16 KB alignment: {entry}")
    print("Distribution signing, Play licensing and real phones are separate acceptance checks.")


if __name__ == "__main__":
    main()
