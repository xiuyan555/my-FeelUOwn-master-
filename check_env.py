#!/usr/bin/env python3
r"""Check the runtime environment required by FeelUOwn's added features.

Usage:
    .\.venv-gui\Scripts\python.exe check_env.py
    .\.venv-gui\Scripts\python.exe check_env.py --network
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _pass(name: str, detail: str = "") -> None:
    print(f"[ OK ] {name}" + (f": {detail}" if detail else ""))


def _warn(name: str, detail: str = "") -> None:
    print(f"[WARN] {name}" + (f": {detail}" if detail else ""))


def _fail(name: str, detail: str = "") -> None:
    print(f"[FAIL] {name}" + (f": {detail}" if detail else ""))


def check_python() -> bool:
    version = platform.python_version()
    if sys.version_info >= (3, 10):
        _pass("Python", version)
        return True
    _fail("Python", f"{version} (3.10+ required)")
    return False


def check_pyqt() -> bool:
    try:
        from PyQt6.QtCore import PYQT_VERSION_STR
        import PyQt6  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        _fail("PyQt6", str(exc))
        return False
    _pass("PyQt6", PYQT_VERSION_STR)
    return True


def check_multimedia() -> bool:
    try:
        from PyQt6.QtCore import QCoreApplication
        from PyQt6.QtMultimedia import QMediaDevices
    except Exception as exc:  # noqa: BLE001
        _warn(
            "QtMultimedia",
            f"unavailable ({exc}); microphone/file recognition is degraded",
        )
        return True
    app = QCoreApplication.instance() or QCoreApplication([])
    inputs = QMediaDevices.audioInputs()
    if not inputs:
        _warn("Audio input", "no microphone detected")
    else:
        default = QMediaDevices.defaultAudioInput()
        _pass(
            "Audio input",
            f"{len(inputs)} device(s), default: {default.description()}",
        )
    del app
    return True


def check_mpv() -> bool:
    try:
        import feeluown.mpv  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        _fail("libmpv", str(exc))
        return False
    path = os.environ.get("MPV_DYLIB_PATH", "")
    _pass("libmpv", path or "loaded from system library path")
    return True


def check_ffmpeg() -> None:
    path = shutil.which("ffmpeg")
    if path:
        _pass("ffmpeg (optional)", path)
    else:
        _warn(
            "ffmpeg (optional)",
            "not found; file recognition falls back to QtMultimedia only",
        )


def check_network() -> bool:
    try:
        import requests
    except Exception as exc:  # noqa: BLE001
        _warn("Shazam network", f"requests unavailable: {exc}")
        return True
    try:
        response = requests.get("https://amp.shazam.com/", timeout=8)
    except Exception as exc:  # noqa: BLE001
        _warn("Shazam network", str(exc))
        return True
    _pass("Shazam network", f"HTTP {response.status_code}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--network",
        action="store_true",
        help="also test connectivity to the Shazam endpoint",
    )
    args = parser.parse_args()

    print(f"FeelUOwn environment check ({ROOT})")
    print(f"Platform: {platform.platform()}")
    # Use the same process preparation as the recommended launcher.
    sys.path.insert(0, str(ROOT))
    try:
        from run_modern import prepare_process

        prepare_process()
    except Exception as exc:  # noqa: BLE001
        _warn("Launcher environment", str(exc))

    results = [check_python(), check_pyqt()]
    if results[1]:
        results.append(check_multimedia())
        results.append(check_mpv())
        check_ffmpeg()
        if args.network:
            results.append(check_network())

    if all(results):
        print("Result: environment is ready for the supported features.")
        return 0
    print("Result: some required checks failed. Fix the FAIL items above.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
