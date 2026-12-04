package com.sixseven.counter.counter

import com.sixseven.counter.pose.LandmarkFrame
import kotlin.math.abs

/**
 * Kotlin port of tools/rule_counter.py. Keep the two in the same pull request
 * if the logic or these defaults change.
 *
 * Signal, per frame:
 *   s = (y_right_wrist - y_left_wrist) / shoulder_width
 * Image y grows downward, so a positive s means the left wrist is higher on screen.
 *
 * Counting:
 *   1. Smooth s with a moving average of [smooth] frames.
 *   2. The counter starts armed, so the first left hand top counts.
 *   3. Count when s rises above +threshold (left hand clearly up) while armed,
 *      if at least [minGapMs] has passed since the last rep.
 *   4. Arm again when s drops below -threshold (right hand clearly up).
 *
 * The count is the number of times the left hand reaches the top, which is the
 * rep definition in docs/data_format.md.
 */
class RuleCounter(
    val threshold: Double = DEFAULT_THRESHOLD,
    val smooth: Int = DEFAULT_SMOOTH,
    val minGapMs: Long = DEFAULT_MIN_GAP_MS,
) : RepCounter {

    init {
        require(smooth >= 1) { "smooth must be at least 1" }
        require(threshold > 0.0) { "threshold must be positive" }
        require(minGapMs >= 0L) { "minGapMs must be >= 0" }
    }

    override var count: Int = 0
        private set

    /** Capture timestamps of completed reps. Useful when comparing a run with a hand count. */
    val repEndMs: List<Long> get() = _repEndMs

    private val _repEndMs = mutableListOf<Long>()
    private val window = ArrayDeque<Double>()
    private var armed = true
    private var lastRepMs = NO_REP_YET

    override fun onFrame(frame: LandmarkFrame): Boolean = update(frame.tMs, frame.lm)

    fun update(tMs: Long, lm: FloatArray): Boolean {
        window.addLast(wristSignal(lm))
        if (window.size > smooth) window.removeFirst()
        val smoothed = window.sum() / window.size

        if (smoothed < -threshold) {
            armed = true
        } else if (smoothed > threshold && armed && tMs - lastRepMs >= minGapMs) {
            armed = false
            lastRepMs = tMs
            count += 1
            _repEndMs.add(tMs)
            return true
        }
        return false
    }

    override fun reset() {
        count = 0
        _repEndMs.clear()
        window.clear()
        armed = true
        lastRepMs = NO_REP_YET
    }

    companion object {
        const val DEFAULT_THRESHOLD = 0.15
        const val DEFAULT_SMOOTH = 2
        const val DEFAULT_MIN_GAP_MS = 150L
        private const val NO_REP_YET = -1_000_000_000L

        fun wristSignal(lm: FloatArray): Double {
            val shoulderWidth = abs(lm[2] - lm[0]).toDouble().coerceAtLeast(1e-3)
            val rightWristY = lm[11].toDouble()
            val leftWristY = lm[9].toDouble()
            return (rightWristY - leftWristY) / shoulderWidth
        }
    }
}
