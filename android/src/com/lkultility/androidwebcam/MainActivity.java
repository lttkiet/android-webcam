package com.lkultility.androidwebcam;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothSocket;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.text.InputType;
import android.util.Range;
import android.util.Size;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.lang.reflect.Method;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Enumeration;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.atomic.AtomicBoolean;

import org.json.JSONObject;

public class MainActivity extends Activity {
    private static final int REQ_CAMERA = 1001;
    private static final int REQ_BT = 1002;
    private static final int DEFAULT_PORT = 9000;
    private static final int CONTROL_PORT = 9001;
    private static final int DISCOVERY_PORT = 9002;
    private static final int PHONE_LISTEN_PORT = 9003;
    private static final int BT_CHANNEL = 4;
    private static final UUID SPP_UUID = UUID.fromString("00001101-0000-1000-8000-00805F9B34FB");

    private TextureView textureView;
    private TextView statusText;
    private TextView statsText;
    private TextView techText;
    private EditText hostInput;
    private Button btnMode;
    private Button btnStart;
    private Button btnFlip;
    private Button btnTorch;
    private Button btnRes;
    private Button btnTechToggle;
    private boolean showTechDetails = false;

    private static final int MODE_USB = 0;
    private static final int MODE_WIFI = 1;
    private static final int MODE_BT = 2;
    private int transportMode = MODE_USB;
    private boolean useBluetooth = false;
    private BluetoothDevice selectedBtDevice = null;

    private HandlerThread bgThread;
    private Handler bgHandler;

    private CameraDevice cameraDevice;
    private CameraCaptureSession captureSession;
    private CaptureRequest.Builder previewRequestBuilder;
    private MediaCodec encoder;
    private Surface encoderSurface;

    private volatile Socket socket;
    private volatile BluetoothSocket btSocket;
    private volatile OutputStream outStream;
    private final AtomicBoolean streaming = new AtomicBoolean(false);
    private Thread drainThread;
    private final AtomicBoolean controlRunning = new AtomicBoolean(false);
    private Thread controlThread;
    private volatile Socket controlSocket;
    private volatile OutputStream controlOut;
    private final AtomicBoolean wifiListenerRunning = new AtomicBoolean(false);
    private Thread wifiListenerThread;
    private volatile DatagramSocket wifiListenSock;
    private volatile String lastPromptedHost = "";

