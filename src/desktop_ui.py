"""Native cross-platform PySide6 desktop UI for Android Webcam."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QImage, QMouseEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import adb
from .config import AppConfig, RESOLUTION_PRESETS, StreamSettings
from .pipeline import FramePipeline
from .server import WebcamServer

DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #0f1117;
    color: #eef1f7;
    font-family: Inter, "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Card {
    background-color: #181b24;
    border: 1px solid #2e3446;
    border-radius: 10px;
}
QLabel#Title {
    font-size: 16px;
    font-weight: 700;
}
QLabel#SectionTitle {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 4px;
}
QLabel#Muted {
    color: #98a2b3;
    font-size: 12px;
}
QLabel#Badge {
    background-color: #222633;
    border: 1px solid #2e3446;
    border-radius: 11px;
    padding: 4px 10px;
    color: #98a2b3;
    font-weight: 600;
    font-size: 12px;
}
QLabel#MonoBox {
    background-color: #222633;
    border: 1px solid #2e3446;
    border-radius: 8px;
    padding: 8px 10px;
    font-family: monospace;
    font-size: 12px;
    color: #cbd5e1;
}
QPushButton {
    background-color: #222633;
    border: 1px solid #2e3446;
    border-radius: 8px;
    padding: 7px 12px;
    font-weight: 600;
}
QPushButton:hover {
    border-color: #4f8cff;
}
QPushButton#Primary {
    background-color: #4f8cff;
    border-color: #4f8cff;
    color: #ffffff;
}
QPushButton#Danger {
    background-color: #ef4444;
    border-color: #ef4444;
    color: #ffffff;
}
QPushButton:checked {
    background-color: #243b6b;
    border-color: #4f8cff;
    color: #cfe0ff;
}
QComboBox {
    background-color: #222633;
    border: 1px solid #2e3446;
    border-radius: 8px;
    padding: 5px 10px;
}
QScrollArea {
    border: none;
    background-color: transparent;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2e3446;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #4f8cff;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #eef1f7;
    border: 2px solid #4f8cff;
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}
QSlider::handle:horizontal:hover {
    background: #ffffff;
    border-color: #7aa8ff;
}
"""


