"""Configuration and shared stream state for Android Webcam."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

RotationAngle = Literal[0, 90, 180, 270]
FacingMode = Literal["environment", "user"]

VALID_ROTATIONS: tuple[int, ...] = (0, 90, 180, 270)
VALID_FACINGS: tuple[str, ...] = ("environment", "user")
RESOLUTION_PRESETS: dict[str, tuple[int, int]] = {
    "360p": (640, 360),
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
}


@dataclass
class AppConfig:
    """Server and output configuration."""

    host: str = "0.0.0.0"
    http_port: int = 8080
    https_port: int = 8443
    h264_port: int = 9000
    control_port: int = 9001
    discovery_port: int = 9002
    bt_channel: int = 4
    enable_bluetooth: bool = True
    width: int = 854
    height: int = 480
    fps: int = 30
    enable_vcam: bool = True
    vcam_device: str | None = None
    output_dir: Path = field(default_factory=lambda: Path.home() / "Videos" / "AndroidWebcam")
    cert_dir: Path = field(default_factory=lambda: Path.home() / ".config" / "android-webcam" / "certs")


@dataclass
class StreamSettings:
    """Mutable runtime camera & transform settings."""

    width: int = 854
    height: int = 480
    fps: int = 30
    quality: int = 65
    facing: FacingMode = "environment"
    flip_h: bool = False
    flip_v: bool = False
    rotation: int = 0
    torch: bool = False
    brightness: int = 0
    contrast: float = 1.0
    saturation: float = 1.0
    zoom: float = 1.0
    zoom_x: float = 0.5
    zoom_y: float = 0.5
    sharpness: float = 0.0
    grayscale: bool = False

    def update(self, patch: dict) -> dict:
        """Apply validated partial updates and return the updated dict."""
        if "width" in patch and isinstance(patch["width"], int) and 160 <= patch["width"] <= 3840:
            self.width = patch["width"]
        if "height" in patch and isinstance(patch["height"], int) and 120 <= patch["height"] <= 2160:
            self.height = patch["height"]
        if "fps" in patch and isinstance(patch["fps"], int) and 5 <= patch["fps"] <= 60:
            self.fps = patch["fps"]
        if "quality" in patch and isinstance(patch["quality"], int) and 10 <= patch["quality"] <= 100:
            self.quality = patch["quality"]
        if "facing" in patch and patch["facing"] in VALID_FACINGS:
            self.facing = patch["facing"]
        if "flip_h" in patch and isinstance(patch["flip_h"], bool):
            self.flip_h = patch["flip_h"]
        if "flip_v" in patch and isinstance(patch["flip_v"], bool):
            self.flip_v = patch["flip_v"]
        if "rotation" in patch and patch["rotation"] in VALID_ROTATIONS:
            self.rotation = int(patch["rotation"])
        if "torch" in patch and isinstance(patch["torch"], bool):
            self.torch = patch["torch"]
        if "brightness" in patch and isinstance(patch["brightness"], (int, float)):
            self.brightness = max(-100, min(100, int(patch["brightness"])))
        if "contrast" in patch and isinstance(patch["contrast"], (int, float)):
            self.contrast = round(max(0.5, min(2.0, float(patch["contrast"]))), 2)
        if "saturation" in patch and isinstance(patch["saturation"], (int, float)):
            self.saturation = round(max(0.0, min(2.0, float(patch["saturation"]))), 2)
        if "zoom" in patch and isinstance(patch["zoom"], (int, float)):
            self.zoom = round(max(1.0, min(3.0, float(patch["zoom"]))), 2)
        if "zoom_x" in patch and isinstance(patch["zoom_x"], (int, float)):
            self.zoom_x = round(max(0.0, min(1.0, float(patch["zoom_x"]))), 2)
        if "zoom_y" in patch and isinstance(patch["zoom_y"], (int, float)):
            self.zoom_y = round(max(0.0, min(1.0, float(patch["zoom_y"]))), 2)
        if "sharpness" in patch and isinstance(patch["sharpness"], (int, float)):
            self.sharpness = round(max(0.0, min(2.0, float(patch["sharpness"]))), 2)
        if "grayscale" in patch and isinstance(patch["grayscale"], bool):
            self.grayscale = patch["grayscale"]
        return self.to_dict()

    def to_dict(self) -> dict:
        return asdict(self)
