package com.sixseven.counter.counter

import com.sixseven.counter.pose.LandmarkFrame
import org.tensorflow.lite.Interpreter
import android.util.Log
import android.os.SystemClock
import java.io.File
import java.io.FileInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel

/**
 * On-device rep counter for the TFLite model Member D exports.
 *
 * Input is float32 [1, 60, 12]: the last 60 normalized frames, oldest first.
 * Output is float32 [1, 60]: the probability that a rep ends on each frame of that window.
 *
 * Decoding follows docs/data_format.md: once the window is full, read output index 54
 * (about 0.2 s behind the newest frame at 30 fps). A rep is counted when that
 * probability crosses 0.5 upward, then further reps are ignored for 150 ms.
 *
 * The rule counter stays the fallback. If this file fails to load or the tensor
 * shape does not match the contract, the caller should keep using [RuleCounter].
 */
class ModelCounter(modelFile: File) : RepCounter, AutoCloseable {

    private val interpreter: Interpreter
    private val inputBuffer: ByteBuffer
    private val outputBuffer: ByteBuffer
    private val outputLength: Int
    private val window = ArrayDeque<FloatArray>()
    private var seenFullWindow = false
    private var previousScore = 0f
    private var lastRepMs = NO_REP_YET

    override var count: Int = 0
        private set

    val repEndMs: List<Long> get() = _repEndMs
    private val _repEndMs = mutableListOf<Long>()

    init {
        require(modelFile.isFile) { "Model file does not exist: ${modelFile.absolutePath}" }
        interpreter = Interpreter(mapFile(modelFile), Interpreter.Options().setNumThreads(2))
        val input = interpreter.getInputTensor(0)
        val output = interpreter.getOutputTensor(0)
        require(input.numElements() == WINDOW * LandmarkFrame.VALUE_COUNT) {
            "Expected model input of $WINDOW x ${LandmarkFrame.VALUE_COUNT}, got ${input.shape().contentToString()}"
        }
        require(output.numElements() >= WINDOW) {
            "Expected model output of at least $WINDOW scores, got ${output.shape().contentToString()}"
        }
        outputLength = output.numElements()
        inputBuffer = directFloats(input.numElements())
        outputBuffer = directFloats(outputLength)
    }

    override fun onFrame(frame: LandmarkFrame): Boolean {
        window.addLast(frame.normalizedForModel())
        while (window.size > WINDOW) window.removeFirst()
        if (window.size < WINDOW) return false

        inputBuffer.rewind()
        for (row in window) {
            for (value in row) inputBuffer.putFloat(value)
        }
        inputBuffer.rewind()
        outputBuffer.rewind()
        val startNs = SystemClock.elapsedRealtimeNanos()
        interpreter.run(inputBuffer, outputBuffer)
        recordTiming(SystemClock.elapsedRealtimeNanos() - startNs)
        outputBuffer.rewind()

        var score = 0f
        for (i in 0 until outputLength) {
            val value = outputBuffer.float
            if (i == DECODE_INDEX) score = value
        }

        // The first full window sets the baseline so a high score at startup is not a crossing.
        if (!seenFullWindow) {
            seenFullWindow = true
            previousScore = score
            return false
        }

        val crossed = previousScore < PROBABILITY && score >= PROBABILITY
        previousScore = score
        if (crossed && frame.tMs - lastRepMs >= MIN_GAP_MS) {
            lastRepMs = frame.tMs
            count += 1
            _repEndMs.add(frame.tMs)
            return true
        }
        return false
    }

    // Timing of interpreter.run, for the report. Read it in Logcat with the tag "67counter".
    private var timedCalls = 0
    private var timedTotalNs = 0L
    private var timedMaxNs = 0L

    private fun recordTiming(ns: Long) {
        timedCalls += 1
        timedTotalNs += ns
        if (ns > timedMaxNs) timedMaxNs = ns
        if (timedCalls % TIMING_LOG_EVERY == 0) logTiming()
    }

    /** Logs the average and slowest model call since the last reset. */
    fun logTiming() {
        if (timedCalls == 0) return
        val avgMs = timedTotalNs / timedCalls / 1_000_000.0
        val maxMs = timedMaxNs / 1_000_000.0
        Log.i("67counter", "Model timing: %d calls, avg %.2f ms, max %.2f ms".format(timedCalls, avgMs, maxMs))
    }

    override fun reset() {
        logTiming()
        timedCalls = 0
        timedTotalNs = 0L
        timedMaxNs = 0L
        count = 0
        _repEndMs.clear()
        window.clear()
        seenFullWindow = false
        previousScore = 0f
        lastRepMs = NO_REP_YET
    }

    override fun close() {
        interpreter.close()
    }

    companion object {
        const val WINDOW = 60
        const val DECODE_INDEX = 54
        const val PROBABILITY = 0.5f
        const val MIN_GAP_MS = 150L
        private const val TIMING_LOG_EVERY = 100
        private const val NO_REP_YET = -1_000_000_000L

        private fun mapFile(file: File): ByteBuffer {
            FileInputStream(file).use { input ->
                val channel = input.channel
                return channel.map(FileChannel.MapMode.READ_ONLY, 0, channel.size())
            }
        }

        private fun directFloats(count: Int): ByteBuffer {
            return ByteBuffer.allocateDirect(count * Float.SIZE_BYTES)
                .order(ByteOrder.nativeOrder())
        }
    }
}