    private volatile boolean switchingCamera = false;
    private volatile boolean resumeStreamAfterOpen = false;
    private boolean useFront = false;
    private boolean torchOn = false;
    private int resIndex = 1; // 0=360p, 1=480p, 2=720p, 3=1080p
    private final int[][] resolutions = {
        {640, 360, 1200000},
        {854, 480, 2000000},
        {1280, 720, 4000000},
        {1920, 1080, 6000000}
    };
    private final String[] resLabels = {"360p", "480p", "720p", "1080p"};
    private int targetFps = 30;
    private String activeCameraId = null;
    private Size captureSize = new Size(854, 480);
    private Range<Integer> bestFpsRange = new Range<>(30, 30);

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        buildUi();

        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_CAMERA);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CAMERA && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            if (textureView.isAvailable()) {
                openCameraPreviewOnly();
            }
        }
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0F1117"));
        root.setPadding(28, 36, 28, 28);

        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        TextView title = new TextView(this);
        title.setText("Android Webcam");
        title.setTextColor(Color.WHITE);
        title.setTextSize(20);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        header.addView(title, titleLp);

        statusText = new TextView(this);
        statusText.setText("Ready");
        statusText.setTextColor(Color.parseColor("#98A2B3"));
        statusText.setTextSize(14);
        header.addView(statusText);
        root.addView(header);

        statsText = new TextView(this);
        statsText.setText("H.264 Hardware Encoder • 480p30");
        statsText.setTextColor(Color.parseColor("#98A2B3"));
        statsText.setTextSize(13);
        statsText.setPadding(0, 8, 0, 8);
        root.addView(statsText);

        techText = new TextView(this);
        techText.setTypeface(Typeface.MONOSPACE);
        techText.setTextSize(11);
        techText.setTextColor(Color.parseColor("#CBD5E1"));
        techText.setBackground(makeRoundedBg("#181B24", 16));
        techText.setPadding(20, 14, 20, 14);
        techText.setText("Transport: TCP (127.0.0.1:9000)\nEncoder  : video/avc (Surface) | Idle");
        techText.setVisibility(View.GONE);
        LinearLayout.LayoutParams techLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        techLp.setMargins(0, 0, 0, 12);
        root.addView(techText, techLp);

        textureView = new TextureView(this);
        LinearLayout.LayoutParams tvLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(textureView, tvLp);

        LinearLayout hostRow = new LinearLayout(this);
        hostRow.setOrientation(LinearLayout.HORIZONTAL);
        hostRow.setPadding(0, 14, 0, 10);

        btnMode = makeButton("USB", "#222633");
        LinearLayout.LayoutParams modeLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        modeLp.setMargins(0, 0, 10, 0);
        btnMode.setOnClickListener(v -> toggleTransportMode());
        hostRow.addView(btnMode, modeLp);

        hostInput = new EditText(this);
        hostInput.setText("127.0.0.1");
        hostInput.setHint("PC IP (127.0.0.1 for USB)");
        hostInput.setTextColor(Color.WHITE);
        hostInput.setHintTextColor(Color.GRAY);
        hostInput.setBackground(makeRoundedBg("#222633", 16));
        hostInput.setPadding(22, 16, 22, 16);
        hostInput.setInputType(InputType.TYPE_CLASS_TEXT);
        hostInput.setOnClickListener(v -> {
            if (useBluetooth) {
                pickBluetoothDevice();
            }
        });
        LinearLayout.LayoutParams hostLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        hostRow.addView(hostInput, hostLp);

        btnRes = makeButton(resLabels[resIndex], "#222633");
        LinearLayout.LayoutParams resLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        resLp.setMargins(10, 0, 0, 0);
        btnRes.setOnClickListener(v -> cycleResolution());
        hostRow.addView(btnRes, resLp);
        root.addView(hostRow);

        // Secondary camera controls row (separated from primary thumb capture button)
        LinearLayout secRow = new LinearLayout(this);
        secRow.setOrientation(LinearLayout.HORIZONTAL);
        secRow.setPadding(0, 0, 0, 10);

        btnFlip = makeButton("Cam: Back", "#222633");
        LinearLayout.LayoutParams flipLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        btnFlip.setOnClickListener(v -> switchCamera());
        secRow.addView(btnFlip, flipLp);

        btnTorch = makeButton("Torch: Off", "#222633");
        LinearLayout.LayoutParams torchLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        torchLp.setMargins(10, 0, 0, 0);
        btnTorch.setOnClickListener(v -> toggleTorch());
        secRow.addView(btnTorch, torchLp);

        btnTechToggle = makeButton("Details", "#222633");
        LinearLayout.LayoutParams techBtnLp = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 0.85f);
        techBtnLp.setMargins(10, 0, 0, 0);
        btnTechToggle.setOnClickListener(v -> {
            showTechDetails = !showTechDetails;
            techText.setVisibility(showTechDetails ? View.VISIBLE : View.GONE);
            btnTechToggle.setBackground(makeRoundedBg(showTechDetails ? "#243B6B" : "#222633", 18));
        });
        secRow.addView(btnTechToggle, techBtnLp);
        root.addView(secRow);

        // Primary thumb-reachable capture/stream CTA at bottom
        btnStart = makeButton("Start Stream", "#4F8CFF");
        btnStart.setTextSize(16);
        btnStart.setPadding(24, 28, 24, 28);
        LinearLayout.LayoutParams startLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        btnStart.setOnClickListener(v -> toggleStream());
        root.addView(btnStart, startLp);
        setContentView(root);
    }

    private GradientDrawable makeRoundedBg(String hexBg, float radiusPx) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(Color.parseColor(hexBg));
        d.setCornerRadius(radiusPx);
        return d;
    }

    private Button makeButton(String label, String hexBg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(Color.WHITE);
        b.setBackground(makeRoundedBg(hexBg, 18));
        b.setAllCaps(false);
        b.setPadding(20, 20, 20, 20);
        return b;
    }

    @Override
    protected void onResume() {
        super.onResume();
        startBgThread();
        startControlClient();
        if (textureView.isAvailable()) {
            openCameraPreviewOnly();
        } else {
            textureView.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
                @Override
                public void onSurfaceTextureAvailable(SurfaceTexture surface, int width, int height) {
                    openCameraPreviewOnly();
                }

                @Override
                public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {}

                @Override
                public boolean onSurfaceTextureDestroyed(SurfaceTexture surface) {
                    return true;
                }

                @Override
                public void onSurfaceTextureUpdated(SurfaceTexture surface) {}
            });
        }
    }

    @Override
    protected void onPause() {
        stopWifiListener();
        stopControlClient();
        stopStreaming();
        closeCamera();
        stopBgThread();
        super.onPause();
    }

    private void startBgThread() {
        if (bgThread == null) {
            bgThread = new HandlerThread("CamBg");
            bgThread.start();
            bgHandler = new Handler(bgThread.getLooper());
        }
    }

    private void stopBgThread() {
        if (bgThread != null) {
            bgThread.quitSafely();
            try {
                bgThread.join();
            } catch (InterruptedException ignored) {}
            bgThread = null;
            bgHandler = null;
        }
    }

    private String pickCameraId(CameraManager mgr) throws CameraAccessException {
        int desired = useFront ? CameraCharacteristics.LENS_FACING_FRONT : CameraCharacteristics.LENS_FACING_BACK;
        for (String id : mgr.getCameraIdList()) {
            CameraCharacteristics cc = mgr.getCameraCharacteristics(id);
            Integer facing = cc.get(CameraCharacteristics.LENS_FACING);
            if (facing != null && facing == desired) {
                return id;
            }
        }
        String[] list = mgr.getCameraIdList();
        return list.length > 0 ? list[0] : null;
    }

    private Size chooseBestSize(CameraManager mgr, String camId, int targetW, int targetH) throws CameraAccessException {
        CameraCharacteristics cc = mgr.getCameraCharacteristics(camId);
        StreamConfigurationMap map = cc.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
        if (map == null) return new Size(targetW, targetH);
        Size[] sizes = map.getOutputSizes(MediaCodec.class);
        if (sizes == null || sizes.length == 0) {
            sizes = map.getOutputSizes(SurfaceTexture.class);
        }
        Size best = new Size(targetW, targetH);
        long bestDiff = Long.MAX_VALUE;
        for (Size s : sizes) {
            // Keep width <= 1920 and even dimensions for H.264 hardware encoders
            if (s.getWidth() % 2 != 0 || s.getHeight() % 2 != 0) continue;
            long diff = Math.abs(s.getWidth() - targetW) + Math.abs(s.getHeight() - targetH);
            if (diff < bestDiff) {
                bestDiff = diff;
                best = s;
            }
        }
        return best;
    }

    private Range<Integer> chooseBestFpsRange(CameraManager mgr, String camId, int desiredFps) throws CameraAccessException {
        CameraCharacteristics cc = mgr.getCameraCharacteristics(camId);
        Range<Integer>[] ranges = cc.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES);
        if (ranges == null || ranges.length == 0) {
            return new Range<>(desiredFps, desiredFps);
        }
        Range<Integer> best = ranges[0];
        int bestScore = Integer.MAX_VALUE;
        for (Range<Integer> r : ranges) {
            int score = Math.abs(r.getUpper() - desiredFps) * 10 + Math.abs(r.getLower() - desiredFps);
            if (score < bestScore) {
                bestScore = score;
                best = r;
            }
        }
        return best;
    }

    private void openCameraPreviewOnly() {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) return;
        closeCamera();
        try {
            CameraManager mgr = (CameraManager) getSystemService(Context.CAMERA_SERVICE);
            activeCameraId = pickCameraId(mgr);
            if (activeCameraId == null) return;
            int[] res = resolutions[resIndex];
            captureSize = chooseBestSize(mgr, activeCameraId, res[0], res[1]);
            bestFpsRange = chooseBestFpsRange(mgr, activeCameraId, targetFps);

            mgr.openCamera(activeCameraId, new CameraDevice.StateCallback() {
                @Override
                public void onOpened(CameraDevice camera) {
                    cameraDevice = camera;
                    switchingCamera = false;
                    if (resumeStreamAfterOpen) {
                        resumeStreamAfterOpen = false;
                        runOnUiThread(() -> startStreaming());
                    } else if (streaming.get()) {
                        startCaptureSessionWithEncoder();
                    } else {
                        startPreviewOnlySession();
                    }
                }

                @Override
                public void onDisconnected(CameraDevice camera) {
                    camera.close();
                    cameraDevice = null;
                }

                @Override
                public void onError(CameraDevice camera, int error) {
                    camera.close();
                    cameraDevice = null;
                    setUiStatus("Camera error: " + error, "#EF4444");
                }
            }, bgHandler);
        } catch (Exception e) {
            setUiStatus("Open camera failed: " + e.getMessage(), "#EF4444");
        }
    }

    private Surface getPreviewSurface() {
        SurfaceTexture st = textureView.getSurfaceTexture();
        if (st == null) return null;
        st.setDefaultBufferSize(captureSize.getWidth(), captureSize.getHeight());
        return new Surface(st);
    }

    private void startPreviewOnlySession() {
        final CameraDevice cam = cameraDevice;
        if (cam == null) return;
        Surface previewSurface = getPreviewSurface();
        if (previewSurface == null) return;
        try {
            previewRequestBuilder = cam.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
            previewRequestBuilder.addTarget(previewSurface);
            applyRequestOptions(previewRequestBuilder);
            cam.createCaptureSession(Arrays.asList(previewSurface), new CameraCaptureSession.StateCallback() {
                @Override
                public void onConfigured(CameraCaptureSession session) {
                    if (cameraDevice != cam) return;
                    captureSession = session;
                    try {
                        session.setRepeatingRequest(previewRequestBuilder.build(), null, bgHandler);
                    } catch (CameraAccessException | IllegalStateException ignored) {}
                }

                @Override
                public void onConfigureFailed(CameraCaptureSession session) {}
            }, bgHandler);
        } catch (CameraAccessException | IllegalStateException ignored) {}
    }

    private void startCaptureSessionWithEncoder() {
        final CameraDevice cam = cameraDevice;
        if (cam == null) return;
        Surface previewSurface = getPreviewSurface();
        if (previewSurface == null || encoderSurface == null) return;
        try {
            previewRequestBuilder = cam.createCaptureRequest(CameraDevice.TEMPLATE_RECORD);
            previewRequestBuilder.addTarget(previewSurface);
            previewRequestBuilder.addTarget(encoderSurface);
            applyRequestOptions(previewRequestBuilder);

            cam.createCaptureSession(
                Arrays.asList(previewSurface, encoderSurface),
                new CameraCaptureSession.StateCallback() {
                    @Override
                    public void onConfigured(CameraCaptureSession session) {
                        if (cameraDevice != cam) return;
                        captureSession = session;
                        try {
                            session.setRepeatingRequest(previewRequestBuilder.build(), null, bgHandler);
                        } catch (CameraAccessException | IllegalStateException e) {
                            setUiStatus("Capture error: " + e.getMessage(), "#EF4444");
                        }
                    }

                    @Override
                    public void onConfigureFailed(CameraCaptureSession session) {
                        setUiStatus("Session config failed", "#EF4444");
                    }
                },
                bgHandler
            );
        } catch (CameraAccessException | IllegalStateException e) {
            setUiStatus("Capture failed: " + e.getMessage(), "#EF4444");
        }
    }

    private void applyRequestOptions(CaptureRequest.Builder builder) {
        builder.set(CaptureRequest.CONTROL_AF_MODE, CaptureRequest.CONTROL_AF_MODE_CONTINUOUS_VIDEO);
        builder.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, bestFpsRange);
        builder.set(CaptureRequest.FLASH_MODE,
            (!useFront && torchOn) ? CaptureRequest.FLASH_MODE_TORCH : CaptureRequest.FLASH_MODE_OFF);
    }

    private void toggleStream() {
        if (streaming.get()) {
            stopStreaming();
        } else {
            startStreaming();
        }
    }

    private void toggleTransportMode() {
        boolean wasStreaming = streaming.get();
        if (wasStreaming) {
            switchingCamera = true;
            stopStreaming();
        }
        transportMode = (transportMode + 1) % 3;
        useBluetooth = (transportMode == MODE_BT);

        if (transportMode == MODE_BT) {
            btnMode.setText("Bluetooth");
            btnMode.setBackgroundColor(Color.parseColor("#4F8CFF"));
            hostInput.setFocusable(false);
            if (resIndex != 0) {
                switchingCamera = true;
                resIndex = 0; // 360p fast mode for Bluetooth (~1 Mbps ceiling)
                btnRes.setText(resLabels[resIndex]);
                openCameraPreviewOnly();
            } else if (wasStreaming && bgHandler != null && cameraDevice != null) {
                switchingCamera = false;
                bgHandler.post(this::startPreviewOnlySession);
            }
            if (selectedBtDevice != null) {
                hostInput.setText(selectedBtDevice.getName() + " (" + selectedBtDevice.getAddress() + ")");
            } else {
                hostInput.setText("Tap to pick paired PC...");
                pickBluetoothDevice();
            }
        } else if (transportMode == MODE_WIFI) {
            switchingCamera = false;
            if (wasStreaming && bgHandler != null && cameraDevice != null) {
                bgHandler.post(this::startPreviewOnlySession);
            }
            btnMode.setText("Wi-Fi");
            btnMode.setBackgroundColor(Color.parseColor("#22C55E"));
            hostInput.setFocusableInTouchMode(true);
            hostInput.setText("");
            hostInput.setHint("Discovering PC on Wi-Fi...");
            startWifiListener();
            discoverDesktopOnWifi();
        } else {
            stopWifiListener();
            switchingCamera = false;
            if (wasStreaming && bgHandler != null && cameraDevice != null) {
                bgHandler.post(this::startPreviewOnlySession);
            }
            btnMode.setText("USB");
            btnMode.setBackgroundColor(Color.parseColor("#222633"));
            hostInput.setFocusableInTouchMode(true);
            hostInput.setText("127.0.0.1");
            restartControlClient();
        }
    }

    private void restartControlClient() {
        stopControlClient();
        if (transportMode != MODE_BT) {
            startControlClient();
        }
    }

    private void discoverDesktopOnWifi() {
        setUiStatus("Scanning Wi-Fi...", "#F59E0B");
        new Thread(() -> {
            List<String[]> found = new ArrayList<>();
            try (DatagramSocket ds = new DatagramSocket()) {
                ds.setBroadcast(true);
                ds.setSoTimeout(1500);
                byte[] query = ("ANDROID_WEBCAM_DISCOVER:" + android.os.Build.MODEL).getBytes("UTF-8");

                // Broadcast to 255.255.255.255 and active interface subnet broadcasts
                try {
                    ds.send(new DatagramPacket(query, query.length, InetAddress.getByName("255.255.255.255"), DISCOVERY_PORT));
                } catch (Exception ignored) {}

                Enumeration<NetworkInterface> ifaces = NetworkInterface.getNetworkInterfaces();
                while (ifaces != null && ifaces.hasMoreElements()) {
                    NetworkInterface ni = ifaces.nextElement();
                    if (ni.isLoopback() || !ni.isUp()) continue;
                    for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                        InetAddress bcast = ia.getBroadcast();
                        if (bcast != null) {
                            try {
                                ds.send(new DatagramPacket(query, query.length, bcast, DISCOVERY_PORT));
                            } catch (Exception ignored) {}
                        }
                    }
                }

                long deadline = System.currentTimeMillis() + 1800;
                byte[] buf = new byte[1024];
                while (System.currentTimeMillis() < deadline) {
                    DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                    try {
                        ds.receive(pkt);
                        String json = new String(pkt.getData(), 0, pkt.getLength(), "UTF-8");
                        JSONObject obj = new JSONObject(json);
                        if ("android-webcam".equals(obj.optString("service"))) {
                            String ip = obj.optString("host", pkt.getAddress().getHostAddress());
                            String name = obj.optString("hostname", ip);
                            boolean dup = false;
                            for (String[] item : found) {
                                if (item[0].equals(ip)) { dup = true; break; }
                            }
                            if (!dup) found.add(new String[]{ip, name});
                        }
                    } catch (IOException timeout) {
                        break;
                    }
                }
            } catch (Exception ignored) {}

            runOnUiThread(() -> {
                if (transportMode != MODE_WIFI) return;
                if (found.size() == 1) {
                    promptConfirmDesktop(found.get(0)[0], found.get(0)[1]);
                } else if (found.size() > 1) {
                    String[] labels = new String[found.size()];
                    for (int i = 0; i < found.size(); i++) {
                        labels[i] = found.get(i)[1] + " (" + found.get(i)[0] + ")";
                    }
                    new AlertDialog.Builder(this)
                        .setTitle("Select Desktop PC")
                        .setItems(labels, (dlg, idx) -> promptConfirmDesktop(found.get(idx)[0], found.get(idx)[1]))
                        .show();
                } else {
                    hostInput.setHint("No PC found — enter PC IP");
                    setUiStatus("Listening on Wi-Fi...", "#F59E0B");
                }
            });
        }, "WifiDiscover").start();
    }

    private void promptConfirmDesktop(String ip, String hostname) {
        if (ip.equals(lastPromptedHost)) return;
        lastPromptedHost = ip;
        new AlertDialog.Builder(this)
            .setTitle("Confirm Wi-Fi Connection")
            .setMessage("Connect to desktop \"" + hostname + "\" (" + ip + ")?")
            .setPositiveButton("Confirm", (dlg, w) -> {
                hostInput.setText(ip);
                setUiStatus("Confirmed: " + hostname, "#22C55E");
                restartControlClient();
            })
            .setNegativeButton("Cancel", (dlg, w) -> {
                lastPromptedHost = "";
                setUiStatus("Cancelled", "#98A2B3");
            })
            .show();
    }

    private void startWifiListener() {
        if (wifiListenerRunning.get()) return;
        wifiListenerRunning.set(true);
        lastPromptedHost = "";
        wifiListenerThread = new Thread(() -> {
            try {
                DatagramSocket s = new DatagramSocket(PHONE_LISTEN_PORT);
                s.setSoTimeout(500);
                wifiListenSock = s;
                byte[] buf = new byte[1024];
                while (wifiListenerRunning.get() && transportMode == MODE_WIFI) {
                    DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                    try {
                        s.receive(pkt);
                    } catch (IOException timeout) {
                        continue;
                    }
                    String json = new String(pkt.getData(), 0, pkt.getLength(), "UTF-8");
                    JSONObject obj = new JSONObject(json);
                    String svc = obj.optString("service");
                    if ("android-webcam-connect".equals(svc) || "android-webcam-beacon".equals(svc)) {
                        String ip = obj.optString("host", pkt.getAddress().getHostAddress());
                        String name = obj.optString("hostname", ip);
                        // Reply so desktop sees this phone too
                        byte[] announce = ("ANDROID_WEBCAM_PHONE:" + android.os.Build.MODEL).getBytes("UTF-8");
                        try {
                            s.send(new DatagramPacket(announce, announce.length, pkt.getAddress(), DISCOVERY_PORT));
                        } catch (Exception ignored) {}
                        if ("android-webcam-connect".equals(svc) || hostInput.getText().toString().trim().isEmpty()) {
                            runOnUiThread(() -> {
                                if (transportMode == MODE_WIFI) {
                                    if ("android-webcam-connect".equals(svc)) lastPromptedHost = "";
                                    promptConfirmDesktop(ip, name);
                                }
                            });
                        }
                    }
                }
            } catch (Exception ignored) {
            } finally {
                stopWifiListener();
            }
        }, "WifiListen");
        wifiListenerThread.start();
    }

    private void stopWifiListener() {
        wifiListenerRunning.set(false);
        if (wifiListenSock != null) {
            wifiListenSock.close();
            wifiListenSock = null;
        }
        wifiListenerThread = null;
    }

    private void pickBluetoothDevice() {
        if (android.os.Build.VERSION.SDK_INT >= 31 &&
            checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT}, REQ_BT);
            return;
        }
        BluetoothAdapter adapter = BluetoothAdapter.getDefaultAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            setUiStatus("Enable Bluetooth first", "#F59E0B");
            return;
        }
        Set<BluetoothDevice> bonded = adapter.getBondedDevices();
        if (bonded == null || bonded.isEmpty()) {
            setUiStatus("Pair your PC in Android Bluetooth settings first", "#F59E0B");
            return;
        }
        final List<BluetoothDevice> list = new ArrayList<>(bonded);
        String[] labels = new String[list.size()];
        for (int i = 0; i < list.size(); i++) {
            BluetoothDevice d = list.get(i);
            labels[i] = (d.getName() != null ? d.getName() : "Device") + " (" + d.getAddress() + ")";
        }
        new AlertDialog.Builder(this)
            .setTitle("Select Paired PC")
            .setItems(labels, (dlg, idx) -> {
                selectedBtDevice = list.get(idx);
                hostInput.setText(labels[idx]);
                setUiStatus("BT Ready: " + selectedBtDevice.getName(), "#22C55E");
            })
            .show();
    }

    private void startStreaming() {
        final String host = hostInput.getText().toString().trim();
        if (!useBluetooth && host.isEmpty()) return;
        if (useBluetooth && selectedBtDevice == null) {
            pickBluetoothDevice();
            return;
        }

        streaming.set(true);
        runOnUiThread(() -> {
            btnStart.setText("Stop Stream");
            btnStart.setBackground(makeRoundedBg("#EF4444", 18));
            setUiStatus(useBluetooth ? "Connecting BT..." : "Connecting...", "#F59E0B");
        });

        drainThread = new Thread(() -> runEncoderAndSocket(host, DEFAULT_PORT), "H264Stream");
        drainThread.start();
    }

    private BluetoothSocket openBluetoothRfcomm(BluetoothDevice device) throws Exception {
        try {
            Method m = device.getClass().getMethod("createRfcommSocket", int.class);
            BluetoothSocket s = (BluetoothSocket) m.invoke(device, BT_CHANNEL);
            s.connect();
            return s;
        } catch (Exception firstErr) {
            BluetoothSocket s = device.createRfcommSocketToServiceRecord(SPP_UUID);
            s.connect();
            return s;
        }
    }

    private void runEncoderAndSocket(String host, int port) {
        try {
            if (useBluetooth) {
                BluetoothSocket bs = openBluetoothRfcomm(selectedBtDevice);
                btSocket = bs;
                outStream = bs.getOutputStream();
            } else {
                Socket s = new Socket();
                s.setTcpNoDelay(true);
                s.setSendBufferSize(256 * 1024);
                s.connect(new InetSocketAddress(host, port), 5000);
                socket = s;
                outStream = s.getOutputStream();
            }

            int[] res = resolutions[resIndex];
            int w = captureSize.getWidth();
            int h = captureSize.getHeight();
            int bitrate = useBluetooth ? 650000 : res[2];

            MediaFormat fmt = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, w, h);
            fmt.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
            fmt.setInteger(MediaFormat.KEY_BIT_RATE, bitrate);
            fmt.setInteger(MediaFormat.KEY_FRAME_RATE, targetFps);
            fmt.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, useBluetooth ? 3 : 1);
            if (useBluetooth) {
                fmt.setInteger(MediaFormat.KEY_BITRATE_MODE, MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR);
            }

            encoder = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC);
            encoder.configure(fmt, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            encoderSurface = encoder.createInputSurface();
            encoder.start();

            if (bgHandler != null) {
                bgHandler.post(this::startCaptureSessionWithEncoder);
            }
            setUiStatus("Streaming H.264", "#22C55E");

            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            final ArrayBlockingQueue<byte[]> sendQueue = new ArrayBlockingQueue<>(24);
            final AtomicBoolean writerAlive = new AtomicBoolean(true);
            final OutputStream os = outStream;

            Thread writerThread = new Thread(() -> {
                try {
                    while (streaming.get() && writerAlive.get()) {
                        byte[] pkt = sendQueue.poll(100, java.util.concurrent.TimeUnit.MILLISECONDS);
                        if (pkt != null) {
                            os.write(pkt);
                        }
                    }
                } catch (Exception e) {
                    if (streaming.get()) {
                        setUiStatus("Send error: " + e.getMessage(), "#EF4444");
                    }
                    streaming.set(false);
                } finally {
                    writerAlive.set(false);
                }
            }, "NetWriter");
            writerThread.start();

            long bytesSentWindow = 0;
            int framesWindow = 0;
            long totalDropped = 0;
            long windowStart = System.currentTimeMillis();
            boolean needSyncFrame = false;
            final String transportDesc = useBluetooth
                ? "BT RFCOMM ch" + BT_CHANNEL + " (" + selectedBtDevice.getAddress() + ")"
                : "TCP " + host + ":" + port;
            final String modeDesc = useBluetooth ? "CBR 650kbps GOP=3s" : "VBR " + (bitrate / 1000) + "kbps GOP=1s";

            while (streaming.get() && writerAlive.get()) {
                int idx = encoder.dequeueOutputBuffer(info, 20_000);
                if (idx >= 0) {
                    ByteBuffer buf = encoder.getOutputBuffer(idx);
                    if (buf != null && info.size > 0) {
                        byte[] data = new byte[info.size];
                        buf.position(info.offset);
                        buf.limit(info.offset + info.size);
                        buf.get(data);
                        boolean isConfig = (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) != 0;
                        boolean isKey = (info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME) != 0;

                        if (isConfig) {
                            // Always keep SPS/PPS config
                            if (!sendQueue.offer(data)) {
                                sendQueue.clear();
                                sendQueue.offer(data);
                            }
                        } else if (!needSyncFrame || isKey) {
                            if (sendQueue.offer(data)) {
                                needSyncFrame = false;
                                bytesSentWindow += data.length;
                                framesWindow += 1;
                            } else {
                                // Network is congested: drop stale P-frames and request a fresh keyframe
                                totalDropped += sendQueue.size() + 1;
                                sendQueue.clear();
                                needSyncFrame = true;
                                Bundle syncBundle = new Bundle();
                                syncBundle.putInt(MediaCodec.PARAMETER_KEY_REQUEST_SYNC_FRAME, 0);
                                try { encoder.setParameters(syncBundle); } catch (Exception ignored) {}
                            }
                        }
                    }
                    encoder.releaseOutputBuffer(idx, false);

                    long now = System.currentTimeMillis();
                    if (now - windowStart >= 1000) {
                        double elapsed = (now - windowStart) / 1000.0;
                        double fps = framesWindow / elapsed;
                        double mbps = (bytesSentWindow * 8.0) / (elapsed * 1_000_000.0);
                        String msg = String.format("H.264 %dx%d • %.1f FPS • %.2f Mbps", w, h, fps, mbps);
                        final int qDepth = sendQueue.size();
                        final long dropped = totalDropped;
                        final String techMsg = String.format(
                            "Transport: %s\nEncoder  : video/avc | %s\nStream   : %dx%d @ %.1f/%dfps | %.2f Mbps\nQueue    : %d/24 | Dropped: %d | Cam#%s %s",
                            transportDesc, modeDesc, w, h, fps, targetFps, mbps, qDepth, dropped,
                            activeCameraId != null ? activeCameraId : "?", bestFpsRange.toString()
                        );
                        runOnUiThread(() -> {
                            statsText.setText(msg);
                            techText.setText(techMsg);
                        });
                        bytesSentWindow = 0;
                        framesWindow = 0;
                        windowStart = now;
                    }
                }
            }
            writerAlive.set(false);
            writerThread.join(500);
        } catch (Exception e) {
            if (streaming.get()) {
                setUiStatus("Error: " + e.getMessage(), "#EF4444");
            }
        } finally {
            cleanupEncoderAndSocket();
            runOnUiThread(() -> {
                btnStart.setText("Start Stream");
                btnStart.setBackground(makeRoundedBg("#4F8CFF", 18));
                if (!streaming.get()) {
                    setUiStatus("Ready", "#98A2B3");
                }
            });
            streaming.set(false);
            if (!switchingCamera && bgHandler != null && cameraDevice != null) {
                bgHandler.post(this::startPreviewOnlySession);
            }
        }
    }

    private void stopStreaming() {
        streaming.set(false);
        cleanupEncoderAndSocket();
        if (drainThread != null) {
            try {
                drainThread.join(1000);
            } catch (InterruptedException ignored) {}
            drainThread = null;
        }
    }

    private synchronized void cleanupEncoderAndSocket() {
        if (outStream != null) {
            try { outStream.close(); } catch (IOException ignored) {}
            outStream = null;
        }
        if (socket != null) {
            try { socket.close(); } catch (IOException ignored) {}
            socket = null;
        }
        if (btSocket != null) {
            try { btSocket.close(); } catch (IOException ignored) {}
            btSocket = null;
        }
        if (encoder != null) {
            try { encoder.stop(); } catch (Exception ignored) {}
            try { encoder.release(); } catch (Exception ignored) {}
            encoder = null;
        }
        if (encoderSurface != null) {
            encoderSurface.release();
            encoderSurface = null;
        }
    }

    private void closeCamera() {
        if (captureSession != null) {
            try { captureSession.stopRepeating(); } catch (Exception ignored) {}
            try { captureSession.close(); } catch (Exception ignored) {}
            captureSession = null;
        }
        if (cameraDevice != null) {
            try { cameraDevice.close(); } catch (Exception ignored) {}
            cameraDevice = null;
        }
    }

    private void startControlClient() {
        if (controlRunning.get()) return;
        controlRunning.set(true);
        controlThread = new Thread(() -> {
            while (controlRunning.get()) {
                String host = hostInput != null ? hostInput.getText().toString().trim() : "127.0.0.1";
                if (host.isEmpty()) host = "127.0.0.1";
                try {
                    Socket s = new Socket();
                    s.setTcpNoDelay(true);
                    s.connect(new InetSocketAddress(host, CONTROL_PORT), 3000);
                    controlSocket = s;
                    controlOut = s.getOutputStream();
                    BufferedReader reader = new BufferedReader(new InputStreamReader(s.getInputStream(), "UTF-8"));
                    String line;
                    while (controlRunning.get() && (line = reader.readLine()) != null) {
                        handleRemoteSettings(line);
                    }
                } catch (Exception ignored) {
                } finally {
                    controlOut = null;
                    if (controlSocket != null) {
                        try { controlSocket.close(); } catch (IOException ignored) {}
                        controlSocket = null;
                    }
                }
                if (controlRunning.get()) {
                    try { Thread.sleep(1500); } catch (InterruptedException ignored) {}
                }
            }
        }, "CtrlClient");
        controlThread.start();
    }

    private void stopControlClient() {
        controlRunning.set(false);
        if (controlSocket != null) {
            try { controlSocket.close(); } catch (IOException ignored) {}
            controlSocket = null;
        }
        if (controlThread != null) {
            try { controlThread.join(500); } catch (InterruptedException ignored) {}
            controlThread = null;
        }
    }

    private void sendControlPatch(String jsonLine) {
        final OutputStream os = controlOut;
        if (os == null) return;
        new Thread(() -> {
            try {
                os.write((jsonLine + "\n").getBytes("UTF-8"));
                os.flush();
            } catch (Exception ignored) {}
        }, "CtrlSend").start();
    }

    private void handleRemoteSettings(String jsonLine) {
        try {
            final JSONObject obj = new JSONObject(jsonLine);
            runOnUiThread(() -> {
                int w = obj.optInt("width", resolutions[resIndex][0]);
                int h = obj.optInt("height", resolutions[resIndex][1]);
                int fps = obj.optInt("fps", targetFps);
                String facing = obj.optString("facing", useFront ? "user" : "environment");
                boolean wantFront = "user".equals(facing);
                boolean wantTorch = obj.optBoolean("torch", torchOn);

                int nextResIndex = resIndex;
                for (int i = 0; i < resolutions.length; i++) {
                    if (resolutions[i][0] == w && resolutions[i][1] == h) {
                        nextResIndex = i;
                        break;
                    }
                }

                boolean needReopen = (nextResIndex != resIndex) || (fps != targetFps) || (wantFront != useFront);
                if (wantTorch != torchOn) {
                    torchOn = wantTorch;
                    btnTorch.setBackgroundColor(Color.parseColor(torchOn ? "#4F8CFF" : "#222633"));
                    if (!needReopen && captureSession != null && previewRequestBuilder != null && bgHandler != null) {
                        bgHandler.post(() -> {
                            try {
                                applyRequestOptions(previewRequestBuilder);
                                captureSession.setRepeatingRequest(previewRequestBuilder.build(), null, bgHandler);
                            } catch (Exception ignored) {}
                        });
                    }
                }

                if (needReopen) {
                    boolean wasStreaming = streaming.get();
                    switchingCamera = true;
                    resumeStreamAfterOpen = wasStreaming;
                    if (wasStreaming) stopStreaming();
                    resIndex = nextResIndex;
                    targetFps = Math.max(5, Math.min(60, fps));
                    useFront = wantFront;
                    btnRes.setText(resLabels[resIndex]);
                    openCameraPreviewOnly();
                }
            });
        } catch (Exception ignored) {}
    }

    private void switchCamera() {
        boolean wasStreaming = streaming.get();
        switchingCamera = true;
        resumeStreamAfterOpen = wasStreaming;
        if (wasStreaming) stopStreaming();
        useFront = !useFront;
        btnFlip.setText(useFront ? "Cam: Front" : "Cam: Back");
        btnTorch.setEnabled(!useFront);
        btnTorch.setAlpha(useFront ? 0.45f : 1.0f);
        sendControlPatch("{\"facing\":\"" + (useFront ? "user" : "environment") + "\"}");
        openCameraPreviewOnly();
    }

    private void toggleTorch() {
        if (useFront) return;
        torchOn = !torchOn;
        btnTorch.setText(torchOn ? "Torch: On" : "Torch: Off");
        btnTorch.setBackground(makeRoundedBg(torchOn ? "#D97706" : "#222633", 18));
        sendControlPatch("{\"torch\":" + torchOn + "}");
        if (captureSession != null && previewRequestBuilder != null && bgHandler != null) {
            bgHandler.post(() -> {
                try {
                    applyRequestOptions(previewRequestBuilder);
                    captureSession.setRepeatingRequest(previewRequestBuilder.build(), null, bgHandler);
                } catch (Exception ignored) {}
            });
        }
    }

    private void cycleResolution() {
        boolean wasStreaming = streaming.get();
        switchingCamera = true;
        resumeStreamAfterOpen = wasStreaming;
        if (wasStreaming) stopStreaming();
        resIndex = (resIndex + 1) % resolutions.length;
        btnRes.setText(resLabels[resIndex]);
        sendControlPatch("{\"width\":" + resolutions[resIndex][0] + ",\"height\":" + resolutions[resIndex][1] + "}");
        openCameraPreviewOnly();
    }

    private void setUiStatus(String text, String hexColor) {
        runOnUiThread(() -> {
            statusText.setText(text);
            statusText.setTextColor(Color.parseColor(hexColor));
        });
    }
}
