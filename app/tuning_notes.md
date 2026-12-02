# Pose counting tuning notes

Owner: Angie Olonan (Member A). These are the numbers for the report section on on-device counting.

## What is implemented

The phone draws MediaPipe Pose landmarks for the shoulders, elbows, and wrists. The live count uses the rule counter below. When `67counter.tflite` is available, Pose Preview can switch to the model. The rule count still runs if the model is missing, which is the path the demo uses until Member D delivers a model.

## Test log

### Dec 2, 2026 (Angie)

- Tested on the Pixel 4a emulator with the Mac webcam.
- Dots and lines sit on the arms and move the way I move.
- The rep count is correct.
- `testDebugUnitTest` finished with BUILD SUCCESSFUL.
- Not yet tested on a physical phone.


## Rule counter thresholds

These match `tools/rule_counter.py`. They were retuned on Dec 3 on 11 hand-counted webcam recordings (see below). Change them here, in `RuleCounter.kt`, and in `tools/rule_counter.py` in the same pull request.

| Parameter | Value | Meaning |
| --- | --- | --- |
| threshold | 0.15 | How far the wrists must separate, in shoulder widths, before a side counts as "up" |
| smooth | 2 frames | Moving average on the wrist signal |
| min_gap_ms | 150 | Shortest time allowed between two counted reps |

Signal: `(right wrist y - left wrist y) / shoulder width`. Image y grows downward. A rep is counted each time the left hand reaches the top, including the first. The right hand must go up before the next one can count. This matches the rep definition in `docs/data_format.md`.

## Dec 3 retune: before and after

Both settings were replayed offline with `tools/rule_counter.py` on the same 11 webcam recordings (10 from Angie, 1 from Sean), scored against the hand counts. `min_gap_ms` stayed at 150.

| Measure | Before (0.3, smooth 3) | After (0.15, smooth 2) |
| --- | --- | --- |
| Mean absolute gap, all 11 runs | 2.55 | 0.09 |
| Runs within 1 rep | 8 of 11 | 11 of 11 |
| Mean gap, slow (5 runs) | 0.40 | 0.00 |
| Mean gap, normal (3 runs) | 0.00 | 0.00 |
| Mean gap, fast (3 runs) | 8.67 | 0.33 |

Every threshold from 0.1 to 0.2 with `smooth` 1 or 2 kept all 11 runs within 1 rep, so 0.15 and 2 sit inside a wide good area.

Limits: the settings were chosen and scored on the same recordings, from only two people. No recording has someone standing still or holding a pose, so false counts at the lower threshold are untested. The retuned values have not been tried on a phone.

## How the 10-run check works

1. Run the Pose Preview app. Both shoulders, elbows, and wrists stay inside the camera the whole time.
2. A teammate hand-counts. The person doing the motion does not watch the on-screen count.
3. Press Start 30s, wait out the 3 second countdown, do the motion, and stop when the app says Done.
4. Write the app count and the hand count in the table. Accuracy for the report is the average absolute gap, and the share of runs within one rep.

| Run | Conditions | Hand count | App count | Absolute gap |
| --- | --- | --- | --- | --- |
| 1 |  |  |  |  |
| 2 |  |  |  |  |
| 3 |  |  |  |  |
| 4 |  |  |  |  |
| 5 |  |  |  |  |
| 6 |  |  |  |  |
| 7 |  |  |  |  |
| 8 |  |  |  |  |
| 9 |  |  |  |  |
| 10 |  |  |  |  |

If the app is consistently high or low, change `threshold` first (higher means fewer reps), then `min_gap_ms`. Keep `smooth` at 2 unless the count flickers on a held pose.

## Model

Input `[1, 60, 12]`, output `[1, 60]`, decode index 54, probability 0.5, 150 ms gap. Preprocessing is the shoulder-midpoint normalization in `docs/data_format.md`. No phone accuracy yet, because the `.tflite` file is not in the repo. Fill this in after the Nov 29 model check.

|  | Rule count | Model count |
| --- | --- | --- |
| Mean absolute gap vs hand count |  |  |
| Share of runs within 1 rep |  |  |
