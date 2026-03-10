from __future__ import annotations

import cv2
import numpy as np
import pickle
import os
from insightface.app import FaceAnalysis

os.environ["INSIGHTFACE_HOME"] = "/tmp/.insightface"

EMBEDDINGS_PATH      = "embeddings/insightface.pkl"
SIMILARITY_THRESHOLD = 0.38
DETECT_SIZE          = (320, 320)
FRAME_WIDTH          = 320
FRAME_HEIGHT         = 240


class FaceEngine:
    def __init__(self):
        print("[FaceEngine] Memuat model InsightFace buffalo_l …")
        self.app = FaceAnalysis(
            name="buffalo_l",
            providers=["CPUExecutionProvider"]
        )
        self.app.prepare(ctx_id=0, det_size=DETECT_SIZE)
        self.known_embeddings_norm = None
        self.known_labels: list[str] = []
        self._load_embeddings()

    # ── Embeddings ────────────────────────────────────────
    def _load_embeddings(self):
        if not os.path.exists(EMBEDDINGS_PATH):
            print(f"[FaceEngine] PERINGATAN: File embeddings tidak ditemukan → {EMBEDDINGS_PATH}")
            return

        with open(EMBEDDINGS_PATH, "rb") as f:
            data = pickle.load(f)

        embeddings: list = data.get("embeddings", [])
        self.known_labels  = data.get("labels", [])

        if embeddings:
            emb_array = np.array(embeddings, dtype=np.float32)
            norms     = np.linalg.norm(emb_array, axis=1, keepdims=True)
            self.known_embeddings_norm = emb_array / (norms + 1e-10)
            print(f"[FaceEngine] {len(self.known_labels)} identitas dimuat: {self.known_labels}")
        else:
            self.known_embeddings_norm = None
            print("[FaceEngine] PERINGATAN: Tidak ada embedding di file pkl.")

    def reload_embeddings(self):
        self._load_embeddings()

    # ── Cosine similarity (vectorized) ────────────────────
    def _cosine_similarity_batch(self, query_embedding: np.ndarray):
        """Return (label, score). label='Unknown' jika di bawah threshold."""
        if self.known_embeddings_norm is None or len(self.known_labels) == 0:
            return "Unknown", 0.0

        query_norm   = query_embedding / (np.linalg.norm(query_embedding) + 1e-10)
        similarities = np.dot(self.known_embeddings_norm, query_norm)
        best_idx     = int(np.argmax(similarities))
        best_score   = float(similarities[best_idx])

        if best_score >= SIMILARITY_THRESHOLD:
            return self.known_labels[best_idx], best_score
        return "Unknown", best_score

    # ── Main pipeline ─────────────────────────────────────
    def process_frame(self, frame: np.ndarray) -> list[dict]:
        """
        Deteksi dan kenali wajah dalam frame.
        Mengembalikan list dict dengan kunci:
          bbox, name, nim, confidence, label, is_known
        bbox format: [top, right, bottom, left]  (koordinat frame asli)
        """
        # Resize untuk deteksi yang lebih cepat
        resized        = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))
        h_orig, w_orig = frame.shape[:2]

        scale_x = w_orig / FRAME_WIDTH
        scale_y = h_orig / FRAME_HEIGHT

        faces   = self.app.get(resized)
        results = []

        for face in faces:
            x1, y1, x2, y2 = face.bbox.astype(int)

            # Scale kembali ke ukuran frame asli
            top    = max(0,      int(y1 * scale_y))
            left   = max(0,      int(x1 * scale_x))
            bottom = min(h_orig, int(y2 * scale_y))
            right  = min(w_orig, int(x2 * scale_x))

            # Kenali wajah
            embedding          = face.embedding
            label_raw, confidence = self._cosine_similarity_batch(embedding)

            if label_raw != "Unknown":
                # Format folder dataset: "Nama_NIM"
                parts = label_raw.replace("(", "").replace(")", "").split("_")
                if len(parts) >= 2:
                    name = parts[0].strip()
                    nim  = parts[1].strip()
                else:
                    name = label_raw.strip()
                    nim  = ""
                display_label = f"{name} ({nim})" if nim else name
                is_known      = True
            else:
                name          = "Unknown"
                nim           = ""
                display_label = "Tidak Dikenali"
                confidence    = 0.0
                is_known      = False

            results.append({
                "bbox":       [top, right, bottom, left],
                "name":       name,
                "nim":        nim,
                "confidence": round(confidence * 100, 1),
                "label":      display_label,
                "is_known":   is_known,
            })

        return results