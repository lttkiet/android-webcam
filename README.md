# Android Webcam

Use your Android phone's camera as a cross-platform virtual webcam on **Linux** and **Windows**, over **USB (ADB)**, **Wi-Fi**, or **Bluetooth** — powered by a native Android H.264 app and a native PySide6 desktop app.

## Features

- **Native Android App (`android/`)**:
  - Uses Android `Camera2` + hardware `MediaCodec` (`video/avc`) streaming Annex-B H.264 over TCP (`:9000`) or Bluetooth RFCOMM (`ch 4`).
  - Supports **USB (`127.0.0.1` via `adb reverse`)**, **Wi-Fi (UDP auto-discovery + mutual confirmation)**, and **Bluetooth Fast Mode (`360p`, `650 kbps` CBR)**.
  - Front/Back flip, Torch toggle, and 360p/480p/720p/1080p switching.
- **Native Desktop App (`PySide6`)**:
  - Fixed live video preview with **drag-to-pan** and **scroll-wheel zoom**, plus independently scrollable controls.
  - Real-time desktop image processing in OpenCV: **Brightness, Contrast, Saturation, Digital Zoom + Pan X/Y, Sharpness, Grayscale, Flip H/V, Rotate (aspect-ratio preserved)**.
  - **Virtual Webcam Output** via `pyvirtualcam` (Linux `v4l2loopback`, Windows OBS Virtual Camera / Unity Capture).
  - **Snapshot & Recording**: Save `.jpg` snapshots and `.mp4` video recordings to `~/Videos/AndroidWebcam`.

## Prerequisites

### 1. Python dependencies

```bash
cd tools/android-webcam
python3 -m venv .venv
# Linux:
source .venv/bin/activate
# Windows (PowerShell):
# .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### 2. Virtual Camera Driver

- **Linux (`v4l2loopback`)**:
  ```bash
  # Ubuntu / Debian
  sudo apt install v4l2loopback-dkms
  # openSUSE
  # sudo zypper install v4l2loopback-kmp-default v4l2loopback-utils
  sudo modprobe v4l2loopback devices=1 video_nr=2 card_label="AndroidWebcam" exclusive_caps=1
  ```
- **Windows**:
  Install [OBS Studio](https://obsproject.com/) (28+ includes OBS Virtual Camera) or [Unity Capture](https://github.com/schellingb/UnityCapture).

### 3. Build & Install Native Android APK

Requires Android SDK (`platforms;android-34`, `build-tools;35.0.0` or `34.0.0`) and JDK 11+:

```bash
cd tools/android-webcam/android
./build_apk.sh
adb install -r android-webcam.apk
```

## Usage

```bash
python run.py --adb
```

Options:

- `--adb` — set up `adb reverse` tunnels (`:9000`, `:9001`) and launch the Android app automatically.
- `--headless` — run the H.264/Bluetooth/Discovery receiver without opening the PySide6 desktop window.
- `--vcam-device /dev/video2` — target a specific `v4l2loopback` device on Linux.
- `--no-vcam` — run in preview & recording mode without a virtual camera.
- `--output-dir /path/to/saves` — customize snapshot/recording folder.

## Running Tests

```bash
cd tools/android-webcam
python3 -m unittest discover -s tests -v
```
