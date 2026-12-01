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
