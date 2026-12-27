package com.istaryo.satellite

import android.content.Context
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener

/** Reads answers aloud with Android's text to speech. Main thread only. */
internal class Voice(private val context: Context) {
    private var engine: TextToSpeech? = null
    private var ready = false
    private val queued = mutableListOf<String>()

    /** Read [text], replacing whatever is being read. */
    fun speak(text: String) {
        queued.clear()
        queued += Speech.chunks(text, TextToSpeech.getMaxSpeechInputLength())
        if (queued.isEmpty()) return
        if (engine == null) engine = TextToSpeech(context) { status ->
            ready = status == TextToSpeech.SUCCESS
            engine?.setOnUtteranceProgressListener(progress)
            if (ready) flush() else queued.clear()
        }
        if (ready) flush()
    }

    private fun flush() {
        val engine = engine ?: return
        val last = queued.lastIndex
        queued.forEachIndexed { i, part ->
            engine.speak(part, if (i == 0) TextToSpeech.QUEUE_FLUSH else TextToSpeech.QUEUE_ADD, null, if (i == last) LAST else "echo-$i")
        }
        queued.clear()
    }

    fun hush() {
        queued.clear()
        engine?.stop()
    }

    fun close() {
        queued.clear()
        engine?.shutdown()
        engine = null
        ready = false
        speaking = false
    }

    private val progress = object : UtteranceProgressListener() {
        override fun onStart(id: String) { speaking = true }
        override fun onDone(id: String) { if (id == LAST) speaking = false }
        override fun onStop(id: String, interrupted: Boolean) { speaking = false }
        @Deprecated("Android's own", ReplaceWith("")) override fun onError(id: String) { speaking = false }
    }

    companion object {
        private const val LAST = "echo-last"

        /** Ranyar reads aloud somewhere, so "Listen Echo" does not listen to it. */
        @Volatile var speaking = false
            private set
    }
}
