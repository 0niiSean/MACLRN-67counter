package com.sixseven.counter.ui

import android.os.Bundle
import android.util.Log
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.sixseven.counter.R
import com.sixseven.counter.net.ApiClient
import android.view.View
import android.widget.LinearLayout
import kotlin.math.roundToInt

class LeaderboardActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_leaderboard)

        val status = findViewById<TextView>(R.id.leaderboardEntries)
        val rows = findViewById<LinearLayout>(R.id.leaderboardRows)

        Thread {
            val scores = try {
                val data = ApiClient.getLeaderboard()
                List(data.length()) { index ->
                    val player = data.getJSONObject(index)
                    Triple(
                        player.getInt("rank"),
                        player.getString("user_name"),
                        player.getDouble("best_rpm"),
                    )
                }
            } catch (error: Exception) {
                Log.e("67counter", "Could not load leaderboard", error)
                null
            }

            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread

                when {
                    scores == null -> status.text = "Couldn't load the leaderboard."
                    scores.isEmpty() -> status.text = "No runs yet."
                    else -> {
                        status.visibility = View.GONE
                        for ((index, entry) in scores.withIndex()) {
                            val (rank, name, rpm) = entry
                            val row = layoutInflater.inflate(R.layout.item_leaderboard, rows, false)
                            if (index % 2 == 1) {
                                row.setBackgroundColor(android.graphics.Color.parseColor("#F6F1FF"))
                            }
                            row.findViewById<TextView>(R.id.rowRank).text = "#$rank"
                            row.findViewById<TextView>(R.id.rowPlayerName).text = name
                            val reps = (rpm / 2).roundToInt()
                            val score = if (reps == 1) "1 rep" else "$reps reps"
                            row.findViewById<TextView>(R.id.rowScore).text = score
                            row.findViewById<TextView>(R.id.rowRpm).text = "${rpm.roundToInt()} reps/min"
                            rows.addView(row)
                        }
                    }
                }
            }
        }.start()
    }
}