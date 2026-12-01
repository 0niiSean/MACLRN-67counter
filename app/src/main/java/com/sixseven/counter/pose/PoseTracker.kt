package com.sixseven.counter.pose

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.util.Size
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.framework.image.MPImage
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarkerResult
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * Live camera preview plus MediaPipe Pose. Each result keeps only the six landmarks
 * in the order of docs/data_format.md and returns them as a [LandmarkFrame].
 *
 * Create this on the main thread. Member B's record screen hosts a [PreviewView]
 * and calls [bind]. Feed [PoseSample.frame] to a [com.sixseven.counter.counter.RepCounter]
 * only during the 30-second recording, and draw [PoseSample] with PoseOverlayView.
 *
 * [recordingOriginUptimeMs] is subtracted from the camera timestamp to produce
 * [PoseSample.tMs]. Set it to [SystemClock.uptimeMillis] when the 30 seconds begin
 * so uploaded frames start at 0, matching the run payload.
 */
class PoseTracker(
    context: Context,
    private val listener: PoseListener,
) : AutoCloseable {

    fun interface PoseListener {
        fun onSample(sample: PoseSample)
        fun onError(message: String) {}
    }

    private val appContext = context.applicationContext
    private val mainHandler = Handler(Looper.getMainLooper())
    private val cameraExecutor: ExecutorService = Executors.newSingleThreadExecutor()
    private val inflightBitmaps = ConcurrentHashMap<Long, Bitmap>()

    private var landmarker: PoseLandmarker? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var lastTimestampMs = 0L

    @Volatile
    var recordingOriginUptimeMs: Long = 0L

    @Volatile
    private var closed = false

    @Volatile
    private var frontCamera = true

    val isReady: Boolean get() = landmarker != null

    init {
        try {
            landmarker = createLandmarker()
        } catch (error: RuntimeException) {
            reportError("Pose model failed to load. ${error.message}")
        }
    }

    fun bind(owner: LifecycleOwner, previewView: PreviewView) {
        val future = ProcessCameraProvider.getInstance(appContext)
        future.addListener(
            {
                if (closed) return@addListener
                try {
                    val provider = future.get()
                    cameraProvider = provider
                    bindUseCases(owner, previewView, provider)
                } catch (error: Exception) {
                    reportError("Camera failed to start. ${error.message}")
                }
            },
            ContextCompat.getMainExecutor(appContext),
        )
    }

    private fun bindUseCases(
        owner: LifecycleOwner,
        previewView: PreviewView,
        provider: ProcessCameraProvider,
    ) {
        val selector = if (provider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA)) {
            frontCamera = true
            CameraSelector.DEFAULT_FRONT_CAMERA
        } else {
            frontCamera = false
            CameraSelector.DEFAULT_BACK_CAMERA
        }

        val resolution = ResolutionSelector.Builder()
            .setResolutionStrategy(
                ResolutionStrategy(
                    Size(640, 480),
                    ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER,
                ),
            )
            .build()

        val preview = Preview.Builder()
            .setResolutionSelector(resolution)
            .build()
            .also { it.setSurfaceProvider(previewView.surfaceProvider) }

        val analysis = ImageAnalysis.Builder()
            .setResolutionSelector(resolution)
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .build()
        analysis.setAnalyzer(cameraExecutor) { image -> detect(image) }

        provider.unbindAll()
        provider.bindToLifecycle(owner, selector, preview, analysis)
    }

    private fun detect(image: ImageProxy) {
        try {
            if (closed || landmarker == null) return
            val raw = rgbaBitmap(image) ?: return
            // not mirrored, so MediaPipe's left wrist is the person's left wrist (docs/data_format.md)
            val upright = uprightBitmap(raw, image.imageInfo.rotationDegrees)
            if (upright !== raw) raw.recycle()

            val timestamp = nextTimestamp()
            inflightBitmaps[timestamp] = upright
            val mpImage = BitmapImageBuilder(upright).build()
            try {
                landmarker?.detectAsync(mpImage, timestamp)
            } catch (error: RuntimeException) {
                inflightBitmaps.remove(timestamp)?.recycle()
                throw error
            }
        } catch (error: RuntimeException) {
            reportError("Pose detection failed. ${error.message}")
        } finally {
            image.close()
        }
    }

    private fun onResult(result: PoseLandmarkerResult, input: MPImage) {
        val bitmap = inflightBitmaps.remove(result.timestampMs())
        val width = input.width
        val height = input.height
        input.close()
        bitmap?.recycle()
        if (closed) return

        val tMs = result.timestampMs() - recordingOriginUptimeMs
        val sample = PoseSample(
            tMs = tMs,
            imageWidth = width,
            imageHeight = height,
            frame = toFrame(result, tMs),
            previewMirrored = frontCamera,
        )
        mainHandler.post {
            if (!closed) listener.onSample(sample)
        }
    }

    private fun toFrame(result: PoseLandmarkerResult, tMs: Long): LandmarkFrame? {
        val pose = result.landmarks().firstOrNull() ?: return null
        if (pose.size <= LandmarkFrame.MEDIAPIPE_IDS.last()) return null
        val values = FloatArray(LandmarkFrame.VALUE_COUNT)
        for (i in LandmarkFrame.MEDIAPIPE_IDS.indices) {
            val point = pose[LandmarkFrame.MEDIAPIPE_IDS[i]]
            values[i * 2] = point.x()
            values[i * 2 + 1] = point.y()
        }
        return LandmarkFrame(tMs, values)
    }

    private fun rgbaBitmap(image: ImageProxy): Bitmap? {
        val plane = image.planes.firstOrNull() ?: return null
        val buffer = plane.buffer
        buffer.rewind()
        val bitmap = Bitmap.createBitmap(image.width, image.height, Bitmap.Config.ARGB_8888)
        bitmap.copyPixelsFromBuffer(buffer)
        return bitmap
    }

    private fun uprightBitmap(source: Bitmap, rotationDegrees: Int): Bitmap {
        if (rotationDegrees == 0) return source
        val matrix = Matrix().apply { postRotate(rotationDegrees.toFloat()) }
        return Bitmap.createBitmap(source, 0, 0, source.width, source.height, matrix, true)
    }

    private fun nextTimestamp(): Long {
        val now = SystemClock.uptimeMillis()
        val timestamp = if (now > lastTimestampMs) now else lastTimestampMs + 1
        lastTimestampMs = timestamp
        return timestamp
    }

    private fun createLandmarker(): PoseLandmarker {
        val base = BaseOptions.builder()
            .setModelAssetPath(MODEL_ASSET)
            .setDelegate(Delegate.CPU)
            .build()
        val options = PoseLandmarker.PoseLandmarkerOptions.builder()
            .setBaseOptions(base)
            .setRunningMode(RunningMode.LIVE_STREAM)
            .setNumPoses(1)
            .setMinPoseDetectionConfidence(0.5f)
            .setMinPosePresenceConfidence(0.5f)
            .setMinTrackingConfidence(0.5f)
            .setResultListener(this::onResult)
            .setErrorListener { error ->
                reportError(error.message ?: "Pose landmarker error")
            }
            .build()
        return PoseLandmarker.createFromOptions(appContext, options)
    }

    private fun reportError(message: String) {
        Log.e(TAG, message)
        mainHandler.post {
            if (!closed) listener.onError(message)
        }
    }

    override fun close() {
        closed = true
        cameraProvider?.unbindAll()
        cameraExecutor.shutdown()
        landmarker?.close()
        landmarker = null
        inflightBitmaps.values.forEach { it.recycle() }
        inflightBitmaps.clear()
    }

    companion object {
        private const val TAG = "PoseTracker"
        const val MODEL_ASSET = "pose_landmarker_lite.task"
    }
}

class PoseSample(
    val tMs: Long,
    val imageWidth: Int,
    val imageHeight: Int,
    val frame: LandmarkFrame?,
    /** The front camera preview is shown mirrored, so the overlay must flip x. */
    val previewMirrored: Boolean,
)
