package com.istaryo.satellite

import android.speech.SpeechRecognizer
import org.json.JSONObject

/** Dictation like a voice recorder (ADR 0628): it listens through pauses until the person stops it, and hands the
 * page each phrase as it is heard. Android's recognizer ends at a pause, so each turn of it that ends starts the next.
 * The page starts it with a token, which every event names. Every call belongs to the main thread. */
internal class Dictation(
    private val recognizer: Recognizer,
    /** Asks for the microphone, when the app may not use it yet. */
    private val allow: ((Boolean) -> Unit) -> Unit,
    private val later: (Long, () -> Unit) -> Unit,
    private val now: () -> Long,
    /** Keeps the screen on. */
    private val awake: (Boolean) -> Unit,
    private val deliver: (String) -> Unit,
) {
    private enum class State { IDLE, STARTING, LISTENING, FINISHING }

    private var state = State.IDLE
    private var token = ""
    private var how = Turn()
    // Counted up when a turn ends or another starts: what comes late from an earlier one is not heard.
    private var turn = 0
    private var phrases = 0
    private var troubles = 0
    private var opened = false
    private var reason: String? = null

    /** It has the microphone, or is about to: Echo and recordings are refused. */
    val active get() = state == State.STARTING || state == State.LISTENING

    /** Listens for the page that asked under [token], or tells it the [refusal]. An earlier dictation ends first. */
    fun start(token: String, refusal: String? = null) {
        end(null)
        this.token = token
        state = State.STARTING
        how = Turn()
        troubles = 0
        opened = false
        reason = null
        if (refusal != null) return end(refusal)
        stayAwake()
        allow { granted ->
            if (this.token != token || state != State.STARTING) return@allow
            if (granted) listen() else end(Speech.problem(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS, PURPOSE))
        }
    }

    private fun listen() {
        val mine = ++turn
        val since = now()
        var heard = false
        state = State.LISTENING
        recognizer.listen(how, object : Hears {
            override fun ready() {
                if (mine != turn || opened) return
                opened = true
                tell { put("listening", true) }
            }
            override fun phrase(text: String) {
                if (mine != turn) return
                heard = true
                stayAwake()
                tell { put("text", text) }
            }
            override fun ended(error: Int?) {
                if (mine != turn) return
                turn++
                next(error, heard, now() - since)
            }
        })
    }

    /** After a pause the next turn starts at once. An error, or a turn too short to be a pause, gets a few tries. */
    private fun next(error: Int?, heard: Boolean, lasted: Long) {
        val pause = error == null || error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
        val problem = if (pause) null else Speech.problem(error!!, PURPOSE)
        if (state == State.FINISHING) return end(problem)
        if (heard || (pause && lasted >= SHORT_MS)) troubles = 0
        if (pause && (heard || lasted >= SHORT_MS)) return listen()
        recognizer.close()
        if (error != null && Speech.retryOnline(error, how.offline)) {
            how = how.copy(offline = false)
            return again(0)
        }
        if (error != null && error in FINAL) return end(problem)
        if (++troubles > TRIES) return end(problem ?: "The microphone hears nothing. Try again.")
        // It may be the segmented session that this recognizer does not take.
        if (troubles == TRIES) how = how.copy(segments = false)
        again(RETRY_MS * troubles)
    }

    private fun again(ms: Long) {
        val mine = turn
        later(ms) { if (mine == turn && state == State.LISTENING) listen() }
    }

    /** The person's Stop, or [why] it stops by itself. The microphone closes, and the words said so far still come. */
    fun stop(token: String = this.token, why: String? = null) {
        if (token != this.token || !active) return
        reason = why
        // Before the first turn and between two there is nothing to wait for.
        if (state == State.STARTING || !recognizer.finish()) return end(null)
        state = State.FINISHING
        val mine = turn
        later(FINISH_MS) { if (mine == turn && state == State.FINISHING) end("Android did not send the last words. Check the end of your text.") }
    }

    /** The page leaves the screen: the microphone closes at once, without the words of an unfinished phrase. */
    fun close(why: String) {
        if (active) reason = why
        end(null)
    }

    private fun end(problem: String?) {
        if (state == State.IDLE) return
        state = State.IDLE
        turn++
        phrases++
        recognizer.close()
        awake(false)
        tell { put("ended", true).put("error", problem ?: reason ?: JSONObject.NULL) }
    }

    /** The screen stays on through pauses. After a long silence Android's own timeout counts again, so a dictation
     * the person forgot ends with the screen, which locks Ranyar. */
    private fun stayAwake() {
        val mine = ++phrases
        awake(true)
        later(AWAKE_MS) { if (mine == phrases) awake(false) }
    }

    /** `AndroidDictate` in satellite/dictate.tsx listens for this event. The words travel as quoted JSON, never as code. */
    private fun tell(detail: JSONObject.() -> Unit) =
        deliver("dispatchEvent(new CustomEvent('ranyar-dictation',{detail:${JSONObject().put("token", token).apply(detail)}}))")

    companion object {
        const val AWAKE_MS = 10 * 60_000L
        const val FINISH_MS = 8_000L
        const val RETRY_MS = 300L
        const val TRIES = 3
        /** A recognizer that ends sooner than this without a word did not listen. */
        const val SHORT_MS = 1_000L
        private const val PURPOSE = "dictate"
        // Another try cannot help.
        private val FINAL = setOf(SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS, Speech.NO_RECOGNIZER,
            Speech.TOO_MANY_REQUESTS, Speech.LANGUAGE_NOT_SUPPORTED, Speech.LANGUAGE_UNAVAILABLE)
    }
}
