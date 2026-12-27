package com.istaryo.satellite

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.media.audiofx.AcousticEchoCanceler
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/** A recognizer whose microphone stays open from [open] to [shut], between its turns too. */
internal interface Ears : Recognizer {
    /** It can listen while Echo speaks. */
    val overhears: Boolean
    /** False when the microphone cannot record. */
    fun open(): Boolean
    fun shut()
}

/** A conversation's ears (ADR 0650). From Android 13, Ranyar's own microphone, with Echo's voice taken out of its sound,
 * hands each stretch of speech to Android's recognizer on the device, as [ListenEchoService] does. Where that recognizer or
 * its language is missing, Android's usual one listens with its own microphone, and only when it is the person's turn. */
@SuppressLint("NewApi") // [piped] is false before Android 13.
internal class OpenEars(private val context: Context) : Ears {
    private val usual = SystemRecognizer(context)
    private var piped = Build.VERSION.SDK_INT >= 33 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context)
    private var ear: Ear? = null
    private var recognizer: SpeechRecognizer? = null
    private var hears: Hears? = null
    private var burst: Burst? = null
    // Speech that began before the turn it belongs to: its sound waits in the pipe.
    private var next: Burst? = null

    override val overhears get() = piped && AcousticEchoCanceler.isAvailable()

    override fun open(): Boolean {
        if (!piped || ear != null) return true
        ear = Ear.open(::heard, conversation = true)?.also { it.start() }
        return ear != null
    }

    override fun listen(how: Turn, hears: Hears) {
        // Without a speech pack on the device, the usual recognizer may ask its service.
        if (piped && !how.offline) {
            shut()
            piped = false
        }
        if (!piped) return usual.listen(how, hears)
        this.hears = hears
        hears.ready()
        next?.let {
            next = null
            begin(it)
        }
    }

    /** What [Ear] tells of a stretch of speech. */
    private fun heard(from: Ear, of: Burst, news: Ear.News) {
        if (from !== ear) return free(of)
        when (news) {
            Ear.News.BEGAN -> {
                of.again = true
                if (hears != null && burst == null) begin(of) else {
                    next?.let(::free)
                    next = of
                }
            }
            Ear.News.LONG_ENOUGH -> {}
            Ear.News.ENDED -> main.postDelayed({ over(of, null) }, LAST_WORDS_MS)
            Ear.News.FAILED -> {
                free(of)
                shut()
                hears?.also { hears = null }?.ended(SpeechRecognizer.ERROR_AUDIO)
            }
        }
    }

    private fun begin(of: Burst) {
        burst = of
        val recognizer = recognizer ?: SpeechRecognizer.createOnDeviceSpeechRecognizer(context).also { recognizer = it }
        recognizer.setRecognitionListener(object : RecognitionListener {
            override fun onPartialResults(partialResults: Bundle) = words(partialResults)?.let { hears?.partial(it) } ?: Unit
            override fun onResults(results: Bundle) {
                if (burst !== of) return
                words(results)?.let { hears?.phrase(it) }
                over(of, null)
            }
            override fun onError(error: Int) = over(of, error)
            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onEvent(eventType: Int, params: Bundle?) {}

            private fun words(results: Bundle) = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim()
                ?.takeIf { it.isNotEmpty() && burst === of }
        })
        recognizer.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, of.sound)
            .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, Ear.RATE)
            .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
            .putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, AudioFormat.ENCODING_PCM_16BIT))
    }

    /** That stretch of speech has given all its words. */
    private fun over(of: Burst, error: Int?) {
        if (burst !== of) return
        burst = null
        free(of)
        hears?.also { hears = null }?.ended(error)
    }

    override fun finish(): Boolean {
        if (!piped) return usual.finish()
        return (burst ?: return false).run { close(); true }
    }

    /** The turn is over; the microphone stays open. */
    override fun close() {
        usual.close()
        hears = null
        burst?.let {
            recognizer?.cancel()
            free(it)
        }
        next?.let(::free)
        burst = null
        next = null
    }

    override fun shut() {
        close()
        ear?.close()
        ear = null
        recognizer?.destroy()
        recognizer = null
    }

    private fun free(of: Burst) {
        of.close()
        // A recognizer still being started has yet to take its own copy of this end.
        main.postDelayed(of::free, FREE_MS)
    }

    private companion object {
        const val LAST_WORDS_MS = 2_500L
        const val FREE_MS = 5_000L
        val main = Handler(Looper.getMainLooper())
    }
}
