# 67counter

A two tier machine learning system that measures how fast you do the "six-seven" motion.
Built for MAC-LRN (Machine Learning), End-of-Term Project, 1T2627.

## Problem

People do the six-seven motion as fast as they can, one hand up while the other goes down, then switching.
67counter lets you stand in front of a phone, do the motion for 30 seconds, and get your speed in reps per minute.
Scores go on a leaderboard so friends can compete.

## Architecture

```
Tier 1 (Mobile, Android)                 Tier 2 (Edge server, laptop)
------------------------                 ----------------------------
Camera -> MediaPipe Pose                 FastAPI  -> SQLite (runs, users)
  -> landmarks (shoulders,   -- JSON ->  Leaderboard endpoint
     elbows, wrists)                     PyTorch training + MLflow tracking
  -> rep counter (+ TFLite model) <-     TFLite export -> /model/latest
  -> speed shown on screen
```

Only landmark coordinates leave the phone. No video is uploaded.

## Repository layout

| Folder | Purpose |
| --- | --- |
| `app/` | Android app (Kotlin, MediaPipe Pose, TFLite) |
| `server/` | FastAPI service and SQLite storage |
| `training/` | PyTorch training, MLflow tracking, TFLite export |
| `tools/` | Shared rule based counter and synthetic run generator |
| `docs/` | Data format and contracts, contributing guide, report notes |
| `data/` | Local datasets (not committed) |
| `models/` | Exported models (not committed) |

## Start here

1. Read `docs/CONTRIBUTING.md` for roles, setup, and the "start here" table for your role.
2. Read `docs/data_format.md`. It holds the three contracts between the app, server, and training code.
3. No real data yet? `tools/make_fake_runs.py` produces synthetic runs in the exact formats.

## Quick start (server)

```bash
cd server
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000/docs for the interactive API.

## Try the app (phone or emulator)

1. Start the server as above. Use `--host 0.0.0.0`. The first start adds any new database columns by itself.
2. Open the project folder in Android Studio. Set Gradle JVM to JDK 21 (Settings, Build Tools, Gradle). Do not upgrade Gradle: a newer one breaks the build with our Android Gradle plugin.
3. Pick where the app finds the server in `app/src/main/java/com/sixseven/counter/net/Config.kt`:

   | Where the app runs | `SERVER_URL` | Extra step |
   | --- | --- | --- |
   | Emulator (default) | `http://10.0.2.2:8000` | none |
   | Real phone on USB | `http://localhost:8000` | `adb reverse tcp:8000 tcp:8000` |
   | Real phone on Wi-Fi | `http://<laptop IP>:8000` | allow port 8000 in the firewall |

   Only change this file for your own testing. Never commit it. Undo with `git restore app/src/main/java/com/sixseven/counter/net/Config.kt`.
4. Run the app. Tap Play, enter a name (or play as a guest), step back so both arms fit in the picture, and tap Start. The server window shows `POST /runs ... 201 Created` when the run is saved.

On the camera screen the **basic counter** (the rule in `tools/rule_counter.py`) is the default. After you tap **Get the smart counter** on the start screen, a **model** is downloaded from the server (`GET /model/latest`, the newest `.tflite` in `models/`). A model is a small program that learned from many recordings of the motion. Tap **Use smart counter** on the camera screen to switch to it. Each upload records which counter was used (`counter` is `rule` or `model`).

To read the timing logs of the model call and of the upload, plug the phone in and run `adb logcat -s 67counter`. If `adb` is not found, it is in `<Android SDK>/platform-tools`.

### Adding hand counts and training

A run is only useful for training once someone counted the reps by hand.

```bash
curl -X PATCH "http://localhost:8000/runs/<id>/label?label_rep_count=<hand count>"
python server/export_runs.py                       # writes data/export_server/
python training/train.py <export folder> --name v3 --tolerance 1
```

Then export to TFLite in Docker and put the file in `models/`. See `training/README.md` for the full steps and `docs/data_format.md` for the formats.

## Team

Angie Olonan, April Denise Besa, Jamil So, Sean Andrei Olores

See `docs/CONTRIBUTING.md` for roles and commit conventions. GitHub Actions runs the server and contract tests on every pull request.
