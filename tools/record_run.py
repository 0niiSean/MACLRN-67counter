"""Record 30 second runs with the laptop webcam, ready for training.

Setup is in tools/README.md. Run from the repo root:

    python tools/record_run.py                  # record runs, asks for anything it still needs
    python tools/record_run.py --pick-camera    # choose another camera
    python tools/record_run.py --check          # repeat the left/right test
    python tools/record_run.py --folder "G:\\My Drive\\...\\67 Recordings"   # change the folder
    python tools/record_run.py --build          # rebuild data/export from everyone's runs

On first use it asks for the shared folder, lets you pick a camera, and tests
left and right for that camera. The answers are remembered on this laptop.

Each run is saved as <folder>/<user>/<name>.mp4 and .json. Without a folder it
goes to data/videos/. The video is for the second hand count, the .json holds the
body points in the upload format of docs/data_format.md.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import video_to_run as v

LOCAL_FOLDER = v.ROOT / "data" / "videos"
BACKUP_DIR = v.ROOT / "data" / "backup"
TEMP_DIR = v.ROOT / "data" / "tmp"
EXPORT_DIR = v.ROOT / "data" / "export"
FPS = 30
COUNTDOWN_S = 10  # time to walk to your spot after pressing SPACE
CHECK_S = 5
DONE_S = 2.5
CAMERA_NUMBERS = range(4)
PREVIEW_S = 3
CHOICES = {"lighting": ("bright", "dim"), "distance": ("1.5m", "2m", "3m"),
           "clothing": ("dark", "light", "loose"), "speed": ("slow", "normal", "fast")}
WINDOW = "67counter recorder"
# colors are blue, green, red
GREY, YELLOW, RED, GREEN = (90, 90, 90), (0, 215, 255), (0, 0, 230), (0, 180, 0)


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
    """Record for `duration_s`. `show(frame, seconds_left)` returns True to cancel.

    Returns the real camera fps, or None if cancelled.
    """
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
        if show(frame, max(duration_s - elapsed, 0.0)):
            return None
    return captured / max(clock() - start, 1e-6)


# ---------- terminal prompts ----------

def choose(title: str, options: tuple[str, ...], default: str = "") -> str:
    """Numbered menu. Enter repeats the default."""
    default_number = options.index(default) + 1 if default in options else None
    print(f"\n{title}")
    for number, option in enumerate(options, start=1):
        print(f"  {number}) {option}{'   <- Enter' if number == default_number else ''}")
    while True:
        answer = input("Type a number: ").strip()
        if not answer and default_number:
            return default
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        print(f"  please type a number from 1 to {len(options)}")


def ask_name(default: str) -> str:
    while True:
        hint = f" [Enter = {default}]" if default else ""
        answer = input(f"Your first name{hint}: ").strip().lower() or default
        if re.fullmatch(r"[a-z0-9]+", answer):
            return answer
        print("  letters only, no spaces")


def ask_count() -> int | None:
    print("\nHow many reps did YOU count? (each time your left hand reached the top)")
    while True:
        answer = input("Type the number, or press Enter to add it later: ").strip()
        if not answer:
            return None
        if answer.isdigit():
            return int(answer)
        print("  type a whole number")


# ---------- camera window and sounds ----------

def beep(frequency: int, milliseconds: int) -> None:
    """Short sound in the background, so recording does not pause."""
    def play():
        if sys.platform == "win32":
            import winsound

            winsound.Beep(frequency, milliseconds)
        else:
            print("\a", end="", flush=True)

    threading.Thread(target=play, daemon=True).start()


def open_capture(cv2, index: int):
    """An opened camera that really delivers frames, or None."""
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    cap = cv2.VideoCapture(index, backend)
    if cap.isOpened():
        # compressed MJPG lets USB webcams reach 30 fps at this size
        mjpg = cv2.VideoWriter_fourcc(*"MJPG")
        cap.set(cv2.CAP_PROP_FOURCC, mjpg)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, FPS)
        cap.set(cv2.CAP_PROP_FOURCC, mjpg)  # some drivers reset it when the size changes
        if cap.read()[0]:
            return cap
    cap.release()
    return None


def open_window(cv2) -> None:
    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, 540, 720)
    cv2.moveWindow(WINDOW, 60, 20)
    cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)  # do not hide behind the editor


class Camera:
    shown = False  # becomes True once the window has really appeared

    def __init__(self, index: int, mirrored: bool):
        import cv2

        self.cv2, self.mirrored = cv2, mirrored
        self.cap = open_capture(cv2, index)
        if self.cap is None:
            sys.exit(f"cannot open camera {index}. Close other apps using it, or run --pick-camera")
        open_window(cv2)

    def window_closed(self) -> bool:
        """True only if the window was visible before and is gone now (X button).

        A new window can report "not visible" for the first frames.
        """
        if self.cv2.getWindowProperty(WINDOW, self.cv2.WND_PROP_VISIBLE) >= 1:
            self.shown = True
            return False
        return self.shown

    def read(self):
        """One frame as it will be saved: portrait 3:4 and not mirrored."""
        ok, image = self.cap.read()
        if not ok:
            raise RuntimeError("the camera stopped sending frames")
        h, w = image.shape[:2]
        x, y, cw, ch = v.crop_box(w, h)
        image = self.cv2.resize(image[y:y + ch, x:x + cw], (v.FRAME_W, v.FRAME_H))
        return self.cv2.flip(image, 1) if self.mirrored else image

    def _text(self, view, text: str, y: int, scale: float, color=(255, 255, 255)) -> None:
        """Centered text with a black outline, shrunk if it is wider than the picture."""
        font = self.cv2.FONT_HERSHEY_DUPLEX
        width = self.cv2.getTextSize(text, font, scale, 2)[0][0]
        if width > view.shape[1] - 30:
            scale *= (view.shape[1] - 30) / width
            width = self.cv2.getTextSize(text, font, scale, 2)[0][0]
        origin = ((view.shape[1] - width) // 2, y)
        thickness = max(2, int(scale * 1.5))
        self.cv2.putText(view, text, origin, font, scale, (0, 0, 0), thickness + 5)
        self.cv2.putText(view, text, origin, font, scale, color, thickness)

    def show(self, frame, title: str, color=GREY, big: str = "", hint: str = "",
             progress: float | None = None) -> str | None:
        """Mirrored preview with instructions. Returns "start" or "cancel" on a key press."""
        if self.shown and self.window_closed():  # checked first, imshow would reopen it
            return "cancel"
        view = self.cv2.flip(frame, 1)
        h, w = view.shape[:2]
        self.cv2.rectangle(view, (0, 0), (w - 1, h - 1), color, 14)
        self.cv2.rectangle(view, (0, 0), (w, 70), color, -1)
        self._text(view, title, 47, 1.1)
        if big:
            self._text(view, big, h // 2 + 40, 5.0 if len(big) <= 2 else 3.0)
        if progress is not None:
            self.cv2.rectangle(view, (0, 70), (int(w * progress), 84), (255, 255, 255), -1)
        if hint:
            self._text(view, hint, h - 28, 0.8)
        self.cv2.imshow(WINDOW, view)
        key = self.cv2.waitKey(1) & 0xFF
        self.key = None if key == 0xFF else key
        if self.window_closed():
            return "cancel"
        if key in (32, 13):
            return "start"
        return "cancel" if key in (ord("q"), ord("Q"), 27) else None

    def close(self):
        self.cap.release()
        self.cv2.destroyAllWindows()


def record_clip(camera_index: int, mirrored: bool, path: Path, duration_s: float,
                instruction: str, countdown_s: float = COUNTDOWN_S) -> float | None:
    """Preview, wait for SPACE, count down, record to `path`. None if cancelled."""
    print("\nOpening the camera ...")
    camera = Camera(camera_index, mirrored)
    writer = None
    try:
        print("A camera window opened. CLICK IT, then press SPACE to start the countdown (Q cancels).")
        opened, frames_seen, speed = time.monotonic(), 0, ""
        while True:
            frame = camera.read()
            frames_seen += 1
            if (elapsed := time.monotonic() - opened) >= 2:
                fps_now = frames_seen / elapsed
                speed = f"Camera {fps_now:.0f} fps" + ("  TOO SLOW, add light" if fps_now < 20 else "  OK")
                opened, frames_seen = time.monotonic(), 0
            key = camera.show(frame, "PRESS SPACE", GREY, hint=speed or instruction)
            if key == "start":
                break
            if key == "cancel":
                return None

        print(f"Countdown: {countdown_s:.0f} seconds. Go to your spot.")
        start, last = time.monotonic(), None
        while (left := countdown_s - (time.monotonic() - start)) > 0:
            number = math.ceil(left)
            if number != last:
                last = number
                beep(880, 150)
            if camera.show(camera.read(), "GET READY", YELLOW, str(number), instruction) == "cancel":
                return None

        path.parent.mkdir(parents=True, exist_ok=True)
        writer = camera.cv2.VideoWriter(str(path), camera.cv2.VideoWriter_fourcc(*"mp4v"), FPS,
                                        (v.FRAME_W, v.FRAME_H))
        if not writer.isOpened():
            sys.exit(f"cannot write video to {path}")

        print("RECORDING ... GO!")
        beep(1500, 700)  # long high beep: start
        warned: set[int] = set()

        def while_recording(frame, seconds_left):
            number = math.ceil(seconds_left)
            if number in (3, 2, 1) and number not in warned:
                warned.add(number)
                beep(1100, 120)
            title = "GO!" if seconds_left > duration_s - 1.5 else "RECORDING"
            return camera.show(frame, f"{title}  {number}s left", RED, hint="Q cancels",
                               progress=1 - seconds_left / duration_s) == "cancel"

        fps = capture(camera.read, writer.write, while_recording, duration_s)
        if fps is None:
            return None

        print("STOP. Recording finished.")
        beep(500, 900)  # long low beep: end
        end = time.monotonic() + DONE_S
        while time.monotonic() < end:
            camera.show(camera.read(), "FINISHED", GREEN, "STOP", "Go back to the laptop")
        return fps
    finally:
        if writer is not None:
            writer.release()
        camera.close()


# ---------- camera choice and left/right ----------

def find_cameras(cv2, numbers=CAMERA_NUMBERS) -> list[int]:
    found = []
    for index in numbers:
        cap = open_capture(cv2, index)
        if cap is not None:
            found.append(index)
            cap.release()
    return found


def pick_camera() -> int | None:
    """Show each camera in turn until its number is typed in the window. None if cancelled."""
    import cv2

    print("\nLooking for cameras 0 to 3, this takes a few seconds ...")
    found = find_cameras(cv2)
    if not found:
        sys.exit("no camera found. Plug it in, close other apps using it, and run again")
    numbers = ", ".join(map(str, found))
    print(f"Found camera(s): {numbers}. A window shows them one after another.")
    print("CLICK THE WINDOW, then press the number of the camera you want (Q cancels).")
    open_window(cv2)
    screen = Camera.__new__(Camera)  # reuse the drawing code without opening a camera
    screen.cv2 = cv2
    try:
        while True:
            for index in found:
                cap = open_capture(cv2, index)
                if cap is None:
                    continue
                try:
                    end = time.monotonic() + PREVIEW_S
                    while time.monotonic() < end:
                        ok, image = cap.read()
                        if not ok:
                            break
                        h, w = image.shape[:2]
                        x, y, cw, ch = v.crop_box(w, h)
                        image = cv2.resize(image[y:y + ch, x:x + cw], (v.FRAME_W, v.FRAME_H))
                        key = screen.show(image, f"CAMERA {index}", GREY, hint=f"Press {numbers} to choose")
                        if key == "cancel":
                            return None
                        if screen.key is not None and screen.key - ord("0") in found:
                            return screen.key - ord("0")
                finally:
                    cap.release()
    finally:
        cv2.destroyAllWindows()


def camera_settings(config: dict, camera_index: int) -> dict | None:
    """Saved settings of a camera that already passed the left/right test."""
    return config.get("cameras", {}).get(str(camera_index))


def left_right_test(camera_index: int, mirrored: bool, model: Path) -> str | None:
    """"ok", "swapped", "unclear", or None if cancelled."""
    clip = TEMP_DIR / "check.mp4"
    try:
        if record_clip(camera_index, mirrored, clip, CHECK_S, "Raise only your LEFT hand", 5) is None:
            return None
        frames, _, _ = v.extract_frames(clip, model, 0.0, False, full_run=False)
    finally:
        clip.unlink(missing_ok=True)
    left, right = v.hands_up(frames)
    return "ok" if left > right else "swapped" if right > left else "unclear"


def verify_camera(config: dict, camera_index: int, model: Path) -> bool:
    """Run the left/right test until it passes, then remember the setting for this camera."""
    saved = camera_settings(config, camera_index)
    mirrored = bool(saved and saved["mirrored"])
    swaps = 0
    print(f"\nLeft/right test for camera {camera_index}.")
    while True:
        print("Raise ONLY your LEFT hand, well above the right, and hold it for the whole test.")
        result = left_right_test(camera_index, mirrored, model)
        if result is None:
            print("Test cancelled.")
            return False
        if result == "ok":
            config.setdefault("cameras", {})[str(camera_index)] = {"mirrored": mirrored}
            v.save_config(config)
            print(f"OK, left and right are correct. Saved for camera {camera_index}.")
            return True
        if result == "swapped":
            swaps += 1
            mirrored = not mirrored
            print("SWAPPED: the picture was read the wrong way round. Adjusted, testing once more.")
            if swaps < 2:
                continue
            print("It swapped twice. Make sure the raised hand is your LEFT one.")
        else:
            print("UNCLEAR: keep both arms in the picture and raise one hand much higher.")
        if choose("Test again?", ("try again", "quit"), "try again") == "quit":
            return False


# ---------- folder ----------

def ask_folder() -> Path | None:
    print("\nWhere is the shared 67 Recordings folder on this laptop?")
    print("Open it in File Explorer, click the address bar, copy, and paste it here.")
    while True:
        answer = input("Folder path (or press Enter to skip): ").strip().strip("\"'")
        if not answer:
            return None
        if Path(answer).is_dir():
            return Path(answer)
        print("  that folder was not found, check the path and that Google Drive is running")


def warn_local_only() -> None:
    line = "!" * 64
    print(f"\n{line}\nWARNING: NO TEAM DRIVE FOLDER IS SET")
    print(f"Runs are saved ONLY on this laptop, in {LOCAL_FOLDER}")
    print("They will NOT reach the team Drive.")
    print(f"Set it with: python tools/record_run.py --folder \"<path>\"\n{line}")


def save_run(payload: dict, video: Path, user_dir: Path, backup_dir: Path, name: str) -> bool:
    """Back up the data locally, copy both files to the destination, and verify them."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{name}.json"
    backup.write_text(json.dumps(payload), encoding="utf-8")
    targets = [(backup, user_dir / f"{name}.json"), (video, user_dir / f"{name}.mp4")]
    problems = []
    for source, target in targets:
        try:
            shutil.copyfile(source, target)
        except OSError as error:
            problems.append(f"{target.name}: {error}")
    for source, target in targets:
        if not target.is_file() or target.stat().st_size != source.stat().st_size:
            problems.append(f"{target.name} is missing or incomplete")
    if not problems:
        print(f"\nSAVED and checked, both files are in {user_dir}")
        print(f"  {name}.mp4\n  {name}.json")
        return True
    kept = backup_dir / f"{name}.mp4"
    shutil.copyfile(video, kept)
    line = "!" * 64
    print(f"\n{line}\nWARNING: THIS RUN DID NOT SAVE CORRECTLY")
    for problem in problems:
        print(f"  {problem}")
    print(f"Your copy is safe in {backup_dir}")
    print(f"Check Google Drive, then copy {name}.mp4 and {name}.json into\n  {user_dir}\n{line}")
    return False


