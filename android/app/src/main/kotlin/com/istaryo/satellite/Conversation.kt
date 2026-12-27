package com.istaryo.satellite

import android.speech.SpeechRecognizer
import org.json.JSONObject

/** Who reads the answers aloud: [Voice], or a test's. */
internal interface Speaks {
    val level: Float
    /** Called when a call, another app or another answer ended the reading. */
    var cut: () -> Unit
    fun more(text: String, last: Boolean, done: () -> Unit)
    fun hush()
}

/** This voice, as a conversation uses it. */
internal fun Voice.speaks() = object : Speaks {
    override val level get() = Voice.level
    override var cut by this@speaks::cut
    override fun more(text: String, last: Boolean, done: () -> Unit) = this@speaks.more(text, last, done)
    override fun hush() = this@speaks.hush()
}

/** A spoken conversation in Chat (ADR 0650) or over another app (ADR 0652): the person speaks, the page has Chat answer, Echo reads the answer aloud
 * and listens again, until the person ends it. What is said about the lights is done here (ADR 0645). While Echo thinks
 * or speaks, the person's own words stop it, when the device can take Echo's voice out of the microphone's sound.
 * The page starts it under a token, which every event names. Main thread only. */
internal class Conversation(
    private val ears: Ears,
    private val voice: Speaks,
    /** Does what is said about the home. It asks the function before it changes anything, and leaves it at false. */
    private val lights: (String, () -> Boolean, (String?) -> Unit) -> Unit,
    private val later: (Long, () -> Unit) -> Unit,
    now: () -> Long,
    /** Keeps the screen on. */
    private val awake: (Boolean) -> Unit,
    private val deliver: (String) -> Unit,
    /** Nobody speaks for this long: the microphone closes. */
    private val quiet: Long = QUIET_MS,
) {
    /** RESTING: nobody spoke for a while, and the microphone is closed until a tap. */
    private enum class State { OFF, LISTENING, THINKING, SPEAKING, RESTING }

    private val question = Question(ears, later, now)
    private var state = State.OFF
    private var token = ""
    var muted = false
        private set
    // The question being answered, and its number: what the page still sends of an earlier answer is not read.
    private var asked = ""
    private var number = 0
    // The beginning of a question that the person went on with before Echo had answered.
    private var begun = ""
    // What was asked is done, or is being done now: more words do not have it done again.
    private var acted = false
    // The words Echo reads now: the microphone may still hear some of them.
    private var own = emptySet<String>()
    private var silence = 0

    init { voice.cut = { if (state == State.SPEAKING) tap() } }

    /** Dictation and recordings are refused meanwhile. */
    val active get() = state != State.OFF

    /** [first] was asked aloud before the page could listen, and [said] is what Echo did about it already. */
    fun start(token: String, first: String? = null, said: String? = null) {
        end(null)
        this.token = token
        muted = false
        begun = ""
        own = emptySet()
        turnToPerson()
        if (first != null) heard(first, said)
    }

    /** A question that the person did not ask just now; [said] as in [start]. */
    fun ask(question: String, said: String? = null) {
        if (state == State.OFF) return
        if (state == State.THINKING || state == State.SPEAKING) interrupt()
        begun = ""
        heard(question, said)
    }

    private fun turnToPerson() {
        state = State.LISTENING
        own = emptySet()
        awake(!muted)
        tell { put("state", "listening") }
        waitForWords()
        listen()
    }

    private fun listen() {
        if (muted || state == State.OFF || state == State.RESTING) return
        if (state != State.LISTENING && !ears.overhears) return
        if (!ears.open()) return end(Speech.problem(SpeechRecognizer.ERROR_AUDIO))
        question.ask(::words) { text, error ->
            when {
                error == null -> heard(text)
                error == SpeechRecognizer.ERROR_NO_MATCH -> listen()
                else -> end(Speech.problem(error))
            }
        }
    }

    /** The words of a sentence that is not over yet. */
    private fun words(text: String) {
        if (state == State.THINKING || state == State.SPEAKING) {
            if (!meant(text)) return
            interrupt()
        }
        waitForWords()
        tell { put("words", "$begun $text".trim()) }
    }

    private fun heard(text: String, done: String? = null) {
        if (state == State.THINKING || state == State.SPEAKING) {
            if (!meant(text)) return listen()
            interrupt()
        }
        val said = Spoken.words(text).joinToString(" ")
        if (said in GOODBYE) return end(null)
        if (said in HUSH) {
            begun = ""
            return turnToPerson()
        }
        val whole = "$begun $text".trim()
        val mine = ++number
        begun = ""
        asked = whole
        state = State.THINKING
        acted = done != null
        silence++
        val waits = { mine == number && state == State.THINKING }
        val pass = { answer: String? ->
            if (waits()) {
                if (answer != null) acted = true
                tell { put("asked", whole).put("number", mine).put("said", answer ?: JSONObject.NULL) }
            }
        }
        if (done != null) pass(done) else lights(whole, { waits().also { if (it) acted = true } }, pass)
        listen()
    }

    /** Whether it is the person speaking, to Echo, and not Echo's own voice or a word from the next room. While something
     * in the home changes, Echo first says what came of it. */
    private fun meant(text: String): Boolean {
        val words = Spoken.words(text)
        val new = words.count { it !in own }
        return words.joinToString(" ") in HUSH || !(state == State.THINKING && acted) && (new >= 2 && new * 2 >= words.size)
    }

    private fun interrupt() {
        // Echo had said nothing yet: the person goes on with the same question.
        begun = if (state == State.THINKING && !acted) asked else ""
        number++
        voice.hush()
        own = emptySet()
        state = State.LISTENING
        tell { put("state", "interrupted") }
    }

    /** The next sentences of the answer to question [number], as the page gets them. */
    fun say(number: Int, text: String, last: Boolean) {
        if (number != this.number || (state != State.THINKING && state != State.SPEAKING)) return
        if (state == State.THINKING) {
            state = State.SPEAKING
            tell { put("state", "speaking") }
            mouth()
        }
        own = own + Spoken.words(text)
        voice.more(text, last) { if (number == this.number && state == State.SPEAKING) turnToPerson() }
    }

    private fun mouth() {
        if (state != State.SPEAKING) return
        tell { put("level", (voice.level * 100).toInt() / 100.0) }
        later(MOUTH_MS, ::mouth)
    }

    /** A tap on Echo: it stops, or listens again. */
    fun tap() {
        when (state) {
            State.THINKING, State.SPEAKING -> {
                interrupt()
                begun = ""
                turnToPerson()
            }
            State.RESTING -> turnToPerson()
            State.LISTENING, State.OFF -> {}
        }
    }

    fun mute(on: Boolean) {
        if (state == State.OFF || on == muted) return
        muted = on
        silence++
        if (on) {
            question.close()
            ears.shut()
            awake(false)
        } else if (state == State.LISTENING) turnToPerson() else listen()
    }

    private fun waitForWords() {
        val mine = ++silence
        if (!muted) later(quiet) { if (mine == silence && state == State.LISTENING) rest() }
    }

    private fun rest() {
        state = State.RESTING
        question.close()
        ears.shut()
        awake(false)
        tell { put("state", "resting") }
    }

    /** The person ended it, or [problem] did. */
    fun end(problem: String?) {
        if (state == State.OFF) return
        state = State.OFF
        number++
        silence++
        question.close()
        ears.shut()
        voice.hush()
        awake(false)
        tell { put("ended", true).put("error", problem ?: JSONObject.NULL) }
    }

    /** `Talk` in satellite/talk.tsx listens for this event. The words travel as quoted JSON, never as code. */
    private fun tell(detail: JSONObject.() -> Unit) =
        deliver("dispatchEvent(new CustomEvent('ranyar-talk',{detail:${JSONObject().put("token", token).apply(detail)}}))")

    companion object {
        const val QUIET_MS = 30_000L
        private const val MOUTH_MS = 66L
        private val HUSH = setOf("stop", "wait", "no", "no no", "hold on", "one moment", "never mind", "nevermind", "be quiet", "quiet", "enough", "stop it",
            "stop echo", "echo stop", "stai", "gata", "opreste", "oprește")
        private val GOODBYE = setOf("goodbye", "bye", "bye bye", "thats all", "that is all", "thanks thats all", "thank you thats all", "thanks", "thank you",
            "thanks echo", "thank you echo", "stop listening", "la revedere", "mersi", "mulțumesc", "multumesc", "asta e tot")
    }
}
