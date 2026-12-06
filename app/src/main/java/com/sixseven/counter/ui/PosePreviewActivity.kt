package com.sixseven.counter.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.View
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.sixseven.counter.R
import com.sixseven.counter.counter.ModelCounter
import com.sixseven.counter.counter.RepCounter
import com.sixseven.counter.counter.RuleCounter
import com.sixseven.counter.pose.LandmarkFrame
import com.sixseven.counter.pose.PoseTracker
import java.io.File
import java.net.HttpURLConnection
import android.content.Intent
import com.sixseven.counter.net.ApiClient
import com.sixseven.counter.net.RunPayload
import androidx.appcompat.app.AlertDialog

/**
 * Standalone host so pose tracking and the live count can be checked before
 * Member B's record screen exists. B's RecordScreen should take the launcher
 * intent and use [PoseTracker], [PoseOverlayView], and a [RepCounter] the same way.
 *
 * The rule counter runs unless app storage contains 67counter.tflite, or the
 * activity was started with extra "model_path". The rule count remains available
 * when the model is missing or fails.
 */
class PosePreviewActivity : AppCompatActivity() {

    private enum class Phase { IDLE, COUNTDOWN, RECORDING, DONE }

    private val ui = Handler(Looper.getMainLooper())
    private val ruleCounter = RuleCounter()
    private var modelCounter: ModelCounter? = null
    private var useModel = false
    private var phase = Phase.IDLE
    private var countdown = 3
    private var recordingStartUptimeMs = 0L
    private var lastFrame: LandmarkFrame? = null
    private val recordedFrames = mutableListOf<LandmarkFrame>()
    private var lastImageWidth = 0
    private var lastImageHeight = 0
    private var previewMirrored = false
    private var resultDialog: AlertDialog? = null

    private lateinit var tracker: PoseTracker
    private lateinit var overlay: PoseOverlayView
    private lateinit var statusText: TextView
    private lateinit var startButton: Button
    private lateinit var countdownText: TextView
    private lateinit var modelButton: Button

