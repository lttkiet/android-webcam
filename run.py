#!/usr/bin/env python3
"""CLI entrypoint for Android Webcam."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
import webbrowser
from pathlib import Path

from src import adb
from src.config import AppConfig, StreamSettings
from src.network import get_lan_ips
from src.pipeline import FramePipeline
from src.server import WebcamServer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Use an Android phone as a virtual webcam over Wi-Fi or USB (ADB)."
    )
    parser.add_argument("--http-port", type=int, default=8080, help="HTTP port for desktop UI & USB ADB (default: 8080)")
    parser.add_argument("--https-port", type=int, default=8443, help="HTTPS port for Wi-Fi mobile camera (default: 8443)")
    parser.add_argument("--width", type=int, default=854, help="Target webcam width (default: 854)")
    parser.add_argument("--height", type=int, default=480, help="Target webcam height (default: 480)")
    parser.add_argument("--fps", type=int, default=30, help="Target FPS (default: 30)")
    parser.add_argument("--no-vcam", action="store_true", help="Disable virtual webcam output (preview/record only)")
    parser.add_argument("--vcam-device", type=str, default=None, help="Explicit virtual camera device (e.g. /dev/video2)")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directory for snapshots and MP4 recordings")
    parser.add_argument("--adb", action="store_true", help="Automatically set up ADB USB reverse tunnel and launch phone app")
    parser.add_argument("--headless", action="store_true", help="Run server without opening the native PySide6 desktop window")
    parser.add_argument("--no-browser", action="store_true", help="In --headless mode, do not auto-open the web dashboard")
    return parser.parse_args()


async def main_async(args: argparse.Namespace) -> None:
    config = AppConfig(
        http_port=args.http_port,
        https_port=args.https_port,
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

    await server.start()

    desktop_url = f"http://127.0.0.1:{config.http_port}/"
    usb_url = f"http://localhost:{config.http_port}/cam"
    lan_ips = get_lan_ips()
    wifi_url = f"https://{lan_ips[0]}:{config.https_port}/cam" if lan_ips else f"https://127.0.0.1:{config.https_port}/cam"

    print("=" * 60)
    print(" Android Webcam Server Running")
    print("=" * 60)
    print(f" Desktop Dashboard : {desktop_url}")
    print(f" Native App (H264) : {lan_ips[0] if lan_ips else '127.0.0.1'}:{config.h264_port} (Wi-Fi) | 127.0.0.1:{config.h264_port} (USB)")
    if server._h264_receiver and server._h264_receiver.bt_active:
        print(f" Native App (BT)   : Bluetooth RFCOMM channel {config.bt_channel}")
    print(f" Browser (Wi-Fi)   : {wifi_url}")
    print(f" Browser (USB/ADB) : {usb_url}")
    print(f" Output Directory  : {config.output_dir}")
    print("=" * 60)

    if args.adb:
        ok, msg = adb.setup_reverse_tunnel(config.http_port)
        ok_h264, _ = adb.setup_reverse_tunnel(config.h264_port)
        adb.setup_reverse_tunnel(config.control_port)
        if ok or ok_h264:
            print(f"[ADB] Reverse tunnels active: :{config.http_port} (HTTP), :{config.h264_port} (H.264), :{config.control_port} (Control)")
            launched, launch_msg = adb.launch_native_app()
            if launched:
                print("[ADB] Launched native Android Webcam app on phone.")
            else:
                launched, launch_msg = adb.open_phone_browser(usb_url)
                if launched:
                    print("[ADB] Opened browser camera page on phone.")
                else:
                    print(f"[ADB] Tunnels ready ({launch_msg})")
        else:
            print(f"[ADB] Could not set up USB tunnel: {msg}")

    if not args.no_browser:
        with contextlib.suppress(Exception):
            webbrowser.open(desktop_url)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    try:
        await stop_event.wait()
    finally:
        print("\nShutting down Android Webcam...")
        await server.stop()


def main() -> None:
    args = parse_args()
    if not args.headless:
        from src.desktop_ui import run_desktop_app

        config = AppConfig(
            http_port=args.http_port,
            https_port=args.https_port,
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
        run_desktop_app(config, settings, pipeline, server, auto_adb=args.adb)
        return

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
