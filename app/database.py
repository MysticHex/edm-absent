from __future__ import annotations

import sqlite3
import os
from datetime import datetime
from typing import Optional, Tuple

DB_PATH                = "attendance.db"
CHECKOUT_DELAY_MINUTES = 1


class Database:
    def __init__(self):
        self._init_db()

    def _connect(self):
        conn             = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = self._connect()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS attendance (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                nim           TEXT NOT NULL,
                checkin_time  TEXT,
                checkout_time TEXT,
                date          TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()

    def record_attendance(self, name: str, nim: str) -> Tuple[str, str, Optional[int]]:
        """
        Mencatat absensi dan mengembalikan (action, pesan, sisa_detik).
        action: 'checkin' | 'checkout' | 'wait' | 'done'
        """
        conn  = self._connect()
        today = datetime.now().strftime("%Y-%m-%d")
        now   = datetime.now()

        row = conn.execute(
            "SELECT * FROM attendance WHERE nim=? AND date=? ORDER BY id DESC LIMIT 1",
            (nim, today)
        ).fetchone()

        # ── Belum ada record hari ini → Masuk ──
        if row is None:
            conn.execute(
                "INSERT INTO attendance (name, nim, checkin_time, date) VALUES (?, ?, ?, ?)",
                (name, nim, now.isoformat(), today)
            )
            conn.commit()
            conn.close()
            return "checkin", f"Kehadiran masuk tercatat untuk {name}", None

        checkin_time  = datetime.fromisoformat(row["checkin_time"])
        checkout_time = row["checkout_time"]

        # ── Sudah checkout → selesai ──
        if checkout_time is not None:
            conn.close()
            return "done", "Absensi hari ini sudah selesai", None

        elapsed      = (now - checkin_time).total_seconds()
        wait_seconds = CHECKOUT_DELAY_MINUTES * 60

        # ── Belum waktunya keluar ──
        if elapsed < wait_seconds:
            remaining = int(wait_seconds - elapsed)
            conn.close()
            return "wait", f"Absen keluar tersedia dalam {remaining} detik", remaining

        # ── Siap checkout ──
        conn.execute(
            "UPDATE attendance SET checkout_time=? WHERE id=?",
            (now.isoformat(), row["id"])
        )
        conn.commit()
        conn.close()
        return "checkout", f"Kehadiran keluar tercatat untuk {name}", None