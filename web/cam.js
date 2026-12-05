(function () {
  var video = document.getElementById("local-video");
  var statusBadge = document.getElementById("status-badge");
  var fpsBadge = document.getElementById("fps-badge");
  var btnToggle = document.getElementById("btn-toggle");
  var btnFlip = document.getElementById("btn-flip");
  var btnTorch = document.getElementById("btn-torch");
  var camInfo = document.getElementById("cam-info");

  var canvas = document.createElement("canvas");
  var ctx = canvas.getContext("2d");

  var settings = {
    width: 854,
    height: 480,
    fps: 30,
    quality: 65,
    facing: "environment",
    torch: false
  };

  var streaming = false;
  var stream = null;
  var ws = null;
  var rafId = null;
  var encoding = false;
  var wakeLock = null;
  var sentFrames = 0;
  var fpsTimer = null;
  var lastFrameAt = 0;
  var lastEncodeMs = 0;

  window.onerror = function (msg) {
    if (camInfo) {
      camInfo.textContent = "JS error: " + msg;
    }
  };

  function setStatus(text, ok) {
    statusBadge.textContent = text;
    if (ok) {
      statusBadge.classList.add("ok");
    } else {
      statusBadge.classList.remove("ok");
    }
  }

  function requestWakeLock() {
    if (navigator.wakeLock && navigator.wakeLock.request) {
      return navigator.wakeLock.request("screen").then(function (wl) {
        wakeLock = wl;
      }).catch(function () {});
    }
    return Promise.resolve();
  }

  function releaseWakeLock() {
    if (wakeLock) {
      wakeLock.release().catch(function () {});
      wakeLock = null;
    }
  }

  function applyTorch(enabled) {
    if (!stream) return Promise.resolve();
    var track = stream.getVideoTracks()[0];
    if (!track || !track.getCapabilities) return Promise.resolve();
    var caps = track.getCapabilities();
    if (caps && caps.torch) {
      return track.applyConstraints({ advanced: [{ torch: Boolean(enabled) }] }).catch(function () {});
    }
    return Promise.resolve();
  }

  function openCamera() {
    if (stream) {
      stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return Promise.reject(new Error("getUserMedia is not available in this browser/context"));
    }
    var constraints = {
      audio: false,
      video: {
        facingMode: { ideal: settings.facing },
        width: { ideal: settings.width },
        height: { ideal: settings.height },
        frameRate: { ideal: settings.fps }
      }
    };
    return navigator.mediaDevices.getUserMedia(constraints).then(function (s) {
      stream = s;
      video.srcObject = stream;
      return video.play();
    }).then(function () {
      return applyTorch(settings.torch);
    });
  }

  function computeTargetSize() {
    var vw = video.videoWidth || settings.width;
    var vh = video.videoHeight || settings.height;
    var maxW = settings.width;
    var maxH = settings.height;
    var scale = Math.min(1, maxW / vw, maxH / vh);
    return {
      w: Math.max(160, Math.round(vw * scale)),
      h: Math.max(120, Math.round(vh * scale))
    };
  }

  function frameLoop(now) {
    if (!streaming) return;
    rafId = requestAnimationFrame(frameLoop);

    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    if (video.readyState < 2 || encoding) return;
    if (ws.bufferedAmount > 512 * 1024) return;

    var minInterval = 1000 / Math.max(5, settings.fps || 30);
    if (now - lastFrameAt < minInterval - 2) return;
    lastFrameAt = now;

    var size = computeTargetSize();
    if (canvas.width !== size.w || canvas.height !== size.h) {
      canvas.width = size.w;
      canvas.height = size.h;
    }
    ctx.drawImage(video, 0, 0, size.w, size.h);

    encoding = true;
    var t0 = performance.now();
    canvas.toBlob(
      function (blob) {
        lastEncodeMs = Math.round(performance.now() - t0);
        encoding = false;
        if (blob && ws && ws.readyState === WebSocket.OPEN && streaming) {
          ws.send(blob);
          sentFrames += 1;
        }
      },
      "image/jpeg",
      Math.max(0.1, Math.min(0.95, settings.quality / 100))
    );
  }

  function startFrameLoop() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    lastFrameAt = 0;
    rafId = requestAnimationFrame(frameLoop);
  }

  function connectWs() {
    var proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(proto + "//" + location.host + "/ws/phone");

    ws.onopen = function () {
      setStatus("Connected", true);
    };

    ws.onmessage = function (ev) {
      if (typeof ev.data !== "string") return;
      try {
        var msg = JSON.parse(ev.data);
        if (msg.type === "settings" && msg.settings) {
          var prev = Object.assign({}, settings);
          settings = Object.assign({}, settings, msg.settings);
          btnTorch.classList.toggle("active", Boolean(settings.torch));

          var needRestart =
            streaming &&
            (prev.facing !== settings.facing ||
              prev.width !== settings.width ||
              prev.height !== settings.height ||
              prev.fps !== settings.fps);

          if (needRestart) {
            openCamera().then(startFrameLoop).catch(function () {});
          } else if (prev.torch !== settings.torch) {
            applyTorch(settings.torch);
          }
        }
      } catch (e) {}
    };

    ws.onclose = function () {
      setStatus("Disconnected", false);
      if (streaming) {
        setTimeout(connectWs, 1500);
      }
    };
  }

  function startStreaming() {
    camInfo.textContent = "Requesting camera permission...";
    openCamera()
      .then(function () {
        return requestWakeLock();
      })
      .then(function () {
        streaming = true;
        btnToggle.textContent = "Stop Streaming";
        btnToggle.classList.remove("primary");
        btnToggle.classList.add("danger");

        if (!ws || ws.readyState > WebSocket.OPEN) {
          connectWs();
        }
        startFrameLoop();

        clearInterval(fpsTimer);
        sentFrames = 0;
        fpsTimer = setInterval(function () {
          fpsBadge.textContent = sentFrames + " FPS";
          var size = computeTargetSize();
          camInfo.textContent = "Streaming " + size.w + "x" + size.h + " (" + lastEncodeMs + " ms/frame)";
          sentFrames = 0;
        }, 1000);
      })
      .catch(function (err) {
        camInfo.textContent = "Camera error: " + (err && err.message ? err.message : err);
        setStatus("Camera Error", false);
      });
  }

  function stopStreaming() {
    streaming = false;
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
    clearInterval(fpsTimer);
    fpsBadge.textContent = "0 FPS";
    releaseWakeLock();
    if (stream) {
      stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null;
    }
    video.srcObject = null;
    btnToggle.textContent = "Start Streaming";
    btnToggle.classList.remove("danger");
    btnToggle.classList.add("primary");
    camInfo.textContent = "Stream paused.";
  }

  btnToggle.addEventListener("click", function () {
    if (streaming) {
      stopStreaming();
    } else {
      startStreaming();
    }
  });

  btnFlip.addEventListener("click", function () {
    var nextFacing = settings.facing === "environment" ? "user" : "environment";
    settings.facing = nextFacing;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "settings", patch: { facing: nextFacing } }));
    }
    if (streaming) {
      openCamera().catch(function () {});
    }
  });

  btnTorch.addEventListener("click", function () {
    var nextTorch = !settings.torch;
    settings.torch = nextTorch;
    btnTorch.classList.toggle("active", nextTorch);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "settings", patch: { torch: nextTorch } }));
    }
    applyTorch(nextTorch);
  });

  connectWs();
})();