def record_one(config: dict, camera_index: int, model: Path, folder: Path, user: str,
               condition: dict, countdown_s: float) -> bool:
    """Record and save one run. Returns True if it was saved."""
    user_dir = folder / user
    user_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = BACKUP_DIR / user
    number = max(next_number(user_dir, user), next_number(backup_dir, user))
    name = run_name(user, number, condition)
    temp = TEMP_DIR / f"{name}.mp4"
    try:
        mirrored = camera_settings(config, camera_index)["mirrored"]
        camera_fps = record_clip(camera_index, mirrored, temp,
                                 v.DURATION_S, "Count your LEFT hand tops", countdown_s)
        if camera_fps is None:
            print("Cancelled, nothing was saved.")
            return False
        # ask before showing the counter, so it cannot influence the hand count
        label = ask_count()
        print("\nChecking the video, this takes a moment ...")
        frames, fps, examined = v.extract_frames(temp, model, 0.0, False)
        if not frames:
            print("PROBLEM: no person was detected, nothing was saved.")
            return False
        payload = v.build_payload(name, frames, min(fps, camera_fps), label)
        payload["device"] = "webcam"
        detected = len(frames) / examined
        print(f"\n  Your count:          {'not entered' if label is None else label}")
        print(f"  Computer's count:    {payload['app_rep_count']}")
        print(f"  Body visible:        {detected:.0%} of the time")
        if detected < 0.9:
            print("  WARNING: you were often not detected, check framing and lighting")
        if camera_fps < 20:
            print(f"  WARNING: the camera was slow ({camera_fps:.0f} fps), add more light")
        if choose("Save this run?", ("save it", "throw it away"), "save it") != "save it":
            print("Thrown away.")
            return False
        return save_run(payload, temp, user_dir, backup_dir, name)
    except KeyboardInterrupt:
        print("\nStopped, nothing was saved.")
        return False
    finally:
        temp.unlink(missing_ok=True)


