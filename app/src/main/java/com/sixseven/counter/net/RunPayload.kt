package com.sixseven.counter.net

import com.sixseven.counter.pose.LandmarkFrame
import org.json.JSONArray
import org.json.JSONObject

object RunPayload {
    fun toJson(
        userName: String,
        device: String,
        fps: Double,
        durationSeconds: Double,
        repCount: Int,
        counter: String,
        frames: List<LandmarkFrame>,
    ): JSONObject {
        val frameArray = JSONArray()

        for (frame in frames) {
            val landmarks = JSONArray()
            for (index in 0 until LandmarkFrame.LANDMARK_COUNT) {
                val pair = JSONArray()
                    .put(frame.x(index).toDouble())
                    .put(frame.y(index).toDouble())
                landmarks.put(pair)
            }

            frameArray.put(
                JSONObject()
                    .put("t_ms", frame.tMs)
                    .put("lm", landmarks)
            )
        }

        return JSONObject()
            .put("schema_version", 1)
            .put("user_name", userName)
            .put("device", device)
            .put("fps", fps)
            .put("duration_s", durationSeconds)
            .put("app_rep_count", repCount)
            .put("counter", counter)
            .put("frames", frameArray)
    }
}