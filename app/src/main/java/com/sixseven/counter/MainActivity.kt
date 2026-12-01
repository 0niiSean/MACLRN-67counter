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
import android.widget.ImageView
import com.sixseven.counter.ui.PlayerSetupActivity
import android.view.View
import android.widget.ImageButton
import androidx.core.view.GravityCompat
import androidx.drawerlayout.widget.DrawerLayout

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (savedInstanceState != null) {
            showStartScreen()
            return
        }
        
        setContentView(R.layout.activity_intro)
        val introLogo = findViewById<ImageView>(R.id.introLogo)

        introLogo.postDelayed({
            if (!isFinishing && !isDestroyed) {
                introLogo.animate()
                    .alpha(0f)
                    .setDuration(250L)
                    .withEndAction {
                        if (!isFinishing && !isDestroyed) {
                            showStartScreen(animateIn = true)
                        }
                    }
                    .start()
            }
        }, 2000L)
    }

    private fun showStartScreen(animateIn: Boolean = false) {
        setContentView(R.layout.activity_start)

        if (animateIn) {
            val startScreen = findViewById<View>(R.id.startScreen)
            startScreen.alpha = 0f
            startScreen.animate()
                .alpha(1f)
                .setDuration(250L)
                .start()
        }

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

        val drawer = findViewById<DrawerLayout>(R.id.startScreen)

        findViewById<ImageButton>(R.id.openPanelButton).setOnClickListener {
            drawer.openDrawer(GravityCompat.END)
        }
        
        findViewById<Button>(R.id.playButton).setOnClickListener {
            startActivity(Intent(this, PlayerSetupActivity::class.java))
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