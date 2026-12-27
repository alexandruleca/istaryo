package com.istaryo.satellite

import android.annotation.SuppressLint
import android.content.Context
import android.util.Log
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.ListenableWorker
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI

/** One file Ranyar downloads, pinned by its size and SHA-256. [file] is its place below the part's folder. */
internal class PinnedFile(val file: String, val address: String, val bytes: Long, val sha256: String)

/** The files of one optional part in [folder], fetched one after the other. */
internal class PinnedFiles(private val folder: File, private val files: List<PinnedFile>) {
    val bytes = files.sumOf { it.bytes }
    fun file(of: PinnedFile) = File(folder, of.file)
    /** What a download that has not finished has so far. */
    private fun part(of: PinnedFile) = File(folder, of.file + ".part")

    val installed get() = files.all { file(it).length() == it.bytes }
    fun kept() = files.sumOf { file(it).length() + part(it).length() }
    fun remove() { folder.deleteRecursively() }

    /** Downloads what is missing, going on where an earlier try stopped, and keeps a file only when its SHA-256
     * matches. [what] names the part in what is said to the person. */
    fun fetch(what: String, stopped: () -> Boolean, progress: (Long) -> Unit) {
        folder.mkdirs()
        if (folder.usableSpace < bytes - kept() + SPACE) throw DownloadRefused("Not enough space for $what: ${size(bytes)} and some to spare are needed.")
        var before = 0L
        for (one in files) {
            if (file(one).length() != one.bytes) fetch(one, stopped) { progress(before + it) }
            if (stopped()) return
            before += one.bytes
        }
    }

    private fun fetch(one: PinnedFile, stopped: () -> Boolean, progress: (Long) -> Unit) {
        val part = part(one)
        part.parentFile?.mkdirs()
        val digest = Releases.sha256()
        var size = 0L
        val buffer = ByteArray(1 shl 16)
        if (part.length() > one.bytes) part.delete()
        if (part.isFile) part.inputStream().use { input ->
            while (true) { val read = input.read(buffer); if (read < 0) break; digest.update(buffer, 0, read); size += read }
        }
        progress(size)
        if (size < one.bytes) {
            val connection = URI(one.address).toURL().openConnection() as HttpURLConnection
            try {
                connection.connectTimeout = 20_000
                connection.readTimeout = 60_000
                connection.setRequestProperty("User-Agent", "Istaryo-Android")
                if (size > 0) connection.setRequestProperty("Range", "bytes=$size-")
                val code = connection.responseCode
                if (code != HttpURLConnection.HTTP_OK && code != HttpURLConnection.HTTP_PARTIAL) throw IOException("The download answered HTTP $code.")
                if (code == HttpURLConnection.HTTP_OK) { digest.reset(); size = 0 }  // The server started over.
                connection.inputStream.use { input ->
                    FileOutputStream(part, size > 0).use { out ->
                        while (true) {
                            if (stopped()) return
                            val read = input.read(buffer)
                            if (read < 0) break
                            size += read
                            if (size > one.bytes) break
                            digest.update(buffer, 0, read)
                            out.write(buffer, 0, read)
                            progress(size)
                        }
                    }
                }
            } finally {
                connection.disconnect()
            }
        }
        if (size < one.bytes) throw IOException("The download stopped early.")
        if (Releases.hex(digest.digest()) != one.sha256) {
            part.delete()
            throw DownloadRefused("The downloaded file is not the one Ranyar expects, so it was removed.")
        }
        check(part.renameTo(file(one)))
    }

    companion object {
        private const val SPACE = 500L shl 20
        /** As the page writes it. */
        fun size(bytes: Long): String = if (bytes < 1_000_000_000) "${(bytes + 500_000) / 1_000_000} MB"
            else "%.1f GB".format(java.util.Locale.ROOT, bytes / 1e9)
    }
}

/** Trying again would not help. */
internal class DownloadRefused(message: String) : Exception(message)

/** A part of Ranyar that is not there until the person downloads it. [name] names its folder, its settings and its
 * work, and [IstaryoApp.download] finds it by that. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
internal class OptionalDownload(private val context: Context, private val name: String, private val what: String, list: List<PinnedFile>,
    private val arrived: () -> Unit = {}) {
    val folder = File(context.noBackupFilesDir, name)
    private val files = PinnedFiles(folder, list)
    private val prefs = context.getSharedPreferences(name, Context.MODE_PRIVATE)
    private val work = "$name-download"
    @Volatile private var progress: Long? = null  // bytes downloaded so far, while a download runs

    val installed get() = files.installed
    fun file(of: PinnedFile) = files.file(of)

    /** What a card shows of it: {"bytes","installed","downloading","kept","error"}. */
    fun state(): JSONObject = JSONObject().put("bytes", files.bytes).put("installed", installed)
        .put("downloading", progress ?: JSONObject.NULL).put("kept", files.kept())
        .put("error", prefs.getString(ERROR, null) ?: JSONObject.NULL)

    /** Fetches it on an unmetered network, and goes on when the network comes back. */
    fun start() {
        if (installed) return
        failed(null)
        progress = progress ?: 0
        WorkManager.getInstance(context).enqueueUniqueWork(work, ExistingWorkPolicy.KEEP, OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(workDataOf(DownloadWorker.NAME to name))
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.UNMETERED).build()).build())
    }

    fun cancel() {
        WorkManager.getInstance(context).cancelUniqueWork(work)
        progress = null
    }

    fun remove() {
        cancel()
        files.remove()
        failed(null)
    }

    private fun failed(why: String?) { prefs.edit().putString(ERROR, why).apply() }

    /** In the worker. */
    fun run(attempt: Int, stopped: () -> Boolean): ListenableWorker.Result = try {
        files.fetch(what, stopped) { progress = it }
        if (!stopped()) {
            arrived()
            progress = null
        }
        ListenableWorker.Result.success()
    } catch (error: Exception) {
        Log.w(TAG, "Download of $name did not finish (${error.javaClass.simpleName})")
        // A broken connection goes on by itself; what it already has is kept.
        if (error !is DownloadRefused && attempt < RETRIES) ListenableWorker.Result.retry() else {
            failed((error as? DownloadRefused)?.message ?: "${what.replaceFirstChar(Char::uppercase)} could not be downloaded. Try again.")
            progress = null
            ListenableWorker.Result.failure()
        }
    }

    private companion object {
        const val TAG = "Istaryo"
        const val ERROR = "error"
        const val RETRIES = 5
    }
}

class DownloadWorker(context: Context, params: WorkerParameters) : Worker(context, params) {
    override fun doWork(): Result = (applicationContext as IstaryoApp).download(inputData.getString(NAME))
        ?.run(runAttemptCount) { isStopped } ?: Result.failure()

    internal companion object { const val NAME = "name" }
}
