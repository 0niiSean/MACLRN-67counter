"""Checks the converter logic. Needs only numpy, not MediaPipe or a video."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "training"))

import data  # noqa: E402
import video_to_run as v  # noqa: E402
from make_fake_runs import make_run  # noqa: E402


def test_parse_name():
    user, cond = v.parse_name("Sean_01_bright_1.5m_dark_fast")
    assert user == "sean"
    assert cond == {"lighting": "bright", "distance_m": 1.5, "clothing": "dark", "speed": "fast"}
    for bad in ("sean_01", "sean_01_sunny_2m_dark_fast", "sean_01_dim_far_dark_fast"):
        with pytest.raises(ValueError):
            v.parse_name(bad)


@pytest.mark.parametrize("size", [(720, 1280), (480, 640), (1080, 1440), (900, 1000)])
def test_crop_is_three_by_four(size):
    x, y, w, h = v.crop_box(*size)
    assert abs(w / h - 0.75) < 0.002
    assert x >= 0 and y >= 0 and x + w <= size[0] and y + h <= size[1]


def test_export_is_readable_by_training(tmp_path):
    payloads, export = tmp_path / "payloads", tmp_path / "export"
    payloads.mkdir()
    fake = make_run(np.random.default_rng(4))
    labeled = v.build_payload("sean_01_dim_2m_dark_slow", fake["frames"], 30, None)
    labeled["label_rep_count"] = labeled["app_rep_count"]
    unlabeled = v.build_payload("sean_02_dim_2m_dark_slow", fake["frames"], 30, None)
    (payloads / "a.json").write_text(json.dumps(labeled))
    (payloads / "b.json").write_text(json.dumps(unlabeled))
    assert v.write_export([payloads], export) == 2
    runs, skipped = data.load_runs(export)
    assert [r.run_id for r in runs] == [1] and runs[0].user == "sean"
    assert skipped == [(2, "no hand count")]


def test_payload_accepted_by_server(tmp_path):
    sys.path.insert(0, str(ROOT / "server"))
    main = pytest.importorskip("main")
    from fastapi.testclient import TestClient

    main.DB_PATH = tmp_path / "test.db"
    frames = make_run(np.random.default_rng(5))["frames"]
    with TestClient(main.app) as client:
        resp = client.post("/runs", json=v.build_payload("sean_01_dim_2m_dark_slow", frames, 30, 40))
        assert resp.status_code == 201, resp.text


def test_hands_up():
    left_up = {"lm": [[0.6, 0.4], [0.4, 0.4], [0.65, 0.5], [0.35, 0.5], [0.65, 0.2], [0.35, 0.7]]}
    assert v.hands_up([left_up] * 3) == (3, 0)


def test_counts_file(tmp_path):
    (tmp_path / "counts.csv").write_text("file,hand_count,start_s\na.mp4,50,2.5\nb.mp4,,\n")
    assert v.read_counts(tmp_path) == {"a.mp4": (50, 2.5), "b.mp4": (None, None)}
