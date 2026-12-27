package com.istaryo.satellite

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Log
import kotlin.math.abs
import kotlin.math.sin

/** Something that makes an answer heard, piece after piece. One thread adds; [stop] and the rest may come from any. */
internal interface Mouth<T> {
    /** Plays [piece] after what it still has. */
    fun add(piece: T)
    /** Nothing left to play. */
    val idle: Boolean
    /** How loud it is at this moment, 0 to 1. */
    val level: Float
    /** Silent at once; what it had is forgotten. */
    fun stop()
}

internal object Speaking {
    val ATTRIBUTES: AudioAttributes by lazy {
        AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
    }
}

/** Plays the sound Echo's own voices make, for one answer. */
internal class Playback : Mouth<FloatArray> {
    private val loudness = Loudness(Supertonic.RATE)
    private var track: AudioTrack? = null
    @Volatile private var written = 0L
    @Volatile private var stopped = false
    private var head = 0L
    private var moved = 0L

    @Synchronized private fun open(): AudioTrack? {
        if (stopped) return null
        track?.let { return it }
        val format = AudioFormat.Builder().setSampleRate(Supertonic.RATE).setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
            .setEncoding(AudioFormat.ENCODING_PCM_FLOAT).build()
        val least = AudioTrack.getMinBufferSize(Supertonic.RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_FLOAT)
        return AudioTrack.Builder().setAudioAttributes(Speaking.ATTRIBUTES).setAudioFormat(format)
            .setBufferSizeInBytes(maxOf(least, Supertonic.RATE / 4 * Float.SIZE_BYTES)).build().also { track = it; it.play() }
    }

    override fun add(piece: FloatArray) {
        val track = try { open() } catch (error: RuntimeException) {
            Log.w("Istaryo", "No sound comes out (${error.javaClass.simpleName})")
            null
        } ?: return
        // Android starts a track only once its buffer is full.
        val sound = if (piece.size < track.bufferSizeInFrames) piece.copyOf(track.bufferSizeInFrames) else piece
        loudness.add(sound)
        written += sound.size
        moved = SystemClock.elapsedRealtime()
        var at = 0
        while (at < sound.size && !stopped) {
            val wrote = track.write(sound, at, minOf(CHUNK, sound.size - at), AudioTrack.WRITE_BLOCKING)
            if (wrote <= 0) break
            at += wrote
        }
    }

    @Synchronized private fun played(): Long {
        val now = (track ?: return written).playbackHeadPosition.toLong() and 0xffffffffL
        if (now != head) { head = now; moved = SystemClock.elapsedRealtime() }
        // The sound device is gone or stuck: nobody waits for it for ever.
        return if (now < written && SystemClock.elapsedRealtime() - moved > STUCK_MS) written else now
    }

    override val idle get() = played() >= written
    override val level: Float get() {
        val at = played()
        return if (at >= written) 0f else loudness.at(at * 1000 / Supertonic.RATE)
    }

    /** What is in the buffer is dropped, so it falls silent with the next few milliseconds the device plays. */
    @Synchronized override fun stop() {
        stopped = true
        track?.run { setVolume(0f); pause(); flush() }
    }

    /** On the thread that adds, once it adds no more. */
    @Synchronized fun release() {
        stopped = true
        track?.release()
        track = null
    }

    private companion object {
        const val CHUNK = Supertonic.RATE / 20
        const val STUCK_MS = 2_000L
    }
}

/** Android's own text to speech. */
internal class AndroidVoice(private val context: Context) : Mouth<String> {
    private var engine: TextToSpeech? = null
    private var ready = false
    /** What waits for the engine to start. */
    private val waiting = mutableListOf<Pair<String, String>>()
    /** The pieces not read yet, and the sound of those Android has made. */
    private val open = LinkedHashMap<String, Loudness?>()
    private var count = 0
    private var playing: String? = null
    private var since = 0L

    @Synchronized override fun add(piece: String) {
        for (part in Speech.chunks(piece, TextToSpeech.getMaxSpeechInputLength())) {
            val id = "echo-${++count}"
            open[id] = null
            waiting += id to part
        }
        if (engine == null) start() else if (ready) flush()
    }

    private fun start() {
        lateinit var starting: TextToSpeech
        starting = TextToSpeech(context) { status -> main.post { started(starting, status == TextToSpeech.SUCCESS) } }
        engine = starting
    }

    @Synchronized private fun started(which: TextToSpeech, well: Boolean) {
        if (engine !== which) return
        if (well) {
            ready = true
            which.setAudioAttributes(Speaking.ATTRIBUTES)
            which.setOnUtteranceProgressListener(progress)
            flush()
        } else {
            Log.w("Istaryo", "Android has no voice to read with")
            close()
        }
    }

    private fun flush() {
        for ((id, part) in waiting) if (engine?.speak(part, TextToSpeech.QUEUE_ADD, null, id) != TextToSpeech.SUCCESS) open -= id
        waiting.clear()
    }

    @get:Synchronized override val idle get() = open.isEmpty()
    @get:Synchronized override val level: Float get() {
        val id = playing ?: return 0f
        val ms = SystemClock.elapsedRealtime() - since
        // Without the sound itself, something that moves like speech.
        return open[id]?.at(ms) ?: (abs(sin(ms / 110.0)) * 0.5).toFloat()
    }

    @Synchronized override fun stop() {
        val busy = open.isNotEmpty()
        waiting.clear()
        open.clear()
        playing = null
        if (busy) engine?.stop()
    }

    /** Gives back its memory; the next piece starts it again. */
    @Synchronized fun close() {
        stop()
        engine?.shutdown()
        engine = null
        ready = false
    }

    /** Called on Android's own threads. */
    private val progress = object : UtteranceProgressListener() {
        override fun onBeginSynthesis(id: String, rate: Int, format: Int, channels: Int) = synchronized(this@AndroidVoice) {
            if (id in open && format == AudioFormat.ENCODING_PCM_16BIT) open[id] = Loudness(rate * channels)
        }
        override fun onAudioAvailable(id: String, audio: ByteArray) { synchronized(this@AndroidVoice) { open[id] }?.add(audio) }
        override fun onStart(id: String) = synchronized(this@AndroidVoice) {
            if (id in open) { playing = id; since = SystemClock.elapsedRealtime() }
        }
        override fun onDone(id: String) = over(id)
        override fun onStop(id: String, interrupted: Boolean) = over(id)
        @Deprecated("Android's own", ReplaceWith("")) override fun onError(id: String) = over(id)
        override fun onError(id: String, code: Int) = over(id)
        private fun over(id: String) = synchronized(this@AndroidVoice) {
            open -= id
            if (playing == id) playing = null
        }
    }

    private companion object { val main = Handler(Looper.getMainLooper()) }
}
