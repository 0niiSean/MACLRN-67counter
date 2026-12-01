"""Turn recorded videos into runs, so data collection does not wait for the app.

Videos stay on your computer and the team Drive. Only landmark numbers are written.
Setup and recording rules are in tools/README.md. Run from the repo root:

    # one video
    python tools/video_to_run.py data/videos/sean_01_bright_2m_dark_fast.mp4 --label 52 --start 2.5

    # a whole folder, with hand counts and start times in <folder>/counts.csv
    python tools/video_to_run.py data/videos

Each video becomes data/payloads/<name>.json (the upload format in
docs/data_format.md), and data/export/ is rebuilt from all payloads so that
training/train.py can read it.

Name videos  user_number_lighting_distance_clothing_speed , for example
sean_01_bright_2m_dark_fast.mp4
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from rule_counter import count_run, wrist_signal  # noqa: E402

MEDIAPIPE_IDS = (11, 12, 13, 14, 15, 16)  # order in docs/data_format.md
FRAME_W, FRAME_H = 480, 640               # what the phone app feeds MediaPipe (portrait 3:4)
DURATION_S = 30.0
TARGET_FPS = 30.0
CONFIG_PATH = ROOT / "data" / "record_config.json"
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".webm"}
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
MODEL_PATHS = (ROOT / "data" / "pose_landmarker_lite.task",
               ROOT / "app" / "src" / "main" / "assets" / "pose_landmarker_lite.task")


def load_config() -> dict:
    """Per laptop settings (shared folder, camera), kept in data/ so Git ignores them."""
    if not CONFIG_PATH.is_file():
        return {}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(config: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")


def parse_name(stem: str) -> tuple[str, dict]:
    """sean_01_bright_2m_dark_fast -> ("sean", {condition})."""
    parts = stem.lower().split("_")
    if len(parts) != 6:
        raise ValueError(f"'{stem}' should look like user_number_lighting_distance_clothing_speed")
    user, _, lighting, distance, clothing, speed = parts
    allowed = {"lighting": (lighting, ("bright", "dim")),
               "clothing": (clothing, ("dark", "light", "loose")),
               "speed": (speed, ("slow", "normal", "fast"))}
    for key, (value, choices) in allowed.items():
        if value not in choices:
            raise ValueError(f"'{stem}': {key} '{value}' should be one of {', '.join(choices)}")
    try:
        distance_m = float(distance.removesuffix("m"))
    except ValueError:
        raise ValueError(f"'{stem}': distance '{distance}' should look like 1.5m, 2m, or 3m") from None
    return user, {"lighting": lighting, "distance_m": distance_m,
                  "clothing": clothing, "speed": speed}


def crop_box(width: int, height: int) -> tuple[int, int, int, int]:
    """Center crop (x, y, w, h) to the 3:4 shape of the phone frames.

    Coordinates are normalized by width and height separately, so a different
    shape would change the wrist signal and not match the phone.
    """
    if width * 4 > height * 3:
        w = round(height * 3 / 4)
        return (width - w) // 2, 0, w, height
    h = round(width * 4 / 3)
    return 0, (height - h) // 2, width, h


def build_payload(name: str, frames: list[dict], fps: float, label: int | None) -> dict:
    user, condition = parse_name(name)
    return {
        "schema_version": 1,
        "user_name": user,
        "device": "video",
        "fps": round(fps, 2),
        "duration_s": DURATION_S,
        "app_rep_count": count_run(frames).count,
        "label_rep_count": label,
        "condition": condition,
        "frames": frames,
    }


def hands_up(frames: list[dict], margin: float = 0.3) -> tuple[int, int]:
    """Frames where the (left, right) wrist is clearly the higher one."""
    signal = [wrist_signal(f["lm"]) for f in frames]
    return sum(s > margin for s in signal), sum(s < -margin for s in signal)


@contextmanager
def quiet_native_logs():
    """Hide the log lines MediaPipe and LiteRT write straight to the error stream.

    Python errors are not affected, they are shown after the stream is restored.
    """
    sys.stderr.flush()
    saved = os.dup(2)
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 2)
        yield
    finally:
        sys.stderr.flush()
        os.dup2(saved, 2)
        os.close(saved)
        os.close(devnull)


def extract_frames(video: Path, model: Path, start_s: float, mirrored: bool,
                   full_run: bool = True) -> tuple[list[dict], float, int]:
    """Returns (frames with a detected pose, sampling fps, frames examined)."""
    with quiet_native_logs():
        return _extract_frames(video, model, start_s, mirrored, full_run)


def _extract_frames(video: Path, model: Path, start_s: float, mirrored: bool,
                    full_run: bool) -> tuple[list[dict], float, int]:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError("cannot open the video")
    source_fps = cap.get(cv2.CAP_PROP_FPS)
    if not source_fps or source_fps <= 0:
        raise ValueError("the video has no frame rate information")
    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=model.read_bytes()),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    frames, examined, index, last_t = [], 0, 0, -1.0
    next_sample_ms, step_ms = 0.0, 1000 / TARGET_FPS
    try:
        with vision.PoseLandmarker.create_from_options(options) as landmarker:
            while True:
                ok, image = cap.read()
                if not ok:
                    break
                t_ms = (index / source_fps - start_s) * 1000
                index += 1
                if t_ms < 0:
                    continue
                if t_ms >= DURATION_S * 1000:
                    break
                last_t = t_ms
                if t_ms < next_sample_ms - 1:  # thin out 60 fps video to about 30
                    continue
                next_sample_ms += step_ms
                height, width = image.shape[:2]
                if width > height:
                    raise ValueError("landscape video, record with the phone upright")
                x, y, w, h = crop_box(width, height)
                image = cv2.resize(image[y:y + h, x:x + w], (FRAME_W, FRAME_H))
                if mirrored:
                    image = cv2.flip(image, 1)
                rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
                result = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(index * 1000 / source_fps))
                examined += 1
                if result.pose_landmarks:
                    pose = result.pose_landmarks[0]
                    frames.append({"t_ms": int(round(t_ms)),
                                   "lm": [[round(pose[i].x, 4), round(pose[i].y, 4)] for i in MEDIAPIPE_IDS]})
    finally:
        cap.release()
    if full_run and last_t < (DURATION_S - 0.5) * 1000:
        raise ValueError(f"video ends too early, it needs {DURATION_S:.0f} s after --start {start_s}")
    return frames, min(source_fps, TARGET_FPS), examined


def find_payloads(folders: list[Path]) -> list[tuple[Path, dict]]:
    """Every run .json under the folders (including one subfolder per member)."""
    found = []
    for folder in folders:
        for file in sorted(folder.rglob("*.json")):
            try:
                run = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                print(f"skipped unreadable {file.name}: {error}")
                continue
            if isinstance(run, dict) and run.get("frames"):
                found.append((file, run))
    return found


def write_export(payload_dirs: list[Path], out: Path) -> int:
    """Rebuild the training export (docs/data_format.md) from every payload file."""
    (out / "runs").mkdir(parents=True, exist_ok=True)
    runs = find_payloads(payload_dirs)
    with open(out / "labels.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["run_id", "user_name", "device", "fps", "duration_s", "n_frames",
                         "app_rep_count", "label_rep_count", "lighting", "distance_m",
                         "clothing", "speed", "created_at"])
        for run_id, (file, run) in enumerate(runs, start=1):
            lm = np.array([f["lm"] for f in run["frames"]], dtype=np.float32).reshape(-1, 6, 2)
            t_ms = np.array([f["t_ms"] for f in run["frames"]], dtype=np.int64)
            np.savez_compressed(out / "runs" / f"run_{run_id:05d}.npz", lm=lm, t_ms=t_ms)
            c = run.get("condition") or {}
            label = run.get("label_rep_count")
            writer.writerow([run_id, run["user_name"], run.get("device"), run["fps"],
                             run["duration_s"], len(lm), run["app_rep_count"],
                             "" if label is None else label, c.get("lighting"),
                             c.get("distance_m"), c.get("clothing"), c.get("speed"), file.stem])
    return len(runs)


def read_counts(folder: Path) -> dict[str, tuple[int | None, float | None]]:
    """counts.csv columns: file, hand_count, start_s (the last two may be blank)."""
    path = folder / "counts.csv"
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return {row["file"].strip(): (
            int(row["hand_count"]) if (row.get("hand_count") or "").strip() else None,
            float(row["start_s"]) if (row.get("start_s") or "").strip() else None,
        ) for row in csv.DictReader(fh)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path, help="a video, or a folder of videos")
    ap.add_argument("--label", type=int, help="hand count (single video)")
    ap.add_argument("--start", type=float, default=0.0, help="second where the 30 s run begins")
    ap.add_argument("--mirrored", action="store_true",
                    help="the video was saved mirrored (selfie style), flip it back")
    ap.add_argument("--check", action="store_true",
                    help="left/right test on a short clip where only the left hand is raised")
    ap.add_argument("--model", type=Path, help="pose_landmarker_lite.task")
    ap.add_argument("--payloads", type=Path, default=ROOT / "data" / "payloads")
    ap.add_argument("--export", type=Path, default=ROOT / "data" / "export")
    ap.add_argument("--post", metavar="URL", help="also upload to the server")
    args = ap.parse_args()

    model = args.model or next((p for p in MODEL_PATHS if p.is_file()), None)
    if model is None or not model.is_file():
        sys.exit(f"pose model not found, download it to {MODEL_PATHS[0]} from\n{MODEL_URL}")
    if args.input.is_dir():
        if args.label is not None:
            sys.exit("--label is for a single video, use counts.csv for a folder")
        videos = sorted(p for p in args.input.iterdir() if p.suffix.lower() in VIDEO_SUFFIXES)
        counts = read_counts(args.input)
    else:
        videos, counts = [args.input], read_counts(args.input.parent)
    if not videos:
        sys.exit(f"no videos found in {args.input}")

    if args.check:
        if len(videos) != 1:
            sys.exit("--check takes a single video")
        try:
            frames, _, _ = extract_frames(videos[0], model, args.start, args.mirrored, full_run=False)
        except (ValueError, OSError) as error:
            sys.exit(f"FAILED: {error}")
        left, right = hands_up(frames)
        print(f"frames with left hand up {left}, right hand up {right}")
        if left > right:
            print("OK, use the same settings for your recordings")
        elif right > left:
            sys.exit("SWAPPED: run again " + ("without" if args.mirrored else "with") + " --mirrored")
        else:
            sys.exit("UNCLEAR: raise one hand well above the other, with arms in frame")
        return

    args.payloads.mkdir(parents=True, exist_ok=True)
    failed = 0
    for video in videos:
        label, start = counts.get(video.name, (None, None))
        label = args.label if args.label is not None else label
        start = args.start if start is None else start
        try:
            parse_name(video.stem)  # fail fast on a bad name
            frames, fps, examined = extract_frames(video, model, start, args.mirrored)
            if not frames:
                raise ValueError("no person detected")
            payload = build_payload(video.stem, frames, fps, label)
        except (ValueError, OSError) as error:
            failed += 1
            print(f"FAILED {video.name}: {error}")
            continue
        (args.payloads / f"{video.stem.lower()}.json").write_text(json.dumps(payload), encoding="utf-8")
        detected = len(frames) / examined
        print(f"OK {video.name}: counter {payload['app_rep_count']}, hand {label if label is not None else '-'}, "
              f"pose found in {detected:.0%} of frames")
        if detected < 0.9:
            print("   WARNING: pose often missing, check framing and lighting")
        if args.post:
            request = urllib.request.Request(
                args.post.rstrip("/") + "/runs", data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=20) as response:
                print("   uploaded", response.read().decode())

    sources = [args.payloads]
    shared = load_config().get("folder")  # keep runs from record_run.py in the export
    if shared:
        sources.append(Path(shared))
    total = write_export(sources, args.export)
    print(f"export rebuilt with {total} runs in {args.export}")
    if failed:
        sys.exit(f"{failed} video(s) failed")


if __name__ == "__main__":
    main()
