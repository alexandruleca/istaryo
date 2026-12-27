package com.istaryo.satellite

import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.webkit.JsPromptResult
import androidx.activity.ComponentActivity
import org.json.JSONObject

/** Push-to-talk Echo on the phone: the system's speech recognizer hears one
 * question, the page asks Chat, and text-to-speech reads the answer. What it
 * hears about the person's lights is done here instead (ADR 0633). There is
 * no wake word: the microphone opens only when the person taps Talk, and
 * closes when they stop speaking. */
internal class Echo(private val activity: ComponentActivity, private val microphone: Microphone, private val lights: () -> Lights) {
    private var heard: JsPromptResult? = null
    private val recognizer = SystemRecognizer(activity)
    private var voice: TextToSpeech? = null
    private var ready = false
    private val queued = mutableListOf<String>()

    /** Hear one question and answer the page's prompt with {"text"} or {"error"}; {"said"} beside
     * the text is Echo's own answer, about the lights, and then there is nothing to ask Chat. */
    fun listen(result: JsPromptResult) {
        if (heard != null) return result.cancel()
        heard = result
        hush()
        microphone.use { granted ->
            if (heard !== result) return@use
            if (granted) start() else answer("Allow the microphone to talk to Echo.")
        }
    }

    /** Ask the recognizer to stay on the phone first. When the phone has no
     * speech pack for its language, ask once more without that preference. */
    private fun start(offline: Boolean = true): Unit = recognizer.listen(Turn(offline, segments = false), object : Hears {
        private var caught = false
        override fun phrase(text: String) {
            val result = heard ?: return
            caught = true
            recognizer.close()
            lights().hear(text) { said -> if (heard === result) answer(null, text, said) }
        }
        override fun ended(error: Int?) {
            if (caught) return  // The phrase answers by itself, once the lights have been asked.
            if (error == null) return answer(Speech.problem(SpeechRecognizer.ERROR_NO_MATCH))
            if (!Speech.retryOnline(error, offline)) return answer(Speech.problem(error))
            recognizer.close()
            activity.window.decorView.post { if (heard != null) start(offline = false) }
        }
    })

    /** Answers once: what the turn says after its phrase finds no prompt that waits. */
    private fun answer(problem: String?, text: String = "", said: String? = null) {
        recognizer.close()
        val result = heard ?: return
        heard = null
        result.confirm(JSONObject().apply { if (problem != null) put("error", problem) else put("text", text).put("said", said) }.toString())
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
        recognizer.close()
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

    /** What [code] means to a person who wants to [purpose]. */
    fun problem(code: Int, purpose: String = "talk to Echo"): String = when (code) {
        NO_RECOGNIZER -> "This phone has no speech recognition. Enable a voice input app in its settings."
        SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Echo heard nothing. Try again."
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Allow the microphone to $purpose."
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT ->
            "Speech recognition needs the network on this phone."
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY, TOO_MANY_REQUESTS -> "Speech recognition is busy. Try again."
        SpeechRecognizer.ERROR_AUDIO -> "The microphone could not record."
        LANGUAGE_UNAVAILABLE -> "Download this phone's speech pack for its language, or connect to the network, to $purpose."
        LANGUAGE_NOT_SUPPORTED -> "Speech recognition on this phone does not support its language."
        else -> "Speech recognition failed (error $code)."
    }

    /** Not one of Android's errors: there is no recognizer to report one. */
    const val NO_RECOGNIZER = -1
    // SpeechRecognizer's ERROR_TOO_MANY_REQUESTS, ERROR_LANGUAGE_NOT_SUPPORTED and ERROR_LANGUAGE_UNAVAILABLE, added in Android 12.
    const val TOO_MANY_REQUESTS = 10
    const val LANGUAGE_NOT_SUPPORTED = 12
    const val LANGUAGE_UNAVAILABLE = 13

    /** An offline attempt that failed for want of a language pack is asked again online. */
    fun retryOnline(code: Int, offline: Boolean): Boolean =
        offline && (code == LANGUAGE_UNAVAILABLE || code == LANGUAGE_NOT_SUPPORTED)
}