class PreviewLabel(QLabel):
    """Video preview supporting drag-to-pan when zoomed and mouse-wheel zoom."""

    pan_changed = Signal(float, float)
    zoom_changed = Signal(float)

    def __init__(self, settings: StreamSettings) -> None:
        super().__init__(
            "No Phone Connected\n\n"
            "Connect via USB (ADB), switch to Wi-Fi discovery, or pair over Bluetooth,\n"
            "then tap Start Stream on your phone."
        )
        self.settings = settings
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(480, 320)
        self.setStyleSheet(
            "background-color: #08090d; border: 1px solid #2e3446; border-radius: 8px; "
            "color: #98a2b3; padding: 24px; font-size: 13px;"
        )
        self._pixmap: QPixmap | None = None
        self._dragging = False
        self._start_pos = None
        self._start_zx = 0.5
        self._start_zy = 0.5

    def set_frame_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._render_scaled()

    def _render_scaled(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        scaled = self._pixmap.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.setPixmap(scaled)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._render_scaled()

    def update_cursor(self) -> None:
        if self._dragging:
            self.setCursor(Qt.ClosedHandCursor)
        elif self.settings.zoom > 1.01:
            self.setCursor(Qt.OpenHandCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self.settings.zoom > 1.01:
            self._dragging = True
            self._start_pos = event.position()
            self._start_zx = self.settings.zoom_x
            self._start_zy = self.settings.zoom_y
            self.update_cursor()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging and self._start_pos is not None:
            w = max(1, self.width())
            h = max(1, self.height())
            z = max(1.01, self.settings.zoom)
            dx = (event.position().x() - self._start_pos.x()) / (w / z)
            dy = (event.position().y() - self._start_pos.y()) / (h / z)
            nx = max(0.0, min(1.0, round(self._start_zx - dx, 2)))
            ny = max(0.0, min(1.0, round(self._start_zy - dy, 2)))
            self.pan_changed.emit(nx, ny)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._dragging = False
            self.update_cursor()
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = 0.1 if event.angleDelta().y() > 0 else -0.1
        nz = max(1.0, min(3.0, round(self.settings.zoom + delta, 1)))
        if nz != self.settings.zoom:
            self.zoom_changed.emit(nz)
        event.accept()


class MainWindow(QMainWindow):
    """Main native desktop window with fixed video preview and scrollable controls."""

    frame_signal = Signal(bytes, int, int)
    toast_signal = Signal(str)

    def __init__(
        self,
        config: AppConfig,
        settings: StreamSettings,
        pipeline: FramePipeline,
        server: WebcamServer,
    ) -> None:
        super().__init__()
        self.config = config
        self.settings = settings
        self.pipeline = pipeline
        self.server = server
        self._syncing_ui = False

        self.setWindowTitle("Android Webcam")
        self.resize(1220, 760)
        self.setStyleSheet(DARK_STYLE)

        self.frame_signal.connect(self._on_rgb_frame)
        self.toast_signal.connect(self._set_toast)
        self.pipeline.on_rgb_frame = lambda raw, w, h: self.frame_signal.emit(raw, w, h)

        self._build_ui()
        self._sync_controls_from_settings()

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start(750)
        self._refresh_adb_devices()

    def _card(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("Card")
        return frame

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        # Header
        header = QHBoxLayout()
        title = QLabel("Android Webcam")
        title.setObjectName("Title")
        header.addWidget(title)
        header.addStretch()

        self.badge_stream = QLabel("Waiting for phone")
        self.badge_stream.setObjectName("Badge")
        self.badge_fps = QLabel("0.0 FPS")
        self.badge_fps.setObjectName("Badge")
        self.badge_vcam = QLabel("Virtual Cam: —")
        self.badge_vcam.setObjectName("Badge")
        self.badge_rec = QLabel("REC 0.0s")
        self.badge_rec.setObjectName("Badge")
        self.badge_rec.hide()
        for b in (self.badge_stream, self.badge_fps, self.badge_vcam, self.badge_rec):
            header.addWidget(b)
        outer.addLayout(header)

        # Main 2-column split: Left = Fixed Video Card, Right = Scrollable Controls
        body = QHBoxLayout()
        body.setSpacing(14)

        # Left column (ONLY the video preview card, never scrolls)
        left_card = self._card()
        left_layout = QVBoxLayout(left_card)
        left_layout.setContentsMargins(14, 14, 14, 14)
        left_layout.setSpacing(10)

        lbl_prev = QLabel("Live Preview")
        lbl_prev.setObjectName("SectionTitle")
        left_layout.addWidget(lbl_prev)

        self.preview = PreviewLabel(self.settings)
        self.preview.pan_changed.connect(self._on_preview_pan)
        self.preview.zoom_changed.connect(self._on_preview_zoom)
        left_layout.addWidget(self.preview, stretch=1)

        actions = QHBoxLayout()
        self.btn_snapshot = QPushButton("Take Snapshot")
        self.btn_snapshot.setObjectName("Primary")
        self.btn_snapshot.clicked.connect(self._take_snapshot)

        self.btn_record = QPushButton("Start Recording")
        self.btn_record.clicked.connect(self._toggle_recording)

        self.lbl_toast = QLabel("")
        self.lbl_toast.setObjectName("Muted")
        actions.addWidget(self.btn_snapshot)
        actions.addWidget(self.btn_record)
        actions.addWidget(self.lbl_toast, stretch=1)
        left_layout.addLayout(actions)

        self.lbl_vcam_hint = QLabel("")
        self.lbl_vcam_hint.setObjectName("Muted")
        self.lbl_vcam_hint.setWordWrap(True)
        left_layout.addWidget(self.lbl_vcam_hint)

        body.addWidget(left_card, stretch=3)

        # Right column (Scrollable Controls)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(390)
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 6, 0)
        right_layout.setSpacing(12)

        right_layout.addWidget(self._build_connect_card())
        right_layout.addWidget(self._build_controls_card())
        right_layout.addWidget(self._build_tech_card())
        right_layout.addStretch()

        scroll.setWidget(right_container)
        body.addWidget(scroll, stretch=2)
        outer.addLayout(body, stretch=1)

    def _build_connect_card(self) -> QFrame:
        card = self._card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(8)

        t = QLabel("Connect Phone")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)

        self.lbl_conn_info = QLabel("USB: 127.0.0.1:9000\nWi-Fi: loading...\nBluetooth: checking...")
        self.lbl_conn_info.setObjectName("MonoBox")
        self.lbl_conn_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.lbl_conn_info)

        adb_row = QHBoxLayout()
        self.btn_adb_connect = QPushButton("Connect via USB (ADB)")
        self.btn_adb_connect.setObjectName("Primary")
        self.btn_adb_connect.clicked.connect(self._adb_connect)
        self.btn_adb_refresh = QPushButton("Refresh Devices")
        self.btn_adb_refresh.clicked.connect(self._refresh_adb_devices)
        adb_row.addWidget(self.btn_adb_connect)
        adb_row.addWidget(self.btn_adb_refresh)
        lay.addLayout(adb_row)

        self.lbl_adb_devices = QLabel("Checking ADB devices...")
        self.lbl_adb_devices.setObjectName("Muted")
        self.lbl_adb_devices.setWordWrap(True)
        lay.addWidget(self.lbl_adb_devices)

        self.wifi_phones_box = QVBoxLayout()
        lay.addLayout(self.wifi_phones_box)
        self._wifi_phone_ips: list[str] = []
        return card

    def _build_controls_card(self) -> QFrame:
        card = self._card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        t = QLabel("Camera & Image Controls")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)

        # Resolution
        row_res = QHBoxLayout()
        row_res.addWidget(QLabel("Resolution"))
        self.cmb_res = QComboBox()
        for key, (w, h) in RESOLUTION_PRESETS.items():
            self.cmb_res.addItem(f"{key} ({w}x{h})", (w, h))
        self.cmb_res.currentIndexChanged.connect(self._on_res_changed)
        row_res.addWidget(self.cmb_res)
        lay.addLayout(row_res)

        # FPS
        row_fps = QHBoxLayout()
        row_fps.addWidget(QLabel("Target FPS"))
        self.cmb_fps = QComboBox()
        for f in (15, 24, 30, 60):
            self.cmb_fps.addItem(f"{f} FPS", f)
        self.cmb_fps.currentIndexChanged.connect(self._on_fps_changed)
        row_fps.addWidget(self.cmb_fps)
        lay.addLayout(row_fps)

        # Phone camera & Torch
        row_cam = QHBoxLayout()
        row_cam.addWidget(QLabel("Phone Camera"))
        self.btn_back = QPushButton("Back")
        self.btn_back.setCheckable(True)
        self.btn_front = QPushButton("Front")
        self.btn_front.setCheckable(True)
        self.btn_torch = QPushButton("Torch")
        self.btn_torch.setCheckable(True)
        self.btn_back.clicked.connect(lambda: self._apply_patch({"facing": "environment"}))
        self.btn_front.clicked.connect(lambda: self._apply_patch({"facing": "user"}))
        self.btn_torch.clicked.connect(lambda: self._apply_patch({"torch": not self.settings.torch}))
        row_cam.addWidget(self.btn_back)
        row_cam.addWidget(self.btn_front)
        row_cam.addWidget(self.btn_torch)
        lay.addLayout(row_cam)

        # Transform
        row_tr = QHBoxLayout()
        row_tr.addWidget(QLabel("Transform"))
        self.btn_flip_h = QPushButton("Flip H")
        self.btn_flip_h.setCheckable(True)
        self.btn_flip_v = QPushButton("Flip V")
        self.btn_flip_v.setCheckable(True)
        self.btn_rotate = QPushButton("Rotate 0°")
        self.btn_flip_h.clicked.connect(lambda: self._apply_patch({"flip_h": not self.settings.flip_h}))
        self.btn_flip_v.clicked.connect(lambda: self._apply_patch({"flip_v": not self.settings.flip_v}))
        self.btn_rotate.clicked.connect(lambda: self._apply_patch({"rotation": (self.settings.rotation + 90) % 360}))
        row_tr.addWidget(self.btn_flip_h)
        row_tr.addWidget(self.btn_flip_v)
        row_tr.addWidget(self.btn_rotate)
        lay.addLayout(row_tr)

        # Sliders
        self.sld_bright, self.lbl_bright = self._add_slider(lay, "Brightness", -100, 100, 0, lambda v: self._apply_patch({"brightness": v}))
        self.sld_contrast, self.lbl_contrast = self._add_slider(lay, "Contrast", 50, 200, 100, lambda v: self._apply_patch({"contrast": v / 100.0}), fmt=lambda v: f"{v/100:.2f}x")
        self.sld_sat, self.lbl_sat = self._add_slider(lay, "Saturation", 0, 200, 100, lambda v: self._apply_patch({"saturation": v / 100.0}), fmt=lambda v: f"{v/100:.2f}x")
        self.sld_zoom, self.lbl_zoom = self._add_slider(lay, "Digital Zoom", 10, 30, 10, lambda v: self._apply_patch({"zoom": v / 10.0}), fmt=lambda v: f"{v/10:.1f}x")
        self.sld_zx, self.lbl_zx = self._add_slider(lay, "Zoom Pan X", 0, 100, 50, lambda v: self._apply_patch({"zoom_x": v / 100.0}), fmt=lambda v: f"{v}%")
        self.sld_zy, self.lbl_zy = self._add_slider(lay, "Zoom Pan Y", 0, 100, 50, lambda v: self._apply_patch({"zoom_y": v / 100.0}), fmt=lambda v: f"{v}%")
        self.sld_sharp, self.lbl_sharp = self._add_slider(lay, "Sharpness", 0, 20, 0, lambda v: self._apply_patch({"sharpness": v / 10.0}), fmt=lambda v: f"{v/10:.1f}")

        # Effects & separated Reset action
        row_fx = QHBoxLayout()
        self.btn_gray = QPushButton("Grayscale")
        self.btn_gray.setCheckable(True)
        self.btn_gray.clicked.connect(lambda: self._apply_patch({"grayscale": not self.settings.grayscale}))
        row_fx.addWidget(self.btn_gray)
        lay.addLayout(row_fx)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("background-color: #2e3446; max-height: 1px; margin-top: 4px;")
        lay.addWidget(sep)

        btn_reset = QPushButton("Reset Image Adjustments")
        btn_reset.setStyleSheet("color: #fca5a5; border-color: #5b2b2b;")
        btn_reset.clicked.connect(self._reset_image)
        lay.addWidget(btn_reset)
        return card

    def _add_slider(self, parent_layout: QVBoxLayout, name: str, lo: int, hi: int, val: int, on_change: Any, fmt: Any = None) -> tuple[QSlider, QLabel]:
        row = QHBoxLayout()
        lbl = QLabel(f"{name}: {fmt(val) if fmt else val}")
        lbl.setMinimumWidth(135)
        sld = QSlider(Qt.Horizontal)
        sld.setRange(lo, hi)
        sld.setValue(val)

        def handle(v: int) -> None:
            lbl.setText(f"{name}: {fmt(v) if fmt else v}")
            if not self._syncing_ui:
                on_change(v)

        sld.valueChanged.connect(handle)
        row.addWidget(lbl)
        row.addWidget(sld, stretch=1)
        parent_layout.addLayout(row)
        return sld, lbl

    def _build_tech_card(self) -> QFrame:
        card = self._card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(6)
        t = QLabel("Technical Details")
        t.setObjectName("SectionTitle")
        lay.addWidget(t)
        self.lbl_tech = QLabel("Waiting for telemetry...")
        self.lbl_tech.setObjectName("MonoBox")
        self.lbl_tech.setWordWrap(True)
        self.lbl_tech.setFont(QFont("monospace", 10))
        lay.addWidget(self.lbl_tech)
        return card

    def _apply_patch(self, patch: dict) -> None:
        self.settings.update(patch)
        self.server.notify_settings_changed()
        self._sync_controls_from_settings()

    def _sync_controls_from_settings(self) -> None:
        self._syncing_ui = True
        try:
            s = self.settings
            for i in range(self.cmb_res.count()):
                if self.cmb_res.itemData(i) == (s.width, s.height):
                    self.cmb_res.setCurrentIndex(i)
                    break
            for i in range(self.cmb_fps.count()):
                if self.cmb_fps.itemData(i) == s.fps:
                    self.cmb_fps.setCurrentIndex(i)
                    break
            self.btn_back.setChecked(s.facing == "environment")
            self.btn_front.setChecked(s.facing == "user")
            self.btn_torch.setChecked(s.torch)
            self.btn_flip_h.setChecked(s.flip_h)
            self.btn_flip_v.setChecked(s.flip_v)
            self.btn_rotate.setText(f"Rotate {s.rotation}°")
            self.btn_gray.setChecked(s.grayscale)

            self.sld_bright.setValue(s.brightness)
            self.sld_contrast.setValue(int(round(s.contrast * 100)))
            self.sld_sat.setValue(int(round(s.saturation * 100)))
            self.sld_zoom.setValue(int(round(s.zoom * 10)))
            self.sld_zx.setValue(int(round(s.zoom_x * 100)))
            self.sld_zy.setValue(int(round(s.zoom_y * 100)))
            self.sld_sharp.setValue(int(round(s.sharpness * 10)))
            self.preview.update_cursor()
        finally:
            self._syncing_ui = False

    def _on_res_changed(self) -> None:
        if self._syncing_ui:
            return
        data = self.cmb_res.currentData()
        if data:
            self._apply_patch({"width": data[0], "height": data[1]})

    def _on_fps_changed(self) -> None:
        if self._syncing_ui:
            return
        fps = self.cmb_fps.currentData()
        if fps:
            self._apply_patch({"fps": int(fps)})

    def _on_preview_pan(self, zx: float, zy: float) -> None:
        self._apply_patch({"zoom_x": zx, "zoom_y": zy})

    def _on_preview_zoom(self, zoom: float) -> None:
        self._apply_patch({"zoom": zoom})

    def _reset_image(self) -> None:
        self._apply_patch(
            {
                "flip_h": False,
                "flip_v": False,
                "rotation": 0,
                "brightness": 0,
                "contrast": 1.0,
                "saturation": 1.0,
                "zoom": 1.0,
                "zoom_x": 0.5,
                "zoom_y": 0.5,
                "sharpness": 0.0,
                "grayscale": False,
            }
        )

    def _on_rgb_frame(self, raw_rgb: bytes, w: int, h: int) -> None:
        img = QImage(raw_rgb, w, h, w * 3, QImage.Format_RGB888)
        self.preview.set_frame_pixmap(QPixmap.fromImage(img))

    def _set_toast(self, text: str) -> None:
        self.lbl_toast.setText(text)

    def _take_snapshot(self) -> None:
        try:
            path = self.pipeline.save_snapshot()
            self._set_toast(f"Saved: {path.name}")
        except RuntimeError as exc:
            self._set_toast(str(exc))

    def _toggle_recording(self) -> None:
        if self.pipeline.is_recording:
            path = self.pipeline.stop_recording()
            self.btn_record.setText("Start Recording")
            self.btn_record.setObjectName("")
            self.btn_record.setStyle(self.btn_record.style())
            self._set_toast(f"Saved: {path.name}" if path else "Stopped")
        else:
            try:
                self.pipeline.start_recording()
                self.btn_record.setText("Stop Recording")
                self.btn_record.setObjectName("Danger")
                self.btn_record.setStyle(self.btn_record.style())
                self._set_toast("Recording...")
            except RuntimeError as exc:
                self._set_toast(str(exc))

    def _adb_connect(self) -> None:
        self.btn_adb_connect.setEnabled(False)

        def worker() -> None:
            ok1, msg = adb.setup_reverse_tunnel(self.config.http_port)
            adb.setup_reverse_tunnel(self.config.h264_port)
            adb.setup_reverse_tunnel(self.config.control_port)
            if ok1:
                launched, lmsg = adb.launch_native_app()
                self.toast_signal.emit("USB ready & launched app" if launched else f"USB ready ({lmsg})")
            else:
                self.toast_signal.emit(f"ADB error: {msg}")
            self._refresh_adb_devices()

        threading.Thread(target=worker, daemon=True).start()
        QTimer.singleShot(1200, lambda: self.btn_adb_connect.setEnabled(True))

    def _refresh_adb_devices(self) -> None:
        def worker() -> None:
            ok, devs, msg = adb.list_devices()
            if not ok:
                text = msg or "ADB not available"
            elif not devs:
                text = "No USB Android devices detected."
            else:
                text = "USB Devices: " + ", ".join(f"{d.model or d.serial} ({d.state})" for d in devs)
            QTimer.singleShot(0, lambda: self.lbl_adb_devices.setText(text))

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_status(self) -> None:
        st = self.server.get_full_status()
        connected = bool(st.get("connected")) or int(st.get("phone_clients") or 0) > 0
        if st.get("active_transport"):
            peer = f" ({st['active_peer']})" if st.get("active_peer") else ""
            self.badge_stream.setText(f"Connected: {st['active_transport']}{peer}")
            self.badge_stream.setStyleSheet("color: #22c55e; border-color: #22c55e;")
        elif connected:
            self.badge_stream.setText("Phone Connected")
            self.badge_stream.setStyleSheet("color: #22c55e; border-color: #22c55e;")
        else:
            self.badge_stream.setText("Waiting for phone")
            self.badge_stream.setStyleSheet("")

        self.badge_fps.setText(f"{float(st.get('fps') or 0):.1f} FPS")

        if not st.get("vcam_enabled"):
            self.badge_vcam.setText("Virtual Cam: Disabled")
            self.lbl_vcam_hint.setText("Virtual camera disabled (--no-vcam).")
        elif st.get("vcam_active"):
            self.badge_vcam.setText(f"Virtual Cam: {st.get('vcam_device') or 'Active'}")
            self.badge_vcam.setStyleSheet("color: #22c55e; border-color: #22c55e;")
            self.lbl_vcam_hint.setText(f"Outputting to {st.get('vcam_device')} (Zoom / Meet / Discord / OBS).")
        else:
            self.badge_vcam.setText("Virtual Cam: Not Active")
            err = st.get("vcam_error")
            self.lbl_vcam_hint.setText(f"Virtual cam: {err}" if err else "Virtual cam activates on first frame.")

        if st.get("is_recording"):
            self.badge_rec.show()
            self.badge_rec.setText(f"REC {float(st.get('recording_duration') or 0):.1f}s")
            self.badge_rec.setStyleSheet("color: #ef4444; border-color: #ef4444;")
        else:
            self.badge_rec.hide()

        wifi_addrs = st.get("native_wifi_addrs") or [f"127.0.0.1:{self.config.h264_port}"]
        bt_line = (
            f"Bluetooth: RFCOMM ch{st.get('bt_channel')} (Listening)"
            if st.get("bt_active")
            else f"Bluetooth: Unavailable ({st.get('bt_error') or 'disabled'})"
        )
        self.lbl_conn_info.setText(
            f"USB (ADB): {st.get('native_usb_addr')}\n"
            f"Wi-Fi    : {wifi_addrs[0]}\n"
            f"{bt_line}\n"
            f"Web UI   : http://127.0.0.1:{self.config.http_port}/"
        )

        # Update discovered Wi-Fi phones if changed
        phones = st.get("discovered_phones") or []
        ips = [f"{p['ip']}:{p.get('approved')}" for p in phones]
        if ips != self._wifi_phone_ips:
            self._wifi_phone_ips = ips
            while self.wifi_phones_box.count():
                item = self.wifi_phones_box.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            for p in phones:
                row_w = QWidget()
                row_l = QHBoxLayout(row_w)
                row_l.setContentsMargins(0, 2, 0, 2)
                row_l.addWidget(QLabel(f"{p['name']} ({p['ip']})"), stretch=1)
                btn = QPushButton("Invite Again" if p.get("approved") else "Confirm & Connect")
                if not p.get("approved"):
                    btn.setObjectName("Primary")
                ip_val = p["ip"]
                btn.clicked.connect(lambda _=False, target=ip_val: self._confirm_wifi(target))
                row_l.addWidget(btn)
                self.wifi_phones_box.addWidget(row_w)

        src = f"{st['source_width']}x{st['source_height']}" if st.get("source_width") else "—"
        rx_mbps = float(st.get("rx_kbps") or 0) / 1000.0
        total_mb = float(st.get("total_bytes") or 0) / (1024 * 1024)
        self.lbl_tech.setText(
            f"Transport : {st.get('active_transport') or 'None'} {st.get('active_peer') or ''}\n"
            f"Codec     : {st.get('codec') or 'Idle'} | Decode: {float(st.get('decode_ms') or 0):.1f} ms\n"
            f"Source    : {src} -> Output: {self.settings.width}x{self.settings.height}@{self.settings.fps}fps\n"
            f"Bitrate   : {rx_mbps:.2f} Mbps | Total: {total_mb:.2f} MB | Frames: {st.get('total_frames', 0)}\n"
            f"Ports     : H.264 :{self.config.h264_port} | Ctrl :{self.config.control_port} | UDP :{self.config.discovery_port}"
        )

    def _confirm_wifi(self, ip: str) -> None:
        ok = self.server.confirm_wifi_phone(ip)
        self._set_toast(f"Sent Wi-Fi invite to {ip}" if ok else f"Failed to invite {ip}")


