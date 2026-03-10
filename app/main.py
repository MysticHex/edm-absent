from __future__ import annotations

import base64
import json
import time

import cv2
import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi import Request

from app.database import Database
from app.face_engine import FaceEngine

app = FastAPI(title="Sistem Absensi EDM Laboratory")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Inisialisasi engine dan database satu kali saat startup
face_engine = FaceEngine()
db          = Database()

# Cooldown per identitas agar tidak double-scan cepat
# { "Nama_NIM": timestamp_terakhir }
recognition_cooldown: dict[str, float] = {}
COOLDOWN_SECONDS = 3.0

# Skip frame agar lebih ringan
frame_counters: dict[str, int] = {}
PROCESS_EVERY_N_FRAMES = 2


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    conn_id = str(id(websocket))
    frame_counters[conn_id] = 0
    print(f"[WS] Klien terhubung: {conn_id}")

    try:
        while True:
            raw  = await websocket.receive_text()
            data = json.loads(raw)

            if data.get("type") != "frame":
                continue

            # Frame skip
            frame_counters[conn_id] += 1
            if frame_counters[conn_id] % PROCESS_EVERY_N_FRAMES != 0:
                await websocket.send_text(json.dumps({"faces": [], "skipped": True}))
                continue

            # Decode base64 → numpy frame
            img_b64  = data["image"].split(",")[-1]
            img_bytes = base64.b64decode(img_b64)
            np_arr   = np.frombuffer(img_bytes, np.uint8)
            frame    = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

            if frame is None:
                await websocket.send_text(json.dumps({"faces": [], "error": "decode_gagal"}))
                continue

            # Deteksi + pengenalan wajah
            detections = face_engine.process_frame(frame)

            faces_payload = []
            now           = time.time()

            for det in detections:
                face_data: dict = {
                    "bbox":             det["bbox"],
                    "label":            det["label"],
                    "name":             det["name"],
                    "nim":              det["nim"],
                    "confidence":       det["confidence"],
                    "is_known":         det["is_known"],
                    "action":           None,
                    "action_label":     None,
                    "next_checkout_in": None,
                }

                if det["is_known"]:
                    identity_key = f"{det['name']}_{det['nim']}"
                    last_seen    = recognition_cooldown.get(identity_key, 0)

                    if now - last_seen >= COOLDOWN_SECONDS:
                        recognition_cooldown[identity_key] = now
                        action, action_label, next_checkout = db.record_attendance(
                            det["name"], det["nim"]
                        )
                        face_data["action"]           = action
                        face_data["action_label"]     = action_label
                        face_data["next_checkout_in"] = next_checkout

                faces_payload.append(face_data)

            await websocket.send_text(json.dumps({"faces": faces_payload}))

    except WebSocketDisconnect:
        print(f"[WS] Klien terputus: {conn_id}")
    except Exception as e:
        print(f"[WS] Error: {e}")
    finally:
        frame_counters.pop(conn_id, None)