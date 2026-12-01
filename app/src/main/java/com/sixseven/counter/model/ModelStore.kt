package com.sixseven.counter.model

import android.content.Context
import android.util.AtomicFile
import com.sixseven.counter.net.ApiClient
import java.io.File
import java.io.IOException

object ModelStore {
    @Synchronized
    fun downloadLatest(context: Context): Boolean {
        val modelFile = AtomicFile(File(context.filesDir, "67counter.tflite"))
        val output = modelFile.startWrite()

        try {
            if (!ApiClient.downloadLatestModel(output)) {
                modelFile.failWrite(output)
                return false
            }

            if (output.channel.size() == 0L) {
                throw IOException("The server sent an empty model file")
            }

            modelFile.finishWrite(output)
            return true
        } catch (error: Exception) {
            modelFile.failWrite(output)
            throw error
        }
    }
}