package com.sixseven.counter.ui

import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.sixseven.counter.R

class ResultActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_result)

        val count = intent.getIntExtra(EXTRA_REP_COUNT, 0)
        val label = if (count == 1) "rep" else "reps"
        findViewById<TextView>(R.id.resultCount).text = "$count $label"

        findViewById<Button>(R.id.backToStartButton).setOnClickListener {
            finish()
        }
    }

    companion object {
        const val EXTRA_REP_COUNT = "rep_count"
    }
}