def count_saved(folder: Path, user: str) -> int:
    return len(list((folder / user).glob(f"{user}_*.json")))


def build(folder: Path) -> None:
    sources = [v.ROOT / "data" / "payloads", folder]
    total = v.write_export(sources, EXPORT_DIR)
    print(f"Training data rebuilt with {total} runs in {EXPORT_DIR}")


def run(args) -> None:
    config = v.load_config()
    if args.folder:
        if not args.folder.is_dir():
            sys.exit(f"folder not found: {args.folder}")
        config["folder"] = str(args.folder)
        v.save_config(config)
        print(f"recordings will be saved to {args.folder}")
        if not (args.check or args.build or args.pick_camera):
            return
    elif not config.get("folder") and not args.build:
        chosen = ask_folder()
        if chosen:
            config["folder"] = str(chosen)
            v.save_config(config)
    folder = Path(config["folder"]) if config.get("folder") else LOCAL_FOLDER
    if config.get("folder") and not folder.is_dir():
        sys.exit(f"the saved folder is not available: {folder}\n"
                 "start Google Drive, or set another one with --folder")
    if not config.get("folder"):
        warn_local_only()
    if args.build:
        build(folder)
        return

    model = next((p for p in v.MODEL_PATHS if p.is_file()), None)
    if model is None:
        sys.exit(f"pose model not found, download it to {v.MODEL_PATHS[0]} from\n{v.MODEL_URL}")

    camera = args.camera  # an override for this time only
    if camera is None:
        camera = None if args.pick_camera else config.get("camera")
        if camera is not None:
            import cv2

            if not find_cameras(cv2, [camera]):
                print(f"\nCamera {camera} is not available, choose again.")
                camera = None
        if camera is None:
            camera = pick_camera()
            if camera is None:
                sys.exit("no camera chosen")
            config["camera"] = camera
            v.save_config(config)
    print(f"\nUsing camera {camera}   (change it with --pick-camera)")

    if args.check or camera_settings(config, camera) is None:
        if not verify_camera(config, camera, model):
            sys.exit("the left/right test did not pass, nothing was recorded")
        if args.check:
            return

    print("\n=== 67counter recorder ===")
    print("Each run: answer 4 questions, press SPACE, walk to your spot during the countdown,")
    print("do the motion from the long HIGH beep until the long LOW beep (30 seconds).")
    print(f"Saving to: {folder}\n")
    saved = 0
    try:
        user = ask_name(config.get("user", ""))
        config["user"] = user
        while True:
            print(f"\n--- You have {count_saved(folder, user)} saved runs. Next one: ---")
            last = config.get("condition", {})
            condition = {key: choose(key.capitalize(), options, last.get(key, ""))
                         for key, options in CHOICES.items()}
            config["condition"] = condition
            v.save_config(config)
            saved += record_one(config, camera, model, folder, user, condition, args.countdown)
            if choose("What next?", ("record another run", "quit"), "record another run") == "quit":
                break
    except (KeyboardInterrupt, EOFError):
        print()
    if saved:
        build(folder)
        if config.get("folder"):
            print("Keep the laptop on until Google Drive finishes uploading.")
        else:
            warn_local_only()
    else:
        print("No new runs were saved.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", type=Path, help="shared Drive folder, remembered for next time")
    ap.add_argument("--camera", type=int, help="use this camera number this time only")
    ap.add_argument("--pick-camera", action="store_true", help="choose and remember a camera")
    ap.add_argument("--countdown", type=int, default=COUNTDOWN_S, help="seconds before recording")
    ap.add_argument("--check", action="store_true", help="repeat the left/right test")
    ap.add_argument("--build", action="store_true", help="only rebuild data/export")
    try:
        run(ap.parse_args())
    except (KeyboardInterrupt, EOFError):
        sys.exit("\ncancelled")


if __name__ == "__main__":
    main()
