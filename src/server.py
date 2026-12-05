"""Native receiver & discovery coordinator for Android Webcam."""

from __future__ import annotations

from . import adb
from .config import AppConfig, StreamSettings
from .discovery import DiscoveryService
from .h264_receiver import H264Receiver
from .network import get_lan_ips
from .pipeline import FramePipeline


class WebcamServer:
    """Coordinates H.264 TCP/Bluetooth receiving, control sync, and UDP Wi-Fi discovery."""

    def __init__(self, config: AppConfig, settings: StreamSettings, pipeline: FramePipeline) -> None:
        self.config = config
        self.settings = settings
        self.pipeline = pipeline
        self._h264_receiver: H264Receiver | None = None
        self._discovery: DiscoveryService | None = None

    def notify_settings_changed(self) -> None:
        """Broadcast current settings to connected native Android clients."""
        if self._h264_receiver is not None:
            self._h264_receiver.send_settings(self.settings.to_dict())

    def _on_native_patch(self, patch: dict) -> None:
        self.settings.update(patch)
        self.notify_settings_changed()

    def confirm_wifi_phone(self, ip: str) -> bool:
        """Approve a discovered Wi-Fi phone and send a connect invitation."""
        if self._discovery is None:
            return False
        return self._discovery.approve_phone(ip)

    def get_full_status(self) -> dict:
        """Return full status dict including transport, ports, and discovered Wi-Fi phones."""
        lan_ips = get_lan_ips()
        status = self.pipeline.get_status()
        native_clients = self._h264_receiver.active_clients if self._h264_receiver else 0
        active_transport = self._h264_receiver.active_transport if (native_clients > 0 and self._h264_receiver) else ""
        active_peer = self._h264_receiver.active_peer if (native_clients > 0 and self._h264_receiver) else ""

        status.update(
            {
                "phone_clients": native_clients,
                "native_clients": native_clients,
                "active_transport": active_transport,
                "active_peer": active_peer,
                "codec": "H.264 (PyAV)" if native_clients > 0 else "Idle",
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
                "adb_available": adb.find_adb() is not None,
                "scrcpy_available": adb.find_scrcpy() is not None,
            }
        )
        return status

    def start_sync(self) -> None:
        self._h264_receiver = H264Receiver(
            self.config.host,
            self.config.h264_port,
            self.pipeline,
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
        )
        self._discovery.start()

    def stop_sync(self) -> None:
        if self._discovery is not None:
            self._discovery.stop()
            self._discovery = None
        if self._h264_receiver is not None:
            self._h264_receiver.stop()
            self._h264_receiver = None
        self.pipeline.close()
