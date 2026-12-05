"""UDP LAN auto-discovery and two-sided confirmation for Android Webcam."""

from __future__ import annotations

import json
import socket
import threading
import time

from .network import get_lan_ips

DISCOVER_QUERY = b"ANDROID_WEBCAM_DISCOVER"
PHONE_LISTEN_PORT = 9003


class DiscoveryService:
    """Handles UDP LAN discovery (desktop <-> Android) and pending Wi-Fi confirmations."""

    def __init__(
        self,
        discovery_port: int = 9002,
        h264_port: int = 9000,
        control_port: int = 9001,
        http_port: int = 8080,
    ) -> None:
        self.discovery_port = discovery_port
        self.h264_port = h264_port
        self.control_port = control_port
        self.http_port = http_port
        self._stop_event = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._announce_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._phones: dict[str, dict] = {}
        self._approved_ips: set[str] = {"127.0.0.1"}

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("0.0.0.0", self.discovery_port))
        sock.settimeout(0.5)
        self._sock = sock
        self._thread = threading.Thread(target=self._serve_loop, name="UdpDiscovery", daemon=True)
        self._thread.start()
        self._announce_thread = threading.Thread(target=self._announce_loop, name="UdpAnnounce", daemon=True)
        self._announce_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        for t in (self._thread, self._announce_thread):
            if t is not None:
                t.join(timeout=2.0)
        self._thread = None
        self._announce_thread = None

    def get_discovered_phones(self) -> list[dict]:
        """Return recently seen Wi-Fi phones (seen within the last 15 seconds)."""
        now = time.monotonic()
        with self._lock:
            stale = [ip for ip, info in self._phones.items() if now - info["seen_at"] > 15.0]
            for ip in stale:
                del self._phones[ip]
            return [
                {
                    "ip": info["ip"],
                    "name": info["name"],
                    "approved": info["ip"] in self._approved_ips,
                    "pending_confirm": info.get("pending_confirm", False),
                }
                for info in self._phones.values()
            ]

    def approve_phone(self, ip: str) -> bool:
        """Desktop user confirms a Wi-Fi phone and sends a connect invite to it."""
        with self._lock:
            self._approved_ips.add(ip)
            if ip in self._phones:
                self._phones[ip]["pending_confirm"] = False
        return self.send_connect_invite(ip)

    def decline_phone(self, ip: str) -> None:
        with self._lock:
            self._approved_ips.discard(ip)
            if ip in self._phones:
                self._phones[ip]["pending_confirm"] = False

    def is_ip_approved(self, ip: str) -> bool:
        with self._lock:
            return ip in self._approved_ips

    def send_connect_invite(self, phone_ip: str) -> bool:
        """Send a UDP connect invitation to `phone_ip:9003`."""
        if self._sock is None:
            return False
        lan_ips = get_lan_ips()
        payload = json.dumps(
            {
                "service": "android-webcam-connect",
                "hostname": socket.gethostname(),
                "host": lan_ips[0] if lan_ips else "127.0.0.1",
                "h264_port": self.h264_port,
                "control_port": self.control_port,
            }
        ).encode("utf-8")
        try:
            self._sock.sendto(payload, (phone_ip, PHONE_LISTEN_PORT))
            return True
        except OSError:
            return False

    def _build_reply(self, service_name: str = "android-webcam") -> bytes:
        lan_ips = get_lan_ips()
        payload = {
            "service": service_name,
            "hostname": socket.gethostname(),
            "host": lan_ips[0] if lan_ips else "127.0.0.1",
            "lan_ips": lan_ips,
            "h264_port": self.h264_port,
            "control_port": self.control_port,
            "http_port": self.http_port,
        }
        return json.dumps(payload).encode("utf-8")

    def _announce_loop(self) -> None:
        """Periodically broadcast desktop presence on UDP 9003 for phones in Wi-Fi mode."""
        while not self._stop_event.wait(2.5):
            if self._sock is None:
                break
            try:
                self._sock.sendto(self._build_reply("android-webcam-beacon"), ("255.255.255.255", PHONE_LISTEN_PORT))
            except OSError:
                pass

    def _serve_loop(self) -> None:
        while not self._stop_event.is_set() and self._sock is not None:
            try:
                data, addr = self._sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break

            text = data.decode("utf-8", errors="ignore").strip()
            if data.startswith(DISCOVER_QUERY):
                parts = text.split(":", 1)
                phone_name = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "Android Phone"
                with self._lock:
                    self._phones[addr[0]] = {
                        "ip": addr[0],
                        "name": phone_name,
                        "seen_at": time.monotonic(),
                        "pending_confirm": addr[0] not in self._approved_ips,
                    }
                try:
                    self._sock.sendto(self._build_reply("android-webcam"), addr)
                except OSError:
                    pass
            elif text.startswith("ANDROID_WEBCAM_PHONE:"):
                phone_name = text.split(":", 1)[1].strip() or "Android Phone"
                with self._lock:
                    self._phones[addr[0]] = {
                        "ip": addr[0],
                        "name": phone_name,
                        "seen_at": time.monotonic(),
                        "pending_confirm": addr[0] not in self._approved_ips,
                    }
