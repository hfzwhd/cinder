#!/usr/bin/env python3
"""A stand-in for adb with one Fire HD 10 behind it.

The answers have the shape of ones recorded from a KFTRWI on Fire OS 7.3.3.1.
The tablet is a JSON file, named by FAKE_TABLET, that commands read and change.
"""

import json
import os
import re
import sys
from pathlib import Path

RECORDED = Path(__file__).parent / "recorded"
# Fire OS 7.3.3.1 on the real tablet didn't let these be turned off.
REFUSED = {
    "com.amazon.client.metrics",
    "com.amazon.csapp",
    "com.amazon.device.crashmanager",
    "com.amazon.device.logmanager",
    "com.amazon.device.metrics",
    "com.amazon.kindle.kso",
    "com.amazon.tv.launcher",
    "com.amazon.venezia",
    "com.fireos.usagestats.proxy",
}
SERIAL = "FAKESERIAL"


def new_tablet() -> dict:
    packages = (RECORDED / "KFTRWI-packages.txt").read_text().split()
    return {
        "devices": f"{SERIAL}\tdevice",
        "props": {
            "ro.build.mktg.fireos": "Fire OS 7.3.3.1",
            "ro.build.version.fireos": "7.0",
            "ro.build.version.name": "Fire OS 7.3.3.1 (PS7331/4494)",
            "ro.build.version.sdk": "28",
            "ro.product.cpu.abilist": "arm64-v8a,armeabi-v7a,armeabi",
            "ro.product.manufacturer": "Amazon",
            "ro.product.model": "KFTRWI",
        },
        "packages": dict.fromkeys(packages, True),
        "third_party": ["com.amazon.iris"],
        "settings": {},
        "launcher": "com.amazon.firelauncher/.Launcher",
        "keyboard": "com.amazon.redstone/.RedstoneKeyboard",
        "fail_on": None,  # a package that pm refuses to change, with exit code 0
        "ignore": None,  # a package that pm says it changed, but doesn't
        "commands": [],
    }


def shell(tablet: dict, args: list[str]) -> str | None:
    packages, settings = tablet["packages"], tablet["settings"]
    match args:
        case ["getprop"]:
            return "\n".join(f"[{k}]: [{v}]" for k, v in tablet["props"].items())
        case ["dumpsys", "battery"]:
            return "Current Battery Service state:\n  level: 87\n  scale: 100"
        case ["df", "-k", "/data"]:
            return (
                "Filesystem            1K-blocks     Used Available Use% Mounted on\n"
                "/dev/block/mmcblk0p21  25110856 14617760  10345640  59% /data"
            )
        case ["pm", "list", "packages", "--user", "0", *flags]:
            shown = [
                p
                for p, enabled in packages.items()
                if ("-d" not in flags or not enabled)
                and ("-3" not in flags or p in tablet["third_party"])
            ]
            return "\n".join(f"package:{p}" for p in shown)
        case ["cmd", "package", "resolve-activity", "--brief", *_]:
            return f"priority=50 isDefault=true\n{tablet['launcher']}"
        case ["settings", "get", "secure", "default_input_method"]:
            return tablet["keyboard"]
        case ["settings", "get", "global", name]:
            return settings.get(name, "null")
        case ["settings", "put", "global", name, value]:
            settings[name] = value
            return ""
        case ["settings", "delete", "global", name]:
            return f"Deleted {1 if settings.pop(name, None) else 0} rows"
        case ["pm", "enable" | "disable-user" as verb, "--user", "0", package]:
            if verb == "disable-user" and package in REFUSED:
                return (
                    f"Security exception: Cannot disable a protected package: {package}"
                )
            if package == tablet["fail_on"] or package not in packages:
                return "Error: java.lang.SecurityException: Cannot change it"
            if package != tablet["ignore"]:
                packages[package] = verb == "enable"
            state = "enabled" if verb == "enable" else "disabled-user"
            return f"Package {package} new state: {state}"
    return None


def answer(tablet: dict, args: list[str]) -> str | None:
    match args:
        case ["devices"]:
            return f"List of devices attached\n{tablet['devices']}\n"
        case ["shell", *rest]:
            return shell(tablet, rest)
        case ["install", path]:
            package = re.sub(r"\.apk$", "", Path(path).name)
            tablet["packages"][package] = True
            tablet["third_party"].append(package)
            return "Performing Streamed Install\nSuccess"
        case ["uninstall", package]:
            del tablet["packages"][package]
            tablet["third_party"].remove(package)
            return "Success"
        case ["kill-server"] | ["start-server"]:
            return ""
    return None


def main() -> int:
    args = sys.argv[1:]
    if args == ["version"]:
        print("Android Debug Bridge version 1.0.41\nVersion 0.0.0-fake")
        return 0
    path = Path(os.environ["FAKE_TABLET"])
    tablet = json.loads(path.read_text())
    if args[:1] == ["-s"]:
        if args[1] != SERIAL or tablet["devices"] != f"{SERIAL}\tdevice":
            print(f"adb: device '{args[1]}' not found", file=sys.stderr)
            return 1
        args = args[2:]
    output = answer(tablet, args)
    tablet["commands"].append(args)
    path.write_text(json.dumps(tablet))
    if output is None:
        print(f"fake adb doesn't know {args}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
