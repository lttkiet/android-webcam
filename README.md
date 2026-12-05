# Android Webcam

Use your Android phone's camera as a cross-platform virtual webcam on **Linux** and **Windows**, over **Wi-Fi** or **USB (ADB)** — with no Android app installation required.

## Features

- **Native Android App (Recommended — 30+ FPS H.264)**:
  - Uses Android `Camera2` + hardware `MediaCodec` (`video/avc`) streaming Annex-B H.264 over TCP (`:9000`) to PyAV on the desktop.
  - Supports **USB (`127.0.0.1` via `adb reverse`)** and **Wi-Fi (`<pc-ip>:9000`)**, with Front/Back flip, Torch, and 480p/720p/1080p switching.
- **Browser Fallback (`https://<lan-ip>:8443/cam` or `http://localhost:8080/cam`)**:
  - Works with no app install for quick tests.
- **Virtual Webcam Output**: Feeds `pyvirtualcam` so you can select it in Zoom, Google Meet, Discord, Teams, or OBS.
- **Desktop Preview & Controls**:
  - Live preview in your desktop browser (`http://127.0.0.1:8080/`)
  - **Flip Horizontal / Vertical** and **Rotate (0° / 90° / 180° / 270°)**
- **Snapshot & Recording**: Save `.jpg` snapshots and `.mp4` video recordings to `~/Videos/AndroidWebcam` (configurable).

### Building & Installing the Native Android APK

Requires Android SDK (`platforms;android-34`, `build-tools;35.0.0` or `34.0.0`) and JDK 11+:

```bash
cd tools/android-webcam/android
./build_apk.sh
adb install -r android-webcam.apk
```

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
  sudo modprobe v4l2loopback devices=1 video_nr=2 card_label="AndroidWebcam" exclusive_caps=1
  ```
- **Windows**:
  Install [OBS Studio](https://obsproject.com/) (version 28+ includes the OBS Virtual Camera driver) or [Unity Capture](https://github.com/schellingb/UnityCapture). `pyvirtualcam` detects it automatically.

### 3. (Optional) USB / ADB

Enable **USB Debugging** in Android Developer Options and install Android `platform-tools` (`adb`) on your desktop.

## Usage

```bash
python run.py
```

Common options:

- `--adb` — automatically create the `adb reverse` tunnel and open the camera page on your connected Android phone.
- `--vcam-device /dev/video2` — target a specific `v4l2loopback` device on Linux.
- `--no-vcam` — run in preview & recording mode without a virtual camera.
- `--http-port 8080 --https-port 8443` — customize ports.
- `--output-dir /path/to/saves` — customize snapshot/recording folder.

### Connecting over Wi-Fi

1. Start `python run.py` and open the Desktop Dashboard (`http://127.0.0.1:8080/`).
2. Open the displayed **Wi-Fi URL** (`https://<your-pc-ip>:8443/cam`) in Chrome on your Android phone.
3. Accept the one-time self-signed certificate warning (required by mobile browsers for camera access over LAN).
4. Tap **Start Streaming**.

### Connecting over USB (ADB)

1. Plug your Android phone into your PC via USB (with USB Debugging enabled).
2. Click **Connect via USB (ADB)** in the Desktop Dashboard (or start with `python run.py --adb`).
3. Tap **Start Streaming** on your phone.

## Running Tests

```bash
cd tools/android-webcam
python3 -m unittest discover -s tests -v
```
