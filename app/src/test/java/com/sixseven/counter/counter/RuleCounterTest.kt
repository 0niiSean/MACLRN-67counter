package com.sixseven.counter.counter

import com.sixseven.counter.pose.LandmarkFrame
import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Same frame sequences scored by tools/rule_counter.py. The phone port has to
 * finish reps on the same timestamps.
 */
class RuleCounterTest {

    @Test
    fun levelWristsDoNotCount() {
        val frames = (0 until 30).map { frame(it * 33L, 0.55f, 0.55f) }
        val counter = count(frames)
        assertEquals(0, counter.count)
        assertEquals(emptyList<Long>(), counter.repEndMs)
    }

    @Test
    fun leftHandUpBeforeAnyRightHandUpCountsOnce() {
        val frames = (0 until 10).map { frame(it * 33L, 0.20f, 0.70f) }
        val counter = count(frames)
        assertEquals(1, counter.count)
        assertEquals(listOf(0L), counter.repEndMs)
    }

    @Test
    fun oneFullCycleCountsWhenTheLeftHandReachesTheTop() {
        val rightUp = (0 until 6).map { frame(it * 33L, 0.70f, 0.20f) }
        val leftUp = (0 until 6).map { frame(200L + it * 33L, 0.20f, 0.70f) }
        val counter = count(rightUp + leftUp)
        assertEquals(1, counter.count)
        assertEquals(listOf(233L), counter.repEndMs)
    }

    @Test
    fun twoCyclesSeparatedByAPauseCountTwice() {
        val frames = mutableListOf<LandmarkFrame>()
        var t = 0L
        repeat(2) {
            repeat(6) {
                frames += frame(t, 0.70f, 0.20f)
                t += 33
            }
            repeat(6) {
                frames += frame(t, 0.20f, 0.70f)
                t += 33
            }
            t += 400
        }
        val counter = count(frames)
        assertEquals(2, counter.count)
        assertEquals(listOf(231L, 1027L), counter.repEndMs)
    }

    @Test
    fun aSecondPeakInsideTheMinimumGapDoesNotCount() {
        val frames = mutableListOf<LandmarkFrame>()
        repeat(6) { frames += frame(it * 33L, 0.70f, 0.20f) }
        val base = 6 * 33L
        frames += frame(base, 0.20f, 0.70f)
        frames += frame(base + 33L, 0.20f, 0.70f)
        var t = base + 33L
        for (pair in listOf(0.70f to 0.20f, 0.70f to 0.20f, 0.70f to 0.20f, 0.20f to 0.70f, 0.20f to 0.70f)) {
            t += 20
            frames += frame(t, pair.first, pair.second)
        }
        repeat(15) {
            t += 20
            frames += frame(t, 0.55f, 0.55f)
        }
        val counter = count(frames)
        assertEquals(1, counter.count)
        assertEquals(listOf(231L), counter.repEndMs)
    }

    @Test
    fun resetClearsTheCount() {
        val rightUp = (0 until 6).map { frame(it * 33L, 0.70f, 0.20f) }
        val leftUp = (0 until 6).map { frame(200L + it * 33L, 0.20f, 0.70f) }
        val counter = count(rightUp + leftUp)
        assertEquals(1, counter.count)
        counter.reset()
        assertEquals(0, counter.count)
        assertEquals(emptyList<Long>(), counter.repEndMs)
        assertEquals(1, count(rightUp + leftUp, counter).count)
    }

    /** tools/test_tools.py checks the Python counter against the same two files. */
    @Test
    fun matchesThePythonCounterOnTheSharedParityFrames() {
        val cases = resourceRows("rule_counter_parity_frames.csv")
            .groupBy({ it[0] }) { row ->
                LandmarkFrame(row[1].toLong(), FloatArray(12) { row[it + 2].toFloat() })
            }
        val expected = resourceRows("rule_counter_parity_expected.csv").associate { row ->
            row[0] to row[1].split(' ').filter { it.isNotEmpty() }.map { it.toLong() }
        }
        assertEquals(expected.keys, cases.keys)
        for ((name, frames) in cases) {
            assertEquals(name, expected[name], count(frames).repEndMs)
        }
    }

    @Test
    fun modelNormalizationCentersOnTheShouldersAndScalesByShoulderWidth() {
        val lm = floatArrayOf(
            0f, 0f,
            2f, 0f,
            1f, 2f,
            3f, 4f,
            -1f, 1f,
            5f, -2f,
        )
        val normalized = LandmarkFrame(0L, lm).normalizedForModel()
        val expected = floatArrayOf(
            -0.5f, 0f,
            0.5f, 0f,
            0f, 1f,
            1f, 2f,
            -1f, 0.5f,
            2f, -1f,
        )
        assertEquals(expected.size, normalized.size)
        for (i in expected.indices) {
            assertEquals(expected[i], normalized[i], 1e-6f)
        }
    }

    private fun resourceRows(name: String): List<List<String>> {
        val stream = requireNotNull(javaClass.classLoader?.getResourceAsStream(name)) { "missing $name" }
        return stream.bufferedReader().use { it.readLines() }
            .drop(1)
            .filter { it.isNotBlank() }
            .map { it.split(',') }
    }

    private fun count(frames: List<LandmarkFrame>, counter: RuleCounter = RuleCounter()): RuleCounter {
        for (frame in frames) counter.onFrame(frame)
        return counter
    }

    private fun frame(tMs: Long, leftWristY: Float, rightWristY: Float): LandmarkFrame {
        return LandmarkFrame(
            tMs,
            floatArrayOf(
                0.40f, 0.30f,
                0.60f, 0.30f,
                0.38f, 0.45f,
                0.62f, 0.45f,
                0.36f, leftWristY,
                0.64f, rightWristY,
            ),
        )
    }
}
