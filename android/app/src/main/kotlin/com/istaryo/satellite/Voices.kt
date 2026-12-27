package com.istaryo.satellite

import android.app.ActivityManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import java.io.File
import org.json.JSONArray
import org.json.JSONObject

/** The files of Echo's own voices: Supertonic 3, at the revision and SHA-256s the desktop pins too
 * (requirements/runtime-manifest.json). */
internal object VoiceFiles {
    private const val FROM = "https://huggingface.co/supertone-oss-archive/supertonic-3/resolve/aafc6e32416a594460b32413efc49d7fe4ce6d46"
    /** The weights are under OpenRAIL-M, whose use restrictions the person accepts by downloading them. */
    const val LICENCE = "https://huggingface.co/Supertone/supertonic-3/blob/main/LICENSE"
    val ALL = listOf(
        pinned("onnx/duration_predictor.onnx", 3_700_147, "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db"),
        pinned("onnx/text_encoder.onnx", 36_416_150, "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff"),
        pinned("onnx/unicode_indexer.json", 277_676, "9bf7346e43883a81f8645c81224f786d43c5b57f3641f6e7671a7d6c493cb24f"),
        pinned("onnx/vector_estimator.onnx", 256_534_781, "883ac868ea0275ef0e991524dc64f16b3c0376efd7c320af6b53f5b780d7c61c"),
        pinned("onnx/vocoder.onnx", 101_424_195, "085de76dd8e8d5836d6ca66826601f615939218f90e519f70ee8a36ed2a4c4ba"),
        pinned("voice_styles/F1.json", 292_046, "bbdec6ee00231c2c742ad05483df5334cab3b52fda3ba38e6a07059c4563dbc2"),
        pinned("voice_styles/M1.json", 291_748, "e35604687f5d23694b8e91593a93eec0e4eca6c0b02bb8ed69139ab2ea6b0a5b"),
        pinned("voice_styles/M2.json", 292_055, "b76cbf62bac707c710cf0ae5aba5e31eea1a6339a9734bfae33ab98499534a50"),
    )

    private fun pinned(file: String, bytes: Long, sha256: String) = PinnedFile(file, "$FROM/$file", bytes, sha256)
}

/** How many threads make the voice: the processor's faster cores, four at most. The slow ones of a big.LITTLE
 * processor hold the others up, since each step waits for all threads. */
internal object VoiceThreads {
    /** [speeds] is the highest clock of each core. */
    fun best(speeds: List<Long>): Int {
        val slowest = speeds.minOrNull() ?: return 1
        val fast = speeds.count { it > slowest }
        return (if (fast == 0) speeds.size / 2 else fast).coerceIn(1, 4)
    }

    fun here(): Int = best((0 until Runtime.getRuntime().availableProcessors()).map { core ->
        runCatching { File("/sys/devices/system/cpu/cpu$core/cpufreq/cpuinfo_max_freq").readText().trim().toLong() }.getOrDefault(0)
    })
}

/** Echo's own voices on this device, the desktop's, made without a laptop (ADR 0650): not there until the person
 * downloads them. The engine is loaded for speech and gives its half gigabyte back after a while without any. */
internal class Voices(private val context: Context) {
    val files = OptionalDownload(context, "voices", "Echo's voices", VoiceFiles.ALL)
    /** Lets the person hear a look. */
    private val sample by lazy { Voice(context) }
    private val main = Handler(Looper.getMainLooper())
    private val rest = Runnable { Satellite.background.execute(::close) }
    private var engine: Supertonic? = null
    /** Not tried again before this moment: it could not start, or there was too little memory. */
    @Volatile private var notBefore = 0L

    /** Whether the looks speak with their own voices at this moment. */
    val ready get() = SystemClock.elapsedRealtime() >= notBefore && files.installed

    /** The sound of [piece], one at a time in the whole app; null when Android's voice has to read it. */
    @Synchronized fun say(piece: String, language: String, look: Look, stopped: () -> Boolean): FloatArray? {
        if (stopped()) return FloatArray(0)
        return try {
            load()?.say(piece, language, look.preset, stopped)
        } catch (error: Exception) {
            Log.w(TAG, "Echo's own voice failed (${error.javaClass.simpleName})")
            null
        }
    }

    /** Loads the engine, which takes a second or two, before there is something to say. */
    @Synchronized fun warm() { if (ready) load() }

    private fun later() {
        main.removeCallbacks(rest)
        main.postDelayed(rest, IDLE_MS)
    }

    private fun load(): Supertonic? {
        later()
        engine?.let { return it }
        if (!ready) return null
        val memory = ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }
        // The model that answers here stops when less than its own reserve is left (LocalModel.kt).
        val reserve = if (context.app.model.window() > 0) ModelWindow.STOP_MB.toLong() shl 20 else memory.threshold
        if (memory.lowMemory || memory.availMem < reserve + NEEDS) {
            Log.i(TAG, "Too little memory is free for Echo's own voice")
            notBefore = SystemClock.elapsedRealtime() + AGAIN_MS
            return null
        }
        return try {
            Supertonic(files.folder, VoiceThreads.here()).also { engine = it }
        } catch (error: Throwable) {  // Also a library that does not load, and too little memory.
            Log.w(TAG, "Echo's own voice did not start (${error.javaClass.simpleName})")
            notBefore = SystemClock.elapsedRealtime() + AGAIN_MS
            null
        }
    }

    /** Gives back its memory, unless it speaks: the next word loads it again. */
    fun close() {
        if (Voice.speaking) return later()
        synchronized(this) {
            engine?.close()
            engine = null
        }
    }

    /** Answers the page's prompt "voices": an empty value reads the state. */
    fun card(action: String?): String {
        val (what, which) = (action.orEmpty() + ":").split(':')
        when (what) {
            "download" -> files.start()
            "cancel" -> files.cancel()
            "remove" -> { files.remove(); Satellite.background.execute(::close) }
            "look" -> Look.of(which)?.let { Look.choose(context, it) }
            "listen" -> Look.of(which)?.let { sample.speak(context.getString(R.string.look_sample, it.title), it) }
        }
        return files.state().put("licence", VoiceFiles.LICENCE).put("look", Look.chosen(context).id)
            .put("looks", JSONArray(Look.entries.map { JSONObject().put("id", it.id).put("title", it.title).put("says", it.says) })).toString()
    }

    private companion object {
        const val TAG = "Istaryo"
        const val IDLE_MS = 3 * 60_000L
        const val AGAIN_MS = 60_000L
        /** What the engine takes while it speaks, and some to spare. */
        const val NEEDS = 700L shl 20
    }
}
