"""ADB (USB) device discovery, port-forwarding, and optional scrcpy helpers."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class AdbDevice:
    """Represents a connected Android device reported by `adb devices -l`."""

    serial: str
    state: str
    model: str = ""
    product: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def find_adb() -> str | None:
    """Locate the `adb` binary on PATH or standard Android SDK locations."""
    found = shutil.which("adb")
    if found:
        return found

    candidates: list[Path] = []
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
        candidates.append(Path("C:/Android/platform-tools/adb.exe"))
    else:
        candidates.extend(
            [
                Path.home() / ".local" / "platform-tools" / "adb",
                Path.home() / "Android" / "Sdk" / "platform-tools" / "adb",
                Path("/usr/local/bin/adb"),
                Path("/usr/bin/adb"),
            ]
        )

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def find_scrcpy() -> str | None:
    """Locate `scrcpy` if installed."""
    return shutil.which("scrcpy")


def parse_adb_devices(output: str) -> list[AdbDevice]:
    """Parse stdout from `adb devices -l` into `AdbDevice` records."""
    devices: list[AdbDevice] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model_match = re.search(r"model:(\S+)", line)
        product_match = re.search(r"product:(\S+)", line)
        devices.append(
            AdbDevice(
                serial=serial,
                state=state,
                model=model_match.group(1) if model_match else "",
                product=product_match.group(1) if product_match else "",
            )
        )
    return devices


def _run_adb(args: list[str], serial: str | None = None, timeout: float = 8.0) -> tuple[bool, str]:
    adb_bin = find_adb()
    if not adb_bin:
        return False, "adb not found in PATH or standard Android SDK locations"

    cmd = [adb_bin]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)

    try:
        env = os.environ.copy()
        if os.name != "nt":
            env.setdefault("ADB_LIBUSB", "1")
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)

    output = (proc.stdout or proc.stderr or "").strip()
    return proc.returncode == 0, output


def list_devices() -> tuple[bool, list[AdbDevice], str]:
    """Return `(adb_available, devices, message)`."""
    ok, output = _run_adb(["devices", "-l"])
    if not ok:
        return False, [], output
    return True, parse_adb_devices(output), ""


def setup_reverse_tunnel(port: int, serial: str | None = None) -> tuple[bool, str]:
    """Forward `tcp:<port>` on the Android device to `tcp:<port>` on the desktop."""
    return _run_adb(["reverse", f"tcp:{port}", f"tcp:{port}"], serial=serial)


def remove_reverse_tunnel(port: int, serial: str | None = None) -> tuple[bool, str]:
    """Remove an active `adb reverse` port forward."""
    return _run_adb(["reverse", "--remove", f"tcp:{port}"], serial=serial)


def open_phone_browser(url: str, serial: str | None = None) -> tuple[bool, str]:
    """Open `url` in the Android phone's default browser via `am start`."""
    return _run_adb(
        ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url],
        serial=serial,
    )


def launch_native_app(serial: str | None = None) -> tuple[bool, str]:
    """Launch the native Android Webcam app if installed."""
    return _run_adb(
        ["shell", "am", "start", "-n", "com.lkultility.androidwebcam/.MainActivity"],
        serial=serial,
    )


def build_scrcpy_camera_cmd(
    scrcpy_bin: str,
    facing: str = "back",
    size: str = "1280x720",
    fps: int = 30,
    v4l2_sink: str | None = None,
    serial: str | None = None,
) -> list[str]:
    """Build a `scrcpy` command for direct USB camera streaming (scrcpy >= 2.2)."""
    cmd = [
        scrcpy_bin,
        "--video-source=camera",
        f"--camera-facing={facing}",
        f"--camera-size={size}",
        f"--camera-fps={fps}",
        "--no-audio",
    ]
    if serial:
        cmd.extend(["-s", serial])
    if v4l2_sink:
        cmd.append(f"--v4l2-sink={v4l2_sink}")
    return cmd
