package com.sixseven.counter

import android.content.Intent
import android.os.Bundle
import android.widget.Button
import androidx.appcompat.app.AppCompatActivity
import com.sixseven.counter.ui.PosePreviewActivity
import android.util.Log
import com.sixseven.counter.net.Config
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import com.sixseven.counter.ui.LeaderboardActivity
import android.widget.EditText
import android.widget.Toast
import com.sixseven.counter.model.ModelStore

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_start)

        Thread {
            val connection = URL("${Config.SERVER_URL}/health")
                .openConnection() as HttpURLConnection

            try {
                connection.connectTimeout = 5_000
                connection.readTimeout = 5_000
                Log.i("67counter", "Server health check: HTTP ${connection.responseCode}")
            } catch (error: IOException) {
                Log.e("67counter", "Could not reach the server", error)
            } finally {
                connection.disconnect()
            }
        }.start()

        val playerName = findViewById<EditText>(R.id.playerName)

        findViewById<Button>(R.id.openCameraButton).setOnClickListener {
            val name = playerName.text.toString().trim()
            if (name.isBlank()) {
                playerName.error = "Enter your name first"
                playerName.requestFocus()
                return@setOnClickListener
            }

            val cameraIntent = Intent(this, PosePreviewActivity::class.java)
                .putExtra(PosePreviewActivity.EXTRA_PLAYER_NAME, name)

            startActivity(cameraIntent)
        }

        findViewById<Button>(R.id.openLeaderboardButton).setOnClickListener {
            startActivity(Intent(this, LeaderboardActivity::class.java))
        }

        val downloadModelButton = findViewById<Button>(R.id.downloadModelButton)

        downloadModelButton.setOnClickListener {
            downloadModelButton.isEnabled = false
            val appContext = applicationContext

            Thread {
                val message = try {
                    if (ModelStore.downloadLatest(appContext)) {
                        "Model downloaded. Open the camera to try it."
                    } else {
                        "No model available yet."
                    }
                } catch (error: Exception) {
                    Log.e("67counter", "Model download failed", error)
                    "Couldn't download the model. Try again."
                }

                runOnUiThread {
                    if (!isFinishing && !isDestroyed) {
                        downloadModelButton.isEnabled = true
                        Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
                    }
                }
            }.start()
        }
    }
}