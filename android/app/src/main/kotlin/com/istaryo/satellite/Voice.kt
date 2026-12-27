package com.istaryo.satellite

import android.content.Context
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Handler
import android.os.Looper
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.math.min
import kotlin.math.sqrt

/** Reads answers aloud: in the voice of the look the person chose where Echo's own voices are downloaded (ADR 0653),
 * else, and for what those cannot read, in Android's. One answer at a time in the whole app: a new one takes the place
 * of any other. Main thread only; [speaking] and [level] may be read from anywhere. */
internal class Voice(private val context: Context) {
    // Lazy, since an Activity makes its Voice before Android gives it a context.
    private val android by lazy { AndroidVoice(context.applicationContext) }
    private val voices by lazy { context.app.voices }
    private var answer: Reading? = null

    /** Called on the main thread when a call, another app or another of Ranyar's voices ended the reading. */
    var cut: () -> Unit = {}

    /** Reads [text], replacing whatever is being read. [done] is called once, on the main thread, when it was read to
     * its end or could not be read at all, and never when it was cut off. */
    fun speak(text: String, done: () -> Unit = {}) = speak(text, Look.chosen(context), done)

    /** Lets the person hear a [look] before they choose it. */
    fun speak(text: String, look: Look, done: () -> Unit = {}) {
        hush()
        add(text, true, look, done)
    }

    /** Adds [text], whole sentences of an answer that is still being written, to what is being read. With [last] the
     * answer is complete, and [done] works as in [speak]; what comes after that begins a new answer. */
    fun more(text: String, last: Boolean, done: () -> Unit = {}) = add(text, last, Look.chosen(context), done)

    private fun add(text: String, last: Boolean, look: Look, done: () -> Unit) {
        if (answer?.complete == true) hush()
        val current = answer ?: begin(look)
        current.add(text)
        if (last) current.end { main.post { if (answer === current) { forget(); done() } } }
    }

    private fun begin(look: Look): Reading {
        now?.voice?.lose()
        // In a call Android refuses: the answer stays on the screen.
        val heard = audio.requestAudioFocus(focus) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        val speaker = Playback()
        val reading = Reading(speaker, android, Locale.getDefault().language, { voices.ready }, look.robot) { piece, language, stopped ->
            voices.say(piece, language, look, stopped)
        }
        now = Now(this, reading)
        answer = reading
        reading.start(heard, speaker::release)
        return reading
    }

    /** Loads the voice, so that the next answer is heard a second or two sooner: for when the person begins to ask. */
    fun prepare() { if (voices.ready) Thread(voices::warm, "istaryo-voice-warm").start() }

    /** Silent at once. What was being read is forgotten, and its `done` is not called. */
    fun hush() {
        val current = answer ?: return
        forget()
        current.stop()
    }

    private fun lose() {
        if (answer == null) return
        hush()
        cut()
    }

    private fun forget() {
        answer = null
        now = null
        audio.abandonAudioFocusRequest(focus)
    }

    /** Silent, and gives back the memory. The voice can be used again. */
    fun close() {
        hush()
        android.close()
        Satellite.background.execute(voices::close)
    }

    private val audio by lazy { context.getSystemService(AudioManager::class.java) }
    private val focus by lazy {
        AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(Speaking.ATTRIBUTES)
            .setOnAudioFocusChangeListener({ change ->
                // A call or another assistant ends it. A short sound over it does not.
                if (change == AudioManager.AUDIOFOCUS_LOSS || change == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) lose()
            }, main).build()
    }

    private class Now(val voice: Voice, val reading: Reading)

    companion object {
        private val main = Handler(Looper.getMainLooper())
        @Volatile private var now: Now? = null

        /** Ranyar reads aloud somewhere, so the wake phrase is not listened for in it. False while an answer that is still being
         * written has nothing more to read. */
        val speaking: Boolean get() = now?.reading?.sounding ?: false

        /** How loud the voice is at this moment, 0 to 1, for a mouth that moves with it; 0 while it is silent. */
        val level: Float get() = now?.reading?.level ?: 0f
    }
}

/** One answer being read. A thread makes the sound of the next pieces while another plays them in order, so that the
 * first is heard while the rest is made. */
