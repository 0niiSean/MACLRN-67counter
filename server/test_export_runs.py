import csv
import json
import sqlite3

import numpy as np

from export_runs import export_runs


def test_export_runs_includes_only_hand_labeled_runs(tmp_path):
    db_path = tmp_path / "runs.db"
    with sqlite3.connect(db_path) as db:
        db.execute(
            """
            CREATE TABLE runs (
                id INTEGER PRIMARY KEY,
                created_at TEXT NOT NULL,
                user_name TEXT NOT NULL,
                device TEXT,
                fps REAL NOT NULL,
                duration_s REAL NOT NULL,
                app_rep_count INTEGER NOT NULL,
                label_rep_count INTEGER,
                condition_json TEXT,
                frames_json TEXT NOT NULL
            )
            """
        )
        frames = json.dumps([
            {"t_ms": 0, "lm": [[0.25, 0.75]] * 6},
            {"t_ms": 33, "lm": [[0.5, 0.25]] * 6},
        ])
        common = ("2026-12-02T00:00:00+00:00", "jamil", "phone", 30, 2,
                  3, frames)
        db.execute(
            "INSERT INTO runs VALUES (7, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*common[:6], 0, '{"lighting":"bright","distance_m":2.0}', common[6]),
        )
        db.execute(
            "INSERT INTO runs VALUES (8, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*common[:6], None, None, common[6]),
        )

    out_dir = tmp_path / "export"
    assert export_runs(db_path, out_dir) == 1

    with (out_dir / "labels.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["run_id"] == "7"
    assert rows[0]["label_rep_count"] == "0"
    assert rows[0]["n_frames"] == "2"
    assert rows[0]["lighting"] == "bright"

    with np.load(out_dir / "runs" / "run_00007.npz") as arrays:
        assert arrays["lm"].shape == (2, 6, 2)
        assert arrays["lm"].dtype == np.float32
        assert arrays["t_ms"].tolist() == [0, 33]
    assert not (out_dir / "runs" / "run_00008.npz").exists()
