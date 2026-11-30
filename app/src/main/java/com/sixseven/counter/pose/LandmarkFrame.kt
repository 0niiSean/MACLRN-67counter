package com.sixseven.counter.pose

/**
 * One camera frame of the six pose points shared with the server and the model.
 *
 * [lm] holds 12 floats, x then y, in the order fixed by docs/data_format.md:
 * left shoulder, right shoulder, left elbow, right elbow, left wrist, right wrist.
 * Coordinates are MediaPipe normalized values, 0 to 1 of the image sent to the landmarker.
 */
class LandmarkFrame(
    val tMs: Long,
    val lm: FloatArray,
) {
    init {
        require(lm.size == VALUE_COUNT) { "lm must hold $VALUE_COUNT floats, got ${lm.size}" }
    }

    fun x(landmark: Int): Float = lm[landmark * 2]

    fun y(landmark: Int): Float = lm[landmark * 2 + 1]

    /**
     * Model input for this frame. Subtract the shoulder midpoint and divide by shoulder width,
     * then flatten to 12 floats. Same formula as docs/data_format.md.
     */
    fun normalizedForModel(): FloatArray {
        val midX = (x(LEFT_SHOULDER) + x(RIGHT_SHOULDER)) / 2f
        val midY = (y(LEFT_SHOULDER) + y(RIGHT_SHOULDER)) / 2f
        val shoulderWidth = kotlin.math.abs(x(RIGHT_SHOULDER) - x(LEFT_SHOULDER)).coerceAtLeast(1e-3f)
        val out = FloatArray(VALUE_COUNT)
        for (i in 0 until LANDMARK_COUNT) {
            out[i * 2] = (x(i) - midX) / shoulderWidth
            out[i * 2 + 1] = (y(i) - midY) / shoulderWidth
        }
        return out
    }

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is LandmarkFrame) return false
        return tMs == other.tMs && lm.contentEquals(other.lm)
    }

    override fun hashCode(): Int = 31 * tMs.hashCode() + lm.contentHashCode()

    override fun toString(): String = "LandmarkFrame(tMs=$tMs, lm=${lm.toList()})"

    companion object {
        const val LANDMARK_COUNT = 6
        const val VALUE_COUNT = 12

        const val LEFT_SHOULDER = 0
        const val RIGHT_SHOULDER = 1
        const val LEFT_ELBOW = 2
        const val RIGHT_ELBOW = 3
        const val LEFT_WRIST = 4
        const val RIGHT_WRIST = 5

        /** MediaPipe Pose landmark ids for [LEFT_SHOULDER] through [RIGHT_WRIST]. */
        val MEDIAPIPE_IDS = intArrayOf(11, 12, 13, 14, 15, 16)

        /** Shoulder line, then each arm. Indexes are into the six-landmark order, not MediaPipe ids. */
        val BONES = arrayOf(
            LEFT_SHOULDER to RIGHT_SHOULDER,
            LEFT_SHOULDER to LEFT_ELBOW,
            LEFT_ELBOW to LEFT_WRIST,
            RIGHT_SHOULDER to RIGHT_ELBOW,
            RIGHT_ELBOW to RIGHT_WRIST,
        )
    }
}
