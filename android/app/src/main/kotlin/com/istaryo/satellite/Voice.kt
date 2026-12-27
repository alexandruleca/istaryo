package com.istaryo.satellite

import android.content.Context
import android.media.AudioFormat
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/** Reads answers aloud with Android's text to speech. One answer at a time in the whole app: a new one takes the
 * place of any other. Main thread only; [speaking] and [level] may be read from anywhere. */
internal class Voice(private val context: Context) {
    private val main = Handler(Looper.getMainLooper())
    private var engine: TextToSpeech? = null
    private var ready = false
    private var answer: Answer? = null
    /** What waits for Android's voice to start. */
    private val waiting = mutableListOf<String>()

    /** Reads [text], replacing whatever is being read. [done] is called once, on the main thread, when it was read to
     * its end or could not be read at all, and never when it was cut off. */
    fun speak(text: String, done: () -> Unit = {}) {
        hush()
        more(text, last = true, done)
    }

    /** Adds [text], whole sentences of an answer that is still being written, to what is being read. With [last] the
     * answer is complete, and [done] works as in [speak]; what comes after that begins a new answer. */
    fun more(text: String, last: Boolean, done: () -> Unit = {}) {
        if (answer?.complete == true) hush()
        val current = answer ?: Answer().also {
            reader?.hush()
            reader = this
            answer = it
            now = it
        }
        val pieces = Speech.chunks(text, TextToSpeech.getMaxSpeechInputLength())
        current.add(pieces.size)
        if (last) current.end(done)
        if (current.over) main.post { finish(current) }  // All of it was read before its end came.
        waiting += pieces
        if (waiting.isEmpty()) return
        if (engine == null) start() else if (ready) flush()
    }

    private fun start() {
        lateinit var starting: TextToSpeech
        starting = TextToSpeech(context) { status ->
            main.post {
                if (engine !== starting) return@post
                ready = status == TextToSpeech.SUCCESS
                if (ready) {
                    starting.setOnUtteranceProgressListener(progress)
                    flush()
                } else {
                    engine = null
                    starting.shutdown()
                    val unread = waiting.size
                    waiting.clear()
                    repeat(unread) { read(answer) }
                }
            }
        }
        engine = starting
    }

    private fun flush() {
        val current = answer
        val pieces = waiting.toList()
        waiting.clear()
        for (piece in pieces) {
            val id = "${current?.id}/${++count}"
            if (engine?.speak(piece, TextToSpeech.QUEUE_ADD, null, id) != TextToSpeech.SUCCESS) main.post { read(current) }
        }
    }

    /** One more piece of [of] is behind us. */
    private fun read(of: Answer?) {
        if (of == null || of !== answer) return
        if (of.read()) {
            speaking = false
            sound = null
        }
        finish(of)
    }

    private fun finish(of: Answer) {
        if (of !== answer || !of.over) return
        forget()
        of.done()
    }

    /** Silent at once. What was being read is forgotten, and its `done` is not called. */
    fun hush() {
        if (answer == null) return
        forget()
        engine?.stop()
    }

    private fun forget() {
        waiting.clear()
        answer = null
        reader = null
        now = null
        speaking = false
        sound = null
    }

    /** Silent, and gives back the memory. The voice can be used again. */
    fun close() {
        hush()
        engine?.shutdown()
        engine = null
        ready = false
    }

    /** Called on Android's own threads. */
    private val progress = object : UtteranceProgressListener() {
        private val sounds = java.util.concurrent.ConcurrentHashMap<String, Loudness>()
        private fun of(id: String) = now?.takeIf { id.startsWith("${it.id}/") }
        override fun onBeginSynthesis(id: String, rate: Int, format: Int, channels: Int) {
            if (of(id) != null && format == AudioFormat.ENCODING_PCM_16BIT) sounds[id] = Loudness(rate * channels)
        }
        override fun onAudioAvailable(id: String, audio: ByteArray) { sounds[id]?.add(audio) }
        override fun onStart(id: String) {
            if (of(id) == null) return
            sound = Sound(sounds[id], SystemClock.elapsedRealtime())
            speaking = true
        }
        override fun onDone(id: String) = over(id)
        override fun onStop(id: String, interrupted: Boolean) = over(id)
        @Deprecated("Android's own", ReplaceWith("")) override fun onError(id: String) = over(id)
        override fun onError(id: String, code: Int) = over(id)
        private fun over(id: String) {
            sounds.remove(id)
            val current = of(id) ?: return
            main.post { read(current) }
        }
    }

    /** What plays since [from], and how loud it is; null when Android did not hand the sound over. */
    private class Sound(private val loudness: Loudness?, private val from: Long) {
        fun level(): Float {
            val ms = SystemClock.elapsedRealtime() - from
            return loudness?.at(ms) ?: (abs(sin(ms / 110.0)) * 0.5).toFloat()
        }
    }

    companion object {
        private var reader: Voice? = null
        private var count = 0
        @Volatile private var now: Answer? = null
        @Volatile private var sound: Sound? = null

        /** Ranyar reads aloud somewhere, so "Hey Echo" does not listen to it. */
        @Volatile var speaking = false
            private set

        /** How loud the voice is at this moment, 0 to 1, for a mouth that moves with it; 0 while it is silent. */
        val level: Float get() = sound?.level() ?: 0f
    }
}

/** An answer being read: how much of it is still unread, and what to call at its end. */
internal class Answer {
    val id = ++count
    private var unread = 0
    private var end: (() -> Unit)? = null

    /** No more text comes. */
    val complete get() = end != null
    val over get() = complete && unread == 0

    fun add(pieces: Int) { unread += pieces }
    fun end(done: () -> Unit) { end = done }

    /** One piece was read; true when nothing is left for now. */
    fun read(): Boolean = --unread == 0
    fun done() { end?.invoke() }

    private companion object { var count = 0 }
}

/** How loud a sound is, 0 to 1, in steps of 20 ms: written as the sound is made, read while it plays.
 * The scale is the one the desktop's avatar moves its mouth by (voice-client.ts). */
internal class Loudness(rate: Int) {
    private val step = rate * STEP_MS / 1000
    private var levels = FloatArray(256)
    private var filled = 0
    private var sum = 0.0
    private var samples = 0

    @Synchronized fun add(sample: Float) {
        sum += sample * sample
        if (++samples < step) return
        if (filled == levels.size) levels = levels.copyOf(filled * 2)
        levels[filled++] = min(1.0, sqrt(sum / samples) * 7).toFloat()
        sum = 0.0
        samples = 0
    }

    /** 16-bit samples, as Android's voices make them. */
    fun add(pcm: ByteArray) {
        val shorts = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        while (shorts.hasRemaining()) add(shorts.get() / 32768f)
    }

    @Synchronized fun at(ms: Long): Float = (ms / STEP_MS).toInt().let { if (it in 0 until filled) levels[it] else 0f }

    private companion object { const val STEP_MS = 20 }
}
