"""
create_embeddings.py
====================
Scans the dataset/ folder, extracts face embeddings using InsightFace
buffalo_l model, and saves them to embeddings/insightface.pkl.

Dataset folder structure expected:
    dataset/
        Andika_13012001/
            photo1.jpg
            photo2.png
            ...
        Budi_13012002/
            photo1.jpg
            ...

Folder name format:  Name_NIM
"""

import os
import pickle
import cv2
import numpy as np
from insightface.app import FaceAnalysis

# ── Config ────────────────────────────────────────────────
DATASET_DIR    = "dataset"
OUTPUT_PATH    = "embeddings/insightface.pkl"
DETECT_SIZE    = (320, 320)
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
# ──────────────────────────────────────────────────────────


def build_embeddings():
    print("[INFO] Initialising InsightFace buffalo_l …")
    app = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=0, det_size=DETECT_SIZE)

    embeddings: list[np.ndarray] = []
    labels:     list[str]        = []
    skipped:    list[str]        = []

    if not os.path.isdir(DATASET_DIR):
        print(f"[ERROR] Dataset folder not found: {DATASET_DIR}")
        return

    identities = sorted(os.listdir(DATASET_DIR))
    if not identities:
        print("[ERROR] Dataset folder is empty.")
        return

    for identity in identities:
        identity_path = os.path.join(DATASET_DIR, identity)
        if not os.path.isdir(identity_path):
            continue

        image_files = [
            f for f in os.listdir(identity_path)
            if os.path.splitext(f)[1].lower() in SUPPORTED_EXTS
        ]

        if not image_files:
            print(f"  [SKIP] {identity} — no images found")
            continue

        print(f"\n  [{identity}]")
        identity_embeddings = []

        for img_file in image_files:
            img_path = os.path.join(identity_path, img_file)
            frame = cv2.imread(img_path)

            if frame is None:
                print(f"    ✗ Could not read: {img_file}")
                skipped.append(img_path)
                continue

            faces = app.get(frame)

            if len(faces) == 0:
                print(f"    ✗ No face detected: {img_file}")
                skipped.append(img_path)
                continue

            if len(faces) > 1:
                print(f"    ⚠ Multiple faces detected in {img_file} — using the largest")

            # Pick the largest face by bounding box area
            face = max(faces, key=lambda f: (
                (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1])
            ))

            emb = face.embedding.astype(np.float32)
            # Normalise immediately
            emb /= np.linalg.norm(emb) + 1e-10

            identity_embeddings.append(emb)
            print(f"    ✓ {img_file}")

        if not identity_embeddings:
            print(f"    [SKIP] {identity} — no valid embeddings extracted")
            continue

        # Average the embeddings across all photos of the same person,
        # then re-normalise for robust recognition
        avg_emb = np.mean(identity_embeddings, axis=0)
        avg_emb /= np.linalg.norm(avg_emb) + 1e-10

        embeddings.append(avg_emb)
        labels.append(identity)
        print(f"    → Averaged {len(identity_embeddings)} embedding(s) for [{identity}]")

    if not embeddings:
        print("\n[ERROR] No embeddings were created. Check your dataset folder.")
        return

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "wb") as f:
        pickle.dump({"embeddings": embeddings, "labels": labels}, f)

    print(f"\n{'─'*50}")
    print(f"[DONE] Saved {len(embeddings)} identity embedding(s) → {OUTPUT_PATH}")
    if skipped:
        print(f"[WARN] {len(skipped)} image(s) skipped (no face / unreadable):")
        for s in skipped:
            print(f"       • {s}")
    print(f"{'─'*50}")


if __name__ == "__main__":
    build_embeddings()