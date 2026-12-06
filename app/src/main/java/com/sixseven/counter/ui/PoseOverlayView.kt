package com.sixseven.counter.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.SystemClock
import android.util.AttributeSet
import android.view.View
import com.sixseven.counter.pose.LandmarkFrame
import kotlin.math.max
import android.graphics.Typeface

/**
 * Draws the six landmarks, the arm skeleton, the running rep count, and a flash
 * each time a rep completes. Host this on top of the camera preview.
 *
 * [imageWidth] and [imageHeight] are the upright image PoseTracker sent to MediaPipe.
 * Points are mapped with the same center-crop the preview uses (FILL_CENTER).
 * The landmarks come from a non-mirrored image. When the preview is mirrored
 * (front camera), x is flipped here so the skeleton lines up with it.
 */
class PoseOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
) : View(context, attrs) {

    private var frame: LandmarkFrame? = null
    private var imageWidth = 0
    private var imageHeight = 0
    private var mirrored = false
    private var count = 0
    private var flashUntilMs = 0L

    private val density = resources.displayMetrics.density

    private val bonePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#FFA69E")
        style = Paint.Style.STROKE
        strokeWidth = 5f * density
        strokeCap = Paint.Cap.ROUND
    }
    private val outlinePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#2E2A28")
        style = Paint.Style.STROKE
        strokeWidth = 2.5f * density
    }
    private val pointPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#B8F2E6")
        style = Paint.Style.FILL
    }
    private val flashPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#FFA69E")
        style = Paint.Style.STROKE
        strokeWidth = 8f * density
    }
    private val countPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#FAF3DD")
        setShadowLayer(6f * density, 0f, 2f * density, Color.parseColor("#CC000000"))
        typeface = Typeface.create("sans-serif", Typeface.BOLD)
        textAlign = Paint.Align.CENTER
        textSize = 56f * density
    }
    private val labelPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#FAF3DD")
        setShadowLayer(4f * density, 0f, 1f * density, Color.parseColor("#CC000000"))
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        textAlign = Paint.Align.CENTER
        textSize = 16f * density
    }

    /** Space to keep clear at the top for the status bar, set by the host screen. */
    var topInsetPx = 0
        set(value) {
            field = value
            invalidate()
        }

    fun render(
        frame: LandmarkFrame?,
        imageWidth: Int,
        imageHeight: Int,
        mirrored: Boolean,
        repCompleted: Boolean,
        count: Int,
    ) {
        this.frame = frame
        this.mirrored = mirrored
        if (imageWidth > 0 && imageHeight > 0) {
            this.imageWidth = imageWidth
            this.imageHeight = imageHeight
        }
        this.count = count
        if (repCompleted) {
            flashUntilMs = SystemClock.uptimeMillis() + FLASH_MS
            removeCallbacks(flashTick)
            postOnAnimation(flashTick)
        }
        contentDescription = "$count reps"
        invalidate()
    }

    private val flashTick = object : Runnable {
        override fun run() {
            invalidate()
            if (SystemClock.uptimeMillis() < flashUntilMs) postOnAnimation(this)
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val pose = frame
        if (pose != null && imageWidth > 0 && imageHeight > 0 && width > 0 && height > 0) {
            drawPose(canvas, pose)
        }
        drawCount(canvas)
        drawFlash(canvas)
    }

    private fun drawPose(canvas: Canvas, pose: LandmarkFrame) {
        for ((start, end) in LandmarkFrame.BONES) {
            val ax = mapX(pose.x(start))
            val ay = mapY(pose.y(start))
            val bx = mapX(pose.x(end))
            val by = mapY(pose.y(end))
            canvas.drawLine(ax, ay, bx, by, outlinePaint.apply { strokeWidth = 8f * density })
            canvas.drawLine(ax, ay, bx, by, bonePaint)
        }
        val radius = 7f * density
        for (i in 0 until LandmarkFrame.LANDMARK_COUNT) {
            canvas.drawCircle(mapX(pose.x(i)), mapY(pose.y(i)), radius + 2f * density, outlinePaint.apply { strokeWidth = 2.5f * density })
            canvas.drawCircle(mapX(pose.x(i)), mapY(pose.y(i)), radius, pointPaint)
        }
        val now = SystemClock.uptimeMillis()
        if (now < flashUntilMs) {
            val cx = (mapX(pose.x(LandmarkFrame.LEFT_WRIST)) + mapX(pose.x(LandmarkFrame.RIGHT_WRIST))) / 2f
            val cy = (mapY(pose.y(LandmarkFrame.LEFT_WRIST)) + mapY(pose.y(LandmarkFrame.RIGHT_WRIST))) / 2f
            val progress = 1f - (flashUntilMs - now).toFloat() / FLASH_MS
            flashPaint.alpha = ((1f - progress) * 255).toInt().coerceIn(0, 255)
            canvas.drawCircle(cx, cy, (28f + 36f * progress) * density, flashPaint)
        }
    }

    private fun drawCount(canvas: Canvas) {
        val cx = width / 2f
        val boxTop = topInsetPx + 12f * density
        canvas.drawText(count.toString(), cx, boxTop + 58f * density, countPaint)
        val label = if (SystemClock.uptimeMillis() < flashUntilMs) "REP!" else "reps"
        canvas.drawText(label, cx, boxTop + 82f * density, labelPaint)
    }

    private fun drawFlash(canvas: Canvas) {
        val now = SystemClock.uptimeMillis()
        if (now >= flashUntilMs) return
        val alpha = ((flashUntilMs - now).toFloat() / FLASH_MS * 220).toInt().coerceIn(0, 220)
        flashPaint.alpha = alpha
        val inset = 6f * density
        canvas.drawRect(inset, inset, width - inset, height - inset, flashPaint)
    }

    private fun mapX(normalized: Float): Float {
        val x = map(normalized, imageWidth, width)
        return if (mirrored) width - x else x  // the center crop is symmetric
    }

    private fun mapY(normalized: Float): Float = map(normalized, imageHeight, height)

    private fun map(normalized: Float, source: Int, viewSize: Int): Float {
        val scale = max(width.toFloat() / imageWidth, height.toFloat() / imageHeight)
        val scaled = source * scale
        val offset = (viewSize - scaled) / 2f
        return normalized * source * scale + offset
    }

    companion object {
        private const val FLASH_MS = 400L
    }
}
