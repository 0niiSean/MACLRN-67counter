"""Record 30 second runs with the laptop webcam, ready for training.

Setup is in tools/README.md. Run from the repo root:

    python tools/record_run.py --folder "G:\\My Drive\\...\\67 Recordings"   # once, remembered
    python tools/record_run.py --check          # left/right test, once per laptop and camera
    python tools/record_run.py                  # record runs
    python tools/record_run.py --build          # rebuild data/export from everyone's runs

Each run is saved as <folder>/<user>/<name>.mp4 and .json. Without a folder it
goes to data/videos/. The video is for the second hand count, the .json holds the
body points in the upload format of docs/data_format.md.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

import video_to_run as v

LOCAL_FOLDER = v.ROOT / "data" / "videos"
TEMP_DIR = v.ROOT / "data" / "tmp"
EXPORT_DIR = v.ROOT / "data" / "export"
FPS = 30
COUNTDOWN_S = 3
CHECK_S = 5
CHOICES = {"lighting": ("bright", "dim"), "distance": ("1.5m", "2m", "3m"),
           "clothing": ("dark", "light", "loose"), "speed": ("slow", "normal", "fast")}
WINDOW = "67counter recorder"


def next_number(user_dir: Path, user: str) -> int:
    pattern = re.compile(rf"^{re.escape(user)}_(\d+)_")
    numbers = [int(m.group(1)) for p in user_dir.glob("*") if (m := pattern.match(p.name.lower()))]
    return max(numbers, default=0) + 1


def run_name(user: str, number: int, condition: dict) -> str:
    return "_".join([user, f"{number:02d}", *(condition[k] for k in CHOICES)])


def ticks_due(elapsed_s: float, written: int, total: int) -> int:
    """How many times to write the newest camera frame so the video stays at a true 30 fps."""
    due = min(int(elapsed_s * FPS) + 1, total)
    return max(due - written, 0)


def capture(read_frame, write_frame, show, duration_s: float, clock=time.monotonic) -> float | None:
    """Record for `duration_s`. Returns the real camera fps, or None if cancelled."""
    total = int(duration_s * FPS)
    start = clock()
    written = captured = 0
    while written < total:
        frame = read_frame()
        elapsed = clock() - start
        captured += 1
        for _ in range(ticks_due(elapsed, written, total)):
            write_frame(frame)
            written += 1
        if show(frame, f"{max(duration_s - elapsed, 0):.0f} s left   Q cancels"):
            return None
    return captured / max(clock() - start, 1e-6)


def ask(prompt: str, default: str = "", choices: tuple[str, ...] = ()) -> str:
    hint = f" ({'/'.join(choices)})" if choices else ""
    while True:
        answer = input(f"{prompt}{hint}{f' [{default}]' if default else ''}: ").strip().lower() or default
        if not choices and answer:
            return answer
        if choices:
            matches = [c for c in choices if c == answer] or [c for c in choices if answer and c.startswith(answer)]
            if len(matches) == 1:
                return matches[0]
        print("  please try again")


def ask_count() -> int | None:
    while True:
        answer = input("Your hand count (Enter to add later, d to discard this run): ").strip().lower()
        if answer == "d":
            raise KeyboardInterrupt
        if not answer:
            return None
        if answer.isdigit():
            return int(answer)
        print("  type a whole number")


class Camera:
    def __init__(self, index: int, mirrored: bool):
        import cv2

        self.cv2, self.mirrored = cv2, mirrored
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(index, backend)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.cap.set(cv2.CAP_PROP_FPS, FPS)
        if not self.cap.isOpened():
            sys.exit(f"cannot open camera {index}, close other apps using it or try --camera 1")

    def read(self):
        """One frame as it will be saved: portrait 3:4 and not mirrored."""
        ok, image = self.cap.read()
        if not ok:
            raise RuntimeError("the camera stopped sending frames")
        h, w = image.shape[:2]
        x, y, cw, ch = v.crop_box(w, h)
        image = self.cv2.resize(image[y:y + ch, x:x + cw], (v.FRAME_W, v.FRAME_H))
        return self.cv2.flip(image, 1) if self.mirrored else image

    def show(self, frame, text: str) -> int | None:
        """Mirrored preview. Returns the pressed key if it is Q or Esc, or Space."""
        view = self.cv2.flip(frame, 1)
        self.cv2.rectangle(view, (0, 0), (view.shape[1], 44), (0, 0, 0), -1)
        self.cv2.putText(view, text, (10, 30), self.cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        self.cv2.imshow(WINDOW, view)
        key = self.cv2.waitKey(1) & 0xFF
        return key if key in (ord("q"), 27, 32) else None

    def close(self):
        self.cap.release()
        self.cv2.destroyAllWindows()


def record_clip(camera_index: int, mirrored: bool, path: Path, duration_s: float, hint: str) -> float | None:
    """Preview, wait for Space, count down, record to `path`. None if cancelled."""
    camera = Camera(camera_index, mirrored)
    writer = None

    def cancelled(frame, text):
        return camera.show(frame, text) in (ord("q"), 27)

    try:
        while True:
            key = camera.show(camera.read(), f"{hint}  SPACE starts")
            if key == 32:
                break
            if key is not None:
                return None
        start = time.monotonic()
        while (left := COUNTDOWN_S - (time.monotonic() - start)) > 0:
            if cancelled(camera.read(), f"Get ready {int(left) + 1}"):
                return None
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = camera.cv2.VideoWriter(str(path), camera.cv2.VideoWriter_fourcc(*"mp4v"), FPS,
                                        (v.FRAME_W, v.FRAME_H))
        if not writer.isOpened():
            sys.exit(f"cannot write video to {path}")
        return capture(camera.read, writer.write, cancelled, duration_s)
    finally:
        if writer is not None:
            writer.release()
        camera.close()


def check(config: dict, camera_index: int, model: Path) -> None:
    clip = TEMP_DIR / "check.mp4"
    mirrored = bool(config.get("mirrored", False))
    print("Left/right test: raise ONLY your left hand, well above the right, and hold it.")
    if record_clip(camera_index, mirrored, clip, CHECK_S, "Raise LEFT hand.") is None:
        sys.exit("cancelled")
    frames, _, _ = v.extract_frames(clip, model, 0.0, False, full_run=False)
    clip.unlink(missing_ok=True)
    left, right = v.hands_up(frames)
    print(f"frames with left hand up {left}, right hand up {right}")
    if left > right:
        print("OK, left and right are correct")
    elif right > left:
        config["mirrored"] = not mirrored
        v.save_config(config)
        print("SWAPPED: this camera is mirrored. The setting was fixed, run --check once more.")
    else:
        sys.exit("UNCLEAR: keep both arms in the frame and raise one hand much higher")


def record_one(config: dict, camera_index: int, model: Path, folder: Path, user: str, condition: dict) -> None:
    user_dir = folder / user
    user_dir.mkdir(parents=True, exist_ok=True)
    name = run_name(user, next_number(user_dir, user), condition)
    temp = TEMP_DIR / f"{name}.mp4"
    try:
        camera_fps = record_clip(camera_index, bool(config.get("mirrored", False)), temp,
                                 v.DURATION_S, name)
        if camera_fps is None:
            print("cancelled, nothing saved")
            return
        # ask before showing the counter, so it cannot influence the hand count
        label = ask_count()
        print("finding body points, this takes a moment ...")
        frames, fps, examined = v.extract_frames(temp, model, 0.0, False)
        if not frames:
            print("FAILED: no person detected, nothing saved")
            return
        payload = v.build_payload(name, frames, min(fps, camera_fps), label)
        payload["device"] = "webcam"
        detected = len(frames) / examined
        print(f"counter {payload['app_rep_count']}, hand {'-' if label is None else label}, "
              f"pose found in {detected:.0%} of frames")
        if detected < 0.9:
            print("WARNING: pose often missing, check framing and lighting")
        if camera_fps < 20:
            print(f"WARNING: camera ran at only {camera_fps:.0f} fps, add more light")
        if ask("Keep this run?", "y", ("y", "n")) == "n":
            print("discarded")
            return
        (user_dir / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
        shutil.move(str(temp), str(user_dir / f"{name}.mp4"))
        print(f"saved {user_dir / name}.mp4 and .json")
    except KeyboardInterrupt:
        print("\ndiscarded")
    finally:
        temp.unlink(missing_ok=True)


def build(folder: Path) -> None:
    sources = [v.ROOT / "data" / "payloads", folder]
    total = v.write_export(sources, EXPORT_DIR)
    print(f"export rebuilt with {total} runs in {EXPORT_DIR}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, help="shared Drive folder, remembered for next time")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--check", action="store_true", help="left/right test for this camera")
    ap.add_argument("--build", action="store_true", help="only rebuild data/export")
    args = ap.parse_args()

    config = v.load_config()
    if args.folder:
        if not args.folder.is_dir():
            sys.exit(f"folder not found: {args.folder}")
        config["folder"] = str(args.folder)
        v.save_config(config)
        print(f"recordings will be saved to {args.folder}")
        if not (args.check or args.build):
            return
    folder = Path(config["folder"]) if config.get("folder") else LOCAL_FOLDER
    if config.get("folder") and not folder.is_dir():
        sys.exit(f"the saved folder is not available: {folder}\n"
                 "start Google Drive, or set another one with --folder")
    if args.build:
        build(folder)
        return

    model = next((p for p in v.MODEL_PATHS if p.is_file()), None)
    if model is None:
        sys.exit(f"pose model not found, download it to {v.MODEL_PATHS[0]} from\n{v.MODEL_URL}")
    if args.check:
        check(config, args.camera, model)
        return

    print(f"saving to {folder}")
    try:
        user = ask("Your name (letters only)", config.get("user", ""))
        while not re.fullmatch(r"[a-z0-9]+", user):
            user = ask("Use letters and numbers only, no spaces")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\ncancelled")
    config["user"] = user
    recorded = False
    try:
        while True:
            last = config.get("condition", {})
            condition = {key: ask(key, last.get(key, ""), choices) for key, choices in CHOICES.items()}
            config["condition"] = condition
            v.save_config(config)
            record_one(config, args.camera, model, folder, user, condition)
            recorded = True
            if ask("Record another?", "y", ("y", "n")) == "n":
                break
    except (KeyboardInterrupt, EOFError):
        print()
    if recorded:
        build(folder)


if __name__ == "__main__":
    main()
