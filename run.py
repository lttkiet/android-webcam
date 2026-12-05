#!/usr/bin/env python3
"""CLI entrypoint for Android Webcam (native Android app + native PySide6 desktop app)."""

from __future__ import annotations

import argparse
import contextlib
import signal
import threading
from pathlib import Path

from src import adb
from src.config import AppConfig, StreamSettings
from src.network import get_lan_ips
from src.pipeline import FramePipeline
from src.server import WebcamServer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Use an Android phone as a virtual webcam over USB (ADB), Wi-Fi, or Bluetooth."
    )
    parser.add_argument("--width", type=int, default=854, help="Target webcam width (default: 854)")
    parser.add_argument("--height", type=int, default=480, help="Target webcam height (default: 480)")
    parser.add_argument("--fps", type=int, default=30, help="Target FPS (default: 30)")
    parser.add_argument("--no-vcam", action="store_true", help="Disable virtual webcam output (preview/record only)")
    parser.add_argument("--vcam-device", type=str, default=None, help="Explicit virtual camera device (e.g. /dev/video2)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory for snapshots and MP4 recordings")
    parser.add_argument("--adb", action="store_true", help="Automatically set up ADB USB reverse tunnel and launch phone app")
    parser.add_argument("--headless", action="store_true", help="Run receiver without opening the PySide6 desktop window")
    return parser.parse_args()


def run_headless(
    config: AppConfig,
    server: WebcamServer,
    auto_adb: bool = False,
) -> None:
    server.start_sync()
    lan_ips = get_lan_ips()
    print("=" * 60)
    print(" Android Webcam Native Receiver (Headless)")
    print("=" * 60)
    print(f" Native App (H264) : {lan_ips[0] if lan_ips else '127.0.0.1'}:{config.h264_port} (Wi-Fi) | 127.0.0.1:{config.h264_port} (USB)")
    if server._h264_receiver and server._h264_receiver.bt_active:
        print(f" Native App (BT)   : Bluetooth RFCOMM channel {config.bt_channel}")
    print(f" Output Directory  : {config.output_dir}")
    print("=" * 60)

    if auto_adb:
        ok, msg = adb.setup_reverse_tunnel(config.h264_port)
        adb.setup_reverse_tunnel(config.control_port)
        if ok:
            print(f"[ADB] Reverse tunnels active: :{config.h264_port} (H.264), :{config.control_port} (Control)")
            launched, launch_msg = adb.launch_native_app()
            print("[ADB] Launched native Android Webcam app." if launched else f"[ADB] Tunnels ready ({launch_msg})")
        else:
            print(f"[ADB] Could not set up USB tunnel: {msg}")

    stop_event = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, lambda _s, _f: stop_event.set())

    try:
        stop_event.wait()
    finally:
        print("\nShutting down Android Webcam...")
        server.stop_sync()


def main() -> None:
    args = parse_args()
    config = AppConfig(
        width=args.width,
        height=args.height,
        fps=args.fps,
        enable_vcam=not args.no_vcam,
        vcam_device=args.vcam_device,
    )
    if args.output_dir is not None:
        config.output_dir = args.output_dir

    settings = StreamSettings(width=args.width, height=args.height, fps=args.fps)
    pipeline = FramePipeline(config, settings)
    server = WebcamServer(config, settings, pipeline)

    if not args.headless:
        from src.desktop_ui import run_desktop_app

        run_desktop_app(config, settings, pipeline, server, auto_adb=args.adb)
        return

    with contextlib.suppress(KeyboardInterrupt):
        run_headless(config, server, auto_adb=args.adb)


if __name__ == "__main__":
    main()
