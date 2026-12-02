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

These match `tools/rule_counter.py`. They have not been tuned on hand-counted runs yet. After the 10-run check below, write the chosen values here and in `tools/rule_counter.py` in the same pull request.

| Parameter | Value | Meaning |
| --- | --- | --- |
| threshold | 0.3 | How far the wrists must separate, in shoulder widths, before a side counts as "up" |
| smooth | 3 frames | Moving average on the wrist signal |
| min_gap_ms | 150 | Shortest time allowed between two counted reps |

Signal: `(right wrist y - left wrist y) / shoulder width`. Image y grows downward. A rep is counted each time the left hand reaches the top, including the first. The right hand must go up before the next one can count. This matches the rep definition in `docs/data_format.md`.

## How the 10-run check works

1. Run the Pose Preview app. Both shoulders, elbows, and wrists stay inside the camera the whole time.
2. A teammate hand-counts. The person doing the motion does not watch the on-screen count.
3. Press Start 30s, wait out the 3 second countdown, do the motion, and stop when the app says Done.
4. Write the app count and the hand count in the table. Accuracy for the report is the average absolute gap, and the share of runs within one rep.

| Run | Conditions | Hand count | App count | Absolute gap |
| --- | --- | --- | --- | --- |
| 1 | bright, 1.5m, dark, slow | 15  | 15 | 0 |
| 2 | dim, 1.5 m, dark, slow | 15  | 15  | 0 |
| 3 | bright, 2m, dark, slow |16  |16  | 0 |
| 4 | bright, 1.5m, light, normal |28  | 28 | 0 |
| 5 | bright, 1.5m, light, fast | 54  | 46 |8  |
| 6 | dim, 2m, light, normal | 41 | 41 | 0 |
| 7 | dim, 2m, light, fast | 52 |48  | 4 |
| 8 | dim, 3m, light, slow |24  |23  |1  |
| 9 | dim, 3m, light, normal | 33 | 33 | 0 |
| 10 | dim, 3m, light, fast | 57 |43  |14  |

Mean absolute gap: 2.7 reps. Share of runs within 1 rep: 7 out of 10 (70%). Slow and normal runs differ by 1 rep at most. The three fast runs differ by 8, 4, and 14.


If the app is consistently high or low, change `threshold` first (higher means fewer reps), then `min_gap_ms`. Keep `smooth` at 3 unless the count flickers on a held pose.

## Model

Input `[1, 60, 12]`, output `[1, 60]`, decode index 54, probability 0.5, 150 ms gap. Preprocessing is the shoulder-midpoint normalization in `docs/data_format.md`. No phone accuracy yet, because the `.tflite` file is not in the repo. Fill this in after the Nov 29 model check.

|  | Rule count | Model count |
| --- | --- | --- |
| Mean absolute gap vs hand count |  |  |
| Share of runs within 1 rep |  |  |
