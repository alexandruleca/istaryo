package com.istaryo.satellite

import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/** How the recognizer listens for one turn: on the phone if it can, in segments, and with the words as they come. */
internal data class Turn(val offline: Boolean = true, val segments: Boolean = true, val partial: Boolean = false)

internal interface Hears {
    /** The microphone is open. */
    fun ready() {}
    fun phrase(text: String)
    /** The words of the phrase being said, so far. */
    fun partial(text: String) {}
    /** The turn is over, with a SpeechRecognizer error or without one. */
    fun ended(error: Int?)
}

/** Listens for one turn at a time, on the main thread. [Question] and [Dictation] take one after another. */
internal interface Recognizer {
    /** Only once the turn before it [Hears.ended], or after [close]. */
    fun listen(how: Turn, hears: Hears)
    /** Closes the microphone; the words said so far still come. False when nothing listens. */
    fun finish(): Boolean
    fun close()
}

/** Android's own. It stays connected from one turn to the next, so that little is said unheard between them. */
internal class SystemRecognizer(private val context: Context) : Recognizer {
    private var connected: SpeechRecognizer? = null

    override fun listen(how: Turn, hears: Hears) {
        val recognizer = connected ?: create() ?: return hears.ended(Speech.NO_RECOGNIZER)
        connected = recognizer
        var segments = false
        recognizer.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) = hears.ready()
            override fun onSegmentResults(segmentResults: Bundle) {
                segments = true
                hear(segmentResults)
            }
            override fun onEndOfSegmentedSession() = hears.ended(null)
            override fun onResults(results: Bundle) {
                // Android does not say whether these follow a session's segments, whose words they would repeat.
                if (!segments) hear(results)
                hears.ended(null)
            }
            override fun onError(error: Int) = hears.ended(error)
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onPartialResults(partialResults: Bundle) = words(partialResults).let { if (it.isNotEmpty()) hears.partial(it) }
            override fun onEvent(eventType: Int, params: Bundle?) {}

            private fun hear(results: Bundle) = words(results).let { if (it.isNotEmpty()) hears.phrase(it) }

            private fun words(results: Bundle) =
                results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty().trim()
        })
        recognizer.startListening(request(how))
    }

    override fun finish(): Boolean {
        val recognizer = connected ?: return false
        recognizer.stopListening()
        return true
    }

    override fun close() {
        connected?.destroy()
        connected = null
    }

    private fun create(): SpeechRecognizer? = when {
        SpeechRecognizer.isRecognitionAvailable(context) -> SpeechRecognizer.createSpeechRecognizer(context)
        Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(context) ->
            SpeechRecognizer.createOnDeviceSpeechRecognizer(context)
        else -> null
    }

    private fun request(how: Turn) = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
        .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, how.offline)
        .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, how.partial)
        .apply {
            // From Android 13 a recognizer may hand over each phrase and go on listening until a longer silence.
            // One that does not know it ends at the first pause, as before.
            if (how.segments && Build.VERSION.SDK_INT >= 33) {
                putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION, RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS)
                putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, SILENCE_MS)
            }
        }

    private companion object {
        // A recognizer that takes this silence but not the segments writes each phrase only after it.
        const val SILENCE_MS = 5_000
    }
}
