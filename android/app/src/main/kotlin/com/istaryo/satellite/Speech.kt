package com.istaryo.satellite

import android.speech.SpeechRecognizer

/** What speech in and out of Ranyar shares. */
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
