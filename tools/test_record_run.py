"""Checks the recorder logic with a pretend camera. Needs only numpy."""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import record_run as r  # noqa: E402
import video_to_run as v  # noqa: E402
from make_fake_runs import make_run  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def record_at(camera_fps, seconds=2.0):
    clock, frames, written = Clock(), iter(range(10_000)), []

    def read():
        clock.now += 1 / camera_fps
        return next(frames)

    fps = r.capture(read, written.append, lambda *_: False, seconds, clock)
    return fps, written


def test_video_stays_30_fps_for_slow_and_fast_cameras():
    for camera_fps in (15, 30, 60):
        fps, written = record_at(camera_fps)
        assert len(written) == 60 and abs(fps - camera_fps) < 1
        assert written == sorted(written)  # frames stay in order
    assert len(set(record_at(15)[1])) <= 30  # slow camera: frames repeat


def test_cancel():
    assert r.capture(lambda: 0, lambda f: None, lambda *_: True, 2.0) is None


def test_save_copies_both_files_and_keeps_backup(tmp_path, capsys):
    video = tmp_path / "temp.mp4"
    video.write_bytes(b"video")
    drive, backup = tmp_path / "drive", tmp_path / "backup"
    drive.mkdir()
    assert r.save_run({"frames": [1]}, video, drive, backup, "run")
    assert (drive / "run.mp4").read_bytes() == b"video"
    assert (drive / "run.json").read_text() == (backup / "run.json").read_text()
    assert "SAVED and checked" in capsys.readouterr().out


def test_save_warns_and_keeps_everything_when_drive_fails(tmp_path, capsys):
    video = tmp_path / "temp.mp4"
    video.write_bytes(b"video")
    backup = tmp_path / "backup"
    assert not r.save_run({"frames": [1]}, video, tmp_path / "not there", backup, "run")
    assert (backup / "run.json").is_file() and (backup / "run.mp4").read_bytes() == b"video"
    assert "DID NOT SAVE CORRECTLY" in capsys.readouterr().out


class FakeCv2:
    """Just enough of OpenCV to drive Camera.show with a scripted window."""
    WND_PROP_VISIBLE = FONT_HERSHEY_DUPLEX = 0

    def __init__(self, visible, key=-1):
        self.visible, self.key = iter(visible), key

    def getWindowProperty(self, *_):
        return next(self.visible)

    def flip(self, frame, _):
        return frame.copy()

    def getTextSize(self, *_):
        return (10, 10), 0

    def waitKey(self, _):
        return self.key

    def rectangle(self, *_):
        pass

    putText = imshow = rectangle


def show_once(camera):
    return camera.show(np.zeros((64, 48, 3), np.uint8), "t")


def test_new_window_not_visible_yet_is_not_a_cancel():
    camera = r.Camera.__new__(r.Camera)
    camera.cv2 = FakeCv2([0, 0, 1, 1, 1, 0])
    assert show_once(camera) is None   # first frames: not visible yet
    assert show_once(camera) is None
    assert show_once(camera) is None   # appears
    assert show_once(camera) is None   # checked before and after drawing
    assert show_once(camera) == "cancel"  # closed with X


def test_left_right_setting_is_stored_per_camera(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "CONFIG_PATH", tmp_path / "config.json")
    results = {0: iter(["ok"]), 1: iter(["swapped", "ok"])}
    tried = []

    def fake_test(index, mirrored, model):
        tried.append((index, mirrored))
        return next(results[index])

    monkeypatch.setattr(r, "left_right_test", fake_test)
    config = {}
    assert r.verify_camera(config, 0, None) and r.verify_camera(config, 1, None)
    assert tried == [(0, False), (1, False), (1, True)]
    assert v.load_config()["cameras"] == {"0": {"mirrored": False}, "1": {"mirrored": True}}
    assert r.camera_settings(config, 2) is None


def test_cancelled_check_saves_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(r, "left_right_test", lambda *_: None)
    config = {}
    assert not r.verify_camera(config, 0, None) and config == {}


def test_folder_prompt(monkeypatch, tmp_path, capsys):
    answers = iter(["nowhere/at/all", f'"{tmp_path}"', ""])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert r.ask_folder() == tmp_path   # bad path asked again, quotes removed
    assert r.ask_folder() is None
    r.warn_local_only()
    assert "will NOT reach the team Drive" in capsys.readouterr().out


def test_numbered_menu(monkeypatch):
    answers = iter(["x", "9", "2", ""])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    options = ("bright", "dim")
    assert r.choose("Lighting", options) == "dim"           # bad input is asked again
    assert r.choose("Lighting", options, "dim") == "dim"   # Enter repeats the default


def test_names_and_numbers(tmp_path):
    condition = {"lighting": "dim", "distance": "1.5m", "clothing": "loose", "speed": "fast"}
    name = r.run_name("sean", 3, condition)
    assert name == "sean_03_dim_1.5m_loose_fast"
    assert v.parse_name(name)[1]["distance_m"] == 1.5
    assert r.next_number(tmp_path, "sean") == 1
    (tmp_path / f"{name}.mp4").touch()
    (tmp_path / "desktop.ini").touch()
    assert r.next_number(tmp_path, "sean") == 4


def test_export_collects_every_member_folder_and_skips_other_files(tmp_path):
    drive, out = tmp_path / "[MACLRN] 67 Recordings", tmp_path / "export"
    frames = make_run(np.random.default_rng(2))["frames"]
    for user in ("angie", "sean"):
        (drive / user).mkdir(parents=True)
        name = f"{user}_01_dim_2m_dark_slow"
        (drive / user / f"{name}.json").write_text(json.dumps(v.build_payload(name, frames, 30, 5)))
    (drive / "notes.json").write_text("{}")
    (drive / "broken.json").write_text("not json")
    assert v.write_export([drive, tmp_path / "missing"], out) == 2
    assert len((out / "labels.csv").read_text().strip().splitlines()) == 3


def test_config_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(v, "CONFIG_PATH", tmp_path / "data" / "config.json")
    assert v.load_config() == {}
    v.save_config({"folder": "x"})
    assert v.load_config() == {"folder": "x"}
