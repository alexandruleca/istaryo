package com.istaryo.satellite

import android.content.ContentValues
import android.content.Context
import android.provider.MediaStore
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLDecoder

/**
 * Download on the Recordings page: a recording's audio saved in Downloads (ADR 0562).
 * The page's loopback dashboard serves it at an address only the page knows
 * (satellite_audio.py); the WebView hands the download to the app, which reads it
 * from there and writes it through MediaStore, which needs no storage permission.
 */
object Downloads {
    private val AUDIO = Regex("/recording-audio/[0-9a-f]{64}/[0-9a-f]{32}\\?download=1")
    private val NAMED = Regex("filename\\*=UTF-8''([^;\\s]+)")
    private val PLAIN = Regex("filename=\"([^\"]+)\"")

    /** Whether a download the page starts is a recording's audio from the page's own origin: the only file it saves. */
    fun saves(url: String, origin: String): Boolean {
        val base = origin.trimEnd('/')
        return url.startsWith("$base/") && AUDIO.matches(url.substring(base.length))
    }

    /** The file's name as the dashboard's Content-Disposition gives it, without folders; `fallback` without one. */
    fun name(disposition: String?, fallback: String): String {
        val given = disposition ?: return fallback
        val named = NAMED.find(given)?.groupValues?.get(1)?.let { runCatching { URLDecoder.decode(it, "UTF-8") }.getOrNull() }
            ?: PLAIN.find(given)?.groupValues?.get(1)
        return named?.substringAfterLast('/')?.substringAfterLast('\\')?.trim()?.takeIf { it.isNotEmpty() && it != "." && it != ".." }
            ?: fallback
    }

    /** Reads `url` and writes it to Downloads as `name`; a failed copy leaves nothing behind. */
    fun save(context: Context, url: String, name: String, mime: String) {
        val resolver = context.contentResolver
        val item = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name)
            put(MediaStore.Downloads.MIME_TYPE, mime)
            put(MediaStore.Downloads.IS_PENDING, 1)
        }) ?: throw IOException("Downloads cannot take a file")
        try {
            val connection = URL(url).openConnection() as HttpURLConnection
            try {
                connection.connectTimeout = 5_000
                connection.readTimeout = 30_000
                if (connection.responseCode != HttpURLConnection.HTTP_OK) throw IOException("HTTP ${connection.responseCode}")
                connection.inputStream.use { input ->
                    (resolver.openOutputStream(item) ?: throw IOException("Downloads cannot take a file")).use { input.copyTo(it) }
                }
            } finally {
                connection.disconnect()
            }
            resolver.update(item, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
        } catch (error: Exception) {
            resolver.delete(item, null, null)
            throw error
        }
    }
}
