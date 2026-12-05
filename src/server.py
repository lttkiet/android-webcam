"""Dual HTTP + HTTPS aiohttp server for desktop dashboard and Android camera streaming."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from aiohttp import WSMsgType, web

from . import adb
from .certs import create_ssl_context, ensure_self_signed_cert
from .config import AppConfig, StreamSettings
from .discovery import DiscoveryService
from .h264_receiver import H264Receiver
from .network import get_lan_ips
from .pipeline import FramePipeline

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class WebcamServer:
    """Coordinates HTTP (localhost/USB) and HTTPS (Wi-Fi) listeners and WebSocket hubs."""

    def __init__(self, config: AppConfig, settings: StreamSettings, pipeline: FramePipeline) -> None:
        self.config = config
        self.settings = settings
        self.pipeline = pipeline
        self.phone_clients: set[web.WebSocketResponse] = set()
        self.desktop_clients: set[web.WebSocketResponse] = set()
        self._runner: web.AppRunner | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._h264_receiver: H264Receiver | None = None
        self._discovery: DiscoveryService | None = None

    def build_app(self) -> web.Application:
        app = web.Application(client_max_size=16 * 1024 * 1024)
        app.router.add_get("/", self._serve_index)
        app.router.add_get("/cam", self._serve_cam)
        app.router.add_get("/ws/phone", self._ws_phone)
        app.router.add_get("/ws/desktop", self._ws_desktop)
        app.router.add_get("/api/status", self._api_status)
        app.router.add_post("/api/settings", self._api_settings)
        app.router.add_post("/api/snapshot", self._api_snapshot)
        app.router.add_post("/api/record/start", self._api_record_start)
        app.router.add_post("/api/record/stop", self._api_record_stop)
        app.router.add_get("/api/adb/devices", self._api_adb_devices)
        app.router.add_post("/api/adb/connect", self._api_adb_connect)
        app.router.add_post("/api/wifi/confirm", self._api_wifi_confirm)
        app.router.add_post("/api/wifi/decline", self._api_wifi_decline)
        app.router.add_static("/static/", path=str(WEB_DIR), name="static")
        return app

    async def _serve_index(self, _request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "index.html")

    async def _serve_cam(self, _request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / "cam.html")

    async def _broadcast_settings(self) -> None:
        settings_dict = self.settings.to_dict()
        if self._h264_receiver is not None:
            self._h264_receiver.send_settings(settings_dict)
        payload = json.dumps({"type": "settings", "settings": settings_dict})
        for ws in list(self.phone_clients) + list(self.desktop_clients):
            if not ws.closed:
                try:
                    await ws.send_str(payload)
                except Exception:
                    pass

    async def _broadcast_preview(self, jpeg_bytes: bytes) -> None:
        for ws in list(self.desktop_clients):
            if not ws.closed:
                try:
                    await ws.send_bytes(jpeg_bytes)
                except Exception:
                    pass

    async def _ws_phone(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=16 * 1024 * 1024)
        await ws.prepare(request)
        self.phone_clients.add(ws)
        await ws.send_str(json.dumps({"type": "settings", "settings": self.settings.to_dict()}))

        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    out_jpeg = await asyncio.to_thread(self.pipeline.process_jpeg, msg.data)
                    await self._broadcast_preview(out_jpeg)
                elif msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        continue
                    if data.get("type") == "settings" and isinstance(data.get("patch"), dict):
                        self.settings.update(data["patch"])
                        await self._broadcast_settings()
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.phone_clients.discard(ws)
        return ws

    async def _ws_desktop(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(max_msg_size=16 * 1024 * 1024)
        await ws.prepare(request)
        self.desktop_clients.add(ws)
        await ws.send_str(json.dumps({"type": "settings", "settings": self.settings.to_dict()}))
        if self.pipeline.latest_jpeg:
            await ws.send_bytes(self.pipeline.latest_jpeg)

        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except json.JSONDecodeError:
                        continue
                    if data.get("type") == "update_settings" and isinstance(data.get("patch"), dict):
                        self.settings.update(data["patch"])
                        await self._broadcast_settings()
                elif msg.type == WSMsgType.ERROR:
                    break
        finally:
            self.desktop_clients.discard(ws)
        return ws

    def notify_settings_changed(self) -> None:
        """Thread-safe trigger to broadcast current settings to phone & web clients."""
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._broadcast_settings(), self._loop)

    def get_full_status(self) -> dict:
        """Return full status dict including transport, ports, and discovered Wi-Fi phones."""
        lan_ips = get_lan_ips()
        wifi_urls = [f"https://{ip}:{self.config.https_port}/cam" for ip in lan_ips]
        usb_url = f"http://localhost:{self.config.http_port}/cam"
        status = self.pipeline.get_status()
        native_clients = self._h264_receiver.active_clients if self._h264_receiver else 0
        active_transport = ""
        active_peer = ""
        if native_clients > 0 and self._h264_receiver:
            active_transport = self._h264_receiver.active_transport
            active_peer = self._h264_receiver.active_peer
        elif len(self.phone_clients) > 0:
            active_transport = "Browser"

        status.update(
            {
                "phone_clients": len(self.phone_clients) + native_clients,
                "native_clients": native_clients,
                "browser_clients": len(self.phone_clients),
                "active_transport": active_transport,
                "active_peer": active_peer,
                "codec": "H.264 (PyAV)" if native_clients > 0 else ("MJPEG (WebSocket)" if len(self.phone_clients) > 0 else "Idle"),
                "rx_kbps": self._h264_receiver.rx_kbps if self._h264_receiver else 0.0,
                "total_bytes": self._h264_receiver.total_bytes if self._h264_receiver else 0,
                "decode_ms": self._h264_receiver.decode_ms if self._h264_receiver else 0.0,
                "h264_port": self.config.h264_port,
                "control_port": self.config.control_port,
                "native_usb_addr": f"127.0.0.1:{self.config.h264_port}",
                "native_wifi_addrs": [f"{ip}:{self.config.h264_port}" for ip in lan_ips],
                "bt_active": self._h264_receiver.bt_active if self._h264_receiver else False,
                "bt_channel": self.config.bt_channel,
                "bt_error": self._h264_receiver.bt_error if self._h264_receiver else "",
                "discovered_phones": self._discovery.get_discovered_phones() if self._discovery else [],
                "lan_ips": lan_ips,
                "wifi_urls": wifi_urls,
                "usb_url": usb_url,
                "adb_available": adb.find_adb() is not None,
                "scrcpy_available": adb.find_scrcpy() is not None,
            }
        )
        return status

    async def _api_status(self, _request: web.Request) -> web.Response:
        return web.json_response(self.get_full_status())

    async def _api_settings(self, request: web.Request) -> web.Response:
        patch = await request.json()
        if not isinstance(patch, dict):
            return web.json_response({"ok": False, "error": "Expected JSON object"}, status=400)
        updated = self.settings.update(patch)
        await self._broadcast_settings()
        return web.json_response({"ok": True, "settings": updated})

    async def _api_snapshot(self, _request: web.Request) -> web.Response:
        try:
            path = self.pipeline.save_snapshot()
        except RuntimeError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "path": str(path)})

    async def _api_record_start(self, _request: web.Request) -> web.Response:
        try:
            path = self.pipeline.start_recording()
        except RuntimeError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "path": str(path)})

    async def _api_record_stop(self, _request: web.Request) -> web.Response:
        path = self.pipeline.stop_recording()
        return web.json_response({"ok": True, "path": str(path) if path else ""})

    def confirm_wifi_phone(self, ip: str) -> bool:
        if self._discovery is None:
            return False
        return self._discovery.approve_phone(ip)

    async def _api_wifi_confirm(self, request: web.Request) -> web.Response:
        body = await request.json()
        ip = str(body.get("ip") or "").strip()
        if not ip or self._discovery is None:
            return web.json_response({"ok": False, "error": "Missing phone IP"}, status=400)
        invited = self._discovery.approve_phone(ip)
        return web.json_response({"ok": True, "ip": ip, "invited": invited})

    async def _api_wifi_decline(self, request: web.Request) -> web.Response:
        body = await request.json()
        ip = str(body.get("ip") or "").strip()
        if ip and self._discovery is not None:
            self._discovery.decline_phone(ip)
        return web.json_response({"ok": True})

    async def _api_adb_devices(self, _request: web.Request) -> web.Response:
        ok, devices, msg = await asyncio.to_thread(adb.list_devices)
        return web.json_response(
            {
                "ok": ok,
                "devices": [d.to_dict() for d in devices],
                "message": msg,
            }
        )

    async def _api_adb_connect(self, request: web.Request) -> web.Response:
        body = {}
        if request.can_read_body:
            try:
                body = await request.json()
            except Exception:
                body = {}
        serial = body.get("serial") or None
        launch = bool(body.get("launch", True))

        ok, msg = await asyncio.to_thread(adb.setup_reverse_tunnel, self.config.http_port, serial)
        if not ok:
            return web.json_response({"ok": False, "error": msg}, status=400)
        await asyncio.to_thread(adb.setup_reverse_tunnel, self.config.h264_port, serial)
        await asyncio.to_thread(adb.setup_reverse_tunnel, self.config.control_port, serial)

        usb_url = f"http://localhost:{self.config.http_port}/cam"
        launched = False
        launch_msg = ""
        if launch:
            launched, launch_msg = await asyncio.to_thread(adb.launch_native_app, serial)
            if not launched:
                launched, launch_msg = await asyncio.to_thread(adb.open_phone_browser, usb_url, serial)

        return web.json_response(
            {
                "ok": True,
                "usb_url": usb_url,
                "launched": launched,
                "message": launch_msg or msg,
            }
        )

    def _on_h264_preview(self, jpeg_bytes: bytes) -> None:
        if self._loop is not None and self.desktop_clients:
            asyncio.run_coroutine_threadsafe(self._broadcast_preview(jpeg_bytes), self._loop)

    def _on_native_patch(self, patch: dict) -> None:
        self.settings.update(patch)
        if self._loop is not None:
            asyncio.run_coroutine_threadsafe(self._broadcast_settings(), self._loop)

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        app = self.build_app()
        self._runner = web.AppRunner(app)
        await self._runner.setup()

        http_site = web.TCPSite(self._runner, self.config.host, self.config.http_port)
        await http_site.start()

        lan_ips = get_lan_ips()
        cert_path, key_path = ensure_self_signed_cert(self.config.cert_dir, extra_ips=lan_ips)
        ssl_ctx = create_ssl_context(cert_path, key_path)
        https_site = web.TCPSite(
            self._runner, self.config.host, self.config.https_port, ssl_context=ssl_ctx
        )
        await https_site.start()

        self._h264_receiver = H264Receiver(
            self.config.host,
            self.config.h264_port,
            self.pipeline,
            on_preview_jpeg=self._on_h264_preview,
            control_port=self.config.control_port,
            on_remote_patch=self._on_native_patch,
            initial_settings=self.settings.to_dict(),
            bt_channel=self.config.bt_channel,
            enable_bluetooth=self.config.enable_bluetooth,
        )
        self._h264_receiver.start()

        self._discovery = DiscoveryService(
            discovery_port=self.config.discovery_port,
            h264_port=self.config.h264_port,
            control_port=self.config.control_port,
            http_port=self.config.http_port,
        )
        self._discovery.start()

    async def stop(self) -> None:
        if self._discovery is not None:
            self._discovery.stop()
        if self._h264_receiver is not None:
            self._h264_receiver.stop()
        for ws in list(self.phone_clients) + list(self.desktop_clients):
            if not ws.closed:
                await ws.close()
        self.pipeline.close()
        if self._runner is not None:
            await self._runner.cleanup()
