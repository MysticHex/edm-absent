(() => {
  /* ─── Config ─────────────────────────────────────────── */
  const SEND_INTERVAL_MS = 200;
  const CAPTURE_WIDTH    = 640;
  const CAPTURE_HEIGHT   = 480;
  const JPEG_QUALITY     = 0.7;
  const SCAN_LINE_SPEED  = 1.6;
  const STATUS_LINGER_MS = 3500;

  /* ─── DOM refs ───────────────────────────────────────── */
  const video       = document.getElementById("video");
  const canvas      = document.getElementById("overlay");
  const ctx         = canvas.getContext("2d");
  const statusPanel = document.getElementById("status-panel");
  const statusText  = document.getElementById("status-text");
  const statusIcon  = document.getElementById("status-icon");

  /* ─── State ──────────────────────────────────────────── */
  let ws            = null;
  let wsReady       = false;
  let sendTimer     = null;
  let latestFaces   = [];
  let scanLineY     = 0;
  let scanDir       = 1;
  let statusTimeout = null;
  let captureCanvas = null;
  let captureCtx    = null;

  /* ─── Colours ────────────────────────────────────────── */
  const COLORS = {
    unknown  : { box: "#F25444", text: "#ffffff", bg: "rgba(242,84,68,0.10)",  label_bg: "rgba(242,84,68,0.82)"  },
    known    : { box: "#2B1F6B", text: "#ffffff", bg: "rgba(43,31,107,0.10)",  label_bg: "rgba(43,31,107,0.88)"  },
    wait     : { box: "#f5a623", text: "#ffffff", bg: "rgba(245,166,35,0.10)", label_bg: "rgba(180,110,10,0.88)" },
    done     : { box: "#F25444", text: "#ffffff", bg: "rgba(242,84,68,0.08)",  label_bg: "rgba(242,84,68,0.70)"  },
    scanLine : "rgba(242, 84, 68, 0.35)",
  };

  /* ═══════════════════════════════════════════════════════
     1.  KAMERA
  ═══════════════════════════════════════════════════════ */
  async function startCamera() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: CAPTURE_WIDTH, height: CAPTURE_HEIGHT, facingMode: "user" },
        audio: false,
      });
      video.srcObject = stream;
      await video.play();

      captureCanvas        = document.createElement("canvas");
      captureCanvas.width  = CAPTURE_WIDTH;
      captureCanvas.height = CAPTURE_HEIGHT;
      captureCtx           = captureCanvas.getContext("2d");

      canvas.width  = CAPTURE_WIDTH;
      canvas.height = CAPTURE_HEIGHT;

      setStatus("camera", "Kamera siap");
      connectWebSocket();
      requestAnimationFrame(drawLoop);
    } catch (err) {
      setStatus("error", "Akses kamera ditolak");
      console.error("[Kamera]", err);
    }
  }

  /* ═══════════════════════════════════════════════════════
     2.  WEBSOCKET
  ═══════════════════════════════════════════════════════ */
  function connectWebSocket() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);

    ws.onopen = () => {
      wsReady = true;
      setStatus("camera", "Sistem aktif — Hadapkan wajah ke kamera");
      startFrameLoop();
    };

    ws.onclose = () => {
      wsReady = false;
      stopFrameLoop();
      setStatus("error", "Koneksi terputus — mencoba menghubungkan kembali…");
      setTimeout(connectWebSocket, 3000);
    };

    ws.onerror = (e) => console.error("[WS] error", e);

    ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (!data.skipped && Array.isArray(data.faces)) {
          latestFaces = data.faces;
          handleAttendanceActions(data.faces);
        }
      } catch (e) {
        console.warn("[WS] parse error", e);
      }
    };
  }

  /* ═══════════════════════════════════════════════════════
     3.  FRAME LOOP
     Kirim frame NORMAL (tidak di-flip) ke server.
     Video di-mirror hanya di tampilan via CSS.
  ═══════════════════════════════════════════════════════ */
  function startFrameLoop() {
    if (sendTimer) return;
    sendTimer = setTimeout(function loop() {
      sendFrame();
      sendTimer = setTimeout(loop, SEND_INTERVAL_MS);
    }, SEND_INTERVAL_MS);
  }

  function stopFrameLoop() {
    if (sendTimer) { clearTimeout(sendTimer); sendTimer = null; }
  }

  function sendFrame() {
    if (!wsReady || ws.readyState !== WebSocket.OPEN) return;
    if (!video.videoWidth) return;

    // Gambar frame asli (tidak di-flip) ke capture canvas
    captureCtx.drawImage(video, 0, 0, CAPTURE_WIDTH, CAPTURE_HEIGHT);
    const b64 = captureCanvas.toDataURL("image/jpeg", JPEG_QUALITY);
    ws.send(JSON.stringify({ type: "frame", image: b64 }));
  }

  /* ═══════════════════════════════════════════════════════
     4.  FEEDBACK ABSENSI
  ═══════════════════════════════════════════════════════ */
  function handleAttendanceActions(faces) {
    for (const face of faces) {
      if (!face.action) continue;
      switch (face.action) {
        case "checkin":
          setStatus("checkin", `✓  Masuk tercatat — ${face.name}`);
          break;
        case "checkout":
          setStatus("checkout", `↩  Keluar tercatat — ${face.name}`);
          break;
        case "wait":
          setStatus("wait", `◷  ${face.action_label}`);
          break;
        case "done":
          setStatus("done", `★  Absensi selesai — ${face.name}`);
          break;
      }
    }
  }

  /* ═══════════════════════════════════════════════════════
     5.  DRAW LOOP
     Canvas TIDAK di-mirror via CSS.
     Bbox dari server = koordinat frame asli (tidak di-flip).
     Supaya kotak muncul di posisi yang benar pada video
     yang di-mirror, kita flip koordinat X secara manual.
  ═══════════════════════════════════════════════════════ */
  function drawLoop() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    drawScanLine();
    drawFaces(latestFaces);
    requestAnimationFrame(drawLoop);
  }

  function drawScanLine() {
    scanLineY += SCAN_LINE_SPEED * scanDir;
    if (scanLineY >= canvas.height) { scanLineY = canvas.height; scanDir = -1; }
    if (scanLineY <= 0)             { scanLineY = 0;             scanDir =  1; }

    const grad = ctx.createLinearGradient(0, scanLineY - 10, 0, scanLineY + 10);
    grad.addColorStop(0,   "transparent");
    grad.addColorStop(0.5, COLORS.scanLine);
    grad.addColorStop(1,   "transparent");
    ctx.fillStyle = grad;
    ctx.fillRect(0, scanLineY - 10, canvas.width, 20);
  }

  /**
   * Flip koordinat X agar bbox sejajar dengan video yang di-mirror CSS.
   * Formula: x_baru = canvas.width - x_lama
   * Contoh: left=100, right=300, width=640
   *   → left_baru  = 640 - 300 = 340
   *   → right_baru = 640 - 100 = 540
   */
  function flipBbox(top, right, bottom, left) {
    const W = canvas.width;
    return {
      top,
      bottom,
      left:  W - right,   // right lama → left baru
      right: W - left,    // left lama  → right baru
    };
  }

  function drawFaces(faces) {
    if (!faces || faces.length === 0) return;

    for (const face of faces) {
      // Flip X supaya cocok dengan video yang di-mirror
      const { top, right, bottom, left } = flipBbox(...face.bbox);
      const w = right - left;
      const h = bottom - top;

      let scheme;
      if (!face.is_known)              scheme = COLORS.unknown;
      else if (face.action === "wait") scheme = COLORS.wait;
      else if (face.action === "done") scheme = COLORS.done;
      else                             scheme = COLORS.known;

      // Background tint
      ctx.fillStyle = scheme.bg;
      ctx.fillRect(left, top, w, h);

      // Corner brackets
      drawCornerBrackets(left, top, w, h, scheme.box);

      // Label band di atas kotak
      const labelText = buildLabel(face);
      const bandH     = 28;
      const bandY     = Math.max(0, top - bandH);

      ctx.fillStyle = scheme.label_bg;
      roundRect(ctx, left, bandY, w, bandH, { tl: 3, tr: 3, bl: 0, br: 0 });
      ctx.fill();

      ctx.font         = "500 12px 'DM Sans', sans-serif";
      ctx.fillStyle    = scheme.text;
      ctx.textAlign    = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(labelText, left + w / 2, bandY + bandH / 2, w - 10);

      // Confidence bar
      if (face.is_known && face.confidence > 0) {
        drawConfidenceBar(left, bottom, w, face.confidence / 100, scheme.box);
      }
    }
  }

  function buildLabel(face) {
    if (!face.is_known) return "Tidak Dikenali";
    const conf = face.confidence ? `  ${face.confidence}%` : "";
    return `${face.label}${conf}`;
  }

  function drawCornerBrackets(x, y, w, h, color, thick = 2, len = 16) {
    ctx.strokeStyle = color;
    ctx.lineWidth   = thick;
    ctx.lineCap     = "square";

    const paths = [
      [[x,         y + len],     [x,     y],     [x + len,     y]    ],
      [[x + w - len, y],         [x + w, y],     [x + w,       y + len]],
      [[x + w,     y + h - len], [x + w, y + h], [x + w - len, y + h]],
      [[x + len,   y + h],       [x,     y + h], [x,           y + h - len]],
    ];

    for (const pts of paths) {
      ctx.beginPath();
      ctx.moveTo(...pts[0]);
      pts.slice(1).forEach(p => ctx.lineTo(...p));
      ctx.stroke();
    }
  }

  function drawConfidenceBar(x, y, w, ratio, color) {
    ctx.fillStyle = "rgba(255,255,255,0.08)";
    ctx.fillRect(x, y, w, 3);
    ctx.fillStyle = color;
    ctx.fillRect(x, y, Math.round(w * ratio), 3);
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r.tl, y);
    ctx.lineTo(x + w - r.tr, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r.tr);
    ctx.lineTo(x + w, y + h - r.br);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r.br, y + h);
    ctx.lineTo(x + r.bl, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r.bl);
    ctx.lineTo(x, y + r.tl);
    ctx.quadraticCurveTo(x, y, x + r.tl, y);
    ctx.closePath();
  }

  /* ═══════════════════════════════════════════════════════
     6.  STATUS PANEL
  ═══════════════════════════════════════════════════════ */
  const STATUS_CONFIG = {
    camera  : { icon: "◎", class: "status-camera"   },
    checkin : { icon: "✓", class: "status-checkin"  },
    checkout: { icon: "↩", class: "status-checkout" },
    wait    : { icon: "◷", class: "status-wait"     },
    done    : { icon: "★", class: "status-done"     },
    error   : { icon: "✕", class: "status-error"    },
  };

  function setStatus(type, message) {
    const cfg = STATUS_CONFIG[type] || STATUS_CONFIG.camera;
    statusIcon.textContent = cfg.icon;
    statusText.textContent = message;
    statusPanel.className  = "status-panel " + cfg.class;
    statusPanel.classList.remove("hidden", "fade-out");

    if (statusTimeout) clearTimeout(statusTimeout);
    if (type !== "camera") {
      statusTimeout = setTimeout(() => {
        statusPanel.classList.add("fade-out");
        setTimeout(() => {
          statusPanel.classList.add("hidden");
          statusPanel.classList.remove("fade-out");
        }, 500);
      }, STATUS_LINGER_MS);
    }
  }

  /* ─── Mulai ──────────────────────────────────────────── */
  startCamera();
})();