def run_desktop_app(
    config: AppConfig,
    settings: StreamSettings,
    pipeline: FramePipeline,
    server: WebcamServer,
    auto_adb: bool = False,
) -> None:
    """Start the background server and run the PySide6 native desktop UI."""
    loop = asyncio.new_event_loop()
    ready = threading.Event()
    err_holder: list[BaseException] = []

    def server_thread() -> None:
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(server.start())
            ready.set()
            loop.run_forever()
        except BaseException as exc:
            err_holder.append(exc)
            ready.set()
        finally:
            loop.run_until_complete(server.stop())
            loop.close()

    t = threading.Thread(target=server_thread, name="ServerLoop", daemon=True)
    t.start()
    ready.wait(timeout=10.0)
    if err_holder:
        raise err_holder[0]

    if auto_adb:
        def init_adb() -> None:
            ok, _ = adb.setup_reverse_tunnel(config.http_port)
            adb.setup_reverse_tunnel(config.h264_port)
            adb.setup_reverse_tunnel(config.control_port)
            if ok:
                adb.launch_native_app()

        threading.Thread(target=init_adb, daemon=True).start()

    app = QApplication.instance() or QApplication([])
    win = MainWindow(config, settings, pipeline, server)
    win.show()
    try:
        app.exec()
    finally:
        pipeline.on_rgb_frame = None
        loop.call_soon_threadsafe(loop.stop)
        t.join(timeout=3.0)
