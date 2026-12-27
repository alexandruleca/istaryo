package com.istaryo.satellite

import android.annotation.SuppressLint
import android.app.ActivityManager
import android.content.Context
import android.net.LocalSocket
import android.net.LocalSocketAddress
import android.os.SystemClock
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

/** The files of the model on this device. */
internal object ModelFiles {
    const val TITLE = "Qwen3.5 2B"
    /** Answers Chat (ADR 0646). */
    val CHAT = pinned("Qwen3.5-2B-Q4_0.gguf", "unsloth/Qwen3.5-2B-GGUF/resolve/f6d5376be1edb4d416d56da11e5397a961aca8ae",
        1_214_873_856L, "cd70221bebaee0503e0f6717e174250cd7825aa88438b3aabec9ad55731d9bb1")
    /** Finds the older parts of a long chat that fit a question (ADR 0648). */
    val SEARCH = pinned("granite-embedding-97M-multilingual-r2-Q8_0.gguf",
        "mykor/granite-embedding-97m-multilingual-r2-GGUF/resolve/45ce642d3fab2033d167ec09641a159010f7d9d9",
        115_061_088L, "25155b89638e501ac33495fa278d551d7545e1e2f62722a499bba1f064c080f2")

    private fun pinned(file: String, from: String, bytes: Long, sha256: String) =
        PinnedFile(file, "https://huggingface.co/$from/$file", bytes, sha256)
}

/** How much text the model can hold at once, in tokens of about four letters, and the memory that takes. */
internal object ModelWindow {
    val SIZES = listOf(8_192, 32_768, 65_536, 131_072, 262_144)
    /** What Android and the other apps keep. A tablet that ran out of memory stopped and restarted (ADR 0646). */
    const val SPARE_MB = 2_500
    /** Less than this left while the model works, and it is stopped at once. */
    const val STOP_MB = 1_200
    /** What the small model that searches a long chat takes beside it. */
    const val SEARCH_MB = 400
    /** The model with what it computes in, then its memory of the text: 12 KB a token. */
    private const val MODEL_MB = 2_600

    fun needs(window: Int): Int = MODEL_MB + window / 1024 * 12

    /** The largest window that fits in the memory that is free, or null when not even the smallest does. */
    fun largest(freeMb: Int): Int? = SIZES.lastOrNull { needs(it) + SPARE_MB <= freeMb }

    /** The smallest window that holds [tokens], so that a short chat starts fast and takes little memory. */
    fun holding(tokens: Int): Int? = SIZES.firstOrNull { it >= tokens }

    /** The engine's settings for [window]. Up to 64k tokens the AI chip keeps its memory of the text itself;
     * beyond that it runs out of its own, so the text's memory stays with the processor, which writes slower. */
    fun arguments(window: Int, chip: Boolean): List<String> = when {
        !chip -> listOf("-dev", "none", "-ngl", "0")
        window <= CHIP_WINDOW -> listOf("-dev", "HTP0,HTP1", "-ngl", "99")
        else -> listOf("-dev", "HTP0", "-ngl", "99", "-nkvo", "-fa", "on", "-ub", "256")
    } + listOf("-c", "$window")

    const val CHIP_WINDOW = 65_536
}

/** Whether the processor knows the instructions the engine is built with; one that does not would stop it. */
internal object ModelProcessor {
    private val NEEDED = listOf("atomics", "asimdhp", "asimddp", "i8mm", "bf16")
    fun fits(cpuinfo: String): Boolean {
        val features = cpuinfo.lineSequence().firstOrNull { it.startsWith("Features") }?.substringAfter(':')?.trim()?.split(' ').orEmpty()
        return NEEDED.all { it in features }
    }
}

/** The model that answers Chat on this device while no laptop is reachable (ADR 0646): off until the person
 * downloads it. The engine is a program of its own, on a socket in Ranyar's private folder, so that its memory
 * comes back when it stops and its faults stay outside the app. Python asks through [state], [open] and [close]. */
@SuppressLint("UseKtx") // The app does not depend on core-ktx for its edit { } helper.
class LocalModel internal constructor(private val context: Context) {
    private val prefs = context.getSharedPreferences("model", Context.MODE_PRIVATE)
    internal val files = OptionalDownload(context, "model", "the model", listOf(ModelFiles.CHAT, ModelFiles.SEARCH)) {
        prefs.edit().remove(NO_CHIP).apply()
    }
    private val socket = File(context.filesDir, "model.sock")
    private val searchSocket = File(context.filesDir, "search.sock")
    private val program = File(context.applicationInfo.nativeLibraryDir, "libllama-server.so")

