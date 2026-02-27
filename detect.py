#!/usr/bin/env python3
"""
Black Toy Terrier Detection + MJPEG Stream - OPTIMIZED for Pi Zero 2W
Target: 10-15 FPS

Optimizations applied:
 - Reduced resolution to 320x240
 - DNN runs only every Nth frame (DNN_SKIP_FRAMES)
 - Background subtraction runs every frame (very cheap)
 - Grayscale background subtraction
 - CLAHE only on 300x300 DNN input, not full frame
 - DNN runs in background thread (non-blocking)
 - Fewer camera buffers
 - Lower JPEG quality
"""

import cv2
import numpy as np
from picamera2 import Picamera2
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import time
import os
import socket
import libcamera
from concurrent.futures import ThreadPoolExecutor

# ── CONFIG ──────────────────────────────────────────────────────────────
STREAM_PORT     = 8080
FRAME_WIDTH     = 320       # Down from 640 — 4x fewer pixels
FRAME_HEIGHT    = 240       # Down from 480
<<<<<<< HEAD
JPEG_QUALITY    = 55        # frame sent quality 
CONFIDENCE_MIN  = 0.25
DOG_CLASS_ID    = 12        # COCO - Common Objects in Context dataset "dog"
MODEL_PROTO     = "MobileNetSSD_deploy.prototxt" # MobileNet convolutional neural network with SSD (Single Shot Detection). MN is responsible for object detection on frame, SSD - for position with % confidence
MODEL_WEIGHTS   = "MobileNetSSD_deploy.caffemodel"#prototxt - neu.net. structure(instruction), caffeemodel - model, weights (neurons)
=======
JPEG_QUALITY    = 55        # Down from 70
CONFIDENCE_MIN  = 0.25
DOG_CLASS_ID    = 12        # COCO "dog"
MODEL_PROTO     = "MobileNetSSD_deploy.prototxt"
MODEL_WEIGHTS   = "MobileNetSSD_deploy.caffemodel"
>>>>>>> 45e72147d56444132a062bb7ddff4b46e79a2282
ROTATE_180      = True      # Set False if image is already right-side up
DNN_SKIP_FRAMES = 5         # Run DNN only every 5th frame
MIN_AREA        = 300       # Min motion blob size (tuned for 320x240)
MAX_AREA        = 30000     # Max motion blob size
# ────────────────────────────────────────────────────────────────────────

latest_frame = None
frame_lock   = threading.Lock()
dnn_boxes    = []           # Cached DNN results between DNN frames
dnn_lock     = threading.Lock()


def kill_port(port):
    try:
        import subprocess
        subprocess.run(["fuser", "-k", f"{port}/tcp"], capture_output=True)
        time.sleep(1)
    except Exception:
        pass


def load_model():
    for f, min_size, label in [
        (MODEL_PROTO,   1_000,     "prototxt"),
        (MODEL_WEIGHTS, 1_000_000, "caffemodel"),
    ]:
        if not os.path.exists(f):
            raise FileNotFoundError(f"Missing: {f}")
        if os.path.getsize(f) < min_size:
            raise ValueError(f"{f} is too small — re-download the {label}")

    net = cv2.dnn.readNetFromCaffe(MODEL_PROTO, MODEL_WEIGHTS)
    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
    net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

    # Warm-up pass so first real frame isn't slow
    dummy = np.zeros((300, 300, 3), dtype=np.uint8)
    blob  = cv2.dnn.blobFromImage(dummy, 0.007843, (300, 300), 127.5)
    net.setInput(blob)
    net.forward()
    print("Model loaded and warmed up.")
    return net


def run_dnn(net, frame):
    """Run DNN inference. Executed in background thread."""
    # CLAHE only on the small input blob, not the full frame
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(4, 4))
    l = clahe.apply(l)
    enhanced = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    blob = cv2.dnn.blobFromImage(
        cv2.resize(enhanced, (300, 300)),
        0.007843, (300, 300), 127.5
    )
    net.setInput(blob)
    detections = net.forward()

    h, w  = frame.shape[:2]
    boxes = []
    for i in range(detections.shape[2]):
        confidence = float(detections[0, 0, i, 2])
        class_id   = int(detections[0, 0, i, 1])
        if class_id == DOG_CLASS_ID and confidence >= CONFIDENCE_MIN:
            x1 = max(0, int(detections[0, 0, i, 3] * w))
            y1 = max(0, int(detections[0, 0, i, 4] * h))
            x2 = min(w, int(detections[0, 0, i, 5] * w))
            y2 = min(h, int(detections[0, 0, i, 6] * h))
            boxes.append((x1, y1, x2, y2, confidence))
    return boxes


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "0.0.0.0"