internal class Reading(private val own: Mouth<FloatArray>, private val android: Mouth<String>, private val language: String,
    private val ready: () -> Boolean, private val robot: Boolean,
    /** The sound of a piece in a language, or null when Android has to read it. */
    private val make: (String, String, () -> Boolean) -> FloatArray?) {
    private sealed interface Item
    private class Text(val text: String) : Item
    private class Sound(val samples: FloatArray) : Item
    private class End(val done: () -> Unit) : Item

    private val texts = LinkedBlockingQueue<Item>()
    /** Two pieces ahead of the one that plays: enough against a gap, and little to throw away. */
    private val made = LinkedBlockingQueue<Item>(2)
    @Volatile private var stopped = false
    private lateinit var threads: List<Thread>

    /** No more text comes. */
    var complete = false
        private set

    val sounding get() = !stopped && !(own.idle && android.idle)
    val level get() = if (stopped) 0f else maxOf(own.level, android.level)

    /** [heard] false reads nothing and still comes to its end; [over] is called once no thread uses [own] any more. */
    fun start(heard: Boolean = true, over: () -> Unit = {}) {
        val maker = thread("istaryo-voice") { if (heard) make() else skip() }
        val player = thread("istaryo-speaker") { try { play() } finally { over() } }
        threads = listOf(maker, player)
        threads.forEach(Thread::start)
    }

    private fun thread(name: String, work: () -> Unit) = Thread({ try { work() } catch (_: InterruptedException) {} }, name)

    fun add(text: String) { if (text.isNotBlank()) texts += Text(text) }

    /** [done] is called on another thread when all of it was read. */
    fun end(done: () -> Unit) {
        complete = true
        texts += End(done)
    }

    fun stop() {
        stopped = true
        own.stop()
        synchronized(this) { android.stop() }
        threads.forEach(Thread::interrupt)
    }

    private fun skip() {
        while (true) (texts.take() as? End)?.let { return made.put(it) }
    }

    private fun make() {
        var spoken = if (language == "ro") "ro" else "en"
        var first = true
        var offset = 0L
        val pieces = ArrayDeque<String>()
        while (!stopped) {
            if (pieces.isEmpty()) {
                val item = texts.take()
                if (item !is Text) return made.put(item)
                if (!ready()) { made.put(item); continue }
                pieces += Sentences.pieces(item.text, first)
            }
            while (texts.peek() is Text) pieces += Sentences.pieces((texts.remove() as Text).text)
            var piece = pieces.removeFirstOrNull() ?: continue
            val tongue = Sentences.language(piece, spoken)
            if (!first || piece.length < SHORT) while (pieces.isNotEmpty() && Sentences.joins(piece, pieces.first()) &&
                Sentences.language(pieces.first(), spoken) == tongue) piece += " " + pieces.removeFirst()
            val sound = tongue?.let { make(if (it == "ro") Sentences.commas(piece) else piece, it) { stopped } }
            if (stopped) return
            if (sound == null) made.put(Text(piece)) else if (sound.isNotEmpty()) {
                spoken = tongue
                val trimmed = Loudness.trimmed(sound, pause = if (piece.last() in ",;:–—") SHORT_PAUSE else PAUSE)
                if (robot) Supertonic.robot(trimmed, offset)
                offset += trimmed.size
                made.put(Sound(trimmed))
                first = false
            }
        }
    }

    private fun play() {
        while (!stopped) when (val item = made.take()) {
            is Sound -> { finished(android); own.add(item.samples) }
            // Android's voice is there for the next answer too, so nothing may reach it once this one is stopped.
            is Text -> { finished(own); synchronized(this) { if (!stopped) android.add(item.text) } }
            is End -> { finished(own); finished(android); if (!stopped) item.done(); return }
        }
    }

    private fun finished(mouth: Mouth<*>) { while (!stopped && !mouth.idle) TimeUnit.MILLISECONDS.sleep(10) }

    private companion object {
        /** Seconds of silence after a sentence, and after a comma. */
        const val PAUSE = .3
        const val SHORT_PAUSE = .12
        /** A first piece shorter than this would end before the second is made. */
        const val SHORT = 20
    }
}

/** How loud a sound is, 0 to 1, in steps of 20 ms: written as the sound is made, read while it plays.
 * The scale is the one the desktop's avatar moves its mouth by (voice-client.ts). */
internal class Loudness(rate: Int) {
    private val step = rate * STEP_MS / 1000
    private var levels = FloatArray(256)
    private var filled = 0
    private var sum = 0.0
    private var samples = 0

    @Synchronized fun add(sound: FloatArray) = sound.forEach(::add)

    /** 16-bit samples, as Android's voices make them. */
    @Synchronized fun add(pcm: ByteArray) {
        val shorts = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        while (shorts.hasRemaining()) add(shorts.get() / 32768f)
    }

    private fun add(sample: Float) {
        sum += sample * sample
        if (++samples < step) return
        if (filled == levels.size) levels = levels.copyOf(filled * 2)
        levels[filled++] = min(1.0, sqrt(sum / samples) * 7).toFloat()
        sum = 0.0
        samples = 0
    }

    @Synchronized fun at(ms: Long): Float = (ms / STEP_MS).toInt().let { if (it in 0 until filled) levels[it] else 0f }

    companion object {
        private const val STEP_MS = 20
        /** Below this the model's own silence lies, half a second before and after each piece. */
        private const val SILENCE = .003f
        private const val MARGIN = Supertonic.RATE * 3 / 100

        /** [sound] without its silence before and after, and with [pause] seconds of it at the end. */
        fun trimmed(sound: FloatArray, pause: Double): FloatArray {
            val first = sound.indexOfFirst { it > SILENCE || it < -SILENCE }
            if (first < 0) return FloatArray(0)
            val from = maxOf(0, first - MARGIN)
            val to = minOf(sound.size, sound.indexOfLast { it > SILENCE || it < -SILENCE } + MARGIN)
            return sound.copyOfRange(from, to).copyOf(to - from + (pause * Supertonic.RATE).toInt())
        }
    }
}