    private val requestCamera = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) tracker.bind(this, findViewById(R.id.previewView))
        else statusText.text = "Camera permission is required to track the pose."
    }

    private val countdownTick = object : Runnable {
        override fun run() {
            if (phase != Phase.COUNTDOWN) return
            countdown -= 1
            if (countdown <= 0) beginRecording()
            else {
                statusText.text = "Get ready"
                countdownText.text = countdown.toString()
                ui.postDelayed(this, 1000L)
            }
        }
    }

    private val recordingTick = object : Runnable {
        override fun run() {
            if (phase != Phase.RECORDING) return
            val elapsedMs = SystemClock.uptimeMillis() - recordingStartUptimeMs
            val remainingMs = (RECORD_MS - elapsedMs).coerceAtLeast(0L)
            if (remainingMs <= 0L) {
                finishRecording(finalCount())
            } else {
                val secondsLeft = (remainingMs + 999L) / 1000L
                val count = activeCounter().count
                statusText.text = "${secondsLeft}s left"
                ui.postDelayed(this, 100L)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_pose_preview)

        overlay = findViewById(R.id.poseOverlay)
        statusText = findViewById(R.id.statusText)
        countdownText = findViewById(R.id.countdownText)
        startButton = findViewById(R.id.startButton)
        modelButton = findViewById(R.id.modelButton)
        val bottomPanel = findViewById<View>(R.id.bottomPanel)
        val panelPaddingBottom = bottomPanel.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(android.R.id.content)) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            bottomPanel.setPadding(
                bottomPanel.paddingLeft, bottomPanel.paddingTop,
                bottomPanel.paddingRight, panelPaddingBottom + bars.bottom,
            )
            overlay.topInsetPx = bars.top
            insets
        }
        val previewView = findViewById<PreviewView>(R.id.previewView)
        previewView.scaleType = PreviewView.ScaleType.FILL_CENTER
        previewView.implementationMode = PreviewView.ImplementationMode.COMPATIBLE

        tracker = PoseTracker(this, object : PoseTracker.PoseListener {
            override fun onSample(sample: com.sixseven.counter.pose.PoseSample) {
                onPose(sample)
            }

            override fun onError(message: String) {
                statusText.text = message
            }
        })

        startButton.setOnClickListener { startRun() }
        findViewById<Button>(R.id.resetButton).setOnClickListener { resetRun() }
        modelButton.setOnClickListener { toggleModel() }
        refreshModelButton()

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            tracker.bind(this, previewView)
        } else {
            requestCamera.launch(Manifest.permission.CAMERA)
        }
    }

    private fun startRun() {
        if (phase == Phase.COUNTDOWN || phase == Phase.RECORDING) return
        ui.removeCallbacks(recordingTick)
        ruleCounter.reset()
        modelCounter?.reset()
        phase = Phase.COUNTDOWN
        countdown = 3
        statusText.text = "Get ready"
        countdownText.text = countdown.toString()
        countdownText.visibility = View.VISIBLE
        render(repCompleted = false)
        ui.removeCallbacks(countdownTick)
        ui.postDelayed(countdownTick, 1000L)
    }

    private fun beginRecording() {
        phase = Phase.RECORDING
        recordedFrames.clear()
        ruleCounter.reset()
        modelCounter?.reset()
        val now = SystemClock.uptimeMillis()
        recordingStartUptimeMs = now
        tracker.recordingOriginUptimeMs = now
        countdownText.visibility = View.GONE
        statusText.text = "30s left"
        render(repCompleted = false)
        ui.removeCallbacks(recordingTick)
        ui.post(recordingTick)
    }

    /** The count at the end of a run, after the model has read its last frames. */
    private fun finalCount(): Int {
        (activeCounter() as? ModelCounter)?.flushEnd()
        return activeCounter().count
    }

    private fun finishRecording(count: Int) {
        if (phase != Phase.RECORDING) return
        ui.removeCallbacks(recordingTick)
        phase = Phase.DONE

        android.util.Log.i("67counter", "Captured ${recordedFrames.size} pose frames")
        modelCounter?.logTiming()

        val resultView = layoutInflater.inflate(R.layout.dialog_run_result, null)
        val label = if (count == 1) "rep" else "reps"
        resultView.findViewById<TextView>(R.id.dialogScore).text = count.toString()
        resultView.findViewById<TextView>(R.id.dialogRpm).text = "${count * 2} reps/min"

        val resultDialog = AlertDialog.Builder(this)
            .setView(resultView)
            .setCancelable(false)
            .create()

        resultView.findViewById<Button>(R.id.dialogBackButton).setOnClickListener {
            resultDialog.dismiss()
            finish()
        }

        resultDialog.show()
        resultDialog.window?.setBackgroundDrawableResource(android.R.color.transparent)
        this.resultDialog = resultDialog
        startUpload(resultView, count, if (activeCounter() === ruleCounter) "rule" else "model")
    }

    /** Uploads the run just recorded. Retry sends the same frames again. */
    private fun startUpload(resultView: View, count: Int, counterUsed: String) {
        val status = resultView.findViewById<TextView>(R.id.uploadStatus)
        val retry = resultView.findViewById<Button>(R.id.retryButton)
        val playerName = intent.getStringExtra(EXTRA_PLAYER_NAME)?.trim()
        if (playerName.isNullOrEmpty()) return  // practice screen, nothing to upload
        val frames = recordedFrames.toList()
        if (frames.isEmpty()) {
            status.visibility = View.VISIBLE
            status.text = "No pose was captured, so there is nothing to upload."
            return
        }
        val durationSeconds = RECORD_MS / 1000.0

        fun upload() {
            status.visibility = View.VISIBLE
            status.text = "Uploading..."
            retry.visibility = View.GONE
            Thread {
                val problem = try {
                    val payload = RunPayload.toJson(
                        userName = playerName,
                        device = android.os.Build.MODEL,
                        fps = frames.size / durationSeconds,
                        durationSeconds = durationSeconds,
                        repCount = count,
                        counter = counterUsed,
                        frames = frames,
                    )
                    val startMs = SystemClock.elapsedRealtime()
                    val code = ApiClient.uploadRun(payload)
                    android.util.Log.i(
                        "67counter",
                        "Run upload: HTTP $code in ${SystemClock.elapsedRealtime() - startMs} ms, ${payload.toString().length / 1024} KB",
                    )
                    if (code == HttpURLConnection.HTTP_CREATED) null
                    else "Upload failed. The server answered HTTP $code."
                } catch (error: Exception) {
                    android.util.Log.e("67counter", "Run upload failed", error)
                    "Upload failed. Could not reach the server."
                }
                runOnUiThread {
                    if (isFinishing || isDestroyed) return@runOnUiThread
                    status.text = problem ?: "Score uploaded."
                    retry.visibility = if (problem == null) View.GONE else View.VISIBLE
                }
            }.start()
        }

        retry.setOnClickListener { upload() }
        upload()
    }

    private fun resetRun() {
        ui.removeCallbacks(countdownTick)
        ui.removeCallbacks(recordingTick)
        phase = Phase.IDLE
        ruleCounter.reset()
        modelCounter?.reset()
        countdownText.visibility = View.GONE
        statusText.text = "Step back so both arms fit in the picture, then tap Start."
        render(repCompleted = false)
    }

    private fun onPose(sample: com.sixseven.counter.pose.PoseSample) {
        lastImageWidth = sample.imageWidth
        lastImageHeight = sample.imageHeight
        lastFrame = sample.frame
        previewMirrored = sample.previewMirrored
        if (phase != Phase.RECORDING || sample.frame == null || sample.tMs < 0L) {
            render(repCompleted = false)
            return
        }
        val elapsedMs = SystemClock.uptimeMillis() - recordingStartUptimeMs
        if (elapsedMs >= RECORD_MS) {
            finishRecording(finalCount())
            render(repCompleted = false)
            return
        }

        recordedFrames.add(sample.frame)
        
        val rep = try {
            activeCounter().onFrame(sample.frame)
        } catch (error: RuntimeException) {
            useModel = false
            refreshModelButton()
            Toast.makeText(this, "Model failed. Using the rule count.", Toast.LENGTH_LONG).show()
            ruleCounter.onFrame(sample.frame)
        }
        render(repCompleted = rep)
    }

    private fun render(repCompleted: Boolean) {
        overlay.render(
            lastFrame,
            lastImageWidth,
            lastImageHeight,
            previewMirrored,
            repCompleted,
            activeCounter().count,
        )
    }

    private fun activeCounter(): RepCounter {
        val model = modelCounter
        return if (useModel && model != null) model else ruleCounter
    }

    private fun toggleModel() {
        if (phase == Phase.COUNTDOWN || phase == Phase.RECORDING) return
        val file = modelFile()
        if (file == null) {
            Toast.makeText(this, "No 67counter.tflite yet. The rule count stays on.", Toast.LENGTH_LONG).show()
            return
        }
        if (modelCounter == null) {
            try {
                modelCounter = ModelCounter(file)
            } catch (error: RuntimeException) {
                Toast.makeText(this, "Could not load the model. ${error.message}", Toast.LENGTH_LONG).show()
                return
            }
        }
        useModel = !useModel
        ruleCounter.reset()
        modelCounter?.reset()
        refreshModelButton()
        render(repCompleted = false)
    }

    private fun refreshModelButton() {
        val available = modelFile() != null || modelCounter != null
        modelButton.isEnabled = available
        modelButton.visibility = if (available) android.view.View.VISIBLE else android.view.View.GONE
        modelButton.text = when {
            useModel -> "Smart counter on"
            available -> "Use smart counter"
            else -> "Basic counter"
        }
    }

    private fun modelFile(): File? {
        val extra = intent.getStringExtra(EXTRA_MODEL_PATH)
        val candidates = listOfNotNull(
            extra?.let { File(it) },
            File(filesDir, MODEL_FILE_NAME),
            getExternalFilesDir(null)?.let { File(it, MODEL_FILE_NAME) },
        )
        return candidates.firstOrNull { it.isFile }
    }

    override fun onDestroy() {
        ui.removeCallbacks(countdownTick)
        ui.removeCallbacks(recordingTick)
        resultDialog?.dismiss()
        tracker.close()
        modelCounter?.close()
        super.onDestroy()
    }

    companion object {
        const val EXTRA_PLAYER_NAME = "player_name"
        const val EXTRA_MODEL_PATH = "model_path"
        private const val MODEL_FILE_NAME = "67counter.tflite"
        private const val RECORD_MS = 30_000L
    }
}