    private var process: Process? = null
    private var window = 0
    private var search: Process? = null
    @Volatile private var used = 0L
    @Volatile private var searched = 0L
    @Volatile private var stoppedForMemory = false

    /** Told whether the model works on a turn: a full window takes minutes to read, and the screen must stay on. */
    @Volatile internal var working: (Boolean) -> Unit = {}

    /** Whether this build and this processor can run it at all. */
    private val able by lazy {
        program.canExecute() && File(VENDOR, "libOpenCL.so").isFile &&
            runCatching { ModelProcessor.fits(File("/proc/cpuinfo").readText()) }.getOrDefault(false)
    }

    private fun freeMb(): Int = ActivityManager.MemoryInfo()
        .also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }.let { (it.availMem shr 20).toInt() }

    /** What the page and Python show: {"able","title","bytes","installed","downloading","kept","first","window","error"}. */
    fun state(): String = files.state().put("able", able).put("title", ModelFiles.TITLE).put("first", prefs.getBoolean(FIRST, true))
        // What it already holds comes back when a larger window opens.
        .put("window", ModelWindow.largest(freeMb() + held()) ?: 0).toString()

    @Synchronized private fun held() = if (process?.isAlive == true) ModelWindow.needs(window) else 0

    /** The tokens the running engine has room for, 0 when none runs. */
    @Synchronized fun window(): Int = if (process?.isAlive == true) window else 0

    /** Answers the page's prompt "model": an empty value reads the state. */
    internal fun card(action: String?): String {
        when (action) {
            "download" -> if (able) files.start()
            "cancel" -> files.cancel()
            "remove" -> { files.cancel(); close(); files.remove() }
            "first", "last" -> prefs.edit().putBoolean(FIRST, action == "first").apply()
        }
        return state()
    }

    /** Starts the engine with room for [tokens], or leaves it running when it has that room, and returns
     * {"socket","window"}. Blocks for some seconds; what it throws is written for the person. */
    @Synchronized fun open(tokens: Int): String {
        check(able && files.installed) { "The model is not on this device." }
        if (process?.isAlive != true || window < tokens) {
            val next = ModelWindow.holding(tokens) ?: error("This chat is longer than the model can hold at once. Start a new chat, or attach less.")
            close()
            // The memory of the engine that just stopped takes a moment to come back.
            val until = SystemClock.elapsedRealtime() + MEMORY_WAIT_MS
            while (freeMb() < ModelWindow.needs(next) + ModelWindow.SPARE_MB) {
                check(SystemClock.elapsedRealtime() < until) {
                    val fits = ModelWindow.largest(freeMb())
                    if (fits == null) "Too little memory is free for the model. Close other apps, then ask again."
                    else "This chat needs more memory than is free. Close other apps, start a new chat, or attach less."
                }
                Thread.sleep(250)
            }
            start(next)
        }
        used = SystemClock.elapsedRealtime()
        working(true)
        return JSONObject().put("socket", socket.path).put("window", window).toString()
    }

    private fun start(next: Int) {
        val chip = !prefs.getBoolean(NO_CHIP, false)
        if (chip && launch(next, true)) return
        check(!stoppedForMemory) { LOW_MEMORY }
        check(launch(next, false)) { if (stoppedForMemory) LOW_MEMORY else "The model could not start on this device." }
        // Not every processor has an AI chip the engine knows: do not try it again until the next download.
        if (chip) prefs.edit().putBoolean(NO_CHIP, true).apply()
    }

    private fun launch(next: Int, chip: Boolean): Boolean {
        stoppedForMemory = false
        val engine = spawn(ModelFiles.CHAT, socket, listOf("-np", "1", "-t", "6", "--jinja") + ModelWindow.arguments(next, chip))
        process = engine
        window = next
        used = SystemClock.elapsedRealtime()
        watch(engine)
        val words = Words(engine)
        if (ready(engine, socket)) {
            words.started()
            Log.i(TAG, "The model started with $next tokens${if (chip) " on the AI chip" else ""}")
            return true
        }
        close()
        Log.w(TAG, "The model did not start${if (chip) " on the AI chip" else ""}: ${words.last()}")
        return false
    }

    /** Starts the small model that turns text into vectors, beside the engine, or leaves it running, and returns its
     * socket. It runs on the processor and stops with the engine, or once a chat has not needed it for a while. */
    @Synchronized fun search(): String {
        val engine = process
        check(engine?.isAlive == true) { "The model does not run." }
        searched = SystemClock.elapsedRealtime()
        if (search?.isAlive == true) return searchSocket.path
        check(freeMb() > ModelWindow.STOP_MB + ModelWindow.SEARCH_MB) { "Too little memory is free to search this chat." }
        val started = spawn(ModelFiles.SEARCH, searchSocket, listOf("--embedding", "--pooling", "cls", "-dev", "none", "-ngl", "0",
            "-t", "4", "-np", "4", "-c", "8192", "-b", "2048", "-ub", "2048"))
        search = started
        val words = Words(started)
        Thread({
            while (started.isAlive && engine.isAlive && SystemClock.elapsedRealtime() - searched < SEARCH_IDLE_MS) Thread.sleep(500)
            started.destroyForcibly()
        }, "search-watch").apply { isDaemon = true }.start()
        check(ready(started, searchSocket)) { started.destroyForcibly(); "The search model did not start: ${words.last()}" }
        words.started()
        return searchSocket.path
    }

    private fun spawn(model: PinnedFile, on: File, arguments: List<String>): Process {
        on.delete()
        val libraries = context.applicationInfo.nativeLibraryDir
        return ProcessBuilder(listOf(program.path, "-m", files.file(model).path, "--host", on.path, "--no-ui", "-fit", "off",
            // It keeps no earlier prompts in memory: a chat it no longer holds is read again.
            "--cache-ram", "0") + arguments).redirectErrorStream(true).apply {
            // The engine links to the device's OpenCL library, though it draws on it for nothing here.
            environment()["LD_LIBRARY_PATH"] = "$libraries:$VENDOR"
            environment()["ADSP_LIBRARY_PATH"] = libraries
            environment()["GGML_HEXAGON_NDEV"] = "2"
        }.start()
    }

    private fun ready(program: Process, on: File): Boolean {
        val until = SystemClock.elapsedRealtime() + START_MS
        while (program.isAlive && SystemClock.elapsedRealtime() < until) {
            if (healthy(on)) return true
            Thread.sleep(50)
        }
        return false
    }

    /** Reads what the engine prints, which would otherwise fill its pipe and stop it. Only the last line before
     * it started is kept, to say why it did not; nothing it prints about a chat is. */
    private class Words(engine: Process) {
        @Volatile private var started = false
        @Volatile private var line = ""
        private val reader = Thread({
            runCatching { engine.inputStream.bufferedReader().forEachLine { if (!started && it.isNotBlank()) line = it.take(300) } }
        }, "model-words").apply { isDaemon = true; start() }

        fun started() { started = true; line = "" }
        fun last(): String { reader.join(500); return line }
    }

    /** Stops the engine when memory runs low, before Android has to, and when nobody asked for a while. */
    private fun watch(engine: Process) {
        Thread({
            while (engine.isAlive) {
                val idle = SystemClock.elapsedRealtime() - used > IDLE_MS
                if (freeMb() < ModelWindow.STOP_MB) {
                    stoppedForMemory = true
                    Log.w(TAG, "The model stopped: memory ran low")
                    engine.destroyForcibly()
                } else if (idle) engine.destroyForcibly()
                Thread.sleep(200)
            }
        }, "model-watch").apply { isDaemon = true }.start()
    }

    /** Python says it still reads an answer, so that a long one does not count as idle. */
    fun touch() { used = SystemClock.elapsedRealtime() }

    /** The turn is over, whatever became of it. */
    fun rest() = working(false)

    /** Why an answer broke off, when it was for memory. */
    fun trouble(): String? = if (stoppedForMemory) LOW_MEMORY else null

    private fun healthy(on: File): Boolean = runCatching {
        LocalSocket().use {
            it.connect(LocalSocketAddress(on.path, LocalSocketAddress.Namespace.FILESYSTEM))
            it.outputStream.apply { write("GET /health HTTP/1.1\r\nHost: model\r\nConnection: close\r\n\r\n".toByteArray()); flush() }
            it.inputStream.readBytes().decodeToString().startsWith("HTTP/1.1 200")
        }
    }.getOrDefault(false)

    /** Frees its memory: Chat closed, or Android asked for memory back. */
    @Synchronized fun close() {
        for (running in listOfNotNull(search, process)) {
            running.destroyForcibly()
            running.waitFor(5, TimeUnit.SECONDS)
        }
        search = null
        process = null
        window = 0
        socket.delete()
        searchSocket.delete()
    }

    internal companion object {
        const val TAG = "Istaryo"
        private const val VENDOR = "/vendor/lib64"
        private const val FIRST = "first"
        private const val NO_CHIP = "no-chip"
        private const val LOW_MEMORY = "The model stopped because memory ran low. Close other apps, then ask again."
        private const val START_MS = 60_000L
        private const val MEMORY_WAIT_MS = 5_000L
        private const val IDLE_MS = 5 * 60_000L
        private const val SEARCH_IDLE_MS = 60_000L
    }
}