def detect_loop(net):
    global latest_frame, dnn_boxes

    picam2 = Picamera2()
    config = picam2.create_preview_configuration(
        main={"size": (FRAME_WIDTH, FRAME_HEIGHT), "format": "RGB888"},
        transform=libcamera.Transform(hflip=ROTATE_180, vflip=ROTATE_180),
        buffer_count=2
    )
    picam2.configure(config)
    picam2.set_controls({
        "AeEnable":            True,
        "AwbEnable":           True,
        "FrameDurationLimits": (66666, 66666),  # Cap camera at ~15 FPS
    })
    picam2.start()
    time.sleep(1)  # Let auto-exposure settle
    print(f"Camera started at {FRAME_WIDTH}x{FRAME_HEIGHT}")
    print(f"Open on your PC: http://{get_local_ip()}:{STREAM_PORT}")

    # Background subtractor on grayscale (much faster than colour)
    bg_sub = cv2.createBackgroundSubtractorMOG2(
        history=300,
        varThreshold=30,
        detectShadows=False
    )
    morph_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (4, 4))

    executor    = ThreadPoolExecutor(max_workers=1)
    dnn_future  = None
    skip_count  = 0
    fps         = 0.0
    fps_time    = time.time()
    frame_count = 0

    while True:
        # ── Capture ───────────────────────────────────────────────────
        frame_rgb = picam2.capture_array()
        frame     = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        h, w      = frame.shape[:2]

        # ── Background subtraction (every frame) ──────────────────────
        gray    = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        fg_mask = bg_sub.apply(gray)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN,  morph_kernel)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, morph_kernel)
        fg_mask = cv2.dilate(fg_mask, morph_kernel, iterations=1)

        contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL,
                                        cv2.CHAIN_APPROX_SIMPLE)
        motion_found = False
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if MIN_AREA < area < MAX_AREA:
                x, y, bw, bh = cv2.boundingRect(cnt)
                aspect = bw / bh if bh > 0 else 0
                if 0.2 < aspect < 4.0:
                    cv2.rectangle(frame, (x, y), (x+bw, y+bh),
                                  (0, 220, 0), 2)
                    cv2.putText(frame, "motion", (x, y - 4),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                                (0, 220, 0), 1)
                    motion_found = True

        # ── DNN every Nth frame in background thread ───────────────────
        skip_count += 1
        if skip_count >= DNN_SKIP_FRAMES:
            skip_count = 0
            if dnn_future and dnn_future.done():
                try:
                    with dnn_lock:
                        dnn_boxes = dnn_future.result()
                except Exception:
                    pass
            dnn_future = executor.submit(run_dnn, net, frame.copy())

        # Draw cached DNN boxes
        dnn_found = False
        with dnn_lock:
            boxes = list(dnn_boxes)
        for (x1, y1, x2, y2, conf) in boxes:
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)
            label = f"Dog {conf:.0%}"
            cv2.rectangle(frame, (x1, y1 - 18),
                          (x1 + len(label) * 9, y1), (0, 0, 255), -1)
            cv2.putText(frame, label, (x1 + 2, y1 - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (255, 255, 255), 1)
            dnn_found = True

        # ── FPS counter ───────────────────────────────────────────────
        frame_count += 1
        elapsed = time.time() - fps_time
        if elapsed >= 2.0:
            fps         = frame_count / elapsed
            fps_time    = time.time()
            frame_count = 0

        # ── Status overlay ────────────────────────────────────────────
        if dnn_found:
            status, color = "DOG CONFIRMED!", (0, 0, 255)
        elif motion_found:
            status, color = "MOVEMENT", (0, 220, 0)
        else:
            status, color = "Watching...", (160, 160, 160)

        cv2.putText(frame, status, (4, 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        cv2.putText(frame, f"{fps:.1f}fps", (w - 68, 18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 0), 1)

        # ── Encode and push to stream ──────────────────────────────────
        _, jpeg = cv2.imencode('.jpg', frame,
                               [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        with frame_lock:
            latest_frame = jpeg.tobytes()


# ── MJPEG HTTP Server ─────────────────────────────────────────────────────

class StreamHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == '/stream':
            self.send_response(200)
            self.send_header('Content-type',
                'multipart/x-mixed-replace; boundary=frame')
            self.end_headers()
            try:
                while True:
                    with frame_lock:
                        frame = latest_frame
                    if frame:
                        self.wfile.write(b'--frame\r\n')
                        self.wfile.write(b'Content-Type: image/jpeg\r\n\r\n')
                        self.wfile.write(frame)
                        self.wfile.write(b'\r\n')
                    time.sleep(0.04)
            except (BrokenPipeError, ConnectionResetError):
                pass

        elif self.path == '/':
            html = """<!DOCTYPE html>
<html>
<head>
  <title>Dog Detector</title>
  <style>
    body {
      background:#111; color:#eee;
      font-family:monospace;
      display:flex; flex-direction:column;
      align-items:center; margin:0; padding:20px;
    }
    h2  { color:#7fff7f; margin-bottom:6px; }
    img {
      border:2px solid #333;
      image-rendering:pixelated;
      width:640px; height:480px;
    }
    .legend { color:#888; font-size:12px; margin-top:8px; }
  </style>
</head>
<body>
  <h2>&#128054; Black Terrier Detector</h2>
  <img src="/stream" />
  <p class="legend">
    <span style="color:#0d0">&#9632;</span> green = motion &nbsp;&nbsp;
    <span style="color:#f00">&#9632;</span> red = DNN dog confirmed
  </p>
  <p class="legend">320x240 capture &mdash; scaled 2x in browser &mdash; Pi Zero 2W</p>
</body>
</html>"""
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            self.wfile.write(html.encode())
        else:
            self.send_response(404)
            self.end_headers()


def start_server():
    server = HTTPServer(('0.0.0.0', STREAM_PORT), StreamHandler)
    server.serve_forever()


if __name__ == '__main__':
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(('localhost', STREAM_PORT)) == 0:
            print(f"Port {STREAM_PORT} busy, freeing...")
            kill_port(STREAM_PORT)

    print("Loading model...")
    net = load_model()

    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    detect_loop(net)