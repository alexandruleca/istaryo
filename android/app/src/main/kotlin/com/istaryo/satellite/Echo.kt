package com.istaryo.satellite

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.webkit.JsPromptResult
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts.RequestPermission
import org.json.JSONObject

/** Push-to-talk Echo on the phone: the system's speech recognizer hears one
 * question, the page asks Chat, and text-to-speech reads the answer. There is
 * no wake word: the microphone opens only when the person taps Talk, and
 * closes when they stop speaking. Construct it while the Activity is created. */
internal class Echo(private val activity: ComponentActivity) {
    private var heard: JsPromptResult? = null
    private var recognizer: SpeechRecognizer? = null
    private var voice: TextToSpeech? = null
    private var ready = false
    private val queued = mutableListOf<String>()
    private val microphone = activity.registerForActivityResult(RequestPermission()) { granted ->
        if (heard != null) {
            if (granted) start() else answer("Allow the microphone to talk to Echo.")
        }
    }

    /** Hear one question and answer the page's prompt with {"text"} or {"error"}. */
    fun listen(result: JsPromptResult) {
        if (heard != null) return result.cancel()
        heard = result
        hush()
        if (activity.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) start()
        else microphone.launch(Manifest.permission.RECORD_AUDIO)
    }

    /** Ask the recognizer to stay on the phone first. When the phone has no
     * speech pack for its language, ask once more without that preference. */
    private fun start(offline: Boolean = true) {
        val listener = when {
            SpeechRecognizer.isRecognitionAvailable(activity) -> SpeechRecognizer.createSpeechRecognizer(activity)
            Build.VERSION.SDK_INT >= 31 && SpeechRecognizer.isOnDeviceRecognitionAvailable(activity) ->
                SpeechRecognizer.createOnDeviceSpeechRecognizer(activity)
            else -> return answer("This phone has no speech recognition. Enable a voice input app in its settings.")
        }
        recognizer = listener
        listener.setRecognitionListener(object : RecognitionListener {
            override fun onResults(results: Bundle) {
                val text = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                if (text.isBlank()) answer(Speech.problem(SpeechRecognizer.ERROR_NO_MATCH)) else answer(null, text)
            }
            override fun onError(error: Int) {
                if (!Speech.retryOnline(error, offline)) return answer(Speech.problem(error))
                listener.destroy()
                recognizer = null
                activity.window.decorView.post { if (heard != null) start(offline = false) }
            }
            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onPartialResults(partialResults: Bundle?) {}
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        listener.startListening(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, offline)
            .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1))
    }

    private fun answer(problem: String?, text: String = "") {
        recognizer?.destroy()
        recognizer = null
        val result = heard ?: return
        heard = null
        result.confirm(JSONObject().apply { if (problem != null) put("error", problem) else put("text", text) }.toString())
    }

    /** Read an answer aloud, replacing whatever is being read. */
    fun speak(text: String) {
        queued.clear()
        queued += Speech.chunks(text, TextToSpeech.getMaxSpeechInputLength())
        if (queued.isEmpty()) return
        if (voice == null) voice = TextToSpeech(activity) { status ->
            ready = status == TextToSpeech.SUCCESS
            if (ready) flush() else queued.clear()
        }
        if (ready) flush()
    }

    private fun flush() {
        val voice = voice ?: return
        queued.forEachIndexed { i, part ->
            voice.speak(part, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, "echo-$i")
        }
        queued.clear()
    }

    fun hush() {
        queued.clear()
        voice?.stop()
    }

    /** The Activity left the screen: close the microphone and the voice. */
    fun stop() {
        heard?.cancel()
        heard = null
        recognizer?.destroy()
        recognizer = null
        queued.clear()
        voice?.shutdown()
        voice = null
        ready = false
    }
}

internal object Speech {
    /** Pieces of at most ``limit`` characters, cut after a sentence, a line or a word. */
    fun chunks(text: String, limit: Int): List<String> {
        val parts = mutableListOf<String>()
        var rest = text.trim()
        while (rest.length > limit) {
            val window = rest.substring(0, limit)
            val cut = maxOf(window.lastIndexOf(". "), window.lastIndexOf('\n'), window.lastIndexOf(' '))
                .takeIf { it > 0 }?.plus(1) ?: limit
            parts += rest.substring(0, cut).trim()
            rest = rest.substring(cut).trim()
        }
        if (rest.isNotEmpty()) parts += rest
        return parts.filter { it.isNotEmpty() }
    }

    fun problem(code: Int): String = when (code) {
        SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Echo heard nothing. Try again."
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Allow the microphone to talk to Echo."
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT ->
            "Speech recognition needs the network on this phone."
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "Speech recognition is busy. Try again."
        SpeechRecognizer.ERROR_AUDIO -> "The microphone could not record."
        LANGUAGE_UNAVAILABLE -> "Download this phone's speech pack for its language, or connect to the network, to talk to Echo."
        LANGUAGE_NOT_SUPPORTED -> "Speech recognition on this phone does not support its language."
        else -> "Speech recognition failed (error $code)."
    }

    // SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED and ERROR_LANGUAGE_UNAVAILABLE, added in Android 12.
    private const val LANGUAGE_NOT_SUPPORTED = 12
    private const val LANGUAGE_UNAVAILABLE = 13

    /** An offline attempt that failed for want of a language pack is asked again online. */
    fun retryOnline(code: Int, offline: Boolean): Boolean =
        offline && (code == LANGUAGE_UNAVAILABLE || code == LANGUAGE_NOT_SUPPORTED)
}
