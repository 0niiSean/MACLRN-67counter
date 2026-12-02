"""Export hand-labeled server uploads in the training format.

Run from the repository root with:

    python server/export_runs.py
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(__file__).resolve().parent / "runs.db"
EXPORT_DIR = ROOT / "data" / "export_server"
LABEL_COLUMNS = [
    "run_id", "user_name", "device", "fps", "duration_s", "n_frames",
    "app_rep_count", "label_rep_count", "lighting", "distance_m",
    "clothing", "speed", "created_at",
]


def export_runs(db_path: Path = DB_PATH, out_dir: Path = EXPORT_DIR) -> int:
    """Write all hand-labeled runs from the server database; return their count."""
    with sqlite3.connect(db_path) as db:
        db.row_factory = sqlite3.Row
        runs = db.execute(
            """
            SELECT id, created_at, user_name, device, fps, duration_s,
                   app_rep_count, label_rep_count, condition_json, frames_json
            FROM runs
            WHERE label_rep_count IS NOT NULL
            ORDER BY id
            """
        ).fetchall()

    runs_dir = out_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(LABEL_COLUMNS)
        for run in runs:
            frames = json.loads(run["frames_json"])
            landmarks = np.asarray([frame["lm"] for frame in frames], dtype=np.float32).reshape(-1, 6, 2)
            timestamps = np.asarray([frame["t_ms"] for frame in frames], dtype=np.int64)
            run_id = run["id"]
            np.savez_compressed(
                runs_dir / f"run_{run_id:05d}.npz",
                lm=landmarks,
                t_ms=timestamps,
            )
            condition = json.loads(run["condition_json"]) if run["condition_json"] else {}
            writer.writerow([
                run_id, run["user_name"], run["device"], run["fps"],
                run["duration_s"], len(landmarks), run["app_rep_count"],
                run["label_rep_count"], condition.get("lighting"),
                condition.get("distance_m"), condition.get("clothing"),
                condition.get("speed"), run["created_at"],
            ])
    return len(runs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH, help="server runs database")
    parser.add_argument("--out", type=Path, default=EXPORT_DIR, help="training export directory")
    args = parser.parse_args()
    count = export_runs(args.db, args.out)
    print(f"exported {count} labeled runs to {args.out}")


if __name__ == "__main__":
    main()
