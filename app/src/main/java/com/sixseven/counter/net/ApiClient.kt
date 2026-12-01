package com.sixseven.counter.net

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONArray
import java.io.IOException
import java.io.OutputStream

object ApiClient {
    fun uploadRun(payload: JSONObject): Int {
        val connection = URL("${Config.SERVER_URL}/runs")
            .openConnection() as HttpURLConnection

        try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 5_000
            connection.readTimeout = 10_000
            connection.setRequestProperty("Content-Type", "application/json")
            connection.doOutput = true

            val body = payload.toString().toByteArray(Charsets.UTF_8)
            connection.outputStream.use { output ->
                output.write(body)
            }

            return connection.responseCode
        } finally {
            connection.disconnect()
        }
    }

    fun getLeaderboard(): JSONArray {
        val connection = URL("${Config.SERVER_URL}/leaderboard")
            .openConnection() as HttpURLConnection

        try {
            connection.requestMethod = "GET"
            connection.connectTimeout = 5_000
            connection.readTimeout = 5_000

            val status = connection.responseCode
            if (status != HttpURLConnection.HTTP_OK) {
                throw IOException("Leaderboard request failed: HTTP $status")
            }

            val body = connection.inputStream.bufferedReader().use { it.readText() }
            return JSONArray(body)
        } finally {
            connection.disconnect()
        }
    }

    fun downloadLatestModel(output: OutputStream): Boolean {
        val connection = URL("${Config.SERVER_URL}/model/latest")
            .openConnection() as HttpURLConnection

        try {
            connection.requestMethod = "GET"
            connection.connectTimeout = 5_000
            connection.readTimeout = 15_000

            return when (val status = connection.responseCode) {
                HttpURLConnection.HTTP_OK -> {
                    connection.inputStream.use { input -> input.copyTo(output) }
                    true
                }
                HttpURLConnection.HTTP_NOT_FOUND -> false
                else -> throw IOException("Model download failed: HTTP $status")
            }
        } finally {
            connection.disconnect()
        }
    }
}