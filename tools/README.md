# Shared tools

Small scripts every role uses. They need only `numpy` (the tests also need the server requirements).

| File | What it does | Who uses it |
| --- | --- | --- |
| `rule_counter.py` | Reference rule based rep counter, the definition the Kotlin port must match | A (port and tune), D (rep timestamps for labels) |
| `make_fake_runs.py` | Synthetic runs in the exact upload and export formats | B and C (fill the server), D (build the loader) |
| `record_run.py` | Records runs with the laptop webcam into the shared Drive folder | Everyone (data collection) |
| `video_to_run.py` | Turns recorded videos into runs and the training export | Everyone (data collection), D |
| `test_tools.py` | Checks that the tools still match the contract and the server accepts fake runs | CI |

Run these from the repo root.

```bash
python tools/make_fake_runs.py --n 5  --out data/fake/payloads              # payload JSON files
python tools/make_fake_runs.py --n 20 --post http://localhost:8000          # upload to the server
python tools/make_fake_runs.py --n 60 --export data/fake/export             # training export format
python tools/rule_counter.py data/fake/payloads/run_00001.json              # count one run
python -m pytest tools                                                      # run the checks
```

Fake runs are for plumbing and smoke tests only. Keep them under `data/fake/` and out of the real dataset and the report numbers.

## Recording with the webcam (recommended)

**Set up once**

1. Install Google Drive for desktop and sign in.
2. On the Drive website, add the shared 67 Recordings folder with **Add shortcut to Drive**, into My Drive. You need Editor access. Copy its path from File Explorer.
3. From the repo root (Python 3.11 to 3.13):

```bash
python -m venv tools/.venv                      # Windows with several versions: py -3.13 -m venv tools/.venv
tools/.venv/Scripts/activate                    # macOS/Linux: source tools/.venv/bin/activate
pip install -r tools/requirements-video.txt
```

4. Put the pose model in `data/pose_landmarker_lite.task` (the script prints the download link if it is missing).
5. Run `python tools/record_run.py`. The first time it asks for the folder path, shows your cameras so you can press the number of the one you want, and runs a left/right test where you raise only your left hand.

These answers are saved on your laptop only. Change them with `--folder "<path>"`, `--pick-camera`, or `--check`. `--camera 1` uses another camera one time. Camera numbers can change when you plug or unplug a webcam, so pick again if the wrong one shows. If you skip the folder, runs stay on your laptop and the script warns you.

**Record**

```bash
python tools/record_run.py
```

1. Type your name, then pick each condition by number (Enter repeats the last choice).
2. A camera window opens. Click it and press **SPACE**.
3. Walk to your spot during the 10 second countdown (a beep each second). `--countdown 15` gives more time.
4. Do the motion from the **long high beep** until the **long low beep** (30 seconds). Three short beeps warn you before the end. Count your left hand tops, and keep shoulders, elbows, and wrists inside the picture.
5. Type your count, then save or throw away the run. Q cancels while the window is open.

Turn the laptop volume up so you can hear the beeps. The first screen shows the camera speed; add light if it says TOO SLOW.

Every saved run also keeps a copy of its `.json` in `data/backup/`, and the script warns you if a file did not reach the folder. To remove a bad run, delete both its `.mp4` and `.json`.

Files go to `<folder>/<your name>/`. Wait for Drive to finish syncing before closing the laptop.

**Second count:** a teammate watches the `.mp4` and counts. If you disagree, replay it, then correct `label_rep_count` in the matching `.json`.

**Build the training data** (gets every member's synced runs): `python tools/record_run.py --build`

Without a Drive folder, runs are saved in `data/videos/`.

## Recording with videos

Use this to collect data while the app cannot upload yet.

**Record**

- Phone upright (portrait), on a stand, 720p at 30 fps.
- Shoulders, elbows, and both wrists stay inside the middle of the frame. The converter crops to 3:4, so the top and bottom of a tall video are cut off.
- Start the video, wait a moment, begin the motion, and keep going for at least 30 seconds.
- Name each file `user_number_lighting_distance_clothing_speed`, for example `sean_01_bright_2m_dark_fast.mp4`. Lighting: bright, dim. Distance: 1.5m, 2m, 3m. Clothing: dark, light, loose. Speed: slow, normal, fast.
- Put the videos in `data/videos/` (never committed) and upload them to the 67 Recordings Drive folder.

**Count** by hand: each time the left hand reaches the top, within 30 seconds of your start time. Write `data/videos/counts.csv`, where `start_s` is the second in the video when the motion begins:

```csv
file,hand_count,start_s
sean_01_bright_2m_dark_fast.mp4,52,2.5
```

**Convert** (Python 3.11 to 3.13, from the repo root):

```bash
python -m venv tools/.venv                      # Windows with several versions: py -3.13 -m venv tools/.venv
tools/.venv/Scripts/activate                    # macOS/Linux: source tools/.venv/bin/activate
pip install -r tools/requirements-video.txt
python tools/video_to_run.py data/videos
```

The pose model file goes in `data/pose_landmarker_lite.task` (the script prints the download link if it is missing). Output goes to `data/payloads/` and `data/export/`. Add `--post http://localhost:8000` to also fill the server leaderboard (posting again adds duplicates).

**Check once before recording everything:** film a short clip raising only your left hand, then run `python tools/video_to_run.py data/videos/test.mp4 --check`. Raw front camera videos are mirrored on some phones. If it prints SWAPPED, add `--mirrored` to every conversion from that phone and camera.
