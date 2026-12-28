package com.istaryo.satellite

import android.speech.SpeechRecognizer

/** How long a silence ends what the person says (ADR 0650). A pause is not always the end: the words so far tell
 * whether more must follow. English, and the small words of Romanian. */
internal object Pause {
    /** After a whole command, which needs nothing more. */
    const val SHORT = 700L
    const val ORDINARY = 1_500L
    /** After words that cannot be the end. Shorter than the silence that ends Android's own session. */
    const val LONG = 4_000L

    // "on" and "off" are missing here, since a command may end in them.
    private val GOES_ON = ("a an the my your our his her their this these to of and or but with for from in at by about into than as if because so " +
        "what how why when where which who whose is are was were um uh uhm er hmm like between without until " +
        "și si sau dar că sa să la cu de din pe pentru un o în către despre dacă când care ca fără până este e sunt").split(" ").toSet()

    fun after(text: String): Long {
        val words = Spoken.words(text)
        val last = words.lastOrNull() ?: return LONG
        return when {
            last in GOES_ON && words.takeLast(2) !in ENDS -> LONG
            LightOrder.of(text) != null || HeatOrder.of(text)?.question == false || TimerOrder.of(text) != null || WakePhrase.nothing(text) || GadgetOrder.of(text)?.sure == true || GuardOrder.of(text)?.sure == true -> SHORT
            LightOrder.begun(text) != null || LightOrder.started(text) -> LONG
            else -> ORDINARY
        }
    }

    // "What is Codex up to", "what is it like", "who is it for", "where is it from", "what is this about".
    private val ENDS = setOf(listOf("up", "to"), listOf("it", "like"), listOf("it", "for"), listOf("it", "from"), listOf("this", "about"),
        listOf("it", "about"), listOf("that", "about"), listOf("log", "in"), listOf("sign", "in"))
}

/** Hears one question through its pauses: Android's recognizer ends at the first one, or never says that there was
 * one, so the words so far decide when the person is done ([Pause]). Main thread only. */
internal class Question(private val recognizer: Recognizer, private val later: (Long, () -> Unit) -> Unit, private val now: () -> Long) {
    // Counted up when a turn of the recognizer starts or ends: what an earlier one still says is not heard.
    private var turn = 0
    // Counted up with each new word: only the last wait ends the question.
    private var wait = 0
    private var said = ""
    private var saying = ""
    private var finishing = false
    private var words: (String) -> Unit = {}
    private var then: ((String, Int?) -> Unit)? = null
    private val text get() = "$said $saying".trim()

    /** [words] gets what was said so far, each time it grows. [then] gets all of it, or why nothing was heard, as one of
     * SpeechRecognizer's errors: ERROR_NO_MATCH for a silence. Once. */
    fun ask(words: (String) -> Unit = {}, then: (text: String, error: Int?) -> Unit) {
        close()
        this.words = words
        this.then = then
        said = ""
        saying = ""
        finishing = false
        listen(offline = true)
    }

    fun close() {
        then = null
        turn++
        wait++
        recognizer.close()
    }

    private fun listen(offline: Boolean) {
        val mine = ++turn
        val since = now()
        var caught = false
        recognizer.listen(Turn(offline, partial = true), object : Hears {
            override fun partial(text: String) {
                if (mine != turn) return
                caught = true
                heard { saying = text }
            }
            override fun phrase(text: String) {
                if (mine != turn) return
                caught = true
                heard {
                    said = "$said $text".trim()
                    saying = ""
                }
                if (finishing) done()
            }
            override fun ended(error: Int?) {
                if (mine != turn) return
                turn++
                // Android's own often gives its words only as partial ones, and an empty result.
                said = text
                saying = ""
                when {
                    finishing -> done()
                    said.isEmpty() && error != null && Speech.retryOnline(error, offline) -> again(offline = false)
                    said.isEmpty() -> done(error?.takeIf { it != SpeechRecognizer.ERROR_SPEECH_TIMEOUT } ?: SpeechRecognizer.ERROR_NO_MATCH)
                    error != null && error != SpeechRecognizer.ERROR_NO_MATCH && error != SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> done()
                    // It ended at a pause: listen on for as long as the words allow. One that ends at once does not listen.
                    caught || now() - since >= WORKING_MS -> listen(offline)
                }
            }
        })
    }

    private fun again(offline: Boolean) {
        recognizer.close()
        val mine = turn
        later(0) { if (mine == turn && then != null) listen(offline) }
    }

    /** Words that came again, or with a comma, do not make the person wait longer. */
    private fun heard(change: () -> Unit) {
        val before = Spoken.words(text)
        change()
        if (finishing || text.isEmpty() || Spoken.words(text) == before) return
        val mine = ++wait
        later(Pause.after(text)) { if (mine == wait) finish() }
        words(text)
    }

    /** The recognizer writes the last words better once it knows that they are the last. */
    private fun finish() {
        if (saying.isEmpty() || Pause.after(text) == Pause.SHORT || !recognizer.finish()) return done()
        finishing = true
        val mine = wait
        later(LAST_WORDS_MS) { if (mine == wait) done() }
    }

    private fun done(error: Int? = null) {
        val then = then ?: return
        val text = text
        close()
        then(text, error)
    }

    companion object {
        const val LAST_WORDS_MS = 500L
        private const val WORKING_MS = 1_000L
    }
}
