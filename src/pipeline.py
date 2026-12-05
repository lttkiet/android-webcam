"""Video frame processing, virtual webcam output, snapshot, and recording pipeline."""

from __future__ import annotations

import datetime as dt
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .config import AppConfig, StreamSettings

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover - handled gracefully at runtime
    cv2 = None
    np = None

try:
    import pyvirtualcam  # type: ignore
except ImportError:  # pragma: no cover - handled gracefully at runtime
    pyvirtualcam = None


class FramePipeline:
    """Thread-safe frame processor feeding virtual camera, preview, snapshots, and MP4 recording."""

    def __init__(self, config: AppConfig, settings: StreamSettings) -> None:
        self.config = config
        self.settings = settings
        self.on_rgb_frame: Callable[[bytes, int, int], None] | None = None
        self._lock = threading.Lock()

        self.latest_jpeg: bytes | None = None
        self.latest_frame_time: float = 0.0
        self.total_frames: int = 0
        self.measured_fps: float = 0.0
        self.source_width: int = 0
        self.source_height: int = 0
        self._fps_window_start: float = time.monotonic()
        self._fps_window_frames: int = 0

        self._vcam: Any = None
        self._vcam_size: tuple[int, int, int] | None = None
        self.vcam_active: bool = False
        self.vcam_device_name: str = ""
        self.vcam_error: str = ""

        self._recorder: Any = None
        self._recorder_size: tuple[int, int] | None = None
        self.is_recording: bool = False
        self.recording_path: Path | None = None
        self.recording_started_at: float | None = None

    def _ensure_vcam(self, width: int, height: int, fps: int) -> None:
        if not self.config.enable_vcam:
            self._close_vcam()
            return
        if pyvirtualcam is None:
            self.vcam_active = False
            self.vcam_error = "pyvirtualcam is not installed"
            return

        target_spec = (width, height, fps)
        if self._vcam is not None and self._vcam_size == target_spec:
            return

        self._close_vcam()
        kwargs: dict[str, Any] = {
            "width": width,
            "height": height,
            "fps": fps,
            "fmt": pyvirtualcam.PixelFormat.RGB,
        }
        if self.config.vcam_device:
            kwargs["device"] = self.config.vcam_device

        try:
            self._vcam = pyvirtualcam.Camera(**kwargs)
            self._vcam_size = target_spec
            self.vcam_active = True
            self.vcam_device_name = getattr(self._vcam, "device", "Virtual Camera")
            self.vcam_error = ""
        except Exception as exc:  # pragma: no cover - depends on OS virtual cam driver
            self._vcam = None
            self._vcam_size = None
            self.vcam_active = False
            self.vcam_device_name = ""
            self.vcam_error = str(exc)

    def _close_vcam(self) -> None:
        if self._vcam is not None:
            try:
                self._vcam.close()
            except Exception:
                pass
        self._vcam = None
        self._vcam_size = None
        self.vcam_active = False

    def _apply_transforms(self, frame_bgr: Any) -> Any:
        rot = self.settings.rotation
        if rot == 90:
            frame_bgr = cv2.rotate(frame_bgr, cv2.ROTATE_90_CLOCKWISE)
        elif rot == 180:
            frame_bgr = cv2.rotate(frame_bgr, cv2.ROTATE_180)
        elif rot == 270:
            frame_bgr = cv2.rotate(frame_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)

        if self.settings.flip_h and self.settings.flip_v:
            frame_bgr = cv2.flip(frame_bgr, -1)
        elif self.settings.flip_h:
            frame_bgr = cv2.flip(frame_bgr, 1)
        elif self.settings.flip_v:
            frame_bgr = cv2.flip(frame_bgr, 0)

        if self.settings.zoom > 1.01:
            zh, zw = frame_bgr.shape[:2]
            crop_w = max(2, int(round(zw / self.settings.zoom)))
            crop_h = max(2, int(round(zh / self.settings.zoom)))
            x1 = max(0, min(zw - crop_w, int(round((zw - crop_w) * self.settings.zoom_x))))
            y1 = max(0, min(zh - crop_h, int(round((zh - crop_h) * self.settings.zoom_y))))
            frame_bgr = frame_bgr[y1 : y1 + crop_h, x1 : x1 + crop_w]

        if self.settings.brightness != 0 or abs(self.settings.contrast - 1.0) > 0.01:
            frame_bgr = cv2.convertScaleAbs(
                frame_bgr, alpha=self.settings.contrast, beta=self.settings.brightness
            )

        if self.settings.grayscale:
            gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            frame_bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        elif abs(self.settings.saturation - 1.0) > 0.01:
            hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv[:, :, 1] = np.clip(hsv[:, :, 1] * self.settings.saturation, 0, 255)
            frame_bgr = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)

        if self.settings.sharpness > 0.01:
            blurred = cv2.GaussianBlur(frame_bgr, (0, 0), sigmaX=1.5)
            frame_bgr = cv2.addWeighted(
                frame_bgr, 1.0 + self.settings.sharpness, blurred, -self.settings.sharpness, 0
            )

        h, w = frame_bgr.shape[:2]
        target_w, target_h = self.settings.width, self.settings.height
        if (w, h) != (target_w, target_h):
            scale = min(target_w / w, target_h / h)
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
            if (new_w, new_h) == (target_w, target_h):
                return resized
            canvas = np.zeros((target_h, target_w, 3), dtype=np.uint8)
            x_off = (target_w - new_w) // 2
            y_off = (target_h - new_h) // 2
            canvas[y_off : y_off + new_h, x_off : x_off + new_w] = resized
            return canvas
        return frame_bgr

    def _record_frame_timing(self) -> None:
        now = time.monotonic()
        self.latest_frame_time = now
        self.total_frames += 1
        self._fps_window_frames += 1
        elapsed = now - self._fps_window_start
        if elapsed >= 1.0:
            self.measured_fps = round(self._fps_window_frames / elapsed, 1)
            self._fps_window_start = now
            self._fps_window_frames = 0

    def _process_bgr_locked(self, frame_bgr: Any, source_jpeg: bytes | None = None) -> bytes:
        sh, sw = frame_bgr.shape[:2]
        self.source_width = int(sw)
        self.source_height = int(sh)
        frame_bgr = self._apply_transforms(frame_bgr)
        h, w = frame_bgr.shape[:2]

        # Feed virtual camera or native UI callback
        frame_rgb = None
        self._ensure_vcam(w, h, self.settings.fps)
        if self._vcam is not None:
            try:
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                self._vcam.send(frame_rgb)
            except Exception as exc:
                self.vcam_error = str(exc)
                self._close_vcam()

        if self.on_rgb_frame is not None:
            if frame_rgb is None:
                frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            self.on_rgb_frame(frame_rgb.tobytes(), w, h)

        # Feed active MP4 recording
        if self.is_recording and self._recorder is not None:
            rec_frame = frame_bgr
            if self._recorder_size and (w, h) != self._recorder_size:
                rec_frame = cv2.resize(frame_bgr, self._recorder_size)
            self._recorder.write(rec_frame)

        needs_reencode = (
            source_jpeg is None
            or self._has_image_adjustments()
            or (w, h) != (self.settings.width, self.settings.height)
        )
        if needs_reencode:
            ok, encoded = cv2.imencode(
                ".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self.settings.quality]
            )
            out_jpeg = encoded.tobytes() if ok else (source_jpeg or b"")
        else:
            out_jpeg = source_jpeg or b""

        if out_jpeg:
            self.latest_jpeg = out_jpeg
        return out_jpeg

    def _has_image_adjustments(self) -> bool:
        s = self.settings
        return (
            s.rotation != 0
            or s.flip_h
            or s.flip_v
            or s.brightness != 0
            or abs(s.contrast - 1.0) > 0.01
            or abs(s.saturation - 1.0) > 0.01
            or s.zoom > 1.01
            or s.sharpness > 0.01
            or s.grayscale
        )

    def process_bgr(self, frame_bgr: Any) -> bytes:
        """Process a decoded BGR frame (e.g. from native H.264), return preview JPEG."""
        with self._lock:
            self._record_frame_timing()
            if cv2 is None or np is None:
                return self.latest_jpeg or b""
            return self._process_bgr_locked(frame_bgr, source_jpeg=None)

    def process_jpeg(self, jpeg_bytes: bytes) -> bytes:
        """Decode incoming JPEG, apply transforms, feed virtual cam & recorder, return preview JPEG."""
        with self._lock:
            self._record_frame_timing()

            needs_transform = self._has_image_adjustments()
            if cv2 is None or np is None or (
                not self.config.enable_vcam and not self.is_recording and not needs_transform
            ):
                self.latest_jpeg = jpeg_bytes
                return jpeg_bytes

            arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
            frame_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame_bgr is None:
                return self.latest_jpeg or jpeg_bytes

            return self._process_bgr_locked(frame_bgr, source_jpeg=jpeg_bytes)

    def save_snapshot(self) -> Path:
        """Save the latest frame as a JPEG file in `config.output_dir`."""
        with self._lock:
            if not self.latest_jpeg:
                raise RuntimeError("No video frame available yet")
            self.config.output_dir.mkdir(parents=True, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            path = self.config.output_dir / f"snapshot_{stamp}.jpg"
            path.write_bytes(self.latest_jpeg)
            return path

    def start_recording(self) -> Path:
        """Start recording the processed stream to an MP4 file."""
        if cv2 is None:
            raise RuntimeError("opencv-python is required for recording")
        with self._lock:
            if self.is_recording and self.recording_path is not None:
                return self.recording_path
            self.config.output_dir.mkdir(parents=True, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            path = self.config.output_dir / f"recording_{stamp}.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            size = (self.settings.width, self.settings.height)
            writer = cv2.VideoWriter(str(path), fourcc, float(self.settings.fps), size)
            if not writer.isOpened():
                raise RuntimeError(f"Failed to open video writer for {path}")
            self._recorder = writer
            self._recorder_size = size
            self.is_recording = True
            self.recording_path = path
            self.recording_started_at = time.monotonic()
            return path

    def stop_recording(self) -> Path | None:
        """Stop an active recording and finalize the MP4 file."""
        with self._lock:
            if not self.is_recording:
                return None
            if self._recorder is not None:
                try:
                    self._recorder.release()
                except Exception:
                    pass
            finished_path = self.recording_path
            self._recorder = None
            self._recorder_size = None
            self.is_recording = False
            self.recording_started_at = None
            return finished_path

    def get_status(self) -> dict:
        """Return a JSON-serializable snapshot of pipeline status."""
        with self._lock:
            connected = (
                self.latest_frame_time > 0
                and (time.monotonic() - self.latest_frame_time) < 3.0
            )
            rec_duration = (
                round(time.monotonic() - self.recording_started_at, 1)
                if self.is_recording and self.recording_started_at is not None
                else 0.0
            )
            return {
                "connected": connected,
                "fps": self.measured_fps,
                "total_frames": self.total_frames,
                "source_width": self.source_width,
                "source_height": self.source_height,
                "vcam_enabled": self.config.enable_vcam,
                "vcam_active": self.vcam_active,
                "vcam_device": self.vcam_device_name,
                "vcam_error": self.vcam_error,
                "is_recording": self.is_recording,
                "recording_file": str(self.recording_path) if self.recording_path else "",
                "recording_duration": rec_duration,
                "output_dir": str(self.config.output_dir),
                "settings": self.settings.to_dict(),
            }

    def close(self) -> None:
        """Release virtual camera and video writer resources."""
        self.stop_recording()
        with self._lock:
            self._close_vcam()
