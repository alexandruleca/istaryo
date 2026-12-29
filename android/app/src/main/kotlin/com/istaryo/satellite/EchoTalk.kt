package com.istaryo.satellite

import android.os.SystemClock
import org.json.JSONObject

/** What was said in Echo's window over other apps, so that the next window goes on with it (ADR 0668). In memory only.
 * [shows] is whether the PIN counts: without it no window shows what was said. After [pause], as long as a PIN counts,
 * the next question begins another conversation. Main thread only. */
internal class EchoTalk(private val shows: () -> Boolean, private val pause: () -> Long, private val now: () -> Long = SystemClock::elapsedRealtime) {
    // The chat that keeps the conversation, as Chat's page names it to the server.
    private var chat: JSONObject? = null
    private var question = ""
    private val answer = StringBuilder()
    private var said = 0L

    /** The chat that the next question joins; null begins another. */
    fun chat(): JSONObject? { age(); return chat }

    /** The last question and what was answered to it, for a window that has just opened. */
    fun last(): JSONObject? {
        age()
        return if (question.isEmpty() || !shows()) null else JSONObject().put("you", question).put("echo", answer.toString())
    }

    fun asked(text: String) {
        age()
        question = text
        answer.setLength(0)
        said = now()
    }

    /** A line of Chat's answer. */
    fun heard(line: String) {
        val event = runCatching { JSONObject(line) }.getOrNull() ?: return
        said = now()
        EchoLine.chat(line)?.let { chat = it }
        if (event.optString("type") == "token") answer.append(event.optString("text"))
        // That chat may be gone, so the next question does not depend on it.
        if (event.has("error") && answer.isEmpty()) chat = null
    }

    fun clear() {
        chat = null
        question = ""
        answer.setLength(0)
    }

    private fun age() { if (now() - said >= pause().coerceAtLeast(SHORTEST_PAUSE)) clear() }

    companion object {
        // Where the PIN is asked every time, "and the second one?" still belongs to the question before it.
        const val SHORTEST_PAUSE = 5 * 60_000L
        private val OVER = Regex("(?:(?:lets |let us )?start (?:over|again)|(?:start |begin )?(?:a )?new (?:chat|conversation)|forget (?:this|that|our) (?:chat|conversation))")

        /** The person wants to begin another conversation. */
        fun over(text: String) = OVER.matches(LightOrder.plain(text).joinToString(" "))
    }
}
