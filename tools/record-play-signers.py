#!/usr/bin/env python3
"""Record who signs Google Play, from a phone that came with it (rule S9).

Plug in the phone, turn on USB debugging, and run this from the repository. It
only reads from the phone, and writes data/play-signers.json.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cinder.core.apk import read_apk  # noqa: E402

ACCOUNT_MANAGER = "com.google.android.gsf.login"
FRAMEWORK = "com.google.android.gsf"
ON_PHONES = (FRAMEWORK, "com.google.android.gms", "com.android.vending")


def adb(*args: str) -> str:
    return subprocess.run(
        ["adb", *args], check=True, capture_output=True, text=True
    ).stdout


def main() -> None:
    prop = {
        name: adb("shell", "getprop", name).strip()
        for name in ("ro.product.model", "ro.build.tags", "ro.product.manufacturer")
    }
    if prop["ro.product.manufacturer"] == "Amazon" or (
        prop["ro.build.tags"] != "release-keys"
    ):
        sys.exit("Use a phone that came with Google Play and its original software.")
    system = adb("shell", "pm", "list", "packages", "-s").split()

    signers = {}
    with tempfile.TemporaryDirectory() as folder:
        for package in ON_PHONES:
            if f"package:{package}" not in system:
                sys.exit(f"{package} didn't come with this phone.")
            path = adb("shell", "pm", "path", package).split()[0]
            copy = Path(folder) / f"{package}.apk"
            adb("pull", path.removeprefix("package:"), str(copy))
            apk = read_apk(copy)
            if apk.package != package:
                sys.exit(f"{path} is {apk.package}, not {package}.")
            signers[package] = sorted(apk.signers)
            print(package, *signers[package], sep="\n  ")
    # Current phones have no Account Manager. It shares a user ID with the
    # Services Framework, which Android only allows with the same signature.
    signers[ACCOUNT_MANAGER] = signers[FRAMEWORK]

    result = {
        "sources": [f"Read from a {prop['ro.product.model']}"],
        "signers": signers,
    }
    target = ROOT / "data" / "play-signers.json"
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
