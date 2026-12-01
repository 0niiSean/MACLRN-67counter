package com.sixseven.counter.ui

import android.os.Bundle
import android.util.Log
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.sixseven.counter.R
import com.sixseven.counter.net.ApiClient

class LeaderboardActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_leaderboard)

        val entries = findViewById<TextView>(R.id.leaderboardEntries)

        Thread {
            val text = try {
                val rows = ApiClient.getLeaderboard()

                (0 until rows.length()).joinToString("\n\n") { index ->
                    val row = rows.getJSONObject(index)
                    val rank = row.getInt("rank")
                    val name = row.getString("user_name")
                    val rpm = row.getDouble("best_rpm")
                    "$rank. $name · $rpm reps/min"
                }.ifEmpty { "No runs yet." }
            } catch (error: Exception) {
                Log.e("67counter", "Could not load leaderboard", error)
                "Couldn't load the leaderboard. Check if the server is running."
            }

            runOnUiThread {
                if (!isFinishing && !isDestroyed) {
                    entries.text = text
                }
            }
        }.start()
    }
}