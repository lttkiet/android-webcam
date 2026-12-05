(() => {
  const previewBox = document.getElementById("preview-box");
  const previewImg = document.getElementById("preview-img");
  const placeholder = document.getElementById("preview-placeholder");
  const badgeStream = document.getElementById("badge-stream");
  const badgeFps = document.getElementById("badge-fps");
  const badgeVcam = document.getElementById("badge-vcam");
  const badgeRec = document.getElementById("badge-rec");
  const vcamHint = document.getElementById("vcam-hint");

  const wifiUrlEl = document.getElementById("wifi-url");
  const usbUrlEl = document.getElementById("usb-url");
  const nativeUsbEl = document.getElementById("native-usb");
  const nativeWifiEl = document.getElementById("native-wifi");
  const wifiPhonesEl = document.getElementById("wifi-phones");
  const btStatusEl = document.getElementById("bt-status");
  const techDetailsEl = document.getElementById("tech-details");
  const adbDevicesEl = document.getElementById("adb-devices");

  const selRes = document.getElementById("sel-res");
  const selFps = document.getElementById("sel-fps");
  const rngQuality = document.getElementById("rng-quality");
  const lblQuality = document.getElementById("lbl-quality");

  const btnFacingEnv = document.getElementById("btn-facing-env");
  const btnFacingUser = document.getElementById("btn-facing-user");
  const btnTorch = document.getElementById("btn-torch");
  const btnFlipH = document.getElementById("btn-flip-h");
  const btnFlipV = document.getElementById("btn-flip-v");
  const btnRotate = document.getElementById("btn-rotate");
  const rngBrightness = document.getElementById("rng-brightness");
  const lblBrightness = document.getElementById("lbl-brightness");
  const rngContrast = document.getElementById("rng-contrast");
  const lblContrast = document.getElementById("lbl-contrast");
  const rngSaturation = document.getElementById("rng-saturation");
  const lblSaturation = document.getElementById("lbl-saturation");
  const rngZoom = document.getElementById("rng-zoom");
  const lblZoom = document.getElementById("lbl-zoom");
  const rngZoomX = document.getElementById("rng-zoom-x");
  const lblZoomX = document.getElementById("lbl-zoom-x");
  const rngZoomY = document.getElementById("rng-zoom-y");
  const lblZoomY = document.getElementById("lbl-zoom-y");
  const rngSharpness = document.getElementById("rng-sharpness");
  const lblSharpness = document.getElementById("lbl-sharpness");
  const btnGrayscale = document.getElementById("btn-grayscale");
  const btnResetImg = document.getElementById("btn-reset-img");

  const btnSnapshot = document.getElementById("btn-snapshot");
  const btnRecord = document.getElementById("btn-record");
  const btnCopyWifi = document.getElementById("btn-copy-wifi");
  const btnAdbConnect = document.getElementById("btn-adb-connect");
  const btnAdbRefresh = document.getElementById("btn-adb-refresh");

  const toastEl = document.getElementById("toast");

  let currentSettings = {
    width: 854,
    height: 480,
    fps: 30,
    quality: 65,
    facing: "environment",
    flip_h: false,
    flip_v: false,
    rotation: 0,
    torch: false,
    brightness: 0,
    contrast: 1.0,
    saturation: 1.0,
    zoom: 1.0,
    zoom_x: 0.5,
    zoom_y: 0.5,
    sharpness: 0.0,
    grayscale: false,
  };
  let isRecording = false;
  let lastObjectUrl = null;
  let ws = null;
  let toastTimer = null;

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 3200);
  }

  function applySettingsUI(s) {
    currentSettings = Object.assign({}, currentSettings, s);
    selRes.value = `${currentSettings.width}x${currentSettings.height}`;
    selFps.value = String(currentSettings.fps);
    rngQuality.value = String(currentSettings.quality);
    lblQuality.textContent = String(currentSettings.quality);

    btnFacingEnv.classList.toggle("active", currentSettings.facing === "environment");
    btnFacingUser.classList.toggle("active", currentSettings.facing === "user");
    btnTorch.classList.toggle("active", Boolean(currentSettings.torch));
    btnFlipH.classList.toggle("active", Boolean(currentSettings.flip_h));
    btnFlipV.classList.toggle("active", Boolean(currentSettings.flip_v));
    btnRotate.textContent = `Rotate ${currentSettings.rotation}°`;

    rngBrightness.value = String(currentSettings.brightness || 0);
    lblBrightness.textContent = String(currentSettings.brightness || 0);
    rngContrast.value = String(currentSettings.contrast != null ? currentSettings.contrast : 1.0);
    lblContrast.textContent = Number(rngContrast.value).toFixed(2);
    rngSaturation.value = String(currentSettings.saturation != null ? currentSettings.saturation : 1.0);
    lblSaturation.textContent = Number(rngSaturation.value).toFixed(2);
    rngZoom.value = String(currentSettings.zoom != null ? currentSettings.zoom : 1.0);
    lblZoom.textContent = Number(rngZoom.value).toFixed(1);
    const zxPct = Math.round((currentSettings.zoom_x != null ? currentSettings.zoom_x : 0.5) * 100);
    rngZoomX.value = String(zxPct);
    lblZoomX.textContent = String(zxPct);
    const zyPct = Math.round((currentSettings.zoom_y != null ? currentSettings.zoom_y : 0.5) * 100);
    rngZoomY.value = String(zyPct);
    lblZoomY.textContent = String(zyPct);
    if (previewBox) {
      previewBox.classList.toggle("pannable", Number(rngZoom.value) > 1.01);
    }
    rngSharpness.value = String(currentSettings.sharpness != null ? currentSettings.sharpness : 0.0);
    lblSharpness.textContent = Number(rngSharpness.value).toFixed(1);
    btnGrayscale.classList.toggle("active", Boolean(currentSettings.grayscale));
  }

  async function updateSettings(patch) {
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const data = await res.json();
      if (data.ok && data.settings) {
        applySettingsUI(data.settings);
      }
    } catch (err) {
      showToast("Failed to update settings");
    }
  }

  function connectDesktopWs() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/desktop`);
    ws.binaryType = "blob";

    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === "settings" && msg.settings) {
            applySettingsUI(msg.settings);
          }
        } catch (e) {}
        return;
      }
      const nextUrl = URL.createObjectURL(ev.data);
      previewImg.src = nextUrl;
      previewImg.style.display = "block";
      placeholder.style.display = "none";
      if (lastObjectUrl) {
        URL.revokeObjectURL(lastObjectUrl);
      }
      lastObjectUrl = nextUrl;
    };

    ws.onclose = () => {
      setTimeout(connectDesktopWs, 1500);
    };
  }

  async function pollStatus() {
    try {
      const res = await fetch("/api/status");
      const st = await res.json();

      const isConnected = Boolean(st.connected) || Number(st.phone_clients || 0) > 0;
      if (st.active_transport) {
        const peer = st.active_peer ? ` (${st.active_peer})` : "";
        badgeStream.textContent = `Connected: ${st.active_transport}${peer}`;
      } else {
        badgeStream.textContent = isConnected ? "Phone Connected" : "Waiting for phone";
      }
      badgeStream.classList.toggle("ok", isConnected);
      badgeFps.textContent = `${Number(st.fps || 0).toFixed(1)} FPS`;

      if (!st.vcam_enabled) {
        badgeVcam.textContent = "Virtual Cam: Disabled";
        badgeVcam.className = "badge";
        vcamHint.textContent = "Virtual camera output is disabled (--no-vcam).";
      } else if (st.vcam_active) {
        badgeVcam.textContent = `Virtual Cam: ${st.vcam_device || "Active"}`;
        badgeVcam.className = "badge ok";
        vcamHint.textContent = `Outputting to ${st.vcam_device || "virtual camera"} — select it in Zoom, Meet, Discord, or OBS.`;
      } else {
        badgeVcam.textContent = "Virtual Cam: Not Active";
        badgeVcam.className = "badge warn";
        vcamHint.textContent = st.vcam_error
          ? `Virtual camera note: ${st.vcam_error}`
          : "Virtual camera activates automatically when the first frame arrives.";
      }

      isRecording = Boolean(st.is_recording);
      badgeRec.style.display = isRecording ? "inline-flex" : "none";
      badgeRec.classList.toggle("rec", isRecording);
      if (isRecording) {
        badgeRec.textContent = `REC ${Number(st.recording_duration || 0).toFixed(1)}s`;
        btnRecord.textContent = "Stop Recording";
        btnRecord.classList.add("danger");
      } else {
        btnRecord.textContent = "Start Recording";
        btnRecord.classList.remove("danger");
      }

      if (nativeUsbEl && st.native_usb_addr) {
        nativeUsbEl.textContent = st.native_usb_addr;
      }
      if (nativeWifiEl) {
        nativeWifiEl.textContent =
          Array.isArray(st.native_wifi_addrs) && st.native_wifi_addrs.length > 0
            ? st.native_wifi_addrs[0]
            : `127.0.0.1:${st.h264_port || 9000}`;
      }
      if (wifiPhonesEl) {
        if (Array.isArray(st.discovered_phones) && st.discovered_phones.length > 0) {
          wifiPhonesEl.innerHTML = "";
          st.discovered_phones.forEach((p) => {
            const row = document.createElement("div");
            row.style.display = "flex";
            row.style.alignItems = "center";
            row.style.justifyContent = "space-between";
            row.style.gap = "8px";
            row.style.marginTop = "6px";
            const label = document.createElement("span");
            label.textContent = `${p.name} (${p.ip})${p.approved ? " — Confirmed" : " — Pending"}`;
            const btn = document.createElement("button");
            btn.textContent = p.approved ? "Invite Again" : "Confirm & Connect";
            btn.className = p.approved ? "" : "primary";
            btn.style.padding = "4px 10px";
            btn.onclick = async () => {
              const res = await fetch("/api/wifi/confirm", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ ip: p.ip }),
              });
              const data = await res.json();
              showToast(data.ok ? `Confirmed ${p.name} (${p.ip}) & sent invite` : "Confirm failed");
              pollStatus();
            };
            row.appendChild(label);
            row.appendChild(btn);
            wifiPhonesEl.appendChild(row);
          });
        } else {
          wifiPhonesEl.textContent = "Wi-Fi Discovery: Listening on UDP :9002";
        }
      }
      if (btStatusEl) {
        btStatusEl.textContent = st.bt_active
          ? `Bluetooth: RFCOMM Channel ${st.bt_channel} (Listening)`
          : `Bluetooth: Unavailable (${st.bt_error || "disabled"})`;
      }
      if (techDetailsEl) {
        const srcRes = st.source_width && st.source_height ? `${st.source_width}x${st.source_height}` : "—";
        const outRes = st.settings ? `${st.settings.width}x${st.settings.height}@${st.settings.fps}fps` : "—";
        const rxMbps = ((Number(st.rx_kbps || 0)) / 1000).toFixed(2);
        const totalMb = ((Number(st.total_bytes || 0)) / (1024 * 1024)).toFixed(2);
        const vcamInfo = !st.vcam_enabled
          ? "Disabled (--no-vcam)"
          : st.vcam_active
            ? `Active (${st.vcam_device || "Virtual Cam"})`
            : `Inactive (${st.vcam_error || "waiting for frame"})`;
        techDetailsEl.textContent =
          `Transport : ${st.active_transport || "None"}${st.active_peer ? ` (${st.active_peer})` : ""}\n` +
          `Codec     : ${st.codec || "Idle"} | Decode: ${Number(st.decode_ms || 0).toFixed(1)} ms\n` +
          `Source    : ${srcRes} -> Output: ${outRes} (rot ${st.settings ? st.settings.rotation : 0}°)\n` +
          `Bitrate   : ${rxMbps} Mbps (${Number(st.rx_kbps || 0).toFixed(0)} kbps) | Total: ${totalMb} MB | Frames: ${st.total_frames || 0}\n` +
          `Ports     : HTTP :8080 | HTTPS :8443 | H.264 :${st.h264_port || 9000} | Ctrl :${st.control_port || 9001} | BT ch${st.bt_channel || 4}\n` +
          `VirtualCam: ${vcamInfo}`;
      }
      if (Array.isArray(st.wifi_urls) && st.wifi_urls.length > 0) {
        wifiUrlEl.textContent = st.wifi_urls[0];
      } else {
        wifiUrlEl.textContent = `https://127.0.0.1:${location.port || 8443}/cam`;
      }
      if (st.usb_url) {
        usbUrlEl.textContent = st.usb_url;
      }
    } catch (e) {}
  }

  async function refreshAdbDevices() {
    adbDevicesEl.textContent = "Checking ADB devices...";
    try {
      const res = await fetch("/api/adb/devices");
      const data = await res.json();
      if (!data.ok) {
        adbDevicesEl.textContent = data.message || "ADB not available";
        return;
      }
      if (!data.devices || data.devices.length === 0) {
        adbDevicesEl.textContent = "No USB Android devices detected.";
        return;
      }
      adbDevicesEl.textContent = data.devices
        .map((d) => `${d.model || d.serial} (${d.state})`)
        .join(", ");
    } catch (err) {
      adbDevicesEl.textContent = "Failed to query ADB";
    }
  }

  selRes.addEventListener("change", () => {
    const [w, h] = selRes.value.split("x").map(Number);
    updateSettings({ width: w, height: h });
  });

  selFps.addEventListener("change", () => {
    updateSettings({ fps: Number(selFps.value) });
  });

  rngQuality.addEventListener("input", () => {
    lblQuality.textContent = rngQuality.value;
  });
  rngQuality.addEventListener("change", () => {
    updateSettings({ quality: Number(rngQuality.value) });
  });

  btnFacingEnv.addEventListener("click", () => updateSettings({ facing: "environment" }));
  btnFacingUser.addEventListener("click", () => updateSettings({ facing: "user" }));
  btnTorch.addEventListener("click", () => updateSettings({ torch: !currentSettings.torch }));
  btnFlipH.addEventListener("click", () => updateSettings({ flip_h: !currentSettings.flip_h }));
  btnFlipV.addEventListener("click", () => updateSettings({ flip_v: !currentSettings.flip_v }));
  btnRotate.addEventListener("click", () => {
    const next = (currentSettings.rotation + 90) % 360;
    updateSettings({ rotation: next });
  });

  rngBrightness.addEventListener("input", () => { lblBrightness.textContent = rngBrightness.value; });
  rngBrightness.addEventListener("change", () => updateSettings({ brightness: Number(rngBrightness.value) }));

  rngContrast.addEventListener("input", () => { lblContrast.textContent = Number(rngContrast.value).toFixed(2); });
  rngContrast.addEventListener("change", () => updateSettings({ contrast: Number(rngContrast.value) }));

  rngSaturation.addEventListener("input", () => { lblSaturation.textContent = Number(rngSaturation.value).toFixed(2); });
  rngSaturation.addEventListener("change", () => updateSettings({ saturation: Number(rngSaturation.value) }));

  rngZoom.addEventListener("input", () => { lblZoom.textContent = Number(rngZoom.value).toFixed(1); });
  rngZoom.addEventListener("change", () => updateSettings({ zoom: Number(rngZoom.value) }));

  rngZoomX.addEventListener("input", () => { lblZoomX.textContent = rngZoomX.value; });
  rngZoomX.addEventListener("change", () => updateSettings({ zoom_x: Number(rngZoomX.value) / 100 }));

  rngZoomY.addEventListener("input", () => { lblZoomY.textContent = rngZoomY.value; });
  rngZoomY.addEventListener("change", () => updateSettings({ zoom_y: Number(rngZoomY.value) / 100 }));

  rngSharpness.addEventListener("input", () => { lblSharpness.textContent = Number(rngSharpness.value).toFixed(1); });
  rngSharpness.addEventListener("change", () => updateSettings({ sharpness: Number(rngSharpness.value) }));

  btnGrayscale.addEventListener("click", () => updateSettings({ grayscale: !currentSettings.grayscale }));
  btnResetImg.addEventListener("click", () =>
    updateSettings({
      flip_h: false,
      flip_v: false,
      rotation: 0,
      brightness: 0,
      contrast: 1.0,
      saturation: 1.0,
      zoom: 1.0,
      zoom_x: 0.5,
      zoom_y: 0.5,
      sharpness: 0.0,
      grayscale: false,
    })
  );

  // Drag on preview to pan zoomed area (+ scroll wheel to zoom)
  if (previewBox) {
    let dragging = false;
    let startX = 0;
    let startY = 0;
    let startZx = 0.5;
    let startZy = 0.5;
    let lastSendAt = 0;

    function clamp01(v) {
      return Math.max(0, Math.min(1, Math.round(v * 100) / 100));
    }

    previewBox.addEventListener("pointerdown", (ev) => {
      if ((currentSettings.zoom || 1.0) <= 1.01) return;
      dragging = true;
      startX = ev.clientX;
      startY = ev.clientY;
      startZx = currentSettings.zoom_x != null ? currentSettings.zoom_x : 0.5;
      startZy = currentSettings.zoom_y != null ? currentSettings.zoom_y : 0.5;
      previewBox.classList.add("dragging");
      previewBox.setPointerCapture(ev.pointerId);
    });

    previewBox.addEventListener("pointermove", (ev) => {
      if (!dragging) return;
      const w = previewBox.clientWidth || 1;
      const h = previewBox.clientHeight || 1;
      const zoom = Math.max(1.01, currentSettings.zoom || 1.0);
      const dx = (ev.clientX - startX) / (w / zoom);
      const dy = (ev.clientY - startY) / (h / zoom);
      const nextZx = clamp01(startZx - dx);
      const nextZy = clamp01(startZy - dy);

      currentSettings.zoom_x = nextZx;
      currentSettings.zoom_y = nextZy;
      rngZoomX.value = String(Math.round(nextZx * 100));
      lblZoomX.textContent = rngZoomX.value;
      rngZoomY.value = String(Math.round(nextZy * 100));
      lblZoomY.textContent = rngZoomY.value;

      const now = performance.now();
      if (now - lastSendAt > 50) {
        lastSendAt = now;
        updateSettings({ zoom_x: nextZx, zoom_y: nextZy });
      }
    });

    function endDrag() {
      if (!dragging) return;
      dragging = false;
      previewBox.classList.remove("dragging");
      updateSettings({
        zoom_x: currentSettings.zoom_x,
        zoom_y: currentSettings.zoom_y,
      });
    }

    previewBox.addEventListener("pointerup", endDrag);
    previewBox.addEventListener("pointercancel", endDrag);

    previewBox.addEventListener(
      "wheel",
      (ev) => {
        ev.preventDefault();
        const delta = ev.deltaY < 0 ? 0.1 : -0.1;
        const nextZoom = Math.max(1.0, Math.min(3.0, Math.round(((currentSettings.zoom || 1.0) + delta) * 10) / 10));
        if (nextZoom !== currentSettings.zoom) {
          updateSettings({ zoom: nextZoom });
        }
      },
      { passive: false }
    );
  }

  btnSnapshot.addEventListener("click", async () => {
    const res = await fetch("/api/snapshot", { method: "POST" });
    const data = await res.json();
    if (data.ok) {
      showToast(`Snapshot saved: ${data.path}`);
    } else {
      showToast(data.error || "Snapshot failed");
    }
  });

  btnRecord.addEventListener("click", async () => {
    const endpoint = isRecording ? "/api/record/stop" : "/api/record/start";
    const res = await fetch(endpoint, { method: "POST" });
    const data = await res.json();
    if (data.ok) {
      showToast(isRecording ? `Saved recording: ${data.path}` : "Recording started");
      pollStatus();
    } else {
      showToast(data.error || "Recording action failed");
    }
  });

  btnCopyWifi.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(wifiUrlEl.textContent.trim());
      showToast("Wi-Fi URL copied");
    } catch (e) {
      showToast("Copy failed — select and copy manually");
    }
  });

  btnAdbConnect.addEventListener("click", async () => {
    btnAdbConnect.disabled = true;
    try {
      const res = await fetch("/api/adb/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ launch: true }),
      });
      const data = await res.json();
      if (data.ok) {
        showToast(
          data.launched
            ? "USB tunnel ready & opened on phone!"
            : `USB tunnel ready — open ${data.usb_url} on phone`
        );
      } else {
        showToast(data.error || "ADB connect failed");
      }
      refreshAdbDevices();
    } finally {
      btnAdbConnect.disabled = false;
    }
  });

  btnAdbRefresh.addEventListener("click", refreshAdbDevices);

  connectDesktopWs();
  pollStatus();
  refreshAdbDevices();
  setInterval(pollStatus, 1000);
})();
