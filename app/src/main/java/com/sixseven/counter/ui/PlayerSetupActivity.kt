package com.sixseven.counter.ui

import android.content.Intent
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import androidx.appcompat.app.AppCompatActivity
import com.sixseven.counter.R
import kotlin.random.Random

class PlayerSetupActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_player_setup)

        val nameField = findViewById<EditText>(R.id.setupPlayerName)

        findViewById<Button>(R.id.continueButton).setOnClickListener {
            val name = nameField.text.toString().trim()
            if (name.isEmpty()) {
                nameField.error = "Enter your name first"
                nameField.requestFocus()
                return@setOnClickListener
            }

            openCamera(name)
        }

        findViewById<Button>(R.id.playAsGuestButton).setOnClickListener {
            val digits = Random.nextInt(100_000_000).toString().padStart(8, '0')
            openCamera("user$digits")
        }
    }

    private fun openCamera(playerName: String?) {
        val cameraIntent = Intent(this, PosePreviewActivity::class.java)
        if (playerName != null) {
            cameraIntent.putExtra(PosePreviewActivity.EXTRA_PLAYER_NAME, playerName)
        }
        startActivity(cameraIntent)
        finish()
    }
}