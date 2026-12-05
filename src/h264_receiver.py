"""Low-latency TCP + Bluetooth RFCOMM server receiving Annex-B H.264 streams and control sync."""

from __future__ import annotations

import json
import socket
import threading
import time
from typing import Callable

try:
    import av  # type: ignore
except ImportError:  # pragma: no cover
    av = None

from .pipeline import FramePipeline


class H264Receiver:
    """Listens on TCP `port` and Bluetooth RFCOMM `bt_channel` for H.264 frames, plus `control_port`."""

    def __init__(
        self,
        host: str,
        port: int,
        pipeline: FramePipeline,
        on_preview_jpeg: Callable[[bytes], None] | None = None,
        control_port: int = 9001,
        on_remote_patch: Callable[[dict], None] | None = None,
        initial_settings: dict | None = None,
        bt_channel: int = 4,
        enable_bluetooth: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.control_port = control_port
        self.bt_channel = bt_channel
        self.enable_bluetooth = enable_bluetooth
        self.pipeline = pipeline
        self.on_preview_jpeg = on_preview_jpeg
        self.on_remote_patch = on_remote_patch
        self._latest_settings: dict = dict(initial_settings or {})
        self.active_clients: int = 0
        self.active_transport: str = ""
        self.active_peer: str = ""
        self.rx_kbps: float = 0.0
        self.total_bytes: int = 0
        self.decode_ms: float = 0.0
        self.bt_active: bool = False
        self.bt_error: str = ""

        self._stop_event = threading.Event()
        self._server_sock: socket.socket | None = None
        self._ctrl_sock: socket.socket | None = None
        self._bt_sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._ctrl_thread: threading.Thread | None = None
        self._bt_thread: threading.Thread | None = None
        self._ctrl_lock = threading.Lock()
        self._ctrl_clients: set[socket.socket] = set()

    def start(self) -> None:
        if av is None:
            raise RuntimeError("PyAV (av) is required for native H.264 receiving")
        if self._thread is not None:
            return
        self._stop_event.clear()

        self._server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_sock.bind((self.host, self.port))
        self._server_sock.listen(2)
        self._server_sock.settimeout(0.5)
        self._thread = threading.Thread(target=self._accept_loop, name="H264Accept", daemon=True)
        self._thread.start()

        self._ctrl_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._ctrl_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._ctrl_sock.bind((self.host, self.control_port))
        self._ctrl_sock.listen(4)
        self._ctrl_sock.settimeout(0.5)
        self._ctrl_thread = threading.Thread(target=self._ctrl_accept_loop, name="CtrlAccept", daemon=True)
        self._ctrl_thread.start()

        self._start_bluetooth()

    def _start_bluetooth(self) -> None:
        if not self.enable_bluetooth:
            return
        if not hasattr(socket, "AF_BLUETOOTH") or not hasattr(socket, "BTPROTO_RFCOMM"):
            self.bt_error = "Bluetooth RFCOMM not supported by Python socket on this OS"
            return
        try:
            bt_sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
            bt_sock.bind(("00:00:00:00:00:00", self.bt_channel))
            bt_sock.listen(1)
            bt_sock.settimeout(0.5)
            self._bt_sock = bt_sock
            self.bt_active = True
            self.bt_error = ""
            self._bt_thread = threading.Thread(target=self._bt_accept_loop, name="BTAccept", daemon=True)
            self._bt_thread.start()
        except OSError as exc:
            self.bt_active = False
            self.bt_error = str(exc)

    def stop(self) -> None:
        self._stop_event.set()
        for sock in (self._server_sock, self._ctrl_sock, self._bt_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self._server_sock = None
        self._ctrl_sock = None
        self._bt_sock = None
        self.bt_active = False
        with self._ctrl_lock:
            for c in list(self._ctrl_clients):
                try:
                    c.close()
                except OSError:
                    pass
            self._ctrl_clients.clear()
        for t in (self._thread, self._ctrl_thread, self._bt_thread):
            if t is not None:
                t.join(timeout=2.0)
        self._thread = None
        self._ctrl_thread = None
        self._bt_thread = None

    def send_settings(self, settings_dict: dict) -> None:
        """Broadcast updated settings as a JSON line to connected native Android clients."""
        self._latest_settings = dict(settings_dict)
        line = (json.dumps(settings_dict) + "\n").encode("utf-8")
        with self._ctrl_lock:
            dead: list[socket.socket] = []
            for conn in self._ctrl_clients:
                try:
                    conn.sendall(line)
                except OSError:
                    dead.append(conn)
            for conn in dead:
                self._ctrl_clients.discard(conn)
                try:
                    conn.close()
                except OSError:
                    pass

    def _ctrl_accept_loop(self) -> None:
        while not self._stop_event.is_set() and self._ctrl_sock is not None:
            try:
                conn, _addr = self._ctrl_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_ctrl_client, args=(conn,), name="CtrlClient", daemon=True)
            t.start()

    def _handle_ctrl_client(self, conn: socket.socket) -> None:
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(2.0)
        with self._ctrl_lock:
            self._ctrl_clients.add(conn)
            if self._latest_settings:
                try:
                    conn.sendall((json.dumps(self._latest_settings) + "\n").encode("utf-8"))
                except OSError:
                    pass

        buf = b""
        try:
            while not self._stop_event.is_set():
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    continue
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    raw_line, buf = buf.split(b"\n", 1)
                    raw_line = raw_line.strip()
                    if not raw_line:
                        continue
                    try:
                        patch = json.loads(raw_line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(patch, dict) and self.on_remote_patch is not None:
                        self.on_remote_patch(patch)
        except OSError:
            pass
        finally:
            with self._ctrl_lock:
                self._ctrl_clients.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _accept_loop(self) -> None:
        while not self._stop_event.is_set() and self._server_sock is not None:
            try:
                conn, _addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(
                target=self._handle_h264_socket, args=(conn, True), name="H264Client", daemon=True
            )
            t.start()

    def _bt_accept_loop(self) -> None:
        while not self._stop_event.is_set() and self._bt_sock is not None:
            try:
                conn, _addr = self._bt_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(
                target=self._handle_h264_socket, args=(conn, False), name="BTH264Client", daemon=True
            )
            t.start()

    def _handle_h264_socket(self, conn: socket.socket, is_tcp: bool) -> None:
        self.active_clients += 1
        self.active_transport = "TCP" if is_tcp else "Bluetooth"
        try:
            peer = conn.getpeername()
            self.active_peer = str(peer[0]) if isinstance(peer, tuple) and peer else str(peer)
        except OSError:
            self.active_peer = ""
        try:
            if is_tcp:
                conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(2.0)
            codec = av.CodecContext.create("h264", "r")
            codec.thread_type = "AUTO"
            win_bytes = 0
            win_start = time.monotonic()

            while not self._stop_event.is_set():
                try:
                    data = conn.recv(65536)
                except socket.timeout:
                    continue
                if not data:
                    break
                nbytes = len(data)
                self.total_bytes += nbytes
                win_bytes += nbytes
                now = time.monotonic()
                elapsed = now - win_start
                if elapsed >= 1.0:
                    self.rx_kbps = round((win_bytes * 8.0) / (elapsed * 1000.0), 1)
                    win_bytes = 0
                    win_start = now

                for packet in codec.parse(data):
                    t0 = time.monotonic()
                    try:
                        frames = codec.decode(packet)
                    except av.AVError:
                        continue
                    for frame in frames:
                        bgr = frame.to_ndarray(format="bgr24")
                        preview_jpeg = self.pipeline.process_bgr(bgr)
                        self.decode_ms = round((time.monotonic() - t0) * 1000.0, 1)
                        if self.on_preview_jpeg is not None and preview_jpeg:
                            self.on_preview_jpeg(preview_jpeg)
        except OSError:
            pass
        finally:
            self.active_clients = max(0, self.active_clients - 1)
            if self.active_clients == 0:
                self.active_transport = ""
                self.active_peer = ""
                self.rx_kbps = 0.0
                self.decode_ms = 0.0
            try:
                conn.close()
            except OSError:
                pass
